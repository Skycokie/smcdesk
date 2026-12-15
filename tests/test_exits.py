"""Scalp soft-exit and no-chase tests."""

from __future__ import annotations

from datetime import datetime, timezone

from src.config import AppConfig, ExitsConfig, RiskConfig
from src.exits import closed_outside_zone, is_chase, structure_invalidated, take_profit_hit
from src.models import Bar, Side, Zone, ZoneKind
from src.risk import position_size_fractional
from src.score import score_setup
from src.models import StructureEvent, StructureKind


def _bar(o, h, lo, c, i=0):
    return Bar(
        timestamp=datetime(2026, 12, 13, 10, i, tzinfo=timezone.utc),
        open=o,
        high=h,
        low=lo,
        close=c,
    )


def test_closed_outside_zone_long():
    z = Zone(ZoneKind.FVG, Side.LONG, top=100.5, bottom=99.5, created_index=0, created_at=_bar(100, 101, 99, 100).timestamp)
    assert closed_outside_zone(_bar(100.4, 101, 100.3, 100.8), z, Side.LONG)
    assert not closed_outside_zone(_bar(100, 100.4, 99.8, 100.2), z, Side.LONG)


def test_is_chase():
    z = Zone(ZoneKind.OB, Side.LONG, top=100.0, bottom=99.0, created_index=0, created_at=_bar(100, 101, 99, 100).timestamp)
    bars = [_bar(99.5, 100.2, 99.4, 100.1), _bar(100.1, 101.5, 100.0, 101.2)]  # closed above zone
    assert is_chase(bars, bars, z, Side.LONG)


def test_take_profit_hit():
    assert take_profit_hit(side=Side.LONG, entry=100.0, mark=100.25, take_profit_pct=0.0025)
    assert not take_profit_hit(side=Side.LONG, entry=100.0, mark=100.10, take_profit_pct=0.0025)
    assert take_profit_hit(side=Side.SHORT, entry=100.0, mark=99.75, take_profit_pct=0.0025)


def test_distal_break_invalidation():
    bars = [_bar(100, 100.5, 99.0, 98.9)]  # close below distal 99
    reason = structure_invalidated(
        side=Side.LONG,
        bars_5m=[],
        bars_1m=bars,
        zone_top=100.5,
        zone_bottom=99.0,
    )
    assert reason == "distal_break"


def test_scalp_skips_rr_reject():
    cfg = AppConfig(
        exits=ExitsConfig(mode="scalp", take_profit_pct=0.0025),
        risk=RiskConfig(min_rr=1.5, min_stop_dollars=0.05),
    )
    ts = datetime(2026, 12, 10, 14, 45, tzinfo=timezone.utc)
    bias = StructureEvent(
        kind=StructureKind.MSS,
        side=Side.LONG,
        index=10,
        price=100.0,
        timestamp=ts,
        swing_broken=99.0,
        has_fvg=True,
    )
    zones = [
        Zone(ZoneKind.FVG, Side.LONG, 100.2, 99.8, 11, ts),
        Zone(ZoneKind.OTE, Side.LONG, 100.3, 99.7, 10, ts),
        Zone(ZoneKind.OB, Side.LONG, 100.1, 99.6, 9, ts),
    ]
    c = score_setup(
        cfg=cfg,
        symbol="BTC/USD",
        side=Side.LONG,
        timestamp=ts,
        entry=100.0,
        stop=99.99,  # would fail stop_too_tight in bracket mode
        target=100.25,
        bias=bias,
        sweep=None,
        zones=zones,
        cisd=True,
        spread=0.01,
    )
    # May still reject on score if no sweep/killzone — but NOT on stop_too_tight / rr
    if c.rejected:
        assert c.reject_reason and not c.reject_reason.startswith("stop_too_tight")
        assert not c.reject_reason.startswith("rr_below_min")


def test_notional_pct_sizing():
    qty = position_size_fractional(
        equity=100_000,
        entry=50_000,
        stop=49_000,
        per_trade_pct=0.0025,
        qty_decimals=6,
        min_notional=1.0,
        notional_pct=0.02,
    )
    # 2% of 100k = 2000 / 50000 = 0.04
    assert abs(qty - 0.04) < 1e-9
