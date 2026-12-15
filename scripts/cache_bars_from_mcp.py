"""Convert Alpaca MCP get_stock_bars dumps into local JSON bar caches."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def unwrap(raw: dict) -> dict:
    data = raw.get("data", raw)
    if isinstance(data, dict) and "bars" in data:
        return data["bars"]
    return data


def main(paths: list[str], out_dir: str, timeframe: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    merged: dict[str, list] = {}
    for p in paths:
        raw = json.loads(Path(p).read_text(encoding="utf-8"))
        bars = unwrap(raw)
        for sym, series in bars.items():
            merged.setdefault(sym, []).extend(series)

    for sym, series in merged.items():
        # Deduplicate by timestamp, sort
        by_t = {b["t"]: b for b in series}
        ordered = [by_t[t] for t in sorted(by_t)]
        path = out / f"{sym}_{timeframe}.json"
        path.write_text(json.dumps(ordered), encoding="utf-8")
        print(f"Wrote {path} ({len(ordered)} bars)")


if __name__ == "__main__":
    # usage: python scripts/cache_bars_from_mcp.py <tf> <out_dir> <file...>
    tf = sys.argv[1]
    out_dir = sys.argv[2]
    files = sys.argv[3:]
    main(files, out_dir, tf)
