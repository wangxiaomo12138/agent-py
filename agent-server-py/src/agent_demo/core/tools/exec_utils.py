from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from agent_demo.core.tools.file_paths import (
    allowed_roots,
    get_request_working_dir,
    resolve_allowed_directory,
)


def truncate_output(text: str, max_bytes: int) -> tuple[str, bool]:
    raw = text.encode("utf-8", errors="replace")
    if len(raw) <= max_bytes:
        return text, False
    clipped = raw[:max_bytes].decode("utf-8", errors="ignore")
    return clipped, True


def build_subprocess_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
    }
    for key in ("PATH", "HOME", "USER", "SHELL", "TERM"):
        value = os.environ.get(key)
        if value:
            env[key] = value
    if extra:
        env.update(extra)
    return env


def default_workdir() -> Path | None:
    request_dir = get_request_working_dir()
    if request_dir is not None:
        return request_dir
    for root in allowed_roots():
        if root.is_dir():
            return root
    return None


def resolve_exec_workdir(cwd: str | None) -> tuple[Path | None, str | None]:
    if cwd:
        return resolve_allowed_directory(cwd)
    workdir = default_workdir()
    if workdir is None:
        return None, "No allowed working directory exists"
    return workdir, None


def subprocess_result_payload(
    *,
    command: str,
    cwd: Path,
    completed: Any,
    max_output_bytes: int,
    duration_ms: int,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    stdout, stdout_truncated = truncate_output(completed.stdout or "", max_output_bytes)
    stderr, stderr_truncated = truncate_output(completed.stderr or "", max_output_bytes)
    payload: dict[str, Any] = {
        "command": command,
        "cwd": str(cwd),
        "exit_code": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "success": completed.returncode == 0,
        "duration_ms": duration_ms,
    }
    if extra:
        payload.update(extra)
    if stdout_truncated or stderr_truncated:
        payload["output_truncated"] = True
        payload["max_output_bytes"] = max_output_bytes
    return payload


def timeout_payload(*, command: str, cwd: Path, timeout: float) -> dict[str, Any]:
    return {
        "error": f"Execution timed out after {timeout} seconds",
        "command": command,
        "timeout": timeout,
        "cwd": str(cwd),
    }


def measure_duration_ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)
