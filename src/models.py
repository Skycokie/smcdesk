"""Shared data models for bars, structure events, zones, and setups."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Side(str, Enum):
    LONG = "long"
    SHORT = "short"


class Trend(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


class StructureKind(str, Enum):
    BOS = "bos"
    CHOCH = "choch"
    MSS = "mss"


class ZoneKind(str, Enum):
    FVG = "fvg"
    IFVG = "ifvg"
    OB = "ob"
    BREAKER = "breaker"
    OTE = "ote"


@dataclass(frozen=True)
class Bar:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


@dataclass(frozen=True)
class SwingPoint:
    index: int
    price: float
    kind: str  # "high" | "low"
    timestamp: datetime


@dataclass(frozen=True)
class StructureEvent:
    kind: StructureKind
    side: Side  # LONG = bullish break, SHORT = bearish break
    index: int
    price: float
    timestamp: datetime
    swing_broken: float
    has_fvg: bool = False


@dataclass(frozen=True)
class LiquidityLevel:
    price: float
    kind: str  # "bsl" | "ssl"
    source: str  # "equal_high" | "equal_low" | "session_high" | "session_low" | "prev_day_high" | "prev_day_low"
    index: int
    timestamp: datetime


@dataclass(frozen=True)
class SweepEvent:
    level: LiquidityLevel
    index: int
    timestamp: datetime
    wick_price: float
    close_price: float


@dataclass
class Zone:
    kind: ZoneKind
    side: Side  # LONG = bullish zone (support), SHORT = bearish zone (resistance)
    top: float
    bottom: float
    created_index: int
    created_at: datetime
    mitigated: bool = False
    invalidated: bool = False
    impulse_high: float | None = None
    impulse_low: float | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def mid(self) -> float:
        return (self.top + self.bottom) / 2.0

    def contains(self, price: float) -> bool:
        return self.bottom <= price <= self.top

    def overlaps(self, other: Zone, tol: float = 0.0) -> bool:
        return not (self.top + tol < other.bottom or other.top + tol < self.bottom)


@dataclass
class SetupCandidate:
    symbol: str
    side: Side
    timestamp: datetime
    entry: float
    stop: float
    target: float
    score: int
    reasons: list[str] = field(default_factory=list)
    rejected: bool = False
    reject_reason: str | None = None
    client_order_id: str | None = None
    bias_event: StructureEvent | None = None
    sweep: SweepEvent | None = None
    zones: list[Zone] = field(default_factory=list)
    cisd: bool = False
    in_killzone: bool = False
    rr: float = 0.0
    spread: float | None = None
    zone_top: float | None = None
    zone_bottom: float | None = None

    @property
    def risk(self) -> float:
        return abs(self.entry - self.stop)

    @property
    def reward(self) -> float:
        return abs(self.target - self.entry)
