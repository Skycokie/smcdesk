"""Deterministic mistake mining from SMC journal rows → config patch."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any


def _is_exit(row: dict[str, Any]) -> bool:
    if row.get("event") != "info":
        return False
    msg = str(row.get("message", "")).lower()
    return (
        msg in ("exit", "take_profit", "structure_invalidated", "flatten")
        or "pnl_pct" in row
        or "exit" in msg
    )


def _normalize_symbols(raw: list[str] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for s in raw or []:
        sym = str(s).strip().upper().replace("/", "")
        if not sym or sym in seen:
            continue
        seen.add(sym)
        out.append(sym)
    return out


def mine_mistakes(
    rows: list[dict[str, Any]],
    *,
    current: dict[str, Any] | None = None,
    symbols: list[str] | None = None,
    assets_path: str | None = None,
    drop_weak_symbols: bool = True,
) -> dict[str, Any]:
    """
    Build evidence + relative/absolute patch from journal mistakes.

    `current` should include scoring.threshold, risk.notional_pct, exits.take_profit_pct
    so absolute values can be written for apply.
    Optional `symbols` + `assets_path`: drop weak CFDs (keep ≥2 registry names)
    when `drop_weak_symbols` is True. Training periods can keep the full universe.
    """
    current = current or {}
    thr = int((current.get("scoring") or {}).get("threshold") or 8)
    notional = float((current.get("risk") or {}).get("notional_pct") or 0.02)
    tp = float((current.get("exits") or {}).get("take_profit_pct") or 0.0025)
    current_symbols = _normalize_symbols(symbols if symbols is not None else current.get("symbols"))
    assets = assets_path or current.get("assets_path") or "config/assets.pepperstone.yaml"

    setups = [r for r in rows if r.get("event") == "setup"]
    accepted = [r for r in setups if not r.get("rejected")]
    rejected = [r for r in setups if r.get("rejected")]
    orders = [r for r in rows if r.get("event") == "order"]
    exits = [r for r in rows if _is_exit(r)]
    size_zeros = [r for r in rows if r.get("event") == "info" and r.get("message") == "size_zero"]

    reject_reasons = Counter(str(r.get("reject_reason") or "unknown") for r in rejected)
    exit_reasons = Counter(str(r.get("reason") or r.get("message") or "unknown") for r in exits)

    neg_struct = [
        r
        for r in exits
        if isinstance(r.get("pnl_pct"), (int, float))
        and float(r["pnl_pct"]) < 0
        and str(r.get("reason") or "") in ("distal_break", "structure_mss")
    ]
    pnls = [float(r["pnl_pct"]) for r in exits if isinstance(r.get("pnl_pct"), (int, float))]
    avg_pnl = sum(pnls) / len(pnls) if pnls else None

    by_sym_orders: dict[str, int] = Counter(str(r.get("symbol") or "?") for r in orders)
    by_sym_pnl: dict[str, list[float]] = defaultdict(list)
    for r in exits:
        if isinstance(r.get("pnl_pct"), (int, float)) and r.get("symbol"):
            by_sym_pnl[str(r["symbol"])].append(float(r["pnl_pct"]))

    weak_symbols = []
    for sym, pnllist in by_sym_pnl.items():
        if by_sym_orders.get(sym, 0) >= 3 and pnllist and (sum(pnllist) / len(pnllist)) < 0:
            weak_symbols.append(sym)

    size_zero_ratio = (len(size_zeros) / len(accepted)) if accepted else 0.0
    top_reject = reject_reasons.most_common(1)[0][0] if reject_reasons else None
    score_reject_dom = bool(
        top_reject and str(top_reject).startswith("score_below_threshold") and len(accepted) < 2
    )

    reasons: list[str] = []
    patch: dict[str, Any] = {}
    new_thr = thr
    new_notional = notional
    new_tp = tp

    # ≥3 negative structure exits → raise threshold
    if len(neg_struct) >= 3:
        new_thr = min(12, thr + 1)
        reasons.append(f"neg_structure_exits={len(neg_struct)} → threshold {thr}->{new_thr}")

    # Weak symbols → cut notional 20% (and bump threshold if not already)
    if weak_symbols:
        cut = max(0.005, notional * 0.8)
        if cut < new_notional:
            new_notional = cut
            reasons.append(
                f"weak_symbols={weak_symbols} → notional_pct {notional}->{new_notional}"
            )
        if new_thr == thr:
            new_thr = min(12, thr + 1)
            reasons.append(f"weak_symbols → threshold {thr}->{new_thr}")

    # Drop weak CFDs from universe (keep ≥2 registry names) — optional for full-universe training
    dropped_symbols: list[str] = []
    kept_symbols: list[str] | None = None
    if weak_symbols and current_symbols and drop_weak_symbols:
        weak_set = {str(s).upper() for s in weak_symbols}
        candidate = [s for s in current_symbols if s not in weak_set]
        try:
            from src.cfd_universe import filter_cfd_symbols

            ok, _bad = filter_cfd_symbols(candidate, assets)
        except Exception:
            ok = candidate
        if len(ok) >= 2 and ok != current_symbols:
            kept_symbols = ok
            dropped_symbols = [s for s in current_symbols if s not in set(ok)]
            patch["symbols"] = ok
            reasons.append(
                f"drop_weak_symbols={dropped_symbols} → keep {ok}"
            )
        elif weak_symbols:
            reasons.append(
                f"weak_symbols={weak_symbols} but keep universe (≥2 CFD floor)"
            )
    elif weak_symbols and not drop_weak_symbols:
        reasons.append(
            f"weak_symbols={weak_symbols} kept (drop_weak_symbols=off, full-universe training)"
        )

    # Many exits, avg pnl negative, sample ≥5 → cut take_profit
    if avg_pnl is not None and avg_pnl < 0 and len(pnls) >= 5:
        cut_tp = max(0.001, tp * 0.8)
        if cut_tp < new_tp:
            new_tp = cut_tp
            reasons.append(f"avg_exit_pnl={avg_pnl:.6f} n={len(pnls)} → tp {tp}->{new_tp}")

    # Too many score rejects and exits not losing → lower threshold
    if score_reject_dom and (avg_pnl is None or avg_pnl >= 0) and new_thr == thr:
        new_thr = max(6, thr - 1)
        if new_thr != thr:
            reasons.append(
                f"score_rejects_dominate accepted={len(accepted)} → threshold {thr}->{new_thr}"
            )

    # size_zero note only (no notional up by default per plan)
    if accepted and size_zero_ratio >= 0.2:
        reasons.append(
            f"size_zero_ratio={size_zero_ratio:.2f} (log only; no notional bump)"
        )

    if new_thr != thr:
        patch.setdefault("scoring", {})["threshold"] = new_thr
    if abs(new_notional - notional) > 1e-12:
        patch.setdefault("risk", {})["notional_pct"] = round(new_notional, 6)
    if abs(new_tp - tp) > 1e-12:
        patch.setdefault("exits", {})["take_profit_pct"] = round(new_tp, 6)

    evidence = {
        "setups": len(setups),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "orders": len(orders),
        "exits": len(exits),
        "size_zero": len(size_zeros),
        "size_zero_ratio": round(size_zero_ratio, 4),
        "neg_structure_exits": len(neg_struct),
        "avg_exit_pnl_pct": avg_pnl,
        "reject_reasons": dict(reject_reasons.most_common(12)),
        "exit_reasons": dict(exit_reasons.most_common(12)),
        "weak_symbols": weak_symbols,
        "dropped_symbols": dropped_symbols,
        "kept_symbols": kept_symbols,
        "reasons": reasons,
    }
    return {"evidence": evidence, "patch": patch, "has_patch": bool(patch)}
