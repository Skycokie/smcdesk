"""YAML-backed AssetProfile registry with price-bucket fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from src.assetflow.profile import AssetClass, AssetProfile, SessionKind


def _fallback_profile(symbol: str, price: float | None = None) -> AssetProfile:
    """Derive a coarse profile when the symbol is missing from the registry."""
    px = price if price and price > 0 else 1.0
    if px >= 1000:
        tick, pip, digits = 0.1, 0.1, 1
        contract = 1.0
        asset_class: AssetClass = "index"
        session: SessionKind = "rth_us"
    elif px >= 100:
        tick, pip, digits = 0.01, 0.01, 2
        contract = 1.0
        asset_class = "metal"
        session = "metal"
    elif px >= 10:
        tick, pip, digits = 0.01, 0.01, 2
        contract = 1.0
        asset_class = "index"
        session = "rth_us"
    elif px >= 1:
        tick, pip, digits = 0.0001, 0.0001, 4
        contract = 100_000.0
        asset_class = "forex"
        session = "fx24"
    else:
        tick, pip, digits = 0.00001, 0.00001, 5
        contract = 100_000.0
        asset_class = "forex"
        session = "fx24"

    return AssetProfile(
        symbol=symbol.upper(),
        asset_class=asset_class,
        digits=digits,
        tick_size=tick,
        pip_size=pip,
        pip_value_per_lot=pip * contract if asset_class == "forex" else pip,
        contract_size=contract,
        min_volume=0.01,
        volume_step=0.01,
        max_leverage_retail=30.0 if asset_class == "forex" else 20.0,
        session=session,
        quote_currency="USD",
    )


def _parse_profile(raw: dict[str, Any], symbol: str) -> AssetProfile:
    return AssetProfile(
        symbol=symbol.upper(),
        asset_class=raw.get("asset_class", "forex"),
        digits=int(raw.get("digits", 5)),
        tick_size=float(raw["tick_size"]),
        pip_size=float(raw.get("pip_size", raw["tick_size"])),
        pip_value_per_lot=float(raw.get("pip_value_per_lot", 10.0)),
        contract_size=float(raw.get("contract_size", 100_000.0)),
        min_volume=float(raw.get("min_volume", 0.01)),
        volume_step=float(raw.get("volume_step", 0.01)),
        max_leverage_retail=float(raw.get("max_leverage_retail", 30.0)),
        session=raw.get("session", "fx24"),
        quote_currency=str(raw.get("quote_currency", "USD")),
        ctrader_name=raw.get("ctrader_name"),
    )


class AssetRegistry:
    def __init__(self, profiles: dict[str, AssetProfile] | None = None):
        self._profiles = {k.upper(): v for k, v in (profiles or {}).items()}

    def get(self, symbol: str, price: float | None = None) -> AssetProfile:
        key = symbol.upper().replace("/", "")
        if key in self._profiles:
            return self._profiles[key]
        # try with slash stripped variants already handled
        for k, v in self._profiles.items():
            if k.replace("/", "") == key or (v.ctrader_name and v.ctrader_name.upper() == symbol.upper()):
                return v
        return _fallback_profile(symbol, price)

    def symbols(self) -> list[str]:
        return sorted(self._profiles.keys())

    def __contains__(self, symbol: str) -> bool:
        key = symbol.upper().replace("/", "")
        return key in self._profiles or any(
            k.replace("/", "") == key for k in self._profiles
        )


def load_registry(path: str | Path | None) -> AssetRegistry:
    if path is None:
        return AssetRegistry()
    p = Path(path)
    if not p.is_absolute():
        root = Path(__file__).resolve().parent.parent.parent
        p = root / p
    if not p.exists():
        return AssetRegistry()
    with p.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    assets = raw.get("assets") or raw
    profiles: dict[str, AssetProfile] = {}
    if isinstance(assets, dict):
        for sym, meta in assets.items():
            if isinstance(meta, dict):
                profiles[sym.upper()] = _parse_profile(meta, sym)
    return AssetRegistry(profiles)
