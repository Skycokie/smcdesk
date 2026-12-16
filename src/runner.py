"""Paper runner — scalp soft exits or stock brackets."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.assetflow import apply_profile, compute_flow, load_registry, position_size_lots
from src.broker import LiveTradingBlocked
from src.broker_pepperstone import create_broker
from src.cfd_universe import filter_cfd_symbols
from src.config import load_config
from src.engine import analyze_symbol
from src.exits import structure_invalidated, take_profit_hit
from src.journal import Journal
from src.models import Side
from src.risk import OpenTradeMeta, RiskState, adapt_for_price, position_size, position_size_fractional
from src.session import is_flatten_time, is_rth_entry_window

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("runner")


def _now_et(tz_name: str) -> datetime:
    return datetime.now(ZoneInfo(tz_name))


def _is_scalp(cfg) -> bool:
    return getattr(cfg, "exits", None) is not None and cfg.exits.mode == "scalp"


def _mark_price(quote: dict | None, bars_1m) -> float | None:
    if quote and quote.get("mid"):
        return float(quote["mid"])
    if quote and quote.get("bid") and quote.get("ask"):
        return (float(quote["bid"]) + float(quote["ask"])) / 2
    if bars_1m:
        return float(bars_1m[-1].close)
    return None


_FLAT_POLLS_TO_CLEAR = 3


def manage_open_scalp(broker, cfg, journal: Journal, risk: RiskState) -> bool:
    """
    Soft-manage open scalp position. Returns True if still in a position (or just closed).
    When True and position still open, caller should not open a new trade.
    """
    positions = broker.get_positions()
    if not positions:
        # Fill lag: keep local meta for a few polls so we do not orphan / re-enter.
        if risk.open_trade is not None:
            risk.flat_polls += 1
            if risk.flat_polls < _FLAT_POLLS_TO_CLEAR:
                logger.debug(
                    "Empty reconcile %s/%s — keeping open_trade %s",
                    risk.flat_polls,
                    _FLAT_POLLS_TO_CLEAR,
                    risk.open_trade.symbol,
                )
                return True
            logger.info(
                "Clearing open_trade after %s empty reconciles (%s)",
                risk.flat_polls,
                risk.open_trade.symbol,
            )
            risk.open_trade = None
            risk.flat_polls = 0
        return False

    risk.flat_polls = 0

    # Prefer tracked symbol; else first position (preserve zone meta when possible)
    meta = risk.open_trade
    pos = None
    norm = getattr(broker, "normalize_crypto_symbol", lambda s: s.upper().replace("/", ""))
    if meta:
        for p in positions:
            if norm(p["symbol"]) == norm(meta.symbol):
                pos = p
                break
    if pos is None:
        pos = positions[0]
        if meta is None or norm(meta.symbol) != norm(pos["symbol"]):
            risk.open_trade = OpenTradeMeta(
                symbol=pos["symbol"],
                side="long" if float(pos["qty"]) > 0 else "short",
                entry=float(pos["avg_entry_price"]),
                qty=abs(float(pos["qty"])),
                zone_top=meta.zone_top if meta else None,
                zone_bottom=meta.zone_bottom if meta else None,
                client_order_id=meta.client_order_id if meta else None,
            )
            meta = risk.open_trade

    symbol = meta.symbol
    side = Side.LONG if meta.side == "long" else Side.SHORT
    bars_1m = broker.get_bars(symbol, cfg.timeframes.trigger, days=cfg.broker.bar_lookback_days)
    bars_5m = broker.get_bars(symbol, cfg.timeframes.setup, days=cfg.broker.bar_lookback_days)
    quote = broker.get_latest_quote(symbol)
    mark = _mark_price(quote, bars_1m)
    if mark is None:
        return True

    # Take profit (medium scalp)
    if take_profit_hit(
        side=side,
        entry=meta.entry,
        mark=mark,
        take_profit_pct=cfg.exits.take_profit_pct,
    ):
        pnl_pct = (mark - meta.entry) / meta.entry if side == Side.LONG else (meta.entry - mark) / meta.entry
        logger.info(
            "EXIT take_profit %s entry=%.6g mark=%.6g pnl≈%.3f%%",
            symbol,
            meta.entry,
            mark,
            pnl_pct * 100,
        )
        try:
            broker.close_position(symbol)
            journal.log_info(
                "exit",
                reason="take_profit",
                symbol=symbol,
                entry=meta.entry,
                mark=mark,
                pnl_pct=pnl_pct,
            )
        except Exception as exc:
            logger.exception("Close failed: %s", exc)
            journal.log_info("exit_error", error=str(exc), symbol=symbol)
        risk.open_trade = None
        risk.flat_polls = 0
        return False

    # Structure invalidation
    reason = structure_invalidated(
        side=side,
        bars_5m=bars_5m,
        bars_1m=bars_1m,
        zone_top=meta.zone_top,
        zone_bottom=meta.zone_bottom,
    )
    if reason:
        pnl_pct = (mark - meta.entry) / meta.entry if side == Side.LONG else (meta.entry - mark) / meta.entry
        logger.info(
            "EXIT %s %s entry=%.6g mark=%.6g pnl≈%.3f%%",
            reason,
            symbol,
            meta.entry,
            mark,
            pnl_pct * 100,
        )
        try:
            broker.close_position(symbol)
            journal.log_info(
                "exit",
                reason=reason,
                symbol=symbol,
                entry=meta.entry,
                mark=mark,
                pnl_pct=pnl_pct,
            )
        except Exception as exc:
            logger.exception("Close failed: %s", exc)
            journal.log_info("exit_error", error=str(exc), symbol=symbol)
        risk.open_trade = None
        risk.flat_polls = 0
        return False

    logger.debug("HOLD %s mark=%.6g entry=%.6g", symbol, mark, meta.entry)
    return True


def run_once(broker, cfg, journal: Journal, risk: RiskState) -> None:
    account = broker.get_account()
    equity = float(account["equity"])
    clock = broker.get_clock()
    now = _now_et(cfg.session.timezone)

    risk.roll_day(now.date(), equity)
    risk.update_halt(cfg.risk.daily_halt_pct, current_equity=equity)

    venue = (cfg.venue or "pepperstone").lower()
    if venue != "pepperstone":
        logger.error("Runner refused venue=%s — Pepperstone CFD only", venue)
        journal.log_info("venue_refused", venue=venue)
        return
    pepperstone = True
    crypto = False
    scalp = _is_scalp(cfg)
    registry = load_registry(cfg.assets_path) if cfg.assets_path else None
    ok_syms, bad_syms = filter_cfd_symbols(list(cfg.symbols), cfg.assets_path)
    if bad_syms:
        logger.warning("Skipping non-CFD symbols (not in AssetFlow registry): %s", bad_syms)
        journal.log_info("symbols_skipped_not_cfd", symbols=bad_syms)
    if not ok_syms:
        logger.error("No Pepperstone CFD symbols left to trade")
        journal.log_info("no_cfd_symbols")
        return
    # Restrict this poll to registry CFDs only
    cfg = cfg.model_copy(update={"symbols": ok_syms})

    if risk.halted:
        logger.warning("Daily halt active — no new entries")
        journal.log_info("daily_halt", equity=equity, pnl=risk.realized_pnl)
        # Still allow soft exits while halted
        if scalp:
            manage_open_scalp(broker, cfg, journal, risk)
        return

    if not crypto and not pepperstone and not clock.get("is_open"):
        logger.info("Market closed")
        return
    if pepperstone and not clock.get("is_open"):
        logger.info("CFD market closed (weekend)")
        return

    if cfg.session.flatten and is_flatten_time(now, cfg.session):
        positions = broker.get_positions()
        if positions:
            logger.info("Flatten time — closing %d positions", len(positions))
            broker.cancel_all_orders()
            broker.close_all_positions()
            risk.open_trade = None
            risk.flat_polls = 0
            journal.log_info("flatten", count=len(positions))
        return

    if not is_rth_entry_window(now, cfg.session):
        logger.debug("Outside entry window")
        return

    # Soft-exit management first
    if scalp and manage_open_scalp(broker, cfg, journal, risk):
        return

    positions = broker.get_positions()
    # Local open_trade counts as open (covers fill lag before reconcile shows the position)
    has_open = (
        risk.open_trade is not None
        or len(positions) >= cfg.risk.max_open_positions
    )
    if has_open:
        return

    if equity <= 0:
        journal.log_info("equity_unavailable", equity=equity)
        logger.warning("Equity unavailable (%.2f) — skipping entries this poll", equity)
        return

    open_symbols = {
        getattr(broker, "normalize_crypto_symbol", lambda s: s.upper().replace("/", ""))(p["symbol"])
        for p in positions
    }

    for symbol in cfg.symbols:
        if has_open:
            break

        bars_1m = broker.get_bars(symbol, cfg.timeframes.trigger, days=cfg.broker.bar_lookback_days)
        bars_5m = broker.get_bars(symbol, cfg.timeframes.setup, days=cfg.broker.bar_lookback_days)
        bars_15m = broker.get_bars(symbol, cfg.timeframes.bias, days=cfg.broker.bar_lookback_days)

        quote = broker.get_latest_quote(symbol)
        spread = quote["spread"] if quote else None
        last_px = bars_1m[-1].close if bars_1m else 0.0

        if pepperstone and registry is not None:
            profile = registry.get(symbol, last_px)
            local_cfg = apply_profile(cfg, profile, last_px)
            flow = compute_flow(symbol, bars_1m, profile)
        elif crypto:
            local_cfg = adapt_for_price(cfg, last_px)
            flow = None
        else:
            local_cfg = cfg
            flow = None

        candidates = analyze_symbol(
            cfg=local_cfg,
            symbol=symbol,
            bars_15m=bars_15m,
            bars_5m=bars_5m,
            bars_1m=bars_1m,
            spread=spread,
            has_open_position=has_open,
            daily_halted=risk.halted,
            trades_today=risk.trades_today,
            traded_ids=risk.traded_ids,
        )

        for c in candidates:
            if flow is not None:
                aligned = (
                    flow.aligned_long
                    if c.side == Side.LONG
                    else flow.aligned_short
                )
                if aligned and getattr(cfg.scoring.weights, "flow_aligned", 0):
                    c.score += cfg.scoring.weights.flow_aligned
                    if "flow_aligned" not in c.reasons:
                        c.reasons.append("flow_aligned")
                    # re-check threshold if previously rejected only on score
                    if (
                        c.rejected
                        and c.reject_reason
                        and str(c.reject_reason).startswith("score_below_threshold")
                        and c.score >= cfg.scoring.threshold
                    ):
                        c.rejected = False
                        c.reject_reason = None

            journal.log_setup(c)
            if c.rejected:
                logger.info(
                    "Reject %s %s: %s (score=%s)",
                    c.side.value,
                    symbol,
                    c.reject_reason,
                    c.score,
                )
                continue

            if pepperstone and registry is not None:
                profile = registry.get(symbol, c.entry)
                qty = position_size_lots(
                    equity=equity,
                    entry=c.entry,
                    profile=profile,
                    notional_pct=cfg.risk.notional_pct or 0.02,
                    stop=c.stop,
                    per_trade_pct=cfg.risk.per_trade_pct,
                )
            elif crypto:
                qty = position_size_fractional(
                    equity=equity,
                    entry=c.entry,
                    stop=c.stop,
                    per_trade_pct=cfg.risk.per_trade_pct,
                    qty_decimals=cfg.risk.qty_decimals or 6,
                    min_notional=cfg.risk.min_notional,
                    notional_pct=cfg.risk.notional_pct or 0.0,
                )
            else:
                qty = position_size(
                    equity=equity,
                    entry=c.entry,
                    stop=c.stop,
                    per_trade_pct=cfg.risk.per_trade_pct,
                )
            if qty <= 0:
                journal.log_info("size_zero", symbol=symbol, entry=c.entry, stop=c.stop)
                continue

            side = "buy" if c.side.value == "long" else "sell"
            coid = c.client_order_id or f"smc-{symbol.replace('/', '-')}-{int(time.time())}"
            if coid in risk.traded_ids:
                logger.info("Skip duplicate client_order_id %s", coid)
                continue
            sym_key = getattr(broker, "normalize_crypto_symbol", lambda s: s.upper().replace("/", ""))(
                symbol
            )
            if sym_key in open_symbols:
                logger.info("Skip %s — broker already has position", symbol)
                has_open = True
                break

            try:
                if scalp:
                    order = broker.place_market(
                        symbol=symbol,
                        side=side,
                        qty=qty,
                        client_order_id=coid,
                    )
                    risk.open_trade = OpenTradeMeta(
                        symbol=symbol,
                        side=c.side.value,
                        entry=c.entry,
                        qty=float(qty),
                        zone_top=c.zone_top,
                        zone_bottom=c.zone_bottom,
                        client_order_id=coid,
                    )
                    risk.flat_polls = 0
                else:
                    order = broker.place_bracket(
                        symbol=symbol,
                        side=side,
                        qty=qty,
                        take_profit=c.target,
                        stop_loss=c.stop,
                        client_order_id=coid,
                    )
                risk.register_fill(coid)
                has_open = True
                open_symbols.add(sym_key)
                if isinstance(order, dict):
                    order_id = str(order.get("id") or "")
                else:
                    order_id = str(getattr(order, "id", "") or "")
                journal.log_order(
                    symbol=symbol,
                    side=side,
                    qty=qty,
                    entry=c.entry,
                    stop=c.stop if not scalp else None,
                    target=c.target if not scalp else c.entry * (1 + cfg.exits.take_profit_pct),
                    score=c.score,
                    order_id=order_id,
                    client_order_id=coid,
                    mode=broker.mode,
                    exit_mode=cfg.exits.mode if scalp else "bracket",
                )
                logger.info(
                    "ORDER %s %s qty=%s score=%s mode=%s",
                    side,
                    symbol,
                    qty,
                    c.score,
                    "scalp" if scalp else "bracket",
                )
            except Exception as exc:
                logger.exception("Order failed: %s", exc)
                journal.log_info("order_error", error=str(exc), symbol=symbol)


def run_loop(
    poll_seconds: int = 15,
    config_path: str | None = None,
    broker=None,
) -> None:
    cfg = load_config(config_path)
    if broker is None:
        try:
            broker = create_broker(cfg)
        except LiveTradingBlocked as exc:
            logger.error("%s", exc)
            raise SystemExit(2) from exc

    journal = Journal(cfg.journal.path)
    risk = RiskState()
    journal.log_info(
        "runner_start",
        mode=broker.mode,
        symbols=cfg.symbols,
        exit_mode=getattr(cfg.exits, "mode", "bracket"),
        venue=cfg.venue,
    )

    logger.info(
        "Paper runner started mode=%s venue=%s exits=%s symbols=%s",
        broker.mode,
        cfg.venue,
        getattr(cfg.exits, "mode", "bracket"),
        cfg.symbols,
    )
    while True:
        try:
            run_once(broker, cfg, journal, risk)
        except KeyboardInterrupt:
            logger.info("Stopped by user")
            break
        except Exception:
            logger.exception("Loop error")
        time.sleep(poll_seconds)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="SMC Pepperstone CFD paper trading runner")
    p.add_argument("--config", default=None, help="Defaults to config.pepperstone.yaml")
    p.add_argument("--once", action="store_true", help="Single evaluation pass")
    p.add_argument("--poll", type=int, default=15, help="Seconds between loops")
    args = p.parse_args(argv)

    cfg = load_config(args.config)
    ok_syms, bad_syms = filter_cfd_symbols(list(cfg.symbols), cfg.assets_path)
    if bad_syms:
        logger.warning("Config symbols not in CFD registry (ignored): %s", bad_syms)
    if not ok_syms:
        logger.error("No valid Pepperstone CFD symbols in config")
        return 1
    cfg = cfg.model_copy(update={"symbols": ok_syms})

    try:
        broker = create_broker(cfg)
    except LiveTradingBlocked as exc:
        logger.error("%s", exc)
        return 2
    except ValueError as exc:
        logger.error("%s", exc)
        return 2

    journal = Journal(cfg.journal.path)
    risk = RiskState()

    if args.once:
        run_once(broker, cfg, journal, risk)
        return 0

    # Reuse the same broker — Twisted reactor can only start once per process
    run_loop(poll_seconds=args.poll, config_path=args.config, broker=broker)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
