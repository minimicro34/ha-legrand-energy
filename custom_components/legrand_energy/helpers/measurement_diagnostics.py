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


def tic_status(payload: object) -> list[dict[str, int | bool | None]]:
    """Extract only explicitly allowed TIC fields for physical EcoMeters."""
    if not isinstance(payload, dict):
        return []
    body = payload.get("body")
    if not isinstance(body, dict):
        return []
    home = body.get("home")
    if not isinstance(home, dict):
        return []
    modules = home.get("modules")
    if not isinstance(modules, list):
        return []
    result: list[dict[str, int | bool | None]] = []
    for module in modules:
        if (
            not isinstance(module, dict)
            or module.get("type") != "NLE"
            or module.get("bridge")
        ):
            continue
        state = module.get("tic_link_state")
        version = module.get("tic_version")
        timestamp = module.get("timestamp")
        result.append(
            {
                "meter": len(result) + 1,
                "tic_link_state": state if isinstance(state, bool) else None,
                "tic_version": version if type(version) is int else None,
                "timestamp": timestamp if type(timestamp) is int else None,
            }
        )
    return result
