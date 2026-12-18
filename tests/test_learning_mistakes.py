"""Tests for paper auto-learn mistake miner + apply gate."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from src.learning.apply_safe import ApplyBlocked, apply_patch_safe
from src.learning.mistakes import mine_mistakes
from src.learning.proposal_filter import filter_proposal, sanitize_killzones
from src.config import load_config


def _exit(symbol: str, reason: str, pnl: float, i: int = 0) -> dict:
    return {
        "event": "info",
        "message": "exit",
        "symbol": symbol,
        "reason": reason,
        "pnl_pct": pnl,
        "ts": f"2026-12-14T17:{10+i:02d}:00+02:00",
    }


def test_mine_raises_threshold_on_neg_structure_exits():
    rows = [_exit("US500", "distal_break", -0.0003, i) for i in range(3)]
    current = {
        "scoring": {"threshold": 8},
        "risk": {"notional_pct": 0.02},
        "exits": {"take_profit_pct": 0.0025},
    }
    out = mine_mistakes(rows, current=current)
    assert out["has_patch"]
    assert out["patch"]["scoring"]["threshold"] == 9
    assert out["evidence"]["neg_structure_exits"] == 3


def test_mine_cuts_tp_on_negative_avg_pnl():
    rows = [_exit("NAS100", "take_profit", -0.001, i) for i in range(5)]
    current = {
        "scoring": {"threshold": 8},
        "risk": {"notional_pct": 0.02},
        "exits": {"take_profit_pct": 0.0025},
    }
    out = mine_mistakes(rows, current=current)
    assert out["patch"]["exits"]["take_profit_pct"] == 0.002


def test_mine_weak_symbol_cuts_notional():
    rows = []
    for i in range(3):
        rows.append({"event": "order", "symbol": "XAUUSD", "side": "sell", "qty": 0.01, "ts": f"t{i}"})
        rows.append(_exit("XAUUSD", "distal_break", -0.01, i))
    current = {
        "scoring": {"threshold": 8},
        "risk": {"notional_pct": 0.02},
        "exits": {"take_profit_pct": 0.0025},
    }
    out = mine_mistakes(rows, current=current)
    assert "XAUUSD" in out["evidence"]["weak_symbols"]
    assert out["patch"]["risk"]["notional_pct"] == 0.016


def test_mine_drops_weak_symbols_keeps_floor():
    rows = []
    for i in range(3):
        rows.append({"event": "order", "symbol": "XAUUSD", "side": "sell", "qty": 0.01, "ts": f"t{i}"})
        rows.append(_exit("XAUUSD", "distal_break", -0.01, i))
    current = {
        "scoring": {"threshold": 8},
        "risk": {"notional_pct": 0.02},
        "exits": {"take_profit_pct": 0.0025},
    }
    out = mine_mistakes(
        rows,
        current=current,
        symbols=["EURUSD", "GBPUSD", "XAUUSD", "US500"],
        assets_path="config/assets.pepperstone.yaml",
        drop_weak_symbols=True,
    )
    assert "XAUUSD" in out["evidence"]["weak_symbols"]
    assert out["patch"]["symbols"] == ["EURUSD", "GBPUSD", "US500"]
    assert "XAUUSD" in out["evidence"]["dropped_symbols"]


def test_mine_keeps_weak_symbols_when_drop_disabled():
    rows = []
    for i in range(3):
        rows.append({"event": "order", "symbol": "XAUUSD", "side": "sell", "qty": 0.01, "ts": f"t{i}"})
        rows.append(_exit("XAUUSD", "distal_break", -0.01, i))
    out = mine_mistakes(
        rows,
        current={
            "scoring": {"threshold": 8},
            "risk": {"notional_pct": 0.02},
            "exits": {"take_profit_pct": 0.0025},
        },
        symbols=["EURUSD", "GBPUSD", "XAUUSD", "US500", "NAS100", "USOIL"],
        assets_path="config/assets.pepperstone.yaml",
        drop_weak_symbols=False,
    )
    assert "XAUUSD" in out["evidence"]["weak_symbols"]
    assert "symbols" not in out["patch"]
    assert any("drop_weak_symbols=off" in r for r in out["evidence"]["reasons"])


def test_mine_keeps_universe_when_drop_would_leave_under_two():
    rows = []
    for i in range(3):
        rows.append({"event": "order", "symbol": "XAUUSD", "side": "sell", "qty": 0.01, "ts": f"t{i}"})
        rows.append(_exit("XAUUSD", "distal_break", -0.01, i))
    out = mine_mistakes(
        rows,
        current={
            "scoring": {"threshold": 8},
            "risk": {"notional_pct": 0.02},
            "exits": {"take_profit_pct": 0.0025},
        },
        symbols=["EURUSD", "XAUUSD"],
        assets_path="config/assets.pepperstone.yaml",
    )
    assert "symbols" not in out["patch"]
    assert any("≥2" in r or "keep universe" in r for r in out["evidence"]["reasons"])


def test_sanitize_killzones_rejects_names():
    assert sanitize_killzones(["London", "New York"]) is None
    assert sanitize_killzones([["09:00", "12:00"], ["14:30", "17:00"]]) == [
        ["09:00", "12:00"],
        ["14:30", "17:00"],
    ]
    patch = filter_proposal({"session": {"killzones": ["London", "New York"]}})
    assert patch == {}


def test_filter_clamps_omega_percent_mistakes():
    patch = filter_proposal(
        {
            "scoring": {"threshold": 99},
            "risk": {
                "notional_pct": 2,
                "max_open_positions": 5,
                "max_spread_bps": 80,
            },
            "exits": {"take_profit_pct": 1.5, "mode": "scalp"},
        }
    )
    assert patch["scoring"]["threshold"] == 12
    assert patch["risk"]["notional_pct"] == 0.02
    assert patch["risk"]["max_open_positions"] == 2
    assert patch["risk"]["max_spread_bps"] == 30.0
    assert patch["exits"]["take_profit_pct"] == 0.01


def test_filter_allows_unlimited_and_high_max_trades():
    zero = filter_proposal({"risk": {"max_trades_per_day": 0}})
    assert zero["risk"]["max_trades_per_day"] == 0
    high = filter_proposal({"risk": {"max_trades_per_day": 500}})
    assert high["risk"]["max_trades_per_day"] == 200


def test_apply_noop_when_clamped_matches_current(tmp_path: Path, monkeypatch):
    import src.learning.apply_safe as safe

    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        "mode: paper\nscoring:\n  threshold: 8\nrisk:\n  notional_pct: 0.02\n"
        "exits:\n  take_profit_pct: 0.0025\n",
        encoding="utf-8",
    )
    cool = tmp_path / "cool.json"
    log = tmp_path / "learning.jsonl"
    monkeypatch.setattr(safe, "COOLDOWN_PATH", cool)
    monkeypatch.setattr(safe, "LEARNING_LOG", log)

    before = cfg.read_text(encoding="utf-8")
    # Omega percent-as-integer 2 → clamp 0.02, already current → noop
    result = apply_patch_safe(
        {"risk": {"notional_pct": 2}, "exits": {"take_profit_pct": 0.0025}},
        config_path=cfg,
        skip_cooldown=False,
        source="omega_proposal",
    )
    assert result["applied"] is False
    assert result["reason"] == "noop"
    assert result["restart_required"] is False
    assert cfg.read_text(encoding="utf-8") == before
    assert not cool.exists()
    lines = [json.loads(x) for x in log.read_text(encoding="utf-8").strip().splitlines()]
    assert lines[-1]["reason"] == "noop"
    assert lines[-1]["applied"] is False


def test_apply_threshold_plus_one(tmp_path: Path, monkeypatch):
    import src.learning.apply_safe as safe

    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        "mode: paper\nscoring:\n  threshold: 8\nrisk:\n  notional_pct: 0.02\n"
        "exits:\n  take_profit_pct: 0.0025\n",
        encoding="utf-8",
    )
    cool = tmp_path / "cool.json"
    log = tmp_path / "learning.jsonl"
    monkeypatch.setattr(safe, "COOLDOWN_PATH", cool)
    monkeypatch.setattr(safe, "LEARNING_LOG", log)

    result = apply_patch_safe(
        {"scoring": {"threshold": 9}},
        config_path=cfg,
        skip_cooldown=True,
    )
    assert result["applied"] is True
    reloaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert reloaded["scoring"]["threshold"] == 9
    assert result["before"]["scoring"]["threshold"] == 8
    assert result["after"]["scoring"]["threshold"] == 9


def test_load_config_repairs_blown_knobs(tmp_path: Path):
    cfg = tmp_path / "config.pepperstone.yaml"
    cfg.write_text(
        "mode: paper\nvenue: pepperstone\nrisk:\n  notional_pct: 2\n"
        "  max_open_positions: 5\nexits:\n  take_profit_pct: 1.5\n",
        encoding="utf-8",
    )
    loaded = load_config(cfg)
    assert loaded.risk.notional_pct == 0.02
    assert loaded.risk.max_open_positions == 2
    assert loaded.exits.take_profit_pct == 0.01


def test_load_config_repairs_bad_killzones(tmp_path: Path):
    cfg = tmp_path / "config.pepperstone.yaml"
    cfg.write_text(
        "mode: paper\nvenue: pepperstone\nsession:\n  killzones:\n  - London\n  - New York\n",
        encoding="utf-8",
    )
    loaded = load_config(cfg)
    assert loaded.session.killzones == [["09:00", "12:00"], ["14:30", "17:00"]]
    reloaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert reloaded["session"]["killzones"][0] == ["09:00", "12:00"]


def test_apply_refuses_live(tmp_path: Path):

    cfg = tmp_path / "cfg.yaml"
    cfg.write_text("mode: live\nscoring:\n  threshold: 8\n", encoding="utf-8")
    try:
        apply_patch_safe(
            {"scoring": {"threshold": 9}},
            config_path=cfg,
            skip_cooldown=True,
        )
        assert False, "expected ApplyBlocked"
    except ApplyBlocked as exc:
        assert "paper only" in str(exc)


def test_apply_cooldown_blocks_second(tmp_path: Path, monkeypatch):
    import src.learning.apply_safe as safe

    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        "mode: paper\nscoring:\n  threshold: 8\nrisk:\n  notional_pct: 0.02\nexits:\n  take_profit_pct: 0.0025\n",
        encoding="utf-8",
    )
    cool = tmp_path / "cool.json"
    log = tmp_path / "learning.jsonl"
    monkeypatch.setattr(safe, "COOLDOWN_PATH", cool)
    monkeypatch.setattr(safe, "LEARNING_LOG", log)

    r1 = apply_patch_safe(
        {"scoring": {"threshold": 9}},
        config_path=cfg,
        cooldown_min=60,
        skip_cooldown=False,
    )
    assert r1["applied"] is True
    reloaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert reloaded["scoring"]["threshold"] == 9

    try:
        apply_patch_safe(
            {"scoring": {"threshold": 10}},
            config_path=cfg,
            cooldown_min=60,
            skip_cooldown=False,
        )
        assert False, "expected cooldown block"
    except ApplyBlocked as exc:
        assert "cooldown" in str(exc).lower()

    lines = [json.loads(x) for x in log.read_text(encoding="utf-8").strip().splitlines()]
    assert any(x.get("applied") for x in lines)


def test_filter_still_strips_orders():
    patch = filter_proposal({"orders": {"x": 1}, "scoring": {"threshold": 7}})
    assert patch == {"scoring": {"threshold": 7}}
