from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from agent_demo.config import settings
from agent_demo.core.tools.exec_utils import (
    build_subprocess_env,
    measure_duration_ms,
    resolve_exec_workdir,
    truncate_output,
)


def _run_git(
    args: list[str],
    *,
    cwd: Path,
    timeout: float | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    if shutil.which("git") is None:
        return None, "git is not installed or not on PATH"

    command = ["git", *args]
    limit = timeout if timeout is not None else settings.git_tool_timeout
    start = __import__("time").perf_counter()
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=limit,
            cwd=str(cwd),
            env=build_subprocess_env(),
        )
    except subprocess.TimeoutExpired:
        return None, f"Execution timed out after {limit} seconds"
    except OSError as exc:
        return None, str(exc)

    stdout, stdout_truncated = truncate_output(
        completed.stdout or "",
        settings.git_tool_max_output_bytes,
    )
    stderr, stderr_truncated = truncate_output(
        completed.stderr or "",
        settings.git_tool_max_output_bytes,
    )
    payload: dict[str, Any] = {
        "command": " ".join(command),
        "cwd": str(cwd),
        "exit_code": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "success": completed.returncode == 0,
        "duration_ms": measure_duration_ms(start),
    }
    if stdout_truncated or stderr_truncated:
        payload["output_truncated"] = True
        payload["max_output_bytes"] = settings.git_tool_max_output_bytes
    return payload, None


def _resolve_git_cwd(path_str: str | None) -> tuple[Path | None, str | None]:
    if path_str and path_str.strip():
        workdir, error = resolve_exec_workdir(path_str.strip())
        if error or workdir is None:
            return None, error
        start_dir = workdir
    else:
        workdir, error = resolve_exec_workdir(None)
        if error or workdir is None:
            return None, error
        start_dir = workdir

    payload, run_error = _run_git(
        ["rev-parse", "--show-toplevel"],
        cwd=start_dir,
    )
    if run_error:
        return None, run_error
    assert payload is not None
    if not payload["success"]:
        detail = payload.get("stderr") or payload.get("stdout") or "Not a git repository"
        return None, detail.strip()
    top_level = Path(payload["stdout"].strip()).resolve()
    return top_level, None


def git_status(args: dict[str, Any]) -> str:
    cwd_arg = args.get("cwd") or args.get("path")
    cwd_str = str(cwd_arg).strip() if cwd_arg is not None else ""
    repo_root, error = _resolve_git_cwd(cwd_str or None)
    if error or repo_root is None:
        return json.dumps({"error": error}, ensure_ascii=False)

    git_args = ["status", "--porcelain=v1", "-b"]
    if bool(args.get("untracked_files", True)):
        git_args.append("-u")
    payload, run_error = _run_git(git_args, cwd=repo_root)
    if run_error:
        return json.dumps({"error": run_error}, ensure_ascii=False)
    assert payload is not None

    branch = ""
    staged: list[dict[str, str]] = []
    unstaged: list[dict[str, str]] = []
    untracked: list[str] = []
    for line in payload.get("stdout", "").splitlines():
        if line.startswith("## "):
            branch = line[3:].strip()
            continue
        if not line.strip():
            continue
        x, y, path = line[0], line[1], line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        entry = {"path": path, "index": x, "worktree": y}
        if x == "?" and y == "?":
            untracked.append(path)
        else:
            if x != " ":
                staged.append(entry)
            if y != " ":
                unstaged.append(entry)

    result = {
        **payload,
        "repo_root": str(repo_root),
        "branch": branch,
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
        "clean": not staged and not unstaged and not untracked,
    }
    return json.dumps(result, ensure_ascii=False)


def git_diff(args: dict[str, Any]) -> str:
    cwd_arg = args.get("cwd") or args.get("path")
    cwd_str = str(cwd_arg).strip() if cwd_arg is not None else ""
    repo_root, error = _resolve_git_cwd(cwd_str or None)
    if error or repo_root is None:
        return json.dumps({"error": error}, ensure_ascii=False)

    git_args = ["diff"]
    if bool(args.get("staged", False)):
        git_args.append("--staged")
    if bool(args.get("stat", False)):
        git_args.append("--stat")

    path_filter = str(args.get("file", "")).strip() or str(args.get("path_filter", "")).strip()
    if path_filter:
        git_args.extend(["--", path_filter])

    payload, run_error = _run_git(git_args, cwd=repo_root)
    if run_error:
        return json.dumps({"error": run_error}, ensure_ascii=False)
    assert payload is not None
    payload["repo_root"] = str(repo_root)
    payload["has_diff"] = bool(payload.get("stdout", "").strip())
    return json.dumps(payload, ensure_ascii=False)


def git_log(args: dict[str, Any]) -> str:
    cwd_arg = args.get("cwd") or args.get("path")
    cwd_str = str(cwd_arg).strip() if cwd_arg is not None else ""
    repo_root, error = _resolve_git_cwd(cwd_str or None)
    if error or repo_root is None:
        return json.dumps({"error": error}, ensure_ascii=False)

    max_count = int(args.get("max_count", settings.git_tool_default_log_count))
    max_count = min(max(1, max_count), settings.git_tool_max_log_count)

    git_args = ["log", f"--max-count={max_count}", "--date=iso", "--pretty=format:%H|%h|%an|%ad|%s"]
    if bool(args.get("oneline", True)):
        git_args = ["log", f"--max-count={max_count}", "--oneline"]

    path_filter = str(args.get("file", "")).strip() or str(args.get("path_filter", "")).strip()
    if path_filter:
        git_args.extend(["--", path_filter])

    payload, run_error = _run_git(git_args, cwd=repo_root)
    if run_error:
        return json.dumps({"error": run_error}, ensure_ascii=False)
    assert payload is not None

    commits: list[dict[str, str]] = []
    if bool(args.get("oneline", True)):
        for line in payload.get("stdout", "").splitlines():
            if not line.strip():
                continue
            hash_short = line.split(" ", 1)[0]
            subject = line.split(" ", 1)[1] if " " in line else ""
            commits.append({"short_hash": hash_short, "subject": subject, "raw": line})
    else:
        for line in payload.get("stdout", "").splitlines():
            if not line.strip():
                continue
            parts = line.split("|", 4)
            if len(parts) != 5:
                commits.append({"raw": line})
                continue
            commits.append(
                {
                    "hash": parts[0],
                    "short_hash": parts[1],
                    "author": parts[2],
                    "date": parts[3],
                    "subject": parts[4],
                }
            )

    result = {
        **payload,
        "repo_root": str(repo_root),
        "count": len(commits),
        "commits": commits,
    }
    return json.dumps(result, ensure_ascii=False)


GIT_STATUS_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "cwd": {
            "type": "string",
            "description": "Directory inside the git repository. Defaults to session working directory.",
        },
        "path": {"type": "string", "description": "Alias of cwd."},
        "untracked_files": {
            "type": "boolean",
            "description": "Include untracked files in porcelain output. Defaults to true.",
        },
    },
}

GIT_DIFF_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "cwd": {
            "type": "string",
            "description": "Directory inside the git repository. Defaults to session working directory.",
        },
        "path": {"type": "string", "description": "Alias of cwd."},
        "staged": {
            "type": "boolean",
            "description": "Show staged changes (git diff --staged). Defaults to false.",
        },
        "stat": {
            "type": "boolean",
            "description": "Include diffstat summary. Defaults to false.",
        },
        "file": {
            "type": "string",
            "description": "Optional path filter for a single file.",
        },
        "path_filter": {
            "type": "string",
            "description": "Alias of file.",
        },
    },
}

GIT_LOG_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "cwd": {
            "type": "string",
            "description": "Directory inside the git repository. Defaults to session working directory.",
        },
        "path": {"type": "string", "description": "Alias of cwd."},
        "max_count": {
            "type": "integer",
            "description": "Maximum number of commits to return.",
        },
        "oneline": {
            "type": "boolean",
            "description": "Use compact one-line log format. Defaults to true.",
        },
        "file": {
            "type": "string",
            "description": "Optional path filter for commits touching a file.",
        },
        "path_filter": {
            "type": "string",
            "description": "Alias of file.",
        },
    },
}
