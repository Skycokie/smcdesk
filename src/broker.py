"""Alpaca broker client with paper-default and live dual-lock."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.config import AppConfig
from src.models import Bar

logger = logging.getLogger(__name__)

PAPER_URL = "https://paper-api.alpaca.markets"
LIVE_URL = "https://api.alpaca.markets"


class LiveTradingBlocked(RuntimeError):
    """Raised when live mode is requested without both locks."""


class Broker:
    """Thin wrapper around alpaca-py TradingClient + StockHistoricalDataClient."""

    def __init__(self, config: AppConfig):
        self._load_dotenv()
        self.config = config
        self.mode = (config.mode or "paper").lower()
        self.feed = config.broker.preferred_feed
        self._trading = None
        self._data = None
        self._feed_warned = False

        if self.mode == "live":
            self._assert_live_allowed()
            base_url = config.broker.live_url or LIVE_URL
            paper = False
        else:
            self.mode = "paper"
            base_url = config.broker.paper_url or PAPER_URL
            paper = True

        key = (
            os.environ.get("APCA_API_KEY_ID")
            or os.environ.get("ALPACA_API_KEY_ID")
            or os.environ.get("ALPACA_API_KEY")
        )
        secret = (
            os.environ.get("APCA_API_SECRET_KEY")
            or os.environ.get("ALPACA_API_SECRET_KEY")
            or os.environ.get("ALPACA_API_SECRET")
        )
        if not key or not secret:
            raise RuntimeError(
                "Missing Alpaca credentials. Set APCA_API_KEY_ID and APCA_API_SECRET_KEY "
                "(or ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY in .env)."
            )

        from alpaca.trading.client import TradingClient
        from alpaca.data.historical import CryptoHistoricalDataClient, StockHistoricalDataClient

        self.venue = (config.venue or "stocks").lower()
        self._trading = TradingClient(key, secret, paper=paper, url_override=base_url)
        self._data = StockHistoricalDataClient(key, secret)
        self._crypto = CryptoHistoricalDataClient(key, secret) if self.venue == "crypto" else None
        self._key = key
        self._secret = secret
        logger.info(
            "Broker ready mode=%s venue=%s paper=%s feed=%s",
            self.mode,
            self.venue,
            paper,
            self.feed,
        )

    @staticmethod
    def _load_dotenv() -> None:
        """Best-effort load of project .env without requiring python-dotenv."""
        env_path = Path(__file__).resolve().parent.parent / ".env"
        if not env_path.exists():
            return
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                os.environ.setdefault(k, v)
        except OSError:
            pass

    @staticmethod
    def normalize_crypto_symbol(symbol: str) -> str:
        s = symbol.strip().upper().replace("-", "/")
        if "/" in s:
            return s
        if s.endswith("USDT") and len(s) > 4:
            return f"{s[:-4]}/USD"
        if s.endswith("USD") and len(s) > 3:
            return f"{s[:-3]}/USD"
        return s

    def _is_crypto(self) -> bool:
        return self.venue == "crypto"

    @staticmethod
    def round_px(price: float) -> float:
        from src.risk import round_price

        return round_price(price)

    @staticmethod
    def _assert_live_allowed() -> None:
        if os.environ.get("ALLOW_LIVE") != "1":
            raise LiveTradingBlocked(
                "Live trading blocked. Set mode=live in config AND ALLOW_LIVE=1 in the environment."
            )

    # ---- account / clock -------------------------------------------------

    def get_account(self) -> dict[str, Any]:
        acct = self._trading.get_account()
        return {
            "equity": float(acct.equity),
            "cash": float(acct.cash),
            "buying_power": float(acct.buying_power),
            "status": str(acct.status),
            "shorting_enabled": bool(acct.shorting_enabled),
            "trading_blocked": bool(acct.trading_blocked),
        }

    def get_clock(self) -> dict[str, Any]:
        clock = self._trading.get_clock()
        return {
            "is_open": bool(clock.is_open),
            "timestamp": clock.timestamp,
            "next_open": clock.next_open,
            "next_close": clock.next_close,
        }

    def get_positions(self) -> list[dict[str, Any]]:
        positions = self._trading.get_all_positions()
        return [
            {
                "symbol": p.symbol,
                "qty": float(p.qty),
                "side": str(p.side),
                "avg_entry_price": float(p.avg_entry_price),
                "market_value": float(p.market_value),
                "unrealized_pl": float(p.unrealized_pl),
            }
            for p in positions
        ]

    def get_open_orders(self) -> list[Any]:
        from alpaca.trading.requests import GetOrdersRequest
        from alpaca.trading.enums import QueryOrderStatus

        req = GetOrdersRequest(status=QueryOrderStatus.OPEN)
        return list(self._trading.get_orders(filter=req))

    # ---- market data -----------------------------------------------------

    def _bars_request(self, symbols: list[str], timeframe: str, start: datetime, end: datetime):
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
        from alpaca.data.enums import DataFeed

        tf_map = {
            "1Min": TimeFrame(1, TimeFrameUnit.Minute),
            "5Min": TimeFrame(5, TimeFrameUnit.Minute),
            "15Min": TimeFrame(15, TimeFrameUnit.Minute),
            "1Hour": TimeFrame(1, TimeFrameUnit.Hour),
            "1Day": TimeFrame(1, TimeFrameUnit.Day),
        }
        tf = tf_map.get(timeframe)
        if tf is None:
            raise ValueError(f"Unsupported timeframe: {timeframe}")

        feed_name = self.feed.lower()
        try:
            feed = DataFeed(feed_name)
        except Exception:
            feed = DataFeed.IEX

        from alpaca.data.enums import Adjustment

        return StockBarsRequest(
            symbol_or_symbols=symbols,
            timeframe=tf,
            start=start,
            end=end,
            feed=feed,
            adjustment=Adjustment.ALL,
        )

    def get_bars(
        self,
        symbol: str,
        timeframe: str,
        *,
        days: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 10000,
    ) -> list[Bar]:
        """Fetch OHLCV bars. Falls back from SIP to IEX on feed errors."""
        end = end or datetime.now(timezone.utc)
        if start is None:
            lookback = days if days is not None else self.config.broker.bar_lookback_days
            start = end - timedelta(days=lookback)

        if self._is_crypto():
            symbol = self.normalize_crypto_symbol(symbol)
            bars = self._fetch_crypto_bars([symbol], timeframe, start, end)
            return bars.get(symbol, [])[:limit]
        bars = self._fetch_bars([symbol], timeframe, start, end)
        return bars.get(symbol, [])[:limit]

    def get_bars_multi(
        self,
        symbols: list[str],
        timeframe: str,
        *,
        days: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> dict[str, list[Bar]]:
        end = end or datetime.now(timezone.utc)
        if start is None:
            lookback = days if days is not None else self.config.broker.bar_lookback_days
            start = end - timedelta(days=lookback)
        if self._is_crypto():
            symbols = [self.normalize_crypto_symbol(s) for s in symbols]
            return self._fetch_crypto_bars(symbols, timeframe, start, end)
        return self._fetch_bars(symbols, timeframe, start, end)

    def _fetch_bars(
        self,
        symbols: list[str],
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> dict[str, list[Bar]]:
        from alpaca.data.enums import DataFeed

        tried_fallback = False
        while True:
            try:
                req = self._bars_request(symbols, timeframe, start, end)
                raw = self._data.get_stock_bars(req)
                return self._normalize_bars(raw, symbols)
            except Exception as exc:
                msg = str(exc).lower()
                feed_issue = "sip" in msg or "subscription" in msg or "403" in msg or "unauthorized" in msg
                if self.feed.lower() == "sip" and feed_issue and not tried_fallback:
                    if not self._feed_warned:
                        logger.warning(
                            "SIP feed unavailable (%s); falling back to IEX. "
                            "1m bars may be incomplete for scalping.",
                            exc,
                        )
                        self._feed_warned = True
                    self.feed = "iex"
                    tried_fallback = True
                    continue
                raise

    def _timeframe(self, timeframe: str):
        from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

        tf_map = {
            "1Min": TimeFrame(1, TimeFrameUnit.Minute),
            "5Min": TimeFrame(5, TimeFrameUnit.Minute),
            "15Min": TimeFrame(15, TimeFrameUnit.Minute),
            "1Hour": TimeFrame(1, TimeFrameUnit.Hour),
            "1Day": TimeFrame(1, TimeFrameUnit.Day),
        }
        tf = tf_map.get(timeframe)
        if tf is None:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        return tf

    def _fetch_crypto_bars(
        self,
        symbols: list[str],
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> dict[str, list[Bar]]:
        from alpaca.data.enums import CryptoFeed
        from alpaca.data.requests import CryptoBarsRequest

        req = CryptoBarsRequest(
            symbol_or_symbols=symbols,
            timeframe=self._timeframe(timeframe),
            start=start,
            end=end,
        )
        raw = self._crypto.get_crypto_bars(req, feed=CryptoFeed.US)
        return self._normalize_bars(raw, symbols)

    @staticmethod
    def _normalize_bars(raw: Any, symbols: list[str]) -> dict[str, list[Bar]]:
        out: dict[str, list[Bar]] = {s: [] for s in symbols}
        # alpaca-py returns BarSet with .data dict or dict-like access
        data = getattr(raw, "data", None)
        if data is None:
            try:
                data = dict(raw)
            except Exception:
                data = {}

        for sym in symbols:
            series = data.get(sym, []) if isinstance(data, dict) else []
            for b in series:
                ts = b.timestamp
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                out[sym].append(
                    Bar(
                        timestamp=ts,
                        open=float(b.open),
                        high=float(b.high),
                        low=float(b.low),
                        close=float(b.close),
                        volume=float(getattr(b, "volume", 0) or 0),
                    )
                )
        return out

    def get_latest_quote(self, symbol: str) -> dict[str, float] | None:
        try:
            if self._is_crypto():
                return self._crypto_quote(self.normalize_crypto_symbol(symbol))
            return self._stock_quote(symbol)
        except Exception as exc:
            logger.warning("Quote fetch failed for %s: %s", symbol, exc)
            return None

    def _stock_quote(self, symbol: str) -> dict[str, float] | None:
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockLatestQuoteRequest

        try:
            feed = DataFeed(self.feed.lower())
        except Exception:
            feed = DataFeed.IEX
        req = StockLatestQuoteRequest(symbol_or_symbols=symbol, feed=feed)
        quotes = self._data.get_stock_latest_quote(req)
        return self._quote_from(quotes, symbol)

    def _crypto_quote(self, symbol: str) -> dict[str, float] | None:
        from alpaca.data.enums import CryptoFeed
        from alpaca.data.requests import CryptoLatestQuoteRequest

        req = CryptoLatestQuoteRequest(symbol_or_symbols=symbol)
        quotes = self._crypto.get_crypto_latest_quote(req, feed=CryptoFeed.US)
        return self._quote_from(quotes, symbol)

    @staticmethod
    def _quote_from(quotes: Any, symbol: str) -> dict[str, float] | None:
        q = quotes.get(symbol) if isinstance(quotes, dict) else getattr(quotes, symbol, None)
        if q is None and hasattr(quotes, "data"):
            q = quotes.data.get(symbol)
        if q is None:
            return None
        bid = float(q.bid_price or 0)
        ask = float(q.ask_price or 0)
        if bid <= 0 or ask <= 0:
            return None
        return {"bid": bid, "ask": ask, "spread": ask - bid, "mid": (bid + ask) / 2}

    # ---- orders ----------------------------------------------------------

    def place_bracket(
        self,
        *,
        symbol: str,
        side: str,
        qty: float,
        take_profit: float,
        stop_loss: float,
        client_order_id: str,
    ) -> Any:
        """Place a market bracket (stocks) or GTC crypto entry+protect. Idempotent via client_order_id."""
        from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest, StopLossRequest, TakeProfitRequest

        if self.mode != "paper" and self.mode != "live":
            raise LiveTradingBlocked(f"Unknown mode: {self.mode}")
        if self.mode == "live":
            self._assert_live_allowed()

        if self._is_crypto():
            symbol = self.normalize_crypto_symbol(symbol)
            client_order_id = client_order_id.replace("/", "-")

        order_side = OrderSide.BUY if side.lower() in ("buy", "long") else OrderSide.SELL

        existing = self.get_order_by_client_id(client_order_id)
        if existing is not None:
            logger.info("Order already exists client_order_id=%s id=%s", client_order_id, existing.id)
            return existing

        tif = TimeInForce.GTC if self._is_crypto() else TimeInForce.DAY
        tp = self.round_px(take_profit)
        sl = self.round_px(stop_loss)

        req = MarketOrderRequest(
            symbol=symbol,
            qty=qty if self._is_crypto() else int(qty),
            side=order_side,
            time_in_force=tif,
            order_class=OrderClass.BRACKET,
            take_profit=TakeProfitRequest(limit_price=tp),
            stop_loss=StopLossRequest(stop_price=sl),
            client_order_id=client_order_id,
        )
        try:
            order = self._trading.submit_order(req)
        except Exception as exc:
            if not self._is_crypto():
                raise
            logger.warning("Crypto bracket rejected (%s); market + OCO fallback", exc)
            order = self._crypto_market_then_oco(
                symbol=symbol,
                side=order_side,
                qty=float(qty),
                take_profit=tp,
                stop_loss=sl,
                client_order_id=client_order_id,
            )
        logger.info(
            "Order submitted %s %s qty=%s tp=%s sl=%s coid=%s",
            side,
            symbol,
            qty,
            tp,
            sl,
            client_order_id,
        )
        return order

    def _crypto_market_then_oco(
        self,
        *,
        symbol: str,
        side,
        qty: float,
        take_profit: float,
        stop_loss: float,
        client_order_id: str,
    ) -> Any:
        from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest, StopLossRequest, TakeProfitRequest

        entry = self._trading.submit_order(
            MarketOrderRequest(
                symbol=symbol,
                qty=qty,
                side=side,
                time_in_force=TimeInForce.GTC,
                client_order_id=client_order_id,
            )
        )
        exit_side = OrderSide.SELL if side == OrderSide.BUY else OrderSide.BUY
        protect = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=exit_side,
            time_in_force=TimeInForce.GTC,
            order_class=OrderClass.OCO,
            take_profit=TakeProfitRequest(limit_price=take_profit),
            stop_loss=StopLossRequest(stop_price=stop_loss),
            client_order_id=f"{client_order_id}-oco",
        )
        try:
            self._trading.submit_order(protect)
        except Exception as exc:
            logger.error("Protective OCO failed after entry %s: %s", client_order_id, exc)
        return entry

    def place_market(
        self,
        *,
        symbol: str,
        side: str,
        qty: float,
        client_order_id: str,
    ) -> Any:
        """Simple market order — no bracket SL/TP. Idempotent via client_order_id."""
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest

        if self.mode == "live":
            self._assert_live_allowed()

        if self._is_crypto():
            symbol = self.normalize_crypto_symbol(symbol)
            client_order_id = client_order_id.replace("/", "-")

        existing = self.get_order_by_client_id(client_order_id)
        if existing is not None:
            logger.info("Order already exists client_order_id=%s id=%s", client_order_id, existing.id)
            return existing

        order_side = OrderSide.BUY if side.lower() in ("buy", "long") else OrderSide.SELL
        tif = TimeInForce.GTC if self._is_crypto() else TimeInForce.DAY
        req = MarketOrderRequest(
            symbol=symbol,
            qty=qty if self._is_crypto() else int(qty),
            side=order_side,
            time_in_force=tif,
            client_order_id=client_order_id,
        )
        order = self._trading.submit_order(req)
        logger.info(
            "Market submitted %s %s qty=%s coid=%s",
            side,
            symbol,
            qty,
            client_order_id,
        )
        return order

    def get_order_by_client_id(self, client_order_id: str) -> Any | None:
        try:
            return self._trading.get_order_by_client_id(client_order_id)
        except Exception:
            return None

    def close_position(self, symbol: str) -> Any:
        if self.mode == "live":
            self._assert_live_allowed()
        if self._is_crypto():
            symbol = self.normalize_crypto_symbol(symbol)
        return self._trading.close_position(symbol)

    def close_all_positions(self) -> Any:
        if self.mode == "live":
            self._assert_live_allowed()
        return self._trading.close_all_positions(cancel_orders=True)

    def cancel_all_orders(self) -> Any:
        if self.mode == "live":
            self._assert_live_allowed()
        return self._trading.cancel_orders()
