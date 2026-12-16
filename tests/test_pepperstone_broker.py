"""Pepperstone broker live-lock + mock transport smoke tests."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.broker import LiveTradingBlocked
from src.broker_pepperstone import PepperstoneBroker, create_broker
from src.config import AppConfig, load_config


class FakeTransport:
    """Minimal transport that answers send() without network."""

    def __init__(self):
        self.orders = []
        self.closed = []
        self._symbols = {"EURUSD": 1, "XAUUSD": 2}

    def send(self, message):
        name = type(message).__name__
        if name == "ProtoOASymbolsListReq":
            syms = [
                SimpleNamespace(symbolName=n, symbolId=i)
                for n, i in self._symbols.items()
            ]
            return SimpleNamespace(symbol=syms)
        if name == "ProtoOATraderReq":
            trader = SimpleNamespace(
                balance=10_000_00,  # 10000.00 with moneyDigits=2
                moneyDigits=2,
                leverageInCents=3000,
            )
            return SimpleNamespace(trader=trader)
        if name == "ProtoOAReconcileReq":
            return SimpleNamespace(position=[])
        if name == "ProtoOAGetTrendbarsReq":
            # one synthetic M1 bar
            tb = SimpleNamespace(
                low=int(1.10000 * 100_000),
                deltaOpen=0,
                deltaHigh=50,
                deltaClose=20,
                volume=10,
                utcTimestampInMinutes=int(datetime.now(timezone.utc).timestamp() // 60),
            )
            return SimpleNamespace(trendbar=[tb])
        if name == "ProtoOANewOrderReq":
            self.orders.append(message)
            return SimpleNamespace(ok=True)
        if name == "ProtoOAClosePositionReq":
            self.closed.append(message)
            return SimpleNamespace(ok=True)
        return SimpleNamespace()


@pytest.fixture
def pepper_cfg(monkeypatch):
    monkeypatch.setenv("CTRADER_ACCOUNT_ID", "12345")
    cfg = load_config("config.pepperstone.yaml")
    assert cfg.venue == "pepperstone"
    return cfg


def test_live_blocked_without_allow_live(pepper_cfg, monkeypatch):
    monkeypatch.delenv("ALLOW_LIVE", raising=False)
    pepper_cfg.mode = "live"
    with pytest.raises(LiveTradingBlocked):
        PepperstoneBroker(pepper_cfg, transport=FakeTransport())


def test_live_allowed_with_dual_lock(pepper_cfg, monkeypatch):
    monkeypatch.setenv("ALLOW_LIVE", "1")
    pepper_cfg.mode = "live"
    broker = PepperstoneBroker(pepper_cfg, transport=FakeTransport())
    assert broker.mode == "live"


def test_mock_place_market_and_bars(pepper_cfg):
    transport = FakeTransport()
    broker = PepperstoneBroker(pepper_cfg, transport=transport)
    broker._symbol_ids = dict(transport._symbols)
    broker._symbol_names = {v: k for k, v in transport._symbols.items()}
    broker._account_cache["equity"] = 10_000.0

    bars = broker.get_bars("EURUSD", "1Min", days=1)
    assert len(bars) == 1
    assert bars[0].close > 0

    quote = broker.get_latest_quote("EURUSD")
    assert quote is not None and quote["mid"] > 0

    order = broker.place_market(
        symbol="EURUSD",
        side="buy",
        qty=0.05,
        client_order_id="test-coid-1",
    )
    assert order["client_order_id"] == "test-coid-1"
    assert len(transport.orders) == 1
    assert transport.orders[0].volume == 5  # 0.05 lots * 100

    # idempotent
    again = broker.place_market(
        symbol="EURUSD",
        side="buy",
        qty=0.05,
        client_order_id="test-coid-1",
    )
    assert again["client_order_id"] == "test-coid-1"
    assert len(transport.orders) == 1


def test_create_broker_factory_pepperstone(pepper_cfg):
    broker = create_broker(pepper_cfg, transport=FakeTransport())
    assert isinstance(broker, PepperstoneBroker)


def test_create_broker_refuses_non_pepperstone():
    import pytest

    with pytest.raises(ValueError, match="pepperstone"):
        AppConfig(venue="stocks", mode="paper")
    # Bypass validator — factory must still refuse
    cfg = AppConfig.model_construct(venue="stocks", mode="paper")
    with pytest.raises(ValueError, match="Pepperstone CFD"):
        create_broker(cfg)


def test_weekend_clock(pepper_cfg, monkeypatch):
    broker = PepperstoneBroker(pepper_cfg, transport=FakeTransport())
    clock = broker.get_clock()
    assert "is_open" in clock
