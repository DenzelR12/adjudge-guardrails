"""Knowledge Brain retrieval core: chunk, embed, index, retrieve, rerank.

This module is the local retrieval implementation behind the Knowledge
Brain described in docs/six-brain-platform.md. It indexes the repository's
own documentation (README.md and docs/*.md) as its corpus. Every chunk
carries provenance (source document, chunk index, content hash) so a
retrieved passage can always be traced back to its source snapshot, in
line with the platform's evidence contract.

Retrieval is evidence gathering only. Per the enterprise principles in
README.md, retrieved text never overrides deterministic policy or
authorization, and tenant filtering (docs/customer-data-governance.md)
must happen before similarity ranking in multi-tenant deployments. This
local corpus is single-tenant documentation, so no tenant filter applies
here.

Heavy dependencies (sentence-transformers, faiss) are optional and loaded
lazily: chunking and the pure-Python cosine fallback work with the core
install, and `pip install -e ".[retrieval]"` enables the measured
pipeline used by scripts/run_retrieval_eval.py.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@dataclass(frozen=True)
class Chunk:
    """A retrievable passage with provenance back to its source document."""

    chunk_id: str
    source: str
    chunk_index: int
    text: str
    content_hash: str


def chunk_text(
    text: str,
    source: str,
    chunk_words: int = 120,
    overlap_words: int = 25,
) -> list[Chunk]:
    """Split ``text`` into deterministic overlapping word windows.

    Chunking is a pure function of (text, chunk_words, overlap_words):
    the same input always yields the same chunks, ids, and hashes.
    """
    if chunk_words <= 0:
        raise ValueError("chunk_words must be positive")
    if not 0 <= overlap_words < chunk_words:
        raise ValueError("overlap_words must be in [0, chunk_words)")
    words = text.split()
    chunks: list[Chunk] = []
    step = chunk_words - overlap_words
    start = 0
    index = 0
    while start < len(words):
        window = words[start : start + chunk_words]
        if not window:
            break
        body = " ".join(window)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]
        chunks.append(
            Chunk(
                chunk_id=f"{source}#{index}",
                source=source,
                chunk_index=index,
                text=body,
                content_hash=f"sha256:{digest}",
            )
        )
        index += 1
        if start + chunk_words >= len(words):
            break
        start += step
    return chunks


def load_corpus(root: Path) -> list[tuple[str, str]]:
    """Load the Knowledge Brain corpus: README.md plus docs/*.md, sorted.

    Returns (source_path_relative_to_root, text) pairs. The corpus is the
    repository's own documentation; nothing external is ingested.
    """
    root = Path(root)
    paths = [root / "README.md"] + sorted((root / "docs").glob("*.md"))
    return [
        (str(p.relative_to(root)), p.read_text(encoding="utf-8"))
        for p in paths
        if p.is_file()
    ]


def chunk_corpus(
    documents: Iterable[tuple[str, str]],
    chunk_words: int = 120,
    overlap_words: int = 25,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for source, text in documents:
        chunks.extend(chunk_text(text, source, chunk_words, overlap_words))
    return chunks


class Embedder(Protocol):
    """Anything that turns texts into dense vectors."""

    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...


class SentenceTransformerEmbedder:
    """Local embedding model (all-MiniLM-L6-v2), loaded lazily."""

    def __init__(self, model_name: str = EMBEDDING_MODEL) -> None:
        self.model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        model = self._load()
        vectors = model.encode(list(texts), normalize_embeddings=True)
        return [[float(x) for x in row] for row in vectors]


def _normalize(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0.0:
        return [float(x) for x in vector]
    return [float(x) / norm for x in vector]


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


class VectorIndex:
    """Cosine-similarity index over chunk embeddings.

    Uses FAISS (IndexFlatIP over L2-normalized vectors) when the optional
    faiss dependency is installed, and falls back to a pure-Python cosine
    scan otherwise. ``backend`` records which path is active so measured
    results can state it honestly.
    """

    def __init__(self, vectors: Sequence[Sequence[float]]) -> None:
        self._vectors = [_normalize(v) for v in vectors]
        self._faiss_index = None
        self.backend = "python-cosine"
        if self._vectors:
            try:
                import faiss
                import numpy as np

                matrix = np.array(self._vectors, dtype="float32")
                index = faiss.IndexFlatIP(matrix.shape[1])
                index.add(matrix)
                self._faiss_index = index
                self.backend = "faiss"
            except ImportError:
                self._faiss_index = None

    def __len__(self) -> int:
        return len(self._vectors)

    def search(self, query_vector: Sequence[float], k: int) -> list[tuple[int, float]]:
        """Return (chunk_position, cosine_score) pairs, best first."""
        if not self._vectors or k <= 0:
            return []
        k = min(k, len(self._vectors))
        query = _normalize(query_vector)
        if self._faiss_index is not None:
            import numpy as np

            scores, positions = self._faiss_index.search(
                np.array([query], dtype="float32"), k
            )
            return [
                (int(pos), float(score))
                for pos, score in zip(positions[0], scores[0])
                if pos >= 0
            ]
        scored = [
            (i, _cosine(query, vector)) for i, vector in enumerate(self._vectors)
        ]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:k]


@dataclass(frozen=True)
class SearchHit:
    chunk: Chunk
    score: float


class Retriever:
    """Embed chunks once, then answer queries with ranked chunks."""

    def __init__(self, chunks: Sequence[Chunk], embedder: Embedder) -> None:
        self.chunks = list(chunks)
        self.embedder = embedder
        vectors = embedder.encode([c.text for c in self.chunks])
        self.index = VectorIndex(vectors)

    @property
    def backend(self) -> str:
        return self.index.backend

    def search(self, query: str, k: int = 5) -> list[SearchHit]:
        query_vector = self.embedder.encode([query])[0]
        return [
            SearchHit(chunk=self.chunks[pos], score=score)
            for pos, score in self.index.search(query_vector, k)
        ]


ScoreFn = Callable[[str, str], float]


def rerank(
    query: str,
    hits: Sequence[SearchHit],
    score_fn: ScoreFn,
    top_n: int = 5,
) -> list[SearchHit]:
    """Reorder candidate hits with a (query, passage) scoring function.

    The returned hits carry the reranker score, not the vector score, so
    downstream consumers can tell which stage produced the ranking.
    """
    rescored = [
        SearchHit(chunk=hit.chunk, score=float(score_fn(query, hit.chunk.text)))
        for hit in hits
    ]
    rescored.sort(key=lambda hit: hit.score, reverse=True)
    return rescored[:top_n]


class CrossEncoderReranker:
    """Cross-encoder reranker (ms-marco-MiniLM-L-6-v2), loaded lazily."""

    def __init__(self, model_name: str = RERANKER_MODEL) -> None:
        self.model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name)
        return self._model

    def score(self, query: str, passage: str) -> float:
        model = self._load()
        return float(model.predict([(query, passage)])[0])

    def rerank(self, query: str, hits: Sequence[SearchHit], top_n: int = 5) -> list[SearchHit]:
        return rerank(query, hits, self.score, top_n=top_n)


_WHITESPACE = re.compile(r"\s+")


def recall_at_k(hit_sources: Sequence[str], gold_source: str, k: int = 5) -> bool:
    """True when the gold source document appears in the top-k hit sources."""
    return gold_source in list(hit_sources)[:k]


def normalize_text(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip()
