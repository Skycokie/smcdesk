"""Combine multi-timeframe detectors into scored setup candidates."""

from __future__ import annotations

from src.config import AppConfig
from src.exits import is_chase
from src.liquidity import all_liquidity_levels, detect_sweeps, nearest_opposite_liquidity
from src.models import Bar, Side, SetupCandidate, ZoneKind
from src.score import score_setup
from src.structure import detect_cisd, detect_structure, latest_bias
from src.zones import build_all_zones


def analyze_symbol(
    *,
    cfg: AppConfig,
    symbol: str,
    bars_15m: list[Bar],
    bars_5m: list[Bar],
    bars_1m: list[Bar],
    spread: float | None = None,
    has_open_position: bool = False,
    daily_halted: bool = False,
    trades_today: int = 0,
    traded_ids: set[str] | None = None,
    flow_aligned: bool | None = None,
) -> list[SetupCandidate]:
    """
    Bias on 15m, liquidity/zones on 5m, CISD trigger on 1m.
    Returns zero or more scored candidates for the latest 1m close.
    """
    if not bars_1m or not bars_5m or not bars_15m:
        return []

    traded_ids = traded_ids or set()
    last = bars_1m[-1]

    # --- bias (15m) ---
    fvgs_15 = build_all_zones(bars_15m, [])  # preliminary FVGs for MSS detection
    from src.zones import detect_fvgs

    raw_fvgs_15 = detect_fvgs(bars_15m)
    events_15, _ = detect_structure(bars_15m, fvgs=raw_fvgs_15)
    bias = latest_bias(events_15)
    if bias is None:
        return []

    side = bias.side
    if not getattr(cfg, "allow_short", True) and side == Side.SHORT:
        return []

    # --- setup TF (5m): liquidity, zones, sweeps ---
    raw_fvgs_5 = detect_fvgs(bars_5m)
    events_5, _ = detect_structure(bars_5m, fvgs=raw_fvgs_5)
    zones_5 = build_all_zones(
        bars_5m,
        events_5,
        fib_low=cfg.ote.fib_low,
        fib_high=cfg.ote.fib_high,
    )
    tol = cfg.liquidity.equal_tol_ticks * cfg.liquidity.tick_size
    levels = all_liquidity_levels(bars_5m, tol=tol, session_cfg=cfg.session)
    sweeps = detect_sweeps(bars_5m, levels, lookback=12)
    # Prefer recent sweep matching side
    sweep = None
    for s in reversed(sweeps):
        if side == Side.LONG and s.level.kind == "ssl":
            sweep = s
            break
        if side == Side.SHORT and s.level.kind == "bsl":
            sweep = s
            break

    # Entry zone: active FVG/iFVG/OB/breaker/OTE on setup side that price is interacting with
    active = [
        z
        for z in zones_5
        if not z.invalidated and z.side == side and z.kind
        in (ZoneKind.FVG, ZoneKind.IFVG, ZoneKind.OB, ZoneKind.BREAKER, ZoneKind.OTE)
    ]
    interacting = [
        z
        for z in active
        if z.bottom <= last.high and z.top >= last.low
    ]
    if not interacting:
        # Allow price sitting just at zone edge
        interacting = [
            z for z in active if abs(z.mid - last.close) <= max(z.top - z.bottom, 0.05) * 1.5
        ]
    if not interacting:
        return []

    # Prefer FVG/OTE confluence zone for entry reference
    zone = sorted(
        interacting,
        key=lambda z: (
            0 if z.kind in (ZoneKind.FVG, ZoneKind.IFVG) else 1,
            0 if z.kind == ZoneKind.OTE else 1,
            abs(z.mid - last.close),
        ),
    )[0]

    scalp = (getattr(cfg, "exits", None) is not None) and cfg.exits.mode == "scalp"

    # Close must be inside the zone — no chasing a run that already left
    if scalp and not zone.contains(last.close):
        return []
    if scalp and cfg.exits.chase_if_closed_outside_zone and is_chase(bars_1m, bars_5m, zone, side):
        return []

    # CISD on 1m inside zone
    cisd = detect_cisd(
        bars_1m,
        side=side,
        zone_top=zone.top,
        zone_bottom=zone.bottom,
    )
    if not cisd:
        return []

    entry = last.close

    # Soft stop/target: used for journaling / invalidation; not sent as bracket legs in scalp
    pad = max(cfg.liquidity.tick_size, cfg.risk.min_stop_dollars * 0.5)
    if side == Side.LONG:
        stop_candidates = [zone.bottom]
        if sweep is not None:
            stop_candidates.append(sweep.wick_price)
        stop = min(stop_candidates) - pad
        if entry - stop < cfg.risk.min_stop_dollars:
            stop = entry - cfg.risk.min_stop_dollars
    else:
        stop_candidates = [zone.top]
        if sweep is not None:
            stop_candidates.append(sweep.wick_price)
        stop = max(stop_candidates) + pad
        if stop - entry < cfg.risk.min_stop_dollars:
            stop = entry + cfg.risk.min_stop_dollars

    if scalp:
        tp_pct = cfg.exits.take_profit_pct
        target = entry * (1.0 + tp_pct) if side == Side.LONG else entry * (1.0 - tp_pct)
    else:
        opp = nearest_opposite_liquidity(
            levels,
            side=side.value,
            from_price=entry,
        )
        if opp is None:
            risk = abs(entry - stop)
            target = entry + 2 * risk if side == Side.LONG else entry - 2 * risk
        else:
            target = opp.price

    already = None
    ts_key = last.timestamp.strftime("%Y%m%d%H%M")
    coid = f"smc-{symbol.lower().replace('/', '-')}-{side.value}-{ts_key}"
    if coid in traded_ids:
        already = coid

    candidate = score_setup(
        cfg=cfg,
        symbol=symbol,
        side=side,
        timestamp=last.timestamp,
        entry=entry,
        stop=stop,
        target=target,
        bias=bias,
        sweep=sweep,
        zones=zones_5,
        cisd=cisd,
        spread=spread,
        has_open_position=has_open_position,
        daily_halted=daily_halted,
        trades_today=trades_today,
        already_traded_id=already,
        flow_aligned=flow_aligned,
    )
    candidate.zone_top = zone.top
    candidate.zone_bottom = zone.bottom
    return [candidate]


def resample_bars(bars_1m: list[Bar], minutes: int) -> list[Bar]:
    """Simple OHLCV resample from 1m bars (for replay when higher TF not fetched)."""
    if minutes <= 1 or not bars_1m:
        return list(bars_1m)

    out: list[Bar] = []
    bucket: list[Bar] = []

    def flush(group: list[Bar]) -> None:
        if not group:
            return
        out.append(
            Bar(
                timestamp=group[0].timestamp,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
            )
        )

    for b in bars_1m:
        et = b.timestamp
        minute = et.minute
        # Group by floor minute aligned to `minutes`
        if not bucket:
            bucket.append(b)
            continue
        # New bucket when minute crosses alignment boundary or gap
        prev = bucket[0]
        # Use timestamp floor
        def bucket_key(ts):
            total = ts.hour * 60 + ts.minute
            return total // minutes

        # Convert to ET-ish via the bar's own clock (UTC ok for bucketing consistency)
        from src.session import to_et

        if bucket_key(to_et(b.timestamp)) != bucket_key(to_et(prev.timestamp)) or (
            b.timestamp - bucket[-1].timestamp
        ).total_seconds() > 60 * minutes:
            flush(bucket)
            bucket = [b]
        else:
            bucket.append(b)
    flush(bucket)
    return out
