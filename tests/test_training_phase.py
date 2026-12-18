"""Explore → prune promotion when Demo verdict is ok_demo."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from src.learning.training_phase import (
    PHASE_EXPLORE,
    PHASE_PRUNE,
    drop_weak_symbols_enabled,
    evaluate_and_maybe_promote,
    read_state,
)


def _exit(symbol: str, pnl: float, ts: str) -> dict:
    return {
        "event": "info",
        "message": "exit",
        "symbol": symbol,
        "pnl_pct": pnl,
        "ts": ts,
        "reason": "take_profit",
    }


def test_stays_explore_when_too_few(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("LEARN_DROP_WEAK_SYMBOLS", raising=False)
    monkeypatch.delenv("NOTIFY_WEBHOOK_URL", raising=False)
    path = tmp_path / "training_phase.json"
    rows = [_exit("EURUSD", 0.001, "2026-12-17T10:00:00+00:00")]
    out = evaluate_and_maybe_promote(
        journal_rows=rows,
        mode="paper",
        path=path,
        now=datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    assert out["phase"] == PHASE_EXPLORE
    assert out["promoted"] is False
    assert drop_weak_symbols_enabled(path) is False


def test_promotes_to_prune_on_ok_demo(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("LEARN_DROP_WEAK_SYMBOLS", raising=False)
    monkeypatch.delenv("NOTIFY_WEBHOOK_URL", raising=False)
    path = tmp_path / "training_phase.json"
    # 30 winning exits → ok_demo
    rows = [
        _exit("EURUSD", 0.001, f"2026-12-16T{10 + (i // 6):02d}:{(i % 6) * 10:02d}:00+00:00")
        for i in range(30)
    ]
    out = evaluate_and_maybe_promote(
        journal_rows=rows,
        mode="paper",
        path=path,
        now=datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    assert out["promoted"] is True
    assert out["phase"] == PHASE_PRUNE
    assert out["verdict_code"] == "ok_demo"
    assert "Demo trained" in (out["announcement"] or "")
    assert drop_weak_symbols_enabled(path) is True
    # Second call does not re-promote
    out2 = evaluate_and_maybe_promote(
        journal_rows=rows,
        mode="paper",
        path=path,
        now=datetime(2026, 12, 17, 13, 0, tzinfo=timezone.utc),
    )
    assert out2["promoted"] is False
    assert out2["phase"] == PHASE_PRUNE
    assert read_state(path)["phase"] == PHASE_PRUNE


def test_env_one_forces_prune(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LEARN_DROP_WEAK_SYMBOLS", "1")
    monkeypatch.delenv("NOTIFY_WEBHOOK_URL", raising=False)
    path = tmp_path / "training_phase.json"
    out = evaluate_and_maybe_promote(
        journal_rows=[],
        mode="paper",
        path=path,
        now=datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    assert out["phase"] == PHASE_PRUNE
    assert drop_weak_symbols_enabled(path) is True


def test_env_zero_still_allows_promote(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LEARN_DROP_WEAK_SYMBOLS", "0")
    monkeypatch.delenv("NOTIFY_WEBHOOK_URL", raising=False)
    path = tmp_path / "training_phase.json"
    rows = [
        _exit("EURUSD", 0.001, f"2026-12-16T{10 + (i // 6):02d}:{(i % 6) * 10:02d}:00+00:00")
        for i in range(30)
    ]
    out = evaluate_and_maybe_promote(
        journal_rows=rows,
        mode="paper",
        path=path,
        now=datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    assert out["promoted"] is True
    assert out["phase"] == PHASE_PRUNE


def test_promotes_to_prune_on_sample_even_if_weak(tmp_path: Path, monkeypatch):
    """≥30 losing exits → prune so miner can drop weak CFDs (not stuck waiting for ok_demo)."""
    monkeypatch.delenv("LEARN_DROP_WEAK_SYMBOLS", raising=False)
    monkeypatch.delenv("NOTIFY_WEBHOOK_URL", raising=False)
    path = tmp_path / "training_phase.json"
    rows = [
        _exit("US500", -0.001, f"2026-12-16T{10 + (i // 6):02d}:{(i % 6) * 10:02d}:00+00:00")
        for i in range(30)
    ]
    out = evaluate_and_maybe_promote(
        journal_rows=rows,
        mode="paper",
        path=path,
        now=datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    assert out["promoted"] is True
    assert out["phase"] == PHASE_PRUNE
    assert out["verdict_code"] == "weak"
    assert "Enough Demo sample" in (out["announcement"] or "")
    assert drop_weak_symbols_enabled(path) is True
