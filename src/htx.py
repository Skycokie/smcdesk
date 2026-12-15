"""Public HTX (Huobi) market data — no trading keys required."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from datetime import datetime, timezone

from src.models import Bar

HTX_BASES = (
    "https://api.huobi.pro",
    "https://api.htx.com",
)
KLINE_PERIODS = {
    "1Min": "1min",
    "5Min": "5min",
    "15Min": "15min",
    "1Hour": "60min",
    "4Hour": "4hour",
    "1Day": "1day",
}

_CTX = ssl.create_default_context()


def _get_json(path: str, params: dict[str, str], timeout: int = 20) -> dict:
    query = "&".join(f"{k}={v}" for k, v in params.items())
    last_err: Exception | None = None
    for base in HTX_BASES:
        url = f"{base}{path}?{query}"
        req = urllib.request.Request(url, headers={"User-Agent": "smc-scalper/0.1"})
        try:
            with urllib.request.urlopen(req, context=_CTX, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if payload.get("status") == "ok" or "data" in payload or "tick" in payload:
                return payload
            last_err = RuntimeError(f"HTX error: {payload}")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_err = exc
            continue
    raise RuntimeError(f"HTX request failed for {path}: {last_err}")


def fetch_klines(symbol: str, timeframe: str, size: int = 500) -> list[Bar]:
    period = KLINE_PERIODS.get(timeframe)
    if period is None:
        raise ValueError(f"Unsupported HTX timeframe: {timeframe}")
    size = max(1, min(int(size), 2000))
    raw = _get_json(
        "/market/history/kline",
        {"symbol": symbol.lower(), "period": period, "size": str(size)},
    )
    rows = raw.get("data") or []
    bars: list[Bar] = []
    for row in rows:
        ts = datetime.fromtimestamp(int(row["id"]), tz=timezone.utc)
        bars.append(
            Bar(
                timestamp=ts,
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row.get("vol") or row.get("amount") or 0),
            )
        )
    bars.sort(key=lambda b: b.timestamp)
    return bars


def fetch_ticker(symbol: str) -> dict[str, float] | None:
    raw = _get_json("/market/detail/merged", {"symbol": symbol.lower()})
    tick = raw.get("tick") or {}
    bid = tick.get("bid")
    ask = tick.get("ask")
    bid_px = float(bid[0]) if isinstance(bid, (list, tuple)) and bid else 0.0
    ask_px = float(ask[0]) if isinstance(ask, (list, tuple)) and ask else 0.0
    close = float(tick.get("close") or 0)
    if bid_px <= 0 or ask_px <= 0:
        return {"bid": close, "ask": close, "spread": 0.0, "mid": close, "close": close}
    return {
        "bid": bid_px,
        "ask": ask_px,
        "spread": ask_px - bid_px,
        "mid": (bid_px + ask_px) / 2,
        "close": close,
    }


def fetch_top_usdt_symbols(limit: int = 12, exclude: tuple[str, ...] = ()) -> list[str]:
    """Rank USDT pairs by 24h quote volume."""
    raw = _get_json("/market/tickers", {})
    rows = raw.get("data") or []
    stables = {
        "usdt",
        "usdc",
        "dai",
        "tusd",
        "fdusd",
        "busd",
        "usd1",
        "pyusd",
        "usde",
        "usdd",
    }
    ranked: list[tuple[float, str]] = []
    skip = {s.lower() for s in exclude}
    for row in rows:
        sym = str(row.get("symbol") or "").lower()
        if not sym.endswith("usdt"):
            continue
        base = sym[: -len("usdt")]
        if base in stables or sym in skip:
            continue
        vol = float(row.get("vol") or 0) * float(row.get("close") or 0)
        # HTX tickers use 'amount' as quote or base depending on endpoint; prefer vol*close
        ranked.append((vol, sym))
    ranked.sort(reverse=True)
    out: list[str] = []
    for _, sym in ranked:
        if sym not in out:
            out.append(sym)
        if len(out) >= limit:
            break
    return out
