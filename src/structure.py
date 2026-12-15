"""Market structure: swings, BOS, CHoCH, MSS, CISD."""

from __future__ import annotations

from src.models import Bar, Side, StructureEvent, StructureKind, SwingPoint, Trend, Zone, ZoneKind


def find_swings(bars: list[Bar], left: int = 1, right: int = 1) -> list[SwingPoint]:
    """3-candle fractal swings (left=1, right=1 by default)."""
    swings: list[SwingPoint] = []
    n = len(bars)
    for i in range(left, n - right):
        window = bars[i - left : i + right + 1]
        hi = bars[i].high
        lo = bars[i].low
        if all(hi >= b.high for b in window) and any(hi > b.high for b in window if b is not bars[i]):
            swings.append(SwingPoint(i, hi, "high", bars[i].timestamp))
        if all(lo <= b.low for b in window) and any(lo < b.low for b in window if b is not bars[i]):
            swings.append(SwingPoint(i, lo, "low", bars[i].timestamp))
    return swings


def _last_swing(swings: list[SwingPoint], kind: str, before: int) -> SwingPoint | None:
    for s in reversed(swings):
        if s.kind == kind and s.index < before:
            return s
    return None


def detect_structure(
    bars: list[Bar],
    *,
    fvgs: list[Zone] | None = None,
) -> tuple[list[StructureEvent], Trend]:
    """
    Walk bars left→right and emit BOS / CHoCH / MSS.

    - BOS: close beyond last swing in current trend direction
    - CHoCH: first close beyond last swing against current trend
    - MSS: CHoCH that leaves a FVG overlapping the break candle
    """
    if len(bars) < 5:
        return [], Trend.NEUTRAL

    swings = find_swings(bars)
    events: list[StructureEvent] = []
    trend = Trend.NEUTRAL
    fvg_list = fvgs or []

    for i in range(2, len(bars)):
        bar = bars[i]
        sh = _last_swing(swings, "high", i)
        sl = _last_swing(swings, "low", i)

        bullish_break = sh is not None and bar.close > sh.price
        bearish_break = sl is not None and bar.close < sl.price

        if not bullish_break and not bearish_break:
            continue

        has_fvg = _has_nearby_fvg(fvg_list, i, bar)

        if bullish_break:
            if trend in (Trend.NEUTRAL, Trend.BEARISH):
                kind = StructureKind.MSS if has_fvg else StructureKind.CHOCH
                events.append(
                    StructureEvent(
                        kind=kind,
                        side=Side.LONG,
                        index=i,
                        price=bar.close,
                        timestamp=bar.timestamp,
                        swing_broken=sh.price,
                        has_fvg=has_fvg,
                    )
                )
                trend = Trend.BULLISH
            elif trend == Trend.BULLISH:
                events.append(
                    StructureEvent(
                        kind=StructureKind.BOS,
                        side=Side.LONG,
                        index=i,
                        price=bar.close,
                        timestamp=bar.timestamp,
                        swing_broken=sh.price,
                        has_fvg=has_fvg,
                    )
                )

        if bearish_break:
            if trend in (Trend.NEUTRAL, Trend.BULLISH):
                kind = StructureKind.MSS if has_fvg else StructureKind.CHOCH
                events.append(
                    StructureEvent(
                        kind=kind,
                        side=Side.SHORT,
                        index=i,
                        price=bar.close,
                        timestamp=bar.timestamp,
                        swing_broken=sl.price,
                        has_fvg=has_fvg,
                    )
                )
                trend = Trend.BEARISH
            elif trend == Trend.BEARISH:
                events.append(
                    StructureEvent(
                        kind=StructureKind.BOS,
                        side=Side.SHORT,
                        index=i,
                        price=bar.close,
                        timestamp=bar.timestamp,
                        swing_broken=sl.price,
                        has_fvg=has_fvg,
                    )
                )

    return events, trend


def _has_nearby_fvg(fvgs: list[Zone], index: int, bar: Bar) -> bool:
    for z in fvgs:
        if z.kind not in (ZoneKind.FVG, ZoneKind.IFVG):
            continue
        if abs(z.created_index - index) <= 2:
            return True
        # FVG overlapping the break candle range
        if z.bottom <= bar.high and z.top >= bar.low and z.created_index <= index:
            return True
    return False


def latest_bias(events: list[StructureEvent]) -> StructureEvent | None:
    """Most recent BOS or MSS defines bias; CHoCH alone does not until confirmed."""
    for e in reversed(events):
        if e.kind in (StructureKind.BOS, StructureKind.MSS):
            return e
    # Fall back to last CHoCH if no BOS/MSS yet
    return events[-1] if events else None


def detect_cisd(
    bars: list[Bar],
    *,
    side: Side,
    lookback: int = 8,
    zone_top: float | None = None,
    zone_bottom: float | None = None,
) -> bool:
    """
    CISD: after a run of candles opposite to intended trade direction,
    a close beyond the open of the last candle in that run, while price is in zone.

    For LONG: after a series of down/bearish candles, close > open of that last down candle.
    For SHORT: after a series of up/bullish candles, close < open of that last up candle.
    """
    if len(bars) < 3:
        return False

    last = bars[-1]
    if zone_top is not None and zone_bottom is not None:
        # Price must be interacting with the zone
        if last.low > zone_top or last.high < zone_bottom:
            return False

    window = bars[-(lookback + 1) : -1]
    if not window:
        return False

    if side == Side.LONG:
        # Find trailing bearish series (close < open)
        series: list[Bar] = []
        for b in reversed(window):
            if b.close < b.open:
                series.append(b)
            elif series:
                break
            else:
                continue
        if not series:
            return False
        last_opp = series[0]  # most recent bearish in the run
        return last.close > last_opp.open

    # SHORT
    series = []
    for b in reversed(window):
        if b.close > b.open:
            series.append(b)
        elif series:
            break
        else:
            continue
    if not series:
        return False
    last_opp = series[0]
    return last.close < last_opp.open
