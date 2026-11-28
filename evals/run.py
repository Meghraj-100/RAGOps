"""Reproducible evaluation runner: python -m evals.run."""

import argparse
import asyncio
import json
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

import numpy as np
from sqlalchemy import text

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.db.database import close_engine, get_session_factory  # noqa: E402
from app.rag.embeddings import preload_embedding_model  # noqa: E402
from app.rag.retriever import (  # noqa: E402
    RetrievedChunk,
    _fts_search,
    get_retriever,
    preload_reranker_model,
)
from evals.metrics import compute_query_metrics  # noqa: E402
from evals.validate import DEFAULT_QUERIES_PATH, validate_queries  # noqa: E402


async def _fetch_all_chunks(db) -> list[RetrievedChunk]:
    res = await db.execute(
        text(
            """
            SELECT c.id, c.document_id, c.content, c.chunk_index, d.filename AS document_filename
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE d.status = 'completed'
            """
        )
    )
    return [
        RetrievedChunk(
            chunk_id=str(r.id),
            document_id=str(r.document_id),
            document_filename=r.document_filename,
            content=r.content,
            chunk_index=r.chunk_index,
            score=0.0,
        )
        for r in res.fetchall()
    ]


async def _retrieve_for_strategy(
    strategy: str,
    query: str,
    db,
    top_k: int,
    all_chunks_cache: list[RetrievedChunk],
    rng: random.Random,
) -> tuple[list[RetrievedChunk], float, float]:
    if strategy == "random":
        t0 = time.perf_counter()
        sampled = rng.sample(all_chunks_cache, k=min(top_k, len(all_chunks_cache)))
        return sampled, 0.0, (time.perf_counter() - t0) * 1000
    if strategy == "bm25-only":
        t0 = time.perf_counter()
        chunks = await _fts_search(query, db, limit=top_k)
        return chunks, 0.0, (time.perf_counter() - t0) * 1000
    retriever = get_retriever(strategy)
    return await retriever.retrieve(query, db, top_k=top_k)


async def evaluate_strategy(
    strategy: str,
    cases: list[dict],
    top_k: int,
    session_factory,
    all_chunks_cache: list[RetrievedChunk],
    mq_delay_seconds: float = 0.0,
) -> dict:
    rng = random.Random(42)
    per_query = []
    latencies = []

    for idx, case in enumerate(cases):
        passages = [rel["passage"] for rel in case["relevant"]]
        t0 = time.perf_counter()
        error = None
        chunks: list[RetrievedChunk] = []
        emb_lat = 0.0
        ret_lat = 0.0

        async with session_factory() as db:
            try:
                chunks, emb_lat, ret_lat = await _retrieve_for_strategy(
                    strategy, case["query"], db, top_k, all_chunks_cache, rng
                )
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"

        elapsed_ms = (time.perf_counter() - t0) * 1000
        latencies.append(elapsed_ms)

        if error:
            metrics = {"recall@1": 0.0, "recall@3": 0.0, "recall@5": 0.0, "recall@10": 0.0, "mrr": 0.0, "ndcg@10": 0.0}
        else:
            metrics = compute_query_metrics([c.content for c in chunks], passages)

        per_query.append(
            {
                "qid": case["qid"],
                "type": case["type"],
                "split": case["split"],
                "reviewed": case["reviewed"],
                "latency_ms": round(elapsed_ms, 2),
                "embedding_latency_ms": round(emb_lat, 2),
                "retrieval_latency_ms": round(ret_lat, 2),
                "error": error,
                **{k: round(v, 4) for k, v in metrics.items()},
            }
        )

        if strategy == "multi-query" and mq_delay_seconds > 0 and idx < len(cases) - 1:
            await asyncio.sleep(mq_delay_seconds)

    def _agg(subset: list[dict]) -> dict:
        if not subset:
            return {"count": 0}
        valid_lat = [x["latency_ms"] for x in subset if x["error"] is None]
        return {
            "count": len(subset),
            "errors": sum(1 for x in subset if x["error"] is not None),
            "recall@1": round(mean(x["recall@1"] for x in subset), 4),
            "recall@3": round(mean(x["recall@3"] for x in subset), 4),
            "recall@5": round(mean(x["recall@5"] for x in subset), 4),
            "recall@10": round(mean(x["recall@10"] for x in subset), 4),
            "mrr": round(mean(x["mrr"] for x in subset), 4),
            "ndcg@10": round(mean(x["ndcg@10"] for x in subset), 4),
            "avg_latency_ms": round(mean(valid_lat), 2) if valid_lat else 0.0,
            "p50_latency_ms": round(float(np.percentile(valid_lat, 50)), 2) if valid_lat else 0.0,
            "p95_latency_ms": round(float(np.percentile(valid_lat, 95)), 2) if valid_lat else 0.0,
        }

    overall = _agg(per_query)
    by_type = {
        qtype: _agg([x for x in per_query if x["type"] == qtype])
        for qtype in ("keyword", "paraphrased", "hard")
    }

    return {
        "strategy": strategy,
        "overall": overall,
        "by_type": by_type,
        "easy_set_warning": overall.get("recall@5", 0.0) > 0.95,
        "per_query": per_query,
    }


async def run_ablations(dev_cases: list[dict], top_k: int, session_factory, all_chunks: list[RetrievedChunk], mq_delay: float) -> dict:
    settings = get_settings()
    ablations: dict[str, list[dict]] = {
        "rerank_candidates": [],
        "hybrid_rrf_k": [],
        "multi_query_variants": [],
    }

    orig_rerank_n = settings.rerank_candidates
    try:
        for n in (10, 20, 50):
            settings.rerank_candidates = n
            res = await evaluate_strategy("reranking", dev_cases, top_k, session_factory, all_chunks)
            ablations["rerank_candidates"].append({"N": n, **res["overall"]})
    finally:
        settings.rerank_candidates = orig_rerank_n

    orig_rrf_k = settings.rrf_k
    try:
        for k_val in (20, 60, 100):
            settings.rrf_k = k_val
            res = await evaluate_strategy("hybrid-search", dev_cases, top_k, session_factory, all_chunks)
            ablations["hybrid_rrf_k"].append({"rrf_k": k_val, **res["overall"]})
    finally:
        settings.rrf_k = orig_rrf_k

    orig_variants = settings.multi_query_variants
    try:
        for v in (1, 3, 5):
            settings.multi_query_variants = v
            res = await evaluate_strategy(
                "multi-query", dev_cases, top_k, session_factory, all_chunks, mq_delay_seconds=mq_delay
            )
            ablations["multi_query_variants"].append({"variants": v, **res["overall"]})
    finally:
        settings.multi_query_variants = orig_variants

    return ablations


def _render_markdown(payload: dict) -> str:
    tag = "PROVISIONAL (unreviewed queries present)" if payload["provisional"] else "FINAL (reviewed)"
    lines = [
        f"# Evaluation Summary — {tag}",
        "",
        f"- **Timestamp (UTC):** {payload['timestamp']}",
        f"- **Split:** `{payload['split']}` ({payload['num_queries']} queries)",
        f"- **Top-K:** {payload['top_k']}",
        f"- **Note:** Sample size is {payload['num_queries']} queries; differences under ~5 percentage points are not statistically reliable at this size.",
        "",
        "## Strategy Comparison",
        "",
        "| Strategy | Count | Errors | R@1 | R@3 | R@5 | R@10 | MRR | nDCG@10 | Avg ms | P95 ms | Flag |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for s in payload["strategies"]:
        o = s["overall"]
        flag = "Recall@5 > 0.95 (too easy)" if s["easy_set_warning"] else "-"
        lines.append(
            f"| `{s['strategy']}` | {o['count']} | {o['errors']} | "
            f"{o['recall@1']:.4f} | {o['recall@3']:.4f} | {o['recall@5']:.4f} | {o['recall@10']:.4f} | "
            f"{o['mrr']:.4f} | {o['ndcg@10']:.4f} | {o['avg_latency_ms']:.2f} | {o['p95_latency_ms']:.2f} | {flag} |"
        )

    lines.extend(["", "## Breakdown by Query Type", ""])
    for s in payload["strategies"]:
        lines.append(f"### `{s['strategy']}`")
        lines.append("")
        lines.append("| Type | Count | R@1 | R@3 | R@5 | R@10 | MRR | nDCG@10 |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        for qtype in ("keyword", "paraphrased", "hard"):
            t = s["by_type"][qtype]
            if t["count"] == 0:
                continue
            lines.append(
                f"| `{qtype}` | {t['count']} | {t['recall@1']:.4f} | {t['recall@3']:.4f} | "
                f"{t['recall@5']:.4f} | {t['recall@10']:.4f} | {t['mrr']:.4f} | {t['ndcg@10']:.4f} |"
            )
        lines.append("")

    if payload.get("ablations"):
        lines.extend(["## Dev Ablations", ""])
        for name, rows in payload["ablations"].items():
            lines.append(f"### `{name}`")
            lines.append("")
            keys = list(rows[0].keys()) if rows else []
            lines.append("| " + " | ".join(keys) + " |")
            lines.append("|" + "|".join(["---"] * len(keys)) + "|")
            for r in rows:
                lines.append("| " + " | ".join(str(r[k]) for k in keys) + " |")
            lines.append("")

    return "\n".join(lines) + "\n"


async def async_main(args: argparse.Namespace) -> None:
    if args.db_url:
        os.environ["DATABASE_URL"] = args.db_url
        get_settings.cache_clear()

    cases = validate_queries(
        queries_path=Path(args.queries),
        require_reviewed=not args.allow_unreviewed,
        split=args.split,
    )
    provisional = any(not c["reviewed"] for c in cases)

    preload_embedding_model()
    preload_reranker_model()

    session_factory = get_session_factory()
    async with session_factory() as db:
        all_chunks = await _fetch_all_chunks(db)

    if not all_chunks:
        raise RuntimeError("Database contains 0 completed chunks. Run scripts/seed.py first.")

    strategies = args.strategies
    strategy_results = []
    for strat in strategies:
        print(f"Evaluating strategy={strat} on {len(cases)} queries (split={args.split})...")
        res = await evaluate_strategy(
            strat,
            cases,
            args.top_k,
            session_factory,
            all_chunks,
            mq_delay_seconds=args.mq_delay,
        )
        strategy_results.append(res)
        o = res["overall"]
        print(
            f"  R@1={o['recall@1']:.4f} R@5={o['recall@5']:.4f} R@10={o['recall@10']:.4f} "
            f"MRR={o['mrr']:.4f} nDCG@10={o['ndcg@10']:.4f} avg={o['avg_latency_ms']:.1f}ms err={o['errors']}"
        )

    ablations = None
    if args.ablations:
        dev_cases = validate_queries(
            queries_path=Path(args.queries),
            require_reviewed=not args.allow_unreviewed,
            split="dev",
        )
        print(f"Running dev ablations on {len(dev_cases)} dev queries...")
        ablations = await run_ablations(dev_cases, args.top_k, session_factory, all_chunks, args.mq_delay)

    await close_engine()

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "timestamp": ts,
        "split": args.split,
        "top_k": args.top_k,
        "num_queries": len(cases),
        "provisional": provisional,
        "corpus_chunks": len(all_chunks),
        "strategies": strategy_results,
        "ablations": ablations,
    }
    json_path = out_dir / f"eval_{ts}_{args.split}.json"
    md_path = out_dir / f"eval_{ts}_{args.split}.md"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_text = _render_markdown(payload)
    md_path.write_text(md_text, encoding="utf-8")
    print(f"\nSaved evaluation results to {json_path} and {md_path}")
    print(md_text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RAGOps retrieval evaluation")
    parser.add_argument("--queries", default=str(DEFAULT_QUERIES_PATH))
    parser.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument(
        "--strategies",
        nargs="+",
        default=["random", "bm25-only", "vector-similarity", "hybrid-search", "reranking", "multi-query"],
    )
    parser.add_argument("--allow-unreviewed", action="store_true")
    parser.add_argument("--ablations", action="store_true")
    parser.add_argument("--mq-delay", type=float, default=1.5)
    parser.add_argument("--db-url", default=None)
    parser.add_argument("--out-dir", default=str(ROOT_DIR / "results"))
    args = parser.parse_args()
    asyncio.run(async_main(args))


if __name__ == "__main__":
    main()
