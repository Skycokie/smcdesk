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

# Scalp-safe bounds. Values >1 for *_pct look like "2%" written as 2.
KNOB_DEFAULTS = {
    "threshold": 8,
    "notional_pct": 0.02,
    "per_trade_pct": 0.0025,
    "daily_halt_pct": 0.02,
    "max_trades_per_day": 0,  # 0 = unlimited (Demo training default)
    "max_open_positions": 1,
    "max_spread_bps": 12.0,
    "take_profit_pct": 0.0025,
}


def _as_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def clamp_pct(value: Any, *, lo: float, hi: float, default: float) -> float:
    """Fraction 0–1. If Omega writes 2 or 1.5, treat as percent /100 then clamp."""
    num = _as_number(value)
    if num is None or num < 0:
        return default
    if num > 1.0:
        num = num / 100.0
    return round(max(lo, min(hi, num)), 6)


def clamp_int(value: Any, *, lo: int, hi: int, default: int) -> int:
    num = _as_number(value)
    if num is None:
        return default
    return max(lo, min(hi, int(round(num))))


def clamp_risk(risk: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "notional_pct" in risk:
        out["notional_pct"] = clamp_pct(
            risk["notional_pct"], lo=0.005, hi=0.05, default=KNOB_DEFAULTS["notional_pct"]
        )
    if "per_trade_pct" in risk:
        out["per_trade_pct"] = clamp_pct(
            risk["per_trade_pct"], lo=0.0005, hi=0.01, default=KNOB_DEFAULTS["per_trade_pct"]
        )
    if "daily_halt_pct" in risk:
        out["daily_halt_pct"] = clamp_pct(
            risk["daily_halt_pct"], lo=0.005, hi=0.05, default=KNOB_DEFAULTS["daily_halt_pct"]
        )
    if "max_trades_per_day" in risk:
        # 0 = unlimited; allow up to 200 so Omega cannot snap Demo back to a tiny cap
        out["max_trades_per_day"] = clamp_int(
            risk["max_trades_per_day"], lo=0, hi=200, default=KNOB_DEFAULTS["max_trades_per_day"]
        )
    if "max_open_positions" in risk:
        out["max_open_positions"] = clamp_int(
            risk["max_open_positions"], lo=1, hi=2, default=KNOB_DEFAULTS["max_open_positions"]
        )
    if "max_spread_bps" in risk:
        out["max_spread_bps"] = float(
            clamp_int(risk["max_spread_bps"], lo=1, hi=30, default=int(KNOB_DEFAULTS["max_spread_bps"]))
        )
    return out


def clamp_exits(exits: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "take_profit_pct" in exits:
        out["take_profit_pct"] = clamp_pct(
            exits["take_profit_pct"], lo=0.0005, hi=0.01, default=KNOB_DEFAULTS["take_profit_pct"]
        )
    if "mode" in exits and exits["mode"] in ("scalp", "bracket"):
        out["mode"] = exits["mode"]
    return out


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
                scoring["threshold"] = clamp_int(
                    val["threshold"], lo=6, hi=12, default=KNOB_DEFAULTS["threshold"]
                )
            if "weights" in val and isinstance(val["weights"], dict):
                weights = {
                    k: clamp_int(v, lo=0, hi=5, default=0)
                    for k, v in val["weights"].items()
                    if k in ALLOWED_WEIGHTS
                }
                if weights:
                    scoring["weights"] = weights
            if scoring:
                out["scoring"] = scoring
        elif key == "risk" and isinstance(val, dict):
            risk = clamp_risk({k: val[k] for k in ALLOWED_RISK if k in val})
            if risk:
                out["risk"] = risk
        elif key == "exits" and isinstance(val, dict):
            exits = clamp_exits(val)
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
