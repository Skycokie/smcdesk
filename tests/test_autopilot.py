"""Autopilot scheduler decisions (no subprocess)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from src.autopilot import decide_tick, losing_verdict

NOW = datetime(2026, 3, 16, 15, 0, tzinfo=timezone.utc)
START = NOW - timedelta(minutes=10)


def _base(**kw):
    defaults = dict(
        enabled_flag=True,
        mode="paper",
        job_running=False,
        now=NOW,
        started_at=START,
        first_delay=timedelta(minutes=5),
        last_learn=None,
        last_omega=None,
        learn_every=timedelta(minutes=60),
        omega_every=timedelta(minutes=60),
        openai=True,
    )
    defaults.update(kw)
    return decide_tick(**defaults)


def test_losing_verdict_helpers():
    assert losing_verdict("weak") is True
    assert losing_verdict("too_few") is True
    assert losing_verdict("ok_demo") is False
    assert losing_verdict("already_live") is False
    assert losing_verdict(None) is False


def test_skips_live():
    d = _base(mode="live")
    assert d["actions"] == []
    assert d["reason"] == "live"


def test_skips_disabled_and_busy_and_first_delay():
    assert _base(enabled_flag=False)["reason"] == "disabled"
    assert _base(job_running=True)["reason"] == "job_busy"
    assert _base(started_at=NOW - timedelta(minutes=1), first_delay=timedelta(minutes=5))["reason"] == "first_delay"


def test_first_cycle_runs_learn_and_omega():
    d = _base()
    assert d["reason"] == "due"
    assert d["actions"] == ["learn", "omega"]


def test_waiting_when_recent():
    d = _base(last_learn=NOW - timedelta(minutes=10), last_omega=NOW - timedelta(minutes=10))
    assert d["actions"] == []
    assert d["reason"] == "waiting"


def test_omega_only_when_learn_not_due():
    d = _base(last_learn=NOW - timedelta(minutes=10), last_omega=None, openai=True)
    assert d["actions"] == ["omega"]


def test_no_omega_without_key():
    d = _base(openai=False)
    assert d["actions"] == ["learn"]


def test_holdout_learn_dry_skips_omega():
    d = _base(holdout_remaining=2)
    assert d["reason"] == "holdout"
    assert d["apply"] is False
    assert d["actions"] == ["learn"]
    assert "omega" not in d["actions"]


def test_holdout_waiting_when_recent():
    d = _base(
        holdout_remaining=1,
        last_learn=NOW - timedelta(minutes=10),
        last_omega=NOW - timedelta(minutes=10),
    )
    assert d["actions"] == []
    assert d["reason"] == "holdout"
