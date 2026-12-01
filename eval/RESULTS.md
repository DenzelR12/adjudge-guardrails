# Retrieval evaluation — measured results

Measured locally on 2026-12-01 by `scripts/run_retrieval_eval.py`. These are locally measured results on the documentation corpus below — not source-reported benchmark figures and not production metrics.

## Setup

- Corpus: this repository's own documentation (15 documents: README.md + docs/*.md)
- Chunks: 53 (120-word windows, 25-word overlap, each with source + content-hash provenance)
- Embedding model: `sentence-transformers/all-MiniLM-L6-v2` (local)
- Index: FAISS IndexFlatIP over L2-normalized embeddings (backend reported by the run: faiss)
- Reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2` over the top 20 vector candidates, re-scored to top 5
- Golden set: 31 questions in `eval/golden_queries.json`, each with one known gold source document
- Metric: Recall@5 — gold source document present in the top 5 retrieved chunks

## Results

| Configuration | Recall@5 | Hits | Mean latency / query |
|---|---|---|---|
| Vector retrieval only | 0.871 | 27/31 | 54.1 ms |
| Vector + cross-encoder rerank | 1.000 | 31/31 | 4413.3 ms |

## Per-question detail

| # | Gold source | Vector | Reranked | Question |
|---|---|---|---|---|
| 1 | README.md | hit | hit | What public dataset does the initial benchmark use, and who released it? |
| 2 | README.md | hit | hit | What share of ads did the LLM rate good compared with human experts? |
| 3 | README.md | MISS | hit | What happens to a metric claim when its verification status is unverifiable? |
| 4 | README.md | MISS | hit | Does a creative-quality label predict engagement, clicks, or purchases? |
| 5 | docs/architecture.md | hit | hit | What is the difference between the control plane and the data plane? |
| 6 | docs/architecture.md | hit | hit | Can retrieved source text override system policy or authorize access? |
| 7 | docs/architecture.md | MISS | hit | What does a source refresh failure do to the last verified artifact? |
| 8 | docs/metric-governance.md | hit | hit | What provenance fields must a governed metric carry? |
| 9 | docs/metric-governance.md | hit | hit | When must a metric-bearing report fail its release gate? |
| 10 | docs/runbook.md | hit | hit | What must be registered before connecting a new source? |
| 11 | docs/runbook.md | hit | hit | Should the watermark advance after a validation error during a refresh run? |
| 12 | docs/threat-model.md | hit | hit | How is prompt injection in retrieved documents controlled? |
| 13 | docs/threat-model.md | hit | hit | What controls protect against evaluation-data poisoning? |
| 14 | docs/dashboard-architecture.md | hit | hit | What is the watermark rule for dashboard refresh? |
| 15 | docs/dashboard-architecture.md | hit | hit | Which two databases implement the same source contract for the dashboard? |
| 16 | docs/customer-data-governance.md | hit | hit | Must RAG retrieval filter by tenant before similarity ranking? |
| 17 | docs/six-brain-platform.md | hit | hit | What are the six intelligence layers of the platform? |
| 18 | docs/six-brain-platform.md | hit | hit | Which production actions require explicit human approval under the authority rule? |
| 19 | docs/operating-model.md | hit | hit | Who approves a metric definition, denominator, and freshness SLA? |
| 20 | docs/operating-model.md | MISS | hit | What happens when a source check fails or a schema changes unexpectedly? |
| 21 | docs/advertiser-campaign-intelligence-brain.md | hit | hit | Why was a sixth brain added instead of relying on a global rubric? |
| 22 | docs/advertiser-campaign-intelligence-brain.md | hit | hit | If advertiser authorization cannot be verified, does the brain fail closed and return no context? |
| 23 | docs/advertiser-campaign-intelligence-brain.md | hit | hit | What fields must every advertiser context record carry? |
| 24 | docs/scoring-scope-and-roadmap.md | hit | hit | What does the public ad creative quality dataset include? |
| 25 | docs/scoring-scope-and-roadmap.md | hit | hit | What future rubric dimensions might a creative-quality score evaluate, such as headline clarity? |
| 26 | docs/insight-layer.md | hit | hit | What sections does the make report decision-health digest contain? |
| 27 | docs/insight-layer.md | hit | hit | Does an expired waiver still count as an active waiver in the report? |
| 28 | docs/insight-layer.md | hit | hit | Is the make report command allowed to mutate the metric registry or waivers? |
| 29 | docs/ownership-signals.md | hit | hit | Why can enforcement gates alone not answer who owns an outcome? |
| 30 | docs/ownership-signals.md | hit | hit | How does the definition of done change under ownership signals? |
| 31 | docs/local-demo.md | hit | hit | Is the local demo data real customer data? |
