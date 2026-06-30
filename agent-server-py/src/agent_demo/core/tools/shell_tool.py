from __future__ import annotations

import json
import re
import subprocess
from typing import Any

from agent_demo.config import settings
from agent_demo.core.runtime_info import get_os_family, get_runtime_info
from agent_demo.core.tools.exec_utils import (
    build_subprocess_env,
    measure_duration_ms,
    resolve_exec_workdir,
    subprocess_result_payload,
    timeout_payload,
)

_UNIX_BLOCKED_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"rm\s+(-[^\s]*\s+)*-[^\s]*r[^\s]*\s+/\s*$", re.IGNORECASE),
    re.compile(r"rm\s+(-[^\s]*\s+)*-[^\s]*r[^\s]*\s+/\*", re.IGNORECASE),
    re.compile(r"\bmkfs\b", re.IGNORECASE),
    re.compile(r"\bdd\s+if=/dev/", re.IGNORECASE),
    re.compile(r">\s*/dev/[sh]d[a-z]", re.IGNORECASE),
    re.compile(r":\(\)\s*\{", re.IGNORECASE),
    re.compile(r"\bchmod\s+(-[^\s]+\s+)*777\s+/", re.IGNORECASE),
    re.compile(r"\bsudo\s+rm\b", re.IGNORECASE),
]

_WINDOWS_BLOCKED_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bformat\s+[a-zA-Z]:", re.IGNORECASE),
    re.compile(r"\brd\s+/s", re.IGNORECASE),
    re.compile(r"\brmdir\s+/s", re.IGNORECASE),
    re.compile(r"\bdel\s+/[fqsb]", re.IGNORECASE),
    re.compile(r"\berase\s+/[fqsb]", re.IGNORECASE),
    re.compile(r"Remove-Item\b.*-Recurse\b", re.IGNORECASE),
    re.compile(r"\bRemove-Item\b.*/s", re.IGNORECASE),
    re.compile(r"\bFormat-Volume\b", re.IGNORECASE),
    re.compile(r">\s*[a-zA-Z]:\\", re.IGNORECASE),
    re.compile(r"\bdiskpart\b", re.IGNORECASE),
]


def _blocked_patterns() -> list[re.Pattern[str]]:
    if get_os_family() == "windows":
        return _UNIX_BLOCKED_PATTERNS + _WINDOWS_BLOCKED_PATTERNS
    return _UNIX_BLOCKED_PATTERNS


def _is_command_blocked(command: str) -> str | None:
    if not settings.shell_tool_block_dangerous:
        return None
    normalized = command.strip()
    if not normalized:
        return "command is required"
    for pattern in _blocked_patterns():
        if pattern.search(normalized):
            return "Command blocked by safety policy"
    return None


def run_shell(args: dict[str, Any]) -> str:
    command = str(args.get("command", "")).strip()
    cwd_arg = args.get("cwd")
    cwd_str = str(cwd_arg).strip() if cwd_arg is not None else ""

    blocked = _is_command_blocked(command)
    if blocked:
        return json.dumps({"error": blocked}, ensure_ascii=False)

    timeout = float(args.get("timeout", settings.shell_tool_timeout))
    timeout = min(max(1.0, timeout), settings.shell_tool_max_timeout)

    workdir, workdir_error = resolve_exec_workdir(cwd_str or None)
    if workdir_error or workdir is None:
        return json.dumps({"error": workdir_error}, ensure_ascii=False)

    extra_env: dict[str, str] = {}
    env_arg = args.get("env")
    if isinstance(env_arg, dict):
        extra_env = {str(key): str(value) for key, value in env_arg.items()}

    start = __import__("time").perf_counter()
    try:
        completed = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(workdir),
            env=build_subprocess_env(extra_env),
        )
    except subprocess.TimeoutExpired:
        return json.dumps(
            timeout_payload(command=command, cwd=workdir, timeout=timeout),
            ensure_ascii=False,
        )
    except OSError as exc:
        return json.dumps({"error": str(exc), "command": command, "cwd": str(workdir)}, ensure_ascii=False)

    payload = subprocess_result_payload(
        command=command,
        cwd=workdir,
        completed=completed,
        max_output_bytes=settings.shell_tool_max_output_bytes,
        duration_ms=measure_duration_ms(start),
        extra={"runtime": get_runtime_info()},
    )
    return json.dumps(payload, ensure_ascii=False)


RUN_SHELL_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "command": {
            "type": "string",
            "description": (
                "Shell command to run, e.g. 'npm test', 'pytest -q', 'git status'. "
                "Executed in the session working directory by default."
            ),
        },
        "cwd": {
            "type": "string",
            "description": "Working directory. Must be under allowed directories.",
        },
        "timeout": {
            "type": "number",
            "description": "Timeout in seconds.",
        },
        "env": {
            "type": "object",
            "description": "Extra environment variables for this command.",
            "additionalProperties": {"type": "string"},
        },
    },
    "required": ["command"],
}
