# Knowledge Brain Retrieval

The Knowledge Brain (intelligence layer 1 in
[Six-Brain Platform](six-brain-platform.md)) is implemented locally in
`src/adjudge/retrieval.py`. It is evidence gathering only: retrieved
text is untrusted input, never overrides deterministic policy or
authorization, and — per
[Customer Data Governance](customer-data-governance.md) — tenant
filtering must happen before similarity ranking in multi-tenant
deployments. This local corpus is single-tenant documentation, so no
tenant filter applies here.

## Pipeline

```text
documents -> chunk -> embed -> index -> retrieve -> rerank -> evidence
```

1. **Chunk** — the corpus is split into deterministic 120-word windows
   with a 25-word overlap. Every chunk carries provenance: source
   document, chunk index, and a SHA-256 content hash
   (`chunk_id = "<source>#<index>"`).
2. **Embed** — `sentence-transformers/all-MiniLM-L6-v2`, run locally.
3. **Index** — FAISS `IndexFlatIP` over L2-normalized embeddings
   (cosine similarity), with a pure-Python cosine fallback when FAISS
   is not installed.
4. **Retrieve** — top-k chunks by cosine similarity to the query
   embedding.
5. **Rerank** — `cross-encoder/ms-marco-MiniLM-L-6-v2` re-scores the
   top 20 vector candidates down to the top 5.
6. **Evaluate** — `scripts/run_retrieval_eval.py` scores both
   configurations against the golden set in `eval/golden_queries.json`.

## Corpus

The corpus is this repository's own documentation: `README.md` plus
`docs/*.md` — 15 documents, chunked into 53 chunks. Nothing external is
ingested, and no customer data is involved.

## Measured results

Locally measured on 2026-12-01 by `scripts/run_retrieval_eval.py` on
the corpus above, against a golden set of 31 questions, each with one
known gold source document. Recall@5 means the gold source document
appears among the top 5 retrieved chunks. These are locally measured
results on a small documentation corpus — not source-reported
benchmark figures and not production metrics. Full per-question detail
is in [eval/RESULTS.md](../eval/RESULTS.md).

| Configuration | Recall@5 | Hits | Mean latency / query |
|---|---|---|---|
| Vector retrieval only | 0.871 | 27/31 | 54.1 ms |
| Vector + cross-encoder rerank | 1.000 | 31/31 | 4413.3 ms |

The reranker recovered all four questions that plain vector retrieval
missed, at roughly 80x the per-query latency on this local CPU run —
the expected quality/latency trade-off, and the reason reranking is a
separate, optional stage.

## Run it

```bash
python -m pip install -e ".[retrieval]"
python scripts/run_retrieval_eval.py --write-results
```

Unit tests for chunking, provenance, retrieval, and reranking live in
`tests/test_retrieval.py` and run under `make test` without model
downloads (they inject a deterministic test embedder).
