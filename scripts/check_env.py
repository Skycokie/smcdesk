"""Verify .env keys without printing secrets."""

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
    print("Alpaca key:", _mask(key))
    print("Alpaca secret:", _mask(secret))
    print("HTX access:", _mask(os.environ.get("HTX_ACCESS_KEY")))
    print("CTRADER_CLIENT_ID:", _mask(os.environ.get("CTRADER_CLIENT_ID")))
    print("CTRADER_CLIENT_SECRET:", _mask(os.environ.get("CTRADER_CLIENT_SECRET")))
    print("CTRADER_ACCESS_TOKEN:", _mask(os.environ.get("CTRADER_ACCESS_TOKEN")))
    print("CTRADER_ACCOUNT_ID:", os.environ.get("CTRADER_ACCOUNT_ID") or "missing")
    print("ALLOW_LIVE:", os.environ.get("ALLOW_LIVE") or "not set (good)")

    if key and key.startswith("PK"):
        print("Key prefix: PK (paper) — OK")
    elif key and key.startswith("AK"):
        print("Key prefix: AK (live) — runner stays paper unless mode=live AND ALLOW_LIVE=1")
    elif key:
        print("Key prefix: unknown — check that this is a paper key")

    cfg_path = sys.argv[1] if len(sys.argv) > 1 else None
    cfg = load_config(cfg_path)
    print("Config mode:", cfg.mode, "venue:", cfg.venue)

    if (cfg.venue or "").lower() == "pepperstone":
        from src.broker_pepperstone import create_broker

        try:
            broker = create_broker(cfg)
        except Exception as exc:
            print("Pepperstone broker not connected:", exc)
            print("Run: python scripts/pepperstone_oauth.py")
            return 1
    else:
        if not key or not secret:
            print("Alpaca credentials missing — skip live account probe")
            return 0
        broker = Broker(cfg)

    account = broker.get_account()
    clock = broker.get_clock()
    print("Account status:", account["status"])
    print("Equity:", account["equity"])
    print("Cash:", account["cash"])
    print("Shorting:", account["shorting_enabled"])
    print("Trading blocked:", account["trading_blocked"])
    print("Market open:", clock["is_open"])
    print("Next open:", clock.get("next_open"))
    print("Broker mode:", broker.mode)
    print("Feed:", getattr(broker, "feed", "?"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
