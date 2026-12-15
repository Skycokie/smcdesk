"""AssetFlow profile, sizing, adapt, and flow metrics."""

from __future__ import annotations

from datetime import datetime, timezone

from src.assetflow import apply_profile, compute_flow, load_registry, position_size_lots
from src.assetflow.profile import AssetProfile
from src.config import load_config
from src.models import Bar


def test_registry_loads_pepperstone_assets():
    reg = load_registry("config/assets.pepperstone.yaml")
    eurusd = reg.get("EURUSD")
    assert eurusd.asset_class == "forex"
    assert eurusd.pip_size == 0.0001
    assert eurusd.contract_size == 100_000
    assert "XAUUSD" in reg
    assert eurusd.price_to_pips(0.0010) == 10.0


def test_fallback_profile_for_unknown():
    reg = load_registry("config/assets.pepperstone.yaml")
    p = reg.get("UNKNOWNXYZ", price=1.25)
    assert p.asset_class == "forex"
    assert p.tick_size > 0


def test_position_size_lots_notional():
    profile = AssetProfile(
        symbol="EURUSD",
        asset_class="forex",
        digits=5,
        tick_size=0.00001,
        pip_size=0.0001,
        pip_value_per_lot=10.0,
        contract_size=100_000,
        min_volume=0.01,
        volume_step=0.01,
        max_leverage_retail=30,
        session="fx24",
    )
    # equity 100k * 2% = 2000 notional; per lot at 1.10 = 110_000 → ~0.018 → snap 0.01
    lots = position_size_lots(equity=100_000, entry=1.10, profile=profile, notional_pct=0.02)
    assert lots == 0.01

    lots_big = position_size_lots(equity=1_000_000, entry=1.0, profile=profile, notional_pct=0.02)
    # 20_000 / 100_000 = 0.20
    assert lots_big == 0.20

    # $10k demo * 2% = $200 < 0.01 lot notional (~$1100) → bump to min_volume if affordable
    lots_demo = position_size_lots(equity=10_000, entry=1.075, profile=profile, notional_pct=0.02)
    assert lots_demo == 0.01


def test_apply_profile_sets_tick_and_stop():
    cfg = load_config("config.pepperstone.yaml")
    reg = load_registry(cfg.assets_path)
    profile = reg.get("EURUSD")
    adapted = apply_profile(cfg, profile, price=1.10)
    assert adapted.liquidity.tick_size == profile.tick_size
    assert adapted.risk.min_stop_dollars >= profile.pip_size * 5


def test_flow_imbalance_sign():
    ts = datetime(2026, 1, 1, tzinfo=timezone.utc)
    # rising closes → buy pressure
    bars = [
        Bar(timestamp=ts, open=1.0, high=1.1, low=0.9, close=1.05, volume=100),
        Bar(timestamp=ts, open=1.05, high=1.2, low=1.0, close=1.15, volume=100),
        Bar(timestamp=ts, open=1.15, high=1.3, low=1.1, close=1.25, volume=100),
    ]
    flow = compute_flow("EURUSD", bars)
    assert flow.imbalance > 0
    assert flow.aligned_long
    assert flow.bars_used == 3

    down = [
        Bar(timestamp=ts, open=1.2, high=1.2, low=1.0, close=1.0, volume=50),
        Bar(timestamp=ts, open=1.0, high=1.0, low=0.8, close=0.85, volume=50),
    ]
    flow2 = compute_flow("EURUSD", down)
    assert flow2.imbalance < 0
    assert flow2.aligned_short
