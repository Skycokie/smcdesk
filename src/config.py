"""Load and validate trading configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator


class TimeframesConfig(BaseModel):
    bias: str = "15Min"
    setup: str = "5Min"
    trigger: str = "1Min"


class SessionConfig(BaseModel):
    timezone: str = "America/New_York"
    entry_start: str = "09:35"
    entry_end: str = "15:40"
    flatten_at: str = "15:55"
    rth_only: bool = True
    flatten: bool = True
    killzones: list[list[str]] = Field(
        default_factory=lambda: [["09:35", "11:00"], ["14:00", "15:30"]]
    )


class ScoringWeights(BaseModel):
    bias_aligned: int = 3
    liquidity_sweep: int = 2
    fvg_or_ifvg: int = 2
    ote_overlap: int = 2
    ob_or_breaker: int = 1
    cisd_confirm: int = 2
    killzone: int = 1
    rr_ge_2: int = 2
    flow_aligned: int = 0  # AssetFlow imbalance vs setup side


class ScoringConfig(BaseModel):
    threshold: int = 8
    weights: ScoringWeights = Field(default_factory=ScoringWeights)


class RiskConfig(BaseModel):
    per_trade_pct: float = 0.0025
    daily_halt_pct: float = 0.02
    max_trades_per_day: int = 6
    max_open_positions: int = 1
    min_rr: float = 1.5
    min_stop_dollars: float = 0.05
    max_spread_dollars: float = 0.03
    max_spread_bps: float = 2.0
    qty_decimals: int = 0
    min_notional: float = 1.0
    notional_pct: float = 0.0  # if >0, size by equity*notional_pct / entry (scalp mode)


class ExitsConfig(BaseModel):
    mode: str = "bracket"  # bracket | scalp
    take_profit_pct: float = 0.0025
    chase_if_closed_outside_zone: bool = True


class LiquidityConfig(BaseModel):
    equal_tol_ticks: int = 2
    tick_size: float = 0.01


class OteConfig(BaseModel):
    fib_low: float = 0.62
    fib_high: float = 0.79


class BrokerConfig(BaseModel):
    paper_url: str = "https://paper-api.alpaca.markets"
    live_url: str = "https://api.alpaca.markets"
    preferred_feed: str = "sip"
    bar_lookback_days: int = 5
    # cTrader / Pepperstone (env holds secrets; account id may be set here)
    ctid_account_id: int | None = None
    # Mode-aware Pepperstone accounts (paper→demo, live→live)
    demo_ctid_account_id: int | None = 49919437
    live_ctid_account_id: int | None = 49943929
    # Human-facing cTrader traderLogin numbers (shown in Pepperstone app)
    demo_platform_login: int | None = 5387960
    live_platform_login: int | None = 2089355
    ctrader_redirect_uri: str = "http://localhost:8080/callback"


class JournalConfig(BaseModel):
    path: str = "data/journal.jsonl"


ALLOWED_VENUES = frozenset({"pepperstone"})
DEFAULT_CFD_SYMBOLS = ["EURUSD", "GBPUSD", "XAUUSD", "US500", "NAS100"]


class AppConfig(BaseModel):
    mode: str = "paper"
    venue: str = "pepperstone"  # Pepperstone CFD (cTrader) only
    allow_short: bool = True
    symbols: list[str] = Field(default_factory=lambda: list(DEFAULT_CFD_SYMBOLS))
    assets_path: str | None = "config/assets.pepperstone.yaml"
    timeframes: TimeframesConfig = Field(default_factory=TimeframesConfig)
    session: SessionConfig = Field(default_factory=SessionConfig)
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    exits: ExitsConfig = Field(default_factory=ExitsConfig)
    liquidity: LiquidityConfig = Field(default_factory=LiquidityConfig)
    ote: OteConfig = Field(default_factory=OteConfig)
    broker: BrokerConfig = Field(default_factory=BrokerConfig)
    journal: JournalConfig = Field(
        default_factory=lambda: JournalConfig(path="data/journal_pepperstone.jsonl")
    )

    @field_validator("venue")
    @classmethod
    def _venue_pepperstone_only(cls, value: str) -> str:
        v = (value or "pepperstone").lower().strip()
        if v not in ALLOWED_VENUES:
            raise ValueError(
                f"venue={value!r} is not supported — this desk is Pepperstone CFD only "
                f"(set venue: pepperstone)."
            )
        return v


def _repair_session_killzones(raw: dict[str, Any]) -> bool:
    """Fix Omega-style killzones like ['London','New York'] → default HH:MM pairs."""
    from src.learning.proposal_filter import sanitize_killzones

    session = raw.get("session")
    if not isinstance(session, dict):
        return False
    kz = session.get("killzones")
    cleaned = sanitize_killzones(kz)
    if cleaned is not None:
        if cleaned != kz:
            session["killzones"] = cleaned
            return True
        return False
    # Invalid → restore Pepperstone-friendly defaults (repo config shape)
    session["killzones"] = [["09:00", "12:00"], ["14:30", "17:00"]]
    return True


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load Pepperstone config (default config.pepperstone.yaml)."""
    if path is None:
        path = Path(__file__).resolve().parent.parent / "config.pepperstone.yaml"
    else:
        path = Path(path)

    raw: dict[str, Any] = {}
    if path.exists():
        with path.open(encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    if isinstance(raw, dict) and _repair_session_killzones(raw):
        try:
            # Persist repair so volume overlay stops crashing every request
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() or "runtime" in str(path).replace("\\", "/"):
                bak = path.with_suffix(path.suffix + ".bak")
                if path.exists():
                    bak.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
                path.write_text(
                    yaml.safe_dump(raw, sort_keys=False, default_flow_style=False),
                    encoding="utf-8",
                )
                try:
                    from src.runtime_config import mirror_config_write

                    mirror_config_write(path)
                except Exception:
                    pass
        except OSError:
            pass
    return AppConfig.model_validate(raw)
