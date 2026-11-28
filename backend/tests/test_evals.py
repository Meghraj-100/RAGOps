"""Unit tests for evals.matcher, evals.metrics, and evals.validate."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.services.ingestion import chunk_text
from evals.matcher import passage_matches_chunk
from evals.metrics import compute_query_metrics
from evals.validate import validate_queries


class TestPassageMatcherAcrossChunkSizes:
    SAMPLE_DOC = (
        "Introductory text before the target section. " * 6
        + "With approximate indexes, filtering is applied after the index is scanned. "
        "If a condition matches 10% of rows, with HNSW and the default hnsw.ef_search of 40, "
        "only 4 rows will match on average. "
        + "Trailing section text discussing partitioning and maintenance work memory. " * 8
    )
    PASSAGE = (
        "With approximate indexes, filtering is applied after the index is scanned. "
        "If a condition matches 10% of rows, with HNSW and the default hnsw.ef_search of 40, "
        "only 4 rows will match on average."
    )

    def test_matches_across_chunk_sizes_256_512_1024(self):
        for cs, ov in ((256, 64), (512, 50), (1024, 100)):
            chunks = chunk_text(self.SAMPLE_DOC, chunk_size=cs, overlap=ov)
            matched = [c for c in chunks if passage_matches_chunk(c, self.PASSAGE)]
            assert len(matched) >= 1, f"Expected match at chunk_size={cs}, overlap={ov}"

    def test_rejects_unrelated_chunk(self):
        unrelated = "Docker Compose merges YAML lists by appending elements across multiple files."
        assert not passage_matches_chunk(unrelated, self.PASSAGE)


class TestIRMetrics:
    def test_single_passage_metrics(self):
        retrieved = ["unrelated A", "target passage text here", "unrelated B"]
        metrics = compute_query_metrics(retrieved, ["target passage text here"])
        assert metrics["recall@1"] == 0.0
        assert metrics["recall@3"] == 1.0
        assert metrics["recall@5"] == 1.0
        assert metrics["mrr"] == 0.5
        assert 0.6 < metrics["ndcg@10"] < 0.7

    def test_multi_passage_deduplicates_dcg(self):
        retrieved = ["passage one", "passage one repeated", "passage two"]
        metrics = compute_query_metrics(retrieved, ["passage one", "passage two"])
        assert metrics["recall@1"] == 0.5
        assert metrics["recall@3"] == 1.0
        assert metrics["mrr"] == 1.0
        assert metrics["ndcg@10"] < 1.0


class TestDatasetValidation:
    def test_repo_queries_jsonl_validates_verbatim(self):
        rows = validate_queries()
        assert len(rows) == 50
        assert sum(1 for r in rows if r["split"] == "test") == 15
        assert sum(1 for r in rows if r["type"] == "keyword") == 15
        assert sum(1 for r in rows if r["type"] == "paraphrased") == 25
        assert sum(1 for r in rows if r["type"] == "hard") == 10
