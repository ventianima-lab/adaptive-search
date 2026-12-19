"""New independent 2-search/2-open trials with a 20 s request-wait budget.

Compatible with run.py case input and private seal/selection/blind packet
formats. Browser calls use the engine's native subprocess timeout; Tavily HTTP
runs in its own timeout-bounded subprocess. Actual elapsed request wait is
charged, and late output is discarded. Subprocess creation or cleanup can
extend local wall time; remote cancellation is not presumed. Cleanup never
reopens a search or article and is reported separately from the request budget.
No network is used by --help. Optional Tavily requires separately verified
*included* credits and an account-level no-overage limit before enabling it.
"""
from __future__ import annotations

import argparse
from collections import Counter
import importlib
import json
import math
import os
from pathlib import Path
import random
import secrets
import subprocess
import sys
import time
from types import SimpleNamespace
import urllib.error

import run as reference


N=2
LIMIT=10
SECONDS=20.0
ORIGIN=".adaptive-timed-v1"
MARKER=b"adaptive-search independent timed runner v1\n"
METHODS=tuple(reference.ENGINES)
HALT={"blocked","timeout","user-control","dialog-blocked","dialog-unresolved","browser-unavailable",
      "browser-adapter-error","navigation-or-render-error"}
GLOBAL_HALT={"user-control","dialog-unresolved","browser-unavailable","cleanup-unconfirmed"}


class TimedStateError(ValueError):
    """A fixed, non-sensitive operational blocker safe for CLI output."""


def credited(raw):
    usage=raw.get("usage")
    value=usage.get("credits") if isinstance(usage,dict) else None
    if type(value) is int and value>=0:
        return value
    if type(value) is float and math.isfinite(value) and value>=0:
        return value
    return None


def tavily_subprocess(query,timeout,worker=None):
    """A socket timeout is not a wall deadline; isolate the whole API call."""
    try:
        selected=Path(worker).resolve() if worker is not None else Path(__file__).resolve()
        result=subprocess.run([sys.executable,"-B",str(selected),"--_tavily-worker"],
                              input=json.dumps({"query":query,"timeout":timeout}),encoding="utf-8",
                              capture_output=True,timeout=timeout,
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if result.returncode:
            return {"status":"provider-error"}
        reply=json.loads(result.stdout)
        return reply if isinstance(reply,dict) else {"status":"provider-error"}
    except subprocess.TimeoutExpired:
        return {"status":"timeout"}
    except (OSError,ValueError):
        return {"status":"provider-error"}


def tavily_worker():
    from tavily_search import search
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        request=json.load(sys.stdin)
        query,timeout=request["query"],request["timeout"]
        if not isinstance(query,str) or not query.strip() or type(timeout) not in (float,int) or not 0<timeout<=SECONDS:
            raise ValueError("invalid isolated request")
        result=search(query,depth="basic",limit=LIMIT,timeout=timeout,snippets=True)
    except urllib.error.HTTPError as e:
        result={"status":"provider-error","http_status":e.code}
    except TimeoutError:
        result={"status":"timeout"}
    except (OSError,ValueError,KeyError,TypeError):
        result={"status":"provider-error"}
    print(json.dumps(result,ensure_ascii=True))


class IncludedCredits:
    """Caller attests included quota and an effective provider no-overage cap."""
    def __init__(self,remaining=0):
        if type(remaining) is not int or remaining<0:
            raise ValueError("expected nonnegative verified included Tavily credits")
        self.remaining=remaining
        self.in_case=0

    def begin_case(self):
        self.in_case=0

    def reserve(self):
        if self.remaining<=0 or self.in_case>=2:
            return False
        self.remaining-=1  # never refund a timeout or missing usage
        self.in_case+=1
        return True


class BlindPackets:
    def __init__(self,api):
        self.api=api
        self.bodies={}

    def packet(self,identity,body):
        clean=reference.clean_body(body,self.api)
        if not clean:
            return None
        key=(identity,reference.digest(clean))
        if key not in self.bodies:
            self.bodies[key]={"id":secrets.token_hex(8),"body":clean}
        return self.bodies[key]["id"]


class TimedArm:
    """Isolated transport, hard per-request deadlines, no shared response cache."""
    def __init__(self,api,live,packet_store,quota,restricted,denied_articles,*,
                 clock=time.monotonic,tavily=None):
        self.s=SimpleNamespace(api=api,live=live)
        self.refs={}
        self.blocked=set(restricted)
        self.restricted=restricted
        self.denied_articles=denied_articles
        self.queries=[]
        self.reads=[]
        self.elapsed=0.0
        self.stop=None
        self.physical=Counter()
        self.credits=0
        self.tavily_reserved=0
        self.tavily_usage_unknown=0
        self.packets=packet_store
        self.quota=quota
        self.clock=clock
        # The actual capture uses modules from the frozen sibling directory,
        # including this worker script. Tests may pass a pure transport.
        worker=Path(api.__file__).resolve().with_name("timed.py")
        self.tavily=tavily or (lambda query,left:tavily_subprocess(query,left,worker))
        self.seen=set()
        self.cleanup="not-attempted"

    def allowance(self,timeout):
        return max(0.0,min(float(timeout),SECONDS-self.elapsed))

    def _request(self,name,timeout,call):
        left=self.allowance(timeout)
        if self.stop or left<=0:
            if not self.stop:
                self.stop="timeout"
            return {"status":self.stop},0.0
        self.physical[name]+=1
        begin=self.clock()
        try:
            raw=call(left)
            if not isinstance(raw,dict) or not isinstance(raw.get("status"),str):
                raw={"status":"browser-adapter-error" if name!="tavily" else "provider-error"}
        except (TimeoutError,subprocess.TimeoutExpired):
            raw={"status":"timeout"}
        except (OSError,ValueError,KeyError,TypeError):
            raw={"status":"browser-adapter-error" if name!="tavily" else "provider-error"}
        delay=max(0.0,self.clock()-begin)
        self.elapsed+=delay
        status=raw["status"]
        payment=credited(raw) if name=="tavily" else None
        if payment is not None:
            self.credits+=payment
        denied=status in {"blocked","dialog-blocked"} or raw.get("http_status") in {401,403,429}
        if delay>=left:
            # Do not emit late observations, including search cards/referrals.
            # Preserve only control/blocker status and already-incurred cost.
            raw={k:raw[k] for k in ("http_status","usage") if k in raw}
            raw["status"]=status if status in GLOBAL_HALT or denied else "timeout"
            status=raw["status"]
        if status in HALT or denied:
            self.stop=status
        if raw.get("http_status") in {401,403,429}:
            self.stop="blocked"
        if denied and name!="open":
            self.restricted.add(name)
            self.blocked.add(name)
        if name=="tavily" and payment is not None and payment>1:
            self.quota.remaining=0
            self.stop="tavily-budget-unverified"
            raw={"status":self.stop,"usage":{"credits":payment}}
        elif name=="tavily" and payment is None:
            # Consumption is unknown. Do not retry or use the remaining quota.
            self.tavily_usage_unknown+=1
            self.quota.remaining=0
            self.stop=self.stop or "tavily-usage-unverified"
        return raw,delay

    def search(self,provider,scope,query,limit=LIMIT,timeout=SECONDS):
        def empty(status):
            return dict(provider=provider,scope=scope,query=query,results=[],status=status,
                        elapsed_s=0.0,credits=None)
        if self.stop:
            return empty(self.stop)
        if len(self.queries)>=N:
            return empty("search-budget")
        if limit!=LIMIT or provider not in {"google","naver","tavily"}:
            # No unbounded arbitrary APIs, no unintended extra services.
            raise ValueError("unsupported timed search request")
        api,live=self.s.api,self.s.live
        if api.scrub(query)!=query:
            raise ValueError("only public queries may be submitted")
        key=(provider,scope,query)
        if key in self.seen:
            return empty("not-retried")
        if self.allowance(timeout)<=0:
            self.stop="timeout"
            return empty(self.stop)
        self.seen.add(key)
        if provider in self.restricted:
            rec=empty("provider-blocked-earlier")
            self.stop=rec["status"]
            self.queries.append(rec)
            return rec
        if provider=="tavily" and (not os.getenv("TAVILY_API_KEY") or not self.quota.reserve()):
            rec=empty("tavily-included-unverified")
            self.stop=rec["status"]
            self.queries.append(rec)
            return rec
        live.referrals={}
        if provider=="tavily":
            self.tavily_reserved+=1
            raw,delay=self._request(provider,timeout,lambda left:self.tavily(query,left))
        else:
            raw,delay=self._request(provider,timeout,lambda left:live.search(provider,scope,query,LIMIT,left))
        cards=[]
        seen=set()
        if raw["status"]=="applied":
            for row in (raw.get("results") or [])[:LIMIT]:
                card=reference.clean_card(row,api)
                if not card or (identity:=api.identity(card["url"])) in seen:
                    continue
                seen.add(identity)
                cards.append(card)
                if card["url"] in live.referrals:
                    self.refs.setdefault(card["url"],live.referrals[card["url"]])
        rec=dict(provider=provider,scope=scope,query=query,results=cards,
                 status="results-unverified" if raw["status"]=="applied" and not cards else raw["status"],
                 elapsed_s=round(delay,4),credits=credited(raw))
        if raw.get("http_status"):
            rec["http_status"]=raw["http_status"]
        self.queries.append(rec)
        return rec

    def open(self,url,timeout=SECONDS):
        api,live=self.s.api,self.s.live
        if self.stop or len(self.reads)>=N:
            return {"status":self.stop or "open-budget"}
        clean=api.public_url(url)
        if not clean:
            return {"status":"invalid-url"}
        article=api.identity(clean)
        key=("open",article)
        if key in self.seen:
            return {"status":"not-retried"}
        if self.allowance(timeout)<=0:
            self.stop="timeout"
            return {"status":self.stop}
        self.seen.add(key)
        if article in self.denied_articles:
            self.stop="blocked"
            self.reads.append(dict(url=clean,status="blocked",elapsed_s=0.0))
            return {"status":"blocked"}
        live.referrals=self.refs.copy()
        raw,delay=self._request("open",timeout,lambda left:live.open(clean,left))
        if raw["status"] in {"blocked","dialog-blocked"}:
            self.denied_articles.add(article)
        doc=api.parse_document(raw,clean)
        rec=dict(url=clean,status=doc["status"],elapsed_s=round(delay,4))
        if doc["status"]=="body-read":
            packet=self.packets.packet(article,doc["body"])
            if packet:
                rec.update(packet=packet,body_chars=len(doc["body"]))
            else:
                rec["status"]="body-unverified"
                raw={"status":"body-unverified"}
        self.reads.append(rec)
        return raw

    def close(self):
        # reference.run_arm hands ownership back here; end_arm does the one
        # actual cleanup after the arm trace is collected.
        return None

    def end_arm(self):
        if self.stop=="user-control" or self.s.live.failure=="user-control":
            self.stop="user-control"
            self.cleanup="user-control"
            return
        try:
            reply=self.s.live.close()
            self.cleanup=reply.get("status","cleanup-unconfirmed")
        except (OSError,ValueError,TypeError,AttributeError,TimeoutError):
            self.cleanup="cleanup-unconfirmed"
        if self.cleanup not in {"finished","not-used"}:
            self.stop="user-control" if self.cleanup=="user-control" else "cleanup-unconfirmed"

    def report(self):
        return dict(searches=self.queries,opens=self.reads,elapsed_s=round(self.elapsed,4))


def capture(case,api,previous,quota,restricted,denied_articles,*,arm_class=TimedArm):
    """Call existing arm policies with independent, sequential, uncached Live."""
    quota.begin_case()
    order=list(METHODS)
    random.Random(case["id"]).shuffle(order)
    packets=BlindPackets(api)
    traces={}
    calls=Counter()
    credits=0
    reserved=0
    usage_unknown=0
    hard_stop=None
    for name in order:
        live=api.Live(images=0,comment_pages=0)
        arm=arm_class(api,live,packets,quota,restricted,denied_articles)
        try:
            trace=reference.run_arm(name,case,arm,previous)
        finally:
            arm.end_arm()
        trace["cleanup"]=arm.cleanup
        if arm.stop:
            trace["stop"]=arm.stop
        traces[name]=trace
        calls.update(arm.physical)
        credits+=arm.credits
        reserved+=arm.tavily_reserved
        usage_unknown+=arm.tavily_usage_unknown
        if arm.stop in GLOBAL_HALT:
            hard_stop=arm.stop
            break
    return dict(case=case,arms=traces,physical_calls=calls,credits=credits,blocked=sorted(restricted),
                blocked_articles=sorted(denied_articles),bodies=list(packets.bodies.values()),
                hard_stop=hard_stop,tavily_remaining=quota.remaining,tavily_reserved=reserved,
                tavily_usage_unknown=usage_unknown)


def input_sources():
    tools=Path(__file__).resolve().parent
    sources={name:reference.ROOT/"scripts"/name for name in reference.DEPENDENCIES}
    sources.update({name:tools/name for name in ("run.py","score.py","publish.py","timed.py","protocol.md")})
    return sources


def previous_bytes():
    # Same reference revision as the existing comparison; in tests inject
    # synthetic bytes instead. This is a read, never a checkout or mutation.
    return subprocess.check_output(["git","show",reference.BASE+":scripts/search_run.py"],cwd=reference.ROOT)


def frozen_snapshot(folder,case_digest,included,*,sources=None,baseline=previous_bytes):
    """Create/resume only this format, verifying active and frozen bytes."""
    sources=input_sources() if sources is None else sources
    origin=folder/ORIGIN
    new=not folder.exists()
    if new:
        folder.mkdir(parents=True,exist_ok=False)
    elif not origin.is_file() or origin.is_symlink() or origin.read_bytes()!=MARKER:
        raise TimedStateError("refusing directory not created by timed.py")
    frozen=folder/"frozen"
    manifest_path=folder/"manifest.json"
    meta=dict(mode="timed-independent-request-wait-v1",base=reference.BASE,cases=case_digest,
              tavily_included=included,tavily_per_case=2,limit=LIMIT,searches=N,opens=N,request_seconds=SECONDS)
    active={name:reference.digest(path.read_bytes()) for name,path in sources.items()}
    if "timed.py" not in active or "run.py" not in active or "protocol.md" not in active:
        raise ValueError("incomplete timed snapshot")
    if new:
        with origin.open("xb") as f:
            f.write(MARKER)
        frozen.mkdir()
        for name,path in sources.items():
            (frozen/name).write_bytes(path.read_bytes())
        (frozen/"previous.py").write_bytes(baseline())
        actual={name:reference.digest((frozen/name).read_bytes()) for name in sources}
        if active!=actual:
            raise ValueError("runtime changed during snapshot")
        actual["previous.py"]=reference.digest((frozen/"previous.py").read_bytes())
        reference.save(manifest_path,dict(**meta,protocol=active["protocol.md"],files=actual,
            started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())))
    elif not manifest_path.is_file():
        raise TimedStateError("snapshot was interrupted; choose a new directory")
    manifest=reference.load(manifest_path)
    if any(manifest.get(k)!=v for k,v in meta.items()) or manifest.get("protocol")!=active["protocol.md"]:
        raise TimedStateError("case input or timed settings changed")
    files=manifest["files"]
    if set(files)!=set(active)|{"previous.py"} or any(files[k]!=v for k,v in active.items()):
        raise TimedStateError("active timed or reference runtime changed; use a new trial")
    if any(files[k]!=reference.digest((frozen/k).read_bytes()) for k in files):
        raise TimedStateError("frozen runtime changed; use a new trial")
    return frozen


def settle_case(path,saved,approved):
    """Retain the original stopped record; fill only never-run arms."""
    if saved.get("hard_stop")!="user-control":
        raise TimedStateError("interruption is not a user-control handoff; refusing automatic retry")
    digest=reference.digest(path.read_bytes())
    receipt=path.with_suffix(".settled.json")
    note={"record":digest,"settlement":"user-control-skipped-missing-arms"}
    if receipt.is_file():
        if reference.load(receipt)!=note:
            raise TimedStateError("settlement no longer matches the partial record")
    elif not approved:
        raise TimedStateError("user-control interrupted a question; explicit settlement required")
    else:
        reference.save(receipt,note)
    arms=dict(saved["arms"])
    for name in METHODS:
        if name not in arms:
            empty=dict(searches=[],opens=[],elapsed_s=0.0,stop="not-run-after-user-control",cleanup="not-used")
            if name=="engine":
                empty.update(context_chars=0,ranked=[])
            arms[name]=empty
    return dict(saved,arms=arms,settlement=note["settlement"])


def cli(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("casefile",type=Path)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--sha256",required=True)
    parser.add_argument("--through",type=int)
    parser.add_argument("--tavily-included",type=int,default=0,
                        help="preverified total included credits, no overage, at most two per case (default off)")
    parser.add_argument("--settle-user-control",type=int,metavar="CASE_NUMBER",
                        help="keep this stopped case, mark missing arms unrun and resume later cases without retry")
    args=parser.parse_args(argv)
    try:
        source,dst=args.casefile.resolve(),args.folder.resolve()
        data=source.read_bytes()
        case_digest=reference.digest(data)
        if args.sha256.casefold()!=case_digest:
            raise ValueError("unrecognized input digest")
        cases=json.loads(data.decode("utf-8-sig"))
        if not cases or len({c["id"] for c in cases})!=len(cases):
            raise ValueError("expected unique nonempty cases")
        if args.through is not None and not 1<=args.through<=len(cases):
            raise ValueError("invalid through limit")
        if not 0<=args.tavily_included<=2*len(cases):
            raise TimedStateError("total Tavily allowance cannot exceed two included credits per question")
        if args.settle_user_control is not None:
            if not 1<=args.settle_user_control<=(args.through or len(cases)):
                raise TimedStateError("choose a stopped question in this run")
            if not (dst/ORIGIN).is_file():
                raise TimedStateError("only a separate existing timed trial can contain a handoff")
        frozen=frozen_snapshot(dst,case_digest,args.tavily_included)
        if (dst/"seal.json").exists():
            raise ValueError("this timed trial has already been sealed")
        sys.path.insert(0,str(frozen))
        api=importlib.import_module("engine")
        previous=importlib.import_module("previous")
        if any(Path(m.__file__).resolve().parent!=frozen for m in (api,previous)):
            raise ValueError("runtime import did not use frozen modules")
        for c in cases:
            if c["query"]!=api.scrub(c["query"]) or c["channel"] not in {"blog","cafe"}:
                raise ValueError("case contains an invalid query or scope")
            reference.old_next(previous,c,{"results":[],"status":"applied"})
        restricted=set()
        denied_articles=set()
        quota=IncludedCredits(args.tavily_included)
        records=[]
        dest=dst/"private"
        dest.mkdir(exist_ok=True)
        if args.settle_user_control is not None:
            chosen=dest/f"{args.settle_user_control:03d}.json"
            if not chosen.is_file() or reference.load(chosen).get("hard_stop")!="user-control":
                raise TimedStateError("selected question has no recorded user-control handoff")
        for index,case in enumerate(cases,1):
            if args.through and index>args.through:
                break
            path=dest/f"{index:03d}.json"
            inflight=path.with_suffix(".inflight")
            if path.is_file():
                saved=reference.load(path)
                if saved["case"]!=case:
                    raise TimedStateError("different case; refusing automatic retry")
                if saved.get("hard_stop"):
                    saved=settle_case(path,saved,index==args.settle_user_control)
                restricted.update(saved["blocked"])
                denied_articles.update(saved["blocked_articles"])
                balance=saved["tavily_remaining"]
                if type(balance) is not int or not 0<=balance<=quota.remaining:
                    raise ValueError("invalid saved quota")
                quota.remaining=balance
            else:
                try:
                    with inflight.open("xb") as flag:
                        flag.write(b"attempt may have started; do not replay automatically\n")
                except FileExistsError as e:
                    raise TimedStateError("uncertain preceding attempt; refusing automatic retry") from e
                saved=capture(case,api,previous,quota,restricted,denied_articles)
                reference.save(path,saved)
                print("recorded",index,"of",len(cases),flush=True)
                if saved.get("hard_stop")=="user-control":
                    raise TimedStateError(f"user-control handoff at case {index}; partial record preserved")
                if saved.get("hard_stop"):
                    raise TimedStateError("browser or cleanup interrupted the trial; partial record preserved")
            records.append(saved)
        if len(records)==len(cases):
            reference.seal(dst,records)
    except TimedStateError as error:
        parser.exit(2,str(error)+"\n")
    except (OSError,ValueError,KeyError,TypeError,ImportError,AttributeError,AssertionError,subprocess.SubprocessError) as error:
        # Never report query, file paths, provider parameters or auth data here.
        parser.exit(2,f"timed trial stopped ({type(error).__name__})\n")


if __name__=="__main__":
    if sys.argv[1:]==["--_tavily-worker"]:
        tavily_worker()
    else:
        cli()
