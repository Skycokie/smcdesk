"""Buy-side / sell-side liquidity pools and sweeps."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from src.models import Bar, LiquidityLevel, SweepEvent
from src.session import is_rth_bar, to_et
from src.structure import find_swings


def _et_date(ts) -> date:
    return to_et(ts).date()


def find_equal_levels(
    bars: list[Bar],
    *,
    tol: float = 0.02,
    min_touches: int = 2,
) -> list[LiquidityLevel]:
    """Equal highs → BSL, equal lows → SSL within tolerance."""
    swings = find_swings(bars)
    highs = [s for s in swings if s.kind == "high"]
    lows = [s for s in swings if s.kind == "low"]
    levels: list[LiquidityLevel] = []

    levels.extend(_cluster_equals(highs, "bsl", "equal_high", tol, min_touches))
    levels.extend(_cluster_equals(lows, "ssl", "equal_low", tol, min_touches))
    return levels


def _cluster_equals(
    swings,
    kind: str,
    source: str,
    tol: float,
    min_touches: int,
) -> list[LiquidityLevel]:
    used = set()
    out: list[LiquidityLevel] = []
    for i, s in enumerate(swings):
        if i in used:
            continue
        cluster = [s]
        used.add(i)
        for j, t in enumerate(swings):
            if j in used:
                continue
            if abs(t.price - s.price) <= tol:
                cluster.append(t)
                used.add(j)
        if len(cluster) >= min_touches:
            # Use the latest swing as the level index
            last = max(cluster, key=lambda x: x.index)
            avg = sum(c.price for c in cluster) / len(cluster)
            out.append(
                LiquidityLevel(
                    price=avg,
                    kind=kind,
                    source=source,
                    index=last.index,
                    timestamp=last.timestamp,
                )
            )
    return out


def session_liquidity(
    bars: list[Bar],
    *,
    session_cfg=None,
) -> list[LiquidityLevel]:
    """Previous day and current session high/low liquidity."""
    if not bars:
        return []

    by_day: dict[date, list[Bar]] = defaultdict(list)
    for b in bars:
        if session_cfg is not None and not is_rth_bar(b.timestamp, session_cfg):
            continue
        by_day[_et_date(b.timestamp)].append(b)

    days = sorted(by_day.keys())
    levels: list[LiquidityLevel] = []

    for di, d in enumerate(days):
        day_bars = by_day[d]
        if not day_bars:
            continue
        # Find session high/low bars
        hi_bar = max(day_bars, key=lambda b: b.high)
        lo_bar = min(day_bars, key=lambda b: b.low)
        hi_idx = bars.index(hi_bar) if hi_bar in bars else day_bars.index(hi_bar)
        lo_idx = bars.index(lo_bar) if lo_bar in bars else day_bars.index(lo_bar)
        # Prefer absolute index into `bars`
        try:
            hi_idx = next(i for i, b in enumerate(bars) if b is hi_bar or (
                b.timestamp == hi_bar.timestamp and b.high == hi_bar.high
            ))
            lo_idx = next(i for i, b in enumerate(bars) if b is lo_bar or (
                b.timestamp == lo_bar.timestamp and b.low == lo_bar.low
            ))
        except StopIteration:
            continue

        source_prefix = "prev_day" if di < len(days) - 1 else "session"
        levels.append(
            LiquidityLevel(
                price=hi_bar.high,
                kind="bsl",
                source=f"{source_prefix}_high",
                index=hi_idx,
                timestamp=hi_bar.timestamp,
            )
        )
        levels.append(
            LiquidityLevel(
                price=lo_bar.low,
                kind="ssl",
                source=f"{source_prefix}_low",
                index=lo_idx,
                timestamp=lo_bar.timestamp,
            )
        )

    return levels


def all_liquidity_levels(
    bars: list[Bar],
    *,
    tol: float = 0.02,
    session_cfg=None,
) -> list[LiquidityLevel]:
    levels = find_equal_levels(bars, tol=tol)
    levels.extend(session_liquidity(bars, session_cfg=session_cfg))
    return levels


def detect_sweeps(
    bars: list[Bar],
    levels: list[LiquidityLevel],
    *,
    lookback: int | None = None,
) -> list[SweepEvent]:
    """
    Sweep: wick trades through a liquidity level, close returns inside.

    BSL sweep (for shorts): high > level, close < level
    SSL sweep (for longs): low < level, close > level
    """
    if not bars or not levels:
        return []

    start = 0 if lookback is None else max(0, len(bars) - lookback)
    sweeps: list[SweepEvent] = []

    for i in range(start, len(bars)):
        bar = bars[i]
        for lvl in levels:
            if lvl.index >= i:
                continue  # level must exist before the sweep candle
            if lvl.kind == "bsl":
                if bar.high > lvl.price and bar.close < lvl.price:
                    sweeps.append(
                        SweepEvent(
                            level=lvl,
                            index=i,
                            timestamp=bar.timestamp,
                            wick_price=bar.high,
                            close_price=bar.close,
                        )
                    )
            elif lvl.kind == "ssl":
                if bar.low < lvl.price and bar.close > lvl.price:
                    sweeps.append(
                        SweepEvent(
                            level=lvl,
                            index=i,
                            timestamp=bar.timestamp,
                            wick_price=bar.low,
                            close_price=bar.close,
                        )
                    )
    return sweeps


def nearest_opposite_liquidity(
    levels: list[LiquidityLevel],
    *,
    side: str,
    from_price: float,
) -> LiquidityLevel | None:
    """
    For a LONG, target nearest BSL above entry.
    For a SHORT, target nearest SSL below entry.
    """
    if side in ("long", "buy"):
        cands = [l for l in levels if l.kind == "bsl" and l.price > from_price]
        return min(cands, key=lambda l: l.price) if cands else None
    cands = [l for l in levels if l.kind == "ssl" and l.price < from_price]
    return max(cands, key=lambda l: l.price) if cands else None
