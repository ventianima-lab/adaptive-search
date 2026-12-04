"""Retrieval proxy on the public KorQuAD 1.0 development set. Never reads QA answers."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.korean_rank import KoreanRanker


def evaluate(path):
    raw = path.read_bytes()
    items = json.loads(raw)["data"]
    doc_ids = {}
    queries = []
    labels = []
    for article in items:
        for paragraph in article["paragraphs"]:
            passage = paragraph["context"]
            doc_id = doc_ids.setdefault(passage, len(doc_ids))
            for qa in paragraph["qas"]:
                queries.append(qa["question"])
                labels.append(doc_id)
    ranker = KoreanRanker(list(doc_ids))
    metrics = {method: [] for method in ("word", "char", "combined")}
    for start in range(0, len(queries), 64):
        stop = start + 64
        scores = ranker.scores(queries[start:stop])
        for method, matrix in scores.items():
            # Order is deterministic for ties; gold labels are used only after retrieval.
            ordered = np.argsort(-matrix, axis=1, kind="stable")
            for row, gold in zip(ordered, labels[start:stop]):
                metrics[method].append(int(np.flatnonzero(row == gold)[0]) + 1)
    return dict(sha256=hashlib.sha256(raw).hexdigest(), source_paragraphs=len(doc_ids),
                questions=len(queries), metrics={method: summarize(ranks) for method, ranks in metrics.items()})


def summarize(ranks):
    a = np.array(ranks)
    return {"hit@1": round(float(np.mean(a == 1)), 5), "hit@10": round(float(np.mean(a <= 10)), 5),
            "mrr@10": round(float(np.mean(np.where(a <= 10, 1/a, 0))), 5)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", type=Path)
    print(json.dumps(evaluate(p.parse_args().dataset), indent=2))
