"""Omega dashboard payload helpers: delta + apply_status."""

from __future__ import annotations

from src.app import (
    _event_apply_status,
    _knob_delta,
    _last_delta_from_events,
    _proposal_apply_status,
)


def test_knob_delta_flattens_nested_changes():
    before = {"scoring": {"threshold": 8}, "risk": {"notional_pct": 0.02}}
    after = {"scoring": {"threshold": 9}, "risk": {"notional_pct": 0.02}}
    delta = _knob_delta(before, after)
    assert any(d["key"] == "scoring.threshold" and d["before"] == 8 and d["after"] == 9 for d in delta)
    assert not any(d["key"] == "risk.notional_pct" for d in delta)


def test_last_delta_from_applied_event():
    events = [
        {"applied": False, "reason": "noop", "before": {}, "after": {}},
        {
            "applied": True,
            "ts": "2026-12-18T10:00:00+00:00",
            "source": "omega_proposal",
            "before": {"scoring": {"threshold": 8}},
            "after": {"scoring": {"threshold": 9}},
        },
    ]
    last = _last_delta_from_events(events)
    assert last is not None
    assert last["source"] == "omega_proposal"
    assert last["changes"][0]["key"] == "scoring.threshold"


def test_event_and_proposal_apply_status():
    assert _event_apply_status({"applied": True}) == "applied"
    assert _event_apply_status({"applied": False, "reason": "noop"}) == "noop"
    assert _event_apply_status({"ok": False, "error": "x"}) == "blocked"
    events = [
        {
            "applied": True,
            "source": "omega_proposal",
            "evidence": {"proposal": "/app/data/omega/proposals/2026-12-18T10-00.proposal.yaml"},
            "ts": "2026-12-18T10:00:00+00:00",
        }
    ]
    assert (
        _proposal_apply_status("2026-12-18T10-00.proposal.yaml", "2026-12-18T10:00:00+00:00", events)
        == "applied"
    )
    assert _proposal_apply_status(None, "x", []) == "no_yaml"
    assert _proposal_apply_status("missing.proposal.yaml", "2026-01-01T00:00:00+00:00", []) == "pending"
