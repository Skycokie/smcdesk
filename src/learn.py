"""CLI: mine journal mistakes and auto-apply paper config patches."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_config
from src.learning.apply_safe import ApplyBlocked, apply_patch_safe, apply_proposal_file
from src.learning.mistakes import mine_mistakes
from src.omega_tools import _parse_ts, _read_journal


def _current_knobs(cfg_path: Path) -> dict:
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    return {
        "scoring": {"threshold": (raw.get("scoring") or {}).get("threshold", 8)},
        "risk": {"notional_pct": (raw.get("risk") or {}).get("notional_pct", 0.02)},
        "exits": {
            "take_profit_pct": (raw.get("exits") or {}).get("take_profit_pct", 0.0025)
        },
        "symbols": list(raw.get("symbols") or []),
        "assets_path": raw.get("assets_path") or "config/assets.pepperstone.yaml",
    }


def _recent_rows(journal: Path, hours: float) -> list:
    rows = _read_journal(journal)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    out = []
    for r in rows:
        ts = _parse_ts(r.get("ts") or r.get("timestamp"))
        if ts is None or ts >= cutoff:
            out.append(r)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Paper auto-learn from journal mistakes")
    p.add_argument("--config", default="config.pepperstone.yaml")
    p.add_argument("--hours", type=float, default=24.0)
    p.add_argument("--apply", action="store_true", help="Write config (paper only)")
    p.add_argument("--dry-run", action="store_true", help="Print patch; log dry-run")
    p.add_argument("--apply-proposal", default=None, help="Apply an Omega *.proposal.yaml")
    p.add_argument("--cooldown-min", type=int, default=60)
    p.add_argument("--skip-cooldown", action="store_true")
    p.add_argument("--write-proposal", action="store_true", help="Save mined proposal under data/omega/proposals")
    args = p.parse_args(argv)

    cfg_path = Path(args.config)
    if not cfg_path.is_absolute():
        cfg_path = ROOT / cfg_path

    if args.apply_proposal:
        # --apply-proposal writes unless --dry-run (Omega coach hook passes this)
        try:
            result = apply_proposal_file(
                Path(args.apply_proposal),
                config_path=cfg_path,
                dry_run=bool(args.dry_run),
                cooldown_min=args.cooldown_min,
                skip_cooldown=args.skip_cooldown,
                source="omega_proposal",
            )
        except (ApplyBlocked, FileNotFoundError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
        print(json.dumps(result, default=str, indent=2))
        if result.get("restart_required"):
            print("Restart src.runner to pick up config changes.")
        return 0

    cfg = load_config(cfg_path)
    journal = ROOT / cfg.journal.path
    rows = _recent_rows(journal, args.hours)
    knobs = _current_knobs(cfg_path)
    # Default off so Demo trains on the full CFD list; set LEARN_DROP_WEAK_SYMBOLS=1 to prune.
    drop_weak = os.environ.get("LEARN_DROP_WEAK_SYMBOLS", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    mined = mine_mistakes(
        rows,
        current=knobs,
        symbols=list(cfg.symbols),
        assets_path=cfg.assets_path or knobs.get("assets_path"),
        drop_weak_symbols=drop_weak,
    )
    print(json.dumps({"ok": True, "journal": str(journal), "hours": args.hours, **mined}, default=str, indent=2))

    if args.write_proposal and mined.get("patch"):
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M")
        out_dir = ROOT / "data" / "omega" / "proposals"
        out_dir.mkdir(parents=True, exist_ok=True)
        prop = out_dir / f"learn-{stamp}.proposal.yaml"
        prop.write_text(yaml.safe_dump(mined["patch"], sort_keys=False), encoding="utf-8")
        evid = out_dir / f"learn-{stamp}.md"
        evid.write_text(
            "# Learner proposal\n\n```json\n"
            + json.dumps(mined["evidence"], indent=2, default=str)
            + "\n```\n",
            encoding="utf-8",
        )
        print(f"Wrote {prop}")

    if not mined.get("has_patch"):
        print("No patch from mistakes — nothing to apply.")
        return 0

    if not args.apply and not args.dry_run:
        print("Pass --dry-run or --apply to use the patch.")
        return 0

    try:
        result = apply_patch_safe(
            mined["patch"],
            config_path=cfg_path,
            evidence=mined.get("evidence"),
            dry_run=args.dry_run or not args.apply,
            cooldown_min=args.cooldown_min,
            skip_cooldown=args.skip_cooldown,
            source="mistake_miner",
        )
    except ApplyBlocked as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1

    print(json.dumps(result, default=str, indent=2))
    if result.get("restart_required"):
        print("Restart src.runner to pick up config changes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
