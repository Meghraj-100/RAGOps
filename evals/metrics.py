"""Information retrieval metrics: Recall@K, MRR, and nDCG@10."""

import math
from typing import Iterable

from evals.matcher import passage_matches_chunk


def _matched_relevant_indices(chunk_content: str, passages: list[str]) -> set[int]:
    return {
        idx
        for idx, passage in enumerate(passages)
        if passage_matches_chunk(chunk_content, passage)
    }


def compute_query_metrics(
    retrieved_contents: list[str],
    relevant_passages: list[str],
    ks: Iterable[int] = (1, 3, 5, 10),
) -> dict[str, float]:
    """Compute Recall@K, MRR, and deduplicated binary nDCG@10 for a single query."""
    if not relevant_passages:
        raise ValueError("relevant_passages must not be empty")

    total_rel = len(relevant_passages)
    results: dict[str, float] = {}

    per_rank_matches = [
        _matched_relevant_indices(content, relevant_passages)
        for content in retrieved_contents
    ]

    for k in ks:
        covered: set[int] = set()
        for matched in per_rank_matches[:k]:
            covered.update(matched)
        results[f"recall@{k}"] = len(covered) / total_rel

    mrr_val = 0.0
    for rank_idx, matched in enumerate(per_rank_matches):
        if matched:
            mrr_val = 1.0 / (rank_idx + 1)
            break
    results["mrr"] = mrr_val

    # Deduplicated binary nDCG@10: each ground-truth passage can only earn gain once.
    seen_rel: set[int] = set()
    dcg = 0.0
    for rank_idx, matched in enumerate(per_rank_matches[:10]):
        newly_covered = matched - seen_rel
        if newly_covered:
            seen_rel.update(newly_covered)
            dcg += 1.0 / math.log2(rank_idx + 2)

    ideal_hits = min(total_rel, 10)
    idcg = sum(1.0 / math.log2(j + 2) for j in range(ideal_hits))
    results["ndcg@10"] = (dcg / idcg) if idcg > 0 else 0.0
    return results
