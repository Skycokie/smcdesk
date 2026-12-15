"""Scalp open_trade fill-lag + local has_open guards."""

from __future__ import annotations

from src.risk import OpenTradeMeta, RiskState
from src.runner import _FLAT_POLLS_TO_CLEAR, manage_open_scalp


class _FakeBroker:
    def __init__(self, positions=None):
        self._positions = list(positions or [])

    def get_positions(self):
        return list(self._positions)

    def normalize_crypto_symbol(self, s: str) -> str:
        return s.upper().replace("/", "")


class _FakeJournal:
    def __init__(self):
        self.infos = []

    def log_info(self, message, **kwargs):
        self.infos.append({"message": message, **kwargs})


def test_empty_reconcile_keeps_open_trade_until_flat_polls():
    risk = RiskState(
        open_trade=OpenTradeMeta(symbol="XAUUSD", side="short", entry=3675.0, qty=0.01)
    )
    broker = _FakeBroker([])
    journal = _FakeJournal()
    cfg = type("C", (), {"exits": type("E", (), {"take_profit_pct": 0.0025})(), "timeframes": None, "broker": None})()

    # Stub manage path only for empty positions — real manage needs bars; call logic via empty only
    for i in range(_FLAT_POLLS_TO_CLEAR - 1):
        still = manage_open_scalp(broker, cfg, journal, risk)
        assert still is True
        assert risk.open_trade is not None
        assert risk.flat_polls == i + 1

    still = manage_open_scalp(broker, cfg, journal, risk)
    assert still is False
    assert risk.open_trade is None
