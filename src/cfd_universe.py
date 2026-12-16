"""Pepperstone CFD symbol universe helpers (AssetFlow registry)."""

from __future__ import annotations

from pathlib import Path

from src.assetflow.registry import load_registry


def filter_cfd_symbols(
    symbols: list[str],
    assets_path: str | Path | None,
) -> tuple[list[str], list[str]]:
    """Split symbols into (in_registry, unknown). Empty registry → all unknown."""
    registry = load_registry(assets_path)
    known = set(registry.symbols())
    if not known:
        return [], [str(s).upper() for s in symbols]
    ok: list[str] = []
    bad: list[str] = []
    for raw in symbols:
        sym = str(raw).strip().upper().replace("/", "")
        if not sym:
            continue
        if sym in registry:
            ok.append(sym)
        else:
            bad.append(sym)
    return ok, bad
