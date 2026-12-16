"""Pepperstone CFD registry filter."""

from __future__ import annotations

from src.cfd_universe import filter_cfd_symbols


def test_filter_keeps_registry_cfds():
    ok, bad = filter_cfd_symbols(
        ["EURUSD", "spy", "XAUUSD", "BTC/USD"],
        "config/assets.pepperstone.yaml",
    )
    assert ok == ["EURUSD", "XAUUSD"]
    assert "SPY" in bad
    assert "BTCUSD" in bad


def test_filter_empty_when_no_registry(tmp_path):
    missing = tmp_path / "none.yaml"
    ok, bad = filter_cfd_symbols(["EURUSD"], missing)
    assert ok == []
    assert bad == ["EURUSD"]
