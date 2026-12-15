"""Short-horizon flow metrics from 1m bars (bar-body volume proxy)."""

from __future__ import annotations

from dataclasses import dataclass

from src.assetflow.profile import AssetProfile
from src.models import Bar


@dataclass(frozen=True)
class FlowMetrics:
    symbol: str
    imbalance: float  # [-1, 1] positive = buy pressure
    atr: float
    atr_pips: float
    buy_volume: float
    sell_volume: float
    bars_used: int

    @property
    def aligned_long(self) -> bool:
        return self.imbalance > 0.15

    @property
    def aligned_short(self) -> bool:
        return self.imbalance < -0.15


def compute_flow(
    symbol: str,
    bars: list[Bar],
    profile: AssetProfile | None = None,
    lookback: int = 20,
) -> FlowMetrics:
    """Signed body-volume imbalance + simple ATR over the last `lookback` bars."""
    window = bars[-lookback:] if bars else []
    if not window:
        return FlowMetrics(
            symbol=symbol,
            imbalance=0.0,
            atr=0.0,
            atr_pips=0.0,
            buy_volume=0.0,
            sell_volume=0.0,
            bars_used=0,
        )

    buy_vol = 0.0
    sell_vol = 0.0
    ranges: list[float] = []
    for b in window:
        vol = float(getattr(b, "volume", 0) or 0)
        body = b.close - b.open
        # weight by volume when present, else by body size
        weight = vol if vol > 0 else abs(body)
        if body > 0:
            buy_vol += weight
        elif body < 0:
            sell_vol += weight
        ranges.append(b.high - b.low)

    total = buy_vol + sell_vol
    imbalance = ((buy_vol - sell_vol) / total) if total > 0 else 0.0
    atr = sum(ranges) / len(ranges) if ranges else 0.0
    pip = profile.pip_size if profile and profile.pip_size > 0 else 0.0
    atr_pips = (atr / pip) if pip else 0.0

    return FlowMetrics(
        symbol=symbol,
        imbalance=max(-1.0, min(1.0, imbalance)),
        atr=atr,
        atr_pips=atr_pips,
        buy_volume=buy_vol,
        sell_volume=sell_vol,
        bars_used=len(window),
    )
