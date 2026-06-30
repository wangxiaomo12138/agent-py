from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from agent_demo.config import settings
from agent_demo.core.tools.exec_utils import (
    build_subprocess_env,
    measure_duration_ms,
    resolve_exec_workdir,
    timeout_payload,
    truncate_output,
)
from agent_demo.core.tools.file_paths import resolve_allowed_path


def run_python(args: dict[str, Any]) -> str:
    code = str(args.get("code", "")).strip()
    script_path = str(args.get("path", "")).strip()
    cwd_arg = args.get("cwd")
    cwd_str = str(cwd_arg).strip() if cwd_arg is not None else ""

    timeout = float(args.get("timeout", settings.python_tool_timeout))
    timeout = min(max(1.0, timeout), settings.python_tool_timeout)

    if not code and not script_path:
        return json.dumps({"error": "code or path is required"}, ensure_ascii=False)

    workdir, workdir_error = resolve_exec_workdir(cwd_str or None)
    if workdir_error or workdir is None:
        return json.dumps({"error": workdir_error}, ensure_ascii=False)

    command: list[str]
    temp_file: Path | None = None
    source = "code"

    if script_path:
        resolved, error = resolve_allowed_path(script_path)
        if error or resolved is None:
            return json.dumps({"error": error}, ensure_ascii=False)
        if not resolved.exists():
            return json.dumps({"error": f"Script not found: {resolved}"}, ensure_ascii=False)
        if not resolved.is_file():
            return json.dumps({"error": f"Not a file: {resolved}"}, ensure_ascii=False)
        if resolved.suffix.lower() != ".py":
            return json.dumps({"error": "path must point to a .py file"}, ensure_ascii=False)
        command = [sys.executable, str(resolved)]
        source = "path"
    else:
        try:
            fd, temp_name = tempfile.mkstemp(suffix=".py", dir=workdir)
            os.close(fd)
            temp_file = Path(temp_name)
            temp_file.write_text(code, encoding="utf-8")
            command = [sys.executable, str(temp_file)]
        except OSError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    start = __import__("time").perf_counter()
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(workdir),
            env=build_subprocess_env(),
        )
    except subprocess.TimeoutExpired:
        return json.dumps(
            timeout_payload(command=" ".join(command), cwd=workdir, timeout=timeout),
            ensure_ascii=False,
        )
    except OSError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
    finally:
        if temp_file is not None:
            temp_file.unlink(missing_ok=True)

    stdout, stdout_truncated = truncate_output(completed.stdout or "", settings.python_tool_max_output_bytes)
    stderr, stderr_truncated = truncate_output(completed.stderr or "", settings.python_tool_max_output_bytes)

    payload: dict[str, Any] = {
        "source": source,
        "cwd": str(workdir),
        "exit_code": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "success": completed.returncode == 0,
        "duration_ms": measure_duration_ms(start),
    }
    if source == "path":
        payload["path"] = script_path
    if stdout_truncated or stderr_truncated:
        payload["output_truncated"] = True
        payload["max_output_bytes"] = settings.python_tool_max_output_bytes
    return json.dumps(payload, ensure_ascii=False)


RUN_PYTHON_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "code": {
            "type": "string",
            "description": "Python source code to execute. Use this or path.",
        },
        "path": {
            "type": "string",
            "description": "Path to an existing .py script under allowed directories.",
        },
        "cwd": {
            "type": "string",
            "description": "Working directory for execution. Must be under allowed directories.",
        },
        "timeout": {
            "type": "number",
            "description": "Execution timeout in seconds.",
        },
    },
}
