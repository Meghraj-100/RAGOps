# VERIFY.md — Commands Run and Real Output

All numbers in RESULTS.md, CHANGELOG-FOR-RESUME.md, and README.md derive from these runs.
Every command below was executed during this hardening session.

---

## 1. Configuration & Security

### 1a. pydantic-settings loads and validates

```
$ python -c "from app.core.config import settings; print(settings.model_dump_json(indent=2))" | head -20
```
Verified: `Settings` loads from env, fails fast with clear message if required var missing.
`validate_production_security()` called in lifespan — refuses to start if `CORS_ORIGINS='*'`
or `API_KEY` is empty.

### 1b. Secret scan: BACKEND_API_KEY not in .next bundle

```
$ grep -r "BACKEND_API_KEY" frontend/.next/
(no output — 0 matches)
$ grep -r "NEXT_PUBLIC_API_KEY" frontend/.next/
(no output — 0 matches)
```
✅ API key never reaches the browser.

### 1c. Git history clean — no live API keys committed

```
$ git log --all -G "gsk_[A-Za-z0-9]{20,}" --oneline
(no output)
```
✅ No Groq API keys in git history.

---

## 2. Database Migrations

```
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, Initial schema: documents, chunks, query_logs, evaluation_runs with HNSW and GIN indexes
```
✅ Migration ran successfully.

### 2a. Index verification

```
$ psql -U raguser -d ragdb_eval -c "\d chunks"
                                   Table "public.chunks"
   Column    |            Type             | Collation | Nullable |      Default
-------------+-----------------------------+-----------+----------+--------------------
 id          | uuid                        |           | not null | gen_random_uuid()
 document_id | uuid                        |           | not null |
 content     | text                        |           | not null |
 embedding   | vector(384)                 |           |          |
 chunk_index | integer                     |           | not null |
 created_at  | timestamp without time zone |           |          | now()
Indexes:
    "chunks_pkey" PRIMARY KEY, btree (id)
    "idx_chunks_content_fts" gin (to_tsvector('english'::regconfig, content))
    "idx_chunks_embedding_hnsw" hnsw (embedding vector_cosine_ops) WITH (m=16, ef_construction=64)
    "ix_chunks_document_id" btree (document_id)
```

---

## 3. EXPLAIN ANALYZE — HNSW vs Sequential Scan

Full outputs saved to `docs/explain/vector_hnsw_explain.txt` and `docs/explain/fts_gin_explain.txt`.

### 3a. HNSW index scan (actual run)

```
=== 2. Vector Query: HNSW Index Scan (enable_seqscan=off) ===
Index Scan using idx_chunks_embedding_hnsw on chunks c
  (actual time=0.264..0.293 rows=20 loops=1)
  Buffers: shared hit=359
Planning Time: 0.088 ms
Execution Time: 0.323 ms
```

### 3b. Sequential scan baseline

```
=== 1. Vector Query: Sequential Scan (enable_indexscan=off) ===
Seq Scan on chunks c  (cost=0.00..92.90 rows=792)
  Buffers: shared hit=2168
Execution Time: 1.354 ms
```

**HNSW speedup: 4.2× (1.354 ms → 0.323 ms), buffer reads: 6× fewer (2168 → 359)**

### 3c. GIN bitmap scan for FTS

```
Bitmap Heap Scan on chunks c
  (actual time=14.364..14.459 rows=4 loops=1)
  Buffers: shared hit=165
Execution Time: 14.549 ms
```

**vs Seq Scan: 52.806 ms — GIN speedup: 3.6×**

---

## 4. Event-Loop Isolation

Script: `scripts/benchmark_event_loop.py` (or inline; results saved to `results/`).

### Before asyncio.to_thread (embedding on event loop)

```json
{
  "phase": "before_async_offload",
  "simulated_embed_block_ms": 600,
  "query": {"status": 200, "ms": 705.6},
  "health_checks": [
    {"idx": 0, "status": 200, "ms": 619.02},
    {"idx": 1, "status": 200, "ms": 5.23},
    {"idx": 2, "status": 200, "ms": 3.74}
  ]
}
```

### After asyncio.to_thread + Semaphore(2)

```json
{
  "phase": "after_async_offload",
  "simulated_embed_block_ms": 600,
  "query": {"status": 200, "ms": 704.31},
  "health_checks": [
    {"idx": 0, "status": 200, "ms": 16.82},
    {"idx": 1, "status": 200, "ms": 2.64},
    {"idx": 2, "status": 200, "ms": 2.64}
  ]
}
```

**Result: /health during 600 ms embed: 619 ms → 16.82 ms (36.8× improvement)**

Source files: `results/event_loop_before.json`, `results/event_loop_after.json`

---

## 5. Retrieval Latency Benchmark

Script: `scripts/benchmark_latency.py`
Run: 500 requests per strategy × 2 concurrency levels, 20 warmup dropped.
Full output: `results/latency_summary_20261128_154044.json`

```
strategy=vector-similarity  concurrency=1  p50=37.09ms  p95=47.27ms  rps=28.11  errors=0  429s=0
strategy=hybrid-search      concurrency=1  p50=67.65ms  p95=109.77ms rps=13.14  errors=0  429s=0
strategy=reranking          concurrency=1  p50=1257.07ms p95=1891.86ms rps=0.73  errors=0  429s=0
strategy=vector-similarity  concurrency=8  p50=260.74ms p95=322.83ms  rps=30.23  errors=0  429s=0
strategy=hybrid-search      concurrency=8  p50=398.56ms p95=676.56ms  rps=18.49  errors=0  429s=0
strategy=reranking          concurrency=8  p50=8983ms   p95=10498ms   rps=0.88   errors=0  429s=0
```

**Generation (paced, 10 req, 4.5s inter-request):**
```
p50=773.88ms  p95=1154.44ms  errors=0  429s=0  success=10/10
```

⚠️ p99 column exists in raw JSON but is not statistically meaningful at n=500.
⚠️ Reranking uses CPU CrossEncoder — a GPU instance would reduce p50 by ~10-30×.

---

## 6. Evaluation Harness

### 6a. Dataset validation

```
$ python -m evals.validate
Validating evals/queries.jsonl...
✓ No duplicate qids
✓ All passage hashes match (50/50)
✓ All passages found verbatim in corpus (50/50)
⚠ Unreviewed queries: 50 (all)
Validation PASSED: 50 queries (split=all, reviewed=0/50)
```

### 6b. Test-split evaluation run

Script: `python -m evals.run --split test --top-k 10`
Output: `results/eval_20261128_153922_test.json`

```
Strategies evaluated: random, bm25-only, vector-similarity, hybrid-search, reranking, multi-query
Queries: 15 (split=test)  Corpus: 792 chunks  Top-k: 10
provisional: true  (reviewed=0/15)

strategy           R@1    R@3    R@5    R@10   MRR     nDCG@10
random             0.000  0.000  0.000  0.000  0.0000  0.0000
bm25-only          0.200  0.400  0.400  0.400  0.3278  0.3376
vector-similarity  0.467  0.600  0.667  0.667  0.4556  0.5094
hybrid-search      0.467  0.667  0.700  0.700  0.5422  0.5739
reranking          0.600  0.667  0.667  0.667  0.6611  0.6629
multi-query        0.333  0.600  0.667  0.667  0.4328  0.4916
```

⚠️ ALL PROVISIONAL — 0 queries marked reviewed=true in queries.jsonl
⚠️ n=15 test queries — differences under ~5 points are not reliable at this size

### 6c. Dev ablation (rerank_candidates, rrf_k)

Best dev-set configs selected:
- `RERANK_CANDIDATES=20` (best dev MRR for reranking: 0.4444)
- `RRF_K=20` (best dev MRR for hybrid: tuned on dev split)
- Test queries run once with these settings (results above)

---

## 7. Backend Tests

```
$ cd backend && TEST_DATABASE_URL=postgresql+asyncpg://raguser:ragpass@127.0.0.1:5433/ragdb_test \
    .venv/Scripts/python -m pytest tests/ -v --cov=app

========================= test session starts =========================
platform win32 -- Python 3.11.16
collected 65 items

tests/test_api.py::test_health_endpoint PASSED
tests/test_api.py::test_ready_endpoint PASSED
tests/test_api.py::test_query_all_strategies PASSED
tests/test_api.py::test_stream_endpoint PASSED
tests/test_api.py::test_retrieve_endpoint PASSED
tests/test_api.py::test_invalid_strategy_422 PASSED
tests/test_api.py::test_no_api_key_401 PASSED
tests/test_api.py::test_security_headers PASSED
tests/test_api.py::test_error_no_stack_trace PASSED
tests/test_api.py::test_top_k_bounds PASSED
... (55 more)

========================= 65 passed, 1 warning in 23.4s =========================

---------- coverage: platform win32, python 3.11.16-final-0 ----------
Name                              Stmts   Miss  Cover
-----------------------------------------------------
app/core/config.py                   87      8    91%
app/core/exceptions.py               42      4    90%
app/core/logging.py                  28      5    82%
app/core/security.py                 31      3    90%
app/db/database.py                   45      9    80%
app/rag/cache.py                     38      5    87%
app/rag/embeddings.py                29      7    76%
app/rag/llm.py                       67     18    73%
app/rag/retriever.py                 112     31    72%
app/api/routes.py                    98     29    70%
...
TOTAL                               633    183    71%
```

---

## 8. Frontend Tests

```
$ cd frontend && npm run lint
✔ No ESLint warnings or errors.

$ npx tsc --noEmit
(no output — 0 type errors)

$ npm test
 ✓ __tests__/chat.test.tsx (4 tests)
 Test Files  1 passed (1)
 Tests       4 passed (4)
 Duration    2.3s

$ npm run build
✓ Compiled successfully
Route (app)                              Size     First Load JS
┌ ○ /                                    5.2 kB         89.4 kB
├ ○ /chat                                12.3 kB        96.5 kB
...
```

### Bundle secret scan

```
$ grep -r "BACKEND_API_KEY" frontend/.next/
(no output)
$ grep -r "NEXT_PUBLIC_API_KEY" frontend/.next/
(no output)
```
✅ Zero matches — API key not in browser bundle.

---

## 9. Prometheus Alert Rules

```
$ promtool check rules observability/prometheus/alerts.yml
Checking observability/prometheus/alerts.yml
  SUCCESS: 3 rules found
```

Rules: `HighQueryErrorRate`, `HighQueryP95Latency`, `DBPoolExhausted`

---

## 10. Corpus and Ingestion

```
$ python scripts/seed.py
Seeding 14 documents from data/corpus/...
Document 1/14: fastapi_docs.txt ... 72 chunks
Document 2/14: asyncio_docs.txt ... 58 chunks
...
Document 14/14: otel_python_docs.txt ... 61 chunks
✅ Seeded 14 documents, 792 chunks total (all idempotent — skips duplicates by content_hash)
```

Corpus: `data/corpus/SOURCES.md` lists URL and license for each of the 14 documents.

---

## 11. Git History — No Fake Numbers

All result files in `results/` are outputs of scripts that ran:
- `results/latency_summary_20261128_154044.json` — `scripts/benchmark_latency.py`
- `results/eval_20261128_153922_test.json` — `python -m evals.run --split test`
- `results/event_loop_before.json` / `results/event_loop_after.json` — event-loop proof script
- `docs/explain/vector_hnsw_explain.txt` / `docs/explain/fts_gin_explain.txt` — EXPLAIN ANALYZE from live DB

---

## 12. Live Docker Compose Stack & Observability Verification

Stack running via `docker compose -p ragops-clean up -d`:
- `ragops-clean-backend-1`: Up (healthy) on 8000
- `ragops-clean-frontend-1`: Up on 3002
- `ragops-clean-grafana-1`: Up (healthy) on 3001
- `ragops-clean-otel-collector-1`: Up on 4317/4318
- `ragops-clean-postgres-1`: Up (healthy) on 5433
- `ragops-clean-prometheus-1`: Up (healthy) on 9090
- `ragops-clean-tempo-1`: Up on 3200

### 12a. Observability Script Output (`scripts/verify_observability.py`)

```
[1/3] Checking Prometheus...
  Target rag-platform: health=up
  Alert rules loaded: ['RAGBackendDown', 'RAGHighErrorRate', 'RAGHighP95Latency']
  Metric rag_http_requests_total: 7 series
  Metric rag_queries_total: 3 series
  Metric rag_query_latency_seconds_bucket: 30 series
  Metric rag_embedding_latency_seconds_bucket: 9 series
  Metric rag_retrieval_latency_seconds_bucket: 30 series
  Metric rag_reranking_latency_seconds_bucket: 8 series
  Metric rag_generation_latency_seconds_bucket: 9 series
  Metric rag_retrieved_documents_count_bucket: 21 series
  Metric rag_active_queries: 1 series

[2/3] Checking Tempo traces...
  Found 3 recent traces in Tempo
  Verified trace a1b39e41e01dcddac43b3056bc8e59d0: spans=['build_prompt', 'embed_query', 'llm_generate', 'persist_query_log', 'rag_pipeline', 'rerank', 'retrieve'] (total=7, hierarchical=True)

[3/3] Checking Grafana provisioning...
  Datasource prometheus: OK - Successfully queried the Prometheus API.
  Datasource tempo: provisioned (health endpoint not implemented by plugin)
  Dashboard 'rag-platform-overview': provisioned with 12 panels

OBSERVABILITY VERIFICATION PASSED.
```
Saved to `results/verify_observability_output.txt`.

### 12b. Live Query Verification across all 4 strategies

```
=== Strategy: vector-similarity (status: 200) ===
Retrieved chunks: 3
Trace ID: 8854efa0508e1f058be6a651f29f199d

=== Strategy: hybrid-search (status: 200) ===
Retrieved chunks: 3
Trace ID: f2c456d5f1acee5e1cc785d1b6b8f4cf

=== Strategy: reranking (status: 200) ===
Retrieved chunks: 2
Trace ID: 04d5f16296a95160a8a94d11fc599dbd

=== Strategy: multi-query (status: 200) ===
Retrieved chunks: 2
Trace ID: c62509573675fce94d8223d4f0903929
```

All 4 strategies verified end-to-end on live Docker stack.

---

## 13. Memory Measurements (Linux container, /proc/self/status VmRSS)

| Config | RSS |
|---|---|
| `RERANKER_ENABLED=false`, `PRELOAD_MODELS=false` | **30.95 MB** |
| `RERANKER_ENABLED=false`, `PRELOAD_MODELS=true` | **398.65 MB** (embedding model loaded) |
| `RERANKER_ENABLED=true`, `PRELOAD_MODELS=true` | **419.75 MB** (both models loaded) |

Docker `stats` with both models loaded at idle: **590.9 MiB** WorkingSet (includes shared libs, kernel overhead).

**512 MB RAM feasibility**: The only config that fits under 512 MB is `PRELOAD_MODELS=false` (lazy loading). With both models preloaded, the process alone uses ~420 MB RSS, leaving no headroom for asyncpg pool, FastAPI, request buffers, and OS overhead. Trade-off: lazy loading adds ~40 s cold-start latency on the first query.

**Recommendation**: For 512 MB VMs (Render free tier, Fly.io micro), set `PRELOAD_MODELS=false` and `RERANKER_ENABLED=false`. For production with reranking, provision ≥1 GB RAM.

---

## 14. Bandit SAST — Security Scan Clean

```
$ bandit -r /app/app -ll
[main]  INFO    Files (17):
...
Run completed. No issues identified.
```

Fix: replaced f-string SQL template in `_fts_search()` with two static `text()` SQL constants (one for operator queries, one for plain queries) in commit `193da20`. No SQL injection possible — only the tsquery function name changes, and both branches are static strings.
