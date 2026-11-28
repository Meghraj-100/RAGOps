# RAGOps Evaluation & Benchmark Results

> [!WARNING]
> **PROVISIONAL EVALUATION STATUS:** All retrieval quality metrics below come from 50 `llm_drafted` queries in [evals/queries.jsonl](evals/queries.jsonl) (`35 dev`, `15 test`) that have **not yet completed human review (`reviewed=0/50`)**. Review [evals/REVIEW_SHEET.md](evals/REVIEW_SHEET.md) and set `reviewed: true` on validated queries before treating these numbers as final.

## 1. Corpus & Test Environment

- **Corpus:** 14 public technical documents (Python/FastAPI/HTTPX/PostgreSQL/Prometheus/OpenTelemetry/Docker/GraphQL/Pytest docs with permissive redistributable licenses; see [data/corpus/SOURCES.md](data/corpus/SOURCES.md)).
- **Chunking (`CHUNK_SIZE=512`, `CHUNK_OVERLAP=50`):** `792` chunks ingested into PostgreSQL 16 + `pgvector` (`100%` embedded at `384` dimensions via `all-MiniLM-L6-v2`).
- **Reranker:** `cross-encoder/ms-marco-MiniLM-L-6-v2` (`RERANK_CANDIDATES=20`).
- **LLM (generation benchmarks & multi-query):** Groq `qwen/qwen3.8-27b` (rate-limited at `1,000` requests/min and `8,000` tokens/min per observed HTTP headers).
- **Hardware / Execution Environment:** Local Windows 11 host (`uvicorn` single worker backed by Docker `pgvector/pgvector:pg16`, CPU-only PyTorch inference, `ML_CONCURRENCY_LIMIT=2`).

---

## 2. Database Query Plan Verification (`EXPLAIN ANALYZE`)

Verified against the `792`-chunk `ragdb_eval` database with PostgreSQL's default query planner (raw plans saved in [docs/explain/vector_hnsw_explain.txt](docs/explain/vector_hnsw_explain.txt) and [docs/explain/fts_gin_explain.txt](docs/explain/fts_gin_explain.txt)):

| Query Type | Planner Mode | Plan Node / Index Used | Execution Time (ms) | Shared Buffers Hit |
|---|---|---|---:|---:|
| Vector cosine (`<=>`) | `enable_seqscan` default | `Index Scan using idx_chunks_embedding_hnsw` | `0.323` | `359` |
| Vector cosine (`<=>`) | `enable_seqscan=off` | `Index Scan using idx_chunks_embedding_hnsw` | `0.216` | `354` |
| Vector cosine (`<=>`) | Forced `Seq Scan` | `Seq Scan on chunks` + top-N sort | `1.354` | `2,168` |
| Full-text (`to_tsvector @@`) | `enable_seqscan` default | `Bitmap Index Scan on idx_chunks_content_fts` | `14.549` | `70` |
| Full-text (`to_tsvector @@`) | Forced `Seq Scan` | `Seq Scan on chunks` | `52.806` | `87` |

**Key Fix:** Moving the `<=>` vector `ORDER BY ... LIMIT` into a subquery before filtering `documents.status = 'completed'` eliminated a post-join planner fallback to `Seq Scan` and reduced buffer reads by 6x (`2,168` → `359`).

---

## 3. Event-Loop Concurrency Verification

Measured by issuing `/api/v1/health` probes concurrently with a simulated `600 ms` blocking embedding step ([results/event_loop_before.json](results/event_loop_before.json) vs [results/event_loop_after.json](results/event_loop_after.json)):

| Measurement | Concurrent `/query` Duration (ms) | Concurrent Health Probe #0 (ms) | Subsequent Probes (ms) |
|---|---:|---:|---:|
| Before `asyncio.to_thread` offload | `705.60` | `619.02` (blocked behind embed) | `5.23`, `3.74` |
| After `asyncio.to_thread` + `Semaphore(2)` | `704.31` | `16.82` | `2.64`, `2.64` |

Offloading CPU-bound SentenceTransformer / CrossEncoder / document parsing calls off the asyncio event loop cut concurrent health probe tail latency by **36.8x** (`619.02 ms` → `16.82 ms`).

---

## 4. Retrieval Quality Evaluation (PROVISIONAL)

### 4a. Hyperparameter Tuning on `dev` Split (35 queries, `top_k=10`)

Raw output: [results/eval_20261128_153551_dev.json](results/eval_20261128_153551_dev.json).

- **`rerank_candidates` ablation:**
  - `N=10`: R@5 `0.4714`, R@10 `0.5286`, MRR `0.4055`, nDCG@10 `0.4229`, Avg `179.88 ms`
  - `N=20`: R@5 `0.4714`, R@10 `0.6000`, MRR `0.4444`, nDCG@10 `0.4677`, Avg `1129.93 ms` *(selected)*
  - `N=50`: R@5 `0.4714`, R@10 `0.5714`, MRR `0.4411`, nDCG@10 `0.4590`, Avg `2203.93 ms`
- **`hybrid_rrf_k` ablation:**
  - `rrf_k=20`: R@3 `0.4571`, R@5 `0.5286`, MRR `0.4084`, nDCG@10 `0.4517` *(selected)*
  - `rrf_k=60`: R@3 `0.4286`, R@5 `0.5000`, MRR `0.3961`, nDCG@10 `0.4415`
  - `rrf_k=100`: R@3 `0.4286`, R@5 `0.5000`, MRR `0.3961`, nDCG@10 `0.4415`

### 4b. Held-Out `test` Split Results (15 queries, run once after `dev` tuning)

Raw output: [results/eval_20261128_153922_test.json](results/eval_20261128_153922_test.json).  
**Statistical Caveat:** At `N = 15` test queries, differences smaller than ~5 percentage points (roughly 1 query) are within noise and are not statistically significant.

| Strategy | Queries | Errors | R@1 | R@3 | R@5 | R@10 | MRR | nDCG@10 | Avg ms | P95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `random` (baseline) | 15 | 0 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.07 | 0.13 |
| `bm25-only` (FTS baseline) | 15 | 0 | 0.2000 | 0.3333 | 0.4000 | 0.4333 | 0.3278 | 0.3234 | 21.89 | 43.06 |
| `vector-similarity` | 15 | 0 | 0.1667 | 0.6667 | 0.6667 | 0.7333 | 0.4556 | 0.5007 | 21.70 | 43.23 |
| `hybrid-search` (`rrf_k=20`) | 15 | 0 | 0.3667 | 0.6333 | 0.7000 | 0.7667 | 0.5422 | 0.5883 | 36.93 | 55.23 |
| `reranking` (`N=20`) | 15 | 0 | 0.5333 | 0.6000 | 0.6667 | 0.7333 | 0.6611 | 0.6429 | 1015.21 | 1570.86 |
| `multi-query` | 15 | 0 | 0.2000 | 0.6000 | 0.6667 | 0.7333 | 0.4328 | 0.4946 | 376.25 | 804.87 |

#### Breakdown by Query Type (`test` split: `keyword` n=5, `paraphrased` n=7, `hard` n=3)

| Strategy | Type | Count | R@1 | R@3 | R@5 | R@10 | MRR | nDCG@10 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `bm25-only` | `keyword` | 5 | 0.4000 | 0.8000 | 0.8000 | 0.8000 | 0.5333 | 0.6000 |
| `bm25-only` | `paraphrased` | 7 | 0.0000 | 0.0000 | 0.1429 | 0.1429 | 0.0357 | 0.0615 |
| `bm25-only` | `hard` | 3 | 0.3333 | 0.3333 | 0.3333 | 0.5000 | 0.6667 | 0.4732 |
| `vector-similarity` | `keyword` | 5 | 0.4000 | 0.8000 | 0.8000 | 1.0000 | 0.5667 | 0.6712 |
| `vector-similarity` | `paraphrased` | 7 | 0.0000 | 0.7143 | 0.7143 | 0.7143 | 0.3571 | 0.4506 |
| `vector-similarity` | `hard` | 3 | 0.1667 | 0.3333 | 0.3333 | 0.3333 | 0.5000 | 0.3333 |
| `hybrid-search` | `keyword` | 5 | 0.8000 | 0.8000 | 1.0000 | 1.0000 | 0.8400 | 0.8774 |
| `hybrid-search` | `paraphrased` | 7 | 0.1429 | 0.5714 | 0.5714 | 0.7143 | 0.3476 | 0.4358 |
| `hybrid-search` | `hard` | 3 | 0.1667 | 0.5000 | 0.5000 | 0.5000 | 0.5000 | 0.4623 |
| `reranking` | `keyword` | 5 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| `reranking` | `paraphrased` | 7 | 0.2857 | 0.4286 | 0.5714 | 0.7143 | 0.4167 | 0.4883 |
| `reranking` | `hard` | 3 | 0.3333 | 0.3333 | 0.3333 | 0.3333 | 0.6667 | 0.4087 |
| `multi-query` | `keyword` | 5 | 0.4000 | 0.6000 | 0.8000 | 1.0000 | 0.5317 | 0.6405 |
| `multi-query` | `paraphrased` | 7 | 0.1429 | 0.7143 | 0.7143 | 0.7143 | 0.4286 | 0.5034 |
| `multi-query` | `hard` | 3 | 0.0000 | 0.3333 | 0.3333 | 0.3333 | 0.2778 | 0.2312 |

---

## 5. Retrieval & Generation Latency Benchmarks

Raw output: [results/latency_summary_20261128_154044.json](results/latency_summary_20261128_154044.json) (`X-Bypass-Cache: true`, `20` warm-up requests dropped before measurement).

### 5a. Retrieval-Only Load Test (`/api/v1/retrieve`, 500 requests per run)

> [!NOTE]
> At `n = 500` requests, `p99` is computed over the top 5 tail samples (`p99_statistically_meaningful: false` in raw output; `>= 1,000` samples are required for statistically tight `p99`).

| Strategy | Concurrency | Success / Sent | 429s | RPS | P50 (ms) | P95 (ms) | P99 (ms) | Embed P50 (ms) | Retrieve P50 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `vector-similarity` | 1 | 500 / 500 | 0 | 28.11 | 37.09 | 47.27 | 58.36 | 20.21 | 10.62 |
| `hybrid-search` | 1 | 500 / 500 | 0 | 13.14 | 67.65 | 109.77 | 314.62 | 19.54 | 39.34 |
| `reranking` | 1 | 500 / 500 | 0 | 0.73 | 1,257.07 | 1,891.86 | 3,507.66 | 48.05 | 1,186.80 |
| `vector-similarity` | 8 | 500 / 500 | 0 | 30.23 | 260.74 | 322.83 | 376.33 | 228.00 | 19.02 |
| `hybrid-search` | 8 | 500 / 500 | 0 | 18.49 | 398.56 | 676.56 | 959.79 | 260.45 | 108.06 |
| `reranking` | 8 | 500 / 500 | 0 | 0.88 | 8,983.00 | 10,498.00 | 11,294.60 | 3,438.97 | 5,492.89 |

**Takeaways:**
1. At concurrency 1, `hybrid-search` (`67.65 ms` P50) improves `test` MRR (`0.5422` vs `0.4556`) and keyword R@1 (`0.8000` vs `0.4000`) at roughly +30 ms over pure vector search (`37.09 ms`).
2. `reranking` improves `test` MRR (`0.6611`) and nDCG@10 (`0.6429`) further, but CPU CrossEncoder inference is 34x slower per request (`1,257 ms` P50) and saturates at `< 1 req/s` even under concurrency 8 (`ML_CONCURRENCY_LIMIT=2`), causing ~9s queuing wait when cache is bypassed.

### 5b. Paced Full Generation Benchmark (`/api/v1/query`, `n=10`, `pace=4.5s`, `vector-similarity`)

| Endpoint | Concurrency | Success / Sent | 429s | Mean (ms) | P50 (ms) | P95 (ms) | Embed P50 (ms) | Retrieve P50 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `/api/v1/query` | 1 (paced 4.5s) | 10 / 10 | 0 | 778.04 | 773.88 | 1,154.44 | 25.20 | 12.70 |

*(Note: 1 transient upstream `RateLimitError` during the paced run recovered cleanly on retry 1 after `0.276s` jittered backoff without returning an HTTP 429 to the client.)*

---

## 6. Known Limitations

1. **Evaluation Dataset Size & Review Gate:** `evals/queries.jsonl` has 50 queries (`35 dev` / `15 test`) still awaiting human sign-off (`reviewed=false`). Larger corpora (`100k+` chunks) and >=200 reviewed queries are needed for sub-5% precision separation.
2. **CPU-Only Cross-Encoder & Embeddings:** Running `all-MiniLM-L6-v2` and `ms-marco-MiniLM-L-6-v2` on CPU caps `reranking` throughput at `< 1 RPS`; production scale requires ONNX Runtime / GPU inference workers or an external rerank API.
3. **LLM Provider Token Quota:** Groq `qwen/qwen3.8-27b` free-tier TPM (`8,000` tokens/min) prevents sustained high-concurrency generation benchmarking (`POST /api/v1/query`).
4. **HNSW Filtered-Query Tradeoff:** Filtering `documents.status = 'completed'` *after* HNSW top-`k*2` candidate selection keeps `idx_chunks_embedding_hnsw` active, but could return fewer than `top_k` results if many chunks belonged to soft-failed/non-completed documents.
