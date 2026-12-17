"""Paper-only proposal apply with backup, cooldown, and learning log."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from src.learning.proposal_filter import deep_merge, filter_proposal


def _drop_weak_symbols_enabled() -> bool:
    return os.environ.get("LEARN_DROP_WEAK_SYMBOLS", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_COOLDOWN_MIN = 60
LEARNING_LOG = ROOT / "data" / "omega" / "learning.jsonl"
COOLDOWN_PATH = ROOT / "data" / "omega" / "learn_cooldown.json"


class ApplyBlocked(Exception):
    """Raised when paper gate / cooldown / empty patch blocks apply."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def read_cooldown(path: Path | None = None) -> dict[str, Any]:
    path = path or COOLDOWN_PATH
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def cooldown_remaining_seconds(
    path: Path | None = None,
    *,
    cooldown_min: int = DEFAULT_COOLDOWN_MIN,
) -> int:
    data = read_cooldown(path or COOLDOWN_PATH)
    raw = data.get("until")
    if not raw:
        return 0
    try:
        until = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if until.tzinfo is None:
            until = until.replace(tzinfo=timezone.utc)
    except ValueError:
        return 0
    rem = int((until - _utc_now()).total_seconds())
    return max(0, rem)


def write_cooldown(
    path: Path | None = None,
    *,
    cooldown_min: int = DEFAULT_COOLDOWN_MIN,
) -> datetime:
    path = path or COOLDOWN_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    until = _utc_now() + timedelta(minutes=cooldown_min)
    path.write_text(
        json.dumps({"until": until.isoformat(), "cooldown_min": cooldown_min}, indent=2),
        encoding="utf-8",
    )
    return until


def append_learning_log(entry: dict[str, Any], path: Path | None = None) -> None:
    path = path or LEARNING_LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"ts": _utc_now().isoformat(), **entry}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, default=str) + "\n")


def read_learning_log(limit: int = 5, path: Path | None = None) -> list[dict[str, Any]]:
    path = path or LEARNING_LOG
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return list(reversed(rows[-limit:]))


def load_config_raw(config_path: Path) -> dict[str, Any]:
    with config_path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _values_equal(a: Any, b: Any) -> bool:
    """Equality for knob compare: floats within 1e-9, nested dicts/lists recursive."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= 1e-9
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            return False
        return all(_values_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return False
        return all(_values_equal(x, y) for x, y in zip(a, b))
    return a == b


def patch_is_noop(raw: dict[str, Any], filtered: dict[str, Any]) -> bool:
    """True when every filtered leaf already matches the current config."""
    for key, val in filtered.items():
        if isinstance(val, dict):
            base = raw.get(key)
            if not isinstance(base, dict):
                return False
            for sub_k, sub_v in val.items():
                if sub_k not in base or not _values_equal(base[sub_k], sub_v):
                    return False
        else:
            if key not in raw or not _values_equal(raw[key], val):
                return False
    return True


def apply_patch_safe(
    patch: dict[str, Any],
    *,
    config_path: Path,
    evidence: dict[str, Any] | None = None,
    dry_run: bool = False,
    cooldown_min: int = DEFAULT_COOLDOWN_MIN,
    skip_cooldown: bool = False,
    source: str = "learn",
) -> dict[str, Any]:
    """Filter patch, refuse live, honor cooldown, write .bak + merge."""
    config_path = Path(config_path)
    if not config_path.is_absolute():
        config_path = ROOT / config_path
    if not config_path.exists():
        raise FileNotFoundError(f"Missing config: {config_path}")

    filtered = filter_proposal(patch)
    if not filtered:
        raise ApplyBlocked("Empty patch after filter")

    raw = load_config_raw(config_path)
    mode = str(raw.get("mode") or "paper").lower()
    if mode != "paper":
        raise ApplyBlocked(f"Auto-learn refused: mode={mode} (paper only)")

    # Symbols drops must stay on Pepperstone CFD registry and keep ≥2 names
    if "symbols" in filtered:
        from src.cfd_universe import filter_cfd_symbols

        assets = raw.get("assets_path") or "config/assets.pepperstone.yaml"
        ok, bad = filter_cfd_symbols(list(filtered["symbols"]), assets)
        if bad:
            raise ApplyBlocked("Unknown CFD symbols in patch: " + ", ".join(bad))
        if len(ok) < 2:
            raise ApplyBlocked("Symbol patch must keep at least 2 CFDs")
        current_syms = {str(s).upper() for s in (raw.get("symbols") or [])}
        # Full-universe training: never shrink the list via learn/Omega
        if not _drop_weak_symbols_enabled() and current_syms and set(ok) < current_syms:
            filtered.pop("symbols", None)
            if not filtered:
                raise ApplyBlocked("Symbol shrink blocked during full-universe training")
        else:
            filtered["symbols"] = ok

    before_knobs = {
        "scoring": {"threshold": (raw.get("scoring") or {}).get("threshold")},
        "risk": {"notional_pct": (raw.get("risk") or {}).get("notional_pct")},
        "exits": {"take_profit_pct": (raw.get("exits") or {}).get("take_profit_pct")},
        "symbols": list(raw.get("symbols") or []),
        "mode": raw.get("mode"),
    }

    # Clamped patch that matches current YAML: log and skip write/cooldown/holdout
    if patch_is_noop(raw, filtered):
        result = {
            "ok": True,
            "dry_run": dry_run,
            "path": str(config_path),
            "patch": filtered,
            "evidence": evidence or {},
            "source": source,
            "restart_required": False,
            "applied": False,
            "reason": "noop",
            "before": before_knobs,
            "after": before_knobs,
        }
        append_learning_log(result)
        return result

    rem = 0 if skip_cooldown else cooldown_remaining_seconds(cooldown_min=cooldown_min)
    if rem > 0:
        raise ApplyBlocked(f"Auto-learn cooldown active ({rem}s remaining)")

    merged = deep_merge(raw, filtered)
    result = {
        "ok": True,
        "dry_run": dry_run,
        "path": str(config_path),
        "patch": filtered,
        "evidence": evidence or {},
        "source": source,
        "restart_required": not dry_run,
    }

    if dry_run:
        append_learning_log({**result, "applied": False})
        return result

    bak = config_path.with_suffix(config_path.suffix + ".bak")
    bak.write_text(config_path.read_text(encoding="utf-8"), encoding="utf-8")
    with config_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(merged, f, sort_keys=False, default_flow_style=False)
    try:
        from src.runtime_config import mirror_config_write

        mirror = mirror_config_write(config_path)
        if mirror:
            result["runtime_mirror"] = str(mirror)
    except Exception:
        pass
    after_knobs = {
        "scoring": {"threshold": (merged.get("scoring") or {}).get("threshold")},
        "risk": {"notional_pct": (merged.get("risk") or {}).get("notional_pct")},
        "exits": {"take_profit_pct": (merged.get("exits") or {}).get("take_profit_pct")},
        "symbols": list(merged.get("symbols") or []),
        "mode": merged.get("mode"),
    }
    until = write_cooldown(cooldown_min=cooldown_min)
    result["backup"] = str(bak)
    result["cooldown_until"] = until.isoformat()
    result["applied"] = True
    result["before"] = before_knobs
    result["after"] = after_knobs
    append_learning_log(result)
    return result


def apply_proposal_file(
    proposal_path: Path,
    *,
    config_path: Path,
    dry_run: bool = False,
    cooldown_min: int = DEFAULT_COOLDOWN_MIN,
    skip_cooldown: bool = False,
    source: str = "omega_proposal",
) -> dict[str, Any]:
    proposal_path = Path(proposal_path)
    if not proposal_path.is_absolute():
        proposal_path = ROOT / proposal_path
    if not proposal_path.exists():
        raise FileNotFoundError(f"Missing proposal: {proposal_path}")
    with proposal_path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    if not isinstance(raw, dict):
        raise ApplyBlocked("Proposal is not a YAML object")
    return apply_patch_safe(
        raw,
        config_path=config_path,
        evidence={"proposal": str(proposal_path)},
        dry_run=dry_run,
        cooldown_min=cooldown_min,
        skip_cooldown=skip_cooldown,
        source=source,
    )
