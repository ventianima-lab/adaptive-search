"""Reproducible BEIR public-corpus run; ranking is materialized before qrels load."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import math
import json
import os
from pathlib import Path
import platform
import sys
import time
from urllib.request import urlopen
import zipfile

from scripts.retrieval import (
    BM25Ranker, DEFAULT_DENSE_MODEL, DEFAULT_DENSE_ONNX_SHA256,
    DEFAULT_DENSE_REPO, DEFAULT_DENSE_REVISION, ReciprocalRankFusion, TfidfRanker, DenseRanker,
)


BEIR_BASE = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets"
DATASETS = {
    "scifact": {"md5": "5f7d1de60b170fc8027bb7898e2efca1", "queries": 300, "corpus_approx": 5183},
    "nfcorpus": {"md5": "a89dba18a62ef92f7d323ec890a0d38d", "queries": 323, "corpus_approx": 3633},
}
METHODS = ("bm25", "tfidf_word", "dense_minilm", "rrf_bm25_minilm")
TOP_K = 100
RRF_K = 60
DENSE_MODEL = DEFAULT_DENSE_MODEL
CONFIG = {
    "version": 1,
    "methods": list(METHODS),
    "top_k": TOP_K,
    "bm25": {"implementation": "rank_bm25.BM25Okapi", "k1": 1.5, "b": 0.75, "tokenizer": "lowercase Unicode word tokens"},
    "tfidf": {"implementation": "scikit-learn TfidfVectorizer", "word_ngrams": [1, 2], "sublinear_tf": True, "normalization": "l2"},
    "dense": {"implementation": "FastEmbed CPU", "model": DENSE_MODEL, "repository": DEFAULT_DENSE_REPO, "revision": DEFAULT_DENSE_REVISION, "model_onnx_sha256": DEFAULT_DENSE_ONNX_SHA256, "similarity": "cosine", "max_threads": 0},
    "rrf": {"k": RRF_K, "input_runs": ["bm25", "dense_minilm"], "input_depth": TOP_K},
    "metrics": ["nDCG@10", "Recall@100", "MRR@10"],
    "qrels_policy": "rankings and immutable config are written before test qrels are opened; no test-label tuning",
}


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def _cache_dir() -> Path:
    override = os.environ.get("ADAPTIVE_SEARCH_BENCH_CACHE")
    if override:
        return Path(override).expanduser().resolve()
    return Path.home() / ".cache" / "adaptive-search-bench"


def obtain_archive(dataset: str, cache: Path) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / f"{dataset}.zip"
    expected = DATASETS[dataset]["md5"]
    if archive.exists():
        digest = hashlib.md5(archive.read_bytes(), usedforsecurity=False).hexdigest()
        if digest == expected:
            return archive
        archive.unlink()
    url = f"{BEIR_BASE}/{dataset}.zip"
    partial = archive.with_suffix(".zip.part")
    digest = hashlib.md5(usedforsecurity=False)
    with urlopen(url, timeout=60) as response, partial.open("wb") as target:
        while chunk := response.read(1024 * 1024):
            target.write(chunk)
            digest.update(chunk)
    if digest.hexdigest() != expected:
        partial.unlink(missing_ok=True)
        raise ValueError(f"official BEIR archive checksum mismatch for {dataset}: {digest.hexdigest()}")
    partial.replace(archive)
    return archive


def load_corpus_queries(archive: Path) -> tuple[list[dict[str, str]], dict[str, str]]:
    """Read only corpus and queries. This function must never open qrels."""
    with zipfile.ZipFile(archive) as source:
        names = set(source.namelist())
        members = {name: _locate_member(names, name) for name in ("corpus.jsonl", "queries.jsonl")}
        if not all(members.values()):
            raise ValueError("archive lacks BEIR corpus.jsonl or queries.jsonl")
        corpus: list[dict[str, str]] = []
        with source.open(members["corpus.jsonl"]) as stream:
            for line in stream:
                row = json.loads(line)
                title = row.get("title", "")
                text = row.get("text", "")
                corpus.append({"id": str(row["_id"]), "text": f"{title}\n{text}".strip()})
        queries: dict[str, str] = {}
        with source.open(members["queries.jsonl"]) as stream:
            for line in stream:
                row = json.loads(line)
                queries[str(row["_id"])] = str(row["text"])
    if not corpus or not queries:
        raise ValueError("empty BEIR corpus or query set")
    return corpus, queries


def _locate_member(names: set[str], suffix: str) -> str | None:
    matches = [name for name in names if name == suffix or name.endswith("/" + suffix)]
    if len(matches) > 1:
        raise ValueError(f"archive contains multiple {suffix} members")
    return matches[0] if matches else None


def _make_ranker(method: str, corpus: list[dict[str, str]]):
    if method == "bm25":
        return BM25Ranker(corpus, k1=1.5, b=0.75)
    if method == "tfidf_word":
        return TfidfRanker(corpus)
    if method == "dense_minilm":
        return DenseRanker(corpus, model_name=DENSE_MODEL, model_revision=DEFAULT_DENSE_REVISION, threads=0)
    if method == "rrf_bm25_minilm":
        return ReciprocalRankFusion((BM25Ranker(corpus, k1=1.5, b=0.75), DenseRanker(corpus, model_name=DENSE_MODEL, threads=0)), rrf_k=RRF_K)
    raise ValueError(f"unregistered benchmark method: {method}")


def generate_rankings(dataset: str, corpus: list[dict[str, str]], queries: dict[str, str], output_dir: Path) -> dict[str, dict[str, object]]:
    """Run every predeclared method, persisting top-100 rankings; no qrels input."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict[str, object]] = {}
    runs: dict[str, dict[str, list[tuple[str, float]]]] = {}
    for method in METHODS[:-1]:
        start = time.perf_counter()
        ranker = _make_ranker(method, corpus)
        index_seconds = time.perf_counter() - start
        run_path = output_dir / f"{dataset}.{method}.run.jsonl"
        query_start = time.perf_counter()
        with run_path.open("w", encoding="utf-8", newline="\n") as target:
            for query_id, query in queries.items():
                hits = ranker.search(query, top_k=TOP_K)
                target.write(json.dumps({"query_id": query_id, "hits": [[hit.id, hit.score] for hit in hits]}, ensure_ascii=False) + "\n")
        query_seconds = time.perf_counter() - query_start
        runs[method] = read_run(run_path)
        results[method] = {"run_file": run_path.name, "index_seconds": index_seconds, "query_seconds": query_seconds, "sha256": _sha256(run_path)}
    rrf_path = output_dir / f"{dataset}.rrf_bm25_minilm.run.jsonl"
    rrf_start = time.perf_counter()
    with rrf_path.open("w", encoding="utf-8", newline="\n") as target:
        for query_id in queries:
            fused = _fuse_runs((runs["bm25"], runs["dense_minilm"]), query_id, top_k=TOP_K, rrf_k=RRF_K)
            target.write(json.dumps({"query_id": query_id, "hits": fused}, ensure_ascii=False) + "\n")
    rrf_seconds = time.perf_counter() - rrf_start
    results["rrf_bm25_minilm"] = {"run_file": rrf_path.name, "index_seconds": 0.0, "query_seconds": rrf_seconds, "sha256": _sha256(rrf_path)}
    (output_dir / f"{dataset}.run_manifest.json").write_text(json.dumps({"dataset": dataset, "methods": results}, indent=2) + "\n", encoding="utf-8")
    return results


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fuse_runs(runs: tuple[dict[str, list[tuple[str, float]]], ...], query_id: str, *, top_k: int, rrf_k: int) -> list[list[object]]:
    scores: dict[str, float] = {}
    first_seen: dict[str, int] = {}
    for run in runs:
        for rank, (doc_id, _) in enumerate(run[query_id][:top_k], start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (rrf_k + rank)
            first_seen.setdefault(doc_id, len(first_seen))
    ordered = sorted(scores, key=lambda doc_id: (-scores[doc_id], first_seen[doc_id]))[:top_k]
    return [[doc_id, scores[doc_id]] for doc_id in ordered]


def load_test_qrels(archive: Path) -> dict[str, dict[str, int]]:
    """The only function that opens the official test qrels member."""
    with zipfile.ZipFile(archive) as source:
        member = _locate_member(set(source.namelist()), "qrels/test.tsv")
        if member is None:
            raise ValueError("archive lacks qrels/test.tsv")
        with source.open(member) as stream:
            text = stream.read().decode("utf-8-sig")
    rows = text.splitlines()
    if rows and rows[0].lower().startswith("query-id\t"):
        rows = rows[1:]
    qrels: dict[str, dict[str, int]] = {}
    for line_no, row in enumerate(rows, start=2):
        fields = row.split("\t")
        if len(fields) != 3:
            raise ValueError(f"malformed qrels row {line_no}")
        qid, doc_id, relevance = fields
        qrels.setdefault(qid, {})[doc_id] = int(relevance)
    if not qrels:
        raise ValueError("test qrels are empty")
    return qrels


def read_run(path: Path) -> dict[str, list[tuple[str, float]]]:
    run: dict[str, list[tuple[str, float]]] = {}
    with path.open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            run[row["query_id"]] = [(str(doc_id), float(score)) for doc_id, score in row["hits"]]
    return run


def score_run(qrels: dict[str, dict[str, int]], run: dict[str, list[tuple[str, float]]]) -> dict[str, float]:
    """Macro-average BEIR/TREC-style graded nDCG, capped recall, and MRR."""
    qids = sorted(qrels)
    missing_qids = set(qids) - set(run)
    if missing_qids:
        raise ValueError(f"run is missing {len(missing_qids)} qrels test query ids")
    ndcg_total = recall_total = mrr_total = 0.0
    for qid in qids:
        relevant = {doc_id: rel for doc_id, rel in qrels[qid].items() if rel > 0}
        ranked = run[qid]
        top10 = ranked[:10]
        dcg = sum((2 ** relevant.get(doc_id, 0) - 1) / math.log2(rank + 1) for rank, (doc_id, _) in enumerate(top10, start=1))
        ideal = sorted(relevant.values(), reverse=True)[:10]
        idcg = sum((2 ** rel - 1) / math.log2(rank + 1) for rank, rel in enumerate(ideal, start=1))
        ndcg_total += dcg / idcg if idcg else 0.0
        retrieved100 = {doc_id for doc_id, _ in ranked[:100]}
        recall_total += len(retrieved100 & relevant.keys()) / len(relevant) if relevant else 0.0
        reciprocal = next((1.0 / rank for rank, (doc_id, _) in enumerate(ranked[:10], start=1) if doc_id in relevant), 0.0)
        mrr_total += reciprocal
    count = len(qids)
    return {"nDCG@10": ndcg_total / count, "Recall@100": recall_total / count, "MRR@10": mrr_total / count}


def evaluate_written_runs(archive: Path, run_manifest: dict[str, dict[str, object]], output_dir: Path, dataset: str) -> dict[str, object]:
    """Require every run file before loading any test labels."""
    run_paths = {name: output_dir / str(details["run_file"]) for name, details in run_manifest.items()}
    missing = [str(path) for path in run_paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"refusing to open qrels before ranking outputs exist: {missing}")
    qrels = load_test_qrels(archive)
    loaded_runs = {name: read_run(path) for name, path in run_paths.items()}
    results = {name: score_run(qrels, run) for name, run in loaded_runs.items()}
    return {
        "dataset": dataset,
        "dataset_archive_md5": DATASETS[dataset]["md5"],
        "config": CONFIG,
        "config_sha256": hashlib.sha256(json.dumps(CONFIG, sort_keys=True).encode()).hexdigest(),
        "environment": {
            "python": sys.version.split()[0], "platform": platform.platform(), "processor": platform.processor(),
            "logical_cpus": os.cpu_count(), "rank_bm25": _version("rank-bm25"), "scikit_learn": _version("scikit-learn"),
            "fastembed": _version("fastembed"), "numpy": _version("numpy"),
        },
        "corpus_documents": None,
        "test_queries": len(qrels),
        "run_query_counts": {name: len(run) for name, run in loaded_runs.items()},
        "non_test_run_queries_ignored": {name: len(set(run) - set(qrels)) for name, run in loaded_runs.items()},
        "test_qids_missing_from_run": {name: len(set(qrels) - set(run)) for name, run in loaded_runs.items()},
        "qrels_query_document_pairs": sum(len(docs) for docs in qrels.values()),
        "timings_seconds": run_manifest,
        "run_sha256": {name: _sha256(path) for name, path in run_paths.items()},
        "metrics": results,
        "qrels_loaded_after_all_run_files": True,
    }


def run(dataset: str, output_dir: Path, cache: Path) -> dict[str, object]:
    archive = obtain_archive(dataset, cache)
    corpus, queries = load_corpus_queries(archive)
    manifest = generate_rankings(dataset, corpus, queries, output_dir)
    result = evaluate_written_runs(archive, manifest, output_dir, dataset)
    result["corpus_documents"] = len(corpus)
    result["source"] = f"{BEIR_BASE}/{dataset}.zip"
    report_path = output_dir / f"{dataset}.results.json"
    report_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=tuple(DATASETS), required=True)
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent / "results")
    parser.add_argument("--cache-dir", type=Path, default=_cache_dir())
    parser.add_argument("--reuse-runs", action="store_true", help="score existing complete run files without ranking or reindexing")
    args = parser.parse_args(argv)
    if args.reuse_runs:
        archive = obtain_archive(args.dataset, args.cache_dir)
        manifest_path = args.output_dir / f"{args.dataset}.run_manifest.json"
        if not manifest_path.is_file():
            parser.error(f"run manifest not found: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))["methods"]
        result = evaluate_written_runs(archive, manifest, args.output_dir, args.dataset)
        result["corpus_documents"] = None
        result["source"] = f"{BEIR_BASE}/{args.dataset}.zip"
        (args.output_dir / f"{args.dataset}.results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        result = run(args.dataset, args.output_dir, args.cache_dir)
    print(json.dumps({"dataset": args.dataset, "metrics": result["metrics"], "report": str(args.output_dir / f"{args.dataset}.results.json")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
