"""Bar-by-bar historical replay — scores setups, places no orders."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Allow `python -m src.replay` from project root
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bars_io import load_cached_bars
from src.config import load_config
from src.engine import analyze_symbol, resample_bars
from src.journal import Journal
from src.session import is_rth_bar, to_et

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("replay")


def run_replay(
    *,
    days: int = 5,
    config_path: str | None = None,
    symbols: list[str] | None = None,
    cache_dir: str | None = None,
) -> dict:
    cfg = load_config(config_path)
    journal = Journal(cfg.journal.path)
    broker = None
    if not cache_dir:
        from src.broker import Broker

        broker = Broker(cfg)
    syms = symbols or cfg.symbols

    stats = {"scanned": 0, "candidates": 0, "accepted": 0, "rejected": 0, "by_symbol": {}}

    for symbol in syms:
        logger.info("Loading 1m bars for %s (%s)...", symbol, "cache" if cache_dir else f"{days}d")
        if cache_dir:
            bars_1m = load_cached_bars(cache_dir, symbol, "1Min")
        else:
            bars_1m = broker.get_bars(symbol, "1Min", days=days)
        bars_1m = [b for b in bars_1m if is_rth_bar(b.timestamp, cfg.session)]
        if len(bars_1m) < 50:
            logger.warning("%s: only %d RTH 1m bars — skipping", symbol, len(bars_1m))
            continue

        # Prefer native higher TF; fall back to resample
        bars_5m_full: list = []
        bars_15m_full: list = []
        try:
            if cache_dir:
                bars_5m_full = load_cached_bars(cache_dir, symbol, "5Min")
            else:
                bars_5m_full = broker.get_bars(symbol, "5Min", days=days)
            bars_5m_full = [b for b in bars_5m_full if is_rth_bar(b.timestamp, cfg.session)]
        except Exception:
            bars_5m_full = []
        try:
            if cache_dir:
                bars_15m_full = load_cached_bars(cache_dir, symbol, "15Min")
            else:
                bars_15m_full = broker.get_bars(symbol, "15Min", days=days)
            bars_15m_full = [b for b in bars_15m_full if is_rth_bar(b.timestamp, cfg.session)]
        except Exception:
            bars_15m_full = []

        accepted = 0
        rejected = 0
        # Walk 1m bars; need warm-up. Cap windows for speed.
        warm = 80
        for i in range(warm, len(bars_1m)):
            window_1m = bars_1m[max(0, i - 390) : i + 1]
            ts = bars_1m[i].timestamp

            if bars_5m_full:
                window_5m = [b for b in bars_5m_full if b.timestamp <= ts][-200:]
            else:
                window_5m = resample_bars(window_1m, 5)

            if bars_15m_full:
                window_15m = [b for b in bars_15m_full if b.timestamp <= ts][-120:]
            else:
                window_15m = resample_bars(window_1m, 15)

            if len(window_5m) < 20 or len(window_15m) < 10:
                continue

            stats["scanned"] += 1
            candidates = analyze_symbol(
                cfg=cfg,
                symbol=symbol,
                bars_15m=window_15m,
                bars_5m=window_5m,
                bars_1m=window_1m[-120:],
                spread=0.01,  # assume tight ETF spread in replay
                has_open_position=False,
                daily_halted=False,
                trades_today=0,
            )
            for c in candidates:
                stats["candidates"] += 1
                journal.log_setup(c)
                if c.rejected:
                    rejected += 1
                    stats["rejected"] += 1
                else:
                    accepted += 1
                    stats["accepted"] += 1
                    et = to_et(c.timestamp)
                    logger.info(
                        "ACCEPT %s %s score=%s rr=%.2f entry=%.2f stop=%.2f tp=%.2f @ %s reasons=%s",
                        c.side.value,
                        symbol,
                        c.score,
                        c.rr,
                        c.entry,
                        c.stop,
                        c.target,
                        et.strftime("%Y-%m-%d %H:%M"),
                        ",".join(c.reasons),
                    )

        stats["by_symbol"][symbol] = {"accepted": accepted, "rejected": rejected}
        logger.info("%s replay done: accepted=%d rejected=%d", symbol, accepted, rejected)

    journal.log_info("replay_complete", **stats)
    return stats


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="SMC setup replay (no orders)")
    p.add_argument("--days", type=int, default=5)
    p.add_argument("--config", default=None)
    p.add_argument("--symbols", default=None, help="Comma-separated override")
    p.add_argument("--cache-dir", default=None, help="Use local JSON bars instead of Alpaca API")
    args = p.parse_args(argv)
    symbols = [s.strip().upper() for s in args.symbols.split(",")] if args.symbols else None
    stats = run_replay(
        days=args.days,
        config_path=args.config,
        symbols=symbols,
        cache_dir=args.cache_dir,
    )
    print(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
