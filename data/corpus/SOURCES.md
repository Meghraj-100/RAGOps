# Corpus Sources and Licenses

Every document in `data/corpus/` is retrieved from official open-source documentation under permissive licenses that permit redistribution with attribution.

| File | Title | Upstream URL | License | License URL |
|---|---|---|---|---|
| `fastapi_async.txt` | FastAPI — Concurrency and async / await | https://raw.githubusercontent.com/fastapi/fastapi/master/docs/en/docs/async.md | MIT | https://raw.githubusercontent.com/fastapi/fastapi/master/LICENSE |
| `fastapi_lifespan_events.txt` | FastAPI — Lifespan Events | https://raw.githubusercontent.com/fastapi/fastapi/master/docs/en/docs/advanced/events.md | MIT | https://raw.githubusercontent.com/fastapi/fastapi/master/LICENSE |
| `fastapi_dependencies.txt` | FastAPI — Dependencies | https://raw.githubusercontent.com/fastapi/fastapi/master/docs/en/docs/tutorial/dependencies/index.md | MIT | https://raw.githubusercontent.com/fastapi/fastapi/master/LICENSE |
| `python_asyncio_tasks.txt` | Python asyncio — Coroutines and Tasks | https://raw.githubusercontent.com/python/cpython/main/Doc/library/asyncio-task.rst | PSF-2.0 | https://raw.githubusercontent.com/python/cpython/main/LICENSE |
| `python_asyncio_sync.txt` | Python asyncio — Synchronization Primitives | https://raw.githubusercontent.com/python/cpython/main/Doc/library/asyncio-sync.rst | PSF-2.0 | https://raw.githubusercontent.com/python/cpython/main/LICENSE |
| `pgvector_readme.txt` | pgvector — Open-source vector similarity search for Postgres | https://raw.githubusercontent.com/pgvector/pgvector/master/README.md | PostgreSQL | https://raw.githubusercontent.com/pgvector/pgvector/master/LICENSE |
| `postgres_indexes.txt` | PostgreSQL Documentation — Indexes | https://raw.githubusercontent.com/postgres/postgres/master/doc/src/sgml/indices.sgml | PostgreSQL | https://raw.githubusercontent.com/postgres/postgres/master/COPYRIGHT |
| `postgres_fulltext.txt` | PostgreSQL Documentation — Full Text Search | https://raw.githubusercontent.com/postgres/postgres/master/doc/src/sgml/textsearch.sgml | PostgreSQL | https://raw.githubusercontent.com/postgres/postgres/master/COPYRIGHT |
| `prometheus_metric_types.txt` | Prometheus — Metric Types | https://raw.githubusercontent.com/prometheus/docs/main/docs/concepts/metric_types.md | Apache-2.0 | https://raw.githubusercontent.com/prometheus/docs/main/LICENSE |
| `prometheus_histograms.txt` | Prometheus — Histograms and Summaries | https://raw.githubusercontent.com/prometheus/docs/main/docs/practices/histograms.md | Apache-2.0 | https://raw.githubusercontent.com/prometheus/docs/main/LICENSE |
| `opentelemetry_traces.txt` | OpenTelemetry — Traces Concepts | https://raw.githubusercontent.com/open-telemetry/opentelemetry.io/main/content/en/docs/concepts/signals/traces.md | Apache-2.0 | https://raw.githubusercontent.com/open-telemetry/opentelemetry.io/main/LICENSE |
| `opentelemetry_metrics.txt` | OpenTelemetry — Metrics Concepts | https://raw.githubusercontent.com/open-telemetry/opentelemetry.io/main/content/en/docs/concepts/signals/metrics.md | Apache-2.0 | https://raw.githubusercontent.com/open-telemetry/opentelemetry.io/main/LICENSE |
| `docker_compose_model.txt` | Docker — Compose Application Model | https://raw.githubusercontent.com/docker/docs/main/content/manuals/compose/intro/compose-application-model.md | Apache-2.0 | https://raw.githubusercontent.com/docker/docs/main/LICENSE |
| `httpx_timeouts.txt` | HTTPX — Timeouts and Async Support | https://raw.githubusercontent.com/encode/httpx/master/docs/advanced/timeouts.md | BSD-3-Clause | https://raw.githubusercontent.com/encode/httpx/master/LICENSE.md |

## Excluded From Git (Optional Local Download)

- **IETF RFC 9110 (HTTP Semantics):** https://www.rfc-editor.org/rfc/rfc9110.txt — governed by BCP 78 / IETF Trust Legal Provisions (modifications/excerpting restricted outside the IETF Standards Process). Download locally with `python scripts/fetch_corpus.py --include-rfc`; excluded via `.gitignore`.
