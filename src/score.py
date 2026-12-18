"""Confluence scoring and hard rejection gates."""

from __future__ import annotations

from datetime import datetime

from src.config import AppConfig
from src.models import (
    Side,
    SetupCandidate,
    StructureEvent,
    StructureKind,
    SweepEvent,
    Zone,
    ZoneKind,
)
from src.session import in_killzone, is_rth_entry_window


def score_setup(
    *,
    cfg: AppConfig,
    symbol: str,
    side: Side,
    timestamp: datetime,
    entry: float,
    stop: float,
    target: float,
    bias: StructureEvent | None,
    sweep: SweepEvent | None,
    zones: list[Zone],
    cisd: bool,
    spread: float | None = None,
    has_open_position: bool = False,
    daily_halted: bool = False,
    trades_today: int = 0,
    already_traded_id: str | None = None,
    flow_aligned: bool | None = None,
) -> SetupCandidate:
    """Build a scored (and possibly rejected) setup candidate."""
    w = cfg.scoring.weights
    reasons: list[str] = []
    total = 0

    risk = abs(entry - stop)
    reward = abs(target - entry)
    rr = (reward / risk) if risk > 0 else 0.0

    # --- additive score ---
    if bias is not None and bias.side == side and bias.kind in (
        StructureKind.BOS,
        StructureKind.MSS,
    ):
        total += w.bias_aligned
        reasons.append(f"bias_{bias.kind.value}")

    if sweep is not None:
        # SSL sweep for long, BSL sweep for short
        ok = (side == Side.LONG and sweep.level.kind == "ssl") or (
            side == Side.SHORT and sweep.level.kind == "bsl"
        )
        if ok and sweep.level.source in (
            "equal_high",
            "equal_low",
            "session_high",
            "session_low",
            "prev_day_high",
            "prev_day_low",
        ):
            total += w.liquidity_sweep
            reasons.append(f"sweep_{sweep.level.source}")

    active = [z for z in zones if not z.invalidated and z.side == side]
    has_fvg = any(z.kind in (ZoneKind.FVG, ZoneKind.IFVG) and z.contains(entry) for z in active)
    # Also accept if entry is near zone (within zone or wick-touching)
    if not has_fvg:
        has_fvg = any(
            z.kind in (ZoneKind.FVG, ZoneKind.IFVG)
            and z.bottom <= entry <= z.top
            for z in active
        )
    # Unmitigated preferred but mitigated still counts if price is in zone
    if not has_fvg:
        has_fvg = any(
            z.kind in (ZoneKind.FVG, ZoneKind.IFVG)
            and abs(z.mid - entry) <= abs(z.top - z.bottom)
            for z in active
        )
    if has_fvg:
        total += w.fvg_or_ifvg
        reasons.append("fvg")

    has_ote = any(z.kind == ZoneKind.OTE and z.contains(entry) for z in active)
    if has_ote:
        total += w.ote_overlap
        reasons.append("ote")

    has_ob = any(z.kind in (ZoneKind.OB, ZoneKind.BREAKER) and z.contains(entry) for z in active)
    if has_ob:
        total += w.ob_or_breaker
        reasons.append("ob_breaker")

    if cisd:
        total += w.cisd_confirm
        reasons.append("cisd")

    kz = in_killzone(timestamp, cfg.session)
    if kz:
        total += w.killzone
        reasons.append("killzone")

    scalp = getattr(cfg, "exits", None) is not None and cfg.exits.mode == "scalp"
    if (not scalp) and rr >= 2.0 and w.rr_ge_2 > 0:
        total += w.rr_ge_2
        reasons.append("rr_ge_2")

    flow_w = getattr(w, "flow_aligned", 0) or 0
    if flow_w > 0 and flow_aligned:
        total += flow_w
        reasons.append("flow_aligned")

    candidate = SetupCandidate(
        symbol=symbol,
        side=side,
        timestamp=timestamp,
        entry=entry,
        stop=stop,
        target=target,
        score=total,
        reasons=reasons,
        bias_event=bias,
        sweep=sweep,
        zones=[z for z in active if z.contains(entry) or (has_ote and z.kind == ZoneKind.OTE)],
        cisd=cisd,
        in_killzone=kz,
        rr=rr,
        spread=spread,
    )

    # Stable client order id from symbol + side + bar time
    ts_key = timestamp.strftime("%Y%m%d%H%M")
    candidate.client_order_id = f"smc-{symbol.lower().replace('/', '-')}-{side.value}-{ts_key}"

    # --- hard rejects ---
    reject = _hard_reject(
        cfg=cfg,
        candidate=candidate,
        spread=spread,
        has_open_position=has_open_position,
        daily_halted=daily_halted,
        trades_today=trades_today,
        already_traded_id=already_traded_id,
    )
    if reject:
        candidate.rejected = True
        candidate.reject_reason = reject
    elif total < cfg.scoring.threshold:
        candidate.rejected = True
        candidate.reject_reason = f"score_below_threshold:{total}<{cfg.scoring.threshold}"

    return candidate


def _hard_reject(
    *,
    cfg: AppConfig,
    candidate: SetupCandidate,
    spread: float | None,
    has_open_position: bool,
    daily_halted: bool,
    trades_today: int,
    already_traded_id: str | None,
) -> str | None:
    if not is_rth_entry_window(candidate.timestamp, cfg.session):
        return "outside_entry_window"

    if daily_halted:
        return "daily_halt"

    if has_open_position:
        return "position_already_open"

    # 0 (or negative) = unlimited daily trades — used on Demo for training volume
    max_trades = int(cfg.risk.max_trades_per_day or 0)
    if max_trades > 0 and trades_today >= max_trades:
        return "max_trades_per_day"

    scalp = getattr(cfg, "exits", None) is not None and cfg.exits.mode == "scalp"

    if not scalp:
        if cfg.risk.min_rr > 0 and candidate.rr < cfg.risk.min_rr:
            return f"rr_below_min:{candidate.rr:.2f}<{cfg.risk.min_rr}"

        if candidate.risk <= 0:
            return "invalid_stop"

        if candidate.risk < cfg.risk.min_stop_dollars:
            return f"stop_too_tight:{candidate.risk:.4f}<{cfg.risk.min_stop_dollars}"

        if candidate.side == Side.LONG and candidate.stop >= candidate.entry:
            return "stop_wrong_side"
        if candidate.side == Side.SHORT and candidate.stop <= candidate.entry:
            return "stop_wrong_side"

        if candidate.side == Side.LONG and candidate.target <= candidate.entry:
            return "target_wrong_side"
        if candidate.side == Side.SHORT and candidate.target >= candidate.entry:
            return "target_wrong_side"

    if spread is not None:
        mid = candidate.entry
        bps = (spread / mid) * 10_000 if mid > 0 else 999
        if spread > cfg.risk.max_spread_dollars or bps > cfg.risk.max_spread_bps:
            return f"spread_too_wide:{spread:.4f}"

    if already_traded_id and already_traded_id == candidate.client_order_id:
        return "already_traded"

    return None
