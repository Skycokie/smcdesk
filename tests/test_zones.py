"""Synthetic tests for FVG, iFVG, OB, Breaker, OTE."""

from __future__ import annotations

from datetime import datetime, timezone

from src.models import Side, StructureEvent, StructureKind
from src.zones import (
    detect_fvgs,
    detect_order_blocks,
    detect_ote,
    update_breakers,
    update_fvg_state,
)
from tests.conftest import make_bars


def test_bullish_fvg():
    # A.high < C.low
    bars = make_bars(
        [
            (10.0, 10.2, 9.9, 10.1),  # A high=10.2
            (10.1, 10.8, 10.0, 10.7),  # B impulse
            (10.7, 10.9, 10.5, 10.8),  # C low=10.5 > 10.2 → bullish FVG
        ]
    )
    fvgs = detect_fvgs(bars)
    bull = [z for z in fvgs if z.side == Side.LONG]
    assert bull
    assert abs(bull[0].bottom - 10.2) < 1e-9
    assert abs(bull[0].top - 10.5) < 1e-9


def test_bearish_fvg():
    bars = make_bars(
        [
            (10.0, 10.5, 9.9, 10.4),  # A low=9.9
            (10.4, 10.5, 9.5, 9.6),  # B dump
            (9.6, 9.7, 9.4, 9.5),  # C high=9.7 < 9.9 → bearish FVG
        ]
    )
    fvgs = detect_fvgs(bars)
    bear = [z for z in fvgs if z.side == Side.SHORT]
    assert bear
    assert bear[0].top == 9.9
    assert bear[0].bottom == 9.7


def test_ifvg_inversion():
    bars = make_bars(
        [
            (10.0, 10.2, 9.9, 10.1),
            (10.1, 10.8, 10.0, 10.7),
            (10.7, 10.9, 10.5, 10.8),  # bullish FVG 10.2–10.5
            (10.8, 10.85, 10.6, 10.7),
            (10.7, 10.75, 10.0, 10.1),  # close below distal 10.2 → invalidate → iFVG short
        ]
    )
    fvgs = detect_fvgs(bars)
    update_fvg_state(fvgs, bars)
    from src.models import ZoneKind

    assert any(z.kind == ZoneKind.IFVG and z.side == Side.SHORT for z in fvgs)
    assert any(z.kind == ZoneKind.FVG and z.invalidated for z in fvgs)


def test_order_block_bullish():
    bars = make_bars(
        [
            (10.0, 10.2, 9.9, 10.1),
            (10.1, 10.3, 9.8, 9.85),  # bearish candle → candidate OB
            (9.85, 11.0, 9.8, 10.9),  # displacement / break
            (10.9, 11.2, 10.8, 11.1),
        ]
    )
    ev = StructureEvent(
        kind=StructureKind.MSS,
        side=Side.LONG,
        index=2,
        price=10.9,
        timestamp=bars[2].timestamp,
        swing_broken=10.3,
        has_fvg=True,
    )
    obs = detect_order_blocks(bars, [ev])
    assert obs
    assert obs[0].side == Side.LONG
    assert obs[0].bottom <= 9.85 <= obs[0].top or obs[0].bottom <= 9.8


def test_breaker_from_ob():
    bars = make_bars(
        [
            (10.0, 10.2, 9.9, 10.1),
            (10.1, 10.3, 9.8, 9.85),
            (9.85, 11.0, 9.8, 10.9),
            (10.9, 11.0, 10.8, 10.85),
            (10.85, 10.9, 9.5, 9.6),  # close through OB bottom → breaker
        ]
    )
    ev = StructureEvent(
        kind=StructureKind.BOS,
        side=Side.LONG,
        index=2,
        price=10.9,
        timestamp=bars[2].timestamp,
        swing_broken=10.3,
    )
    obs = detect_order_blocks(bars, [ev])
    breakers = update_breakers(obs, bars)
    from src.models import ZoneKind

    assert breakers
    assert breakers[0].kind == ZoneKind.BREAKER
    assert breakers[0].side == Side.SHORT
    assert obs[0].invalidated


def test_ote_bullish_retracement():
    # Impulse from 10 → 12, OTE = 12 - 0.62*2 .. 12 - 0.79*2 = 10.76 .. 10.42
    bars = make_bars(
        [
            (10.0, 10.1, 9.95, 10.05),  # origin low ~10
            (10.05, 10.5, 10.0, 10.4),
            (10.4, 11.0, 10.3, 10.9),
            (10.9, 12.0, 10.8, 11.9),  # MSS / BOS at high 12
            (11.9, 12.0, 11.5, 11.6),
        ]
    )
    ev = StructureEvent(
        kind=StructureKind.MSS,
        side=Side.LONG,
        index=3,
        price=11.9,
        timestamp=bars[3].timestamp,
        swing_broken=11.0,
        has_fvg=True,
    )
    otes = detect_ote(bars, [ev], fib_low=0.62, fib_high=0.79)
    assert otes
    z = otes[0]
    assert z.side == Side.LONG
    assert z.bottom < z.top
    # Roughly in the 0.62–0.79 band of a ~2pt impulse
    assert 10.0 < z.bottom < 11.5
    assert 10.0 < z.top < 12.0
