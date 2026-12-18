"""Scoring and hard-reject tests."""

from __future__ import annotations

from datetime import datetime, timezone

from src.config import AppConfig
from src.models import (
    LiquidityLevel,
    Side,
    StructureEvent,
    StructureKind,
    SweepEvent,
    Zone,
    ZoneKind,
)
from src.score import score_setup


def _ts_kz() -> datetime:
    # 14:45 UTC ≈ 09:45 ET (EST) — in morning killzone / entry window
    return datetime(2026, 12, 10, 14, 45, tzinfo=timezone.utc)


def _bias(side: Side = Side.LONG) -> StructureEvent:
    return StructureEvent(
        kind=StructureKind.MSS,
        side=side,
        index=10,
        price=100.0,
        timestamp=_ts_kz(),
        swing_broken=99.0,
        has_fvg=True,
    )


def _sweep(side: Side = Side.LONG) -> SweepEvent:
    kind = "ssl" if side == Side.LONG else "bsl"
    source = "equal_low" if side == Side.LONG else "equal_high"
    return SweepEvent(
        level=LiquidityLevel(99.5, kind, source, 8, _ts_kz()),
        index=12,
        timestamp=_ts_kz(),
        wick_price=99.4 if side == Side.LONG else 100.6,
        close_price=99.7 if side == Side.LONG else 100.3,
    )


def _zones(side: Side = Side.LONG) -> list[Zone]:
    return [
        Zone(ZoneKind.FVG, side, 100.2, 99.8, 11, _ts_kz()),
        Zone(ZoneKind.OTE, side, 100.3, 99.7, 10, _ts_kz()),
        Zone(ZoneKind.OB, side, 100.1, 99.6, 9, _ts_kz()),
    ]


def test_high_confluence_passes(cfg: AppConfig):
    c = score_setup(
        cfg=cfg,
        symbol="SPY",
        side=Side.LONG,
        timestamp=_ts_kz(),
        entry=100.0,
        stop=99.5,
        target=101.5,  # RR = 3
        bias=_bias(),
        sweep=_sweep(),
        zones=_zones(),
        cisd=True,
        spread=0.01,
    )
    assert c.score >= cfg.scoring.threshold
    assert not c.rejected
    assert "cisd" in c.reasons
    assert "fvg" in c.reasons


def test_reject_low_rr(cfg: AppConfig):
    c = score_setup(
        cfg=cfg,
        symbol="SPY",
        side=Side.LONG,
        timestamp=_ts_kz(),
        entry=100.0,
        stop=99.5,
        target=100.4,  # RR = 0.8
        bias=_bias(),
        sweep=_sweep(),
        zones=_zones(),
        cisd=True,
        spread=0.01,
    )
    assert c.rejected
    assert c.reject_reason and c.reject_reason.startswith("rr_below_min")


def test_reject_contra_bias_low_score(cfg: AppConfig):
    # Bias short but we try long without enough confluence
    c = score_setup(
        cfg=cfg,
        symbol="QQQ",
        side=Side.LONG,
        timestamp=_ts_kz(),
        entry=100.0,
        stop=99.5,
        target=101.5,
        bias=_bias(Side.SHORT),
        sweep=None,
        zones=[],
        cisd=False,
        spread=0.01,
    )
    assert c.rejected
    assert c.score < cfg.scoring.threshold


def test_reject_outside_window(cfg: AppConfig):
    # 20:00 UTC ≈ 15:00? Wait — 21:00 UTC = 16:00 ET → outside
    late = datetime(2026, 12, 10, 21, 10, tzinfo=timezone.utc)  # ~16:10 ET
    c = score_setup(
        cfg=cfg,
        symbol="SPY",
        side=Side.LONG,
        timestamp=late,
        entry=100.0,
        stop=99.5,
        target=101.5,
        bias=_bias(),
        sweep=_sweep(),
        zones=_zones(),
        cisd=True,
        spread=0.01,
    )
    assert c.rejected
    assert c.reject_reason == "outside_entry_window"


def test_reject_wide_spread(cfg: AppConfig):
    c = score_setup(
        cfg=cfg,
        symbol="SPY",
        side=Side.LONG,
        timestamp=_ts_kz(),
        entry=100.0,
        stop=99.5,
        target=101.5,
        bias=_bias(),
        sweep=_sweep(),
        zones=_zones(),
        cisd=True,
        spread=0.10,  # > $0.03
    )
    assert c.rejected
    assert c.reject_reason and c.reject_reason.startswith("spread_too_wide")


def test_reject_tight_stop(cfg: AppConfig):
    c = score_setup(
        cfg=cfg,
        symbol="SPY",
        side=Side.LONG,
        timestamp=_ts_kz(),
        entry=100.0,
        stop=99.99,  # 1 cent
        target=100.20,
        bias=_bias(),
        sweep=_sweep(),
        zones=_zones(),
        cisd=True,
        spread=0.01,
    )
    assert c.rejected
    assert c.reject_reason and (
        c.reject_reason.startswith("stop_too_tight") or c.reject_reason.startswith("rr_below_min")
    )


def test_reject_max_trades_when_capped(cfg: AppConfig):
    cfg.risk.max_trades_per_day = 2
    c = score_setup(
        cfg=cfg,
        symbol="SPY",
        side=Side.LONG,
        timestamp=_ts_kz(),
        entry=100.0,
        stop=99.5,
        target=101.5,
        bias=_bias(),
        sweep=_sweep(),
        zones=_zones(),
        cisd=True,
        spread=0.01,
        trades_today=2,
    )
    assert c.rejected
    assert c.reject_reason == "max_trades_per_day"


def test_unlimited_max_trades_when_zero(cfg: AppConfig):
    cfg.risk.max_trades_per_day = 0
    c = score_setup(
        cfg=cfg,
        symbol="SPY",
        side=Side.LONG,
        timestamp=_ts_kz(),
        entry=100.0,
        stop=99.5,
        target=101.5,
        bias=_bias(),
        sweep=_sweep(),
        zones=_zones(),
        cisd=True,
        spread=0.01,
        trades_today=99,
    )
    assert not c.rejected
    assert c.score >= cfg.scoring.threshold
