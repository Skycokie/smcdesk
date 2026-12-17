"""Whitelist filter for Omega / learner proposals (shared)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

ALLOWED_TOP = frozenset({"scoring", "risk", "session", "exits", "symbols"})
ALLOWED_SCORING = frozenset({"threshold", "weights"})
ALLOWED_WEIGHTS = frozenset(
    {
        "bias_aligned",
        "liquidity_sweep",
        "fvg_or_ifvg",
        "ote_overlap",
        "ob_or_breaker",
        "cisd_confirm",
        "killzone",
        "rr_ge_2",
        "flow_aligned",
    }
)
ALLOWED_RISK = frozenset(
    {
        "notional_pct",
        "per_trade_pct",
        "max_trades_per_day",
        "daily_halt_pct",
        "max_open_positions",
        "max_spread_bps",
    }
)
ALLOWED_EXITS = frozenset({"take_profit_pct", "mode"})
ALLOWED_SESSION = frozenset({"killzones"})


def _is_hhmm(value: Any) -> bool:
    text = str(value or "").strip()
    if len(text) < 4 or ":" not in text:
        return False
    left, right = text.split(":", 1)
    return left.isdigit() and right.isdigit()


def sanitize_killzones(raw: Any) -> list[list[str]] | None:
    """Accept only [[HH:MM, HH:MM], ...]. Reject names like 'London'."""
    if not isinstance(raw, list) or not raw:
        return None
    cleaned: list[list[str]] = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            return None
        start, end = str(item[0]).strip(), str(item[1]).strip()
        if not (_is_hhmm(start) and _is_hhmm(end)):
            return None
        cleaned.append([start, end])
    return cleaned or None


def filter_proposal(raw: dict[str, Any] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in (raw or {}).items():
        if key not in ALLOWED_TOP:
            continue
        if key == "symbols" and isinstance(val, list):
            cleaned = [str(s).strip().upper().replace("/", "") for s in val if str(s).strip()]
            # Deduplicate, preserve order
            seen: set[str] = set()
            symbols: list[str] = []
            for s in cleaned:
                if s not in seen:
                    seen.add(s)
                    symbols.append(s)
            if len(symbols) >= 2:
                out["symbols"] = symbols
            continue
        if key == "scoring" and isinstance(val, dict):
            scoring: dict[str, Any] = {}
            if "threshold" in val and "threshold" in ALLOWED_SCORING:
                scoring["threshold"] = int(val["threshold"])
            if "weights" in val and isinstance(val["weights"], dict):
                weights = {
                    k: int(v)
                    for k, v in val["weights"].items()
                    if k in ALLOWED_WEIGHTS
                }
                if weights:
                    scoring["weights"] = weights
            if scoring:
                out["scoring"] = scoring
        elif key == "risk" and isinstance(val, dict):
            risk = {k: val[k] for k in ALLOWED_RISK if k in val}
            if risk:
                out["risk"] = risk
        elif key == "exits" and isinstance(val, dict):
            exits: dict[str, Any] = {}
            if "take_profit_pct" in val:
                exits["take_profit_pct"] = float(val["take_profit_pct"])
            if "mode" in val and val["mode"] in ("scalp", "bracket"):
                exits["mode"] = val["mode"]
            if exits:
                out["exits"] = exits
        elif key == "session" and isinstance(val, dict):
            session: dict[str, Any] = {}
            if "killzones" in val:
                kz = sanitize_killzones(val["killzones"])
                if kz is not None:
                    session["killzones"] = kz
            if session:
                out["session"] = session
    return out


def deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = deepcopy(v)
    return result
