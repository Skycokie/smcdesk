"""Apply an Omega proposal YAML into a paper config (scoring/risk knobs only).

Usage:
  python scripts/apply_omega_proposal.py data/omega/proposals/2026-12-14.proposal.yaml
  python scripts/apply_omega_proposal.py ... --config config.pepperstone.yaml --dry-run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.learning.proposal_filter import deep_merge, filter_proposal

# Back-compat aliases for tests importing private names
_filter_proposal = filter_proposal


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Apply Omega paper proposal YAML")
    p.add_argument("proposal", help="Path to *.proposal.yaml from Omega coach")
    p.add_argument("--config", default="config.pepperstone.yaml")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    prop_path = Path(args.proposal)
    cfg_path = Path(args.config)
    if not prop_path.is_absolute():
        prop_path = ROOT / prop_path
    if not cfg_path.is_absolute():
        cfg_path = ROOT / cfg_path

    if not prop_path.exists():
        print(f"Missing proposal: {prop_path}")
        return 1
    if not cfg_path.exists():
        print(f"Missing config: {cfg_path}")
        return 1

    with prop_path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    patch = filter_proposal(raw if isinstance(raw, dict) else {})
    if not patch:
        print("No allowed keys in proposal (scoring/risk/session/exits only).")
        return 1

    with cfg_path.open(encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    merged = deep_merge(cfg, patch)
    print("Patch to apply:")
    print(yaml.safe_dump(patch, sort_keys=False))
    if args.dry_run:
        print("Dry-run — config not written.")
        return 0

    backup = cfg_path.with_suffix(cfg_path.suffix + ".bak")
    backup.write_text(cfg_path.read_text(encoding="utf-8"), encoding="utf-8")
    with cfg_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(merged, f, sort_keys=False, default_flow_style=False)
    print(f"Updated {cfg_path} (backup {backup.name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
