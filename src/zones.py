"""Fair Value Gaps, iFVG, Order Blocks, Breakers, OTE."""

from __future__ import annotations

from src.models import Bar, Side, StructureEvent, StructureKind, Zone, ZoneKind


def detect_fvgs(bars: list[Bar]) -> list[Zone]:
    """
    Bullish FVG: high[i-2] < low[i]  (gap up)
    Bearish FVG: low[i-2] > high[i]  (gap down)
    """
    zones: list[Zone] = []
    for i in range(2, len(bars)):
        a, b, c = bars[i - 2], bars[i - 1], bars[i]
        # Bullish
        if a.high < c.low:
            zones.append(
                Zone(
                    kind=ZoneKind.FVG,
                    side=Side.LONG,
                    top=c.low,
                    bottom=a.high,
                    created_index=i,
                    created_at=c.timestamp,
                    meta={"impulse_index": i - 1},
                )
            )
        # Bearish
        if a.low > c.high:
            zones.append(
                Zone(
                    kind=ZoneKind.FVG,
                    side=Side.SHORT,
                    top=a.low,
                    bottom=c.high,
                    created_index=i,
                    created_at=c.timestamp,
                    meta={"impulse_index": i - 1},
                )
            )
    return zones


def update_fvg_state(zones: list[Zone], bars: list[Bar]) -> list[Zone]:
    """
    Mark mitigation (touch) and invalidation (close through distal).
    Convert fully invalidated FVGs into iFVGs (inverted direction).
    """
    ifvg_new: list[Zone] = []
    for z in zones:
        if z.kind not in (ZoneKind.FVG, ZoneKind.IFVG) or z.invalidated:
            continue
        for i in range(z.created_index + 1, len(bars)):
            bar = bars[i]
            # Mitigation: price trades into the gap
            if not z.mitigated and bar.low <= z.top and bar.high >= z.bottom:
                z.mitigated = True

            if z.kind == ZoneKind.FVG:
                if z.side == Side.LONG and bar.close < z.bottom:
                    z.invalidated = True
                    # Invert → bearish iFVG using same bounds
                    ifvg_new.append(
                        Zone(
                            kind=ZoneKind.IFVG,
                            side=Side.SHORT,
                            top=z.top,
                            bottom=z.bottom,
                            created_index=i,
                            created_at=bar.timestamp,
                            meta={"from_fvg_index": z.created_index},
                        )
                    )
                    break
                if z.side == Side.SHORT and bar.close > z.top:
                    z.invalidated = True
                    ifvg_new.append(
                        Zone(
                            kind=ZoneKind.IFVG,
                            side=Side.LONG,
                            top=z.top,
                            bottom=z.bottom,
                            created_index=i,
                            created_at=bar.timestamp,
                            meta={"from_fvg_index": z.created_index},
                        )
                    )
                    break
            elif z.kind == ZoneKind.IFVG:
                # iFVG invalidates the same distal way relative to its new side
                if z.side == Side.LONG and bar.close < z.bottom:
                    z.invalidated = True
                    break
                if z.side == Side.SHORT and bar.close > z.top:
                    z.invalidated = True
                    break
    zones.extend(ifvg_new)
    return zones


def active_fvgs(zones: list[Zone]) -> list[Zone]:
    return [
        z
        for z in zones
        if z.kind in (ZoneKind.FVG, ZoneKind.IFVG) and not z.invalidated
    ]


def detect_order_blocks(
    bars: list[Bar],
    events: list[StructureEvent],
    *,
    lookback: int = 10,
) -> list[Zone]:
    """
    OB = last opposite candle before the displacement that caused BOS/MSS.
    Bullish OB: last bearish candle before bullish BOS/MSS.
    Bearish OB: last bullish candle before bearish BOS/MSS.
    """
    obs: list[Zone] = []
    for ev in events:
        if ev.kind not in (StructureKind.BOS, StructureKind.MSS, StructureKind.CHOCH):
            continue
        start = max(0, ev.index - lookback)
        window = bars[start:ev.index]
        if not window:
            continue

        if ev.side == Side.LONG:
            # last bearish candle
            opp = None
            for b in reversed(window):
                if b.close < b.open:
                    opp = b
                    break
            if opp is None:
                continue
            idx = bars.index(opp) if opp in bars else start
            try:
                idx = next(
                    i
                    for i, b in enumerate(bars)
                    if b.timestamp == opp.timestamp and b.open == opp.open
                )
            except StopIteration:
                idx = start
            obs.append(
                Zone(
                    kind=ZoneKind.OB,
                    side=Side.LONG,
                    top=opp.high,
                    bottom=opp.low,
                    created_index=ev.index,
                    created_at=bars[ev.index].timestamp,
                    meta={"ob_bar_index": idx, "event": ev.kind.value},
                )
            )
        else:
            opp = None
            for b in reversed(window):
                if b.close > b.open:
                    opp = b
                    break
            if opp is None:
                continue
            try:
                idx = next(
                    i
                    for i, b in enumerate(bars)
                    if b.timestamp == opp.timestamp and b.open == opp.open
                )
            except StopIteration:
                idx = start
            obs.append(
                Zone(
                    kind=ZoneKind.OB,
                    side=Side.SHORT,
                    top=opp.high,
                    bottom=opp.low,
                    created_index=ev.index,
                    created_at=bars[ev.index].timestamp,
                    meta={"ob_bar_index": idx, "event": ev.kind.value},
                )
            )
    return obs


def update_breakers(obs: list[Zone], bars: list[Bar]) -> list[Zone]:
    """
    Breaker: OB broken by close, then becomes opposite polarity zone.
    We mark the original OB invalidated and append a BREAKER zone.
    """
    breakers: list[Zone] = []
    for z in obs:
        if z.kind != ZoneKind.OB or z.invalidated:
            continue
        for i in range(z.created_index + 1, len(bars)):
            bar = bars[i]
            broken = False
            if z.side == Side.LONG and bar.close < z.bottom:
                broken = True
                new_side = Side.SHORT
            elif z.side == Side.SHORT and bar.close > z.top:
                broken = True
                new_side = Side.LONG
            if broken:
                z.invalidated = True
                breakers.append(
                    Zone(
                        kind=ZoneKind.BREAKER,
                        side=new_side,
                        top=z.top,
                        bottom=z.bottom,
                        created_index=i,
                        created_at=bar.timestamp,
                        meta={"from_ob_index": z.created_index},
                    )
                )
                break
    return breakers


def detect_ote(
    bars: list[Bar],
    events: list[StructureEvent],
    *,
    fib_low: float = 0.62,
    fib_high: float = 0.79,
) -> list[Zone]:
    """
    OTE = 0.62–0.79 retracement of the impulse that made MSS (or last BOS).
    Bullish: impulse low→high, OTE from high down.
    Bearish: impulse high→low, OTE from low up.
    """
    otes: list[Zone] = []
    for ev in events:
        if ev.kind not in (StructureKind.MSS, StructureKind.BOS):
            continue
        # Find impulse swing: from last opposite extreme before the break
        impulse_start_idx = _impulse_origin(bars, ev)
        if impulse_start_idx is None:
            continue
        start_bar = bars[impulse_start_idx]
        end_bar = bars[ev.index]

        if ev.side == Side.LONG:
            impulse_low = min(b.low for b in bars[impulse_start_idx : ev.index + 1])
            impulse_high = max(b.high for b in bars[impulse_start_idx : ev.index + 1])
            rng = impulse_high - impulse_low
            if rng <= 0:
                continue
            # Retrace from high: top = high - 0.62*rng, bottom = high - 0.79*rng
            top = impulse_high - fib_low * rng
            bottom = impulse_high - fib_high * rng
            otes.append(
                Zone(
                    kind=ZoneKind.OTE,
                    side=Side.LONG,
                    top=top,
                    bottom=bottom,
                    created_index=ev.index,
                    created_at=end_bar.timestamp,
                    impulse_high=impulse_high,
                    impulse_low=impulse_low,
                )
            )
        else:
            impulse_high = max(b.high for b in bars[impulse_start_idx : ev.index + 1])
            impulse_low = min(b.low for b in bars[impulse_start_idx : ev.index + 1])
            rng = impulse_high - impulse_low
            if rng <= 0:
                continue
            # Retrace from low: bottom = low + 0.62*rng, top = low + 0.79*rng
            bottom = impulse_low + fib_low * rng
            top = impulse_low + fib_high * rng
            otes.append(
                Zone(
                    kind=ZoneKind.OTE,
                    side=Side.SHORT,
                    top=top,
                    bottom=bottom,
                    created_index=ev.index,
                    created_at=end_bar.timestamp,
                    impulse_high=impulse_high,
                    impulse_low=impulse_low,
                )
            )
    return otes


def _impulse_origin(bars: list[Bar], ev: StructureEvent) -> int | None:
    """Index of the swing that started the impulse into the structure break."""
    look = max(0, ev.index - 30)
    if ev.side == Side.LONG:
        # lowest low before break
        segment = bars[look:ev.index]
        if not segment:
            return None
        lo = min(segment, key=lambda b: b.low)
        return next(i for i, b in enumerate(bars) if b.timestamp == lo.timestamp and b.low == lo.low)
    segment = bars[look:ev.index]
    if not segment:
        return None
    hi = max(segment, key=lambda b: b.high)
    return next(i for i, b in enumerate(bars) if b.timestamp == hi.timestamp and b.high == hi.high)


def price_in_zone(price: float, zone: Zone) -> bool:
    return zone.bottom <= price <= zone.top


def zones_overlapping(
    a: list[Zone],
    b: list[Zone],
    *,
    side: Side | None = None,
) -> list[tuple[Zone, Zone]]:
    pairs = []
    for za in a:
        if side and za.side != side:
            continue
        for zb in b:
            if side and zb.side != side:
                continue
            if za.overlaps(zb):
                pairs.append((za, zb))
    return pairs


def build_all_zones(
    bars: list[Bar],
    events: list[StructureEvent],
    *,
    fib_low: float = 0.62,
    fib_high: float = 0.79,
) -> list[Zone]:
    """Full zone pipeline for a bar series."""
    fvgs = detect_fvgs(bars)
    update_fvg_state(fvgs, bars)
    obs = detect_order_blocks(bars, events)
    breakers = update_breakers(obs, bars)
    otes = detect_ote(bars, events, fib_low=fib_low, fib_high=fib_high)
    return fvgs + obs + breakers + otes
