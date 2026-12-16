"""Runtime config overlay + mode-aware Pepperstone account ids."""

from __future__ import annotations

from pathlib import Path

import yaml

from src.broker_pepperstone import PepperstoneBroker
from src.config import AppConfig, load_config
from src.learning.apply_safe import ApplyBlocked, apply_patch_safe
from src.runtime_config import resolve_config_path


class _FakeTransport:
    def send(self, message):
        return type("R", (), {})()


def test_resolve_prefers_overlay(tmp_path: Path, monkeypatch):
    import src.runtime_config as rc

    runtime = tmp_path / "runtime"
    monkeypatch.setattr(rc, "RUNTIME_DIR", runtime)
    monkeypatch.setattr(rc, "ROOT", tmp_path)
    base = tmp_path / "config.pepperstone.yaml"
    base.write_text("mode: paper\n", encoding="utf-8")
    overlay = runtime / "config.pepperstone.yaml"
    runtime.mkdir(parents=True)
    overlay.write_text("mode: live\n", encoding="utf-8")
    resolved = rc.resolve_config_path("config.pepperstone.yaml")
    assert resolved == overlay
    assert "live" in resolved.read_text(encoding="utf-8")


def test_resolve_tmp_path_not_redirected(tmp_path: Path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("mode: paper\n", encoding="utf-8")
    assert resolve_config_path(cfg) == cfg


def test_mirror_writes_runtime(tmp_path: Path, monkeypatch):
    import src.runtime_config as rc

    monkeypatch.setattr(rc, "ROOT", tmp_path)
    monkeypatch.setattr(rc, "RUNTIME_DIR", tmp_path / "data" / "runtime")
    src = tmp_path / "config.pepperstone.yaml"
    src.write_text("mode: paper\nscoring:\n  threshold: 9\n", encoding="utf-8")
    dest = rc.mirror_config_write(src)
    assert dest is not None
    assert dest.exists()
    assert "threshold: 9" in dest.read_text(encoding="utf-8")


def test_demo_account_preferred_over_legacy_env(monkeypatch):
    monkeypatch.delenv("CTRADER_LIVE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CTRADER_DEMO_ACCOUNT_ID", raising=False)
    monkeypatch.setenv("CTRADER_ACCOUNT_ID", "11111")
    cfg = AppConfig(
        mode="paper",
        venue="pepperstone",
        broker={
            "demo_ctid_account_id": 49919437,
            "live_ctid_account_id": 49943929,
        },
    )
    broker = PepperstoneBroker(cfg, transport=_FakeTransport())
    assert broker._resolve_account_id(required=True) == 49919437


def test_live_account_mode_aware(monkeypatch):
    monkeypatch.setenv("ALLOW_LIVE", "1")
    monkeypatch.delenv("CTRADER_LIVE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CTRADER_DEMO_ACCOUNT_ID", raising=False)
    monkeypatch.setenv("CTRADER_ACCOUNT_ID", "11111")
    cfg = AppConfig(
        mode="live",
        venue="pepperstone",
        broker={
            "demo_ctid_account_id": 49919437,
            "live_ctid_account_id": 49943929,
        },
    )
    broker = PepperstoneBroker(cfg, transport=_FakeTransport())
    assert broker._resolve_account_id(required=True) == 49943929


def test_env_override_demo(monkeypatch):
    monkeypatch.setenv("CTRADER_DEMO_ACCOUNT_ID", "77777")
    cfg = AppConfig(
        mode="paper",
        venue="pepperstone",
        broker={"demo_ctid_account_id": 49919437, "live_ctid_account_id": 49943929},
    )
    broker = PepperstoneBroker(cfg, transport=_FakeTransport())
    assert broker._resolve_account_id(required=True) == 77777


def test_apply_safe_refuses_live(tmp_path: Path):
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        "mode: live\nscoring:\n  threshold: 8\nrisk:\n  notional_pct: 0.02\nexits:\n  take_profit_pct: 0.0025\n",
        encoding="utf-8",
    )
    try:
        apply_patch_safe({"scoring": {"threshold": 9}}, config_path=cfg, skip_cooldown=True)
        assert False, "expected ApplyBlocked"
    except ApplyBlocked as exc:
        assert "paper only" in str(exc)


def test_apply_safe_writes_before_after(tmp_path: Path, monkeypatch):
    import src.learning.apply_safe as safe

    monkeypatch.setattr(safe, "LEARNING_LOG", tmp_path / "learning.jsonl")
    monkeypatch.setattr(safe, "COOLDOWN_PATH", tmp_path / "cooldown.json")
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        "mode: paper\nscoring:\n  threshold: 8\nrisk:\n  notional_pct: 0.02\nexits:\n  take_profit_pct: 0.0025\n",
        encoding="utf-8",
    )
    result = apply_patch_safe(
        {"scoring": {"threshold": 9}},
        config_path=cfg,
        skip_cooldown=True,
        source="test",
    )
    assert result["applied"] is True
    assert result["before"]["scoring"]["threshold"] == 8
    assert result["after"]["scoring"]["threshold"] == 9
    reloaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert reloaded["scoring"]["threshold"] == 9


def test_pepperstone_config_has_dual_accounts():
    cfg = load_config("config.pepperstone.yaml")
    assert cfg.broker.demo_ctid_account_id == 49919437
    assert cfg.broker.live_ctid_account_id == 49943929
    assert cfg.broker.demo_platform_login == 5387960
    assert cfg.broker.live_platform_login == 2089355


def test_platform_meta_hint():
    from src.app import _platform_meta

    cfg = load_config("config.pepperstone.yaml")
    meta = _platform_meta(cfg)
    assert meta["display_mode"] == "demo"
    assert meta["platform_login"] == 5387960
    assert "5387960" in meta["platform_hint"]
    assert meta["platform_url"] == "https://app.ctrader.com"


def test_jobs_status_idle():
    from src import jobs

    st = jobs.get_status()
    assert "state" in st
    assert "allow_live" in st
