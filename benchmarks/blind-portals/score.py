"""Score the archived, masked decisions with one vote per selected article per arm."""
import argparse
from collections import Counter
from pathlib import Path

from select_pages import HERE, load

STAGES = ("original", "corrected", "reserve", "additional", "live")
ARMS = ("google", "naver", "adaptive")


def add_judgments(labels, path):
    for row in load(path):
        if row["id"] in labels:
            raise ValueError("Duplicate primary judgment")
        labels[row["id"]] = row["verdict"]


def decisions(include_referrals):
    labels = {}
    for stage in STAGES:
        add_judgments(labels, HERE / f"{stage}-judgments.json")
    if include_referrals:
        for row in load(HERE / "referral-judgments.json"):
            if labels[row["id"]] != "unread":
                raise ValueError("Referral recheck must refer to an unread article")
            labels[row["id"]] = row["verdict"]
    for row in load(HERE / "bike-audit.json"):
        if labels[row["id"]] != "unread":
            labels[row["id"]] = row["verdict"]
    return labels


def score(stage, labels, selections_path=None):
    totals = Counter()
    for case, arms in load(selections_path or HERE / f"{stage}-selections.json").items():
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


def score_prospective(directory, prefix):
    capture_path = directory / f"{prefix}.json"
    selections_path = directory / f"{prefix}-selections.json"
    judgments_path = directory / f"{prefix}-judgments.json"
    if all(path.is_file() for path in (capture_path, selections_path, judgments_path)):
        labels = {}
        add_judgments(labels, judgments_path)
        print("total", "prospective", dict(score("prospective", labels, selections_path)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--referrals", action="store_true", help="include post-trial access checks")
    parser.add_argument("--prospective-dir", type=Path, default=HERE,
                        help="directory containing the prospective capture, selections and judgments")
    parser.add_argument("--prospective-prefix", default="prospective",
                        help="shared filename prefix for the prospective files (default: prospective)")
    args = parser.parse_args()
    judgments = decisions(args.referrals)
    for stage in STAGES:
        print("total", stage, dict(score(stage, judgments)))
    score_prospective(args.prospective_dir, args.prospective_prefix)
