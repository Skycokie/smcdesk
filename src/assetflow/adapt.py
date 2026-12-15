"""Apply AssetProfile tick / stop floors onto a config copy."""

from __future__ import annotations

from src.assetflow.profile import AssetProfile


def apply_profile(cfg, profile: AssetProfile, price: float | None = None):
    """
    Scale liquidity.tick_size and risk.min_stop_dollars from the instrument profile.
    Stop floor = max(5 * pip_size, 0.04% of price when price known).
    """
    cfg = cfg.model_copy(deep=True)
    tick = profile.tick_size
    cfg.liquidity.tick_size = tick
    pip_floor = profile.pip_size * 5
    pct_floor = (price * 0.0004) if price and price > 0 else 0.0
    cfg.risk.min_stop_dollars = max(pip_floor, pct_floor, tick * 5)
    return cfg
