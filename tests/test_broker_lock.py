"""Live dual-lock tests (no network)."""

from __future__ import annotations

import os

import pytest

from src.broker import Broker, LiveTradingBlocked
from src.config import AppConfig


def test_live_blocked_without_allow(monkeypatch):
    monkeypatch.delenv("ALLOW_LIVE", raising=False)
    monkeypatch.setenv("APCA_API_KEY_ID", "PK_TEST")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "SECRET_TEST")
    cfg = AppConfig(mode="live")
    with pytest.raises(LiveTradingBlocked):
        Broker(cfg)


def test_assert_live_helper(monkeypatch):
    monkeypatch.delenv("ALLOW_LIVE", raising=False)
    with pytest.raises(LiveTradingBlocked):
        Broker._assert_live_allowed()
    monkeypatch.setenv("ALLOW_LIVE", "1")
    Broker._assert_live_allowed()  # should not raise
