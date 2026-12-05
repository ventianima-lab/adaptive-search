"""Replay verified result lists, retain discovery paths and audit evidence (no network)."""
from __future__ import annotations

import argparse
import json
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
    return {"ranked": ranked, "search_notes": notes, "unverified_conditions": unknown,
            "pending_queries": [dict(provider=p, query=q, scope=s) for p, q, s in next_queries],
            "evidence": dict(evidence)}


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
