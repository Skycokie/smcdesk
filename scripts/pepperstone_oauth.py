"""One-time OAuth helper for Pepperstone / cTrader Open API tokens.

1. Register an app at https://openapi.ctrader.com/
2. Set CTRADER_CLIENT_ID, CTRADER_CLIENT_SECRET, CTRADER_REDIRECT_URI in .env
3. Run this script, open the printed URL, authorize, paste the ?code= value
4. Tokens are appended to .env
"""

from __future__ import annotations

import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.broker import Broker  # noqa: E402 — reuse dotenv loader


def main() -> int:
    Broker._load_dotenv()
    client_id = os.environ.get("CTRADER_CLIENT_ID") or ""
    client_secret = os.environ.get("CTRADER_CLIENT_SECRET") or ""
    redirect = (
        os.environ.get("CTRADER_REDIRECT_URI")
        or "http://localhost:8080/callback"
    )
    if not client_id or not client_secret:
        print("Set CTRADER_CLIENT_ID and CTRADER_CLIENT_SECRET first.")
        return 1

    params = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect,
            "scope": "trading",
            "product": "web",
        }
    )
    auth_url = f"https://openapi.ctrader.com/apps/auth?{params}"
    print("Open this URL in a browser and authorize:\n")
    print(auth_url)
    print("\nAfter redirect, paste the full redirect URL or the code value:")
    raw = input("> ").strip()
    if "code=" in raw:
        code = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query).get("code", [""])[0]
    else:
        code = raw
    if not code:
        print("No code provided.")
        return 1

    token_params = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect,
            "client_id": client_id,
            "client_secret": client_secret,
        }
    )
    url = f"https://openapi.ctrader.com/apps/token?{token_params}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        body = resp.read().decode("utf-8")

    import json

    data = json.loads(body)
    access = data.get("accessToken") or data.get("access_token")
    refresh = data.get("refreshToken") or data.get("refresh_token")
    if not access:
        print("Token exchange failed:", body)
        return 1

    env_path = ROOT / ".env"
    lines = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    keys = {
        "CTRADER_ACCESS_TOKEN": access,
        "CTRADER_REFRESH_TOKEN": refresh or "",
    }
    out: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if "=" in line and not line.strip().startswith("#"):
            k = line.split("=", 1)[0].strip()
            if k in keys:
                out.append(f"{k}={keys[k]}")
                seen.add(k)
                continue
        out.append(line)
    for k, v in keys.items():
        if k not in seen and v:
            out.append(f"{k}={v}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Wrote tokens to {env_path}")
    print("Also set CTRADER_ACCOUNT_ID to your Pepperstone demo account id.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
