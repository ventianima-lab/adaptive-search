"""Small, reusable, CPU-friendly retrieval components for adaptive-search.

Rankers consume only query text and corpus documents. They deliberately have
no qrels/evaluation dependency, which makes accidental test-label leakage
harder in benchmark callers.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import tempfile
from typing import Iterable, Mapping, Protocol, Sequence
from urllib.parse import urlsplit, urlunsplit


_TOKEN_RE = re.compile(r"(?u)\b\w+\b")
DEFAULT_DENSE_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_DENSE_REPO = "Qdrant/all-MiniLM-L6-v2-onnx"
DEFAULT_DENSE_REVISION = "d13954661f83248295ba75c1ed411eef3b7b936e"
DEFAULT_DENSE_ONNX_SHA256 = "bbd7b466f6d58e646fdc2bd5fd67b2f5e93c0b687011bd4548c420f7bd46f0c5"


@dataclass(frozen=True)
class Document:
    id: str
    text: str
    source_id: str | None = None


@dataclass(frozen=True)
class SearchHit:
    id: str
    score: float
    source_id: str | None = None


class Ranker(Protocol):
    def search(self, query: str, top_k: int = 10) -> list[SearchHit]: ...


def _coerce_documents(documents: Iterable[Document | Mapping[str, object]]) -> list[Document]:
    result: list[Document] = []
    seen: set[str] = set()
    for item in documents:
        if isinstance(item, Document):
            doc = item
        else:
            doc_id = item.get("id", item.get("_id"))
            text = item.get("text", "")
            if doc_id is None:
                raise ValueError("each document needs an 'id' or '_id'")
            source_id = item.get("source_id")
            if source_id is None:
                source_id = item.get("source")
            doc = Document(str(doc_id), str(text), None if source_id is None else str(source_id))
        if doc.id in seen:
            raise ValueError(f"duplicate document id: {doc.id}")
        seen.add(doc.id)
        result.append(doc)
    return result


def _top_hits(documents: Sequence[Document], scores: Sequence[float], top_k: int) -> list[SearchHit]:
    if top_k < 0:
        raise ValueError("top_k must be non-negative")
    order = sorted(range(len(documents)), key=lambda i: (-float(scores[i]), i))[:top_k]
    return [SearchHit(documents[i].id, float(scores[i]), documents[i].source_id) for i in order]


def _canonical_source_key(source_id: str) -> str:
    """Normalize URL host syntax while preserving the post path and query ID."""
    value = source_id.strip()
    parsed = urlsplit(value)
    if parsed.scheme and parsed.hostname:
        host = parsed.hostname.casefold()
        try:
            port = parsed.port
        except ValueError:
            return value
        if port and not ((parsed.scheme.casefold() == "https" and port == 443) or (parsed.scheme.casefold() == "http" and port == 80)):
            host = f"{host}:{port}"
        return urlunsplit((parsed.scheme.casefold(), host, parsed.path or "/", parsed.query, ""))
    return value.casefold()


class BM25Ranker:
    """rank_bm25's BM25Okapi implementation with deterministic tie handling."""

    def __init__(self, documents: Iterable[Document | Mapping[str, object]], *, k1: float = 1.5, b: float = 0.75):
        try:
            from rank_bm25 import BM25Okapi
        except ImportError as exc:
            raise RuntimeError("install benchmarks/public/requirements.txt to use BM25") from exc
        self.documents = _coerce_documents(documents)
        self._tokenize = lambda text: _TOKEN_RE.findall(text.lower())
        self._index = BM25Okapi([self._tokenize(doc.text) for doc in self.documents], k1=k1, b=b)

    def search(self, query: str, top_k: int = 10) -> list[SearchHit]:
        return _top_hits(self.documents, self._index.get_scores(self._tokenize(query)), top_k)


class TfidfRanker:
    """Word n-gram TF-IDF scorer; optional character features are explicitly bounded."""

    def __init__(self, documents: Iterable[Document | Mapping[str, object]], *, char_weight: float = 0.0):
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
        except ImportError as exc:
            raise RuntimeError("install benchmarks/public/requirements.txt to use TF-IDF") from exc
        self.documents = _coerce_documents(documents)
        if not 0.0 <= char_weight <= 1.0:
            raise ValueError("char_weight must be between zero and one")
        self.char_weight = char_weight
        self._word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, strip_accents="unicode", lowercase=True)
        texts = [doc.text for doc in self.documents]
        self._word_matrix = self._word.fit_transform(texts)
        self._char = None
        self._char_matrix = None
        if char_weight:
            self._char = TfidfVectorizer(analyzer="char", ngram_range=(3, 5), min_df=1, sublinear_tf=True, lowercase=True)
            self._char_matrix = self._char.fit_transform(texts)

    def search(self, query: str, top_k: int = 10) -> list[SearchHit]:
        word_query = self._word.transform([query])
        word_scores = (self._word_matrix @ word_query.T).toarray().ravel()
        if self.char_weight and self._char is not None and self._char_matrix is not None:
            char_query = self._char.transform([query])
            char_scores = (self._char_matrix @ char_query.T).toarray().ravel()
            word_scores = (1.0 - self.char_weight) * word_scores + self.char_weight * char_scores
        return _top_hits(self.documents, word_scores, top_k)


class DenseRanker:
    """Local FastEmbed dense retrieval; defaults to the small MiniLM CPU model."""

    def __init__(self, documents: Iterable[Document | Mapping[str, object]], *, model_name: str = DEFAULT_DENSE_MODEL, model_revision: str | None = DEFAULT_DENSE_REVISION, threads: int = 0):
        try:
            from fastembed import TextEmbedding
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("install benchmarks/public/requirements.txt to use dense retrieval") from exc
        self.documents = _coerce_documents(documents)
        self._np = np
        if model_revision is not None:
            if model_name != DEFAULT_DENSE_MODEL:
                raise ValueError("a pinned model_revision is configured only for the default MiniLM model")
            try:
                from huggingface_hub import hf_hub_download
            except ImportError as exc:
                raise RuntimeError("install benchmarks/public/requirements-lock.txt to use pinned dense retrieval") from exc
            cache_dir = os.environ.get("FASTEMBED_CACHE_PATH", str(Path(tempfile.gettempdir()) / "fastembed_cache"))
            required_files = ("config.json", "model.onnx", "special_tokens_map.json", "tokenizer_config.json", "tokenizer.json")
            downloaded = [
                Path(hf_hub_download(repo_id=DEFAULT_DENSE_REPO, filename=name, revision=model_revision, cache_dir=cache_dir))
                for name in required_files
            ]
            snapshot = downloaded[0].parent
            if any(path.parent != snapshot for path in downloaded):
                raise ValueError("pinned MiniLM files resolved to inconsistent model snapshots")
            model_file = snapshot / "model.onnx"
            digest_state = hashlib.sha256()
            with model_file.open("rb") as model_stream:
                for chunk in iter(lambda: model_stream.read(1024 * 1024), b""):
                    digest_state.update(chunk)
            digest = digest_state.hexdigest()
            if digest != DEFAULT_DENSE_ONNX_SHA256:
                raise ValueError(f"pinned MiniLM model checksum mismatch: {digest}")
            self._encoder = TextEmbedding(model_name=model_name, cache_dir=cache_dir, specific_model_path=str(snapshot), threads=threads)
        else:
            self._encoder = TextEmbedding(model_name=model_name, threads=threads)
        self._doc_vectors = np.asarray(list(self._encoder.embed([doc.text for doc in self.documents])), dtype=np.float32)
        norms = np.linalg.norm(self._doc_vectors, axis=1, keepdims=True)
        self._doc_vectors = self._doc_vectors / np.maximum(norms, 1e-12)
        self.model_name = model_name
        self.model_revision = model_revision
        self.model_sha256 = DEFAULT_DENSE_ONNX_SHA256 if model_revision == DEFAULT_DENSE_REVISION else None

    def search(self, query: str, top_k: int = 10) -> list[SearchHit]:
        query_vector = self._np.asarray(list(self._encoder.query_embed(query)), dtype=self._np.float32)[0]
        query_vector /= max(float(self._np.linalg.norm(query_vector)), 1e-12)
        scores = self._doc_vectors @ query_vector
        return _top_hits(self.documents, scores, top_k)


class ReciprocalRankFusion:
    """Fuse independent rankers using fixed RRF k; no relevance labels used."""

    def __init__(self, rankers: Sequence[Ranker], *, rrf_k: int = 60, distinct_sources: bool = False):
        if not rankers:
            raise ValueError("at least one ranker is required")
        if rrf_k < 0:
            raise ValueError("rrf_k must be non-negative")
        self.rankers = tuple(rankers)
        self.rrf_k = rrf_k
        self.distinct_sources = distinct_sources

    def search(self, query: str, top_k: int = 10, *, candidate_depth: int = 100) -> list[SearchHit]:
        if top_k < 0 or candidate_depth < 1:
            raise ValueError("top_k must be non-negative and candidate_depth must be positive")
        if top_k == 0:
            return []
        scores: dict[str, float] = {}
        first_seen: dict[str, int] = {}
        source_by_id: dict[str, str | None] = {}
        for ranker in self.rankers:
            for rank, hit in enumerate(ranker.search(query, top_k=candidate_depth), start=1):
                scores[hit.id] = scores.get(hit.id, 0.0) + 1.0 / (self.rrf_k + rank)
                first_seen.setdefault(hit.id, len(first_seen))
                if hit.source_id is not None:
                    source_by_id[hit.id] = hit.source_id
        ranked = sorted(scores, key=lambda doc_id: (-scores[doc_id], first_seen[doc_id]))
        ordered: list[str] = []
        seen_sources: set[str] = set()
        for doc_id in ranked:
            source_id = source_by_id.get(doc_id)
            source_key = _canonical_source_key(source_id) if source_id is not None else f"__document__:{doc_id}"
            if self.distinct_sources and source_key in seen_sources:
                continue
            seen_sources.add(source_key)
            ordered.append(doc_id)
            if len(ordered) >= top_k:
                break
        return [SearchHit(doc_id, scores[doc_id], source_by_id.get(doc_id)) for doc_id in ordered]


class HybridRanker:
    """Persistent BM25 + local dense ranker, fused at a fixed candidate depth."""

    def __init__(self, documents: Iterable[Document | Mapping[str, object]], *, model_name: str = DEFAULT_DENSE_MODEL, model_revision: str | None = DEFAULT_DENSE_REVISION, rrf_k: int = 60, candidate_depth: int = 100):
        docs = _coerce_documents(documents)
        self.candidate_depth = candidate_depth
        self._fusion = ReciprocalRankFusion(
            (BM25Ranker(docs), DenseRanker(docs, model_name=model_name, model_revision=model_revision)),
            rrf_k=rrf_k,
            distinct_sources=True,
        )

    def search(self, query: str, top_k: int = 10) -> list[SearchHit]:
        return self._fusion.search(query, top_k=top_k, candidate_depth=self.candidate_depth)


def rank_candidates(
    query: str,
    candidates: Iterable[Document | Mapping[str, object]],
    *,
    method: str = "bm25",
    top_k: int = 10,
    candidate_depth: int = 100,
) -> list[SearchHit]:
    """Rank a bounded candidate set for use by the adaptive-search skill.

    ``method`` is ``bm25``, ``tfidf``, ``dense`` or ``hybrid``. Hybrid embeds
    the supplied candidates locally, fuses BM25 and dense top-100 lists, and
    returns at most one result per supplied canonical post ID/URL. Different
    posts on the same domain remain distinct. The function sees only the
    supplied query/candidates; evaluation judgements are intentionally absent.
    """
    docs = _coerce_documents(candidates)
    if method == "hybrid":
        return HybridRanker(docs, candidate_depth=candidate_depth).search(query, top_k=top_k)
    ranker_type = {"bm25": BM25Ranker, "tfidf": TfidfRanker, "dense": DenseRanker}.get(method)
    if ranker_type is None:
        raise ValueError(f"unknown method {method!r}; choose bm25, tfidf, or dense")
    return ranker_type(docs).search(query, top_k=top_k)
