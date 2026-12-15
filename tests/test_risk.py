"""Position sizing and daily halt tests."""

from __future__ import annotations

from datetime import date

from src.risk import RiskState, position_size


def test_size_by_risk_and_notional_cap():
    # equity 100k, 0.25% risk = $250, stop $0.50 → 500 shares by risk
    # notional cap = 100000/100 = 1000 → min = 500
    qty = position_size(equity=100_000, entry=100.0, stop=99.5, per_trade_pct=0.0025)
    assert qty == 500


def test_notional_cap_limits_tight_stop():
    # tight stop $0.01 → risk would allow 25_000 shares, notional caps at equity/entry
    qty = position_size(equity=100_000, entry=100.0, stop=99.99, per_trade_pct=0.0025)
    assert qty == 1000  # 100000 // 100


def test_zero_when_unaffordable():
    qty = position_size(equity=50.0, entry=100.0, stop=99.0, per_trade_pct=0.0025)
    assert qty == 0


def test_daily_halt():
    state = RiskState()
    state.roll_day(date(2026, 12, 10), equity=100_000)
    state.realized_pnl = -2500  # 2.5% > 2%
    assert state.update_halt(0.02) is True
    assert state.halted


def test_fractional_crypto_size():
    from src.risk import position_size_fractional

    # $100k, 0.25% = $250 risk, BTC ~50k stop $20 → 12.5 coins, notional cap 2.0
    qty = position_size_fractional(
        equity=100_000,
        entry=50_000,
        stop=49_980,
        per_trade_pct=0.0025,
        qty_decimals=6,
        min_notional=1.0,
    )
    assert 0 < qty <= 100_000 / 50_000
    assert qty == round(min(250 / 20, 2.0), 6)


def test_normalize_crypto_symbol():
    from src.broker import Broker

    assert Broker.normalize_crypto_symbol("btcusdt") == "BTC/USD"
    assert Broker.normalize_crypto_symbol("BTCUSD") == "BTC/USD"
    assert Broker.normalize_crypto_symbol("ETH/USD") == "ETH/USD"
