"""Persistent runtime config overlay under data/ (survives Railway redeploys)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = ROOT / "data" / "runtime"


def runtime_overlay_path(base_name: str = "config.pepperstone.yaml") -> Path:
    return RUNTIME_DIR / Path(base_name).name


def _under_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def resolve_config_path(preferred: str | Path | None = None) -> Path:
    """Prefer data/runtime overlay when present; else preferred or repo default.

    Absolute paths outside the repo (e.g. pytest tmp) are used as-is and never
    redirected to the overlay.
    """
    if preferred is not None:
        path = Path(preferred)
        if not path.is_absolute():
            path = ROOT / path
        if not _under_repo(path):
            return path
        overlay = runtime_overlay_path(path.name)
        if overlay.exists():
            return overlay
        return path
    overlay = runtime_overlay_path()
    if overlay.exists():
        return overlay
    return ROOT / "config.pepperstone.yaml"


def mirror_config_write(source: Path) -> Path | None:
    """Copy written config into data/runtime so volume keeps strategy knobs."""
    source = Path(source)
    if not source.exists() or not _under_repo(source):
        return None
    # Avoid mirroring the overlay onto itself
    if source.resolve() == runtime_overlay_path(source.name).resolve():
        return source
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    dest = runtime_overlay_path(source.name)
    text = source.read_text(encoding="utf-8")
    if dest.exists():
        bak = dest.with_suffix(dest.suffix + ".bak")
        bak.write_text(dest.read_text(encoding="utf-8"), encoding="utf-8")
    dest.write_text(text, encoding="utf-8")
    return dest


def write_yaml_with_mirror(path: Path, data: dict) -> Path:
    """Write YAML to path and mirror under data/runtime (when under repo)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        bak = path.with_suffix(path.suffix + ".bak")
        bak.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    text = yaml.safe_dump(data, sort_keys=False, default_flow_style=False, allow_unicode=True)
    path.write_text(text, encoding="utf-8")
    mirror_config_write(path)
    return path


def seed_overlay_from_repo(base_name: str = "config.pepperstone.yaml") -> Path | None:
    """If overlay missing, copy repo config into data/runtime (boot helper)."""
    overlay = runtime_overlay_path(base_name)
    if overlay.exists():
        return overlay
    src = ROOT / base_name
    if not src.exists():
        return None
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    overlay.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    return overlay
