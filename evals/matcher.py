"""Passage-to-chunk relevance matcher with normalization and token-overlap fallback."""

import re
from collections import Counter


_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def normalize_text(text: str) -> str:
    """Collapse whitespace and lowercase text for deterministic substring matching."""
    return " ".join(text.split()).lower()


def tokenize(text: str) -> list[str]:
    """Extract lowercase alphanumeric/underscore tokens."""
    return _TOKEN_RE.findall(text.lower())


def passage_matches_chunk(
    chunk_content: str,
    passage: str,
    threshold: float = 0.80,
) -> bool:
    """
    Return True if a retrieved chunk contains the labeled passage.
    Matches either by exact normalized substring or >= threshold token recall
    (to handle chunk boundary splits across fixed character windows).
    """
    norm_chunk = normalize_text(chunk_content)
    norm_passage = normalize_text(passage)
    if not norm_passage or not norm_chunk:
        return False

    if norm_passage in norm_chunk:
        return True

    passage_tokens = tokenize(norm_passage)
    chunk_tokens = tokenize(norm_chunk)
    if len(passage_tokens) < 4 or not chunk_tokens:
        return False

    overlap = sum((Counter(passage_tokens) & Counter(chunk_tokens)).values())
    recall_ratio = overlap / len(passage_tokens)
    return recall_ratio >= threshold
