"""Run EXPLAIN (ANALYZE, BUFFERS) for vector HNSW and FTS GIN queries and save to docs/explain/."""

import argparse
import os
from pathlib import Path

import psycopg2


def run_explain(db_url: str, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = psycopg2.connect(db_url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename, indexname, indexdef "
                "FROM pg_indexes WHERE schemaname = 'public' "
                "ORDER BY tablename, indexname"
            )
            indexes = cur.fetchall()

            cur.execute("SELECT COUNT(*), COUNT(*) FILTER (WHERE embedding IS NOT NULL) FROM chunks")
            total_chunks, embedded_chunks = cur.fetchone()

            cur.execute("SELECT embedding::text FROM chunks WHERE embedding IS NOT NULL LIMIT 1")
            row = cur.fetchone()
            sample_vec = row[0] if row else "[" + ",".join(["0.01"] * 384) + "]"

            # Ensure fresh planner statistics
            conn.rollback()
            conn.autocommit = True
            cur.execute("VACUUM ANALYZE documents")
            cur.execute("VACUUM ANALYZE chunks")
            conn.autocommit = False

            vector_sql = """
                EXPLAIN (ANALYZE, BUFFERS)
                SELECT tc.id, tc.document_id, tc.content, tc.chunk_index,
                       d.filename AS document_filename,
                       1 - tc.distance AS score
                FROM (
                    SELECT c.id, c.document_id, c.content, c.chunk_index,
                           (c.embedding <=> CAST(%s AS vector)) AS distance
                    FROM chunks c
                    ORDER BY c.embedding <=> CAST(%s AS vector)
                    LIMIT 20
                ) tc
                JOIN documents d ON d.id = tc.document_id
                WHERE d.status = 'completed'
                ORDER BY tc.distance ASC
                LIMIT 10
            """

            # 1. Sequential scan (force off indexscan/bitmapscan)
            cur.execute("SET LOCAL enable_indexscan = off")
            cur.execute("SET LOCAL enable_bitmapscan = off")
            cur.execute(vector_sql, (sample_vec, sample_vec))
            seq_plan = "\n".join(r[0] for r in cur.fetchall())
            conn.rollback()

            # 2. Index scan (default planner + HNSW ef_search; also show forced enable_seqscan=off if table is tiny)
            cur.execute("SET LOCAL hnsw.ef_search = 40")
            cur.execute(vector_sql, (sample_vec, sample_vec))
            default_idx_plan = "\n".join(r[0] for r in cur.fetchall())
            conn.rollback()

            cur.execute("SET LOCAL hnsw.ef_search = 40")
            cur.execute("SET LOCAL enable_seqscan = off")
            cur.execute(vector_sql, (sample_vec, sample_vec))
            forced_idx_plan = "\n".join(r[0] for r in cur.fetchall())
            conn.rollback()

            vector_report = [
                f"Total chunks: {total_chunks}, Embedded chunks: {embedded_chunks}",
                "",
                "=== Indexes on public schema ===",
                *[f"{t} | {i} | {d}" for t, i, d in indexes],
                "",
                "=== 1. Vector Query: Sequential Scan (enable_indexscan=off, enable_bitmapscan=off) ===",
                seq_plan,
                "",
                "=== 2. Vector Query: Default Planner (hnsw.ef_search=40) ===",
                default_idx_plan,
                "",
                "=== 3. Vector Query: HNSW Index Scan (enable_seqscan=off, hnsw.ef_search=40) ===",
                forced_idx_plan,
                "",
            ]
            (out_dir / "vector_hnsw_explain.txt").write_text("\n".join(vector_report), encoding="utf-8")

            fts_sql = """
                EXPLAIN (ANALYZE, BUFFERS)
                WITH q AS (
                    SELECT NULLIF(replace(plainto_tsquery('english', %s)::text, ' & ', ' | '), '')::tsquery AS tsq
                )
                SELECT c.id, c.document_id, c.content, c.chunk_index,
                       d.filename AS document_filename,
                       ts_rank_cd(to_tsvector('english', c.content), q.tsq) AS score
                FROM chunks c
                JOIN documents d ON d.id = c.document_id
                CROSS JOIN q
                WHERE d.status = 'completed'
                  AND q.tsq IS NOT NULL
                  AND to_tsvector('english', c.content) @@ q.tsq
                ORDER BY score DESC
                LIMIT 10
            """
            query_text = "vector database cosine similarity index"

            cur.execute("SET LOCAL enable_indexscan = off")
            cur.execute("SET LOCAL enable_bitmapscan = off")
            cur.execute(fts_sql, (query_text,))
            fts_seq_plan = "\n".join(r[0] for r in cur.fetchall())
            conn.rollback()

            cur.execute(fts_sql, (query_text,))
            fts_default_plan = "\n".join(r[0] for r in cur.fetchall())
            conn.rollback()

            cur.execute("SET LOCAL enable_seqscan = off")
            cur.execute(fts_sql, (query_text,))
            fts_idx_plan = "\n".join(r[0] for r in cur.fetchall())
            conn.rollback()

            fts_report = [
                f"Total chunks: {total_chunks}",
                "",
                "=== 1. FTS Query: Sequential Scan (enable_indexscan=off, enable_bitmapscan=off) ===",
                fts_seq_plan,
                "",
                "=== 2. FTS Query: Default Planner ===",
                fts_default_plan,
                "",
                "=== 3. FTS Query: GIN Index Scan (enable_seqscan=off) ===",
                fts_idx_plan,
                "",
            ]
            (out_dir / "fts_gin_explain.txt").write_text("\n".join(fts_report), encoding="utf-8")
            print(f"Saved EXPLAIN ANALYZE reports to {out_dir}")
            print("\n".join(vector_report))
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--db-url",
        default=os.environ.get("DATABASE_URL_SYNC", "postgresql://raguser:ragpass@localhost:5433/ragdb"),
    )
    parser.add_argument("--out-dir", default="docs/explain")
    args = parser.parse_args()
    run_explain(args.db_url, Path(args.out_dir))
