"""JSONL trade / setup journal."""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from src.models import SetupCandidate


def _serialize(obj: Any) -> Any:
    if obj is None:
        return None
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, Enum):
        return obj.value
    if is_dataclass(obj):
        return {k: _serialize(v) for k, v in asdict(obj).items()}
    if isinstance(obj, (list, tuple)):
        return [_serialize(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, set):
        return [_serialize(x) for x in obj]
    return obj


class Journal:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event: str, payload: dict[str, Any]) -> None:
        row = {
            "event": event,
            "ts": datetime.now().astimezone().isoformat(),
            **_serialize(payload),
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")

    def log_setup(self, candidate: SetupCandidate) -> None:
        self.write(
            "setup",
            {
                "symbol": candidate.symbol,
                "side": candidate.side.value,
                "timestamp": candidate.timestamp,
                "entry": candidate.entry,
                "stop": candidate.stop,
                "target": candidate.target,
                "score": candidate.score,
                "reasons": candidate.reasons,
                "rejected": candidate.rejected,
                "reject_reason": candidate.reject_reason,
                "rr": candidate.rr,
                "cisd": candidate.cisd,
                "client_order_id": candidate.client_order_id,
                "spread": candidate.spread,
            },
        )

    def log_order(self, **kwargs: Any) -> None:
        self.write("order", kwargs)

    def log_info(self, message: str, **kwargs: Any) -> None:
        self.write("info", {"message": message, **kwargs})
