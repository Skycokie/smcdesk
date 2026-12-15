"""CFD lot sizing from equity notional or risk/stop."""

from __future__ import annotations

from src.assetflow.profile import AssetProfile


def _lot_decimals(step: float) -> int:
    if "." not in str(step):
        return 0
    return max(0, len(str(step).rstrip("0").split(".")[-1]))


def _snap_lots(lots: float, profile: AssetProfile, *, equity: float, entry: float) -> float:
    """Snap to volume_step; if below min_volume but equity can afford min, use min_volume."""
    if lots <= 0:
        return 0.0
    step = profile.volume_step if profile.volume_step > 0 else 0.01
    min_vol = profile.min_volume if profile.min_volume > 0 else step
    snapped = (lots // step) * step
    decimals = _lot_decimals(step) + 2

    if snapped >= min_vol:
        return round(snapped, decimals)

    # Budget said "some size" but below broker minimum — bump to min if margin fits
    per_lot = profile.notional_per_lot(entry)
    if per_lot <= 0:
        return 0.0
    min_notional = min_vol * per_lot
    lev = profile.max_leverage_retail if profile.max_leverage_retail > 0 else 1.0
    min_margin = min_notional / lev
    # CFD: bump to broker min lot when margin fits (leave a little headroom)
    if equity > 0 and min_margin <= equity * 0.95:
        return round(min_vol, decimals)
    return 0.0


def position_size_lots(
    *,
    equity: float,
    entry: float,
    profile: AssetProfile,
    notional_pct: float = 0.02,
    stop: float | None = None,
    per_trade_pct: float = 0.0,
) -> float:
    """
    Prefer notional_pct (scalp): lots = (equity * pct) / (price * contract_size).
    Else risk budget / (stop_dist * contract_size) when stop + per_trade_pct set.
    """
    if equity <= 0 or entry <= 0 or profile.contract_size <= 0:
        return 0.0

    if notional_pct and notional_pct > 0:
        notional = equity * notional_pct
        per_lot = profile.notional_per_lot(entry)
        if per_lot <= 0:
            return 0.0
        lots = notional / per_lot
    elif stop is not None and per_trade_pct > 0:
        stop_dist = abs(entry - stop)
        if stop_dist <= 0:
            return 0.0
        risk_budget = equity * per_trade_pct
        # PnL ≈ stop_dist * contract_size * lots
        lots = risk_budget / (stop_dist * profile.contract_size)
    else:
        return 0.0

    return _snap_lots(lots, profile, equity=equity, entry=entry)
