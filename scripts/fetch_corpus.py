"""Fetch redistributable public documentation into data/corpus/ and generate SOURCES.md."""

import argparse
import html
import re
import urllib.request
from pathlib import Path

CORPUS_DIR = Path(__file__).resolve().parent.parent / "data" / "corpus"

DOCUMENTS = [
    {
        "filename": "fastapi_async.txt",
        "title": "FastAPI — Concurrency and async / await",
        "url": "https://raw.githubusercontent.com/fastapi/fastapi/master/docs/en/docs/async.md",
        "license": "MIT",
        "license_url": "https://raw.githubusercontent.com/fastapi/fastapi/master/LICENSE",
        "format": "md",
    },
    {
        "filename": "fastapi_lifespan_events.txt",
        "title": "FastAPI — Lifespan Events",
        "url": "https://raw.githubusercontent.com/fastapi/fastapi/master/docs/en/docs/advanced/events.md",
        "license": "MIT",
        "license_url": "https://raw.githubusercontent.com/fastapi/fastapi/master/LICENSE",
        "format": "md",
    },
    {
        "filename": "fastapi_dependencies.txt",
        "title": "FastAPI — Dependencies",
        "url": "https://raw.githubusercontent.com/fastapi/fastapi/master/docs/en/docs/tutorial/dependencies/index.md",
        "license": "MIT",
        "license_url": "https://raw.githubusercontent.com/fastapi/fastapi/master/LICENSE",
        "format": "md",
    },
    {
        "filename": "python_asyncio_tasks.txt",
        "title": "Python asyncio — Coroutines and Tasks",
        "url": "https://raw.githubusercontent.com/python/cpython/main/Doc/library/asyncio-task.rst",
        "license": "PSF-2.0",
        "license_url": "https://raw.githubusercontent.com/python/cpython/main/LICENSE",
        "format": "rst",
    },
    {
        "filename": "python_asyncio_sync.txt",
        "title": "Python asyncio — Synchronization Primitives",
        "url": "https://raw.githubusercontent.com/python/cpython/main/Doc/library/asyncio-sync.rst",
        "license": "PSF-2.0",
        "license_url": "https://raw.githubusercontent.com/python/cpython/main/LICENSE",
        "format": "rst",
    },
    {
        "filename": "pgvector_readme.txt",
        "title": "pgvector — Open-source vector similarity search for Postgres",
        "url": "https://raw.githubusercontent.com/pgvector/pgvector/master/README.md",
        "license": "PostgreSQL",
        "license_url": "https://raw.githubusercontent.com/pgvector/pgvector/master/LICENSE",
        "format": "md",
    },
    {
        "filename": "postgres_indexes.txt",
        "title": "PostgreSQL Documentation — Indexes",
        "url": "https://raw.githubusercontent.com/postgres/postgres/master/doc/src/sgml/indices.sgml",
        "license": "PostgreSQL",
        "license_url": "https://raw.githubusercontent.com/postgres/postgres/master/COPYRIGHT",
        "format": "sgml",
    },
    {
        "filename": "postgres_fulltext.txt",
        "title": "PostgreSQL Documentation — Full Text Search",
        "url": "https://raw.githubusercontent.com/postgres/postgres/master/doc/src/sgml/textsearch.sgml",
        "license": "PostgreSQL",
        "license_url": "https://raw.githubusercontent.com/postgres/postgres/master/COPYRIGHT",
        "format": "sgml",
    },
    {
        "filename": "prometheus_metric_types.txt",
        "title": "Prometheus — Metric Types",
        "url": "https://raw.githubusercontent.com/prometheus/docs/main/docs/concepts/metric_types.md",
        "license": "Apache-2.0",
        "license_url": "https://raw.githubusercontent.com/prometheus/docs/main/LICENSE",
        "format": "md",
    },
    {
        "filename": "prometheus_histograms.txt",
        "title": "Prometheus — Histograms and Summaries",
        "url": "https://raw.githubusercontent.com/prometheus/docs/main/docs/practices/histograms.md",
        "license": "Apache-2.0",
        "license_url": "https://raw.githubusercontent.com/prometheus/docs/main/LICENSE",
        "format": "md",
    },
    {
        "filename": "opentelemetry_traces.txt",
        "title": "OpenTelemetry — Traces Concepts",
        "url": "https://raw.githubusercontent.com/open-telemetry/opentelemetry.io/main/content/en/docs/concepts/signals/traces.md",
        "license": "Apache-2.0",
        "license_url": "https://raw.githubusercontent.com/open-telemetry/opentelemetry.io/main/LICENSE",
        "format": "md",
    },
    {
        "filename": "opentelemetry_metrics.txt",
        "title": "OpenTelemetry — Metrics Concepts",
        "url": "https://raw.githubusercontent.com/open-telemetry/opentelemetry.io/main/content/en/docs/concepts/signals/metrics.md",
        "license": "Apache-2.0",
        "license_url": "https://raw.githubusercontent.com/open-telemetry/opentelemetry.io/main/LICENSE",
        "format": "md",
    },
    {
        "filename": "docker_compose_model.txt",
        "title": "Docker — Compose Application Model",
        "url": "https://raw.githubusercontent.com/docker/docs/main/content/manuals/compose/intro/compose-application-model.md",
        "license": "Apache-2.0",
        "license_url": "https://raw.githubusercontent.com/docker/docs/main/LICENSE",
        "format": "md",
    },
    {
        "filename": "httpx_timeouts.txt",
        "title": "HTTPX — Timeouts and Async Support",
        "url": "https://raw.githubusercontent.com/encode/httpx/master/docs/advanced/timeouts.md",
        "license": "BSD-3-Clause",
        "license_url": "https://raw.githubusercontent.com/encode/httpx/master/LICENSE.md",
        "format": "md",
    },
]


def _fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "ragops-corpus-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _clean_sgml(raw: str) -> str:
    text = re.sub(r"<!--.*?-->", " ", raw, flags=re.DOTALL)
    text = re.sub(r"</?(para|title|sect\d|chapter|programlisting|listitem|row|entry|note|tip|caution)[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _clean_markdown(raw: str) -> str:
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            raw = parts[2]
    return raw.strip()


def fetch_all(include_rfc: bool = False) -> None:
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    sources_lines = [
        "# Corpus Sources and Licenses",
        "",
        "Every document in `data/corpus/` is retrieved from official open-source documentation under permissive licenses that permit redistribution with attribution.",
        "",
        "| File | Title | Upstream URL | License | License URL |",
        "|---|---|---|---|---|",
    ]

    for doc in DOCUMENTS:
        raw = _fetch_text(doc["url"])
        if doc["format"] == "sgml":
            cleaned = _clean_sgml(raw)
        elif doc["format"] == "md":
            cleaned = _clean_markdown(raw)
        else:
            cleaned = raw.strip()

        out_path = CORPUS_DIR / doc["filename"]
        out_path.write_text(cleaned + "\n", encoding="utf-8")
        sources_lines.append(
            f"| `{doc['filename']}` | {doc['title']} | {doc['url']} | {doc['license']} | {doc['license_url']} |"
        )
        print(f"Fetched {doc['filename']} ({len(cleaned)} chars)")

    if include_rfc:
        rfc_url = "https://www.rfc-editor.org/rfc/rfc9110.txt"
        rfc_raw = _fetch_text(rfc_url)
        rfc_path = CORPUS_DIR / "rfc9110_http_semantics.txt"
        rfc_path.write_text(rfc_raw, encoding="utf-8")
        print(f"Fetched {rfc_path.name} ({len(rfc_raw)} chars) [kept out of git per IETF TLP]")

    sources_lines.extend(
        [
            "",
            "## Excluded From Git (Optional Local Download)",
            "",
            "- **IETF RFC 9110 (HTTP Semantics):** https://www.rfc-editor.org/rfc/rfc9110.txt — governed by BCP 78 / IETF Trust Legal Provisions (modifications/excerpting restricted outside the IETF Standards Process). Download locally with `python scripts/fetch_corpus.py --include-rfc`; excluded via `.gitignore`.",
        ]
    )
    (CORPUS_DIR / "SOURCES.md").write_text("\n".join(sources_lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--include-rfc", action="store_true")
    args = parser.parse_args()
    fetch_all(include_rfc=args.include_rfc)
