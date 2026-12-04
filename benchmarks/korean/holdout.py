"""Evaluate the frozen Korean ranker on deterministic title-disjoint KorQuAD training paragraphs.

Inputs: the original public train and dev JSON. The fixed sample is sorted by
SHA-256 of context, up to 961 paragraphs, excluding dev titles and paragraphs.
"""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluate import evaluate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("train", type=Path)
    parser.add_argument("dev", type=Path)
    args = parser.parse_args()
    dev = json.loads(args.dev.read_bytes())["data"]
    dev_titles = {a["title"] for a in dev}
    dev_passages = {p["context"] for a in dev for p in a["paragraphs"]}
    dev_questions = {q["question"] for a in dev for p in a["paragraphs"] for q in p["qas"]}
    eligible = {}
    for article in json.loads(args.train.read_bytes())["data"]:
        if article["title"] in dev_titles:
            continue
        for p in article["paragraphs"]:
            context = p["context"]
            questions = [{"question": q["question"]} for q in p["qas"] if q["question"] not in dev_questions]
            if context not in dev_passages and questions:
                digest = hashlib.sha256(context.encode()).hexdigest()
                eligible.setdefault(digest, {"context": context, "qas": questions})
    sample = [eligible[key] for key in sorted(eligible)[:961]]
    with TemporaryDirectory() as d:
        path = Path(d) / "sample.json"
        path.write_text(json.dumps({"data": [{"paragraphs": sample}]}, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(evaluate(path), indent=2))


if __name__ == "__main__":
    main()
