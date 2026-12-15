"""Position sizing and daily risk state."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class OpenTradeMeta:
    """Soft-exit context for a live paper position (scalp mode)."""

    symbol: str
    side: str  # long | short
    entry: float
    qty: float
    zone_top: float | None = None
    zone_bottom: float | None = None
    client_order_id: str | None = None


@dataclass
class RiskState:
    day: date | None = None
    day_start_equity: float = 0.0
    realized_pnl: float = 0.0
    trades_today: int = 0
    halted: bool = False
    traded_ids: set[str] = field(default_factory=set)
    open_trade: OpenTradeMeta | None = None
    # Empty broker reconciles after a fill are common; require N flats before clearing.
    flat_polls: int = 0

    def roll_day(self, today: date, equity: float) -> None:
        if self.day != today:
            self.day = today
            self.day_start_equity = equity
            self.realized_pnl = 0.0
            self.trades_today = 0
            self.halted = False
            self.traded_ids = set()
            # keep open_trade across day roll for 24/7 crypto

    def register_fill(self, client_order_id: str, pnl: float = 0.0) -> None:
        self.trades_today += 1
        self.realized_pnl += pnl
        self.traded_ids.add(client_order_id)

    def update_halt(self, daily_halt_pct: float, current_equity: float | None = None) -> bool:
        if self.day_start_equity <= 0:
            return self.halted
        # Prefer realized; also halt if equity drawdown exceeds limit
        loss = -self.realized_pnl if self.realized_pnl < 0 else 0.0
        if current_equity is not None:
            dd = max(0.0, self.day_start_equity - current_equity)
            loss = max(loss, dd)
        if loss >= self.day_start_equity * daily_halt_pct:
            self.halted = True
        return self.halted


def position_size(
    *,
    equity: float,
    entry: float,
    stop: float,
    per_trade_pct: float,
) -> int:
    """
    Shares = min(risk_budget / stop_distance, equity / entry), floored, min 1 if affordable.

    Caps notional at equity so a tight stop cannot size up into 4x buying power.
    """
    if equity <= 0 or entry <= 0:
        return 0
    stop_dist = abs(entry - stop)
    if stop_dist <= 0:
        return 0

    risk_budget = equity * per_trade_pct
    shares_by_risk = int(risk_budget // stop_dist)
    shares_by_notional = int(equity // entry)
    qty = min(shares_by_risk, shares_by_notional)
    if qty < 1:
        # Only allow 1 share if the dollar risk of 1 share is within budget
        if stop_dist <= risk_budget and entry <= equity:
            return 1
        return 0
    return qty


def position_size_fractional(
    *,
    equity: float,
    entry: float,
    stop: float,
    per_trade_pct: float,
    qty_decimals: int = 6,
    min_notional: float = 1.0,
    notional_pct: float = 0.0,
) -> float:
    """Fractional coin size. Prefer notional_pct when set (scalp); else risk/stop."""
    if equity <= 0 or entry <= 0:
        return 0.0
    if notional_pct and notional_pct > 0:
        qty = (equity * notional_pct) / entry
    else:
        stop_dist = abs(entry - stop)
        if stop_dist <= 0:
            return 0.0
        risk_budget = equity * per_trade_pct
        qty = min(risk_budget / stop_dist, equity / entry)
    qty = min(qty, equity / entry)
    step = 10 ** (-qty_decimals)
    qty = (qty // step) * step
    if qty * entry < min_notional:
        return 0.0
    return round(qty, qty_decimals)


def adapt_for_price(cfg, price: float):
    """Scale tick / min-stop to the instrument's price (crypto or high-priced names)."""
    cfg = cfg.model_copy(deep=True)
    if price >= 1000:
        tick = 0.1
    elif price >= 100:
        tick = 0.01
    elif price >= 1:
        tick = 0.001
    elif price >= 0.01:
        tick = 0.00001
    else:
        tick = 1e-8
    cfg.liquidity.tick_size = tick
    cfg.risk.min_stop_dollars = max(price * 0.0004, tick * 5)
    return cfg


def round_price(price: float) -> float:
    if price >= 1000:
        return round(price, 2)
    if price >= 1:
        return round(price, 4)
    if price >= 0.01:
        return round(price, 6)
    return round(price, 8)
