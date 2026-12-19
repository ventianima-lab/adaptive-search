"""Score anonymized, previously judged traces. No network or optional dependencies."""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

ARMS = ("google", "naver", "tavily", "previous", "engine")
BUDGETS = {
    "primary": (120, None),
    "20s": (20, None),
    "40s": (40, None),
    "20s_4k": (20, 4096),
}


def tally(arm, seconds=120, token_cap=None):
    if len(arm["searches"]) > 2 or len(arm["opens"]) > 2:
        raise ValueError("arm exceeds the registered request budget")
    elapsed = sum(s["elapsed_s"] for s in arm["searches"])
    credits = sum(s.get("credits") or 0 for s in arm["searches"])
    if credits > 2 or any(len(s["docs"]) > 10 for s in arm["searches"]):
        raise ValueError("credit or result limit exceeded")
    direct = set()
    spent = read = 0
    first = None
    for o in arm["opens"]:
        elapsed += o["elapsed_s"]
        if elapsed > seconds + 0.00025:
            break
        if o["status"] != "body-read":
            if o["label"] != "unread":
                raise ValueError("unread evidence is never positive")
            continue
        if o["label"] not in {"direct", "other"} or o["tokens"] < 0:
            raise ValueError("missing judgement or length")
        if token_cap is not None and spent + o["tokens"] > token_cap:
            break
        spent += o["tokens"]
        read += 1
        if o["label"] == "direct":
            direct.add(o["doc"])
            if first is None:
                first = round(elapsed, 4)
    return direct, read, spent, first


def compare(a, b):
    delta = [x - y for x, y in zip(a, b, strict=True)]
    wins = sum(x > 0 for x in delta)
    losses = sum(x < 0 for x in delta)
    n = wins + losses
    # Two-sided exact sign test. Bootstrap resampling units are whole questions.
    p = min(1, 2 * sum(math.comb(n, k) for k in range(min(wins, losses) + 1)) / 2**n)
    rng = random.Random(7927)
    means = sorted(
        sum(rng.choices(delta, k=len(delta))) / len(delta) for _ in range(10000)
    )
    return {
        "win": wins,
        "tie": len(a) - n,
        "loss": losses,
        "sign_p": round(p, 6),
        "difference_per_question": round(statistics.mean(delta), 3),
        "bootstrap_95": [round(means[249], 3), round(means[9749], 3)],
    }


def missed(row, direct):
    """Classify only pooled positives. Unknown unselected results stay unknown."""
    found = {key for s in row["searches"] for key in s["docs"]}
    chosen = {r["doc"] for r in row["opens"]}
    read = {r["doc"] for r in row["opens"] if r["status"] == "body-read"}
    hit = tally(row)[0]
    counts = Counter()
    for key in direct:
        if key in hit:
            reason = "hit"
        elif key in read:
            reason = "different-evidence"
        elif key in chosen:
            reason = "access"
        elif key in found:
            reason = "not-selected"
        elif any(s["status"] not in {"applied", "empty"} for s in row["searches"]):
            reason = "search-incomplete"
        else:
            reason = "outside-lists"
        counts[reason] += 1
    return counts


def evaluate(rows):
    if not rows or len(set(x["id"] for x in rows)) != len(rows):
        raise ValueError("empty or duplicate cases")
    if any(set(r["arms"]) != set(ARMS) for r in rows):
        raise ValueError("missing arm")
    for case in rows:
        seen = {}
        for arm in case["arms"].values():
            if arm["elapsed_s"] > 120.001:
                raise ValueError("time exceeded")
            for o in arm["opens"]:
                if o["status"] == "body-read":
                    verdict = o["label"], o["tokens"]
                    if seen.setdefault(o["packet"], verdict) != verdict:
                        raise ValueError("inconsistent duplicate judgement")
    pools = [set().union(*(tally(r["arms"][k])[0] for k in ARMS)) for r in rows]
    summary = {
        "questions": len(rows),
        "slots_per_arm": len(rows) * 2,
        "pooled_direct": sum(map(len, pools)),
        "arms": {},
        "paired": {},
        "caps": {},
    }
    counts = {}
    for k in ARMS:
        arms = [r["arms"][k] for r in rows]
        analysis = [tally(a) for a in arms]
        counts[k] = [len(x[0]) for x in analysis]
        direct = sum(counts[k])
        first = [x[3] for x in analysis if x[3] is not None]
        seconds = sum(a["elapsed_s"] for a in arms)
        queries = [s for a in arms for s in a["searches"]]
        docs = [o for a in arms for o in a["opens"]]
        misses = Counter()
        for arm, pool in zip(arms, pools, strict=True):
            misses.update(missed(arm, pool))
        tokens = sum(x[2] for x in analysis)
        summary["arms"][k] = {
            "direct": direct,
            "topics": len(first),
            "reads": sum(x[1] for x in analysis),
            "queries": len(queries),
            "opens": len(docs),
            "credits": sum(s["credits"] or 0 for s in queries),
            "routes": Counter(s["route"] for s in queries),
            "search_status": Counter(s["status"] for s in queries),
            "access": Counter(o["status"] for o in docs),
            "pooled": misses,
            "seconds": round(seconds, 2),
            "median_s": round(statistics.median(a["elapsed_s"] for a in arms), 2),
            "median_first_direct_s": round(statistics.median(first), 2)
            if first
            else None,
            "seconds_per_hit": round(seconds / direct, 2) if direct else None,
            "body_tokens": tokens,
            "body_tokens_per_hit": round(tokens / direct) if direct else None,
            "selected_chars": sum(a.get("context_chars", 0) for a in arms)
            if k == "engine"
            else None,
        }
        for name, (sec, cap) in BUDGETS.items():
            outcomes = [len(tally(a, sec, cap)[0]) for a in arms]
            summary["caps"].setdefault(name, {})[k] = [
                sum(outcomes),
                sum(bool(x) for x in outcomes),
            ]
    summary["paired"] = {k: compare(counts["engine"], counts[k]) for k in ARMS[:-1]}
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("records", type=Path)
    p.add_argument("--check", type=Path)
    args = p.parse_args()
    result = evaluate(json.loads(args.records.read_text(encoding="utf-8")))
    if args.check:
        if result != json.loads(args.check.read_text(encoding="utf-8")):
            p.error("different scores")
        print("Verified", result["questions"], "questions")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
