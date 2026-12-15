"""Tests for Omega read-only journal tools + proposal apply filter."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml

from src.omega_tools import cmd_journal_summary, cmd_journal_tail, cmd_profiles, main

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).parent / "fixtures" / "journal_sample.jsonl"


def _load_apply_mod():
    path = ROOT / "scripts" / "apply_omega_proposal.py"
    spec = importlib.util.spec_from_file_location("apply_omega_proposal", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


apply_mod = _load_apply_mod()
_filter_proposal = apply_mod._filter_proposal
deep_merge = apply_mod.deep_merge


def test_journal_summary_counts():
    summary = cmd_journal_summary(FIXTURE, hours=24 * 365)
    assert summary["setups"] == 3
    assert summary["accepted"] == 1
    assert summary["rejected"] == 2
    assert summary["orders"] == 1
    assert summary["exits"] >= 1
    assert "score_below_threshold:6<8" in summary["reject_reasons"]
    assert "chase" in summary["reject_reasons"]
    assert "BTC/USD" in summary["symbols"]
    assert "by_symbol" in summary
    assert "exit_reasons" in summary


def test_filter_proposal_allows_exits_scalp_knobs():
    raw = {
        "exits": {"take_profit_pct": 0.003, "mode": "scalp", "evil": True},
        "risk": {"max_spread_bps": 15, "max_open_positions": 1},
    }
    patch = _filter_proposal(raw)
    assert patch["exits"] == {"take_profit_pct": 0.003, "mode": "scalp"}
    assert patch["risk"]["max_spread_bps"] == 15
    assert patch["risk"]["max_open_positions"] == 1


def test_journal_tail():
    tail = cmd_journal_tail(FIXTURE, n=2)
    assert tail["n"] == 2
    assert tail["events"][-1]["message"] == "runner_start"


def test_profiles_load():
    out = cmd_profiles("config/assets.pepperstone.yaml")
    assert out["count"] >= 4
    symbols = {p["symbol"] for p in out["profiles"]}
    assert "EURUSD" in symbols


def test_cli_journal_summary(capsys):
    code = main(["journal-summary", "--path", str(FIXTURE), "--hours", "9999"])
    assert code == 0
    captured = capsys.readouterr()
    assert "reject_reasons" in captured.out


def test_filter_proposal_strips_orders():
    raw = {
        "scoring": {"threshold": 7, "weights": {"cisd_confirm": 3, "evil": 9}},
        "risk": {"notional_pct": 0.01, "secret_hack": 1},
        "orders": {"place": "market"},
        "broker": {"live_url": "x"},
    }
    patch = _filter_proposal(raw)
    assert patch["scoring"]["threshold"] == 7
    assert patch["scoring"]["weights"] == {"cisd_confirm": 3}
    assert patch["risk"] == {"notional_pct": 0.01}
    assert "orders" not in patch
    assert "broker" not in patch


def test_deep_merge_weights():
    base = {"scoring": {"threshold": 8, "weights": {"cisd_confirm": 2, "killzone": 1}}}
    patch = {"scoring": {"weights": {"cisd_confirm": 3}}}
    merged = deep_merge(base, patch)
    assert merged["scoring"]["threshold"] == 8
    assert merged["scoring"]["weights"]["cisd_confirm"] == 3
    assert merged["scoring"]["weights"]["killzone"] == 1


def test_apply_dry_run(tmp_path):
    apply_main = apply_mod.main

    prop = tmp_path / "p.yaml"
    prop.write_text(
        yaml.safe_dump({"scoring": {"threshold": 7}, "risk": {"notional_pct": 0.015}}),
        encoding="utf-8",
    )
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        (ROOT / "config.alpaca-crypto.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    code = apply_main([str(prop), "--config", str(cfg), "--dry-run"])
    assert code == 0
    # unchanged on dry-run
    assert "threshold: 8" in cfg.read_text(encoding="utf-8") or "threshold: 8" in yaml.safe_dump(
        yaml.safe_load(cfg.read_text(encoding="utf-8"))
    )
