from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from agent_demo.config import settings
from agent_demo.core.tools.exec_utils import resolve_exec_workdir
from agent_demo.core.tools.file_paths import resolve_allowed_path, resolve_search_base
from agent_demo.core.tools.path_ignore import build_ignore_matcher, iter_files_respecting_ignore


def _parse_ignore_args(args: dict[str, Any]) -> tuple[bool, bool, list[str]]:
    include_hidden = bool(args.get("include_hidden", False))
    use_gitignore = bool(args.get("use_gitignore", True))
    raw_patterns = args.get("ignore_patterns")
    patterns: list[str] = []
    if isinstance(raw_patterns, list):
        patterns = [str(item).strip() for item in raw_patterns if str(item).strip()]
    return include_hidden, use_gitignore, patterns


def _clamp_max_results(value: int) -> int:
    return min(max(1, value), settings.grep_tool_max_results)


def _is_probably_binary(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            chunk = handle.read(8192)
    except OSError:
        return True
    return b"\x00" in chunk


def _compile_pattern(pattern: str, *, fixed_string: bool, ignore_case: bool) -> re.Pattern[str]:
    flags = re.IGNORECASE if ignore_case else 0
    if fixed_string:
        return re.compile(re.escape(pattern), flags)
    return re.compile(pattern, flags)


def _search_python(
    files: list[Path],
    compiled: re.Pattern[str],
    *,
    max_results: int,
    context_before: int,
    context_after: int,
) -> tuple[list[dict[str, Any]], bool]:
    matches: list[dict[str, Any]] = []
    truncated = False

    for file_path in files:
        if truncated:
            break
        if _is_probably_binary(file_path):
            continue
        try:
            lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue

        for index, line in enumerate(lines):
            if not compiled.search(line):
                continue
            start = max(0, index - context_before)
            end = min(len(lines), index + context_after + 1)
            matches.append(
                {
                    "path": str(file_path),
                    "line": index + 1,
                    "content": line,
                    "context_before": lines[start:index],
                    "context_after": lines[index + 1 : end],
                }
            )
            if len(matches) >= max_results:
                truncated = True
                break

    return matches, truncated


def _search_ripgrep(
    pattern: str,
    search_paths: list[Path],
    matcher,
    *,
    fixed_string: bool,
    ignore_case: bool,
    glob_pattern: str | None,
    max_results: int,
    context_before: int,
    context_after: int,
) -> tuple[list[dict[str, Any]], bool, str | None]:
    rg_path = shutil.which("rg")
    if not rg_path:
        return [], False, None

    command = [
        rg_path,
        "--json",
        "--line-number",
        "--color=never",
        "--max-count",
        str(max_results),
    ]
    if fixed_string:
        command.append("--fixed-strings")
    if ignore_case:
        command.append("--ignore-case")
    if context_before > 0:
        command.extend(["-B", str(context_before)])
    if context_after > 0:
        command.extend(["-A", str(context_after)])
    command.extend(matcher.ripgrep_glob_args())
    if glob_pattern:
        command.extend(["--glob", glob_pattern])
    command.append(pattern)
    command.extend(str(path) for path in search_paths)

    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=settings.grep_tool_timeout,
        )
    except (subprocess.TimeoutExpired, OSError):
        return [], False, None

    if completed.returncode not in (0, 1):
        return [], False, None

    matches: list[dict[str, Any]] = []
    truncated = False
    current: dict[str, Any] | None = None

    for raw_line in completed.stdout.splitlines():
        if not raw_line.strip():
            continue
        try:
            item = json.loads(raw_line)
        except json.JSONDecodeError:
            continue

        message_type = item.get("type")
        data = item.get("data") or {}

        if message_type == "begin":
            path_data = data.get("path") or {}
            current = {
                "path": path_data.get("text", ""),
                "context_before": [],
                "context_after": [],
            }
            continue

        if current is None:
            continue

        if message_type == "context":
            lines_data = data.get("lines") or {}
            text = str(lines_data.get("text", "")).rstrip("\n")
            if current.get("line") is None:
                current["context_before"].append(text)
            else:
                current["context_after"].append(text)
            continue

        if message_type == "match":
            lines_data = data.get("lines") or {}
            if current is None:
                path_data = data.get("path") or {}
                matches.append(
                    {
                        "path": path_data.get("text", ""),
                        "line": data.get("line_number"),
                        "content": str(lines_data.get("text", "")).rstrip("\n"),
                        "context_before": [],
                        "context_after": [],
                    }
                )
                if len(matches) >= max_results:
                    truncated = True
                    break
                continue
            current["line"] = data.get("line_number")
            current["content"] = str(lines_data.get("text", "")).rstrip("\n")
            continue

        if message_type == "end":
            if current.get("line") is not None:
                matches.append(
                    {
                        "path": current.get("path", ""),
                        "line": current.get("line"),
                        "content": current.get("content", ""),
                        "context_before": list(current.get("context_before", [])),
                        "context_after": list(current.get("context_after", [])),
                    }
                )
                if len(matches) >= max_results:
                    truncated = True
                    break
            current = None

    return matches, truncated, "ripgrep"


def grep(args: dict[str, Any]) -> str:
    pattern = str(args.get("pattern", "")).strip()
    if not pattern:
        return json.dumps({"error": "pattern is required"}, ensure_ascii=False)

    path_arg = args.get("path")
    if path_arg is None:
        path_arg = args.get("directory")
    path_str = str(path_arg).strip() if path_arg is not None else ""

    fixed_string = bool(args.get("fixed_string", False))
    ignore_case = bool(args.get("ignore_case", False))
    include_hidden, use_gitignore, ignore_patterns = _parse_ignore_args(args)
    glob_pattern = args.get("glob")
    glob_str = str(glob_pattern).strip() if glob_pattern is not None else None
    if glob_str == "":
        glob_str = None

    max_results = _clamp_max_results(int(args.get("max_results", settings.grep_tool_default_max_results)))
    context_before = max(0, min(int(args.get("context_before", 0)), settings.grep_tool_max_context))
    context_after = max(0, min(int(args.get("context_after", 0)), settings.grep_tool_max_context))

    search_paths: list[Path]
    if path_str:
        resolved, error = resolve_allowed_path(path_str)
        if error or resolved is None:
            return json.dumps({"error": error}, ensure_ascii=False)
        if not resolved.exists():
            return json.dumps({"error": f"Path not found: {resolved}"}, ensure_ascii=False)
        search_paths = [resolved]
    else:
        workdir, workdir_error = resolve_exec_workdir(None)
        if workdir is not None:
            search_paths = [workdir]
        else:
            base, error = resolve_search_base(None)
            if error or base is None:
                return json.dumps({"error": error or "No search path available"}, ensure_ascii=False)
            search_paths = [base]

    matcher_root = search_paths[0] if search_paths[0].is_dir() else search_paths[0].parent
    matcher = build_ignore_matcher(
        matcher_root,
        include_hidden=include_hidden,
        use_gitignore=use_gitignore,
        ignore_patterns=ignore_patterns,
    )

    files: list[Path] = []
    for search_path in search_paths:
        files.extend(
            iter_files_respecting_ignore(
                search_path,
                matcher,
                glob_pattern=glob_str,
            )
        )

    engine = "python"
    matches: list[dict[str, Any]]
    truncated: bool

    rg_matches, rg_truncated, rg_engine = _search_ripgrep(
        pattern,
        search_paths,
        matcher,
        fixed_string=fixed_string,
        ignore_case=ignore_case,
        glob_pattern=glob_str,
        max_results=max_results,
        context_before=context_before,
        context_after=context_after,
    )
    if rg_engine:
        matches, truncated = rg_matches, rg_truncated
        engine = rg_engine
    else:
        try:
            compiled = _compile_pattern(pattern, fixed_string=fixed_string, ignore_case=ignore_case)
        except re.error as exc:
            return json.dumps({"error": f"Invalid pattern: {exc}"}, ensure_ascii=False)
        matches, truncated = _search_python(
            files,
            compiled,
            max_results=max_results,
            context_before=context_before,
            context_after=context_after,
        )
        engine = "python"

    payload: dict[str, Any] = {
        "pattern": pattern,
        "paths": [str(path) for path in search_paths],
        "engine": engine,
        "count": len(matches),
        "truncated": truncated,
        "matches": matches,
        "use_gitignore": use_gitignore,
        "include_hidden": include_hidden,
    }
    if truncated:
        payload["hint"] = f"Increase max_results (max {settings.grep_tool_max_results}) or narrow the search path."
    return json.dumps(payload, ensure_ascii=False)


GREP_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "pattern": {
            "type": "string",
            "description": "Regex or fixed string to search for in file contents.",
        },
        "path": {
            "type": "string",
            "description": "File or directory to search. Defaults to session working directory or allowed root.",
        },
        "directory": {
            "type": "string",
            "description": "Alias of path.",
        },
        "glob": {
            "type": "string",
            "description": "Limit to matching file names, e.g. '*.py' or '*.ts'.",
        },
        "fixed_string": {
            "type": "boolean",
            "description": "Treat pattern as literal text instead of regex. Defaults to false.",
        },
        "ignore_case": {
            "type": "boolean",
            "description": "Case-insensitive search. Defaults to false.",
        },
        "include_hidden": {
            "type": "boolean",
            "description": "Include dotfiles and vendor directories. Defaults to false.",
        },
        "use_gitignore": {
            "type": "boolean",
            "description": "Apply .gitignore rules from the search root. Defaults to true.",
        },
        "ignore_patterns": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Additional glob patterns to ignore.",
        },
        "max_results": {
            "type": "integer",
            "description": "Maximum matches to return.",
        },
        "context_before": {
            "type": "integer",
            "description": "Lines of context before each match.",
        },
        "context_after": {
            "type": "integer",
            "description": "Lines of context after each match.",
        },
    },
    "required": ["pattern"],
}
