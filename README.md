# SMC Desk

Pepperstone (cTrader) **CFD-only** SMC scalp runner + dashboard + Omega coach + mistake learner.

Alpaca / stocks / crypto venues are not used. Symbols must exist in `config/assets.pepperstone.yaml` (FX, metals, indices, energy CFDs).

## Local

```powershell
.\.venv\Scripts\python.exe -m src.app --config config.pepperstone.yaml
.\.venv\Scripts\python.exe -m src.runner --config config.pepperstone.yaml --poll 15
```

Secrets in `.env` (never commit): `CTRADER_CLIENT_ID`, `CTRADER_CLIENT_SECRET`, `CTRADER_ACCESS_TOKEN`.

Optional: `CTRADER_DEMO_ACCOUNT_ID`, `CTRADER_LIVE_ACCOUNT_ID` (defaults in `config.pepperstone.yaml`: demo ctid `49919437` / login `5387960`, live ctid `49943929` / login `2089355`).

Check wiring:

```powershell
.\.venv\Scripts\python.exe scripts\check_env.py config.pepperstone.yaml
```

## Railway (24/7)

Start: `bash scripts/railway_start.sh` (runner + dashboard on `$PORT`).

Dashboard (basic auth):

- **Demo / Live** (Risk & Mode) — Live requires typing `LIVE`
- **Restart runner**, **Auto-learn**, **Omega coach**
- Positions + cTrader login hint (open Demo `5387960` in Pepperstone to see the same CFDs)

### Required env

- `CTRADER_CLIENT_ID`, `CTRADER_CLIENT_SECRET`, `CTRADER_ACCESS_TOKEN`
- `DASHBOARD_USER`, `DASHBOARD_PASSWORD`

### Optional env

- `OPENAI_API_KEY` — Omega coach
- `ALLOW_LIVE=1` — Live CFDs only
- `CTRADER_DEMO_ACCOUNT_ID` / `CTRADER_LIVE_ACCOUNT_ID`
- `SMC_CONFIG`, `SMC_POLL_SECONDS`, `OMEGA_MODEL`

### Volume

Mount `/app/data` so journal, learning, proposals, and `data/runtime/config.pepperstone.yaml` survive redeploys.

On Railway Demo, **autopilot** trains slowly: every ~6h it mines the journal (and Omega coaches if `OPENAI_API_KEY` is set), can drop weak CFDs, applies paper-only knobs, then freezes apply for 2 cycles (holdout). Off on Live. Sidebar `ok_demo` needs ≥30 exits / 7d. Set `AUTO_LEARN=0` to disable; override intervals with `AUTO_LEARN_MINUTES` / `OMEGA_WATCH_MINUTES`.

## Learner

Paper/Demo auto-apply only:

```powershell
.\.venv\Scripts\python.exe -m src.learn --config config.pepperstone.yaml --hours 24 --dry-run
.\.venv\Scripts\python.exe -m src.learn --config config.pepperstone.yaml --apply
```

## Omega coach

Node ≥ 22 + `OPENAI_API_KEY`:

```powershell
cd omega
npm ci
npm run coach
```
