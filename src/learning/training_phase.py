"""Demo training phases: explore full CFD universe, then prune once sample is large enough."""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
STATE_PATH = ROOT / "data" / "omega" / "training_phase.json"
logger = logging.getLogger(__name__)

PHASE_EXPLORE = "explore"
PHASE_PRUNE = "prune"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _env_force_drop() -> bool | None:
    """Only LEARN_DROP_WEAK_SYMBOLS=1 forces prune. 0/unset → phase file (explore until ok_demo)."""
    raw = os.environ.get("LEARN_DROP_WEAK_SYMBOLS")
    if raw is None or str(raw).strip() == "":
        return None
    val = str(raw).strip().lower()
    if val in ("1", "true", "yes", "on"):
        return True
    # "0"/false/off: do not force; let explore→prune promotion run
    return None


def default_state() -> dict[str, Any]:
    return {
        "phase": PHASE_EXPLORE,
        "trained_at": None,
        "notified_at": None,
        "announcement": None,
        "verdict_code": None,
        "dropped_after_train": False,
    }


def read_state(path: Path | None = None) -> dict[str, Any]:
    path = path or STATE_PATH
    if not path.exists():
        return default_state()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_state()
    out = default_state()
    if isinstance(data, dict):
        out.update(data)
    if out.get("phase") not in (PHASE_EXPLORE, PHASE_PRUNE):
        out["phase"] = PHASE_EXPLORE
    return out


def write_state(state: dict[str, Any], path: Path | None = None) -> None:
    path = path or STATE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")


def drop_weak_symbols_enabled(path: Path | None = None) -> bool:
    forced = _env_force_drop()
    if forced is not None:
        return forced
    return read_state(path).get("phase") == PHASE_PRUNE


def _post_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    url = (os.environ.get("NOTIFY_WEBHOOK_URL") or "").strip()
    if not url:
        return {"sent": False, "reason": "no_webhook"}
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "smcdesk-training"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return {"sent": True, "status": getattr(resp, "status", None)}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("training notify webhook failed: %s", exc)
        return {"sent": False, "reason": str(exc)}


def evaluate_and_maybe_promote(
    *,
    journal_rows: list[dict[str, Any]],
    mode: str = "paper",
    tz: str = "Europe/Bucharest",
    path: Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    Flip explore → prune once Demo has enough 7d exits (≥ MIN_EXITS_OK), even if weak.
    ok_demo still means Live-ready; prune only means we may drop losing CFDs.
    """
    from src.pnl import MIN_EXITS_OK, build_pnl_snapshot

    path = path or STATE_PATH
    now = now or _utc_now()
    state = read_state(path)
    forced = _env_force_drop()

    snap = build_pnl_snapshot(journal_rows, tz=tz, now=now, mode=mode)
    verdict = snap.get("verdict") or {}
    code = str(verdict.get("code") or "")
    state["verdict_code"] = code
    d7_exits = int((snap.get("d7") or {}).get("exits") or 0)

    promoted = False
    webhook: dict[str, Any] = {"sent": False, "reason": "not_due"}

    if forced is True and state.get("phase") != PHASE_PRUNE:
        state["phase"] = PHASE_PRUNE
        state["announcement"] = (
            state.get("announcement") or "Prune forced by LEARN_DROP_WEAK_SYMBOLS=1"
        )

    paper = (mode or "paper").lower() == "paper"
    enough_sample = d7_exits >= MIN_EXITS_OK
    if (
        forced is None
        and paper
        and enough_sample
        and state.get("phase") != PHASE_PRUNE
    ):
        state["phase"] = PHASE_PRUNE
        state["trained_at"] = now.isoformat()
        state["dropped_after_train"] = True
        if code == "ok_demo":
            msg = (
                "Demo trained (ok_demo): ≥30 exits, +avg PnL, winrate ≥50%, 48h not negative. "
                "Starting to drop unprofitable CFDs. Live stays manual."
            )
            event = "demo_trained"
        else:
            msg = (
                f"Enough Demo sample ({d7_exits} exits / 7d ≥ {MIN_EXITS_OK}). "
                "Starting to drop unprofitable CFDs. Live still needs ok_demo."
            )
            event = "demo_prune_sample"
        state["announcement"] = msg
        state["notified_at"] = now.isoformat()
        promoted = True
        webhook = _post_webhook(
            {
                "event": event,
                "phase": PHASE_PRUNE,
                "message": msg,
                "verdict": verdict,
                "d7": snap.get("d7"),
                "by_symbol": snap.get("by_symbol"),
                "ts": now.isoformat(),
            }
        )
        logger.info("training phase → prune: %s", msg)

    write_state(state, path)
    return {
        "phase": state.get("phase"),
        "drop_weak_symbols": drop_weak_symbols_enabled(path),
        "trained_at": state.get("trained_at"),
        "notified_at": state.get("notified_at"),
        "announcement": state.get("announcement"),
        "verdict_code": code,
        "verdict": verdict,
        "promoted": promoted,
        "webhook": webhook,
        "env_override": forced,
    }


def get_status(path: Path | None = None) -> dict[str, Any]:
    state = read_state(path)
    forced = _env_force_drop()
    return {
        "phase": state.get("phase"),
        "drop_weak_symbols": drop_weak_symbols_enabled(path),
        "trained_at": state.get("trained_at"),
        "notified_at": state.get("notified_at"),
        "announcement": state.get("announcement"),
        "verdict_code": state.get("verdict_code"),
        "env_override": forced,
    }
