# Public retrieval benchmark

This benchmark checks whether query and candidate wording alone can recover judged documents on two small, public BEIR test collections. It is a bounded, reproducible check of retrieval components, not a general web-search quality claim.

## Frozen protocol

`run.py` fixes the datasets, methods, parameters and metrics below before it opens a qrels member. It loads only `corpus.jsonl` and `queries.jsonl`, writes a complete top-100 run for every method, verifies that every run file exists, and only then opens `qrels/test.tsv`. No model, threshold, weight, or parameter is selected using test qrels. All official test qrels are read and scored.

The first methods are lexical controls; the latter two test a local neural retrieval signal and a fixed rank fusion. BM25 parameters and TF-IDF features are declared in the versioned `CONFIG` in `run.py`. RRF uses its standard fixed `k=60` and both component lists through depth 100. The dense corpus index is built once; fusion consumes the saved BM25 and dense runs without encoding the corpus again.

| Collection | Official BEIR test queries | Corpus size in BEIR table | Official archive MD5 |
|---|---:|---:|---|
| SciFact | 300 | about 5,000 (5,183 in the BEIR paper) | `5f7d1de60b170fc8027bb7898e2efca1` |
| NFCorpus | 323 | about 3,600 | `a89dba18a62ef92f7d323ec890a0d38d` |

The run checks the complete downloaded archive against the official BEIR checksum before use. Dataset archives and model weights stay in the user cache and are not copied into this repository. BEIR notes that users remain responsible for checking the original dataset owners' licenses; consult each dataset's own terms before reuse. SciFact's own repository distinguishes claim/evidence annotations from the S2ORC-derived abstract corpus; NFCorpus states that its corpus is free for academic use and asks users of the included NutritionFacts.org data to consult its terms for other uses.

## Observed scores

These are the actual macro results from this fixed local run over all test qrels. They are corpus-specific and are not a general web-search comparison.

| Dataset | Method | nDCG@10 | Recall@100 | MRR@10 |
|---|---|---:|---:|---:|
| SciFact | BM25 | 0.6519 | 0.8731 | 0.6186 |
| SciFact | Word TF-IDF | 0.6209 | 0.8896 | 0.5843 |
| SciFact | MiniLM dense | 0.6451 | 0.9250 | 0.6047 |
| SciFact | BM25 + MiniLM RRF | **0.6841** | **0.9577** | **0.6505** |
| NFCorpus | BM25 | 0.3076 | 0.2368 | 0.5097 |
| NFCorpus | Word TF-IDF | 0.2936 | 0.2427 | 0.4830 |
| NFCorpus | MiniLM dense | 0.3173 | 0.3115 | 0.5077 |
| NFCorpus | BM25 + MiniLM RRF | **0.3329** | **0.3152** | **0.5410** |

## Reproduce

From the repository root, with Python 3.14.7 (the recorded test environment):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r benchmarks/public/requirements-lock.txt
\.venv\Scripts\python.exe -m unittest benchmarks.public.test_retrieval
\.venv\Scripts\python.exe -m benchmarks.public.run --dataset scifact
\.venv\Scripts\python.exe -m benchmarks.public.run --dataset nfcorpus
```

The runner downloads only the public BEIR ZIP and the pinned local FastEmbed model. It makes no inference API calls. Set `ADAPTIVE_SEARCH_BENCH_CACHE` to move the archive cache. `--output-dir` can move the run files and JSON reports. The generated `*.run.jsonl` files contain the top 100 for every query in `queries.jsonl`, including non-test IDs; `*.results.json` records the source checksum, frozen config/hash, runtime environment, indexing/query timings, number of qrels pairs and macro metrics. Only qids in `qrels/test.tsv` enter the reported scores.

Ranking files are ignored by Git. `*.run_manifest.json` publishes each run's SHA-256 and measured indexing/query time, while `*.results.json` contains the original aggregate scores and environment. To recompute the report from existing complete run files without ranking or reindexing, use `python -m benchmarks.public.run --dataset scifact --reuse-runs` (or `nfcorpus`). Extra non-test query IDs in a run are ignored; any test qid missing from a run is an error.

The candidate API exposes the SciFact-winning BM25 + dense RRF as `method="hybrid"`. It ranks the top 100 candidates from each component and fuses those lists at fixed RRF `k=60`. Set `source_id` to the canonical post ID or canonical post URL. Duplicate copies of one post are collapsed, while distinct posts from the same domain (including DC Inside or Naver Cafe) remain eligible. URL host/scheme casing and fragments are normalized; canonicalize alternate URLs for the same post to one ID before ranking. If `source_id` is absent, each document is treated as its own source. To use the skill's candidate-ranking function from another Python module:

```python
from scripts.retrieval import rank_candidates

hits = rank_candidates(
    "hinge damage insurance repair",
    [
        {"id": "post-1", "text": "...", "source_id": "https://m.dcinside.com/board/galaxy/2301754"},
        {"id": "post-2", "text": "...", "source_id": "https://cafe.naver.com/example/42"},
    ],
    method="hybrid",  # also "bm25", "tfidf", or local "dense"
    candidate_depth=100,
    top_k=20,
)
```

The candidate API receives no qrels and returns stable `SearchHit(id, score, source_id)` objects. Hybrid uses FastEmbed locally with `sentence-transformers/all-MiniLM-L6-v2` (Apache-2.0; about 0.09 GB of model files in FastEmbed's registry), pinned to repository revision `d13954661f83248295ba75c1ed411eef3b7b936e`; the ONNX SHA-256 is checked at load. First use downloads about 90 MB of weights from Hugging Face; embeddings then run on CPU and encode the supplied candidate texts. There is no hosted inference call. The first benchmark dense indexing time includes that fetch plus corpus encoding; later runs reuse the local weight cache. `rank_candidates()` is a one-shot convenience and builds the candidate index on each call. For repeated queries over a stable pool, construct `HybridRanker(candidates)` once and call `.search(query)`; its index stays in process memory. BM25-only callers can similarly construct `BM25Ranker` once and reuse `.search()`.

## Metrics and limits

All three reported metrics are macro averages over every query in the official test qrels. nDCG uses graded gain `2^rel - 1` through rank 10; Recall@100 counts every positive-qrel document in the full qrels denominator; MRR@10 uses the first positive-qrel result in the first 10. The MRR cutoff is explicit to avoid silently scoring beyond the saved depth. These definitions follow the BEIR/TREC conventions; the project test suite includes hand-computed examples.

SciFact and NFCorpus are both English biomedical/scientific collections. They do not represent Korean community discovery, Google or Naver indexing/ranking, source coverage, comment traversal, access restrictions, or the user's full adaptive-search workflow. A higher score here is evidence only for these corpora and this frozen protocol. Small corpus results do not establish broad superiority or production impact.

## Sources

- [BEIR dataset registry, sizes, downloads, checksums, and licensing disclaimer](https://github.com/beir-cellar/beir/wiki/Datasets-available)
- [BEIR paper and benchmark design](https://openreview.net/forum?id=wCu6T5xFjeJ)
- [BEIR evaluation implementation](https://github.com/beir-cellar/beir/blob/main/beir/retrieval/evaluation.py)
- [rank_bm25 implementation](https://github.com/dorianbrown/rank_bm25)
- [FastEmbed supported model registry](https://qdrant.github.io/fastembed/examples/Supported_Models/)
- [FastEmbed project](https://github.com/qdrant/fastembed)
- [SciFact dataset and license details](https://github.com/allenai/scifact/blob/master/LICENSE.md)
- [NFCorpus dataset, download and terms of use](https://www.cl.uni-heidelberg.de/statnlpgroup/nfcorpus/)
