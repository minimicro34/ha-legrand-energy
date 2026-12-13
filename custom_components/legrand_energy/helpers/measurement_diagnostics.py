"""Sanitized diagnostic summaries for private measurement responses."""

from __future__ import annotations

import math


def status_structure(payload: object) -> list[str]:
    """Describe known field paths without exposing payload values."""
    paths: set[str] = set()

    def walk(value: object, path: str, depth: int) -> None:
        if depth > 12 or len(paths) >= 200:
            return
        paths.add(f"{path}: {type(value).__name__}")
        if isinstance(value, dict):
            for key, child in value.items():
                safe = (
                    key
                    if isinstance(key, str)
                    and key.isascii()
                    and key.isidentifier()
                    and len(key) <= 40
                    else "<redacted>"
                )
                walk(child, f"{path}.{safe}", depth + 1)
        elif isinstance(value, list):
            for child in value:
                walk(child, f"{path}[]", depth + 1)

    walk(payload, "root", 0)
    return sorted(paths)


def numeric_row(row: object) -> list[float | None]:
    """Keep only finite numeric energy fields, preserving missing values."""
    if not isinstance(row, list):
        return []
    return [
        float(value)
        if isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        else None
        for value in row[:7]
    ]
