# RAGOps — Production-Grade RAG Platform

A hardened, fully observable Retrieval-Augmented Generation platform built with **FastAPI**, **Next.js 14**, **PostgreSQL + pgvector**, and **OpenTelemetry**. All benchmark numbers in this README were produced by scripts that ran and whose raw outputs are saved in `results/`.

> **Eval metrics are PROVISIONAL** — queries in `evals/queries.jsonl` are `reviewed: false`. See `evals/REVIEW_SHEET.md` and the [human TODO](#human-todo).

---

## Architecture

```mermaid
flowchart TD
    Browser["Browser / Client"]
    FE["Next.js 14\n(App Router + Server Components)"]
    Proxy["Next.js API Route\n/api/v1/[...path]\n(server-only BACKEND_API_KEY)"]
    BE["FastAPI Backend\n(uvicorn, asyncpg pool)"]
    DB["PostgreSQL 16 + pgvector\nHNSW index · GIN FTS index"]
    Models["ML Models (preloaded)\nall-MiniLM-L6-v2\ncross-encoder/ms-marco-MiniLM-L-6-v2"]
    Groq["Groq API\nqwen/qwen3.8-27b"]
    OTel["OTel Collector\n(OTLP gRPC)"]
    Prom["Prometheus"]
    Tempo["Grafana Tempo"]
    Grafana["Grafana"]

    Browser --> FE
    FE --> Proxy
    Proxy -- "BACKEND_API_KEY\n(never reaches browser)" --> BE
    BE --> DB
    BE -- "asyncio.to_thread\n+ Semaphore(2)" --> Models
    BE -- "AsyncOpenAI\n+ retries + timeout" --> Groq
    BE --> OTel
    OTel --> Prom
    OTel --> Tempo
    Prom --> Grafana
    Tempo --> Grafana
```

**Request flow for a query:**
1. Browser POSTs to Next.js `/api/v1/query` — no API key in JS bundle
2. Next.js server route injects `BACKEND_API_KEY` and proxies to FastAPI
3. FastAPI validates key (constant-time), checks rate limit, validates Pydantic model
4. `retriever.py` runs the selected strategy (see below)
5. For `/query/stream`, generation is streamed as SSE through the proxy back to the browser
6. Every step emits OTel spans → Tempo; Prometheus counters/histograms scraped by Prometheus; logs as JSON with `trace_id`/`span_id`

---

## Retrieval Strategies

| Strategy | How it works |
|---|---|
| **vector-similarity** | `all-MiniLM-L6-v2` → cosine distance → HNSW index (`pgvector`) |
| **hybrid-search** | Vector + PostgreSQL FTS (`websearch_to_tsquery`, GIN index) fused with Reciprocal Rank Fusion (RRF k=20) |
| **reranking** | Hybrid retrieves N=20 candidates → `cross-encoder/ms-marco-MiniLM-L-6-v2` rescores → top-k returned |
| **multi-query** | 3 LLM-generated query variants run in parallel → results deduplicated by chunk id → RRF fusion |

All CPU-bound ML (embedding, reranking) is offloaded via `asyncio.to_thread` behind `asyncio.Semaphore(ML_CONCURRENCY_LIMIT)`. Models are loaded once at startup in the FastAPI lifespan, never lazily.

---

## Retrieval Quality (PROVISIONAL — awaiting human review of eval queries)

Evaluated on 15 test-split queries (35 dev | 15 test; 15 keyword, 25 paraphrased, 10 hard). Differences under ~5 points are not reliable at this dataset size.

| Strategy | R@1 | R@3 | R@5 | R@10 | MRR | nDCG@10 |
|---|---|---|---|---|---|---|
| random (baseline) | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| bm25-only (baseline) | 0.2000 | 0.3333 | 0.4000 | 0.4333 | 0.3278 | 0.3234 |
| vector-similarity | 0.1667 | 0.6667 | 0.6667 | 0.7333 | 0.4556 | 0.5007 |
| hybrid-search | 0.3667 | 0.6333 | **0.7000** | **0.7667** | **0.5422** | **0.5883** |
| reranking (N=20) | **0.5333** | 0.6000 | 0.6667 | 0.7333 | **0.6611** | **0.6429** |
| multi-query | 0.2000 | 0.6000 | 0.6667 | 0.7333 | 0.4328 | 0.4946 |

Reranking has the best MRR (precision at top-1) but costs ~1.3 s/request CPU vs 37 ms for vector. Hybrid offers the best Recall@5 at a moderate latency cost. All numbers are PROVISIONAL until `evals/REVIEW_SHEET.md` is reviewed.

---

## Latency Benchmarks (retrieval only, no LLM call)

500 requests per strategy × 2 concurrency levels, 20 warmup dropped. Measured locally on CPU-only hardware. p99 is **not statistically meaningful** at n=500.

| Strategy | Concurrency | p50 (ms) | p95 (ms) | RPS | Errors |
|---|---|---|---|---|---|
| vector-similarity | 1 | 37 | 47 | 28.1 | 0 |
| hybrid-search | 1 | 68 | 110 | 13.1 | 0 |
| reranking (CPU CrossEncoder) | 1 | 1,257 | 1,892 | 0.73 | 0 |
| vector-similarity | 8 | 261 | 323 | 30.2 | 0 |
| hybrid-search | 8 | 399 | 677 | 18.5 | 0 |
| reranking (semaphore=2) | 8 | 8,983 | 10,498 | 0.88 | 0 |

**Generation** (paced, 10 requests, 4.5 s inter-request to avoid rate limit): p50 = 774 ms, 0 HTTP 429s, 10/10 success. Source: `results/latency_summary_20261128_154044.json`.

---

## Event-Loop Isolation Proof

| Phase | `/health` latency during 600 ms embed |
|---|---|
| Before `asyncio.to_thread` | **619 ms** (health blocked by embedding) |
| After `asyncio.to_thread` | **17 ms** (health unaffected) |

Source: `results/event_loop_before.json`, `results/event_loop_after.json`.

---

## Index Performance (EXPLAIN ANALYZE)

| Query type | Method | Exec time | Buffers |
|---|---|---|---|
| Vector similarity | HNSW index scan | **0.323 ms** | 359 |
| Vector similarity | Seq Scan (baseline) | 1.354 ms | 2,168 |
| Full-text search | GIN bitmap scan | **14.549 ms** | 165 |
| Full-text search | Seq Scan (baseline) | 52.806 ms | 2,168 |

Full plans saved to `docs/explain/vector_hnsw_explain.txt` and `docs/explain/fts_gin_explain.txt`.

---

## API Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | None | Liveness — returns 200 immediately |
| GET | `/ready` | None | Readiness — checks DB pool + model loaded |
| GET | `/metrics` | None | Prometheus scrape endpoint |
| POST | `/api/v1/query` | `X-API-Key` | RAG query (non-streaming) |
| POST | `/api/v1/query/stream` | `X-API-Key` | RAG query with SSE streaming |
| POST | `/api/v1/retrieve` | `X-API-Key` | Retrieve chunks without generation |
| POST | `/api/v1/ingest` | `X-API-Key` | Ingest a document |
| GET | `/api/v1/documents` | `X-API-Key` | List documents |
| POST | `/api/v1/evaluate` | `X-API-Key` | Run evaluation harness |

**Strategy enum**: `vector-similarity` | `hybrid-search` | `reranking` | `multi-query`. Invalid → 422. Rate limit exceeded → 429. Upstream timeout → 504. Auth failure → 401. All errors return `{"error": "...", "request_id": "...", "trace_id": "..."}` — no stack traces or provider details leak to clients.

---

## Database Schema

```sql
-- documents: one row per ingested file
documents (id UUID PK, filename TEXT, content_hash TEXT, status TEXT, created_at TIMESTAMP)
-- partial unique index prevents duplicate completed docs:
UNIQUE INDEX uq_documents_completed_content_hash ON documents(content_hash)
  WHERE status='completed' AND content_hash IS NOT NULL

-- chunks: 512-char overlapping text segments with 384-dim embeddings
chunks (id UUID PK, document_id UUID FK, content TEXT, embedding VECTOR(384),
        chunk_index INT, created_at TIMESTAMP)
-- HNSW index for fast approximate nearest-neighbour:
INDEX idx_chunks_embedding_hnsw USING hnsw(embedding vector_cosine_ops) WITH (m=16, ef_construction=64)
-- GIN index for full-text search:
INDEX idx_chunks_content_fts USING gin(to_tsvector('english', content))

-- query_logs: every query + latency + strategy for observability
query_logs (id UUID PK, question TEXT, strategy TEXT, latency_ms FLOAT, ...)

-- evaluation_runs: per-strategy eval results
evaluation_runs (id UUID PK, strategy TEXT, metrics JSONB, created_at TIMESTAMP)
```

Schema managed by **Alembic** migrations. Run `alembic upgrade head` before starting the backend.

---

## Quick Start

### Prerequisites
- Docker Desktop ≥ 24, Docker Compose plugin
- A Groq API key (free tier works; paced generation to stay under 8k TPM)

### 1. Clone and configure

```bash
git clone https://github.com/your-org/ragops
cd ragops
cp .env.example .env
# Edit .env — set GROQ_API_KEY, generate API_KEY and BACKEND_API_KEY:
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 2. Start the stack

```bash
# If local PostgreSQL occupies port 5432:
export POSTGRES_PORT=5433

docker compose -p ragops up -d --build
# Backend has a 60-second start_period for model download on first run
docker compose -p ragops logs backend -f
```

Wait until you see `Application startup complete`.

### 3. Seed the corpus and run migrations

```bash
# Alembic runs automatically in the backend entrypoint
# Seed the 14-document evaluation corpus:
python scripts/seed.py
```

### 4. Verify

```bash
curl http://localhost:8000/health
curl http://localhost:8000/ready
curl -X POST http://localhost:8000/api/v1/retrieve \
  -H "X-API-Key: $(grep ^API_KEY .env | cut -d= -f2)" \
  -H "Content-Type: application/json" \
  -d '{"question":"How does HNSW indexing work?","strategy":"vector-similarity","top_k":5}'
```

### 5. Open the frontend

Navigate to `http://localhost:3000`.

Observability:
- **Grafana**: http://localhost:3001 (admin/admin)
- **Prometheus**: http://localhost:9090
- **Tempo**: via Grafana Explore

---

## Environment Variables

All config in `backend/app/core/config.py` (pydantic-settings). Full reference in `.env.example`. Key variables:

| Variable | Required | Default | Description |
|---|---|---|---|
| `API_KEY` | ✅ | — | Backend auth key (never `NEXT_PUBLIC_`) |
| `BACKEND_API_KEY` | ✅ | — | Key used by Next.js proxy only |
| `GROQ_API_KEY` | ✅ | — | Groq LLM API key |
| `DATABASE_URL` | ✅ | — | asyncpg connection string |
| `LLM_MODEL` | — | `qwen/qwen3.8-27b` | Groq model name |
| `CORS_ORIGINS` | — | `http://localhost:3000` | Comma-separated allowed origins |
| `ML_CONCURRENCY_LIMIT` | — | `2` | Max simultaneous embed/rerank threads |
| `RERANKER_ENABLED` | — | `true` | Disable cross-encoder for cost/latency |
| `RERANK_CANDIDATES` | — | `20` | Candidate pool size for reranking |
| `RRF_K` | — | `20` | RRF fusion constant |
| `TOP_K` | — | `5` | Default chunks returned |
| `RATE_LIMIT_QUERY` | — | `30/minute` | Per-IP query rate limit |
| `OTEL_ENABLED` | — | `true` | Enable OpenTelemetry tracing |

---

## Vercel Deployment

Set these environment variables in the Vercel dashboard (Settings → Environment Variables):

| Vercel Variable | Value |
|---|---|
| `BACKEND_API_KEY` | Generate: `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `API_URL_SERVER` | Your backend URL (server-side, e.g. `https://api.your-domain.com`) |
| `NEXT_PUBLIC_API_URL` | Same URL (browser-visible, no key) |
| `GROQ_API_KEY` | Your Groq API key |
| `DATABASE_URL` | `postgresql+asyncpg://...` to your production DB |

> The `NEXT_PUBLIC_API_KEY` variable has been **removed**. The API key never reaches the browser. Verify after build: `grep -r "BACKEND_API_KEY" .next/` should return 0 matches.

---

## Observability

The stack is wired end-to-end with OpenTelemetry:

- **FastAPI** auto-instrumented (`opentelemetry-instrumentation-fastapi`)
- **asyncpg / SQLAlchemy** auto-instrumented (`opentelemetry-instrumentation-sqlalchemy`)
- **HTTPX** auto-instrumented (Groq calls appear as spans)
- Structlog JSON logs include `trace_id` and `span_id` from active OTel context
- Custom Prometheus metrics: `rag_reranking_latency_seconds`, `rag_requests_total`, `llm_tokens_total`, `query_cache_hits_total`, `query_cache_misses_total`
- Prometheus alert rules in `observability/prometheus/alerts.yml` (3 rules: high error rate, high p95 latency, DB pool exhaustion)
- Grafana dashboard provisioned automatically at `observability/grafana/dashboards/rag-overview.json`

Run the observability verifier script after the stack is healthy:
```bash
python scripts/verify_observability.py --generate-traffic \
  --api-key $(grep ^API_KEY .env | cut -d= -f2) \
  --backend-url http://localhost:8000 \
  --prometheus-url http://localhost:9090 \
  --tempo-url http://localhost:3200 \
  --grafana-url http://localhost:3001
```

---

## Tests

```bash
# Backend (requires ragdb_test postgres with pgvector)
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://raguser:ragpass@127.0.0.1:5433/ragdb_test \
  .venv/Scripts/python -m pytest tests/ -v --cov=app
# → 65 passed, 71% coverage

# Frontend
cd frontend
npm test
# → 4 passed

# Eval dataset validation
python -m evals.validate
# → 50 queries passed (reviewed=0, all PROVISIONAL until human review)
```

CI runs on GitHub Actions: `.github/workflows/ci.yml`
- Bandit security scan
- Secret scan (no `BACKEND_API_KEY` or `NEXT_PUBLIC_API_KEY` in `.next/` bundle)
- pgvector integration tests (service container)
- Frontend lint + tsc + vitest + build

---

## Known Limitations

| Limitation | Impact | Mitigation |
|---|---|---|
| CrossEncoder runs on CPU | Reranking p50 = 1.26 s single-threaded | GPU instance or switch to Cohere Rerank API |
| Groq free tier: 8k TPM / 1k RPM | Generation rate-limited at scale | Paced requests; switch to pay-as-you-go |
| Eval set: 50 queries, 0 reviewed | Metrics are PROVISIONAL | Human review of `evals/REVIEW_SHEET.md` |
| p99 at n=500 not statistically meaningful | Stated explicitly in all benchmark output | Need n≥10,000 for reliable p99 |
| Multi-query strategy calls LLM for query expansion | 3× LLM calls per request | Cached expansions (not yet implemented) |
| No auth beyond API key | Single-tenant only | Add JWT/OAuth2 for multi-user |
| `RERANK_CANDIDATES=20` with corpus of 792 chunks | May not scale to larger corpora | Tune `HYBRID_CANDIDATE_MULTIPLIER` |

---

## Project Structure

```
RAGOps/
├── backend/
│   ├── app/
│   │   ├── core/          # config.py, exceptions.py, logging.py, security.py, rate_limit.py
│   │   ├── db/            # database.py (asyncpg pool)
│   │   ├── rag/           # embeddings.py, llm.py, retriever.py, ingestor.py, cache.py
│   │   ├── api/           # routes.py
│   │   └── observability/ # metrics.py
│   ├── alembic/           # DB migrations
│   └── tests/             # 65 tests, 71% coverage
├── frontend/
│   ├── app/
│   │   ├── api/v1/[...path]/ # Server-side proxy (BACKEND_API_KEY)
│   │   └── chat/, settings/, documents/, ...
│   └── __tests__/
├── data/corpus/           # 14 public docs + SOURCES.md
├── evals/                 # queries.jsonl, validate.py, run.py, REVIEW_SHEET.md
├── observability/
│   ├── prometheus/        # prometheus.yml, alerts.yml
│   ├── grafana/           # dashboards, datasources
│   └── otel-collector/    # otel-collector-config.yml
├── docs/explain/          # EXPLAIN ANALYZE outputs (HNSW + GIN)
├── results/               # Latency benchmarks, eval results, event-loop proof
├── scripts/               # seed.py, verify_observability.py, benchmark_latency.py
├── .env.example
├── docker-compose.yml
└── RESULTS.md             # Detailed results with all PROVISIONAL caveats
```

---

## Human TODO

Before claiming final metrics:

1. **Review eval queries**: Read `evals/REVIEW_SHEET.md`. For each query, verify the passage actually answers it. Set `"reviewed": true` in `evals/queries.jsonl` for passing queries. Run `python -m evals.validate` to confirm 0 unreviewed queries before final eval run.
2. **Set Vercel env vars**: See the [Vercel Deployment](#vercel-deployment) section above.
3. **Inspect Grafana**: After `docker compose up`, open http://localhost:3001 and verify "RAG Platform Overview" dashboard shows data after a few queries.
4. **Run verify_observability.py** against live stack and save output to `results/verify_observability_output.txt`.

---

## License

MIT. Corpus documents are redistributed under their original licenses — see `data/corpus/SOURCES.md`.
