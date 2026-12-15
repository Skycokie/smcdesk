"""Session / killzone helpers in America/New_York time."""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from src.config import SessionConfig


def parse_hhmm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def to_et(ts: datetime, tz_name: str = "America/New_York") -> datetime:
    tz = ZoneInfo(tz_name)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    return ts.astimezone(tz)


def session_time(ts: datetime, cfg: SessionConfig) -> time:
    return to_et(ts, cfg.timezone).timetz().replace(tzinfo=None)


def is_rth_entry_window(ts: datetime, cfg: SessionConfig) -> bool:
    if not cfg.rth_only:
        return True
    t = session_time(ts, cfg)
    return parse_hhmm(cfg.entry_start) <= t <= parse_hhmm(cfg.entry_end)


def is_flatten_time(ts: datetime, cfg: SessionConfig) -> bool:
    t = session_time(ts, cfg)
    return t >= parse_hhmm(cfg.flatten_at)


def in_killzone(ts: datetime, cfg: SessionConfig) -> bool:
    t = session_time(ts, cfg)
    for start, end in cfg.killzones:
        if parse_hhmm(start) <= t <= parse_hhmm(end):
            return True
    return False


def is_rth_bar(ts: datetime, cfg: SessionConfig) -> bool:
    """True for regular session bars (09:30–16:00 ET). Always true when rth_only is off."""
    if not cfg.rth_only:
        return True
    t = session_time(ts, cfg)
    return time(9, 30) <= t < time(16, 0)
