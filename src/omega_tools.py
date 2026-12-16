"""Read-only CLI for Omega coaching desk. JSON on stdout. Never places orders."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _emit(payload: Any) -> None:
    print(json.dumps(payload, default=str))


def _parse_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        ts = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts
    except ValueError:
        return None


def _read_journal(path: Path) -> list[dict[str, Any]]:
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
    return rows


def _is_exit_info(row: dict[str, Any]) -> bool:
    msg = str(row.get("message", "")).lower()
    return (
        msg in ("exit", "take_profit", "structure_invalidated", "flatten")
        or "pnl_pct" in row
        or "exit" in msg
    )


def cmd_journal_summary(path: Path, hours: float) -> dict[str, Any]:
    rows = _read_journal(path)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    recent = []
    for r in rows:
        ts = _parse_ts(r.get("ts") or r.get("timestamp"))
        if ts is None or ts >= cutoff:
            recent.append(r)

    setups = [r for r in recent if r.get("event") == "setup"]
    orders = [r for r in recent if r.get("event") == "order"]
    infos = [r for r in recent if r.get("event") == "info"]
    rejected = [r for r in setups if r.get("rejected")]
    accepted = [r for r in setups if not r.get("rejected")]
    reject_reasons = Counter(str(r.get("reject_reason") or "unknown") for r in rejected)
    soft_exits = [r for r in infos if _is_exit_info(r)]
    size_zeros = [r for r in infos if str(r.get("message", "")) == "size_zero"]
    exit_reasons = Counter(str(r.get("reason") or r.get("message") or "unknown") for r in soft_exits)

    by_symbol: dict[str, dict[str, Any]] = {}
    for r in setups + orders + soft_exits + size_zeros:
        sym = str(r.get("symbol") or "?")
        bucket = by_symbol.setdefault(
            sym,
            {"setups": 0, "accepted": 0, "rejected": 0, "orders": 0, "exits": 0, "size_zero": 0},
        )
        ev = r.get("event")
        if ev == "setup":
            bucket["setups"] += 1
            if r.get("rejected"):
                bucket["rejected"] += 1
            else:
                bucket["accepted"] += 1
        elif ev == "order":
            bucket["orders"] += 1
        elif ev == "info" and _is_exit_info(r):
            bucket["exits"] += 1
        elif ev == "info" and str(r.get("message", "")) == "size_zero":
            bucket["size_zero"] += 1

    pnls = [float(r["pnl_pct"]) for r in soft_exits if isinstance(r.get("pnl_pct"), (int, float))]
    avg_pnl = round(sum(pnls) / len(pnls), 6) if pnls else None

    return {
        "path": str(path),
        "hours": hours,
        "total_rows": len(recent),
        "setups": len(setups),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "reject_reasons": dict(reject_reasons.most_common()),
        "orders": len(orders),
        "exits": len(soft_exits),
        "exit_reasons": dict(exit_reasons.most_common(12)),
        "size_zero": len(size_zeros),
        "avg_exit_pnl_pct": avg_pnl,
        "info": len(infos),
        "symbols": sorted({str(r.get("symbol")) for r in setups + orders if r.get("symbol")}),
        "by_symbol": by_symbol,
        "avg_accepted_score": (
            round(sum(float(r.get("score") or 0) for r in accepted) / len(accepted), 2)
            if accepted
            else None
        ),
        "avg_rejected_score": (
            round(sum(float(r.get("score") or 0) for r in rejected) / len(rejected), 2)
            if rejected
            else None
        ),
    }


def cmd_journal_tail(path: Path, n: int) -> dict[str, Any]:
    rows = _read_journal(path)
    tail = rows[-n:] if n > 0 else rows
    return {"path": str(path), "n": len(tail), "events": tail}


def cmd_scan(config_path: str, lookback: int = 180) -> dict[str, Any]:
    from src.scan import run_scan

    summary = run_scan(config_path=config_path, lookback_minutes=lookback)
    return {
        "config": config_path,
        "venue": summary.get("venue"),
        "mode": summary.get("mode"),
        "live_now": summary.get("live_now") or [],
        "recent_accepted": (summary.get("recent_accepted") or [])[:40],
        "results": summary.get("results") or [],
        "count_live": len(summary.get("live_now") or []),
        "count_recent": len(summary.get("recent_accepted") or []),
    }


def cmd_account(config_path: str) -> dict[str, Any]:
    from src.broker_pepperstone import create_broker
    from src.config import load_config

    cfg = load_config(config_path)
    venue = (cfg.venue or "stocks").lower()
    try:
        broker = create_broker(cfg)
        account = broker.get_account()
        clock = broker.get_clock()
        positions = broker.get_positions()
        return {
            "ok": True,
            "venue": venue,
            "mode": broker.mode,
            "account": account,
            "clock": {
                "is_open": clock.get("is_open"),
                "timestamp": clock.get("timestamp"),
            },
            "positions": positions,
            "position_count": len(positions),
        }
    except Exception as exc:
        return {
            "ok": False,
            "degraded": True,
            "venue": venue,
            "mode": cfg.mode,
            "error": str(exc),
            "hint": (
                "Pepperstone needs CTRADER_* tokens and a free Twisted reactor "
                "(do not call while another process holds the demo connection)."
                if venue == "pepperstone"
                else "Broker account lookup failed"
            ),
            "positions": [],
            "position_count": 0,
        }


def cmd_profiles(assets_path: str | None) -> dict[str, Any]:
    from src.assetflow import load_registry

    path = assets_path or "config/assets.pepperstone.yaml"
    reg = load_registry(path)
    profiles = []
    for sym in reg.symbols():
        p = reg.get(sym)
        profiles.append(
            {
                "symbol": p.symbol,
                "asset_class": p.asset_class,
                "tick_size": p.tick_size,
                "pip_size": p.pip_size,
                "contract_size": p.contract_size,
                "min_volume": p.min_volume,
                "volume_step": p.volume_step,
                "max_leverage_retail": p.max_leverage_retail,
                "session": p.session,
                "ctrader_name": p.ctrader_name,
            }
        )
    return {"path": path, "count": len(profiles), "profiles": profiles}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Omega read-only SMC tools (JSON stdout)")
    sub = p.add_subparsers(dest="cmd", required=True)

    js = sub.add_parser("journal-summary")
    js.add_argument("--path", default="data/journal_pepperstone.jsonl")
    js.add_argument("--hours", type=float, default=24.0)

    jt = sub.add_parser("journal-tail")
    jt.add_argument("--path", default="data/journal_pepperstone.jsonl")
    jt.add_argument("--n", type=int, default=50)

    sc = sub.add_parser("scan")
    sc.add_argument("--config", default="config.pepperstone.yaml")
    sc.add_argument("--lookback", type=int, default=180)

    ac = sub.add_parser("account")
    ac.add_argument("--config", default="config.pepperstone.yaml")

    pr = sub.add_parser("profiles")
    pr.add_argument("--assets", default="config/assets.pepperstone.yaml")

    args = p.parse_args(argv)
    try:
        if args.cmd == "journal-summary":
            _emit(cmd_journal_summary(Path(args.path), args.hours))
        elif args.cmd == "journal-tail":
            _emit(cmd_journal_tail(Path(args.path), args.n))
        elif args.cmd == "scan":
            _emit(cmd_scan(args.config, lookback=args.lookback))
        elif args.cmd == "account":
            _emit(cmd_account(args.config))
        elif args.cmd == "profiles":
            _emit(cmd_profiles(args.assets))
        else:
            _emit({"error": f"unknown_cmd:{args.cmd}"})
            return 2
    except Exception as exc:
        _emit({"ok": False, "error": str(exc), "cmd": args.cmd})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
