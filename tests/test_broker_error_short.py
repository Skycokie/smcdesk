"""Dashboard broker errors stay one line, no Twisted traceback."""

from __future__ import annotations

from src.app import _short_broker_error


def test_timeout_failure_dump_is_short():
    dump = (
        "[Failure instance: Traceback: <class 'twisted.internet.defer.TimeoutError'>: "
        "(30, 'Deferred') /app/.venv/lib/python3.11/site-packages/twisted/internet/defer.py:798:timeItOut"
    )
    assert _short_broker_error(dump) == "cTrader timeout — showing last snapshot"


def test_not_authorized_is_short():
    msg = "cTrader API error INVALID_REQUEST: Trading account is not authorized"
    assert _short_broker_error(msg) == "cTrader account not authorized"
