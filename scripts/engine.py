"""Bounded public search and offline replay. Uses existing portal/evidence helpers."""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit
from uuid import uuid4

if __package__:
    from . import tavily_search,engine_routes
    from .search_run import analyze, source_key
    from .read_article import extract
    from .search_quality import (QUESTION, firsthand_account, independent_card_report, key_terms,
                                 observed_terms, rank_candidates, rerank, review_card, select_context, tokens)
else:
    import tavily_search
    import engine_routes
    from search_run import analyze, source_key
    from read_article import extract
    from search_quality import (QUESTION, firsthand_account, independent_card_report, key_terms,
                                observed_terms, rank_candidates, rerank, review_card, select_context, tokens)


ROUTES = ("google:web", "naver:integrated", "naver:blog", "naver:cafe", "tavily:web", "github:repos")+engine_routes.OTHER_ROUTES
RENDERED_BODY_LIMIT = 24000
TRACKERS = {"art", "rvid", "recid", "seedmediaid", "kinsrch_src", "targetkeyword", "fbclid",
            "gclid", "ved", "usg", "referrer", "ishttpsredirect"}
SECRET_PARAM = re.compile(r"token|secret|password|auth|session|api.?key|signature|^sid$|^key$", re.I)
CREDENTIAL = re.compile(r"(?i)(?:\b(?:tvly-|sk-|gh[pousr]_|github_pat_)[\w-]{12,}|bearer\s+[\w.-]+|"
                        r"(?:api[_ -]?key|token|password|secret)\s*[:=]\s*[\w./+-]+)")


def scrub(value, *, keep_linebreaks=False):
    value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email]", str(value or ""))
    value = re.sub(r"(?<!\d)(?:\+82[- .]?0?|0)(?:1[016789]|2|[3-6][1-5]|70|80)[- .]?\d{3,4}[- .]?\d{4}(?!\d)", "[phone]", value)
    value = re.sub(r"\b\d{6}[- ]?[1-4]\d{6}\b", "[redacted]", value)
    value=re.sub(r"(?i)(?<!\w)(?:art|rvid|recid|sessionid|signature|access_token|referrer)=[^&\s]+","[redacted]",value)
    if keep_linebreaks:
        return CREDENTIAL.sub(lambda m:"[redacted]"+"".join(re.findall(r"\r\n|[\r\n]",m[0])),value)
    return CREDENTIAL.sub("[redacted]", value)


def public_url(value):
    try:
        if not isinstance(value, str) or re.search(r"[\x00-\x20\\]", value):
            return None
        u = urlsplit(value)
        host = (u.hostname or "").lower().rstrip(".")
        if u.scheme not in {"http", "https"} or "." not in host or "@" in u.netloc or u.port not in (None, 80, 443):
            return None
        if host.endswith((".local", ".localhost", ".internal", ".lan", ".home", ".test", ".invalid")) or "%" in host:
            return None
        try:
            if not ipaddress.ip_address(host).is_global:
                return None
        except ValueError:
            if re.fullmatch(r"(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+))*", host):
                return None
        if scrub(unquote(u.path)) != unquote(u.path) or CREDENTIAL.search(host):
            return None
        q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
             if k.lower() not in TRACKERS and not k.lower().startswith("utm_")
             and not SECRET_PARAM.search(k) and scrub(v) == v and scrub(k) == k]
        fragment = u.fragment if scrub(unquote(u.fragment)) == unquote(u.fragment) else ""
        # Match the UTF-8 escaping used by browser location.href. Existing encoded
        # slashes and other reserved delimiters must not change their meaning.
        path=quote(u.path,safe="/%:@-._~!$&'()*+,;=")
        fragment=quote(fragment,safe="/%?:@-._~!$&'()*+,;=")
        return urlunsplit((u.scheme, u.netloc.lower(), path, urlencode(q), fragment))
    except (ValueError, TypeError, AttributeError):
        return None


def daum_outer_key(raw):
    if not public_url(raw):
        return None
    u=urlsplit(raw)
    if u.scheme=="https" and u.hostname=="cafe.daum.net" and u.port in (None,443):
        m=re.fullmatch(r"/([\w.-]+)/([\w.-]+)/([0-9]+)/?",u.path,re.ASCII)
        if m:return m.groups()
    return None


def daum_frame_key(raw):
    if not public_url(raw):
        return None
    u=urlsplit(raw)
    if u.scheme!="https" or u.hostname!="cafe.daum.net" or u.port not in (None,443) or u.path!="/_c21_/bbs_read":
        return None
    q=parse_qsl(u.query,keep_blank_values=True)
    parts=tuple([v for k,v in q if k==name] for name in ("grpid","fldid","datanum"))
    if all(len(values)==1 for values in parts):
        group,board,post=(values[0] for values in parts)
        if re.fullmatch(r"[\w-]+",group,re.ASCII) and re.fullmatch(r"[\w.-]+",board,re.ASCII) and re.fullmatch(r"[0-9]+",post):
            return group,board,post
    return None


def danawa_product_key(raw):
    if not public_url(raw):
        return None
    u=urlsplit(raw)
    if u.scheme!="https" or u.hostname!="prod.danawa.com" or u.port not in (None,443) or not re.fullmatch(r"/info/?",u.path):
        return None
    codes=[v for k,v in parse_qsl(u.query,keep_blank_values=True) if k=="pcode"]
    return codes[0] if len(codes)==1 and re.fullmatch(r"[0-9]+",codes[0]) else None


def identity(url):
    """Preserve the numeric cafe and article, ignoring display and search referral options."""
    u = urlsplit(url)
    if u.hostname=="prod.danawa.com" and (pcode:=danawa_product_key(url)):
        return "danawa-product:"+pcode
    if u.hostname=="cafe.daum.net" and (outer:=daum_outer_key(url)):
        return "daum-cafe:"+":".join(outer)
    if u.hostname in {"cafe.naver.com", "m.cafe.naver.com"}:
        path = re.fullmatch(r"/([\w-]+)/(\d+)/?", u.path)
        if path:
            return "naver-cafe:" + ":".join(path.groups())
        if u.path.lower() in {"/articleread.nhn", "/articleread.naver"}:
            fields = {k.lower(): v for k, v in parse_qsl(u.query)}
            parts = [fields.get(k, "") for k in ("clubid", "articleid")]
            if all(p.isdecimal() for p in parts):
                return "naver-cafe:" + ":".join(parts)
    return source_key(url).replace("http://", "https://", 1)


def same_article(wanted, seen):
    a, b = public_url(wanted), public_url(seen)
    return bool(a and b and identity(a) == identity(b))


def canonical_redirect(wanted, seen, canonical):
    """A slash redirect is allowed only with a corroborating canonical on the same site."""
    if not same_article(seen, canonical) or not public_url(wanted):
        return False
    a,b=(urlsplit(public_url(value)) for value in (wanted,seen))
    return (a.hostname==b.hostname and a.scheme==b.scheme and a.netloc==b.netloc and
            a.path.rstrip("/")==b.path.rstrip("/") and abs(len(a.path)-len(b.path))==1
            and not (a.query or b.query or a.fragment or b.fragment))


def image_article_key(raw):
    """Mirror the browser's narrow public article identities for screenshot authorization."""
    if not public_url(raw):
        return None
    u=urlsplit(raw)
    if u.scheme!="https" or u.port not in (None,443):
        return None
    q=parse_qsl(u.query,keep_blank_values=True)
    def one(name):
        values=[v for k,v in q if k==name]
        return values[0] if len(values)==1 else ""
    host=u.hostname
    if host=="gall.dcinside.com" and re.fullmatch(r"/(?:mgallery/|mini/)?board/view/?",u.path):
        a,b=one("id"),one("no")
        if re.fullmatch(r"[a-z][a-z0-9_]{0,49}",a,re.I|re.ASCII) and re.fullmatch(r"[0-9]+",b):
            return ("dcinside",a,b)
    if host=="m.dcinside.com":
        m=re.fullmatch(r"/board/([A-Za-z][A-Za-z0-9_]{0,49})/([0-9]+)/?",u.path)
        if m:return ("dcinside",*m.groups())
    if host in {"blog.naver.com","m.blog.naver.com"}:
        m=re.fullmatch(r"/([\w.-]+)/([0-9]+)/?",u.path,re.ASCII)
        if m:return ("naver-blog",*m.groups())
        if u.path.lower() in {"/postview.nhn","/postview.naver"}:
            a,b=one("blogId"),one("logNo")
            if re.fullmatch(r"[\w.-]+",a,re.ASCII) and re.fullmatch(r"[0-9]+",b):
                return ("naver-blog",a,b)
    if host in {"cafe.naver.com","m.cafe.naver.com"}:
        m=re.fullmatch(r"/(?:(?:f-e/|ca-fe/(?:web/)?)?cafes/([1-9][0-9]{0,11})/articles|([A-Za-z][\w-]*))/([0-9]+)/?",u.path,re.ASCII)
        if m:return ("naver-cafe",m[1] or m[2],m[3])
        if u.path.lower() in {"/articleread.nhn","/articleread.naver"}:
            a,b=one("clubid"),one("articleid")
            if re.fullmatch(r"[1-9][0-9]{0,11}",a) and re.fullmatch(r"[0-9]+",b):
                return ("naver-cafe",a,b)
    return None


def image_identity_error(wanted,doc):
    key=image_article_key(wanted)
    if not key or image_article_key(doc.get("url"))!=key:
        return "identity-unverified"
    frame=doc.get("frame_url")
    if not frame:
        return None
    if key[0]=="dcinside":
        return "frame-identity-unverified"
    expected=key
    if key[0]=="naver-cafe" and not key[1].isdecimal():
        cafe=str(doc.get("cafe_id") or "")
        if re.fullmatch(r"[1-9][0-9]{0,11}",cafe):
            expected=(key[0],cafe,key[2])
    if image_article_key(frame) not in {key,expected}:
        return "frame-identity-unverified"
    return None


def frame_matches(url, frame, cafe_id=None):
    if same_article(url, frame):
        return True
    # A cafe slug in the outer URL needs an independently observed numeric cafe ID.
    if cafe_id and str(cafe_id).isdecimal():
        key = identity(url)
        if key.startswith("naver-cafe:") and not key.split(":")[1].isdecimal():
            return same_article("https://cafe.naver.com/f-e/cafes/" + str(cafe_id)
                                + "/articles/" + key.split(":")[-1], frame)
    return False


def parse_document(doc, url, *, read_body=False):
    def failed(reason):
        return dict(status=reason, comments_status="unread", images_status="unread")
    if read_body and doc.get("comment_stop")=="user-control":
        return failed("user-control")
    status = doc.get("status", "body-unverified")
    if read_body and status not in ("body-read","image-only","body-unverified","blocked","identity-unverified",
            "frame-identity-unverified","user-control","timeout","browser-unavailable","browser-adapter-error",
            "dialog-blocked","dialog-unresolved","stale-dom","invalid-url","navigation-or-render-error","replay-miss"):
        status="body-unverified"
    if status not in {"body-read","image-only"}:
        return failed(status)
    frame = doc.get("frame_url")
    host=urlsplit(url).hostname
    if status=="image-only" and not image_article_key(url):
        return failed("body-unverified")
    if host=="cafe.daum.net":
        outer=daum_outer_key(url)
        if not outer or outer!=daum_outer_key(doc.get("url")):
            return failed("identity-unverified")
        keys=daum_frame_key(frame)
        if not keys or keys!=daum_frame_key(doc.get("daum_meta_url")) or keys[1:]!=outer[1:]:
            return failed("frame-identity-unverified")
    elif host=="prod.danawa.com":
        pcode=danawa_product_key(url)
        if not pcode or pcode!=danawa_product_key(doc.get("url")):
            return failed("identity-unverified")
        if frame or doc.get("extraction")!="product-specs-only":
            return failed("body-unverified")
    elif image_article_key(url) or status=="image-only":
        error=image_identity_error(url,doc)
        if error:
            return failed(error)
    else:
        if not (same_article(url,doc.get("url")) or canonical_redirect(url,doc.get("url"),doc.get("canonical"))):
            return failed("identity-unverified")
        if frame and not frame_matches(url,frame,doc.get("cafe_id")):
            return failed("frame-identity-unverified")
    if read_body:
        if status!="body-read":
            return failed(status)
        body=doc.get("body")
        extraction=doc.get("extraction","rendered")
        if extraction not in ("rendered","rendered-frame","site-body") or not isinstance(body,str) or not body.strip():
            # An HTML fallback normalizes/reflows text; a catalog/spec panel is
            # a different surface. Neither is the requested rendered article.
            return failed("body-unverified")
        # The browser may already have sliced at its JavaScript UTF-16 limit.
        # Treat reaching the limit as uncertain; do not promise a full article.
        encoded=body.encode("utf-16-le","surrogatepass")
        clean=scrub(encoded.decode("utf-16-le","replace"),keep_linebreaks=True)
        return dict(status=status,title=scrub(doc.get("title"))[:300],extraction=extraction,frame=bool(frame),
                    body=clean[:RENDERED_BODY_LIMIT],
                    body_source_may_be_truncated=len(encoded)//2>=RENDERED_BODY_LIMIT or len(clean)>RENDERED_BODY_LIMIT)
    images = [dict(index=o["index"], text=scrub(o["text"])[:2000]) for o in (doc.get("ocr") or [])[:12]
              if type(o.get("index")) is int and 1<=o["index"]<=12 and o.get("text")]
    media=dict(images_status=doc.get("images_status","unread"), image_count=doc.get("image_count",0),
               ocr=images)
    cropped=doc.get("partial_image_crops")
    if type(cropped) is int and 1<=cropped<=12:
        media["partial_image_crops"]=cropped
    if status=="image-only":
        if type(media["image_count"]) is not int or media["image_count"]<=0:
            return failed("body-unverified")
        return dict(**failed(status),title=scrub(doc.get("title"))[:300],frame=bool(frame),
                    extraction=doc.get("extraction","rendered"),body="",comments=[]) | media
    body = doc.get("body")
    if not body and isinstance(doc.get("html"), str):
        parsed = extract(doc["html"][:250000])
        if parsed.get("method") == "site-body" and parsed["status"] == "extracted":
            body = parsed["text"]
    if not isinstance(body, str) or not body.strip():
        return failed("body-unverified")
    available = doc.get("comments", [])
    comments = [scrub(c)[:1200] for c in available[:300]]
    meta = []
    for row in doc.get("comment_rows", [])[:len(comments)]:
        meta.append({k: str(row[k]) for k in ("id", "parent") if row.get(k)
                     and re.fullmatch(r"[\w-]{1,80}", str(row[k]))})
    return dict(status=status, title=scrub(doc.get("title"))[:300], body=scrub(body)[:RENDERED_BODY_LIMIT],
                comments=comments, comment_meta=meta, comment_count=doc.get("comment_count"),
                comments_status="partial" if len(available)>len(comments) else doc.get("comments_status", "unread"),
                comment_pages=doc.get("comment_pages"),comment_attempts=doc.get("comment_attempts",0),
                comment_stop=doc.get("comment_stop"),missing_comment_parents=doc.get("missing_comment_parents",0),
                frame=bool(frame), extraction=doc.get("extraction", "rendered"),**media)


class Replay:
    def __init__(self, fixture):
        self.searches = {(x["provider"],x["scope"],x["query"]):x for x in fixture.get("searches",[])}
        self.opens = {source_key(public_url(url)):x for url,x in fixture.get("opens",{}).items() if public_url(url)}
    def search(self, provider, scope, query, limit, timeout):
        return self.searches.get((provider,scope,query), {"status":"replay-miss"})
    def open(self,url,timeout):
        return self.opens.get(source_key(url), {"status":"replay-miss"})
    def close(self):
        pass


CONTROL_OWNERS = ("user","agentDelegatedToUser","unknown")


def control_detail(payload, workspace=None):
    control=payload.get("control")
    ownership=control.get("ownership") if isinstance(control,dict) else None
    if ownership not in CONTROL_OWNERS:
        ownership=payload.get("ownership")
    out={"ownership":ownership if ownership in CONTROL_OWNERS else "unknown"}
    # Do not echo any identifier, URL, or text supplied by a renderer/error.
    if isinstance(workspace,str) and re.fullmatch(r"adaptive-search-[a-f0-9]{12}",workspace):
        out["workspace"]=workspace
    return out


def stderr_control(stderr):
    # A wrapper can fail before the tagged adapter response is emitted.
    # Classify bounded diagnostics, never return the error or its fragments.
    inferred=None
    for line in stderr[-16000:].splitlines():
        if not re.search(r"error|cannot|task.?space|\bownership[\"']?\s*[:=]",line,re.I):
            continue
        if re.search(r"\bagentDelegatedToUser(?:Error)?\b",line,re.I):
            return "agentDelegatedToUser"
        if re.search(r"\bownership[\"']?\s*[:=]\s*[\"']?user\b",line,re.I):
            return "user"
        if re.search(r"user.?control|takeover|taken over",line,re.I):
            inferred="unknown"
    return inferred


class Live:
    def __init__(self, images=0, comment_pages=0):
        self.space = "adaptive-search-" + uuid4().hex[:12]
        self.images = images
        self.comment_pages = comment_pages
        self.collect_links = False
        self.used = False
        self.failure = None
        self.blocked = set()
        self.referrals = {}
        self.control = None

    def stopped(self):
        return {"status":self.failure, **({"control":self.control.copy()} if self.control else {})}

    def remember_control(self,payload):
        detail=control_detail(payload,self.space)
        if not self.control or detail["ownership"]!="unknown":
            self.control=detail
        self.failure="user-control"
        return self.stopped()

    def call(self, op, timeout, **values):
        if self.failure=="user-control":
            return self.stopped()
        if op != "finish":
            if self.failure:
                return self.stopped()
            self.used = True
        # Feed the request via stdin. Neither arguments nor files may contain a referral.
        target = (Path(__file__).resolve().parent / "engine_portals.mjs").as_uri()
        raw = json.dumps(dict(op=op, space=self.space, **values), ensure_ascii=True)
        code = "globalThis.__adaptiveRequest=JSON.parse(" + json.dumps(raw) + ");await import(" + json.dumps(target) + ")\n"
        try:
            env = os.environ.copy()
            env.pop("TAVILY_API_KEY", None)
            p = subprocess.run(["ego-browser", "nodejs"], input=code, capture_output=True, timeout=timeout,
                               encoding="utf-8", errors="replace", env=env,
                               creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            lines = [s[len("ADAPTIVE_JSON:"):] for stream in (p.stdout, p.stderr)
                     for s in stream.split("\n") if s.startswith("ADAPTIVE_JSON:")]
            if p.returncode or len(lines)!=1:
                ownership=stderr_control(p.stderr)
                return self.remember_control({"control":{"ownership":ownership}}) if ownership else {"status":"browser-adapter-error"}
            result = json.loads(lines[0])
            if not isinstance(result,dict):
                return {"status":"browser-adapter-error"}
            if result.get("status")=="user-control":
                return self.remember_control(result)
            if result.get("status")=="dialog-unresolved":
                self.failure="dialog-unresolved"
            return result
        except subprocess.TimeoutExpired:
            self.failure="timeout"
            return {"status":"timeout"}
        except FileNotFoundError:
            self.used=False
            return {"status":"browser-unavailable"}
        except (OSError,ValueError):
            return {"status":"browser-adapter-error"}
    def search(self, provider, scope, query, limit, timeout):
        if self.failure:
            return self.stopped()
        channel = provider+":"+scope if provider=="shopping" else provider
        if channel in self.blocked:
            return {"status": "provider-blocked-earlier"}
        try:
            if provider == "tavily":
                if not os.getenv("TAVILY_API_KEY"):
                    return {"status": "provider-not-configured"}
                return tavily_search.search(query, limit=limit, timeout=timeout, snippets=True)
            if provider == "github":
                endpoint="issues" if scope=="issues" else "repositories"
                url = "https://api.github.com/search/"+endpoint+"?" + urlencode({"q": query, "per_page": limit})
                with urllib.request.urlopen(url, timeout=timeout) as res:
                    items = json.load(res)["items"]
                rows = [dict(rank=i, title=scrub(r.get("full_name") or r.get("title")),
                             snippet=scrub(r.get("description") or r.get("body"))[:500], url=r["html_url"])
                        for i, r in enumerate(items, 1)]
                return dict(status="applied" if rows else "empty", results=rows)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403, 429):
                self.blocked.add(provider)
            return {"status": "provider-error", "http_status": error.code}
        except (OSError, ValueError, KeyError, TypeError):
            return {"status": "provider-error"}
        op = "board" if provider in {"dcinside", "naver-cafe"} else "korea" if provider in {"daum","shopping"} else "search"
        mode = {}
        if provider == "naver-cafe" and ":" in scope:
            scope, mode["mode"] = scope.split(":", 1)
        result = self.call(op, timeout, provider=provider, scope=scope, query=query, limit=limit, **mode)
        if result.get("status") == "blocked":
            self.blocked.add(channel)
        for row in result.get("results", []):
            original = row.pop("read_url", None) or row.get("url")
            clean = public_url(row.get("url"))
            if clean and urlsplit(clean).hostname in {"cafe.naver.com", "m.cafe.naver.com", "blog.naver.com", "m.blog.naver.com"}:
                if same_article(clean, original) and urlsplit(original).scheme == "https":
                    self.referrals[clean] = original
            row["url"] = clean
        return result

    def open(self, url, timeout):
        if not public_url(url):
            return {"status": "invalid-url"}
        deadline = time.monotonic() + timeout
        result = self.call("open", timeout, url=self.referrals.get(url, url),comment_pages=self.comment_pages,
                           collect_links=self.collect_links,allow_images=self.images>0)
        if result.get("comment_stop")=="user-control" or result.get("status")=="user-control":
            return self.remember_control(result)
        if (self.images > 0 and result.get("status") in {"image-only","body-read"} and
                type(result.get("image_count")) is int and result["image_count"]>0 and
                not image_identity_error(url,result) and deadline-time.monotonic()>1):
            self.capture(result, deadline, url)
            if self.failure in {"timeout","user-control","dialog-unresolved"}:
                return self.stopped()
        return result

    def capture(self, result, deadline, wanted):
        if self.images<=0:
            return
        if __package__:
            from .image_text import recognize
        else:
            from image_text import recognize
        with tempfile.TemporaryDirectory(prefix="adaptive-images-") as tmp:
            captured = self.call("images", deadline - time.monotonic(), directory=Path(tmp).as_posix(),
                                 limit=self.images, url=wanted, frame_url=result.get("frame_url"))
            status=captured.get("status")
            if status in {"user-control","timeout","dialog-unresolved"}:
                if status=="user-control":
                    self.remember_control(captured)
                else:
                    self.failure=status
                return
            if status in {"blocked","identity-unverified","frame-identity-unverified","identity-changed","dialog-blocked"}:
                result["images_status"]=status
                return
            images = captured.get("images", [])
            if not images:
                result["images_status"] = "capture-unverified"
                return
            partial=sum(isinstance(i,dict) and i.get("partial") is True for i in images[:12])
            if partial:
                result["partial_image_crops"]=partial
            result["ocr"], result["images_status"] = recognize(tmp, images, deadline)
            if captured.get("status") != "captured" and result["ocr"]:
                result["images_status"] = "ocr-partial"

    def close(self):
        self.referrals.clear()
        if self.failure == "user-control":
            return self.stopped()
        if self.used:
            result = self.call("finish", 15)
            if result.get("status") == "finished":
                self.used = False
            return result
        return {"status": "not-used"}


def policy(text, conditions, conflicts):
    clean = " ".join(text.casefold().split())
    def matches(phrase):
        literal = re.escape(" ".join(phrase.casefold().split()))
        return bool(re.search(r"(?<![a-z0-9])" + literal + r"(?![a-z0-9])", clean))
    found = [x for x in conditions if matches(x)]
    negative = [x for x in conflicts if matches(x)]
    complete = bool(conditions) and len(found) == len(conditions)
    verdict = "candidate-for-review" if complete else "insufficient"
    if negative:
        verdict = "conflict-cue"
    return dict(matched_conditions=found, conflict_cues=negative, all_conditions_in_excerpt=complete,
                verdict=verdict)


def within_sites(url, sites):
    if not sites:
        return True
    u=urlsplit(url)
    for raw in sites:
        host,_,path=raw.lower().partition("/")
        host_match=u.hostname.lower()==host or u.hostname.lower().endswith("."+host)
        base="/"+path.rstrip("/")
        if host_match and (not path or u.path.lower()==base or u.path.lower().startswith(base+"/")):
            return True
    return False


def alternate_url(url):
    """Only documented aliases of the exact same public article are candidates."""
    key = identity(url)
    if key.startswith("naver-blog:"):
        _, blog_id, number = key.split(":")
        host = "blog.naver.com" if urlsplit(url).hostname == "m.blog.naver.com" else "m.blog.naver.com"
        return f"https://{host}/{blog_id}/{number}"
    if key.startswith("dc:") and urlsplit(url).hostname == "gall.dcinside.com":
        _, gallery, number = key.split(":")
        return f"https://m.dcinside.com/board/{gallery}/{number}"
    return None


def default_routes(intent):
    if intent == "firsthand":
        return ("google:web", "naver:blog", "naver:cafe", "naver:integrated")
    if intent in engine_routes.SPECIAL:
        return engine_routes.SPECIAL[intent]
    return ROUTES[:4]


def select_query(query, intent, step, inputs, tried, missing, entities=(), *, conflicts=()):
    """Keep an independent broad branch, then alternate discovered language and gaps."""
    variants=[]
    core=query
    review_suffix=re.compile(r"(?:\s+(?:후기|경험담|사용기|체험기))+$")
    if intent=="firsthand":
        stem=review_suffix.sub("",query).strip()
        if stem and all(e.casefold() not in query.casefold() or e.casefold() in stem.casefold() for e in entities):
            core=stem
    has_review_word=bool(re.search(r"(?:^|\s)(?:후기|경험담|사용기|체험기)(?:\s|$)",core))
    if intent=="firsthand" and not has_review_word:
        variants.append((core+(" 경험담" if query.endswith(" 후기") else " 후기"),None))
    if step>=2:
        terms=observed_terms(query,inputs,missing,entities,conflicts)
        followed={re.sub(r"\s+","",str(row.get("feedback_term") or "").casefold()) for row in tried}
        pivots=[]
        aliases=[]
        counterexamples=[]
        for term in terms:
            spelling=term["term"]
            if (term["role"]=="unconfirmed-alias" or re.sub(r"\s+","",spelling.casefold()) in followed
                    or scrub(spelling)!=spelling):
                continue
            entity=term.get("entity")
            base=core if not entity or entity.casefold() in core.casefold() else core+" "+entity
            pair=(base+" "+spelling,term)
            if term["role"]=="counterexample":
                counterexamples.append(pair)
            elif term["role"]=="alias":
                aliases.append(pair)
            else:
                pivots.append(pair)
        gaps=[(core+" "+word,None) for word in missing if word.casefold() not in core.casefold()]
        spent_discovery=any(r.get("feedback_term") and r.get("feedback_role")!="counterexample" for r in tried)
        spent_alias=any(r.get("feedback_role")=="alias" for r in tried)
        if spent_alias:
            variants = gaps + counterexamples + aliases + variants + pivots
        elif spent_discovery:
            # Counterevidence may use a later slot, never the first discovery slot.
            variants = aliases + gaps + counterexamples + variants + pivots
        elif step % 2 == 0:
            variants = aliases + pivots + gaps + variants
        else:
            variants = aliases + gaps + variants + pivots
    if step == 0 or (step == 1 and intent != "firsthand"):
        return query, None
    if core!=query:
        variants.append((core,None))
    variants.append((query,None))
    if intent!="firsthand" or not has_review_word:
        variants.append((core+(" 사용기" if intent=="firsthand" else " 사례"),None))
    used = {x.get("base_query", x["query"]) for x in tried}
    return next(((value, term) for value, term in variants if value not in used), (query, None))


def case_state(reads, conditions):
    passages = [(r, c) for r in reads for c in r.get("checks", [])]
    matching = [(r, c) for r, c in passages if c["all_conditions_in_excerpt"]]
    disputed = [(r, c) for r, c in passages if c["conflict_cues"] and c["matched_conditions"]]
    if disputed and matching:
        state = "conflict-review"
    elif matching:
        state = "candidate-for-review"
    else:
        state = "insufficient"
    strongest = max((c["matched_conditions"] for _, c in passages if not c["conflict_cues"]),
                    key=len, default=[])
    return dict(finding_status=state, missing_together=[x for x in conditions if x not in strongest],
                conflict_sources=sorted({r["url"] for r, _ in disputed}))


GOOGLE_LEAD_GENERIC = re.compile(
    r"^(?:공식|비용|가격|기간|시간|방법|가능|여부|언제|어디|어떻게|관련|문제|수리|교체|"
    r"교환|복구|신청|접수|결제|사용|구매|비교|후기|받는|하는|받기)$")
GOOGLE_LEAD_AD = re.compile(r"^(?:\[?광고\]?[ :·|]|sponsored(?:\b|:)|paid ad(?:\b|:))",re.I)
GOOGLE_LEAD_REDIRECT = re.compile(
    r"^(?:(?:www\.)?googleadservices\.com|(?:[^.]+\.)*doubleclick\.net|"
    r"(?:ader|adcr)\.naver\.com|cr\d*\.shopping\.naver\.com)$")


def google_lead_card(card, query):
    """Is this first returned card worth looking at, not proven firsthand?"""
    title,snippet=card["title"],card["snippet"]
    host=urlsplit(card["url"]).hostname or ""
    if not title or GOOGLE_LEAD_REDIRECT.fullmatch(host) or GOOGLE_LEAD_AD.search(title):
        return False
    terms=set(t for t in key_terms(query) if len(t)>1 and not t.isdecimal())
    if not terms:
        return False
    text=title+" "+snippet
    joined=engine_routes.compact(text)
    def matches(term):
        if not re.search(r"[0-9a-z]",term):
            return term in joined
        # Korea model spellings may separate a letter/name from its number;
        # never treat model 7 as model 70 or MX as BMX.
        parts=re.split(r"(?<=[A-Za-z가-힣])(?=[0-9])|(?<=[0-9])(?=[A-Za-z가-힣])",term)
        return bool(re.search(r"(?<![0-9a-z])"+r"\s*".join(map(re.escape,parts))+r"(?![0-9a-z])",text,re.I))
    hits={t for t in terms if matches(t)}
    anchors={t for t in terms if not GOOGLE_LEAD_GENERIC.fullmatch(t)} or terms
    models={t for t in terms if re.search(r"\d",t) and re.search(r"[a-z가-힣]",t)}
    if len(hits)<min(2,len(terms)) or not hits&anchors or not models<=hits:
        return False
    _,reasons=review_card(card,sorted(terms),dict(provider="google",rank=1,query=query))
    if "seller" in reasons:
        return False
    if QUESTION.search(text):
        return (independent_card_report(title,snippet) or
                not QUESTION.search(title) and firsthand_account(title,terms))
    return True


class Research:
    def __init__(self, query, transport, *, searches, opens, routes, seconds, max_chars,
                 result_limit, sites, conditions, conflicts, intent, read_body=False):
        self.query = query
        self.read_body = read_body
        self.transport = transport
        self.search_limit = searches
        self.open_limit = opens
        self.routes = routes
        self.seconds = seconds
        self.max_chars = max_chars
        self.result_limit = result_limit
        self.sites = sites
        self.conditions = conditions
        self.conflicts = conflicts
        self.intent = intent
        self.started = time.monotonic()
        self.ledger = []
        self.reads = []
        self.attempted = set()
        self.opened = set()
        self.consumed = 0
        self.signatures = []
        self.halted = None
        self.control = None
        self.review_seed = None
        self.keep_google_leads = False
        self.google_leads = {}
        self.explicit = False
        self.operators = ()
        self.links = []

    def remaining(self):
        if self.halted:
            return 0
        return max(0.0, min(25.0, self.seconds - (time.monotonic() - self.started)))

    def search(self, route, base, term=None,purpose=None):
        provider, scope = route.split(":", 1)
        query = base
        if self.sites and provider not in {"dcinside", "naver-cafe","shopping","github"}:
            target = " OR ".join(f"site:{s}" for s in self.sites)
            query += f" ({target})" if len(self.sites) > 1 else " " + target
        if (route, query) in self.attempted or not self.remaining() or scrub(query)!=query:
            return False
        self.attempted.add((route, query))
        start = time.monotonic()
        actual = self.transport.search(provider, scope, query, self.result_limit, self.remaining())
        status = actual.get("status", "unverified")
        if status in {"user-control", "timeout", "browser-unavailable", "dialog-unresolved"}:
            self.halted = status
        if status=="user-control":
            self.control=control_detail(actual,self.transport.space if isinstance(self.transport,Live) else None)
        rows = []
        top_returned = None
        seen = set()
        previous = 0
        if status == "applied":
            for i, row in enumerate(actual.get("results", [])[:self.result_limit], 1):
                url = public_url(row.get("url"))
                rank = row.get("rank", i)
                if not url or not within_sites(url, self.sites) or type(rank) is not int or rank <= previous:
                    continue
                if identity(url) in seen:
                    continue
                seen.add(identity(url))
                card=dict(rank=rank, url=url, title=scrub(row.get("title"))[:300],
                          snippet=scrub(row.get("snippet"))[:500])
                rows.append(card)
                # This is the Google adapter's first returned result, not
                # its page/organic rank. Never guess a missing reported rank
                # or promote a later row when the first row is ineligible.
                reported=row.get("rank")
                organic=row.get("organic_rank")
                if (self.keep_google_leads and provider=="google" and scope=="web" and
                        i==1 and type(reported) is int and reported==1 and
                        ("organic_rank" not in row or type(organic) is int and organic==1) and
                        not any(row.get(k) for k in ("ad","sponsored","blocked")) and
                        row.get("status") not in ("blocked","provider-blocked-earlier","dialog-blocked")):
                    top_returned=card
                previous = rank
            if not rows:
                status = "results-unverified"
        row = dict(provider=provider, scope=scope, query=scrub(query), base_query=scrub(base),
                   status=status, results=rows, actual_scope=actual.get("actual_scope"),
                   elapsed_s=round(time.monotonic() - start, 3), feedback_term=None)
        if actual.get("actual_mode"):
            row["actual_mode"] = actual["actual_mode"]
        count=actual.get("candidate_count")
        if provider=="shopping" and type(count) is int and 0<=count<=150:
            row["candidate_count"]=count
        if purpose:
            row["purpose"]=purpose
        if term:
            row["feedback_term"] = term["term"]
            row["discovered_from"] = {k: term[k] for k in ("url", "kind", "index", "line")}
            if term["role"] in {"alias","counterexample"}:
                row["feedback_role"]=term["role"]
        if actual.get("http_status"):
            row["http_status"] = actual["http_status"]
        if isinstance(actual.get("usage"), dict):
            row["credits"] = actual["usage"].get("credits")
        self.ledger.append(row)
        if self.keep_google_leads and provider=="google" and scope=="web":
            label="verbatim" if query==self.query else "first-transformed"
            # One result from the first list of each kind, not a later Google list
            # promoted because the original first card was absent/ineligible.
            self.google_leads.setdefault(label,top_returned)
        return True

    def rank(self):
        good = [x for x in self.ledger if x["status"] == "applied"]+self.links
        items = analyze({"searches": good})["ranked"]
        items=rank_candidates(items, good, self.query, self.intent, self.reads)
        if self.intent in engine_routes.COMPARISON:
            # Charge every catalog/detail open against the same original budget.
            for item in items:
                paths = item["paths"]
                if any(p["provider"]=="catalog-link" for p in paths):
                    item["score"]+=2.3
                    item["reasons"].append("observed-product-link")
                if any(any(engine_routes.compact(name) in engine_routes.compact(p.get("title","")) for name in self.operators)
                       and (p["rank"]<=2 or engine_routes.OFFICIAL.search(p.get("title",""))) for p in paths):
                    item["score"]+=1.1
                    item["reasons"].append("operator-lead")
            items.sort(key=lambda r:-r["score"])
        return items

    def read(self,url,origin,retry_of=None,*,allow_alternate=True,selection=None):
        if len(self.reads) >= self.open_limit or not self.remaining() or self.consumed >= self.max_chars:
            return
        if not url or not within_sites(url, self.sites):
            return
        key = identity(url)
        if key in self.opened and not retry_of:
            return
        self.opened.add(key)
        started = time.monotonic()
        raw=self.transport.open(url, self.remaining())
        if raw.get("status")=="user-control" or raw.get("comment_stop")=="user-control":
            self.control=control_detail(raw,self.transport.space if isinstance(self.transport,Live) else None)
            raw={"status":"user-control"}
        doc = parse_document(raw, url,read_body=self.read_body)
        result = {k: v for k, v in doc.items() if k not in {"body", "comments", "comment_meta", "ocr"}}
        result.update(url=url, origin=origin, elapsed_s=round(time.monotonic() - started, 3))
        if retry_of:
            result["retry_of"]=retry_of
        if selection:
            result["selection"]=selection
        self.reads.append(result)
        if doc["status"] in {"user-control", "timeout", "browser-unavailable", "dialog-unresolved"}:
            self.halted = doc["status"]
        if self.read_body:
            if doc["status"]=="body-read":
                body=doc["body"]
                display=body[:self.max_chars-self.consumed]
                self.consumed+=len(display)
                result.update(body=display,body_chars=len(body),body_truncated=len(display)<len(body),
                              body_range={"start":0,"end_exclusive":len(display),"unit":"redacted-rendered-character"})
            return
        if doc["status"] == "image-only":
            # OCR may be presented as a lead; do not hash empty text or infer coverage.
            excerpts=select_context(doc,self.query,self.conditions,self.conflicts,min(3600,self.max_chars-self.consumed))
            self.consumed+=sum(len(x["text"]) for x in excerpts)
            result.update(passages=excerpts,checks=[])
            return
        if doc["status"] != "body-read":
            # An alternate view costs another opening. Never retry a denial through a different route.
            other = alternate_url(url) if doc["status"] in {"body-unverified", "navigation-or-render-error"} else None
            if other and not retry_of and allow_alternate and within_sites(other,self.sites):
                result["alternate_paths"]=[other]
                self.read(other,origin,url,selection=selection)
            return
        body = doc["body"]
        if self.intent in engine_routes.COMPARISON and raw.get("links"):
            leads=engine_routes.link_cards(url,raw["links"],self.query,self.conditions,self.operators,self.result_limit)
            leads=[r for r in leads if within_sites(r["url"],self.sites)]
            if leads:
                self.links.append(dict(provider="catalog-link",scope=url,query=self.query,
                                       status="applied",results=leads))
        result.update(body_chars=len(body), comments_read=len(doc["comments"]),
                      body_sha256=hashlib.sha256(body.encode()).hexdigest())
        signature = tokens(body)
        for other, earlier, digest in self.signatures:
            similarity = len(signature & earlier) / max(1, len(signature | earlier))
            if digest == result["body_sha256"] or (len(signature) >= 20 and similarity >= 0.88):
                result["near_duplicate_of"] = other
                break
        self.signatures.append((url, signature, result["body_sha256"]))
        allowance = min(3600, self.max_chars - self.consumed)
        if "near_duplicate_of" in result:
            allowance = min(allowance, 350)
        excerpts = select_context(doc, self.query, self.conditions, self.conflicts, allowance)
        self.consumed += sum(len(x["text"]) for x in excerpts)
        result.update(passages=excerpts, checks=[])
        if self.conditions or self.conflicts:
            for index, passage in enumerate(excerpts):
                if passage["kind"] == "image":
                    continue
                check = policy(passage["text"], self.conditions, self.conflicts)
                if check["matched_conditions"] or check["conflict_cues"]:
                    result["checks"].append(dict(passage=index, **check))

    def google_first_returned_open(self,candidates):
        if not self.keep_google_leads or len(self.reads)<2 or not any(self.google_leads.values()):
            return None,None
        blocked=getattr(self.transport,"blocked",set())
        if "google" in blocked or "google:web" in blocked:
            return None,None
        def host_key(url):
            return re.sub(r"^(?:www|m)\.","",urlsplit(url).hostname or "")
        blocked_hosts={host_key(r["url"]) for r in self.reads if r["status"] in
                       {"blocked","provider-blocked-earlier","dialog-blocked","dialog-unresolved"}}
        prior=[r for row in self.ledger for r in row["results"] if identity(r["url"]) in self.opened]
        by_key={identity(r["url"]):r for r in candidates}
        terms=set(key_terms(self.query))
        for label in ("verbatim","first-transformed"):
            card=self.google_leads.get(label)
            if not card:
                continue
            candidate=by_key.get(identity(card["url"]))
            if not candidate or host_key(card["url"]) in blocked_hosts or not google_lead_card(card,self.query):
                continue
            signature=tokens(card["title"]+" "+card["snippet"])
            def repeated(previous):
                sample=tokens(previous["title"]+" "+previous["snippet"])
                return (len((signature&sample)-terms)>=5 and
                        len(signature&sample)/max(1,len(signature|sample))>=0.86)
            if any(repeated(previous) for previous in prior):
                continue
            reason="google-first-returned-"+("verbatim" if label=="verbatim" else "transformed")
            return {**candidate,"url":card["url"]},reason
        return None,None

    def next_read(self):
        if len(self.reads) >= self.open_limit or not self.remaining() or self.consumed >= self.max_chars:
            return False
        candidates=[x for x in self.rank() if identity(x["url"]) not in self.opened
                    and "likely-repeat" not in x.get("reasons",[])]
        selection=None
        allow_alternate=True
        if self.intent=="flight":
            candidate,selection=engine_routes.flight_open_candidate(candidates,self.ledger,self.reads,self.operators)
            # Preserve the finite budget for independent sources, including a
            # carrier not yet read, instead of auto-opening a second rendering.
            allow_alternate=False
        elif self.intent in {"vehicle","product"}:
            candidate,selection=engine_routes.market_open_candidate(candidates,self.ledger+self.links,self.reads,
                                                                   self.query,self.intent,self.operators)
            allow_alternate=False
        else:
            candidate,selection=self.google_first_returned_open(candidates)
            if candidate:
                # Do not let a fallback rendering claim the other lead's slot.
                allow_alternate=False
            else:
                candidate=next(iter(candidates),None)
        if not candidate:
            return False
        self.read(candidate["url"],"discovered",allow_alternate=allow_alternate,selection=selection)
        return True

    def execute(self, seed_urls):
        for url in seed_urls:
            self.read(public_url(url), "provided",allow_alternate=not self.read_body)
        for step in range(self.search_limit):
            if not self.remaining():
                break
            # Compare the initial provider/card windows before consuming the
            # limited automatic opens; provided URLs have already run above.
            pending_comparison=self.intent in {"flight","vehicle","product"} and step<=min(2,self.search_limit-1)
            # An alternate rendering may have used both initial opens. Wait
            # until the planned verbatim search before choosing an additional
            # eligible first returned transformed lead; leave fallback timing unchanged.
            wait_for_verbatim=(step==3 and len(self.reads)>=2 and
                               self.google_leads.get("first-transformed") is not None and
                               "verbatim" not in self.google_leads)
            if not pending_comparison and not wait_for_verbatim and (step>=2 or (step and len(self.routes)==1)):
                self.next_read()
            missing = case_state(self.reads, self.conditions)["missing_together"]
            round_no = step + 1 if step and len(self.routes)==1 else step
            base,term=select_query(self.query,self.intent,round_no,self.reads,self.ledger,missing,self.operators,
                                   conflicts=self.conflicts)
            if self.review_seed and step<=1:
                base,term=self.review_seed,None
            blocked=getattr(self.transport,"blocked",set())
            available = [route for route in self.routes
                         if route.split(":", 1)[0] not in blocked and route not in blocked]
            if not available:
                break
            # Leave the first three automatic review paths intact, then use
            # the original query on Google once, if that route still permits it.
            if (self.review_seed and step==3 and "google:web" in available
                    and ("google:web",self.query) not in self.attempted):
                if self.search("google:web",self.query,purpose="verbatim-original"):
                    continue
            start = step % len(available)
            if self.ledger and self.ledger[-1]["status"] in {"blocked","provider-error","unverified","results-unverified","cards-without-direct-results"}:
                last=self.ledger[-1]["provider"]
                start=next((i for i,r in enumerate(available) if r.split(":",1)[0]!=last),start)
            options = available[start:] + available[:start]
            route,proposal,purpose=engine_routes.query_for(self.intent,self.query,step,base,options[0],self.operators,self.explicit)
            if purpose and route in available:
                options=[route]+[r for r in options if r!=route]
                if purpose=="counterexample" and term and term["role"]=="alias":
                    gap=next((word for word in missing if word.casefold() not in proposal.casefold()),None)
                    if gap:
                        proposal+=" "+gap
                base,term=proposal,None
            else:
                purpose=None
            if not any(self.search(route, base, term,purpose) for route in options):
                if not any(self.search(route, self.query) for route in options):
                    break
        while self.next_read():
            pass
        ranked=[] if self.read_body else rerank(self.rank(),self.reads,self.query,self.intent)
        budget = dict(searches_used=len(self.ledger), searches_max=self.search_limit,
                      opens_used=len(self.reads), opens_max=self.open_limit,
                      extra_comment_requests=sum(r.get("comment_attempts",0) for r in self.reads),
                      context_chars=self.consumed, context_chars_max=self.max_chars,
                      elapsed_s=round(time.monotonic() - self.started, 3), seconds_max=self.seconds)
        if self.halted:
            stop = self.halted
        elif not self.remaining():
            stop = "time-budget"
        elif self.consumed >= self.max_chars:
            stop = "context-budget"
        elif len(self.reads) >= self.open_limit:
            stop = "open-budget"
        else:
            stop = "candidates-exhausted"
        failures = [{"stage": stage, "index": n, "status": r["status"]}
                    for stage, entries, ok in [("search", self.ledger, "applied"), ("read", self.reads, "body-read")]
                    for n, r in enumerate(entries) if r["status"] != ok]
        outcome={"mode":"read-body"} if self.read_body else case_state(self.reads,self.conditions)
        if self.control:
            outcome["control"]=self.control
        if not self.read_body:
            clues=[{k: x[k] for k in ("term","role","url","kind","index","line","options") if k in x}
                   for x in observed_terms(self.query,self.reads,self.conditions,self.operators,self.conflicts)
                   if x["role"] in {"alias","counterexample","unconfirmed-alias"}
                   and all(scrub(s)==s for s in [x["term"],*x.get("options",[])])]
            if clues:
                outcome["feedback_observations"]=clues[:12]
        return dict(schema=1, query=scrub(self.query), intent=self.intent, searches=self.ledger, ranked=ranked,
                    catalog_links=self.links,operators=[] if self.read_body else engine_routes.operator_checks(self.operators,self.ledger,self.reads),
                    opens=self.reads, **outcome, budget=budget,
                    stop=stop, failures=failures)


def brief(report):
    """Context for a reader. Keep full diagnostics separately when auditing a run."""
    result={k:v for k,v in report.items() if k not in {"ranked","searches","opens","catalog_links"}}
    result["searches"]=[{**{k:r[k] for k in ("provider","scope","query","status","discovered_from",
                             "actual_scope","actual_mode","candidate_count","feedback_term","feedback_role","credits") if r.get(k) is not None},
                         **({"purpose":"verbatim-original"} if r.get("purpose")=="verbatim-original" else {}),
                         "count":len(r["results"])} for r in report["searches"]]
    result["opens"]=[{k:v for k,v in row.items() if k in {
        "title","url","origin","status","extraction","retry_of","selection","passages","comments_status",
        "body_chars","body","body_range","body_truncated","body_source_may_be_truncated",
        "comment_count","comments_read","comment_pages","comment_stop","missing_comment_parents","images_status","partial_image_crops","checks","near_duplicate_of"}} for row in report["opens"]]
    opened={identity(row["url"]) for row in report["opens"]}
    result["remaining"]=[{"url":r["url"],"title":r["paths"][0].get("title","")}
                         for r in report["ranked"] if identity(r["url"]) not in opened][:3]
    return result


def run(query, transport, *, searches=4, opens=6, routes=None, seconds=90, max_chars=20000,
        result_limit=10, sites=(), seed_urls=(), conditions=(), conflicts=(), intent="general",profile=None,
        exact_first=False,operators=(),read_body=False):
    if read_body:
        seed_urls=tuple(seed_urls)
        if searches!=0 or opens!=1 or len(seed_urls)!=1:
            raise ValueError("--read-body requires one --url, --searches 0 and --opens 1")
        if isinstance(transport,Live) and (transport.images or transport.comment_pages):
            raise ValueError("--read-body excludes extra comments and image capture")
    explicit=bool(routes or sites)
    if sites and not routes and intent in engine_routes.COMPARISON:
        routes=("google:web","naver:integrated")
    automatic = not routes and not sites and not exact_first
    if profile and not routes and not read_body:
        if __package__:
            from .engine_audit import prioritize
        else:
            from engine_audit import prioritize
        routes = prioritize(default_routes(intent),intent,profile)
    routes = tuple(dict.fromkeys(routes or default_routes(intent)))
    if intent not in engine_routes.INTENTS or any(not word.strip() or scrub(word)!=word for word in (query,*conditions,*conflicts,*operators)):
        raise ValueError("provide a public non-empty query and conditions")
    if not all(public_url(url) and within_sites(public_url(url), sites) for url in seed_urls):
        raise ValueError("invalid or out-of-scope seed URL")
    if not 1 <= result_limit <= 20 or not 0<=searches<=20 or not 0<=opens<=20 or not 0<max_chars<=80000 or not 0 < seconds <= 300:
        raise ValueError("invalid budget")
    job = Research(query, transport, searches=searches, opens=opens, routes=routes, seconds=seconds,
                   max_chars=max_chars, result_limit=result_limit, sites=sites, conditions=conditions,
                   conflicts=conflicts, intent=intent,read_body=read_body)
    job.operators=tuple(dict.fromkeys(operators))
    job.explicit=explicit
    if isinstance(transport,Live):
        transport.collect_links=not read_body and intent in engine_routes.COMPARISON
        if read_body:
            transport.referrals.clear()
    if (automatic and intent=="firsthand" and searches>=2 and re.search(r"[가-힣]",query)
            and not re.search(r"""후기|경험담|사용기|체험기|["'/:+]|(?:^|\s)-""",query)):
        job.review_seed=query+" 후기"
        job.keep_google_leads=opens>2 and not (profile or seed_urls or operators)
    try:
        result = job.execute(seed_urls)
    finally:
        cleanup = transport.close()
    if cleanup:
        result["cleanup"] = cleanup.get("status", "unverified")
        if result["cleanup"]=="user-control":
            result["stop"]="user-control"
            detail=control_detail(cleanup,transport.space if isinstance(transport,Live) else None)
            if "control" not in result or detail["ownership"]!="unknown":
                result["control"]=detail
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("query")
    p.add_argument("--intent", choices=engine_routes.INTENTS, default="general")
    p.add_argument("--operator",action="append",default=[],help="reserve a catalog search per identified operator")
    p.add_argument("--route",action="append",choices=ROUTES)
    p.add_argument("--cafe", help="numeric Naver Cafe ID, title and comment searches")
    p.add_argument("--cafe-mode", action="append", choices=("title", "comments", "all"),
                   help="requested in-cafe mode, default title and comments as separate searches")
    p.add_argument("--gallery", help="DC Inside minor gallery ID, title and body")
    p.add_argument("--images", type=int, choices=range(0,13), default=0, metavar="N",
                   help="read up to N article images per original with local OCR (0-12)")
    p.add_argument("--comment-pages", type=int, choices=range(6), default=0,metavar="N",
                   help="try up to N additional public comment views per original (0-5)")
    p.add_argument("--site",action="append",default=[])
    p.add_argument("--url",action="append",default=[])
    p.add_argument("--condition",action="append",default=[])
    p.add_argument("--conflict",action="append",default=[])
    p.add_argument("--searches",type=int,default=4)
    p.add_argument("--opens",type=int,default=6)
    p.add_argument("--seconds",type=float,default=90)
    p.add_argument("--max-chars",type=int,default=20000)
    p.add_argument("--read-body",action="store_true",
                   help="read one supplied public article body without search, excerpts, comments or OCR")
    p.add_argument("--replay",type=Path)
    p.add_argument("--profile",type=Path,help="local aggregate from engine_audit.py --profile")
    p.add_argument("--exact-first",action="store_true",help="issue the supplied phrase unchanged before variants")
    p.add_argument("--brief",action="store_true",help="emit a compact reading packet on stdout")
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    if a.read_body and (a.searches!=0 or a.opens!=1 or len(a.url)!=1 or not a.max_chars):
        p.error("--read-body requires one --url, --searches 0, --opens 1 and positive --max-chars")
    if a.read_body and (a.images or a.comment_pages):
        p.error("--read-body excludes --images and --comment-pages above zero")
    if not a.query.strip() or not 0<=a.searches<=20 or not 0<=a.opens<=20 or not 0<a.seconds<=300 or not 0<=a.max_chars<=80000:
        p.error("invalid query or budget")
    if any(not re.fullmatch(r"(?:[A-Za-z0-9-]+\.)+[A-Za-z0-9-]+(?:/[\w./%~-]*)?",site) for site in a.site):
        p.error("use --site with a public hostname and optional path")
    if a.cafe_mode and not a.cafe:
        p.error("--cafe-mode requires --cafe")
    if a.cafe and not re.fullmatch(r"[1-9][0-9]{0,11}", a.cafe):
        p.error("use a numeric cafe ID")
    if a.gallery and not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,49}", a.gallery):
        p.error("invalid gallery ID")
    if a.output and a.output.exists():
        p.error("output already exists")
    routes = list(a.route or ())
    if a.cafe:
        modes = {"title": "SUBJECT", "comments": "COMMENT", "all": "ARTICLE_COMMENT"}
        routes[:0] = ["naver-cafe:" + a.cafe + ":" + modes[m]
                      for m in (a.cafe_mode or ("title", "comments"))]
    if a.gallery:
        routes.insert(0, "dcinside:" + a.gallery)
    try:
        transport=Replay(json.loads(a.replay.read_text(encoding="utf-8-sig"))) if a.replay else Live(images=a.images,comment_pages=a.comment_pages)
        profile=json.loads(a.profile.read_text(encoding="utf-8-sig")) if a.profile and not a.read_body else None
        result=run(a.query,transport,searches=a.searches,opens=a.opens,seconds=a.seconds,max_chars=a.max_chars,
                   routes=routes,intent=a.intent,sites=a.site,seed_urls=a.url,conditions=a.condition,conflicts=a.conflict,
                   profile=profile,exact_first=a.exact_first,operators=a.operator,read_body=a.read_body)
        content=json.dumps(result,ensure_ascii=False,indent=2)+"\n"
        if a.output:
            with a.output.open("x",encoding="utf-8") as output:
                output.write(content)
        if not a.output or a.brief:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stdout.write(json.dumps(brief(result),ensure_ascii=False,separators=(",",":"))+"\n" if a.brief else content)
    except (OSError,ValueError,TypeError,KeyError) as exc:
        p.exit(2,f"engine input/output error ({type(exc).__name__})\n")


if __name__=="__main__":
    main()
