"""Load bars from local JSON cache (Alpaca MCP / REST shape)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from dateutil.parser import isoparse

from src.models import Bar


def load_cached_bars(cache_dir: str | Path, symbol: str, timeframe: str) -> list[Bar]:
    path = Path(cache_dir) / f"{symbol}_{timeframe}.json"
    if not path.exists():
        # try alternate naming
        alt = Path(cache_dir) / f"{symbol}_{timeframe.replace('Min', 'm')}.json"
        path = alt if alt.exists() else path
    if not path.exists():
        raise FileNotFoundError(f"No cache file for {symbol} {timeframe} under {cache_dir}")

    raw = json.loads(path.read_text(encoding="utf-8"))
    bars: list[Bar] = []
    for row in raw:
        ts = row.get("t") or row.get("timestamp")
        if isinstance(ts, str):
            ts_dt = isoparse(ts)
        else:
            ts_dt = ts
        bars.append(
            Bar(
                timestamp=ts_dt,
                open=float(row.get("o", row.get("open"))),
                high=float(row.get("h", row.get("high"))),
                low=float(row.get("l", row.get("low"))),
                close=float(row.get("c", row.get("close"))),
                volume=float(row.get("v", row.get("volume", 0)) or 0),
            )
        )
    return bars
