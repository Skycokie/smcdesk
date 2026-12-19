"""Dashboard job manager: restart runner, learn, omega coach, apply proposal."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RUNNER_PID_PATH = ROOT / "data" / "runner.pid"
JOBS_STATUS_PATH = ROOT / "data" / "omega" / "jobs.json"
LOG_TAIL_MAX = 4000

_lock = threading.Lock()
_status: dict[str, Any] = {
    "state": "idle",
    "job": None,
    "started_at": None,
    "finished_at": None,
    "ok": None,
    "error": None,
    "log_tail": "",
    "result": None,
}
_proc: subprocess.Popen[str] | None = None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _persist() -> None:
    JOBS_STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    JOBS_STATUS_PATH.write_text(json.dumps(_status, indent=2, default=str), encoding="utf-8")


def get_status() -> dict[str, Any]:
    with _lock:
        out = dict(_status)
        out["runner_pid"] = _read_runner_pid()
        out["runner_alive"] = _pid_alive(out["runner_pid"])
        out["allow_live"] = os.environ.get("ALLOW_LIVE") == "1"
        out["openai_key_set"] = bool(os.environ.get("OPENAI_API_KEY"))
        return out


def wait_until_idle(*, timeout_sec: float = 620.0) -> dict[str, Any]:
    """Block until the current job finishes (or timeout)."""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        with _lock:
            if _status.get("state") != "running":
                return dict(_status)
        time.sleep(0.4)
    with _lock:
        snap = dict(_status)
    snap["error"] = snap.get("error") or "timeout waiting for job"
    return snap


def last_job_applied() -> bool:
    """True when the finished job actually wrote a paper config patch."""
    with _lock:
        result = _status.get("result")
        log_tail = str(_status.get("log_tail") or "")
    if isinstance(result, dict) and result.get("applied"):
        return True
    return '"applied": true' in log_tail or '"applied":true' in log_tail


def _read_runner_pid() -> int | None:
    if not RUNNER_PID_PATH.exists():
        return None
    try:
        return int(RUNNER_PID_PATH.read_text(encoding="utf-8").strip())
    except (ValueError, OSError):
        return None


def _write_runner_pid(pid: int) -> None:
    RUNNER_PID_PATH.parent.mkdir(parents=True, exist_ok=True)
    RUNNER_PID_PATH.write_text(str(pid), encoding="utf-8")


def _pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _python_bin() -> str:
    return sys.executable


def _config_arg() -> str:
    from src.runtime_config import resolve_config_path

    path = resolve_config_path(os.environ.get("SMC_CONFIG") or "config.pepperstone.yaml")
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _set_running(job: str) -> None:
    global _status
    _status = {
        "state": "running",
        "job": job,
        "started_at": _utc_now(),
        "finished_at": None,
        "ok": None,
        "error": None,
        "log_tail": "",
        "result": None,
    }
    _persist()


def _set_finished(*, ok: bool, log_tail: str, error: str | None = None, result: Any = None) -> None:
    global _status
    _status = {
        **_status,
        "state": "ok" if ok else "error",
        "finished_at": _utc_now(),
        "ok": ok,
        "error": error,
        "log_tail": (log_tail or "")[-LOG_TAIL_MAX:],
        "result": result,
    }
    _persist()


def _run_subprocess(job: str, cmd: list[str], *, cwd: Path | None = None, env: dict | None = None) -> dict[str, Any]:
    global _proc
    with _lock:
        if _status.get("state") == "running":
            return {"ok": False, "error": f"Job already running: {_status.get('job')}"}
        _set_running(job)

    merged_env = {**os.environ, **(env or {})}
    try:
        _proc = subprocess.Popen(
            cmd,
            cwd=str(cwd or ROOT),
            env=merged_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        out, _ = _proc.communicate(timeout=600)
        code = _proc.returncode or 0
        ok = code == 0
        with _lock:
            _set_finished(ok=ok, log_tail=out or "", error=None if ok else f"exit {code}")
        return get_status()
    except subprocess.TimeoutExpired:
        if _proc:
            _proc.kill()
        with _lock:
            _set_finished(ok=False, log_tail="", error="timeout")
        return get_status()
    except Exception as exc:
        with _lock:
            _set_finished(ok=False, log_tail="", error=str(exc))
        return get_status()
    finally:
        _proc = None


def start_job_async(job: str, fn) -> dict[str, Any]:
    """Start a long job in a daemon thread; returns immediately."""
    with _lock:
        if _status.get("state") == "running":
            return {"ok": False, "error": f"Job already running: {_status.get('job')}"}
        _set_running(job)

    def _wrap() -> None:
        try:
            fn()
        except Exception as exc:
            with _lock:
                _set_finished(ok=False, log_tail=_status.get("log_tail") or "", error=str(exc))

    threading.Thread(target=_wrap, daemon=True, name=f"job-{job}").start()
    return {"ok": True, "started": True, "job": job, **get_status()}


def restart_runner(*, poll: str | None = None) -> dict[str, Any]:
    """Kill existing runner PID and spawn a new one."""
    poll_s = poll or os.environ.get("SMC_POLL_SECONDS") or "15"
    config = _config_arg()

    def _do() -> None:
        old = _read_runner_pid()
        log_parts: list[str] = []
        if old and _pid_alive(old):
            log_parts.append(f"Stopping runner pid={old}")
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(old), "/F", "/T"],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                else:
                    os.kill(old, signal.SIGTERM)
                    time.sleep(0.8)
                    if _pid_alive(old):
                        os.kill(old, signal.SIGKILL)
            except OSError as exc:
                log_parts.append(f"kill warning: {exc}")
            time.sleep(0.5)

        cmd = [_python_bin(), "-m", "src.runner", "--config", config, "--poll", str(poll_s)]
        log_parts.append(f"Starting: {' '.join(cmd)}")
        # Detach so dashboard doesn't wait; Twisted needs own process
        kwargs: dict[str, Any] = {
            "cwd": str(ROOT),
            "env": os.environ.copy(),
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            kwargs["start_new_session"] = True
        child = subprocess.Popen(cmd, **kwargs)
        _write_runner_pid(child.pid)
        log_parts.append(f"Runner pid={child.pid}")
        time.sleep(1.0)
        alive = _pid_alive(child.pid)
        if alive:
            try:
                import src.app as app_mod

                app_mod.RESTART_REQUIRED = False
            except Exception:
                pass
        with _lock:
            _set_finished(
                ok=alive,
                log_tail="\n".join(log_parts),
                error=None if alive else "runner exited immediately",
                result={"pid": child.pid, "config": config},
            )

    return start_job_async("restart-runner", _do)


def run_learn(*, apply: bool = True, hours: float = 24.0, dry_run: bool = False) -> dict[str, Any]:
    config = _config_arg()
    cmd = [_python_bin(), "-m", "src.learn", "--config", config, "--hours", str(hours)]
    if dry_run:
        cmd.append("--dry-run")
    elif apply:
        cmd.append("--apply")

    def _do() -> None:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        ok = proc.returncode == 0
        result = None
        try:
            # last JSON object in stdout if present
            for line in reversed(out.splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    result = json.loads(line)
                    break
        except json.JSONDecodeError:
            pass
        with _lock:
            _set_finished(ok=ok, log_tail=out, error=None if ok else f"exit {proc.returncode}", result=result)
        if ok and apply and not dry_run:
            try:
                import src.app as app_mod

                app_mod.RESTART_REQUIRED = True
            except Exception:
                pass

    return start_job_async("learn", _do)


def run_omega() -> dict[str, Any]:
    if not os.environ.get("OPENAI_API_KEY"):
        return {"ok": False, "error": "OPENAI_API_KEY not set"}
    omega_dir = ROOT / "omega"
    if not (omega_dir / "package.json").exists():
        return {"ok": False, "error": "omega/ package missing"}

    npm = "npm.cmd" if os.name == "nt" else "npm"
    env = os.environ.copy()
    env["OMEGA_PYTHON"] = _python_bin()
    env["SMC_CONFIG"] = _config_arg()

    def _do() -> None:
        proc = subprocess.run(
            [npm, "run", "coach"],
            cwd=str(omega_dir),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        ok = proc.returncode == 0
        with _lock:
            _set_finished(ok=ok, log_tail=out, error=None if ok else f"exit {proc.returncode}")
        if ok:
            try:
                import src.app as app_mod

                app_mod.RESTART_REQUIRED = True
            except Exception:
                pass

    return start_job_async("omega", _do)


def apply_proposal(yaml_name: str) -> dict[str, Any]:
    name = Path(yaml_name).name
    if not name.endswith(".proposal.yaml") and not name.endswith(".yaml"):
        return {"ok": False, "error": "Invalid proposal name"}
    path = ROOT / "data" / "omega" / "proposals" / name
    if not path.exists():
        # allow stem.proposal.yaml when only stem given
        alt = ROOT / "data" / "omega" / "proposals" / f"{Path(name).stem}.proposal.yaml"
        if alt.exists():
            path = alt
        else:
            return {"ok": False, "error": f"Proposal not found: {name}"}
    config = _config_arg()
    cmd = [
        _python_bin(),
        "-m",
        "src.learn",
        "--apply-proposal",
        str(path),
        "--config",
        config,
    ]

    def _do() -> None:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        ok = proc.returncode == 0
        with _lock:
            _set_finished(ok=ok, log_tail=out, error=None if ok else f"exit {proc.returncode}")
        if ok:
            try:
                import src.app as app_mod

                app_mod.RESTART_REQUIRED = True
            except Exception:
                pass

    return start_job_async("apply-proposal", _do)
