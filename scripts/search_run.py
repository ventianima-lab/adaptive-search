"""Replay verified result lists, retain discovery paths and audit evidence (no network)."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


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
        match = re.fullmatch(r"/(?:ca-fe/web/|f-e/)?cafes/(\d+)/articles/(\d+)/?", u.path)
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
