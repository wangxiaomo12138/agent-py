from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_demo.config import settings
from agent_demo.core.tools.file_paths import resolve_allowed_path

_HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

_DEV_NULL = "/dev/null"


@dataclass
class Hunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class FilePatch:
    old_path: str
    new_path: str
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def is_create(self) -> bool:
        return self.old_path == _DEV_NULL

    @property
    def is_delete(self) -> bool:
        return self.new_path == _DEV_NULL

    @property
    def target_path(self) -> str:
        if self.is_delete:
            return self.old_path
        return self.new_path


def _normalize_patch_path(raw: str) -> str:
    value = raw.strip().strip('"').strip("'")
    if value.startswith("a/") or value.startswith("b/"):
        value = value[2:]
    return value


def _parse_hunk_header(line: str) -> Hunk | None:
    match = _HUNK_HEADER.match(line.strip())
    if not match:
        return None
    old_start = int(match.group(1))
    old_count = int(match.group(2) or "1")
    new_start = int(match.group(3))
    new_count = int(match.group(4) or "1")
    if old_start == 0:
        old_start = 1
        old_count = 0
    if new_start == 0:
        new_start = 1
        new_count = 0
    return Hunk(old_start=old_start, old_count=old_count, new_start=new_start, new_count=new_count)


def parse_unified_patch(patch_text: str) -> tuple[list[FilePatch], str | None]:
    text = patch_text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return [], "patch is required"

    file_patches: list[FilePatch] = []
    current: FilePatch | None = None
    current_hunk: Hunk | None = None

    for raw_line in text.split("\n"):
        line = raw_line.rstrip("\n")
        if line.startswith("--- "):
            current = FilePatch(
                old_path=_normalize_patch_path(line[4:]),
                new_path="",
            )
            file_patches.append(current)
            current_hunk = None
            continue
        if current is None:
            if line.startswith("diff --git") or line.startswith("index ") or not line.strip():
                continue
            return [], "Invalid patch: expected file header starting with ---"
        if line.startswith("+++ "):
            current.new_path = _normalize_patch_path(line[4:])
            continue
        if line.startswith("@@"):
            current_hunk = _parse_hunk_header(line)
            if current_hunk is None:
                return [], f"Invalid hunk header: {line}"
            current.hunks.append(current_hunk)
            continue
        if current_hunk is None:
            if line.startswith(("diff --git", "index ", "\\ No newline")):
                continue
            if not line.strip():
                continue
            return [], "Patch line found outside of hunk"
        if not line:
            continue
        prefix = line[0]
        if prefix not in {" ", "+", "-", "\\"}:
            return [], f"Invalid hunk line prefix: {line[:20]}"
        current_hunk.lines.append((prefix, line[1:]))

    if not file_patches:
        return [], "No file sections found in patch"
    for item in file_patches:
        if not item.new_path:
            return [], "Missing +++ header for a file section"
        if not item.hunks and not item.is_create and not item.is_delete:
            return [], f"No hunks found for {item.target_path}"
    return file_patches, None


def _split_lines(text: str) -> list[str]:
    if not text:
        return []
    lines = text.splitlines()
    if text.endswith(("\n", "\r\n", "\r")):
        return lines
    return lines


def _join_lines(lines: list[str]) -> str:
    if not lines:
        return ""
    return "\n".join(lines) + "\n"


def _line_equal(left: str, right: str) -> bool:
    return left.rstrip("\r\n") == right.rstrip("\r\n")


def _apply_hunk(lines: list[str], hunk: Hunk) -> tuple[list[str], str | None]:
    index = hunk.old_start - 1
    if index < 0 or index > len(lines):
        return lines, f"Hunk old_start {hunk.old_start} out of range (file has {len(lines)} lines)"

    cursor = index
    new_segment: list[str] = []
    old_consumed = 0

    for prefix, text in hunk.lines:
        if prefix == "\\":
            continue
        if prefix == " ":
            if cursor >= len(lines):
                return lines, f"Context line missing at {cursor + 1}: {text!r}"
            if not _line_equal(lines[cursor], text):
                return (
                    lines,
                    f"Context mismatch at line {cursor + 1}. Expected {text!r}, got {lines[cursor]!r}",
                )
            new_segment.append(lines[cursor])
            cursor += 1
            old_consumed += 1
        elif prefix == "-":
            if cursor >= len(lines):
                return lines, f"Removal line missing at {cursor + 1}: {text!r}"
            if not _line_equal(lines[cursor], text):
                return (
                    lines,
                    f"Removal mismatch at line {cursor + 1}. Expected {text!r}, got {lines[cursor]!r}",
                )
            cursor += 1
            old_consumed += 1
        elif prefix == "+":
            new_segment.append(text)

    if old_consumed != hunk.old_count:
        return lines, f"Hunk old_count {hunk.old_count} does not match parsed removals ({old_consumed})"

    updated = lines[:index] + new_segment + lines[index + old_consumed:]
    return updated, None


def _apply_file_patch(resolved: Path, file_patch: FilePatch) -> tuple[str, str | None]:
    if file_patch.is_delete:
        if not resolved.exists():
            return "delete", f"File not found: {resolved}"
        if resolved.is_dir():
            return "delete", f"Not a file: {resolved}"
        resolved.unlink()
        return "delete", None

    if file_patch.is_create:
        lines: list[str] = []
        for hunk in file_patch.hunks:
            for prefix, text in hunk.lines:
                if prefix == "+":
                    lines.append(text)
                elif prefix == " ":
                    lines.append(text)
        content = _join_lines(lines)
    else:
        if not resolved.exists():
            return "update", f"File not found: {resolved}"
        if not resolved.is_file():
            return "update", f"Not a file: {resolved}"
        lines = _split_lines(resolved.read_text(encoding="utf-8"))
        for hunk in file_patch.hunks:
            lines, error = _apply_hunk(lines, hunk)
            if error:
                return "update", f"{resolved}: {error}"
        content = _join_lines(lines)

    raw = content.encode("utf-8")
    if len(raw) > settings.file_tool_max_write_bytes:
        return file_patch.target_path, (
            f"Result exceeds max write size ({settings.file_tool_max_write_bytes} bytes)"
        )

    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(content, encoding="utf-8")
    action = "create" if file_patch.is_create else "update"
    return action, None


def apply_patch(args: dict[str, Any]) -> str:
    patch_text = str(args.get("patch", "")).strip()
    if not patch_text:
        return json.dumps({"error": "patch is required"}, ensure_ascii=False)

    dry_run = bool(args.get("dry_run", False))
    create_directories = bool(args.get("create_directories", True))

    file_patches, parse_error = parse_unified_patch(patch_text)
    if parse_error:
        return json.dumps({"error": parse_error}, ensure_ascii=False)

    results: list[dict[str, Any]] = []
    for file_patch in file_patches:
        target = file_patch.target_path
        resolved, path_error = resolve_allowed_path(target)
        if path_error or resolved is None:
            return json.dumps({"error": path_error, "path": target}, ensure_ascii=False)

        if dry_run:
            action = "delete" if file_patch.is_delete else "create" if file_patch.is_create else "update"
            results.append({"path": str(resolved), "action": action, "hunks": len(file_patch.hunks)})
            continue

        if file_patch.is_create and create_directories:
            resolved.parent.mkdir(parents=True, exist_ok=True)

        existed = resolved.exists()
        action, error = _apply_file_patch(resolved, file_patch)
        if error:
            return json.dumps(
                {
                    "error": error,
                    "path": str(resolved),
                    "applied": results,
                },
                ensure_ascii=False,
            )
        results.append(
            {
                "path": str(resolved),
                "action": action,
                "created": action == "create" and not existed,
                "hunks": len(file_patch.hunks),
            }
        )

    return json.dumps(
        {
            "dry_run": dry_run,
            "files_changed": len(results),
            "results": results,
        },
        ensure_ascii=False,
    )


APPLY_PATCH_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "patch": {
            "type": "string",
            "description": (
                "Unified diff patch text. Supports multiple files with ---/+++ headers and @@ hunks. "
                "Use --- /dev/null for new files and +++ /dev/null for deletions."
            ),
        },
        "dry_run": {
            "type": "boolean",
            "description": "Validate and report changes without writing files. Defaults to false.",
        },
        "create_directories": {
            "type": "boolean",
            "description": "Create parent directories for new files. Defaults to true.",
        },
    },
    "required": ["patch"],
}
