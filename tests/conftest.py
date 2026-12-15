"""Shared fixtures for synthetic OHLC bars."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.config import AppConfig
from src.models import Bar


ET_OFFSET = timedelta(hours=-5)  # approximate; tests use fixed UTC timestamps labeled as ET hours


def make_bars(ohlc: list[tuple[float, float, float, float]], start: datetime | None = None) -> list[Bar]:
    """Build 1-minute bars from (open, high, low, close) tuples."""
    start = start or datetime(2026, 12, 10, 14, 35, tzinfo=timezone.utc)  # ~09:35 ET
    bars: list[Bar] = []
    for i, (o, h, lo, c) in enumerate(ohlc):
        bars.append(
            Bar(
                timestamp=start + timedelta(minutes=i),
                open=o,
                high=h,
                low=lo,
                close=c,
                volume=1000,
            )
        )
    return bars


@pytest.fixture
def cfg() -> AppConfig:
    return AppConfig()
