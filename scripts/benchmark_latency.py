"""Latency and concurrency benchmark script (retrieval-only + paced generation)."""

import argparse
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

import httpx
import numpy as np

QUESTIONS = [
    "How do you set hnsw.ef_search for a single query transaction in pgvector?",
    "What happens when an OpenTelemetry metric stream exceeds its cardinality limit?",
    "Why should you avoid blocking calls inside an async FastAPI endpoint?",
    "How does PostgreSQL normalize inflected words into lexemes for full-text search?",
    "Why can't summary quantiles be aggregated across replicated service instances?",
    "Compare HNSW and IVFFlat indexes in pgvector for memory and build speed.",
    "How does asyncio.to_thread handle contextvars propagation?",
    "What happens when HTTPX hits connect timeout versus read timeout?",
]


def summarize_latencies(records: list[dict], elapsed_sec: float) -> dict:
    ok = [r["latency_ms"] for r in records if r["status"] == 200]
    errors = [r for r in records if r["status"] != 200]
    rate_limited = sum(1 for r in records if r["status"] == 429)
    n = len(ok)
    p99_meaningful = n >= 1000
    return {
        "total_sent": len(records),
        "success_count": n,
        "error_count": len(errors),
        "http_429_count": rate_limited,
        "rps": round(len(records) / elapsed_sec, 2) if elapsed_sec > 0 else 0.0,
        "mean_ms": round(mean(ok), 2) if ok else 0.0,
        "p50_ms": round(float(np.percentile(ok, 50)), 2) if ok else 0.0,
        "p90_ms": round(float(np.percentile(ok, 90)), 2) if ok else 0.0,
        "p95_ms": round(float(np.percentile(ok, 95)), 2) if ok else 0.0,
        "p99_ms": round(float(np.percentile(ok, 99)), 2) if ok else 0.0,
        "max_ms": round(max(ok), 2) if ok else 0.0,
        "p99_statistically_meaningful": p99_meaningful,
        "embed_p50_ms": round(float(np.percentile([r["embedding_latency_ms"] for r in records if r["status"] == 200], 50)), 2) if ok else 0.0,
        "embed_p95_ms": round(float(np.percentile([r["embedding_latency_ms"] for r in records if r["status"] == 200], 95)), 2) if ok else 0.0,
        "retrieve_p50_ms": round(float(np.percentile([r["retrieval_latency_ms"] for r in records if r["status"] == 200], 50)), 2) if ok else 0.0,
        "retrieve_p95_ms": round(float(np.percentile([r["retrieval_latency_ms"] for r in records if r["status"] == 200], 95)), 2) if ok else 0.0,
    }


async def run_load(
    client: httpx.AsyncClient,
    endpoint: str,
    headers: dict,
    strategy: str,
    top_k: int,
    total_requests: int,
    warmup: int,
    concurrency: int,
    pace_seconds: float = 0.0,
) -> tuple[dict, list[dict]]:
    sem = asyncio.Semaphore(concurrency)
    records: list[dict] = []

    async def _one(idx: int) -> None:
        q = QUESTIONS[idx % len(QUESTIONS)]
        payload = {"question": q, "strategy": strategy, "top_k": top_k}
        async with sem:
            if pace_seconds > 0 and idx > 0:
                await asyncio.sleep(pace_seconds)
            t0 = time.perf_counter()
            try:
                resp = await client.post(endpoint, headers=headers, json=payload)
                elapsed_ms = (time.perf_counter() - t0) * 1000
                body = resp.json() if resp.status_code == 200 else {}
                records.append(
                    {
                        "idx": idx,
                        "status": resp.status_code,
                        "latency_ms": round(elapsed_ms, 3),
                        "embedding_latency_ms": body.get("embedding_latency_ms", 0.0),
                        "retrieval_latency_ms": body.get("retrieval_latency_ms", 0.0),
                        "generation_latency_ms": body.get("generation_latency_ms", 0.0),
                    }
                )
            except Exception as exc:
                records.append(
                    {
                        "idx": idx,
                        "status": 0,
                        "latency_ms": round((time.perf_counter() - t0) * 1000, 3),
                        "error": type(exc).__name__,
                    }
                )

    # Warm-up
    if warmup > 0:
        await asyncio.gather(*(_one(i) for i in range(warmup)))
        records.clear()

    t_start = time.perf_counter()
    await asyncio.gather(*(_one(i) for i in range(total_requests)))
    elapsed = time.perf_counter() - t_start

    summary = summarize_latencies(records, elapsed)
    summary["strategy"] = strategy
    summary["concurrency"] = concurrency
    summary["warmup_dropped"] = warmup
    return summary, records


async def fetch_backend_metric_histograms(client: httpx.AsyncClient) -> dict:
    """Parse real prometheus_client histogram buckets from GET /metrics and compute quantiles."""
    import re
    resp = await client.get("/metrics")
    if resp.status_code != 200:
        return {"error": f"status_{resp.status_code}"}

    buckets: dict[str, list[tuple[float, float]]] = {}
    sums: dict[str, float] = {}
    counts: dict[str, float] = {}
    line_re = re.compile(r'^([a-zA-Z0-9_:]+)(?:\{([^}]*)\})?\s+([0-9eE.+\-NaInf]+)$')

    for raw_line in resp.text.splitlines():
        if not raw_line or raw_line.startswith("#"):
            continue
        m = line_re.match(raw_line.strip())
        if not m:
            continue
        name, labels_str, val_str = m.groups()
        val = float(val_str)
        labels = {}
        if labels_str:
            for part in labels_str.split(","):
                if "=" in part:
                    k, v = part.split("=", 1)
                    labels[k.strip()] = v.strip().strip('"')
        strat = labels.get("strategy", "all")
        if name.endswith("_bucket") and "le" in labels:
            base = name[: -len("_bucket")]
            le = float("inf") if labels["le"] == "+Inf" else float(labels["le"])
            buckets.setdefault(f"{base}|{strat}", []).append((le, val))
        elif name.endswith("_sum"):
            sums[f"{name[:-4]}|{strat}"] = val
        elif name.endswith("_count"):
            counts[f"{name[:-6]}|{strat}"] = val

    def _prom_quantile(pts: list[tuple[float, float]], q: float) -> float:
        pts = sorted(pts, key=lambda x: x[0])
        total = pts[-1][1] if pts else 0.0
        if total <= 0:
            return 0.0
        rank = q * total
        prev_le, prev_c = 0.0, 0.0
        for le, c in pts:
            if le == float("inf"):
                return prev_le
            if c >= rank:
                if c == prev_c:
                    return le
                return prev_le + (le - prev_le) * (rank - prev_c) / (c - prev_c)
            prev_le, prev_c = le, c
        return prev_le

    out: dict = {}
    for key, pts in sorted(buckets.items()):
        cnt = counts.get(key, 0.0)
        if cnt <= 0:
            continue
        total_sum = sums.get(key, 0.0)
        out[key] = {
            "count": int(cnt),
            "mean_ms": round((total_sum / cnt) * 1000, 2),
            "p50_ms": round(_prom_quantile(pts, 0.50) * 1000, 2),
            "p95_ms": round(_prom_quantile(pts, 0.95) * 1000, 2),
        }
    return out


async def query_prometheus_stages(prom_url: str) -> dict:
    """Fetch real Prometheus stage histogram quantiles if Prometheus is reachable."""
    queries = {
        "embed_p50_s": 'histogram_quantile(0.50, sum(rate(rag_embedding_latency_seconds_bucket[15m])) by (le))',
        "embed_p95_s": 'histogram_quantile(0.95, sum(rate(rag_embedding_latency_seconds_bucket[15m])) by (le))',
        "retrieve_p50_s": 'histogram_quantile(0.50, sum(rate(rag_retrieval_latency_seconds_bucket[15m])) by (le, strategy))',
        "retrieve_p95_s": 'histogram_quantile(0.95, sum(rate(rag_retrieval_latency_seconds_bucket[15m])) by (le, strategy))',
        "rerank_p50_s": 'histogram_quantile(0.50, sum(rate(rag_reranking_latency_seconds_bucket[15m])) by (le))',
        "rerank_p95_s": 'histogram_quantile(0.95, sum(rate(rag_reranking_latency_seconds_bucket[15m])) by (le))',
        "generate_p50_s": 'histogram_quantile(0.50, sum(rate(rag_generation_latency_seconds_bucket[15m])) by (le))',
        "generate_p95_s": 'histogram_quantile(0.95, sum(rate(rag_generation_latency_seconds_bucket[15m])) by (le))',
    }
    out: dict = {}
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=5.0) as c:
            for name, expr in queries.items():
                r = await c.get(f"{prom_url.rstrip('/')}/api/v1/query", params={"query": expr})
                if r.status_code == 200:
                    data = r.json()
                    res = data.get("data", {}).get("result", [])
                    out[name] = [
                        {"metric": item.get("metric", {}), "value": item.get("value", [None, None])[1]}
                        for item in res
                    ]
    except Exception as exc:
        out["prometheus_error"] = type(exc).__name__
    return out


async def async_main(args: argparse.Namespace) -> None:
    headers = {
        "X-API-Key": args.api_key,
        "X-Bypass-Cache": "true",
    }
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    retrieval_summaries = []
    raw_timings = {}

    async with httpx.AsyncClient(base_url=args.base_url, trust_env=False, timeout=60.0) as client:
        for conc in args.concurrencies:
            for strat in args.retrieval_strategies:
                print(f"Benchmarking /api/v1/retrieve strategy={strat} conc={conc} n={args.requests} (warmup={args.warmup})...")
                summary, recs = await run_load(
                    client,
                    "/api/v1/retrieve",
                    headers,
                    strat,
                    args.top_k,
                    args.requests,
                    args.warmup,
                    conc,
                )
                retrieval_summaries.append(summary)
                raw_timings[f"retrieve_{strat}_c{conc}"] = recs
                print(
                    f"  ok={summary['success_count']} err={summary['error_count']} "
                    f"p50={summary['p50_ms']}ms p95={summary['p95_ms']}ms p99={summary['p99_ms']}ms rps={summary['rps']}"
                )

        gen_summaries = []
        if args.gen_requests > 0:
            print(f"Benchmarking /api/v1/query (paced generation) n={args.gen_requests} pace={args.gen_pace}s...")
            gs, grecs = await run_load(
                client,
                "/api/v1/query",
                headers,
                "vector-similarity",
                args.top_k,
                args.gen_requests,
                warmup=1,
                concurrency=1,
                pace_seconds=args.gen_pace,
            )
            gen_summaries.append(gs)
            raw_timings["query_generation_paced"] = grecs
            print(
                f"  ok={gs['success_count']} err={gs['error_count']} 429s={gs['http_429_count']} "
                f"p50={gs['p50_ms']}ms p95={gs['p95_ms']}ms"
            )

    prom_stages = await query_prometheus_stages(args.prometheus_url) if args.prometheus_url else {}
    async with httpx.AsyncClient(
        base_url=args.base_url, trust_env=False, timeout=20.0, follow_redirects=True
    ) as mclient:
        backend_histograms = await fetch_backend_metric_histograms(mclient)

    summary_path = out_dir / f"latency_summary_{ts}.json"
    raw_path = out_dir / f"latency_raw_{ts}.json"
    summary_payload = {
        "timestamp": ts,
        "base_url": args.base_url,
        "requests_per_strategy": args.requests,
        "warmup": args.warmup,
        "concurrencies": args.concurrencies,
        "retrieval_benchmarks": retrieval_summaries,
        "generation_benchmarks": gen_summaries,
        "backend_prometheus_stage_histograms": backend_histograms,
        "prometheus_stage_quantiles": prom_stages,
    }
    summary_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")
    raw_path.write_text(json.dumps(raw_timings), encoding="utf-8")
    print(f"Saved {summary_path} and {raw_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark RAGOps retrieval and generation latency")
    parser.add_argument("--base-url", default=os.environ.get("RAGOPS_BASE_URL", "http://localhost:8000"))
    parser.add_argument("--api-key", default=os.environ.get("API_KEY", ""))
    parser.add_argument("--prometheus-url", default=os.environ.get("PROMETHEUS_URL", ""))
    parser.add_argument("--requests", type=int, default=500)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--concurrencies", nargs="+", type=int, default=[1, 8])
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument(
        "--retrieval-strategies",
        nargs="+",
        default=["vector-similarity", "hybrid-search", "reranking"],
    )
    parser.add_argument("--gen-requests", type=int, default=12)
    parser.add_argument("--gen-pace", type=float, default=3.5)
    parser.add_argument("--out-dir", default="results")
    args = parser.parse_args()
    asyncio.run(async_main(args))


if __name__ == "__main__":
    main()
