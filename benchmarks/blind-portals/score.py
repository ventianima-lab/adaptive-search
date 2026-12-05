"""Score the archived, masked decisions with one vote per selected article per arm."""
import argparse
from collections import Counter

from select_pages import HERE, load

STAGES = ("original", "corrected", "reserve", "additional", "live")
ARMS = ("google", "naver", "adaptive")


def decisions(include_referrals):
    labels = {}
    for stage in STAGES:
        for row in load(HERE / f"{stage}-judgments.json"):
            if row["id"] in labels:
                raise ValueError("Duplicate primary judgment")
            labels[row["id"]] = row["verdict"]
    if include_referrals:
        for row in load(HERE / "referral-judgments.json"):
            if labels[row["id"]] != "unread":
                raise ValueError("Referral recheck must refer to an unread article")
            labels[row["id"]] = row["verdict"]
    for row in load(HERE / "bike-audit.json"):
        if labels[row["id"]] != "unread":
            labels[row["id"]] = row["verdict"]
    return labels


def score(stage, labels):
    totals = Counter()
    for case, arms in load(HERE / f"{stage}-selections.json").items():
        counts = []
        for arm in ARMS:
            ids = arms[arm]
            if len(set(ids)) != len(ids) or len(ids) > 2:
                raise ValueError(f"Invalid selection for {case}/{arm}")
            hits = sum(labels[i] == "direct" for i in ids)
            totals[arm] += hits
            counts.append(hits)
        print(stage, case, *counts)
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--referrals", action="store_true", help="include post-trial access checks")
    args = parser.parse_args()
    judgments = decisions(args.referrals)
    for stage in STAGES:
        print("total", stage, dict(score(stage, judgments)))
