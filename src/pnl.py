"""Journal-based P&L snapshot for dashboard live-readiness hints."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

MIN_EXITS_OK = 30
MIN_WINRATE_OK = 0.50


def _parse_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts
    except ValueError:
        return None


def _is_exit_row(row: dict[str, Any]) -> bool:
    if row.get("event") != "info":
        return False
    msg = str(row.get("message", "")).lower()
    return (
        msg in ("exit", "take_profit", "structure_invalidated", "flatten")
        or "pnl_pct" in row
        or "exit" in msg
    )


def _window_stats(exits: list[dict[str, Any]]) -> dict[str, Any]:
    pnls: list[float] = []
    for row in exits:
        raw = row.get("pnl_pct")
        if isinstance(raw, (int, float)):
            pnls.append(float(raw))
    wins = sum(1 for p in pnls if p > 0)
    losses = sum(1 for p in pnls if p < 0)
    flat = sum(1 for p in pnls if p == 0)
    n = len(pnls)
    winrate = round(wins / n, 4) if n else None
    avg = round(sum(pnls) / n, 6) if n else None
    total = round(sum(pnls), 6) if n else None
    return {
        "exits": n,
        "wins": wins,
        "losses": losses,
        "flat": flat,
        "winrate": winrate,
        "avg_pnl_pct": avg,
        "sum_pnl_pct": total,
    }


def _by_symbol(exits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[str, list[float]] = defaultdict(list)
    for row in exits:
        sym = str(row.get("symbol") or "").strip().upper()
        if not sym or sym == "?":
            continue
        raw = row.get("pnl_pct")
        if isinstance(raw, (int, float)):
            buckets[sym].append(float(raw))
    out: list[dict[str, Any]] = []
    for sym in sorted(buckets):
        pnls = buckets[sym]
        wins = sum(1 for p in pnls if p > 0)
        losses = sum(1 for p in pnls if p < 0)
        n = len(pnls)
        out.append(
            {
                "symbol": sym,
                "exits": n,
                "wins": wins,
                "losses": losses,
                "winrate": round(wins / n, 4) if n else None,
                "avg_pnl_pct": round(sum(pnls) / n, 6) if n else None,
                "sum_pnl_pct": round(sum(pnls), 6) if n else None,
            }
        )
    out.sort(key=lambda x: (x["sum_pnl_pct"] is None, -(x["sum_pnl_pct"] or 0)))
    return out


def _verdict(
    window_7d: dict[str, Any],
    mode: str,
    *,
    window_48h: dict[str, Any] | None = None,
) -> dict[str, Any]:
    mode_l = (mode or "paper").lower().strip()
    if mode_l == "live":
        return {
            "code": "already_live",
            "label": "Already Live",
            "reasons": ["mode=live — dual-lock still needs ALLOW_LIVE=1"],
        }

    exits = int(window_7d.get("exits") or 0)
    avg = window_7d.get("avg_pnl_pct")
    winrate = window_7d.get("winrate")
    reasons: list[str] = []
    d2 = window_48h or {}

    if exits < MIN_EXITS_OK:
        reasons.append(f"only {exits} Demo exits in 7d (need ≥{MIN_EXITS_OK})")
        return {
            "code": "too_few",
            "label": "Need more Demo trades",
            "reasons": reasons,
        }

    weak = False
    if avg is None or float(avg) <= 0:
        weak = True
        reasons.append(f"avg exit pnl {avg} ≤ 0")
    if winrate is None or float(winrate) < MIN_WINRATE_OK:
        weak = True
        reasons.append(f"winrate {winrate} < {int(MIN_WINRATE_OK * 100)}%")

    d2_exits = int(d2.get("exits") or 0)
    d2_avg = d2.get("avg_pnl_pct")
    if d2_exits > 0 and (d2_avg is None or float(d2_avg) < 0):
        weak = True
        reasons.append(f"last 48h avg pnl {d2_avg} negative (n={d2_exits})")

    if weak:
        return {
            "code": "weak",
            "label": "Weak — stay on Demo",
            "reasons": reasons or ["Demo sample not healthy"],
        }

    reasons.append(f"{exits} exits · avg {avg} · wr {winrate}")
    if d2_exits:
        reasons.append(f"48h avg {d2_avg} n={d2_exits}")
    return {
        "code": "ok_demo",
        "label": "Demo ok — Live still manual",
        "reasons": reasons,
    }


def build_pnl_snapshot(
    rows: list[dict[str, Any]],
    *,
    tz: str | ZoneInfo = "America/New_York",
    now: datetime | None = None,
    mode: str = "paper",
) -> dict[str, Any]:
    """Aggregate exit pnl_pct for today + 7d and a conservative live-readiness verdict."""
    zone = ZoneInfo(str(tz)) if not isinstance(tz, ZoneInfo) else tz
    now_local = (now or datetime.now(timezone.utc)).astimezone(zone)
    today: date = now_local.date()
    cutoff_7d = now_local - timedelta(days=7)
    cutoff_48h = now_local - timedelta(hours=48)

    exits_today: list[dict[str, Any]] = []
    exits_7d: list[dict[str, Any]] = []
    exits_48h: list[dict[str, Any]] = []

    for row in rows:
        if not _is_exit_row(row):
            continue
        if not isinstance(row.get("pnl_pct"), (int, float)):
            continue
        ts = _parse_ts(row.get("ts") or row.get("timestamp"))
        if ts is None:
            continue
        local = ts.astimezone(zone)
        if local.date() == today:
            exits_today.append(row)
        if local >= cutoff_7d:
            exits_7d.append(row)
        if local >= cutoff_48h:
            exits_48h.append(row)

    today_stats = _window_stats(exits_today)
    week_stats = _window_stats(exits_7d)
    h48_stats = _window_stats(exits_48h)
    return {
        "timezone": str(zone),
        "as_of": now_local.isoformat(),
        "unit": "price_pct",
        "note": "Exit pnl_pct from journal (price %), not account currency",
        "today": today_stats,
        "d7": week_stats,
        "h48": h48_stats,
        "by_symbol": _by_symbol(exits_7d),
        "verdict": _verdict(week_stats, mode, window_48h=h48_stats),
    }
