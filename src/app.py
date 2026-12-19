"""Local live dashboard for SMC paper + Omega coach."""

from __future__ import annotations

import base64
import copy
import json
import os
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import AppConfig, load_config
from src.dashboard_html import HTML
from src.session import in_killzone, is_flatten_time, is_rth_entry_window, to_et

HOST = "127.0.0.1"
PORT = 8765
CONFIG_PATH: str | None = None
RESTART_REQUIRED = False
# When True (cloud / non-loopback), require DASHBOARD_USER + DASHBOARD_PASSWORD
REQUIRE_BASIC_AUTH = False

# One broker per process — Twisted reactor cannot restart; do not create_broker per poll.
_broker_lock = threading.Lock()
_broker_instance: Any = None
_broker_key: tuple[str, str, str] | None = None
_broker_status_cache: dict[str, Any] | None = None
_broker_status_at = 0.0
_BROKER_STATUS_TTL_SEC = 12.0

# Whitelist for POST /api/config
_EDITABLE_TOP = frozenset({"mode", "allow_short", "symbols"})
_EDITABLE_NESTED: dict[str, frozenset[str]] = {
    "exits": frozenset({"mode", "take_profit_pct"}),
    "scoring": frozenset({"threshold"}),
    "risk": frozenset(
        {
            "per_trade_pct",
            "daily_halt_pct",
            "max_trades_per_day",
            "max_open_positions",
            "notional_pct",
        }
    ),
}


def _config_file() -> Path:
    from src.runtime_config import resolve_config_path

    return resolve_config_path(CONFIG_PATH or "config.pepperstone.yaml")


def _config_display_path() -> str:
    path = _config_file()
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _load_raw_yaml() -> dict[str, Any]:
    path = _config_file()
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _editable_snapshot(cfg: AppConfig) -> dict[str, Any]:
    return {
        "mode": cfg.mode,
        "allow_short": cfg.allow_short,
        "symbols": list(cfg.symbols),
        "assets_path": cfg.assets_path,
        "exits": {
            "mode": cfg.exits.mode,
            "take_profit_pct": cfg.exits.take_profit_pct,
        },
        "scoring": {"threshold": cfg.scoring.threshold},
        "risk": {
            "per_trade_pct": cfg.risk.per_trade_pct,
            "daily_halt_pct": cfg.risk.daily_halt_pct,
            "max_trades_per_day": cfg.risk.max_trades_per_day,
            "max_open_positions": cfg.risk.max_open_positions,
            "notional_pct": cfg.risk.notional_pct,
        },
        "session": {
            "timezone": cfg.session.timezone,
            "entry_start": cfg.session.entry_start,
            "entry_end": cfg.session.entry_end,
            "rth_only": cfg.session.rth_only,
        },
    }


def _merge_config_patch(raw: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Merge whitelist-only keys from patch into a deep copy of raw YAML."""
    merged = copy.deepcopy(raw)
    unknown: list[str] = []

    for key, value in patch.items():
        if key in ("confirm_live", "restart_runner"):
            continue
        if key in _EDITABLE_TOP:
            if key == "mode" and value not in ("paper", "live"):
                raise ValueError("mode must be paper or live")
            if key == "symbols":
                if not isinstance(value, list) or not value:
                    raise ValueError("symbols must be a non-empty list")
                cleaned = [str(s).strip().upper() for s in value if str(s).strip()]
                if not cleaned:
                    raise ValueError("symbols must be a non-empty list")
                from src.cfd_universe import filter_cfd_symbols

                assets = merged.get("assets_path") or "config/assets.pepperstone.yaml"
                ok, bad = filter_cfd_symbols(cleaned, assets)
                if bad:
                    raise ValueError(
                        "Pepperstone CFD only — unknown symbols: " + ", ".join(bad)
                    )
                if not ok:
                    raise ValueError("symbols must include at least one CFD from assets.pepperstone.yaml")
                merged["symbols"] = ok
            elif key == "allow_short":
                merged["allow_short"] = bool(value)
            else:
                merged[key] = value
            continue
        if key in _EDITABLE_NESTED:
            if not isinstance(value, dict):
                raise ValueError(f"{key} must be an object")
            bucket = dict(merged.get(key) or {})
            allowed = _EDITABLE_NESTED[key]
            for nested_key, nested_val in value.items():
                if nested_key not in allowed:
                    unknown.append(f"{key}.{nested_key}")
                    continue
                if key == "exits" and nested_key == "mode" and nested_val not in ("scalp", "bracket"):
                    raise ValueError("exits.mode must be scalp or bracket")
                bucket[nested_key] = nested_val
            merged[key] = bucket
            continue
        unknown.append(key)

    if unknown:
        raise ValueError("Unknown or non-editable keys: " + ", ".join(unknown))
    return merged


def _write_config_yaml(data: dict[str, Any]) -> Path:
    from src.runtime_config import write_yaml_with_mirror

    return write_yaml_with_mirror(_config_file(), data)


def apply_config_patch(patch: dict[str, Any]) -> dict[str, Any]:
    """Validate, optionally require live confirm, write YAML, reload."""
    global RESTART_REQUIRED

    if not isinstance(patch, dict):
        raise ValueError("Body must be a JSON object")

    raw = _load_raw_yaml()
    current = load_config(_config_file())
    merged = _merge_config_patch(raw, patch)
    validated = AppConfig.model_validate(merged)

    needs_live = current.mode == "live" or validated.mode == "live"
    if needs_live and patch.get("confirm_live") != "LIVE":
        raise PermissionError(
            "Live config changes require confirm_live: \"LIVE\" (double confirmation)."
        )

    path = _write_config_yaml(merged)

    RESTART_REQUIRED = True
    return {
        "ok": True,
        "path": str(path),
        "restart_required": True,
        "editable": _editable_snapshot(validated),
        "config": {
            "mode": validated.mode,
            "venue": validated.venue,
            "exit_mode": validated.exits.mode,
            "symbols": validated.symbols,
        },
    }


def _read_journal(path: Path, limit: int = 500) -> list[dict]:
    if not path.exists():
        return []
    rows: list[dict] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows[-limit:]


def _is_exit_row(row: dict) -> bool:
    if row.get("event") != "info":
        return False
    msg = str(row.get("message", "")).lower()
    return (
        msg in ("take_profit", "structure_invalidated", "flatten", "exit")
        or "pnl_pct" in row
        or "exit" in msg
    )


def filter_journal(
    rows: list[dict],
    *,
    symbol: str | None = None,
    event: str | None = None,
    q: str | None = None,
    limit: int = 100,
) -> list[dict]:
    symbol_u = (symbol or "").strip().upper()
    event_l = (event or "").strip().lower()
    query = (q or "").strip().lower()
    out: list[dict] = []
    for row in reversed(rows):
        if symbol_u and str(row.get("symbol") or "").upper() != symbol_u:
            continue
        ev = str(row.get("event") or "")
        if event_l:
            if event_l == "exit":
                if not _is_exit_row(row):
                    continue
            elif ev != event_l:
                continue
        if query:
            blob = json.dumps(row, default=str).lower()
            if query not in blob:
                continue
        item = dict(row)
        item["when"] = item.get("ts") or item.get("timestamp") or ""
        if isinstance(item.get("reasons"), list):
            item["reasons"] = ", ".join(item["reasons"])
        out.append(item)
        if len(out) >= limit:
            break
    return out


def _summarize(rows: list[dict]) -> dict:
    setups = [r for r in rows if r.get("event") == "setup"]
    accepted = [r for r in setups if not r.get("rejected")]
    rejected = [r for r in setups if r.get("rejected")]
    orders = [r for r in rows if r.get("event") == "order"]
    exits = [r for r in rows if _is_exit_row(r)]
    reject_reasons: dict[str, int] = {}
    for r in rejected:
        key = str(r.get("reject_reason") or "unknown")
        reject_reasons[key] = reject_reasons.get(key, 0) + 1
    by_symbol: dict[str, dict[str, int]] = {}
    for r in setups:
        sym = str(r.get("symbol") or "?")
        bucket = by_symbol.setdefault(sym, {"accepted": 0, "rejected": 0})
        if r.get("rejected"):
            bucket["rejected"] += 1
        else:
            bucket["accepted"] += 1
    return {
        "setups": len(setups),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "orders": len(orders),
        "exits": len(exits),
        "reject_reasons": dict(sorted(reject_reasons.items(), key=lambda x: -x[1])[:12]),
        "by_symbol": by_symbol,
    }


def _session_state(cfg) -> dict:
    now = datetime.now(ZoneInfo(cfg.session.timezone))
    return {
        "now": now.strftime("%Y-%m-%d %H:%M:%S"),
        "timezone": cfg.session.timezone,
        "entry_window": is_rth_entry_window(now, cfg.session),
        "killzone": in_killzone(now, cfg.session),
        "flatten": is_flatten_time(now, cfg.session),
        "entry_start": cfg.session.entry_start,
        "entry_end": cfg.session.entry_end,
        "rth_only": cfg.session.rth_only,
    }


def _platform_meta(cfg: AppConfig) -> dict[str, Any]:
    """Where to look in cTrader for the same Pepperstone CFD positions."""
    is_live = (cfg.mode or "paper").lower() == "live"
    display_mode = "live" if is_live else "demo"
    login = (
        cfg.broker.live_platform_login if is_live else cfg.broker.demo_platform_login
    )
    ctid = (
        cfg.broker.live_ctid_account_id if is_live else cfg.broker.demo_ctid_account_id
    )
    label = "Live" if is_live else "Demo"
    hint = (
        f"Open cTrader on Pepperstone {label} login {login} "
        f"(ctid {ctid}). CFD positions are Open API fills on that account."
    )
    return {
        "display_mode": display_mode,
        "platform_login": login,
        "ctid": ctid,
        "platform_url": "https://app.ctrader.com",
        "platform_hint": hint,
        "demo_platform_login": cfg.broker.demo_platform_login,
        "live_platform_login": cfg.broker.live_platform_login,
    }


def _short_broker_error(exc: BaseException | str) -> str:
    """One-line broker error for the dashboard — no Twisted traceback dumps."""
    text = str(exc)
    low = text.lower()
    if "timeouterror" in low or "timed out" in low or "deferred" in low:
        return "cTrader timeout — showing last snapshot"
    if "not authorized" in low:
        return "cTrader account not authorized"
    if "disconnect" in low:
        return "cTrader disconnected"
    # Collapse Failure dumps / multiline traces
    if "failure instance" in low or "traceback" in low:
        return "cTrader request failed"
    first = text.strip().splitlines()[0] if text.strip() else "broker error"
    return first[:160]


def _broker_offline(cfg, error: str | None) -> dict:
    meta = _platform_meta(cfg)
    return {
        "connected": False,
        "mode": cfg.mode,
        "venue": cfg.venue,
        "account": None,
        "clock": None,
        "positions": [],
        "error": error,
        "stale": False,
        **meta,
    }


def _get_shared_broker(cfg):
    """Reuse a single broker instance (required for Pepperstone/Twisted)."""
    global _broker_instance, _broker_key
    from src.broker_pepperstone import create_broker

    key = (str(cfg.venue), str(cfg.mode), str(_config_file()))
    if _broker_instance is None or _broker_key != key:
        _broker_instance = create_broker(cfg)
        _broker_key = key
    return _broker_instance


def _broker_status(cfg) -> dict:
    global _broker_status_cache, _broker_status_at

    now = time.monotonic()
    with _broker_lock:
        if _broker_status_cache is not None and (now - _broker_status_at) < _BROKER_STATUS_TTL_SEC:
            return dict(_broker_status_cache)

        try:
            broker = _get_shared_broker(cfg)
            account = broker.get_account()
            clock = broker.get_clock()
            positions = broker.get_positions()
            meta = _platform_meta(cfg)
            payload = {
                "connected": True,
                "mode": broker.mode,
                "venue": getattr(broker, "venue", cfg.venue),
                "account": account,
                "clock": {
                    "is_open": bool(clock.get("is_open")),
                    "next_open": str(clock.get("next_open")),
                    "next_close": str(clock.get("next_close")),
                },
                "positions": positions,
                "error": None,
                "stale": False,
                **meta,
            }
            _broker_status_cache = payload
            _broker_status_at = now
            return dict(payload)
        except Exception as exc:
            # Keep the shared broker. Recreating Pepperstone hits Twisted's
            # once-per-process reactor and causes Deferred timeouts.
            if _broker_status_cache is not None:
                stale = dict(_broker_status_cache)
                stale["error"] = _short_broker_error(exc)
                stale["stale"] = True
                _broker_status_at = now
                return stale
            offline = _broker_offline(cfg, _short_broker_error(exc))
            _broker_status_cache = offline
            _broker_status_at = now
            return dict(offline)


def _knob_delta(before: Any, after: Any, prefix: str = "") -> list[dict[str, Any]]:
    """Flat list of changed leaves: {key, before, after}."""
    out: list[dict[str, Any]] = []
    if isinstance(before, dict) or isinstance(after, dict):
        b = before if isinstance(before, dict) else {}
        a = after if isinstance(after, dict) else {}
        keys = sorted(set(b) | set(a))
        for k in keys:
            path = f"{prefix}.{k}" if prefix else str(k)
            out.extend(_knob_delta(b.get(k), a.get(k), path))
        return out
    if before == after:
        return out
    if isinstance(before, (int, float)) and isinstance(after, (int, float)):
        if abs(float(before) - float(after)) <= 1e-12:
            return out
    out.append({"key": prefix or "value", "before": before, "after": after})
    return out


def _event_apply_status(event: dict[str, Any]) -> str:
    if event.get("applied"):
        return "applied"
    reason = str(event.get("reason") or "").lower()
    if reason == "noop" or event.get("dry_run"):
        return "noop" if reason == "noop" else "dry"
    if event.get("ok") is False or event.get("error"):
        return "blocked"
    return "skipped"


def _last_delta_from_events(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    for ev in events:
        if not ev.get("applied"):
            continue
        delta = _knob_delta(ev.get("before") or {}, ev.get("after") or {})
        if not delta and isinstance(ev.get("patch"), dict):
            # Fall back to patch keys when before/after missing
            delta = [{"key": k, "before": None, "after": v} for k, v in ev["patch"].items()]
        if not delta:
            continue
        return {
            "ts": ev.get("ts"),
            "source": ev.get("source") or "learn",
            "changes": delta[:12],
        }
    return None


def _proposal_apply_status(
    yaml_name: str | None,
    mtime_iso: str,
    events: list[dict[str, Any]],
) -> str:
    """Match learning log rows that applied this proposal file."""
    if not yaml_name:
        return "no_yaml"
    stem = Path(yaml_name).name
    for ev in events:
        evid = ev.get("evidence") if isinstance(ev.get("evidence"), dict) else {}
        prop = str(evid.get("proposal") or "")
        if stem in prop or (prop.endswith(stem)):
            return _event_apply_status(ev)
        if ev.get("source") == "omega_proposal" and ev.get("applied"):
            # Same-minute stamp heuristic when evidence path missing
            ts = str(ev.get("ts") or "")
            if mtime_iso and ts[:16] and mtime_iso[:16] == ts[:16]:
                return _event_apply_status(ev)
    return "pending"


def _omega_proposals(limit: int = 8, events: list[dict] | None = None) -> list[dict]:
    folder = ROOT / "data" / "omega" / "proposals"
    if not folder.exists():
        return []
    events = events if events is not None else []
    files = sorted(folder.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    out: list[dict] = []
    for p in files[:limit]:
        yaml_sib = p.parent / f"{p.stem}.proposal.yaml"
        yaml_preview = ""
        has_yaml = yaml_sib.exists()
        if has_yaml:
            yaml_preview = yaml_sib.read_text(encoding="utf-8", errors="replace")[:800]
        mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat()
        yaml_name = yaml_sib.name if has_yaml else None
        out.append(
            {
                "name": p.name,
                "mtime": mtime,
                "yaml_preview": yaml_preview,
                "has_yaml": has_yaml,
                "yaml_name": yaml_name,
                "apply_status": _proposal_apply_status(yaml_name, mtime, events),
            }
        )
    return out


def _learning_status() -> dict:
    try:
        from src.learning.apply_safe import cooldown_remaining_seconds, read_learning_log

        rem = cooldown_remaining_seconds()
        events = read_learning_log(limit=20)
        # Compact feed rows for the coach journal
        feed: list[dict[str, Any]] = []
        for ev in events:
            status = _event_apply_status(ev)
            changes = _knob_delta(ev.get("before") or {}, ev.get("after") or {})
            if not changes and isinstance(ev.get("patch"), dict) and status != "noop":
                changes = [{"key": k, "before": None, "after": v} for k, v in ev["patch"].items()]
            feed.append(
                {
                    "ts": ev.get("ts"),
                    "source": ev.get("source") or "learn",
                    "status": status,
                    "reason": ev.get("reason"),
                    "changes": changes[:8],
                }
            )
        return {
            "events": events,
            "feed": feed,
            "last_delta": _last_delta_from_events(events),
            "cooldown_remaining_sec": rem,
            "cooldown_active": rem > 0,
        }
    except Exception as exc:
        return {
            "events": [],
            "feed": [],
            "last_delta": None,
            "cooldown_remaining_sec": 0,
            "cooldown_active": False,
            "error": str(exc),
        }


def _strategy_knobs(cfg: AppConfig) -> dict[str, Any]:
    is_live = cfg.mode == "live"
    return {
        "mode": cfg.mode,
        "display_mode": "live" if is_live else "demo",
        "threshold": cfg.scoring.threshold,
        "notional_pct": cfg.risk.notional_pct,
        "take_profit_pct": cfg.exits.take_profit_pct,
        "per_trade_pct": cfg.risk.per_trade_pct,
        "max_trades_per_day": cfg.risk.max_trades_per_day,
        "demo_ctid": cfg.broker.demo_ctid_account_id,
        "live_ctid": cfg.broker.live_ctid_account_id,
        "active_ctid": (
            cfg.broker.live_ctid_account_id
            if is_live
            else cfg.broker.demo_ctid_account_id
        ),
        "platform_login": (
            cfg.broker.live_platform_login if is_live else cfg.broker.demo_platform_login
        ),
        "demo_platform_login": cfg.broker.demo_platform_login,
        "live_platform_login": cfg.broker.live_platform_login,
    }


def _control_meta(cfg: AppConfig) -> dict[str, Any]:
    from src import jobs as jobs_mod
    from src.autopilot import get_status as autopilot_status

    return {
        "allow_live": os.environ.get("ALLOW_LIVE") == "1",
        "openai_key_set": bool(os.environ.get("OPENAI_API_KEY")),
        "jobs": jobs_mod.get_status(),
        "autopilot": autopilot_status(),
        "strategy_knobs": _strategy_knobs(cfg),
    }


def _activity(rows: list[dict], limit: int = 40) -> list[dict]:
    view = list(reversed(rows[-limit:]))
    for row in view:
        ts = row.get("ts") or row.get("timestamp")
        row["when"] = ts or ""
        if isinstance(row.get("reasons"), list):
            row["reasons"] = ", ".join(row["reasons"])
    return view


def _format_setups(setups: list[dict], limit: int) -> list[dict]:
    setups_view = list(reversed(setups[-limit:]))
    for row in setups_view:
        ts = row.get("timestamp") or row.get("ts")
        if ts:
            try:
                from dateutil.parser import isoparse

                row["timestamp_et"] = to_et(isoparse(ts)).strftime("%m-%d %H:%M")
            except Exception:
                row["timestamp_et"] = str(ts)[:16]
        else:
            row["timestamp_et"] = ""
        for key in ("rr", "entry", "stop", "target"):
            if isinstance(row.get(key), (int, float)):
                row[key] = round(float(row[key]), 6 if abs(float(row[key])) < 10 else 2)
        if isinstance(row.get("reasons"), list):
            row["reasons"] = ", ".join(row["reasons"])
    return setups_view


def _recent_trades(rows: list[dict], limit: int = 5) -> list[dict]:
    trades: list[dict] = []
    for row in reversed(rows):
        if row.get("event") == "order" or _is_exit_row(row):
            item = {
                "when": row.get("ts") or row.get("timestamp") or "",
                "kind": "order" if row.get("event") == "order" else "exit",
                "symbol": row.get("symbol"),
                "side": row.get("side"),
                "qty": row.get("qty"),
                "entry": row.get("entry"),
                "mark": row.get("mark"),
                "reason": row.get("reason") or row.get("message"),
                "pnl_pct": row.get("pnl_pct"),
            }
            trades.append(item)
            if len(trades) >= limit:
                break
    return trades


def build_payload(limit: int = 250) -> dict:
    cfg = load_config(_config_file())
    journal_path = ROOT / cfg.journal.path
    rows = _read_journal(journal_path, limit=max(limit, 2000))
    setups = [r for r in rows if r.get("event") == "setup"]
    exits_cfg = getattr(cfg, "exits", None)
    from src.pnl import build_pnl_snapshot
    from src.learning.training_phase import get_status as training_status

    pnl = build_pnl_snapshot(
        rows,
        tz=cfg.session.timezone,
        mode=cfg.mode,
    )
    learning = _learning_status()
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "restart_required": RESTART_REQUIRED,
        "config": {
            "path": _config_display_path(),
            "mode": cfg.mode,
            "venue": cfg.venue,
            "symbols": cfg.symbols,
            "threshold": cfg.scoring.threshold,
            "notional_pct": cfg.risk.notional_pct,
            "per_trade_pct": cfg.risk.per_trade_pct,
            "daily_halt_pct": cfg.risk.daily_halt_pct,
            "max_trades_per_day": cfg.risk.max_trades_per_day,
            "max_open_positions": cfg.risk.max_open_positions,
            "exit_mode": getattr(exits_cfg, "mode", "bracket"),
            "take_profit_pct": getattr(exits_cfg, "take_profit_pct", None),
            "journal": cfg.journal.path,
            "allow_short": cfg.allow_short,
            "assets_path": cfg.assets_path,
        },
        "editable": _editable_snapshot(cfg),
        "session": _session_state(cfg),
        "broker": _broker_status(cfg),
        "summary": _summarize(rows),
        "pnl": pnl,
        "training": training_status(),
        "setups": _format_setups(setups, limit),
        "activity": _activity(rows, limit=50),
        "recent_trades": _recent_trades(rows, limit=5),
        "omega": {
            "proposals": _omega_proposals(events=learning.get("events") or []),
            "learning": learning,
        },
        "ctrader": {
            "client_id_set": bool(os.environ.get("CTRADER_CLIENT_ID")),
            "access_token_set": bool(os.environ.get("CTRADER_ACCESS_TOKEN")),
            "account_id": str(
                cfg.broker.live_ctid_account_id
                if cfg.mode == "live"
                else cfg.broker.demo_ctid_account_id
                or os.environ.get("CTRADER_ACCOUNT_ID")
                or ""
            ),
            "demo_ctid": cfg.broker.demo_ctid_account_id,
            "live_ctid": cfg.broker.live_ctid_account_id,
            "demo_platform_login": cfg.broker.demo_platform_login,
            "live_platform_login": cfg.broker.live_platform_login,
            "platform_login": (
                cfg.broker.live_platform_login
                if cfg.mode == "live"
                else cfg.broker.demo_platform_login
            ),
            "platform_url": "https://app.ctrader.com",
        },
        **_control_meta(cfg),
    }


def build_journal_payload(
    *,
    symbol: str | None = None,
    event: str | None = None,
    q: str | None = None,
    limit: int = 100,
) -> dict:
    cfg = load_config(_config_file())
    journal_path = ROOT / cfg.journal.path
    rows = _read_journal(journal_path, limit=5000)
    filtered = filter_journal(rows, symbol=symbol, event=event, q=q, limit=limit)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(filtered),
        "rows": filtered,
        "journal": cfg.journal.path,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("dashboard: " + (fmt % args) + "\n")

    def _send(self, code: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, payload: dict | list) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self._send(code, body, "application/json")

    def _check_auth(self) -> bool:
        """Return True if request may proceed."""
        if not REQUIRE_BASIC_AUTH:
            return True
        user = os.environ.get("DASHBOARD_USER") or ""
        password = os.environ.get("DASHBOARD_PASSWORD") or ""
        if not user or not password:
            self._send(
                503,
                b"Dashboard auth not configured (set DASHBOARD_USER and DASHBOARD_PASSWORD)",
                "text/plain",
            )
            return False
        header = self.headers.get("Authorization") or ""
        if not header.startswith("Basic "):
            self._send(
                401,
                b"Authentication required",
                "text/plain",
                {"WWW-Authenticate": 'Basic realm="SMC Desk"'},
            )
            return False
        try:
            decoded = base64.b64decode(header[6:].strip()).decode("utf-8")
            got_user, _, got_pass = decoded.partition(":")
        except Exception:
            self._send(
                401,
                b"Invalid auth",
                "text/plain",
                {"WWW-Authenticate": 'Basic realm="SMC Desk"'},
            )
            return False
        if got_user != user or got_pass != password:
            self._send(
                401,
                b"Invalid credentials",
                "text/plain",
                {"WWW-Authenticate": 'Basic realm="SMC Desk"'},
            )
            return False
        return True

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw_body = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw_body.decode("utf-8") or "{}")
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("Body must be a JSON object")
        return data

    def do_GET(self) -> None:  # noqa: N802
        from src.broker import Broker

        if not self._check_auth():
            return
        Broker._load_dotenv()
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self._send(200, HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/state":
            qs = parse_qs(parsed.query)
            limit = int(qs.get("limit", ["250"])[0])
            self._send_json(200, build_payload(limit=limit))
            return
        if parsed.path == "/api/journal":
            qs = parse_qs(parsed.query)
            limit = int(qs.get("limit", ["100"])[0])
            symbol = (qs.get("symbol") or [None])[0]
            event = (qs.get("event") or [None])[0]
            q = (qs.get("q") or [None])[0]
            self._send_json(
                200,
                build_journal_payload(symbol=symbol, event=event, q=q, limit=min(limit, 500)),
            )
            return
        if parsed.path == "/api/jobs/status":
            from src import jobs as jobs_mod

            self._send_json(200, jobs_mod.get_status())
            return
        self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:  # noqa: N802
        from src.broker import Broker
        from src import jobs as jobs_mod

        if not self._check_auth():
            return
        Broker._load_dotenv()
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/config":
            try:
                patch = self._read_json_body()
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
                return
            try:
                result = apply_config_patch(patch)
                restart = bool(patch.get("restart_runner"))
                if restart:
                    jobs_mod.restart_runner()
                    result["runner_restart"] = True
                self._send_json(200, result)
            except PermissionError as exc:
                self._send_json(403, {"ok": False, "error": str(exc)})
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        try:
            body = self._read_json_body() if int(self.headers.get("Content-Length") or 0) else {}
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return

        if path == "/api/jobs/restart-runner":
            self._send_json(200, jobs_mod.restart_runner())
            return
        if path == "/api/jobs/learn":
            self._send_json(
                200,
                jobs_mod.run_learn(
                    apply=bool(body.get("apply", True)),
                    hours=float(body.get("hours", 24)),
                    dry_run=bool(body.get("dry_run", False)),
                ),
            )
            return
        if path == "/api/jobs/omega":
            result = jobs_mod.run_omega()
            code = 200 if result.get("ok") or result.get("started") else 400
            self._send_json(code, result)
            return
        if path == "/api/jobs/apply-proposal":
            name = str(body.get("yaml_name") or body.get("name") or "")
            if not name:
                self._send_json(400, {"ok": False, "error": "yaml_name required"})
                return
            result = jobs_mod.apply_proposal(name)
            code = 200 if result.get("ok") or result.get("started") else 400
            self._send_json(code, result)
            return

        self._send(404, b"not found", "text/plain")


def main() -> int:
    import argparse

    from src.broker import Broker

    global CONFIG_PATH, HOST, REQUIRE_BASIC_AUTH
    Broker._load_dotenv()
    env_port = os.environ.get("PORT")
    default_port = int(env_port) if env_port else PORT
    # Railway (and similar) inject PORT — bind all interfaces and require auth
    default_host = "0.0.0.0" if env_port else HOST

    p = argparse.ArgumentParser(description="SMC live dashboard")
    p.add_argument("--config", default=str(ROOT / "config.pepperstone.yaml"))
    p.add_argument("--host", default=default_host)
    p.add_argument("--port", type=int, default=default_port)
    p.add_argument("--no-open", action="store_true")
    args = p.parse_args()
    CONFIG_PATH = args.config
    HOST = args.host
    REQUIRE_BASIC_AUTH = HOST not in ("127.0.0.1", "localhost")
    if REQUIRE_BASIC_AUTH and not (os.environ.get("DASHBOARD_USER") and os.environ.get("DASHBOARD_PASSWORD")):
        print(
            "WARNING: binding non-localhost without DASHBOARD_USER/PASSWORD — "
            "requests will get 503 until set.",
            file=sys.stderr,
        )
    server = ThreadingHTTPServer((HOST, args.port), Handler)
    url = f"http://{HOST}:{args.port}/"
    print(f"Dashboard at {url}")
    print(f"Config: {CONFIG_PATH}")
    print(f"Basic auth: {'required' if REQUIRE_BASIC_AUTH else 'off (localhost)'}")
    from src.autopilot import start_autopilot

    start_autopilot()
    if not args.no_open and HOST in ("127.0.0.1", "localhost"):
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
