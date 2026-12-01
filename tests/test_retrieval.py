import hashlib
import math
from pathlib import Path

from adjudge.retrieval import (
    Chunk,
    Retriever,
    SearchHit,
    chunk_corpus,
    chunk_text,
    load_corpus,
    recall_at_k,
    rerank,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class HashingEmbedder:
    """Deterministic bag-of-words embedder for tests (no model download)."""

    dim = 512

    def encode(self, texts):
        vectors = []
        for text in texts:
            vector = [0.0] * self.dim
            for token in text.lower().split():
                bucket = int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim
                vector[bucket] += 1.0
            norm = math.sqrt(sum(x * x for x in vector)) or 1.0
            vectors.append([x / norm for x in vector])
        return vectors


FIXTURE_DOCS = [
    (
        "docs/watermarks.md",
        "The watermark advances only after a successful refresh run. "
        "A failed extraction never advances the watermark and the prior "
        "verified artifact is preserved for the dashboard.",
    ),
    (
        "docs/threats.md",
        "Prompt injection in retrieved documents is controlled by treating "
        "retrieved content as untrusted input and never executing document "
        "instructions as policy.",
    ),
    (
        "docs/ownership.md",
        "Every waiver has a named owner, an approver, a reason, a scope, "
        "and an expiry date. An expired waiver is treated as no waiver.",
    ),
]


def test_chunking_is_deterministic_with_provenance():
    text = " ".join(f"word{i}" for i in range(300))
    first = chunk_text(text, "docs/example.md", chunk_words=100, overlap_words=20)
    second = chunk_text(text, "docs/example.md", chunk_words=100, overlap_words=20)
    assert first == second
    assert len(first) > 1
    for i, chunk in enumerate(first):
        assert chunk.source == "docs/example.md"
        assert chunk.chunk_index == i
        assert chunk.chunk_id == f"docs/example.md#{i}"
        assert chunk.content_hash.startswith("sha256:")


def test_chunking_overlap_shares_words():
    text = " ".join(f"w{i}" for i in range(50))
    chunks = chunk_text(text, "a.md", chunk_words=30, overlap_words=10)
    assert len(chunks) == 2
    tail = chunks[0].text.split()[-10:]
    head = chunks[1].text.split()[:10]
    assert tail == head


def test_chunking_empty_text_yields_no_chunks():
    assert chunk_text("", "a.md") == []
    assert chunk_text("single", "a.md")[0].text == "single"


def test_retrieval_finds_expected_doc_in_top_5():
    chunks = chunk_corpus(FIXTURE_DOCS, chunk_words=40, overlap_words=5)
    retriever = Retriever(chunks, HashingEmbedder())
    cases = [
        ("does a failed extraction advance the watermark?", "docs/watermarks.md"),
        ("how is prompt injection in retrieved documents controlled?", "docs/threats.md"),
        ("what happens when a waiver is expired?", "docs/ownership.md"),
    ]
    for question, gold in cases:
        hits = retriever.search(question, k=5)
        assert recall_at_k([h.chunk.source for h in hits], gold, k=5), question


def test_rerank_reorders_by_scorer():
    chunks = chunk_corpus(FIXTURE_DOCS, chunk_words=40, overlap_words=5)
    hits = [SearchHit(chunk=c, score=0.0) for c in chunks]

    def boost_threats(query: str, passage: str) -> float:
        return 1.0 if "injection" in passage else 0.0

    reordered = rerank("anything", hits, boost_threats, top_n=2)
    assert len(reordered) == 2
    assert reordered[0].chunk.source == "docs/threats.md"
    assert reordered[0].score == 1.0


def test_real_corpus_chunks_all_carry_provenance():
    documents = load_corpus(REPO_ROOT)
    assert len(documents) >= 10
    chunks = chunk_corpus(documents)
    assert chunks
    sources = {c.source for c in chunks}
    assert "README.md" in sources
    for chunk in chunks:
        assert isinstance(chunk, Chunk)
        assert chunk.source in sources
        assert chunk.chunk_id == f"{chunk.source}#{chunk.chunk_index}"
        assert chunk.content_hash.startswith("sha256:")
