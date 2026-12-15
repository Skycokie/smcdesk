# SMC Desk

Pepperstone (cTrader) SMC scalp paper runner + local/cloud dashboard + Omega coach + mistake learner.

## Local

```powershell
.\.venv\Scripts\python.exe -m src.app --config config.pepperstone.yaml
.\.venv\Scripts\python.exe -m src.runner --config config.pepperstone.yaml --poll 15
```

Secrets live in `.env` (never commit): `CTRADER_CLIENT_ID`, `CTRADER_CLIENT_SECRET`, `CTRADER_ACCESS_TOKEN`.

Optional account overrides: `CTRADER_DEMO_ACCOUNT_ID`, `CTRADER_LIVE_ACCOUNT_ID` (defaults come from `config.pepperstone.yaml`: demo `49919437`, live `49943929`).

## Railway (24/7)

Start command: `bash scripts/railway_start.sh` (runner + dashboard on `$PORT`).

From the dashboard (basic auth) you can:

- Switch **Demo / Live** (Risk & Mode) — Live requires typing `LIVE`
- **Restart runner** after config changes
- **Run Auto-learn** and **Run Omega coach** (Omega tab)
- See strategy knobs and learning before→after patches

### Required env vars

- `CTRADER_CLIENT_ID`, `CTRADER_CLIENT_SECRET`, `CTRADER_ACCESS_TOKEN`
- `DASHBOARD_USER`, `DASHBOARD_PASSWORD` (HTTP basic auth — required on public bind)

### Optional env vars

- `OPENAI_API_KEY` — required for **Run Omega coach**
- `ALLOW_LIVE=1` — required for Live trading (set in Railway; not toggled from the UI)
- `CTRADER_DEMO_ACCOUNT_ID` / `CTRADER_LIVE_ACCOUNT_ID` — override config defaults
- `SMC_CONFIG` — defaults to runtime overlay when present
- `SMC_POLL_SECONDS` — runner poll interval (default `15`)
- `OMEGA_MODEL` — default `openai:gpt-4o-mini`

### Volume

Attach a volume at `/app/data` so journal, learning log, proposals, and **`data/runtime/config.pepperstone.yaml`** survive redeploys. Without it, strategy knobs applied by learn/Omega are lost on redeploy.

## Learner

Paper-only auto-apply (Live is refused). Prefer the dashboard buttons, or:

```powershell
.\.venv\Scripts\python.exe -m src.learn --config config.pepperstone.yaml --hours 24 --dry-run
.\.venv\Scripts\python.exe -m src.learn --config config.pepperstone.yaml --apply
```

## Omega coach

Needs Node ≥ 22.18 and `OPENAI_API_KEY`. On Railway the image installs `omega/` deps; locally:

```powershell
cd omega
npm ci
npm run coach
```
