from __future__ import annotations

import ast
import json
import math
import operator
from datetime import datetime, timezone
from typing import Any

from agent_demo.core.runtime_info import build_run_shell_tool_description
from agent_demo.core.tools.document_tool import (
    READ_DOCUMENT_TOOL_SCHEMA,
    read_document,
)
from agent_demo.core.tools.file_tool import (
    CREATE_FILE_TOOL_SCHEMA,
    DELETE_PATH_TOOL_SCHEMA,
    EDIT_FILE_TOOL_SCHEMA,
    GLOB_FILES_TOOL_SCHEMA,
    LIST_DIRECTORY_TOOL_SCHEMA,
    MOVE_PATH_TOOL_SCHEMA,
    READ_FILE_TOOL_SCHEMA,
    WRITE_FILE_TOOL_SCHEMA,
    create_file,
    delete_path,
    edit_file,
    glob_files,
    list_directory,
    move_path,
    read_file,
    write_file,
)
from agent_demo.core.tools.grep_tool import GREP_TOOL_SCHEMA, grep
from agent_demo.core.tools.patch_tool import APPLY_PATCH_TOOL_SCHEMA, apply_patch
from agent_demo.core.tools.git_tool import (
    GIT_DIFF_TOOL_SCHEMA,
    GIT_LOG_TOOL_SCHEMA,
    GIT_STATUS_TOOL_SCHEMA,
    git_diff,
    git_log,
    git_status,
)
from agent_demo.core.tools.python_tool import RUN_PYTHON_TOOL_SCHEMA, run_python
from agent_demo.core.tools.shell_tool import RUN_SHELL_TOOL_SCHEMA, run_shell
from agent_demo.core.tools.browser_tool import (
    INSPECT_PAGE_TOOL_SCHEMA,
    RUN_BROWSER_SCRIPT_TOOL_SCHEMA,
    inspect_page,
    run_browser_script,
)
from agent_demo.core.tools.http_tool import (
    HTTP_REQUEST_TOOL_SCHEMA,
    execute_http_request,
)
from agent_demo.core.tools.registry import ToolDefinition, ToolRegistry


def _safe_eval_expression(expression: str) -> float:
    allowed_operators = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in allowed_operators:
            return allowed_operators[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in allowed_operators:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise ValueError("Division by zero")
            return allowed_operators[type(node.op)](left, right)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            func_name = node.func.id
            if func_name in {"sqrt", "sin", "cos", "tan", "log", "log10", "abs"}:
                func = getattr(math, func_name)
                args = [_eval(arg) for arg in node.args]
                return float(func(*args))
        raise ValueError(f"Unsupported expression: {expression}")

    tree = ast.parse(expression, mode="eval")
    return _eval(tree)


def register_builtin_tools(registry: ToolRegistry, skill_loader: Any) -> None:
    def calculator(args: dict[str, Any]) -> str:
        expression = str(args.get("expression", "")).strip()
        if not expression:
            return json.dumps({"error": "expression is required"}, ensure_ascii=False)
        try:
            result = _safe_eval_expression(expression)
            return json.dumps({"expression": expression, "result": result}, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    def get_current_time(_: dict[str, Any]) -> str:
        now = datetime.now(timezone.utc)
        return json.dumps(
            {
                "iso8601": now.isoformat(),
                "timestamp": int(now.timestamp()),
                "timezone": "UTC",
            },
            ensure_ascii=False,
        )

    def list_skills(_: dict[str, Any]) -> str:
        skills = [
            {
                "name": skill.name,
                "description": skill.description,
                "path": str(skill.path),
            }
            for skill in skill_loader.list_skills()
        ]
        return json.dumps({"skills": skills, "count": len(skills)}, ensure_ascii=False)

    def read_skill(args: dict[str, Any]) -> str:
        name = str(args.get("name", "")).strip()
        if not name:
            return json.dumps({"error": "name is required"}, ensure_ascii=False)
        skill = skill_loader.get_skill(name)
        if skill is None:
            return json.dumps({"error": f"Skill not found: {name}"}, ensure_ascii=False)
        return json.dumps(
            {
                "name": skill.name,
                "description": skill.description,
                "content": skill.content,
            },
            ensure_ascii=False,
        )

    registry.register(
        ToolDefinition(
            name="calculator",
            description="Evaluate a safe math expression. Supports +, -, *, /, %, ** and sqrt/sin/cos/tan/log.",
            parameters={
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "Math expression, e.g. '(2 + 3) * sqrt(16)'",
                    }
                },
                "required": ["expression"],
            },
            handler=calculator,
        )
    )
    registry.register(
        ToolDefinition(
            name="get_current_time",
            description="Get the current UTC time.",
            parameters={"type": "object", "properties": {}},
            handler=get_current_time,
        )
    )
    registry.register(
        ToolDefinition(
            name="http_request",
            description=(
                "Call an external HTTP API. Supports GET/POST/PUT/PATCH/DELETE/HEAD, "
                "headers, query params, JSON body, and returns status, headers, and body."
            ),
            parameters=HTTP_REQUEST_TOOL_SCHEMA,
            handler=execute_http_request,
        )
    )
    registry.register(
        ToolDefinition(
            name="glob_files",
            description=(
                "Find local files by glob pattern within allowed directories. "
                "Examples: '*.py', '**/*.md', 'src/**/*.json'."
            ),
            parameters=GLOB_FILES_TOOL_SCHEMA,
            handler=glob_files,
        )
    )
    registry.register(
        ToolDefinition(
            name="list_directory",
            description=(
                "List the file and folder structure of a directory. "
                "Recurses into all subdirectories to the deepest level by default. "
                "Skips node_modules, .git, __pycache__, and .gitignore patterns by default."
            ),
            parameters=LIST_DIRECTORY_TOOL_SCHEMA,
            handler=list_directory,
        )
    )
    registry.register(
        ToolDefinition(
            name="grep",
            description=(
                "Search file contents by regex or fixed string within allowed directories. "
                "Uses ripgrep when available, otherwise falls back to a Python search. "
                "Respects .gitignore and common vendor directory ignores by default."
            ),
            parameters=GREP_TOOL_SCHEMA,
            handler=grep,
        )
    )
    registry.register(
        ToolDefinition(
            name="git_status",
            description=(
                "Show git working tree status for the repository containing the working directory. "
                "Returns branch, staged/unstaged/untracked file lists."
            ),
            parameters=GIT_STATUS_TOOL_SCHEMA,
            handler=git_status,
        )
    )
    registry.register(
        ToolDefinition(
            name="git_diff",
            description=(
                "Show git diff for unstaged or staged changes. "
                "Use staged=true for index changes; optional file path filter."
            ),
            parameters=GIT_DIFF_TOOL_SCHEMA,
            handler=git_diff,
        )
    )
    registry.register(
        ToolDefinition(
            name="git_log",
            description=(
                "Show recent git commit history. "
                "Supports max_count and optional file path filter."
            ),
            parameters=GIT_LOG_TOOL_SCHEMA,
            handler=git_log,
        )
    )
    registry.register(
        ToolDefinition(
            name="read_file",
            description=(
                "Read a local text file in chunks to avoid context overflow. "
                "Prefer start_line/max_lines for code and logs; use offset/max_bytes for raw bytes. "
                "When has_more is true, call again with next_start_line or next_offset."
            ),
            parameters=READ_FILE_TOOL_SCHEMA,
            handler=read_file,
        )
    )
    registry.register(
        ToolDefinition(
            name="read_document",
            description=(
                "Read Excel (.xlsx/.xls), Word (.docx), or PDF (.pdf) in paginated chunks. "
                "Use start_row/start_page/start_paragraph and follow next_* fields when has_more is true."
            ),
            parameters=READ_DOCUMENT_TOOL_SCHEMA,
            handler=read_document,
        )
    )
    registry.register(
        ToolDefinition(
            name="create_file",
            description=(
                "Create a new text file under allowed directories. "
                "Fails if the file exists unless overwrite=true."
            ),
            parameters=CREATE_FILE_TOOL_SCHEMA,
            handler=create_file,
        )
    )
    registry.register(
        ToolDefinition(
            name="write_file",
            description=(
                "Write text to a local file under allowed directories. "
                "Supports overwrite or append, and can create missing files."
            ),
            parameters=WRITE_FILE_TOOL_SCHEMA,
            handler=write_file,
        )
    )
    registry.register(
        ToolDefinition(
            name="edit_file",
            description=(
                "Edit an existing text file without rewriting the whole file. "
                "Supports search_replace (old_text/new_text), batch edits, line replacement, and line insertion."
            ),
            parameters=EDIT_FILE_TOOL_SCHEMA,
            handler=edit_file,
        )
    )
    registry.register(
        ToolDefinition(
            name="apply_patch",
            description=(
                "Apply a unified diff patch to create, update, or delete files under allowed directories. "
                "Prefer this for multi-line or multi-file edits. Supports dry_run validation."
            ),
            parameters=APPLY_PATCH_TOOL_SCHEMA,
            handler=apply_patch,
        )
    )
    registry.register(
        ToolDefinition(
            name="delete_path",
            description=(
                "Delete a file or directory under allowed directories. "
                "Set recursive=true when deleting a directory."
            ),
            parameters=DELETE_PATH_TOOL_SCHEMA,
            handler=delete_path,
        )
    )
    registry.register(
        ToolDefinition(
            name="move_path",
            description=(
                "Move or rename a file/directory within allowed directories. "
                "Destination may be an existing directory or a new path."
            ),
            parameters=MOVE_PATH_TOOL_SCHEMA,
            handler=move_path,
        )
    )
    registry.register(
        ToolDefinition(
            name="run_shell",
            description=build_run_shell_tool_description(),
            parameters=RUN_SHELL_TOOL_SCHEMA,
            handler=run_shell,
        )
    )
    registry.register(
        ToolDefinition(
            name="run_python",
            description=(
                "Execute Python code or a .py script in an allowed directory. "
                "Returns stdout, stderr, and exit code with timeout and output limits."
            ),
            parameters=RUN_PYTHON_TOOL_SCHEMA,
            handler=run_python,
        )
    )
    registry.register(
        ToolDefinition(
            name="inspect_page",
            description=(
                "Open a page in browser and return DOM structure summary: outline, tables, "
                "forms, pagination, and CSS selectors. Supports CDP for logged-in pages."
            ),
            parameters=INSPECT_PAGE_TOOL_SCHEMA,
            handler=inspect_page,
        )
    )
    registry.register(
        ToolDefinition(
            name="run_browser_script",
            description=(
                "Open a page and execute a local JavaScript file in browser context. "
                "Supports headless launch or connecting to an already open Chrome/Edge via CDP "
                "(reuses logged-in cookies when connected)."
            ),
            parameters=RUN_BROWSER_SCRIPT_TOOL_SCHEMA,
            handler=run_browser_script,
        )
    )
    registry.register(
        ToolDefinition(
            name="list_skills",
            description="List all available skills that can be loaded and followed.",
            parameters={"type": "object", "properties": {}},
            handler=list_skills,
            source="skill",
        )
    )
    registry.register(
        ToolDefinition(
            name="read_skill",
            description="Read the full instructions of a skill by name before applying it.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Skill name, e.g. 'weather-assistant'",
                    }
                },
                "required": ["name"],
            },
            handler=read_skill,
            source="skill",
        )
    )
