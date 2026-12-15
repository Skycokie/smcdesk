"""Synthetic tests for BSL/SSL and sweeps."""

from __future__ import annotations

from src.liquidity import detect_sweeps, find_equal_levels, nearest_opposite_liquidity
from src.models import LiquidityLevel
from tests.conftest import make_bars
from datetime import datetime, timezone


def test_equal_highs_bsl():
    # Two swing highs near the same price
    bars = make_bars(
        [
            (10, 10.5, 9.9, 10.2),
            (10.2, 11.00, 10.1, 10.8),  # high 11.00
            (10.8, 10.9, 10.0, 10.1),
            (10.1, 10.5, 10.0, 10.3),
            (10.3, 11.01, 10.2, 10.7),  # high 11.01 ≈ equal
            (10.7, 10.8, 10.2, 10.3),
            (10.3, 10.4, 10.0, 10.1),
        ]
    )
    levels = find_equal_levels(bars, tol=0.05)
    bsl = [l for l in levels if l.kind == "bsl"]
    assert bsl
    assert any(abs(l.price - 11.0) < 0.1 for l in bsl)


def test_equal_lows_ssl():
    bars = make_bars(
        [
            (10, 10.2, 9.50, 9.7),
            (9.7, 10.0, 9.49, 9.9),  # low ~9.5
            (9.9, 10.5, 9.8, 10.3),
            (10.3, 10.4, 9.8, 10.0),
            (10.0, 10.1, 9.51, 9.7),  # equal low
            (9.7, 10.2, 9.6, 10.0),
            (10.0, 10.1, 9.8, 9.9),
        ]
    )
    levels = find_equal_levels(bars, tol=0.05)
    ssl = [l for l in levels if l.kind == "ssl"]
    assert ssl


def test_ssl_sweep():
    level = LiquidityLevel(
        price=10.0,
        kind="ssl",
        source="equal_low",
        index=2,
        timestamp=datetime(2026, 12, 10, 14, 37, tzinfo=timezone.utc),
    )
    bars = make_bars(
        [
            (10.5, 10.6, 10.3, 10.4),
            (10.4, 10.5, 10.2, 10.3),
            (10.3, 10.4, 10.1, 10.2),  # level index
            (10.2, 10.3, 10.05, 10.1),
            (10.1, 10.2, 9.90, 10.05),  # wick below 10, close above → sweep
        ]
    )
    sweeps = detect_sweeps(bars, [level])
    assert sweeps
    assert sweeps[-1].level.kind == "ssl"


def test_bsl_sweep():
    level = LiquidityLevel(
        price=11.0,
        kind="bsl",
        source="session_high",
        index=1,
        timestamp=datetime(2026, 12, 10, 14, 36, tzinfo=timezone.utc),
    )
    bars = make_bars(
        [
            (10.5, 10.8, 10.4, 10.6),
            (10.6, 11.0, 10.5, 10.9),  # level
            (10.9, 11.05, 10.8, 10.95),
            (10.95, 11.10, 10.85, 10.90),  # wick above 11, close below → sweep
        ]
    )
    sweeps = detect_sweeps(bars, [level])
    assert sweeps
    assert sweeps[-1].level.kind == "bsl"


def test_nearest_opposite_liquidity():
    levels = [
        LiquidityLevel(10.0, "ssl", "equal_low", 1, datetime.now(timezone.utc)),
        LiquidityLevel(12.0, "bsl", "equal_high", 2, datetime.now(timezone.utc)),
        LiquidityLevel(13.0, "bsl", "session_high", 3, datetime.now(timezone.utc)),
        LiquidityLevel(9.0, "ssl", "session_low", 0, datetime.now(timezone.utc)),
    ]
    up = nearest_opposite_liquidity(levels, side="long", from_price=11.0)
    assert up is not None and abs(up.price - 12.0) < 1e-9
    down = nearest_opposite_liquidity(levels, side="short", from_price=11.0)
    assert down is not None and abs(down.price - 10.0) < 1e-9
