"""Validate evals/queries.jsonl against data/corpus/ verbatim passages and SHA-256 hashes."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CORPUS_DIR = ROOT_DIR / "data" / "corpus"
DEFAULT_QUERIES_PATH = Path(__file__).resolve().parent / "queries.jsonl"

VALID_TYPES = {"keyword", "paraphrased", "hard"}
VALID_SPLITS = {"dev", "test"}
REQUIRED_FIELDS = {"qid", "query", "type", "relevant", "source", "reviewed", "split"}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate_queries(
    queries_path: Path = DEFAULT_QUERIES_PATH,
    corpus_dir: Path = CORPUS_DIR,
    require_reviewed: bool = False,
    split: str = "all",
) -> list[dict]:
    """Validate dataset schema, unique QIDs, verbatim corpus passages, hashes, and review status."""
    if not queries_path.exists():
        raise FileNotFoundError(f"Queries file not found: {queries_path}")

    errors: list[str] = []
    seen_qids: set[str] = set()
    doc_cache: dict[str, str] = {}
    records: list[dict] = []

    lines = queries_path.read_text(encoding="utf-8").splitlines()
    for line_no, raw in enumerate(lines, start=1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(f"Line {line_no}: invalid JSON ({exc})")
            continue

        missing = REQUIRED_FIELDS - set(row.keys())
        if missing:
            errors.append(f"Line {line_no}: missing fields {sorted(missing)}")
            continue

        qid = row["qid"]
        if not isinstance(qid, str) or not qid.strip():
            errors.append(f"Line {line_no}: invalid qid")
        elif qid in seen_qids:
            errors.append(f"Line {line_no}: duplicate qid '{qid}'")
        seen_qids.add(str(qid))

        if row["type"] not in VALID_TYPES:
            errors.append(f"{qid}: invalid type '{row['type']}'")
        if row["split"] not in VALID_SPLITS:
            errors.append(f"{qid}: invalid split '{row['split']}'")
        if not isinstance(row["reviewed"], bool):
            errors.append(f"{qid}: 'reviewed' must be boolean")
        if not isinstance(row["query"], str) or not row["query"].strip():
            errors.append(f"{qid}: empty query")

        rel_list = row["relevant"]
        if not isinstance(rel_list, list) or not rel_list:
            errors.append(f"{qid}: 'relevant' must be a non-empty list")
            continue

        for idx, rel in enumerate(rel_list):
            if not isinstance(rel, dict):
                errors.append(f"{qid} relevant[{idx}]: must be an object")
                continue
            doc_name = rel.get("doc", "")
            passage = rel.get("passage", "")
            expected_hash = rel.get("passage_sha256", "")

            if not doc_name or not passage or not expected_hash:
                errors.append(f"{qid} relevant[{idx}]: missing doc, passage, or passage_sha256")
                continue

            doc_path = (corpus_dir / doc_name).resolve()
            try:
                doc_path.relative_to(corpus_dir.resolve())
            except ValueError:
                errors.append(f"{qid} relevant[{idx}]: path traversal in doc '{doc_name}'")
                continue

            if not doc_path.exists():
                errors.append(f"{qid} relevant[{idx}]: corpus doc not found '{doc_name}'")
                continue

            if doc_name not in doc_cache:
                doc_cache[doc_name] = doc_path.read_text(encoding="utf-8")
            doc_text = doc_cache[doc_name]

            if passage not in doc_text:
                errors.append(f"{qid} relevant[{idx}]: passage not found verbatim in '{doc_name}'")

            actual_hash = sha256_text(passage)
            if actual_hash != expected_hash:
                errors.append(
                    f"{qid} relevant[{idx}]: sha256 mismatch (expected {expected_hash}, got {actual_hash})"
                )

        if split == "all" or row["split"] == split:
            if require_reviewed and not row["reviewed"]:
                errors.append(f"{qid}: query has reviewed=false (required for final runs)")
            records.append(row)

    if errors:
        raise ValueError("Dataset validation failed:\n- " + "\n- ".join(errors))
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate evals/queries.jsonl")
    parser.add_argument("--queries", default=str(DEFAULT_QUERIES_PATH))
    parser.add_argument("--corpus-dir", default=str(CORPUS_DIR))
    parser.add_argument("--split", default="all", choices=["all", "dev", "test"])
    parser.add_argument("--require-reviewed", action="store_true")
    args = parser.parse_args()

    try:
        rows = validate_queries(
            queries_path=Path(args.queries),
            corpus_dir=Path(args.corpus_dir),
            require_reviewed=args.require_reviewed,
            split=args.split,
        )
        reviewed_count = sum(1 for r in rows if r["reviewed"])
        print(
            f"Validation passed: {len(rows)} queries "
            f"(split={args.split}, reviewed={reviewed_count}/{len(rows)})."
        )
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
