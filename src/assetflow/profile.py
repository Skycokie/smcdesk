"""Mathematical profile for a tradable instrument."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

AssetClass = Literal["forex", "index", "metal", "energy", "crypto_cfd", "equity"]
SessionKind = Literal["fx24", "rth_us", "metal"]


@dataclass(frozen=True)
class AssetProfile:
    symbol: str
    asset_class: AssetClass
    digits: int
    tick_size: float
    pip_size: float
    pip_value_per_lot: float
    contract_size: float
    min_volume: float
    volume_step: float
    max_leverage_retail: float
    session: SessionKind
    quote_currency: str = "USD"
    ctrader_name: str | None = None  # broker symbol override

    def price_to_pips(self, price_dist: float) -> float:
        if self.pip_size <= 0:
            return 0.0
        return abs(price_dist) / self.pip_size

    def pips_to_price(self, pips: float) -> float:
        return abs(pips) * self.pip_size

    def notional_per_lot(self, price: float) -> float:
        return abs(price) * self.contract_size
