"""Sanitized per-request database query telemetry.

Only a stable fingerprint leaves the database layer. SQL text, parameters, and
literal values are deliberately excluded from request logs.
"""

from __future__ import annotations

import hashlib
import re

_QUOTED_LITERAL = re.compile(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"")
_NUMERIC_LITERAL = re.compile(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?(?![A-Za-z_])")
_WHITESPACE = re.compile(r"\s+")


def sanitized_sql_fingerprint(statement: str) -> str:
    """Return a stable, non-reversible fingerprint for one SQL shape."""
    normalized = _QUOTED_LITERAL.sub("?", statement or "")
    normalized = _NUMERIC_LITERAL.sub("?", normalized)
    normalized = _WHITESPACE.sub(" ", normalized).strip().lower()
    return hashlib.sha256(normalized.encode("utf-8", errors="replace")).hexdigest()[:16]
