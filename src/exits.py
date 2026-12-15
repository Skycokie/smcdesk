"""Soft exit helpers for scalp mode (no broker SL/TP)."""

from __future__ import annotations

from src.models import Bar, Side, StructureKind, Zone
from src.structure import detect_structure
from src.zones import detect_fvgs


def closed_outside_zone(bar: Bar, zone: Zone, side: Side) -> bool:
    """True if close left the zone in the trade direction (chased the impulse)."""
    if side == Side.LONG:
        return bar.close > zone.top
    return bar.close < zone.bottom


def is_chase(
    bars_1m: list[Bar],
    bars_5m: list[Bar],
    zone: Zone,
    side: Side,
) -> bool:
    """
    Skip entry if the latest 1m or 5m bar closed outside the zone in bias direction.
    Means price already ran — wait for the next pullback.
    """
    if bars_1m and closed_outside_zone(bars_1m[-1], zone, side):
        return True
    if bars_5m and closed_outside_zone(bars_5m[-1], zone, side):
        return True
    return False


def take_profit_hit(
    *,
    side: Side,
    entry: float,
    mark: float,
    take_profit_pct: float,
) -> bool:
    if entry <= 0 or take_profit_pct <= 0:
        return False
    if side == Side.LONG:
        return mark >= entry * (1.0 + take_profit_pct)
    return mark <= entry * (1.0 - take_profit_pct)


def structure_invalidated(
    *,
    side: Side,
    bars_5m: list[Bar],
    bars_1m: list[Bar],
    zone_top: float | None,
    zone_bottom: float | None,
) -> str | None:
    """
    Exit if CHoCH/MSS against the position on 5m, or 1m close through distal of entry zone.
    """
    if bars_1m and zone_top is not None and zone_bottom is not None:
        last = bars_1m[-1]
        if side == Side.LONG and last.close < zone_bottom:
            return "distal_break"
        if side == Side.SHORT and last.close > zone_top:
            return "distal_break"

    if bars_5m and len(bars_5m) >= 5:
        fvgs = detect_fvgs(bars_5m)
        events, _ = detect_structure(bars_5m, fvgs=fvgs)
        for ev in reversed(events):
            if ev.kind not in (StructureKind.CHOCH, StructureKind.MSS):
                continue
            if side == Side.LONG and ev.side == Side.SHORT:
                return f"structure_{ev.kind.value}"
            if side == Side.SHORT and ev.side == Side.LONG:
                return f"structure_{ev.kind.value}"
            break  # only care about the latest structural event

    return None
