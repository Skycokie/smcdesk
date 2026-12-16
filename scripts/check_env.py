"""Verify Pepperstone / cTrader .env keys without printing secrets."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.broker import Broker  # noqa: E402
from src.config import load_config  # noqa: E402


def _mask(value: str | None) -> str:
    if not value:
        return "missing"
    if len(value) <= 8:
        return f"set ({len(value)} chars)"
    return f"set {value[:4]}…{value[-4:]} ({len(value)} chars)"


def main() -> int:
    Broker._load_dotenv()
    print("CTRADER_CLIENT_ID:", _mask(os.environ.get("CTRADER_CLIENT_ID")))
    print("CTRADER_CLIENT_SECRET:", _mask(os.environ.get("CTRADER_CLIENT_SECRET")))
    print("CTRADER_ACCESS_TOKEN:", _mask(os.environ.get("CTRADER_ACCESS_TOKEN")))
    print(
        "CTRADER_DEMO_ACCOUNT_ID:",
        os.environ.get("CTRADER_DEMO_ACCOUNT_ID")
        or os.environ.get("CTRADER_ACCOUNT_ID")
        or "missing (config default ok)",
    )
    print(
        "CTRADER_LIVE_ACCOUNT_ID:",
        os.environ.get("CTRADER_LIVE_ACCOUNT_ID") or "missing (config default ok)",
    )
    print("ALLOW_LIVE:", os.environ.get("ALLOW_LIVE") or "not set (Demo/paper OK)")
    print("OPENAI_API_KEY:", _mask(os.environ.get("OPENAI_API_KEY")))

    cfg_path = sys.argv[1] if len(sys.argv) > 1 else "config.pepperstone.yaml"
    cfg = load_config(cfg_path)
    print("Config mode:", cfg.mode, "venue:", cfg.venue)
    print("Symbols:", ", ".join(cfg.symbols))
    print("Assets:", cfg.assets_path)

    if (cfg.venue or "").lower() != "pepperstone":
        print("Refused: venue must be pepperstone (CFD desk only)")
        return 1

    from src.broker_pepperstone import create_broker
    from src.cfd_universe import filter_cfd_symbols

    ok, bad = filter_cfd_symbols(list(cfg.symbols), cfg.assets_path)
    if bad:
        print("Non-CFD symbols (will be skipped):", ", ".join(bad))
    if not ok:
        print("No valid CFD symbols in config")
        return 1

    try:
        broker = create_broker(cfg)
    except Exception as exc:
        print("Pepperstone broker not connected:", exc)
        print("Run: python scripts/pepperstone_oauth.py")
        return 1

    account = broker.get_account()
    clock = broker.get_clock()
    print("Account status:", account["status"])
    print("Equity:", account["equity"])
    print("Cash:", account["cash"])
    print("Shorting:", account["shorting_enabled"])
    print("Trading blocked:", account["trading_blocked"])
    print("Market open:", clock["is_open"])
    print("Broker mode:", broker.mode)
    print("Feed:", getattr(broker, "feed", "?"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
