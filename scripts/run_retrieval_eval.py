#!/usr/bin/env python
"""Measure Knowledge Brain retrieval quality on the golden query set.

Pipeline: chunk -> embed -> index -> retrieve -> rerank -> evaluate.

Corpus: this repository's own documentation (README.md + docs/*.md).
Metric: Recall@5 -- a question counts as a hit when any chunk from its
gold source document appears in the top 5 results. Two configurations
are measured on identical chunks and embeddings:

  (a) vector only      -- top 5 of the FAISS cosine ranking
  (b) vector + rerank  -- cross-encoder reranking of the top 20 vector
                          candidates, then top 5

Usage:
    python -m pip install -e ".[retrieval]"
    python scripts/run_retrieval_eval.py [--write-results]

With --write-results the measured table is also written to
eval/RESULTS.md. Numbers are whatever this run actually measured;
nothing is hard-coded.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from adjudge.retrieval import (
    EMBEDDING_MODEL,
    RERANKER_MODEL,
    CrossEncoderReranker,
    Retriever,
    SentenceTransformerEmbedder,
    chunk_corpus,
    load_corpus,
    recall_at_k,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_K = 20
TOP_K = 5


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write-results",
        action="store_true",
        help="also write the measured results table to eval/RESULTS.md",
    )
    args = parser.parse_args()

    documents = load_corpus(REPO_ROOT)
    chunks = chunk_corpus(documents)
    golden = json.loads(
        (REPO_ROOT / "eval" / "golden_queries.json").read_text(encoding="utf-8")
    )
    questions = golden["questions"]

    embedder = SentenceTransformerEmbedder()
    retriever = Retriever(chunks, embedder)
    reranker = CrossEncoderReranker()

    vector_hits = 0
    rerank_hits = 0
    vector_latencies: list[float] = []
    rerank_latencies: list[float] = []
    rows: list[tuple[str, str, bool, bool]] = []

    for item in questions:
        question = item["question"]
        gold = item["gold_source"]

        start = time.perf_counter()
        top5 = retriever.search(question, k=TOP_K)
        vector_latencies.append(time.perf_counter() - start)
        vector_hit = recall_at_k([h.chunk.source for h in top5], gold, TOP_K)

        start = time.perf_counter()
        candidates = retriever.search(question, k=CANDIDATE_K)
        reranked = reranker.rerank(question, candidates, top_n=TOP_K)
        rerank_latencies.append(time.perf_counter() - start)
        rerank_hit = recall_at_k([h.chunk.source for h in reranked], gold, TOP_K)

        vector_hits += vector_hit
        rerank_hits += rerank_hit
        rows.append((question, gold, vector_hit, rerank_hit))

    n = len(questions)
    vector_recall = vector_hits / n
    rerank_recall = rerank_hits / n
    vector_ms = statistics.mean(vector_latencies) * 1000
    rerank_ms = statistics.mean(rerank_latencies) * 1000

    lines = [
        "# Retrieval evaluation — measured results",
        "",
        f"Measured locally on {date.today().isoformat()} by "
        "`scripts/run_retrieval_eval.py`. These are locally measured "
        "results on the documentation corpus below — not source-reported "
        "benchmark figures and not production metrics.",
        "",
        "## Setup",
        "",
        f"- Corpus: this repository's own documentation "
        f"({len(documents)} documents: README.md + docs/*.md)",
        f"- Chunks: {len(chunks)} (120-word windows, 25-word overlap, "
        "each with source + content-hash provenance)",
        f"- Embedding model: `{EMBEDDING_MODEL}` (local)",
        f"- Index: FAISS IndexFlatIP over L2-normalized embeddings "
        f"(backend reported by the run: {retriever.backend})",
        f"- Reranker: `{RERANKER_MODEL}` over the top {CANDIDATE_K} "
        f"vector candidates, re-scored to top {TOP_K}",
        f"- Golden set: {n} questions in `eval/golden_queries.json`, "
        "each with one known gold source document",
        f"- Metric: Recall@{TOP_K} — gold source document present in "
        "the top 5 retrieved chunks",
        "",
        "## Results",
        "",
        f"| Configuration | Recall@{TOP_K} | Hits | Mean latency / query |",
        "|---|---|---|---|",
        f"| Vector retrieval only | {vector_recall:.3f} | {vector_hits}/{n} "
        f"| {vector_ms:.1f} ms |",
        f"| Vector + cross-encoder rerank | {rerank_recall:.3f} | "
        f"{rerank_hits}/{n} | {rerank_ms:.1f} ms |",
        "",
        "## Per-question detail",
        "",
        "| # | Gold source | Vector | Reranked | Question |",
        "|---|---|---|---|---|",
    ]
    for i, (question, gold, v_hit, r_hit) in enumerate(rows, start=1):
        lines.append(
            f"| {i} | {gold} | {'hit' if v_hit else 'MISS'} | "
            f"{'hit' if r_hit else 'MISS'} | {question} |"
        )
    lines.append("")
    report = "\n".join(lines)

    print(report)
    if args.write_results:
        out = REPO_ROOT / "eval" / "RESULTS.md"
        out.write_text(report, encoding="utf-8")
        print(f"\nWrote {out.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
