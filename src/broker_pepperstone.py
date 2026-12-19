"""Pepperstone CFD broker via cTrader Open API (demo/live)."""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from src.broker import LiveTradingBlocked
from src.config import AppConfig
from src.models import Bar

logger = logging.getLogger(__name__)

# cTrader trendbar prices are absolute * 1e5
_TRENDBAR_SCALE = 100_000.0
# Order volume: 100 units = 1.00 lot
_VOLUME_SCALE = 100


def _raise_if_oa_error(res: Any) -> Any:
    """cTrader often returns ProtoOAErrorRes on the same deferred path."""
    name = type(res).__name__
    if name == "ProtoOAErrorRes":
        code = getattr(res, "errorCode", "?")
        desc = getattr(res, "description", "") or getattr(res, "errorCode", "")
        raise RuntimeError(f"cTrader API error {code}: {desc}")
    return res


def _load_dotenv() -> None:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            os.environ.setdefault(k, v)
    except OSError:
        pass


class _CtraderTransport:
    """
    Sync façade over Twisted cTrader Client.
    Injectable for tests via PepperstoneBroker(transport=...).
    """

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        access_token: str,
        account_id: int,
        demo: bool = True,
        connect_timeout: float = 60.0,
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.access_token = access_token
        self.account_id = account_id
        self.demo = demo
        self.connect_timeout = connect_timeout

        self._client = None
        self._reactor = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._error: Exception | None = None
        self._lock = threading.Lock()
        self._pending: dict[int, tuple[threading.Event, list]] = {}
        self._client_msg_id = 0
        self._connected = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run_reactor, name="ctrader-reactor", daemon=True)
        self._thread.start()
        if not self._ready.wait(self.connect_timeout):
            raise TimeoutError("cTrader connection timed out")
        if self._error:
            raise self._error

    def stop(self) -> None:
        if self._reactor and self._connected:
            try:
                self._reactor.callFromThread(self._reactor.stop)
            except Exception:
                pass
        self._connected = False

    def _run_reactor(self) -> None:
        try:
            from ctrader_open_api import Client, EndPoints, Protobuf, TcpProtocol
            from ctrader_open_api.messages.OpenApiCommonMessages_pb2 import ProtoHeartbeatEvent
            from ctrader_open_api.messages.OpenApiMessages_pb2 import ProtoOAApplicationAuthReq
            from twisted.internet import reactor

            host = EndPoints.PROTOBUF_DEMO_HOST if self.demo else EndPoints.PROTOBUF_LIVE_HOST
            client = Client(host, EndPoints.PROTOBUF_PORT, TcpProtocol)
            self._client = client
            self._reactor = reactor

            def on_error(failure):
                self._error = Exception(str(failure))
                self._ready.set()

            def on_app_auth(_result):
                # Account auth is done by PepperstoneBroker after resolving ctidTraderAccountId
                self._connected = True
                self._ready.set()

            def on_connected(client_connected):  # noqa: ARG001
                req = ProtoOAApplicationAuthReq()
                req.clientId = self.client_id
                req.clientSecret = self.client_secret
                d = client.send(req, responseTimeoutInSeconds=30)
                d.addCallbacks(on_app_auth, on_error)

            def on_message_received(_client, message):  # noqa: ARG001
                # Heartbeats / push events; request/response matched via deferreds in send()
                try:
                    if message.payloadType == ProtoHeartbeatEvent().payloadType:
                        return
                except Exception:
                    pass

            def on_disconnected(_client, reason):  # noqa: ARG001
                self._connected = False
                logger.warning("cTrader disconnected: %s", reason)

            client.setConnectedCallback(on_connected)
            client.setDisconnectedCallback(on_disconnected)
            client.setMessageReceivedCallback(on_message_received)
            client.startService()
            if not reactor.running:
                reactor.run(installSignalHandlers=False)
        except Exception as exc:
            self._error = exc
            self._ready.set()

    def send(self, message: Any, timeout: float = 30.0) -> Any:
        """Send protobuf request from a non-reactor thread; return extracted payload."""
        if not self._ready.is_set() or self._client is None or self._reactor is None:
            raise RuntimeError("cTrader transport not connected")
        if not self._connected:
            raise RuntimeError("cTrader disconnected")

        from ctrader_open_api import Protobuf

        box: dict[str, Any] = {"result": None, "error": None}
        done = threading.Event()

        def _do_send():
            d = self._client.send(message, responseTimeoutInSeconds=max(5, int(timeout)))

            def ok(res):
                try:
                    box["result"] = Protobuf.extract(res)
                except Exception:
                    box["result"] = res
                done.set()

            def err(failure):
                # Keep a short message — Twisted Failure.__str__ dumps the full traceback
                try:
                    msg = failure.getErrorMessage()
                except Exception:
                    msg = str(getattr(failure, "value", None) or "cTrader request failed")
                box["error"] = msg
                done.set()

            d.addCallbacks(ok, err)
            return d

        self._reactor.callFromThread(_do_send)
        if not done.wait(timeout + 5):
            raise TimeoutError(f"cTrader request timed out: {type(message).__name__}")
        if box["error"] is not None:
            raise RuntimeError(str(box["error"]))
        return _raise_if_oa_error(box["result"])


class PepperstoneBroker:
    """Thin sync wrapper matching Alpaca Broker surface for the SMC runner."""

    def __init__(self, config: AppConfig, transport: Any | None = None):
        _load_dotenv()
        self.config = config
        self.mode = (config.mode or "paper").lower()
        self.venue = "pepperstone"
        self.feed = "ctrader"
        self._symbol_ids: dict[str, int] = {}
        self._symbol_names: dict[int, str] = {}
        self._digits: dict[int, int] = {}
        self._positions_cache: list[dict[str, Any]] = []
        self._account_cache: dict[str, Any] = {
            "equity": 0.0,
            "cash": 0.0,
            "buying_power": 0.0,
            "status": "UNKNOWN",
            "shorting_enabled": True,
            "trading_blocked": False,
        }
        self._orders_by_client: dict[str, Any] = {}
        self._transport = transport
        self._ctid: int | None = None

        if self.mode == "live":
            self._assert_live_allowed()

        if self._transport is None:
            self._ctid = self._resolve_account_id(required=False)
            self._transport = self._build_transport()
            self._transport.start()
            self._ctid = self._ensure_account_id()
            # Re-auth transport if account id was corrected after connect
            self._transport.account_id = self._ctid
            self._account_auth_if_needed()
            self._bootstrap_symbols()
            self._refresh_account()
        else:
            # Injected transport (tests): account id optional
            try:
                self._ctid = self._resolve_account_id(required=False)
            except RuntimeError:
                self._ctid = 1

        logger.info(
            "Pepperstone broker ready mode=%s demo=%s account=%s",
            self.mode,
            self.mode != "live",
            self._account_id(),
        )

    def _resolve_account_id(self, *, required: bool) -> int:
        """Mode-aware: paper→demo account, live→live account.

        Env overrides: CTRADER_DEMO_ACCOUNT_ID / CTRADER_LIVE_ACCOUNT_ID.
        Legacy CTRADER_ACCOUNT_ID is a last-resort fallback only.
        """
        broker = self.config.broker
        if self.mode == "live":
            raw = (
                os.environ.get("CTRADER_LIVE_ACCOUNT_ID")
                or (
                    str(broker.live_ctid_account_id)
                    if broker.live_ctid_account_id
                    else ""
                )
                or (str(broker.ctid_account_id) if broker.ctid_account_id else "")
                or os.environ.get("CTRADER_ACCOUNT_ID")
                or ""
            )
        else:
            raw = (
                os.environ.get("CTRADER_DEMO_ACCOUNT_ID")
                or (
                    str(broker.demo_ctid_account_id)
                    if broker.demo_ctid_account_id
                    else ""
                )
                or (str(broker.ctid_account_id) if broker.ctid_account_id else "")
                or os.environ.get("CTRADER_ACCOUNT_ID")
                or ""
            )
        if not raw:
            if required:
                raise RuntimeError(
                    "Missing cTrader account id "
                    "(broker.demo_ctid_account_id / live_ctid_account_id or env)"
                )
            return 1
        return int(raw)

    def _account_id(self) -> int:
        if self._ctid is None:
            self._ctid = self._resolve_account_id(required=True)
        return self._ctid

    def _build_transport(self) -> _CtraderTransport:
        client_id = os.environ.get("CTRADER_CLIENT_ID") or ""
        client_secret = os.environ.get("CTRADER_CLIENT_SECRET") or ""
        access_token = os.environ.get("CTRADER_ACCESS_TOKEN") or ""
        if not client_id or not client_secret or not access_token:
            raise RuntimeError(
                "Missing cTrader credentials. Set CTRADER_CLIENT_ID, "
                "CTRADER_CLIENT_SECRET, CTRADER_ACCESS_TOKEN (run scripts/pepperstone_oauth.py)."
            )
        # Account auth needs a numeric id; use placeholder then correct via token account list
        aid = self._ctid if self._ctid and self._ctid > 1 else 0
        return _CtraderTransport(
            client_id=client_id,
            client_secret=client_secret,
            access_token=access_token,
            account_id=aid or 1,
            demo=self.mode != "live",
        )

    def _ensure_account_id(self) -> int:
        """Prefer env id if granted; else first demo account from token."""
        from ctrader_open_api.messages.OpenApiMessages_pb2 import (
            ProtoOAGetAccountListByAccessTokenReq,
        )

        req = ProtoOAGetAccountListByAccessTokenReq()
        req.accessToken = os.environ.get("CTRADER_ACCESS_TOKEN") or ""
        res = self._transport.send(req)
        accounts = list(getattr(res, "ctidTraderAccount", []) or [])
        ids = [int(a.ctidTraderAccountId) for a in accounts]
        if not ids:
            raise RuntimeError(
                "No cTrader accounts on this access token. Re-run OAuth and allow the demo account."
            )
        wanted = self._ctid
        if wanted and wanted in ids:
            return wanted
        # Prefer non-live demo
        for a in accounts:
            if not getattr(a, "isLive", False):
                chosen = int(a.ctidTraderAccountId)
                logger.warning(
                    "CTRADER_ACCOUNT_ID=%s not in token grants %s — using demo ctidTraderAccountId=%s",
                    wanted,
                    ids,
                    chosen,
                )
                return chosen
        chosen = ids[0]
        logger.warning("Using first granted account id=%s (from %s)", chosen, ids)
        return chosen

    def _account_auth_if_needed(self) -> None:
        from ctrader_open_api.messages.OpenApiMessages_pb2 import ProtoOAAccountAuthReq

        req = ProtoOAAccountAuthReq()
        req.ctidTraderAccountId = self._account_id()
        req.accessToken = os.environ.get("CTRADER_ACCESS_TOKEN") or ""
        self._transport.send(req)

    @staticmethod
    def _assert_live_allowed() -> None:
        if os.environ.get("ALLOW_LIVE") != "1":
            raise LiveTradingBlocked(
                "Live trading blocked. Set mode=live in config AND ALLOW_LIVE=1 in the environment."
            )

    @staticmethod
    def normalize_crypto_symbol(symbol: str) -> str:
        return symbol.upper().replace("/", "")

    def _bootstrap_symbols(self) -> None:
        from ctrader_open_api.messages.OpenApiMessages_pb2 import ProtoOASymbolsListReq

        req = ProtoOASymbolsListReq()
        req.ctidTraderAccountId = self._account_id()
        res = self._transport.send(req)
        for sym in getattr(res, "symbol", []):
            name = sym.symbolName
            sid = sym.symbolId
            self._symbol_ids[name.upper()] = sid
            self._symbol_names[sid] = name
        logger.info("Loaded %d cTrader symbols", len(self._symbol_ids))

    def _resolve_symbol_id(self, symbol: str) -> int:
        key = symbol.upper().replace("/", "")
        if key in self._symbol_ids:
            return self._symbol_ids[key]
        # registry override
        try:
            from src.assetflow import load_registry

            reg = load_registry(self.config.assets_path)
            profile = reg.get(key)
            cname = (profile.ctrader_name or key).upper()
            if cname in self._symbol_ids:
                return self._symbol_ids[cname]
        except Exception:
            pass
        raise KeyError(f"Unknown cTrader symbol: {symbol}")

    def _refresh_account(self) -> None:
        from ctrader_open_api.messages.OpenApiMessages_pb2 import ProtoOATraderReq

        req = ProtoOATraderReq()
        req.ctidTraderAccountId = self._account_id()
        res = self._transport.send(req)
        trader = res.trader
        digits = trader.moneyDigits or 2
        scale = 10 ** digits
        balance = float(trader.balance) / scale
        self._account_cache = {
            "equity": balance,
            "cash": balance,
            "buying_power": balance,
            "status": "ACTIVE",
            "shorting_enabled": True,
            "trading_blocked": False,
            "leverage": (trader.leverageInCents or 0) / 100.0,
        }

    def get_account(self) -> dict[str, Any]:
        if self._transport is not None and hasattr(self._transport, "send"):
            try:
                self._refresh_account()
            except Exception as exc:
                logger.warning("account refresh failed: %s", exc)
        return dict(self._account_cache)

    def get_clock(self) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        # FX/CFD: closed Saturday; soft-open Sunday evening UTC
        wd = now.weekday()  # Mon=0 … Sun=6
        is_open = not (wd == 5 or (wd == 6 and now.hour < 21))
        return {
            "is_open": is_open,
            "timestamp": now,
            "next_open": None,
            "next_close": None,
        }

    def get_positions(self) -> list[dict[str, Any]]:
        from ctrader_open_api.messages.OpenApiMessages_pb2 import ProtoOAReconcileReq
        from ctrader_open_api.messages.OpenApiModelMessages_pb2 import ProtoOATradeSide

        req = ProtoOAReconcileReq()
        req.ctidTraderAccountId = self._account_id()
        res = self._transport.send(req)
        out: list[dict[str, Any]] = []
        for pos in getattr(res, "position", []):
            td = pos.tradeData
            sid = td.symbolId
            name = self._symbol_names.get(sid, str(sid))
            lots = float(td.volume) / _VOLUME_SCALE
            side_buy = td.tradeSide == ProtoOATradeSide.BUY
            if not side_buy:
                lots = -lots
            out.append(
                {
                    "symbol": name,
                    "qty": lots,
                    "side": "long" if side_buy else "short",
                    "avg_entry_price": float(pos.price),
                    "market_value": 0.0,
                    "unrealized_pl": 0.0,
                    "position_id": pos.positionId,
                }
            )
        self._positions_cache = out
        return out

    def get_open_orders(self) -> list[Any]:
        return []

    def _period(self, timeframe: str) -> int:
        from ctrader_open_api.messages.OpenApiModelMessages_pb2 import ProtoOATrendbarPeriod

        mapping = {
            "1Min": ProtoOATrendbarPeriod.M1,
            "5Min": ProtoOATrendbarPeriod.M5,
            "15Min": ProtoOATrendbarPeriod.M15,
            "1Hour": ProtoOATrendbarPeriod.H1,
            "1Day": ProtoOATrendbarPeriod.D1,
        }
        if timeframe not in mapping:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        return mapping[timeframe]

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
        from ctrader_open_api.messages.OpenApiMessages_pb2 import ProtoOAGetTrendbarsReq

        end = end or datetime.now(timezone.utc)
        if start is None:
            start = end - timedelta(days=days or self.config.broker.bar_lookback_days)

        req = ProtoOAGetTrendbarsReq()
        req.ctidTraderAccountId = self._account_id()
        req.symbolId = self._resolve_symbol_id(symbol)
        req.period = self._period(timeframe)
        req.fromTimestamp = int(start.timestamp() * 1000)
        req.toTimestamp = int(end.timestamp() * 1000)
        # count optional; request by window
        res = self._transport.send(req)
        bars: list[Bar] = []
        for tb in getattr(res, "trendbar", []):
            low = tb.low / _TRENDBAR_SCALE
            o = (tb.low + tb.deltaOpen) / _TRENDBAR_SCALE
            h = (tb.low + tb.deltaHigh) / _TRENDBAR_SCALE
            c = (tb.low + tb.deltaClose) / _TRENDBAR_SCALE
            ts = datetime.fromtimestamp(tb.utcTimestampInMinutes * 60, tz=timezone.utc)
            bars.append(Bar(timestamp=ts, open=o, high=h, low=low, close=c, volume=float(tb.volume)))
        bars.sort(key=lambda b: b.timestamp)
        if limit and len(bars) > limit:
            bars = bars[-limit:]
        return bars

    def get_latest_quote(self, symbol: str) -> dict[str, float] | None:
        bars = self.get_bars(symbol, "1Min", days=1, limit=5)
        if not bars:
            return None
        px = bars[-1].close
        # approximate mid from last close; spread unknown without spot sub
        return {"bid": px, "ask": px, "mid": px, "spread": 0.0}

    def place_market(
        self,
        *,
        symbol: str,
        side: str,
        qty: float,
        client_order_id: str,
    ) -> Any:
        if self.mode == "live":
            self._assert_live_allowed()

        existing = self.get_order_by_client_id(client_order_id)
        if existing is not None:
            return existing

        from ctrader_open_api.messages.OpenApiMessages_pb2 import ProtoOANewOrderReq
        from ctrader_open_api.messages.OpenApiModelMessages_pb2 import (
            ProtoOAOrderType,
            ProtoOATradeSide,
        )

        req = ProtoOANewOrderReq()
        req.ctidTraderAccountId = self._account_id()
        req.symbolId = self._resolve_symbol_id(symbol)
        req.orderType = ProtoOAOrderType.MARKET
        req.tradeSide = (
            ProtoOATradeSide.BUY if side.lower() in ("buy", "long") else ProtoOATradeSide.SELL
        )
        req.volume = max(1, int(round(abs(qty) * _VOLUME_SCALE)))
        req.clientOrderId = client_order_id[:50]
        req.label = client_order_id[:100]
        res = self._transport.send(req)
        order = {
            "id": client_order_id,
            "client_order_id": client_order_id,
            "symbol": symbol,
            "qty": qty,
            "side": side,
            "raw": res,
        }
        self._orders_by_client[client_order_id] = order
        logger.info("Pepperstone market %s %s lots=%s coid=%s", side, symbol, qty, client_order_id)
        return order

    def get_order_by_client_id(self, client_order_id: str) -> Any | None:
        return self._orders_by_client.get(client_order_id)

    def close_position(self, symbol: str) -> Any:
        if self.mode == "live":
            self._assert_live_allowed()
        from ctrader_open_api.messages.OpenApiMessages_pb2 import ProtoOAClosePositionReq

        positions = self.get_positions()
        key = symbol.upper().replace("/", "")
        target = None
        for p in positions:
            if p["symbol"].upper().replace("/", "") == key:
                target = p
                break
        if target is None:
            logger.warning("No position to close for %s", symbol)
            return None

        req = ProtoOAClosePositionReq()
        req.ctidTraderAccountId = self._account_id()
        req.positionId = int(target["position_id"])
        req.volume = max(1, int(round(abs(float(target["qty"])) * _VOLUME_SCALE)))
        return self._transport.send(req)

    def close_all_positions(self) -> Any:
        if self.mode == "live":
            self._assert_live_allowed()
        results = []
        for p in self.get_positions():
            results.append(self.close_position(p["symbol"]))
        return results

    def cancel_all_orders(self) -> Any:
        # Market CFD scalp path has no resting brackets; noop
        return []


def create_broker(config: AppConfig, transport: Any | None = None):
    """Pepperstone CFD only — refuses Alpaca / other venues."""
    venue = (config.venue or "pepperstone").lower()
    if venue != "pepperstone":
        raise ValueError(
            f"create_broker refused venue={venue!r}: SMC Desk trades Pepperstone CFDs only."
        )
    return PepperstoneBroker(config, transport=transport)
