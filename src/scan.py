"""SMC scan on Alpaca crypto/stocks or HTX. No orders."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import AppConfig, load_config
from src.engine import analyze_symbol, resample_bars
from src.journal import Journal
from src.models import Bar, SetupCandidate
from src.risk import adapt_for_price
from src.session import to_et

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("scan")


def candidate_row(c: SetupCandidate) -> dict:
    et = to_et(c.timestamp)
    return {
        "symbol": c.symbol.upper(),
        "side": c.side.value,
        "score": c.score,
        "rr": round(c.rr, 2),
        "entry": c.entry,
        "stop": c.stop,
        "target": c.target,
        "time_et": et.strftime("%Y-%m-%d %H:%M"),
        "reasons": ",".join(c.reasons),
        "rejected": c.rejected,
        "reject_reason": c.reject_reason,
        "live": False,
    }


def _load_bars(cfg: AppConfig, symbol: str) -> tuple[list[Bar], list[Bar], list[Bar], float | None]:
    venue = (cfg.venue or "stocks").lower()
    if venue == "htx":
        from src.htx import fetch_klines, fetch_ticker

        bars_1m = fetch_klines(symbol, "1Min", size=800)
        try:
            bars_5m = fetch_klines(symbol, "5Min", size=500)
        except Exception:
            bars_5m = resample_bars(bars_1m, 5)
        try:
            bars_15m = fetch_klines(symbol, "15Min", size=400)
        except Exception:
            bars_15m = resample_bars(bars_1m, 15)
        spread = None
        try:
            ticker = fetch_ticker(symbol)
            spread = ticker["spread"] if ticker else None
        except Exception:
            pass
        return bars_1m, bars_5m, bars_15m, spread

    from src.broker import Broker

    broker = _load_bars.broker if getattr(_load_bars, "broker", None) else Broker(cfg)
    _load_bars.broker = broker
    days = cfg.broker.bar_lookback_days
    bars_1m = broker.get_bars(symbol, "1Min", days=days)
    bars_5m = broker.get_bars(symbol, "5Min", days=days)
    bars_15m = broker.get_bars(symbol, "15Min", days=days)
    quote = broker.get_latest_quote(symbol)
    spread = quote["spread"] if quote else None
    return bars_1m, bars_5m, bars_15m, spread


def scan_symbol(
    cfg: AppConfig,
    symbol: str,
    *,
    lookback_minutes: int,
    journal: Journal | None,
) -> dict:
    logger.info("%s %s — fetching bars", cfg.venue, symbol)
    bars_1m, bars_5m, bars_15m, spread = _load_bars(cfg, symbol)
    if len(bars_1m) < 80:
        return {"symbol": symbol, "error": f"only {len(bars_1m)} 1m bars", "accepted": [], "live": None}

    last_price = bars_1m[-1].close
    local_cfg = adapt_for_price(cfg, last_price)
    warm = 80
    start = max(warm, len(bars_1m) - lookback_minutes)
    accepted: list[dict] = []
    live: dict | None = None
    scanned = 0

    for i in range(start, len(bars_1m)):
        ts = bars_1m[i].timestamp
        window_1m = bars_1m[max(0, i - 390) : i + 1]
        window_5m = [b for b in bars_5m if b.timestamp <= ts][-200:]
        window_15m = [b for b in bars_15m if b.timestamp <= ts][-120:]
        if len(window_5m) < 20 or len(window_15m) < 10:
            continue
        scanned += 1
        cands = analyze_symbol(
            cfg=local_cfg,
            symbol=symbol,
            bars_15m=window_15m,
            bars_5m=window_5m,
            bars_1m=window_1m[-120:],
            spread=spread,
        )
        is_last = i == len(bars_1m) - 1
        for c in cands:
            row = candidate_row(c)
            row["live"] = is_last
            if journal:
                journal.log_setup(c)
            if is_last:
                live = row
            if not c.rejected:
                accepted.append(row)
                logger.info(
                    "ACCEPT %s %s score=%s rr=%.2f entry=%s stop=%s tp=%s @ %s %s",
                    c.side.value,
                    symbol,
                    c.score,
                    c.rr,
                    c.entry,
                    c.stop,
                    c.target,
                    row["time_et"],
                    row["reasons"],
                )

    return {
        "symbol": symbol,
        "last_price": last_price,
        "spread": spread,
        "scanned": scanned,
        "accepted": accepted,
        "live": live,
        "error": None,
    }


def run_scan(
    *,
    config_path: str | None = None,
    symbols: list[str] | None = None,
    lookback_minutes: int = 180,
) -> dict:
    cfg = load_config(config_path)
    _load_bars.broker = None
    syms = symbols or cfg.symbols
    journal = Journal(cfg.journal.path)
    results = []
    live_hits = []
    recent_hits = []
    for sym in syms:
        try:
            one = scan_symbol(cfg, sym, lookback_minutes=lookback_minutes, journal=journal)
        except Exception as exc:
            logger.exception("Scan failed for %s", sym)
            one = {"symbol": sym, "error": str(exc), "accepted": [], "live": None}
        results.append(one)
        if one.get("live") and not one["live"].get("rejected"):
            live_hits.append(one["live"])
        recent_hits.extend(one.get("accepted") or [])

    summary = {
        "venue": cfg.venue,
        "mode": cfg.mode,
        "lookback_minutes": lookback_minutes,
        "symbols": [s.upper() for s in syms],
        "live_now": live_hits,
        "recent_accepted": sorted(recent_hits, key=lambda r: r["score"], reverse=True),
        "results": [
            {k: v for k, v in r.items() if k != "accepted"}
            | {"accepted_count": len(r.get("accepted") or [])}
            for r in results
        ],
    }
    out_name = "crypto_scan.json" if cfg.venue == "crypto" else "scan.json"
    out = ROOT / "data" / out_name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, default=str, indent=2), encoding="utf-8")
    journal.log_info("scan_complete", venue=cfg.venue, live=len(live_hits), recent=len(recent_hits))
    return {**summary, "_accepted": recent_hits}


def _print_table(summary: dict) -> None:
    print(f"\n=== {summary['venue'].upper()} SMC scan ({summary.get('mode')}) ===")
    print(f"pairs: {', '.join(summary['symbols'])}  lookback={summary['lookback_minutes']}m")
    live = summary["live_now"]
    if live:
        print("\nLIVE (last closed 1m):")
        for r in live:
            print(
                f"  {r['side'].upper():5} {r['symbol']:12} score={r['score']:2} "
                f"rr={r['rr']:<5} entry={r['entry']} stop={r['stop']} tp={r['target']}  {r['reasons']}"
            )
    else:
        print("\nLIVE: no accepted setup on the last 1m close.")

    recent = summary["recent_accepted"][:25]
    print(f"\nRecent accepted ({len(summary['recent_accepted'])} total, showing {len(recent)}):")
    if not recent:
        print("  none")
        return
    for r in recent:
        flag = " *" if r.get("live") else "  "
        print(
            f"{flag}{r['time_et']}  {r['side'].upper():5} {r['symbol']:12} "
            f"score={r['score']:2} rr={r['rr']:<5} {r['reasons']}"
        )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="SMC scan (no orders)")
    p.add_argument("--config", default=str(ROOT / "config.alpaca-crypto.yaml"))
    p.add_argument("--symbols", default=None, help="Comma-separated symbols")
    p.add_argument("--lookback", type=int, default=180)
    args = p.parse_args(argv)
    symbols = [s.strip() for s in args.symbols.split(",")] if args.symbols else None
    summary = run_scan(config_path=args.config, symbols=symbols, lookback_minutes=args.lookback)
    _print_table(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
