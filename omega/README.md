# Omega coaching desk

TypeScript crew ([future-agi/omega](https://github.com/future-agi/omega)) that **coaches** the Python SMC paper runner. It never places orders.

## Setup

1. Node.js **>= 22.18**
2. From repo root, keep Pepperstone paper runner writing `data/journal_pepperstone.jsonl`
3. In this folder:

```bash
npm install
```

4. Model key in shell or parent `.env` (loaded by your shell; Omega uses vendor env vars):

```bash
# PowerShell
$env:OPENAI_API_KEY="sk-..."
$env:OMEGA_MODEL="openai:gpt-4o-mini"
```

## Run

```bash
npm run coach          # one cycle → proposals + auto-apply on paper (cooldown 60m)
npm run coach:watch    # repeat every omega.json watchMinutes

On Railway Demo the dashboard autopilot already loops learn + coach (AUTO_LEARN=0 to disable).
```

Deterministic learner (no LLM):

```bash
python -m src.learn --config config.pepperstone.yaml --hours 24 --dry-run
python -m src.learn --config config.pepperstone.yaml --hours 24 --apply --write-proposal
```

Manual proposal apply:

```bash
python scripts/apply_omega_proposal.py data/omega/proposals/YYYY-MM-DD.proposal.yaml --dry-run
python scripts/apply_omega_proposal.py data/omega/proposals/YYYY-MM-DD.proposal.yaml
```

## Tools (Python)

Spawned as `python -m src.omega_tools …` — journal-summary, journal-tail, scan, account, profiles. No `place_market`.
