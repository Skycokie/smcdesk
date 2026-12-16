"""Tests for dashboard config patch + journal filter helpers."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from src import app as dash


def test_merge_whitelist_and_reject_unknown(tmp_path: Path, monkeypatch):
    cfg = {
        "mode": "paper",
        "venue": "pepperstone",
        "symbols": ["US500"],
        "exits": {"mode": "scalp", "take_profit_pct": 0.0025},
        "scoring": {"threshold": 8},
        "risk": {"notional_pct": 0.02, "per_trade_pct": 0.0025},
        "journal": {"path": "data/j.jsonl"},
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    monkeypatch.setattr(dash, "CONFIG_PATH", str(path))
    monkeypatch.setattr(dash, "RESTART_REQUIRED", False)

    merged = dash._merge_config_patch(cfg, {"scoring": {"threshold": 9}, "exits": {"mode": "bracket"}})
    assert merged["scoring"]["threshold"] == 9
    assert merged["exits"]["mode"] == "bracket"
    assert merged["venue"] == "pepperstone"

    try:
        dash._merge_config_patch(cfg, {"broker": {"paper_url": "x"}})
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "broker" in str(exc)


def test_reject_non_cfd_symbols(tmp_path: Path, monkeypatch):
    cfg = {
        "mode": "paper",
        "venue": "pepperstone",
        "symbols": ["EURUSD"],
        "assets_path": "config/assets.pepperstone.yaml",
        "exits": {"mode": "scalp", "take_profit_pct": 0.0025},
        "scoring": {"threshold": 8},
        "risk": {"notional_pct": 0.02},
        "journal": {"path": "data/j.jsonl"},
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    monkeypatch.setattr(dash, "CONFIG_PATH", str(path))
    monkeypatch.setattr(dash, "RESTART_REQUIRED", False)

    try:
        dash._merge_config_patch(cfg, {"symbols": ["EURUSD", "SPY"]})
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "SPY" in str(exc)


def test_live_requires_confirm(tmp_path: Path, monkeypatch):

    cfg = {
        "mode": "paper",
        "venue": "pepperstone",
        "symbols": ["NAS100"],
        "exits": {"mode": "scalp", "take_profit_pct": 0.0025},
        "scoring": {"threshold": 8},
        "risk": {
            "per_trade_pct": 0.0025,
            "daily_halt_pct": 0.02,
            "max_trades_per_day": 6,
            "max_open_positions": 1,
            "notional_pct": 0.02,
        },
        "journal": {"path": "data/j.jsonl"},
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    monkeypatch.setattr(dash, "CONFIG_PATH", str(path))
    monkeypatch.setattr(dash, "RESTART_REQUIRED", False)

    try:
        dash.apply_config_patch({"mode": "live"})
        assert False, "expected PermissionError"
    except PermissionError:
        pass

    result = dash.apply_config_patch({"mode": "live", "confirm_live": "LIVE"})
    assert result["ok"] is True
    assert result["restart_required"] is True
    reloaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert reloaded["mode"] == "live"
    assert path.with_suffix(".yaml.bak").exists() or (path.parent / "config.yaml.bak").exists()


def test_filter_journal_exit():
    rows = [
        {"event": "order", "symbol": "US500", "ts": "1"},
        {"event": "info", "message": "exit", "symbol": "US500", "reason": "distal_break", "pnl_pct": -0.1, "ts": "2"},
        {"event": "info", "message": "size_zero", "symbol": "EURUSD", "ts": "3"},
        {"event": "setup", "symbol": "NAS100", "ts": "4"},
    ]
    exits = dash.filter_journal(rows, event="exit", limit=10)
    assert len(exits) == 1
    assert exits[0]["reason"] == "distal_break"
    us = dash.filter_journal(rows, symbol="us500", limit=10)
    assert len(us) == 2
    q = dash.filter_journal(rows, q="size_zero", limit=10)
    assert len(q) == 1
