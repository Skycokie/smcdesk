"""Demo-only background loop: learn from journal, Omega coach, restart runner."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = ROOT / "data" / "omega" / "autopilot.json"
DEFAULT_LEARN_MIN = 360  # 6h — slower than day-noise
DEFAULT_OMEGA_MIN = 360
HOLDOUT_CYCLES = 2

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_thread: threading.Thread | None = None
_state: dict[str, Any] = {
    "enabled": True,
    "reason": "starting",
    "last_learn_at": None,
    "last_omega_at": None,
    "last_cycle": None,
    "next_at": None,
    "started_at": None,
    "holdout_remaining": 0,
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts
    except ValueError:
        return None


def enabled() -> bool:
    return os.environ.get("AUTO_LEARN", "1").strip() not in ("0", "false", "off", "no")


def learn_every_min() -> int:
    return max(15, int(os.environ.get("AUTO_LEARN_MINUTES", str(DEFAULT_LEARN_MIN))))


def omega_every_min() -> int:
    env = os.environ.get("OMEGA_WATCH_MINUTES")
    if env:
        return max(15, int(env))
    try:
        cfg = json.loads((ROOT / "omega" / "omega.json").read_text(encoding="utf-8"))
        return max(15, int(cfg.get("watchMinutes") or DEFAULT_OMEGA_MIN))
    except (OSError, ValueError, json.JSONDecodeError, TypeError):
        return DEFAULT_OMEGA_MIN


def first_delay_min() -> int:
    return max(1, int(os.environ.get("AUTO_LEARN_FIRST_DELAY_MIN", "5")))


def _persist() -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(_state, indent=2, default=str), encoding="utf-8")


def get_status() -> dict[str, Any]:
    from src.learning.training_phase import get_status as training_status

    with _lock:
        out = dict(_state)
    out["enabled"] = enabled() and out.get("enabled", True)
    out["learn_every_min"] = learn_every_min()
    out["omega_every_min"] = omega_every_min()
    out["openai_key_set"] = bool(os.environ.get("OPENAI_API_KEY"))
    out["holdout_cycles"] = HOLDOUT_CYCLES
    out["training"] = training_status()
    return out


def decide_tick(
    *,
    enabled_flag: bool,
    mode: str,
    job_running: bool,
    now: datetime,
    started_at: datetime,
    first_delay: timedelta,
    last_learn: datetime | None,
    last_omega: datetime | None,
    learn_every: timedelta,
    omega_every: timedelta,
    openai: bool,
    holdout_remaining: int = 0,
) -> dict[str, Any]:
    """Pure scheduler: which jobs this tick should start."""
    if not enabled_flag:
        return {"actions": [], "reason": "disabled", "apply": False}
    if (mode or "paper").lower() == "live":
        return {"actions": [], "reason": "live", "apply": False}
    if job_running:
        return {"actions": [], "reason": "job_busy", "apply": False}
    if now < started_at + first_delay:
        return {"actions": [], "reason": "first_delay", "apply": False}

    learn_due = last_learn is None or (now - last_learn) >= learn_every
    omega_due = bool(openai) and (last_omega is None or (now - last_omega) >= omega_every)
    apply = holdout_remaining <= 0
    actions: list[str] = []
    if learn_due:
        actions.append("learn")
    # During holdout, skip Omega so it cannot auto-apply a proposal
    if omega_due and apply:
        actions.append("omega")
    if not actions:
        reason = "holdout" if holdout_remaining > 0 else "waiting"
        return {
            "actions": [],
            "reason": reason,
            "apply": apply,
            "holdout_remaining": holdout_remaining,
        }
    reason = "holdout" if holdout_remaining > 0 else "due"
    return {
        "actions": actions,
        "reason": reason,
        "apply": apply,
        "holdout_remaining": holdout_remaining,
    }


def _config_mode() -> str:
    from src.config import load_config
    from src.runtime_config import resolve_config_path

    path = resolve_config_path(os.environ.get("SMC_CONFIG") or "config.pepperstone.yaml")
    return (load_config(path).mode or "paper").lower()


def _wait_job() -> dict[str, Any]:
    from src import jobs as jobs_mod

    return jobs_mod.wait_until_idle(timeout_sec=620.0)


def _maybe_restart(applied: bool) -> bool:
    if not applied:
        return False
    from src import jobs as jobs_mod
    import src.app as app_mod

    jobs_mod.wait_until_idle(timeout_sec=30.0)
    jobs_mod.restart_runner()
    jobs_mod.wait_until_idle(timeout_sec=60.0)
    app_mod.RESTART_REQUIRED = False
    return True


def _training_tick() -> dict[str, Any]:
    """Promote explore → prune when sample is large enough; surface announcement."""
    from src.config import load_config
    from src.learning.training_phase import evaluate_and_maybe_promote
    from src.omega_tools import _read_journal
    from src.runtime_config import resolve_config_path

    cfg_path = resolve_config_path(os.environ.get("SMC_CONFIG") or "config.pepperstone.yaml")
    cfg = load_config(cfg_path)
    journal = ROOT / cfg.journal.path
    rows = _read_journal(journal) if journal.exists() else []
    return evaluate_and_maybe_promote(
        journal_rows=rows,
        mode=cfg.mode or "paper",
        tz=cfg.session.timezone or "Europe/Bucharest",
    )


def losing_verdict(code: str | None) -> bool:
    """too_few / weak → keep applying miner fixes; do not freeze on holdout."""
    return str(code or "").lower() in ("too_few", "weak")


def run_cycle(*, now: datetime | None = None) -> dict[str, Any]:
    from src import jobs as jobs_mod
    from src.learning.apply_safe import cooldown_remaining_seconds

    now = now or _utc_now()
    with _lock:
        started = _parse_iso(_state.get("started_at")) or now
        last_learn = _parse_iso(_state.get("last_learn_at"))
        last_omega = _parse_iso(_state.get("last_omega_at"))
        holdout_remaining = int(_state.get("holdout_remaining") or 0)

    training = _training_tick()
    verdict_code = str(training.get("verdict_code") or "")
    losing = losing_verdict(verdict_code)
    # While Demo is weak, clear holdout so miner can apply (not dry-run)
    if losing and holdout_remaining > 0:
        holdout_remaining = 0
        with _lock:
            _state["holdout_remaining"] = 0

    jobs = jobs_mod.get_status()
    decision = decide_tick(
        enabled_flag=enabled(),
        mode=_config_mode(),
        job_running=jobs.get("state") == "running",
        now=now,
        started_at=started,
        first_delay=timedelta(minutes=first_delay_min()),
        last_learn=last_learn,
        last_omega=last_omega,
        learn_every=timedelta(minutes=learn_every_min()),
        omega_every=timedelta(minutes=omega_every_min()),
        openai=bool(os.environ.get("OPENAI_API_KEY")),
        holdout_remaining=holdout_remaining,
    )
    cycle: dict[str, Any] = {
        "ts": now.isoformat(),
        "decision": decision,
        "learn": None,
        "omega": None,
        "restarted": False,
        "holdout_remaining": holdout_remaining,
        "training": training,
        "losing": losing,
    }
    actions = list(decision.get("actions") or [])
    apply = bool(decision.get("apply", True)) or losing
    # Omega tends to widen knobs while losing — miner-only until ok_demo
    if losing and "omega" in actions:
        actions.remove("omega")
        cycle["omega"] = {"skipped": "losing_verdict"}
    if not actions:
        with _lock:
            _state["reason"] = str(decision.get("reason") or "idle")
            _state["training"] = training
            _state["last_cycle"] = cycle
            _state["next_at"] = (
                now + timedelta(minutes=min(learn_every_min(), omega_every_min()))
            ).isoformat()
            _persist()
        return cycle

    applied = False
    if "learn" in actions:
        apply_learn = True if losing else apply
        started_learn = jobs_mod.run_learn(
            apply=apply_learn,
            hours=48.0 if not apply_learn else 24.0,
            dry_run=not apply_learn,
        )
        if started_learn.get("started") or started_learn.get("ok"):
            _wait_job()
        applied = apply_learn and jobs_mod.last_job_applied()
        cycle["learn"] = {
            "started": True,
            "applied": applied,
            "dry_run": not apply_learn,
            "forced_while_losing": losing,
        }
        with _lock:
            _state["last_learn_at"] = now.isoformat()
            if holdout_remaining > 0 and not losing:
                holdout_remaining = max(0, holdout_remaining - 1)
                _state["holdout_remaining"] = holdout_remaining
                cycle["holdout_remaining"] = holdout_remaining
        if applied:
            # Holdout only protects a healthy (ok_demo) strategy
            if verdict_code == "ok_demo" and not losing:
                with _lock:
                    _state["holdout_remaining"] = HOLDOUT_CYCLES
                    holdout_remaining = HOLDOUT_CYCLES
                cycle["holdout_remaining"] = HOLDOUT_CYCLES
            else:
                with _lock:
                    _state["holdout_remaining"] = 0
                    holdout_remaining = 0
                cycle["holdout_remaining"] = 0
            cycle["restarted"] = _maybe_restart(True)
            if "omega" in actions:
                actions.remove("omega")
                cycle["omega"] = {"skipped": "learn_applied"}

    if "omega" in actions:
        if not apply:
            cycle["omega"] = {"skipped": "holdout"}
        elif cooldown_remaining_seconds() > 0:
            cycle["omega"] = {"skipped": "cooldown"}
        else:
            started_omega = jobs_mod.run_omega()
            if started_omega.get("error") and not started_omega.get("started"):
                cycle["omega"] = {"error": started_omega.get("error")}
            else:
                _wait_job()
                omega_applied = jobs_mod.last_job_applied()
                cycle["omega"] = {"started": True, "applied": omega_applied}
                if omega_applied:
                    # Omega apply holdout only when Demo is already healthy
                    if verdict_code == "ok_demo":
                        with _lock:
                            _state["holdout_remaining"] = HOLDOUT_CYCLES
                            holdout_remaining = HOLDOUT_CYCLES
                        cycle["holdout_remaining"] = HOLDOUT_CYCLES
                    cycle["restarted"] = _maybe_restart(True) or cycle["restarted"]
            with _lock:
                _state["last_omega_at"] = now.isoformat()

    with _lock:
        _state["reason"] = "ran"
        _state["training"] = training
        _state["last_cycle"] = cycle
        _state["holdout_remaining"] = holdout_remaining
        _state["next_at"] = (now + timedelta(minutes=learn_every_min())).isoformat()
        _persist()
    logger.info("autopilot cycle: %s", json.dumps(cycle, default=str))
    return cycle


def _loop() -> None:
    while True:
        try:
            run_cycle()
        except Exception:
            logger.exception("autopilot cycle failed")
            with _lock:
                _state["reason"] = "error"
                _persist()
        time.sleep(60)


def start_autopilot() -> None:
    global _thread
    if not enabled():
        with _lock:
            _state["enabled"] = False
            _state["reason"] = "disabled"
            _persist()
        logger.info("Autopilot off (AUTO_LEARN=0)")
        return
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        _state["enabled"] = True
        _state["reason"] = "first_delay"
        _state["started_at"] = _utc_now().isoformat()
        _state["next_at"] = (_utc_now() + timedelta(minutes=first_delay_min())).isoformat()
        if "holdout_remaining" not in _state:
            _state["holdout_remaining"] = 0
        _persist()
        _thread = threading.Thread(target=_loop, daemon=True, name="omega-autopilot")
        _thread.start()
    logger.info(
        "Autopilot on: first cycle in %sm, then learn every %sm, Omega every %sm "
        "(Demo only; %s-cycle holdout after apply)",
        first_delay_min(),
        learn_every_min(),
        omega_every_min(),
        HOLDOUT_CYCLES,
    )
