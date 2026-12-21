"""Deterministic evaluation metrics (explicitly does NOT treat LLM judges as ground truth)."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence


def exact_match(output: str, expected: str, *, case_sensitive: bool = False) -> float:
    """Return 1.0 when trimmed output matches expected text exactly, else 0.0."""
    lhs = output.strip()
    rhs = expected.strip()
    if not case_sensitive:
        lhs = lhs.lower()
        rhs = rhs.lower()
    return 1.0 if lhs == rhs else 0.0


def keyword_coverage(output: str, required_keywords: Sequence[str]) -> float:
    """Fraction (0.0..1.0) of required keywords present in output (case-insensitive)."""
    if not required_keywords:
        return 1.0
    lowered = output.lower()
    hits = sum(1 for kw in required_keywords if kw.strip().lower() in lowered)
    return round(hits / len(required_keywords), 4)


def json_schema_keys_score(output: str, required_keys: Sequence[str]) -> float:
    """Return fraction of required top-level keys present in a valid JSON object output."""
    try:
        parsed = json.loads(output.strip())
    except ValueError:
        return 0.0
    if not isinstance(parsed, dict):
        return 0.0
    if not required_keys:
        return 1.0
    hits = sum(1 for key in required_keys if key in parsed)
    return round(hits / len(required_keys), 4)


def regex_match_score(output: str, pattern: str) -> float:
    """Return 1.0 if the compiled regular expression matches anywhere in output."""
    return 1.0 if re.search(pattern, output) is not None else 0.0


def classification_label_score(output: str, expected_label: str) -> float:
    """Return 1.0 if normalized single-label output equals expected_label."""
    normalized_out = re.sub(r"[^a-z0-9_\-]", "", output.strip().lower())
    normalized_exp = re.sub(r"[^a-z0-9_\-]", "", expected_label.strip().lower())
    return 1.0 if normalized_out == normalized_exp else 0.0
