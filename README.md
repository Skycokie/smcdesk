# SMC Desk

Pepperstone (cTrader) SMC scalp paper runner + local/cloud dashboard + Omega coach + mistake learner.

## Local

```powershell
.\.venv\Scripts\python.exe -m src.app --config config.pepperstone.yaml
.\.venv\Scripts\python.exe -m src.runner --config config.pepperstone.yaml --poll 15
```

Secrets live in `.env` (never commit): `CTRADER_CLIENT_ID`, `CTRADER_CLIENT_SECRET`, `CTRADER_ACCESS_TOKEN`, `CTRADER_ACCOUNT_ID`.

## Railway (24/7 paper)

Start command: `bash scripts/railway_start.sh` (runner + dashboard on `$PORT`).

Required env vars:

- `CTRADER_CLIENT_ID`, `CTRADER_CLIENT_SECRET`, `CTRADER_ACCESS_TOKEN`, `CTRADER_ACCOUNT_ID`
- `DASHBOARD_USER`, `DASHBOARD_PASSWORD` (HTTP basic auth — required on public bind)

Optional: attach a volume at `/app/data` for journal persistence.

## Learner

```powershell
.\.venv\Scripts\python.exe -m src.learn --config config.pepperstone.yaml --hours 24 --dry-run
.\.venv\Scripts\python.exe -m src.learn --config config.pepperstone.yaml --apply
```

Paper only auto-apply; live is refused.
