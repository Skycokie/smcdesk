"""Journal P&L snapshot + live-readiness verdict."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from src.pnl import build_pnl_snapshot

TZ = ZoneInfo("America/New_York")
NOW = datetime(2026, 3, 16, 15, 0, tzinfo=TZ)


def _exit(symbol: str, pnl: float, when: datetime) -> dict:
    return {
        "event": "info",
        "message": "exit",
        "reason": "take_profit" if pnl > 0 else "distal_break",
        "symbol": symbol,
        "pnl_pct": pnl,
        "ts": when.isoformat(),
    }


def test_today_and_7d_windows_and_by_symbol():
    rows = [
        _exit("EURUSD", 0.002, NOW - timedelta(hours=2)),
        _exit("EURUSD", -0.001, NOW - timedelta(hours=1)),
        _exit("XAUUSD", 0.003, NOW - timedelta(days=2)),
        _exit("XAUUSD", -0.002, NOW - timedelta(days=3)),
        _exit("US500", 0.001, NOW - timedelta(days=8)),  # outside 7d
    ]
    snap = build_pnl_snapshot(rows, tz=TZ, now=NOW, mode="paper")

    assert snap["today"]["exits"] == 2
    assert snap["today"]["wins"] == 1
    assert snap["today"]["losses"] == 1
    assert snap["d7"]["exits"] == 4
    assert snap["d7"]["wins"] == 2
    assert snap["d7"]["losses"] == 2
    symbols = {s["symbol"]: s for s in snap["by_symbol"]}
    assert "EURUSD" in symbols and "XAUUSD" in symbols
    assert "US500" not in symbols
    assert symbols["EURUSD"]["wins"] == 1
    assert symbols["EURUSD"]["losses"] == 1


def test_verdict_too_few():
    rows = [_exit("EURUSD", 0.002, NOW - timedelta(hours=1)) for _ in range(3)]
    snap = build_pnl_snapshot(rows, tz=TZ, now=NOW, mode="paper")
    assert snap["verdict"]["code"] == "too_few"
    assert "Demo" in snap["verdict"]["label"]


def test_verdict_weak_negative_avg():
    rows = [
        _exit("EURUSD", -0.002, NOW - timedelta(hours=i)) for i in range(10)
    ]
    snap = build_pnl_snapshot(rows, tz=TZ, now=NOW, mode="paper")
    assert snap["verdict"]["code"] == "weak"
    assert "stay on Demo" in snap["verdict"]["label"]


def test_verdict_ok_demo():
    # 7 wins + 3 small losses → winrate 70%, positive avg
    rows = []
    for i in range(7):
        rows.append(_exit("EURUSD", 0.002, NOW - timedelta(hours=i + 1)))
    for i in range(3):
        rows.append(_exit("XAUUSD", -0.0005, NOW - timedelta(hours=i + 10)))
    snap = build_pnl_snapshot(rows, tz=TZ, now=NOW, mode="paper")
    assert snap["d7"]["exits"] == 10
    assert snap["d7"]["winrate"] >= 0.5
    assert snap["d7"]["avg_pnl_pct"] > 0
    assert snap["verdict"]["code"] == "ok_demo"
    assert "Live still manual" in snap["verdict"]["label"]


def test_verdict_already_live():
    rows = [_exit("EURUSD", 0.002, NOW - timedelta(hours=i + 1)) for i in range(12)]
    snap = build_pnl_snapshot(rows, tz=TZ, now=NOW, mode="live")
    assert snap["verdict"]["code"] == "already_live"
