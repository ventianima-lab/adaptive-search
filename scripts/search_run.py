"""Replay verified result lists, retain discovery paths and audit evidence (no network)."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


def source_key(url):
    """Collapse known article aliases only. Other query strings and fragments survive."""
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise ValueError("expected a public HTTP(S) source URL")
    host = u.hostname.lower()
    query = parse_qs(u.query)
    if host == "m.dcinside.com":
        match = re.fullmatch(r"/board/([\w-]+)/(\d+)/?", u.path)
        if match:
            return "dc:" + ":".join(match.groups())
    if host == "gall.dcinside.com" and u.path.rstrip("/") in (
        "/board/view", "/mgallery/board/view", "/mini/board/view"
    ):
        board = query.get("id", [""])[0]
        number = query.get("no", [""])[0]
        if re.fullmatch(r"[\w-]+", board) and number.isdecimal():
            return f"dc:{board}:{number}"
    if host in ("blog.naver.com", "m.blog.naver.com"):
        match = re.fullmatch(r"/([\w.-]+)/(\d+)/?", u.path)
        if match:
            return "naver-blog:" + ":".join(match.groups())
        if u.path.lower() in ("/postview.nhn", "/postview.naver"):
            blog = query.get("blogId", [""])[0]
            post = query.get("logNo", [""])[0]
            if re.fullmatch(r"[\w.-]+", blog) and re.fullmatch(r"[0-9]+", post):
                return f"naver-blog:{blog}:{post}"
    if host in ("cafe.naver.com", "m.cafe.naver.com"):
        match = re.fullmatch(r"/(?:ca-fe/(?:web/)?|f-e/)?cafes/(\d+)/articles/(\d+)/?", u.path)
        if match:
            return "naver-cafe:" + ":".join(match.groups())
    return url


# Title cues choose which public document to open. Only its contents can establish authorship.
PERSONAL = re.compile(
    r"했더니|해봤|해보니|했는데|됐어요|갔어요|졌어요|졌는데요|겪었습니다|되더라|"
    r"했어요|했습니다|했다(?![가-힣])|받아\s*본|받아\s*봤|받았(?:다(?![가-힣])|어요|습니다)|"
    r"(?:일|주|달|개월|년)\s*만에\s*(?:다시|또)|더라구|더라고|같더니|겪은|겪었|"
    r"경험담|실사용기|사용기|내돈내산|나만.{0,12}(?:그런|이런)|"
    r"\b(?:my|I (?:had|tried|fixed|replaced))\b", re.I)
ACTION_WORDS = r"교체|교환|수리|수선|복구|실패|재발|사용|해결|방문|반품|환불|신청|이용|수령|대여|대출|체험"
NAMED_ACTION = re.compile(ACTION_WORDS)
EVENT_REVIEW = re.compile(rf"(?:{ACTION_WORDS}).{{0,12}}(?:후기|경험|기록)")


SERVICE_GUIDE = re.compile(
    r"(?:신청|접수|이용|서비스)\s*안내|필요한 경우|주의사항|자주 묻는 질문|"
    r"(?:받는|하는|고르는)\s*법\b|해야 할 일|(?:수리|교체|교환|신청|예약|해결)\s*(?:방법|순서|시기)|"
    r"(?:성공|예약|예매)\s*꿀팁|전\s*확인할\s*\d+가지|"
    r"전\s*\d+\s*(?:곳|가지|개|단계|항목)\s*(?:확인|점검)|"
    r"입문\s*[,，:]|후기\s*(?:모음|요약)")
PROMOTIONAL_LISTING = re.compile(r"(?:지금\s*(?:주문|예약|신청)|(?:구매|예약)\s*(?:문의|상담)|(?:한정|즉시)\s*할인)")
FIRST_EXPERIENCE = re.compile(r"(?<!\w)(?:첫(?!째)|처음)")
EXPLICIT_GUIDE = re.compile(r"가이드|튜토리얼|체크리스트|사용법")
FIRST_EXPERIENCE_BONUS = 0.5


def firsthand_priority(path, topic_terms, subject_terms):
    title = path.get("title", "").casefold()
    prior = 1 / math.log2(path["rank"] + 1)
    if not relevant_title(title, topic_terms, subject_terms):
        return prior, "source_rank"
    if subject_terms:
        prior += 0.5
    cue = firsthand_cue(title, topic_terms)
    if cue == "reported_event":
        return prior + 1.4, cue
    if cue == "personal_wording":
        return prior + 0.95, cue
    if cue == "service_guidance":
        return prior - 0.65, cue
    if cue == "topic_review":
        return prior + 0.55, cue
    return prior, "subject_match" if subject_terms else "source_rank"


def relevant_title(title, topic_terms, subject_terms):
    return bool(title.strip()) and all(
        not terms or any(term.casefold() in title for term in terms)
        for terms in (topic_terms, subject_terms)
    )


def firsthand_cue(title, topic_terms):
    personal = PERSONAL.search(title)
    if not personal and (SERVICE_GUIDE.search(title) or PROMOTIONAL_LISTING.search(title)):
        return "service_guidance"
    if EVENT_REVIEW.search(title):
        return "reported_event"
    if personal:
        return "personal_wording"
    # A review marker attached to a task term helps with compact titles across domains.
    if any(re.search(re.escape(term.casefold()) + r"[\s/·&+–-]*후기", title)
           for term in topic_terms):
        return "topic_review"
    return None


def alternative_terms(record, field):
    values = record.get(field, [])
    if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError(f"{field} must be a list of nonempty alternative strings")
    return values


def plan_followup(record):
    """Choose how to spend a second search after an observed Google first page."""
    if not isinstance(record, dict):
        raise ValueError("expected a JSON object")
    query = record["query"]
    rows = record["results"]
    required_channel = record.get("required_channel", "")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a nonempty string")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("results must be a list of result objects")
    if not isinstance(required_channel, str):
        raise ValueError("required_channel must be a string")
    terms = alternative_terms(record, "topic_terms")
    subjects = alternative_terms(record, "subject_terms")
    if required_channel.strip():
        return dict(use_broad_google=False, query=None, reason="required_channel")

    relevant, reviews, guides = set(), set(), set()
    for row in rows:
        title = row.get("title")
        if not isinstance(title, str):
            continue
        title = title.casefold()
        if not relevant_title(title, terms, subjects):
            continue
        key = source_key(row["url"])
        relevant.add(key)
        cue = firsthand_cue(title, terms)
        if cue == "service_guidance":
            guides.add(key)
        elif cue:
            reviews.add(key)

    if len(guides) * 2 > len(relevant):
        reason = "advice_dominates"
    elif len(reviews - guides) < 2:
        reason = "sparse_firsthand"
    else:
        return dict(use_broad_google=False, query=None, reason="rich_firsthand")

    query = query.strip()
    suffix = re.search(r"(?<!\S)(경험담|후기)$", query)
    if suffix:
        replacement = "경험담" if suffix[0] == "후기" else "후기"
        query = " ".join(part for part in (query[:suffix.start()].rstrip(), replacement) if part)
    else:
        query += " 후기"
    return dict(use_broad_google=True, query=query, reason=reason)


def planned_google_seed(searches, terms, subjects, required_channel):
    """Keep a plausible organic #1 when the observed second query matches the broad plan."""
    if len(searches) != 2:
        return None
    seed, followup = searches
    if any(s["provider"] != "google" or s["status"] != "applied" for s in searches):
        return None
    if seed.get("scope", "") != followup.get("scope", ""):
        return None
    first = seed["results"][0]
    title = first.get("title")
    if first["rank"] != 1 or not isinstance(title, str):
        return None
    title = title.casefold()
    cue = firsthand_cue(title, terms)
    if not relevant_title(title, terms, subjects) or cue == "service_guidance":
        return None
    if not cue and not NAMED_ACTION.search(title):
        return None
    plan = plan_followup(dict(query=seed["query"], results=seed["results"],
                              topic_terms=terms, subject_terms=subjects, required_channel=required_channel))
    if plan["use_broad_google"] and plan["query"] == followup["query"]:
        return source_key(first["url"])
    return None


def experience_title(title, terms, subjects):
    return relevant_title(title, terms, subjects) and not (
        SERVICE_GUIDE.search(title) or EXPLICIT_GUIDE.search(title) or PROMOTIONAL_LISTING.search(title)
    )


def first_experience_match(title, terms, subjects):
    return (FIRST_EXPERIENCE.search(title) and experience_title(title, terms, subjects)
            and firsthand_cue(title, terms))


def rich_first_experience_seed(searches, terms, subjects, required_channel):
    """Enable qualifier scoring only when the seed has two credible distinct paths."""
    if not searches or not terms or required_channel.strip():
        return None
    seed = searches[0]
    if seed["provider"] != "google" or seed["status"] != "applied" or not FIRST_EXPERIENCE.search(seed["query"]):
        return None
    rows = seed["results"]
    first = rows[0]
    title = (first.get("title") or "").casefold() if isinstance(first.get("title"), str) else ""
    if first["rank"] != 1 or not PERSONAL.search(title) or not experience_title(title, terms, subjects):
        return None
    first_key = source_key(first["url"])
    for row in rows[1:3]:
        title = row.get("title")
        if (row["rank"] <= 3 and source_key(row["url"]) != first_key and isinstance(title, str)
                and first_experience_match(title.casefold(), terms, subjects)):
            plan = plan_followup(dict(query=seed["query"], results=rows, topic_terms=terms, subject_terms=subjects))
            if plan["reason"] == "rich_firsthand":
                return (seed["provider"], seed["query"], seed.get("scope", "")), first_key
            return None
    return None


def read_priority(path, terms, subjects, first_experience_seed, key):
    priority, reason = firsthand_priority(path, terms, subjects)
    if first_experience_seed:
        seed_identity, first_key = first_experience_seed
        path_identity = (path["provider"], path["query"], path["scope"])
        if (key != first_key and (path_identity != seed_identity or path["rank"] <= 3)
                and first_experience_match(path.get("title", "").casefold(), terms, subjects)):
            return priority + FIRST_EXPERIENCE_BONUS, "first_experience_match"
    return priority, reason


# Feedback uses whole observed tokens so punctuation inside a technical name survives.
FEEDBACK_WORD = re.compile(r"[a-zA-Z0-9가-힣]+(?:[-_][a-zA-Z0-9가-힣]+)*(?:\+\+|#)?|[vV]\d+(?:\.\d+)+")
FEEDBACK_SEPARATOR = re.compile(r"""[,;!?()[\]{}<>"'`“”‘’·。，、]+""")
FEEDBACK_OPERATOR = re.compile(r"[/\\@:=|&%*]")
FEEDBACK_CREDENTIAL = re.compile(r"(?<![a-z0-9])(?:gh[pousr]_|github_pat_|tvly-|sk-)", re.I | re.ASCII)
FEEDBACK_STOP_WORDS = frozenset("""
    about after again all also am an and any are as at be been before being both but by can
    click clickbait could did do does done each for from get got had has have here how if in
    into is it its just like may more most much my new no not now of on one only or other our
    out over same see should so some sponsored than that the their them then there these they
    this those through to too up use used very was way we were what when where which who will
    with would yes you your
    그리고 그러나 그러면 그거 그냥 그런 그래서 내용 대한 대해 되는 되면 되어 됩니다 다시
    많이 모든 무슨 방법 보면 사용 설명 아래 없는 없이 여기 여러 여부 먼저 어떤 어떻게
    에서 위한 일반 이거 이런 이렇게 이미 이상 이전 이후 입니다 있는 있다 있어 있어요
    정보 정말 정도 정리 조금 참고 확인 후기 하는 하면 해서 해당 했어요 했습니다
""".split())

GITHUB_REPOSITORY = r"[a-z0-9][a-z0-9-]*/(?!\.{1,2}(?=[/?#]|$))[a-z0-9_.-]+"
GITHUB_REPO_SCOPE = re.compile(
    rf"(?P<prefix>repo:|https://github\.com/)?(?P<repo>{GITHUB_REPOSITORY})", re.I | re.ASCII
)
GITHUB_REPO_URL = re.compile(rf"https?://github\.com/({GITHUB_REPOSITORY})(/[^\s?#]*)?(?=[?#]|$)", re.I | re.ASCII)


def feedback_tokens(note):
    for word in note.split():
        # Discard the whole chunk before splitting, including any credential fragments.
        if FEEDBACK_OPERATOR.search(word) or FEEDBACK_CREDENTIAL.search(word):
            continue
        for token in FEEDBACK_SEPARATOR.split(word):
            term = token.rstrip(".")
            if (2 <= len(term) <= 40 and FEEDBACK_WORD.fullmatch(term)
                    and any(char.isalpha() for char in term) and term.casefold() not in FEEDBACK_STOP_WORDS):
                yield term


def feedback_route(config, label):
    provider, scope = config.get("provider"), config.get("scope")
    if not isinstance(provider, str) or not provider.strip() or not isinstance(scope, str):
        raise ValueError(f"{label} requires a nonempty provider and a scope string")
    return provider, scope


def feedback_document(url, key):
    """Keep existing canonical keys and also collapse GitHub blob anchors for feedback."""
    match = GITHUB_REPO_URL.match(url)
    if not match:
        return key, None
    path = match[2] or ""
    decoded = unquote(path)
    if "\\" in decoded or {".", ".."}.intersection(decoded.split("/")):
        return key, None
    if path.startswith("/blob/"):
        key = url.partition("#")[0]
    return key, match[1].casefold()


def eligible_feedback_document(key, repo, parent, applied, source_repo):
    if source_repo is not None and repo != source_repo:
        return False
    if applied is None or key in applied:
        return True
    if source_repo is None or not isinstance(parent, str):
        return False
    # The parent must itself be an applied hit. Evidence records cannot extend the chain.
    parent_key, parent_repo = feedback_document(parent, parent)
    return parent_repo == source_repo and parent_key in applied


def normalized_query(query):
    return " ".join(query.casefold().split())


def suggest_queries(run, ranked, recorded_queries):
    config = run["query_feedback"]
    if not isinstance(config, dict) or config.keys() - {
        "seed", "provider", "scope", "min_sources", "max_suggestions", "source"
    }:
        raise ValueError("query_feedback must be an object with supported keys")

    seed = config.get("seed")
    seed = seed.strip() if isinstance(seed, str) else ""
    if len(seed.splitlines()) != 1:
        raise ValueError("query_feedback.seed must be a nonblank single-line string")
    provider, scope = feedback_route(config, "query_feedback")
    min_sources = config.get("min_sources", 2)
    max_suggestions = config.get("max_suggestions", 3)
    if type(min_sources) is not int or min_sources < 2:
        raise ValueError("query_feedback.min_sources must be an integer of at least 2")
    if type(max_suggestions) is not int or not 1 <= max_suggestions <= 10:
        raise ValueError("query_feedback.max_suggestions must be an integer from 1 to 10")

    applied, source_repo = None, None
    if "source" in config:
        source = config["source"]
        if not isinstance(source, dict) or source.keys() != {"provider", "scope"}:
            raise ValueError("query_feedback.source must contain only provider and scope")
        source_route = feedback_route(source, "query_feedback.source")
        match = GITHUB_REPO_SCOPE.fullmatch(source_route[1])
        if match and (match["prefix"] or source_route[0] == "github"):
            source_repo = match["repo"].casefold()
        applied = {
            feedback_document(item["url"], item["key"])[0]
            for item in ranked
            if any((path["provider"], path["scope"]) == source_route for path in item["paths"])
        }

    required_channel = run.get("required_channel", "")
    if required_channel and required_channel not in (provider, scope):
        return []
    recorded = {
        normalized_query(query)
        for p, query, s in recorded_queries
        if (p, s) == (provider, scope) and isinstance(query, str)
    }
    seed_terms = {term.casefold() for term in feedback_tokens(seed)}
    spellings = {}
    supporting_urls = defaultdict(dict)
    for record in run.get("evidence", []):
        observation = record.get("observation")
        if (record["kind"] not in ("direct", "lead")
                or record.get("read") not in ("body", "comment", "attachment")
                or not isinstance(observation, str) or not 0 < len(observation) <= 500):
            continue
        url = record["url"]
        key, repo = feedback_document(url, source_key(url))
        if not eligible_feedback_document(key, repo, record.get("discovered_from"), applied, source_repo):
            continue
        for term in feedback_tokens(observation):
            normalized = term.casefold()
            if normalized not in seed_terms:
                spellings.setdefault(normalized, term)
                supporting_urls[normalized].setdefault(key, url)

    suggestions = []
    for normalized in sorted(supporting_urls, key=lambda term: (-len(supporting_urls[term]), term)):
        urls = supporting_urls[normalized]
        if len(urls) < min_sources:
            break
        term = spellings[normalized]
        query = f"{seed} {term}"
        if normalized_query(query) in recorded:
            continue
        suggestions.append(dict(provider=provider, scope=scope, query=query, term=term,
                                source_count=len(urls), source_urls=list(urls.values())))
        if len(suggestions) == max_suggestions:
            break
    return suggestions



def check_condition_groups(groups, all_conditions, evidence):
    """Inspect explicit case identities; unkeyed evidence can never join other records."""
    if not isinstance(groups, list):
        raise ValueError("condition_groups must be a list")
    seen, checks = set(), []
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError("condition group must be an object")
        ident, wanted = group.get("id"), group.get("conditions")
        if not isinstance(ident, str) or not ident.strip() or ident in seen:
            raise ValueError("condition group IDs must be unique nonempty strings")
        if (not isinstance(wanted, list) or len(wanted) < 2
                or any(not isinstance(c, str) or c not in all_conditions for c in wanted)
                or len(set(wanted)) != len(wanted)):
            raise ValueError("condition group requires distinct declared conditions")
        seen.add(ident)
        want = set(wanted)
        clusters = {}
        for key, records in evidence.items():
            for index, rec in enumerate(records):
                kind = rec["kind"]
                relevant = want.intersection(rec.get("conditions", []))
                if kind not in {"direct", "conflict"} or not relevant:
                    continue
                case = rec.get("case_id")
                k = ("case", case) if case is not None else ("record", key, index)
                cluster = clusters.setdefault(k, {"case_id":case,"sources":set(),"bound":set(),"conflict":set()})
                cluster["sources"].add(key)
                cluster["bound" if kind == "direct" else "conflict"].update(relevant)
        cases=[]
        for cluster in clusters.values():
            state = ("conflict" if cluster["conflict"] else
                     "satisfied" if want <= cluster["bound"] else "partial")
            cases.append(dict(case_id=cluster["case_id"],state=state,sources=sorted(cluster["sources"]),
                              confirmed=sorted(cluster["bound"]),conflicts=sorted(cluster["conflict"])))
        state = ("satisfied" if any(c["state"]=="satisfied" for c in cases) else
                 "conflict" if any(c["state"]=="conflict" for c in cases) else "unverified")
        checks.append({"id":ident,"state":state,"conditions":wanted,"cases":cases})
    return checks

def analyze(run):
    lists = run["searches"]
    candidates = {}
    notes = []
    attempted = set()
    best_ranks = {}
    for search in lists:
        identity = (search["provider"], search["query"], search.get("scope", ""))
        attempted.add(identity)
        state = search["status"]
        if state not in {"applied", "empty", "blocked", "unverified"}:
            raise ValueError(f"unknown search status: {state}")
        if state != "applied":
            notes.append({"query": identity[1], "provider": identity[0], "status": state})
            continue
        if not search.get("results"):
            raise ValueError("mark an observed empty result list empty")
        previous_rank = 0
        for row in search["results"]:
            rank = row["rank"]
            if type(rank) is not int or rank <= previous_rank:
                raise ValueError("supply positive ascending original ranks")
            previous_rank = rank
            key = source_key(row["url"])
            item = candidates.setdefault(key, {"key": key, "url": row["url"], "paths": [], "score": 0.0})
            path = dict(provider=identity[0], query=identity[1], scope=identity[2],
                        rank=rank, url=row["url"])
            if isinstance(row.get("title"), str) and row["title"].strip():
                path["title"] = row["title"].strip()
            if path not in item["paths"]:
                item["paths"].append(path)
            vote = (key, identity)
            best_ranks[vote] = min(rank, best_ranks.get(vote, rank))
    for (key, _), rank in best_ranks.items():
        candidates[key]["score"] += 1 / (60 + rank)
    ranked = sorted(candidates.values(), key=lambda item: -item["score"])
    evidence = defaultdict(list)
    for record in run.get("evidence", []):
        key = source_key(record["url"])
        if record["kind"] not in {"direct", "lead", "conflict", "unknown"}:
            raise ValueError("unknown evidence kind")
        if record["kind"] in {"direct", "conflict"} and (
            record.get("read") not in {"body", "comment", "attachment"} or not record.get("observation")
        ):
            raise ValueError("source location and observation required for direct or conflicting evidence")
        if "case_id" in record and (not isinstance(record["case_id"], str) or not record["case_id"].strip()):
            raise ValueError("case_id must be a nonempty string when provided")
        evidence[key].append(record)
    conditions = set(run.get("conditions", []))
    covered = {c for group in evidence.values() for rec in group if rec["kind"] == "direct"
               for c in rec.get("conditions", [])}
    unknown = sorted(conditions - covered)
    next_queries = []
    for term in run.get("terms", []):
        key = source_key(term["url"])
        phrase = term["phrase"].strip()
        if not phrase or not any(phrase in rec.get("observation", "") for rec in evidence.get(key, [])):
            raise ValueError("follow-up terms must occur in the recorded observation")
        entry = (term["provider"], term["query"], term.get("scope", ""))
        if entry not in attempted and entry not in next_queries:
            next_queries.append(entry)
    result = {"ranked": ranked, "search_notes": notes, "unverified_conditions": unknown,
            "pending_queries": [dict(provider=p, query=q, scope=s) for p, q, s in next_queries],
            "evidence": dict(evidence)}
    if "condition_groups" in run:
        checked = check_condition_groups(run["condition_groups"], conditions, evidence)
        result["group_checks"] = checked
        result["unverified_groups"] = [row["id"] for row in checked if row["state"] != "satisfied"]
    conflicts = {condition for group in evidence.values() for rec in group if rec["kind"] == "conflict"
                 for condition in rec.get("conditions", []) if condition in conditions}
    if conflicts or "condition_groups" in run:
        result["condition_conflicts"] = sorted(conflicts)
    if run.get("intent") == "firsthand":
        terms = alternative_terms(run, "topic_terms")
        subjects = alternative_terms(run, "subject_terms")
        opened = {key for key, observations in evidence.items()
                  if any(r.get("read") in {"body", "comment", "attachment"} for r in observations)}
        required_channel = run.get("required_channel", "")
        seed_key = planned_google_seed(lists, terms, subjects, required_channel)
        first_experience_seed = rich_first_experience_seed(lists, terms, subjects, required_channel)
        seed_row = None
        queue = []
        for item in ranked:
            if item["key"] in opened:
                continue
            if item["key"] == seed_key:
                path = next(p for p in item["paths"] if p["query"] == lists[0]["query"] and p["rank"] == 1)
                priority, _ = firsthand_priority(path, terms, subjects)
                seed_row = {"url": path["url"], "path": path, "priority": priority, "reason": "planned_seed"}
                continue
            (priority, reason), path = max(
                ((read_priority(path, terms, subjects, first_experience_seed, item["key"]), path)
                 for path in item["paths"]),
                key=lambda scored: scored[0][0],
            )
            queue.append({"url": path["url"], "path": path, "priority": priority, "reason": reason})
        queue.sort(key=lambda row: -row["priority"])
        if seed_row:
            queue.insert(0, seed_row)
        result["read_order"] = queue
    if "query_feedback" in run:
        result["suggested_queries"] = suggest_queries(run, ranked, attempted.union(next_queries))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("run", nargs="?", type=Path, help="UTF-8 JSON research record")
    mode.add_argument("--plan-followup", action="store_true",
                      help="Read a UTF-8 Google first-page JSON record from stdin and propose the next query")
    args = parser.parse_args()
    try:
        if args.plan_followup:
            result = plan_followup(json.loads(sys.stdin.buffer.read().decode("utf-8-sig")))
        else:
            result = analyze(json.loads(args.run.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, KeyError, TypeError) as err:
        parser.exit(2, f"invalid run: {err}\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
