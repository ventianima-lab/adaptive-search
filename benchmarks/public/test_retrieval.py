from __future__ import annotations

import json
import math
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from benchmarks.public import run as bench
from scripts.retrieval import BM25Ranker, Document, ReciprocalRankFusion, SearchHit, TfidfRanker, rank_candidates


DOCS = [
    Document("d1", "kidney disease treatment and renal health"),
    Document("d2", "climate models predict warming"),
    Document("d3", "kidney health and chronic renal disease"),
]


class RetrievalApiTests(unittest.TestCase):
    def test_bm25_prioritizes_matching_documents_and_is_stable(self):
        ranker = BM25Ranker(DOCS)
        hits = ranker.search("kidney renal disease", 3)
        self.assertEqual({hit.id for hit in hits[:2]}, {"d1", "d3"})
        self.assertEqual(hits, ranker.search("kidney renal disease", 3))

    def test_candidate_api_accepts_mapping_documents(self):
        hits = rank_candidates("climate warming", [{"id": "a", "text": "climate and warming"}, {"id": "b", "text": "renal kidney"}], method="bm25", top_k=1)
        self.assertEqual(hits[0].id, "a")

    def test_tfidf_and_rrf_have_deterministic_document_ids(self):
        lexical = TfidfRanker(DOCS)
        fusion = ReciprocalRankFusion([BM25Ranker(DOCS), lexical])
        self.assertEqual(fusion.search("kidney disease", 3), fusion.search("kidney disease", 3))
        self.assertEqual(len({hit.id for hit in fusion.search("kidney disease", 3)}), 3)

    def test_duplicate_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate document id"):
            BM25Ranker([Document("x", "one"), Document("x", "two")])

    def test_hybrid_api_fuses_bm25_dense_and_deduplicates_canonical_post_ids_only(self):
        candidates = [
            {"id": "a1", "text": "hinge repair claim", "source_id": "https://m.dcinside.com/board/galaxy/2301754"},
            {"id": "a1-copy", "text": "hinge repair claim copied", "source_id": "https://M.DCINSIDE.com/board/galaxy/2301754#comment"},
            {"id": "a2", "text": "hinge repair other post", "source_id": "https://m.dcinside.com/board/galaxy/2301755"},
            {"id": "b1", "text": "hinge repair cafe post", "source_id": "https://cafe.naver.com/phonecare/42"},
        ]
        calls = []

        class FakeDense:
            def __init__(self, documents, **kwargs):
                self.documents = list(documents)

            def search(self, query, top_k=10):
                calls.append(top_k)
                return [SearchHit(doc.id, 1.0, doc.source_id) for doc in self.documents]

        with patch("scripts.retrieval.DenseRanker", FakeDense):
            hits = rank_candidates("kidney disease", candidates, method="hybrid", top_k=3)
        self.assertEqual(calls, [100])
        self.assertEqual(len(hits), 3)
        self.assertEqual(sum("dcinside.com" in hit.source_id for hit in hits), 2)
        self.assertEqual(sum("cafe.naver.com" in hit.source_id for hit in hits), 1)


class BenchmarkTests(unittest.TestCase):
    def test_metrics_use_graded_ndcg_all_qrels_and_top100_recall(self):
        qrels = {"q1": {"a": 2, "b": 1, "c": 0}}
        run = {"q1": [("b", 3.0), ("a", 2.0), ("z", 1.0)]}
        metrics = bench.score_run(qrels, run)
        self.assertAlmostEqual(metrics["nDCG@10"], (1 + 3 / math.log2(3)) / (3 + 1 / math.log2(3)))
        self.assertEqual(metrics["Recall@100"], 1.0)
        self.assertEqual(metrics["MRR@10"], 1.0)

    def test_extra_non_test_queries_are_ignored_but_missing_test_query_fails(self):
        qrels = {"test-q": {"rel": 1}}
        run = {"train-q": [("other", 1.0)], "test-q": [("rel", 1.0)]}
        self.assertEqual(bench.score_run(qrels, run)["Recall@100"], 1.0)
        with self.assertRaisesRegex(ValueError, "missing 1 qrels test query ids"):
            bench.score_run(qrels, {"train-q": [("other", 1.0)]})

    def test_qrels_not_read_until_all_rankings_are_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "toy.zip"
            with zipfile.ZipFile(archive, "w") as target:
                target.writestr("qrels/test.tsv", "query-id\tcorpus-id\tscore\nq1\ta\t1\n")
            manifest = {"toy": {"run_file": "toy.run.jsonl"}}
            with self.assertRaisesRegex(FileNotFoundError, "before ranking outputs exist"):
                bench.evaluate_written_runs(archive, manifest, root, "scifact")
            (root / "toy.run.jsonl").write_text(json.dumps({"query_id": "q1", "hits": [["a", 1.0]]}) + "\n", encoding="utf-8")
            result = bench.evaluate_written_runs(archive, manifest, root, "scifact")
            self.assertTrue(result["qrels_loaded_after_all_run_files"])
            self.assertEqual(result["metrics"]["toy"]["Recall@100"], 1.0)

    def test_qrels_parser_reads_all_rows_and_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "toy.zip"
            with zipfile.ZipFile(archive, "w") as target:
                target.writestr("qrels/test.tsv", "query-id\tcorpus-id\tscore\nq1\ta\t2\nq1\tb\t1\nq2\tc\t1\n")
            self.assertEqual(bench.load_test_qrels(archive), {"q1": {"a": 2, "b": 1}, "q2": {"c": 1}})


if __name__ == "__main__":
    unittest.main()
