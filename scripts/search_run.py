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
    r"했더니|해봤|해보니|했는데|됐어요|갔어요|졌어요|졌는데요|겪었습니다|되더라|(?:일|주|달|개월|년)\s*만에\s*(?:다시|또)|더라구|더라고|같더니|겪은|겪었|"
    r"경험담|실사용기|사용기|내돈내산|나만.{0,12}(?:그런|이런)|"
    r"\b(?:my|I (?:had|tried|fixed|replaced))\b", re.I)
EVENT_REVIEW = re.compile(r"(?:교체|교환|수리|수선|복구|실패|재발|사용|해결|방문|반품|환불|신청|이용|수령|대여|대출|체험).{0,12}(?:후기|경험|기록)")


SERVICE_GUIDE = re.compile(
    r"(?:신청|접수|이용|서비스)\s*안내|필요한 경우|주의사항|자주 묻는 질문|"
    r"(?:받는|하는|고르는)\s*법\b|해야 할 일|(?:수리|교체|신청|예약)\s*방법|"
    r"(?:성공|예약|예매)\s*꿀팁|전\s*확인할\s*\d+가지")


def firsthand_priority(path, topic_terms, subject_terms):
    title = path.get("title", "")
    # Support alternative symptom spellings. A missing term keeps the original rank prior.
    matches_topic = not topic_terms or any(term.casefold() in title.casefold() for term in topic_terms)
    prior = 1 / math.log2(path["rank"] + 1)
    matches_subject = not subject_terms or any(term.casefold() in title.casefold() for term in subject_terms)
    if not title or not matches_topic or not matches_subject:
        return prior, "source_rank"
    if subject_terms:
        prior += 0.5
    if EVENT_REVIEW.search(title):
        return prior + 1.4, "reported_event"
    if PERSONAL.search(title):
        return prior + 0.95, "personal_wording"
    if SERVICE_GUIDE.search(title):
        return prior - 0.65, "service_guidance"
    return prior, "subject_match" if subject_terms else "source_rank"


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
        terms = run.get("topic_terms", [])
        subjects = run.get("subject_terms", [])
        for field, values in [("topic_terms", terms), ("subject_terms", subjects)]:
            if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
                raise ValueError(f"{field} must be a list of nonempty alternative strings")
        opened = {key for key, observations in evidence.items()
                  if any(r.get("read") in {"body", "comment", "attachment"} for r in observations)}
        queue = []
        for item in ranked:
            if item["key"] in opened:
                continue
            path = max(item["paths"], key=lambda p: firsthand_priority(p, terms, subjects)[0])
            priority, reason = firsthand_priority(path, terms, subjects)
            queue.append({"url": path["url"], "path": path, "priority": priority, "reason": reason})
        result["read_order"] = sorted(queue, key=lambda row: -row["priority"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="UTF-8 JSON research record")
    args = parser.parse_args()
    try:
        result = analyze(json.loads(args.run.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, KeyError, TypeError) as err:
        parser.exit(2, f"invalid run: {err}\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
