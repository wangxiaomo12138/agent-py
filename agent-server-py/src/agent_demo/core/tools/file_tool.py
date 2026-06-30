from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from agent_demo.config import settings
from agent_demo.core.tools.file_paths import (
    allowed_roots,
    resolve_allowed_directory,
    resolve_allowed_path,
    resolve_search_base,
)
from agent_demo.core.tools.path_ignore import PathIgnoreMatcher, build_ignore_matcher


def _clamp_chunk_size(max_bytes: int) -> int:
    return min(max(1, max_bytes), settings.file_tool_max_read_bytes)


def _clamp_max_lines(max_lines: int) -> int:
    return min(max(1, max_lines), settings.file_tool_max_lines)


def _decode_chunk(raw: bytes, encoding: str) -> tuple[str, int]:
    """Decode bytes, trimming incomplete multibyte sequences at chunk boundaries."""
    try:
        return raw.decode(encoding), len(raw)
    except UnicodeDecodeError:
        for trim in range(1, min(4, len(raw))):
            try:
                return raw[:-trim].decode(encoding), len(raw) - trim
            except UnicodeDecodeError:
                continue
        raise


def _read_file_by_bytes(resolved: Path, encoding: str, offset: int, max_bytes: int) -> dict[str, Any]:
    size = resolved.stat().st_size
    offset = max(0, min(offset, size))

    with resolved.open("rb") as handle:
        handle.seek(offset)
        raw = handle.read(max_bytes)

    try:
        content, bytes_read = _decode_chunk(raw, encoding)
    except UnicodeDecodeError:
        return {
            "error": f"Failed to decode file as {encoding} at offset {offset}",
            "path": str(resolved),
            "size": size,
            "offset": offset,
        }

    next_offset = offset + bytes_read
    has_more = next_offset < size
    payload: dict[str, Any] = {
        "path": str(resolved),
        "size": size,
        "mode": "bytes",
        "encoding": encoding,
        "offset": offset,
        "bytes_read": bytes_read,
        "content": content,
        "has_more": has_more,
    }
    if has_more:
        payload["next_offset"] = next_offset
        payload["hint"] = f"Call read_file again with offset={next_offset} to continue."
    return payload


def _read_file_by_lines(
    resolved: Path,
    encoding: str,
    start_line: int,
    max_lines: int,
) -> dict[str, Any]:
    size = resolved.stat().st_size
    lines: list[str] = []
    current_line = 0
    has_more = False

    try:
        with resolved.open("r", encoding=encoding, errors="strict") as handle:
            for raw_line in handle:
                current_line += 1
                if current_line < start_line:
                    continue
                if len(lines) >= max_lines:
                    has_more = True
                    break
                lines.append(raw_line.rstrip("\n\r"))
            else:
                has_more = False
    except UnicodeDecodeError:
        return {
            "error": f"Failed to decode file as {encoding}",
            "path": str(resolved),
            "size": size,
            "start_line": start_line,
        }
    except OSError as exc:
        return {"error": str(exc)}

    end_line = start_line + len(lines) - 1 if lines else start_line - 1
    numbered = [f"{start_line + index}: {line}" for index, line in enumerate(lines)]
    payload: dict[str, Any] = {
        "path": str(resolved),
        "size": size,
        "mode": "lines",
        "encoding": encoding,
        "start_line": start_line,
        "end_line": end_line,
        "lines_returned": len(lines),
        "content": "\n".join(numbered),
        "has_more": has_more,
    }
    if has_more:
        next_start_line = end_line + 1
        payload["next_start_line"] = next_start_line
        payload["hint"] = f"Call read_file again with start_line={next_start_line} to continue."
    return payload


def glob_files(args: dict[str, Any]) -> str:
    pattern = str(args.get("pattern", "")).strip()
    directory = args.get("directory")
    max_results = int(args.get("max_results", settings.file_tool_max_glob_results))

    if not pattern:
        return json.dumps({"error": "pattern is required"}, ensure_ascii=False)
    if max_results < 1:
        return json.dumps({"error": "max_results must be >= 1"}, ensure_ascii=False)
    max_results = min(max_results, settings.file_tool_max_glob_results)

    roots: list[Path]
    if directory:
        base, error = resolve_search_base(str(directory))
        if error or base is None:
            return json.dumps({"error": error}, ensure_ascii=False)
        roots = [base]
    else:
        roots = [root for root in allowed_roots() if root.is_dir()]
        if not roots:
            return json.dumps({"error": "No allowed directories exist"}, ensure_ascii=False)

    matches: list[str] = []
    truncated = False
    for root in roots:
        try:
            candidates = root.glob(pattern)
        except ValueError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

        for candidate in sorted(candidates):
            if not candidate.is_file():
                continue
            resolved, error = resolve_allowed_path(str(candidate))
            if error or resolved is None:
                continue
            matches.append(str(resolved))
            if len(matches) >= max_results:
                truncated = True
                break
        if truncated:
            break

    return json.dumps(
        {
            "pattern": pattern,
            "directories": [str(root) for root in roots],
            "count": len(matches),
            "truncated": truncated,
            "files": matches,
        },
        ensure_ascii=False,
    )


def _parse_ignore_args(args: dict[str, Any]) -> tuple[bool, bool, list[str]]:
    include_hidden = bool(args.get("include_hidden", False))
    use_gitignore = bool(args.get("use_gitignore", True))
    raw_patterns = args.get("ignore_patterns")
    patterns: list[str] = []
    if isinstance(raw_patterns, list):
        patterns = [str(item).strip() for item in raw_patterns if str(item).strip()]
    return include_hidden, use_gitignore, patterns


def _scan_directory_tree(
    root: Path,
    *,
    max_depth: int | None,
    max_entries: int,
    include_files: bool,
    include_directories: bool,
    matcher: PathIgnoreMatcher,
) -> tuple[dict[str, Any], bool, int, int, int]:
    file_count = 0
    directory_count = 0
    truncated = False
    visited = 0

    def scan(path: Path, depth: int) -> dict[str, Any]:
        nonlocal file_count, directory_count, truncated, visited

        node: dict[str, Any] = {
            "name": path.name or str(path),
            "path": str(path),
            "type": "directory",
            "children": [],
        }

        if max_depth is not None and depth >= max_depth:
            node["depth_limited"] = True
            return node

        try:
            children = sorted(path.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
        except OSError as exc:
            node["error"] = str(exc)
            return node

        parent_relative = Path() if path == matcher.root else path.relative_to(matcher.root)

        for child in children:
            if truncated:
                break
            if matcher.should_ignore_name(
                child.name,
                parent_relative,
                is_dir=child.is_dir() and not child.is_symlink(),
            ):
                continue

            if child.is_symlink():
                visited += 1
                if visited > max_entries:
                    truncated = True
                    break
                if include_files or include_directories:
                    node["children"].append(
                        {
                            "name": child.name,
                            "path": str(child),
                            "type": "symlink",
                            "target": str(child.readlink()) if child.exists() else None,
                        }
                    )
                continue

            if child.is_dir():
                if not include_directories and not include_files:
                    continue
                directory_count += 1
                visited += 1
                if visited > max_entries:
                    truncated = True
                    break
                child_node = scan(child, depth + 1)
                if include_directories or child_node.get("children"):
                    node["children"].append(child_node)
                continue

            if not include_files:
                continue

            file_count += 1
            visited += 1
            if visited > max_entries:
                truncated = True
                break

            try:
                size = child.stat().st_size
            except OSError:
                size = None

            node["children"].append(
                {
                    "name": child.name,
                    "path": str(child),
                    "type": "file",
                    "size": size,
                }
            )

        return node

    tree = scan(root, 0)
    return tree, truncated, file_count, directory_count, visited


def _format_tree_lines(node: dict[str, Any], prefix: str = "") -> list[str]:
    name = node.get("name", "")
    node_type = node.get("type", "file")
    suffix = "/" if node_type == "directory" else ""
    extra = ""
    if node_type == "file" and node.get("size") is not None:
        extra = f" ({node['size']} bytes)"
    elif node_type == "symlink":
        target = node.get("target")
        extra = f" -> {target}" if target else " -> ?"

    lines = [f"{prefix}{name}{suffix}{extra}"]
    if node.get("error"):
        lines.append(f"{prefix}  [error: {node['error']}]")
    if node.get("depth_limited"):
        lines.append(f"{prefix}  [depth limit reached]")

    children = node.get("children") or []
    child_prefix = f"{prefix}  " if prefix else "  "
    for child in children:
        lines.extend(_format_tree_lines(child, child_prefix))
    return lines


def _flatten_tree(node: dict[str, Any], depth: int = 0) -> list[dict[str, Any]]:
    current = {
        "name": node.get("name"),
        "path": node.get("path"),
        "type": node.get("type"),
        "depth": depth,
    }
    if node.get("size") is not None:
        current["size"] = node["size"]
    if node.get("target") is not None:
        current["target"] = node["target"]
    if node.get("error"):
        current["error"] = node["error"]

    entries = [current]
    for child in node.get("children") or []:
        entries.extend(_flatten_tree(child, depth + 1))
    return entries


def list_directory(args: dict[str, Any]) -> str:
    directory = args.get("directory")
    if directory is None:
        directory = args.get("path")
    directory_str = str(directory or "").strip()

    if not directory_str:
        roots = [root for root in allowed_roots() if root.is_dir()]
        if not roots:
            return json.dumps({"error": "No allowed directories exist"}, ensure_ascii=False)
        if len(roots) == 1:
            resolved = roots[0]
        else:
            return json.dumps(
                {
                    "error": "directory is required when multiple allowed roots exist",
                    "allowed_roots": [str(root) for root in roots],
                },
                ensure_ascii=False,
            )
    else:
        resolved, error = resolve_allowed_directory(directory_str)
        if error or resolved is None:
            return json.dumps({"error": error}, ensure_ascii=False)

    max_depth_raw = args.get("max_depth")
    max_depth: int | None
    if max_depth_raw is None or str(max_depth_raw).strip() == "":
        max_depth = None
    else:
        max_depth = max(0, int(max_depth_raw))

    max_entries = int(args.get("max_entries", settings.file_tool_max_list_entries))
    if max_entries < 1:
        return json.dumps({"error": "max_entries must be >= 1"}, ensure_ascii=False)
    max_entries = min(max_entries, settings.file_tool_max_list_entries)

    include_hidden, use_gitignore, ignore_patterns = _parse_ignore_args(args)
    include_files = bool(args.get("include_files", True))
    include_directories = bool(args.get("include_directories", True))
    output_format = str(args.get("format", "tree")).strip().lower() or "tree"
    if output_format not in {"tree", "flat", "both"}:
        return json.dumps({"error": "format must be 'tree', 'flat', or 'both'"}, ensure_ascii=False)

    matcher = build_ignore_matcher(
        resolved,
        include_hidden=include_hidden,
        use_gitignore=use_gitignore,
        ignore_patterns=ignore_patterns,
    )

    tree, truncated, file_count, directory_count, visited = _scan_directory_tree(
        resolved,
        max_depth=max_depth,
        max_entries=max_entries,
        include_files=include_files,
        include_directories=include_directories,
        matcher=matcher,
    )

    payload: dict[str, Any] = {
        "directory": str(resolved),
        "recursive": max_depth is None,
        "max_depth": max_depth,
        "file_count": file_count,
        "directory_count": directory_count,
        "entries_returned": visited,
        "truncated": truncated,
        "include_hidden": include_hidden,
        "use_gitignore": use_gitignore,
    }

    if output_format in {"tree", "both"}:
        payload["tree"] = "\n".join(_format_tree_lines(tree))
    if output_format in {"flat", "both"}:
        payload["entries"] = _flatten_tree(tree)
    if truncated:
        payload["hint"] = (
            f"Result truncated at {max_entries} entries. "
            "Increase max_entries, set max_depth, or narrow the directory."
        )

    return json.dumps(payload, ensure_ascii=False)


def read_file(args: dict[str, Any]) -> str:
    path_str = str(args.get("path", "")).strip()
    encoding = str(args.get("encoding", "utf-8")).strip() or "utf-8"

    resolved, error = resolve_allowed_path(path_str)
    if error or resolved is None:
        return json.dumps({"error": error}, ensure_ascii=False)
    if not resolved.exists():
        return json.dumps({"error": f"File not found: {resolved}"}, ensure_ascii=False)
    if not resolved.is_file():
        return json.dumps({"error": f"Not a file: {resolved}"}, ensure_ascii=False)

    start_line_raw = args.get("start_line")
    if start_line_raw is not None and str(start_line_raw).strip() != "":
        start_line = max(1, int(start_line_raw))
        max_lines = _clamp_max_lines(
            int(args.get("max_lines", settings.file_tool_default_max_lines))
        )
        try:
            payload = _read_file_by_lines(resolved, encoding, start_line, max_lines)
        except OSError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)
        return json.dumps(payload, ensure_ascii=False)

    offset = max(0, int(args.get("offset", 0)))
    max_bytes = _clamp_chunk_size(
        int(args.get("max_bytes", settings.file_tool_default_read_bytes))
    )
    try:
        payload = _read_file_by_bytes(resolved, encoding, offset, max_bytes)
    except OSError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)

    if "error" in payload:
        return json.dumps(payload, ensure_ascii=False)
    return json.dumps(payload, ensure_ascii=False)


def _encode_write_content(content: str, encoding: str) -> tuple[bytes | None, str | None]:
    try:
        raw = content.encode(encoding)
    except UnicodeEncodeError as exc:
        return None, f"Failed to encode content as {encoding}: {exc}"
    if len(raw) > settings.file_tool_max_write_bytes:
        return None, f"Content exceeds max write size ({settings.file_tool_max_write_bytes} bytes)"
    return raw, None


def _ensure_parent_dir(path: Path, create_directories: bool) -> str | None:
    if path.parent.exists():
        return None
    if not create_directories:
        return f"Parent directory does not exist: {path.parent}"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return str(exc)
    return None


def create_file(args: dict[str, Any]) -> str:
    path_str = str(args.get("path", "")).strip()
    content = str(args.get("content", ""))
    encoding = str(args.get("encoding", "utf-8")).strip() or "utf-8"
    overwrite = bool(args.get("overwrite", False))
    create_directories = bool(args.get("create_directories", True))

    resolved, error = resolve_allowed_path(path_str)
    if error or resolved is None:
        return json.dumps({"error": error}, ensure_ascii=False)

    if resolved.exists():
        if resolved.is_dir():
            return json.dumps({"error": f"Path is a directory: {resolved}"}, ensure_ascii=False)
        if not overwrite:
            return json.dumps(
                {"error": f"File already exists: {resolved}. Set overwrite=true to replace."},
                ensure_ascii=False,
            )

    existed_before = resolved.exists()
    parent_error = _ensure_parent_dir(resolved, create_directories)
    if parent_error:
        return json.dumps({"error": parent_error}, ensure_ascii=False)

    raw, encode_error = _encode_write_content(content, encoding)
    if encode_error:
        return json.dumps({"error": encode_error}, ensure_ascii=False)
    assert raw is not None

    try:
        resolved.write_bytes(raw)
    except OSError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)

    return json.dumps(
        {
            "path": str(resolved),
            "created": not existed_before,
            "overwritten": existed_before and overwrite,
            "size": len(raw),
            "encoding": encoding,
        },
        ensure_ascii=False,
    )


def write_file(args: dict[str, Any]) -> str:
    path_str = str(args.get("path", "")).strip()
    content = str(args.get("content", ""))
    encoding = str(args.get("encoding", "utf-8")).strip() or "utf-8"
    mode = str(args.get("mode", "overwrite")).strip().lower() or "overwrite"
    create_if_missing = bool(args.get("create_if_missing", True))
    create_directories = bool(args.get("create_directories", True))

    if mode not in {"overwrite", "append"}:
        return json.dumps({"error": "mode must be 'overwrite' or 'append'"}, ensure_ascii=False)

    resolved, error = resolve_allowed_path(path_str)
    if error or resolved is None:
        return json.dumps({"error": error}, ensure_ascii=False)

    if resolved.exists() and resolved.is_dir():
        return json.dumps({"error": f"Path is a directory: {resolved}"}, ensure_ascii=False)

    existed = resolved.exists()
    if not existed:
        if not create_if_missing:
            return json.dumps({"error": f"File not found: {resolved}"}, ensure_ascii=False)
        parent_error = _ensure_parent_dir(resolved, create_directories)
        if parent_error:
            return json.dumps({"error": parent_error}, ensure_ascii=False)

    raw, encode_error = _encode_write_content(content, encoding)
    if encode_error:
        return json.dumps({"error": encode_error}, ensure_ascii=False)
    assert raw is not None

    try:
        if mode == "append":
            with resolved.open("ab") as handle:
                handle.write(raw)
        else:
            resolved.write_bytes(raw)
        size = resolved.stat().st_size
    except OSError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)

    return json.dumps(
        {
            "path": str(resolved),
            "mode": mode,
            "created": not existed,
            "size": size,
            "bytes_written": len(raw),
            "encoding": encoding,
        },
        ensure_ascii=False,
    )


def _read_text_file(path: Path, encoding: str) -> tuple[str | None, str | None]:
    try:
        return path.read_text(encoding=encoding), None
    except UnicodeDecodeError:
        return None, f"Failed to decode file as {encoding}"
    except OSError as exc:
        return None, str(exc)


def _validate_result_size(content: str, encoding: str) -> str | None:
    _, error = _encode_write_content(content, encoding)
    return error


def _match_line_numbers(content: str, old_text: str, *, limit: int = 8) -> list[int]:
    if not old_text:
        return []
    numbers: list[int] = []
    start = 0
    while len(numbers) < limit:
        index = content.find(old_text, start)
        if index < 0:
            break
        numbers.append(content.count("\n", 0, index) + 1)
        start = index + max(1, len(old_text))
    return numbers


def _duplicate_match_error(content: str, old_text: str, count: int) -> str:
    line_numbers = _match_line_numbers(content, old_text)
    if line_numbers:
        joined = ", ".join(str(number) for number in line_numbers)
        suffix = "..." if count > len(line_numbers) else ""
        return (
            f"old_text matched {count} times; set replace_all=true or use a more specific old_text. "
            f"Match line numbers: {joined}{suffix}"
        )
    return f"old_text matched {count} times; set replace_all=true or use a more specific old_text"


def _apply_search_replace(
    content: str,
    old_text: str,
    new_text: str,
    replace_all: bool,
) -> tuple[str | None, str | None, int, list[int]]:
    if not old_text:
        return None, "old_text is required for search_replace edit", 0, []
    count = content.count(old_text)
    if count == 0:
        return None, "old_text not found in file", 0, []
    if not replace_all and count > 1:
        return None, _duplicate_match_error(content, old_text, count), 0, _match_line_numbers(content, old_text)
    if replace_all:
        updated = content.replace(old_text, new_text)
        return updated, None, count, []
    updated = content.replace(old_text, new_text, 1)
    return updated, None, 1, []


def _apply_line_replace(
    content: str,
    start_line: int,
    end_line: int,
    new_content: str,
) -> tuple[str | None, str | None, int]:
    lines = content.splitlines(keepends=True)
    total = len(lines)
    if total == 0 and start_line > 1:
        return None, f"start_line {start_line} out of range (file is empty)", 0
    if start_line < 1 or start_line > max(total, 1):
        return None, f"start_line {start_line} out of range (file has {total} lines)", 0
    if end_line < start_line:
        return None, "end_line must be >= start_line", 0
    if end_line > max(total, 1):
        return None, f"end_line {end_line} out of range (file has {total} lines)", 0

    replacement_lines = new_content.splitlines(keepends=True)
    if new_content and not new_content.endswith(("\n", "\r")):
        if replacement_lines:
            replacement_lines[-1] = replacement_lines[-1].rstrip("\n\r") + (
                lines[start_line - 1][-1:] if lines[start_line - 1].endswith(("\n", "\r")) else "\n"
            )
        else:
            replacement_lines = ["\n"]

    replaced_count = end_line - start_line + 1
    updated_lines = lines[: start_line - 1] + replacement_lines + lines[end_line:]
    return "".join(updated_lines), None, replaced_count


def _apply_insert_lines(
    content: str,
    insert_before_line: int,
    new_content: str,
) -> tuple[str | None, str | None, int]:
    lines = content.splitlines(keepends=True)
    total = len(lines)

    if insert_before_line < 0:
        insert_before_line = total + 1
    if insert_before_line == 0:
        insert_index = 0
    elif insert_before_line > total + 1:
        return None, f"insert_before_line {insert_before_line} out of range (file has {total} lines)", 0
    else:
        insert_index = insert_before_line - 1

    insert_lines = new_content.splitlines(keepends=True)
    if new_content and not new_content.endswith(("\n", "\r")):
        if insert_lines:
            suffix = "\n"
            if insert_index < len(lines) and lines[insert_index].endswith("\r\n"):
                suffix = "\r\n"
            elif insert_index < len(lines) and lines[insert_index].endswith("\n"):
                suffix = "\n"
            insert_lines[-1] = insert_lines[-1].rstrip("\n\r") + suffix
        else:
            insert_lines = ["\n"]

    updated_lines = lines[:insert_index] + insert_lines + lines[insert_index:]
    return "".join(updated_lines), None, len(insert_lines)


def _edit_error_payload(message: str, *, match_lines: list[int] | None = None) -> str:
    payload: dict[str, Any] = {"error": message}
    if match_lines:
        payload["match_lines"] = match_lines
    return json.dumps(payload, ensure_ascii=False)


def edit_file(args: dict[str, Any]) -> str:
    path_str = str(args.get("path", "")).strip()
    encoding = str(args.get("encoding", "utf-8")).strip() or "utf-8"

    resolved, error = resolve_allowed_path(path_str)
    if error or resolved is None:
        return json.dumps({"error": error}, ensure_ascii=False)
    if not resolved.exists():
        return json.dumps({"error": f"File not found: {resolved}"}, ensure_ascii=False)
    if not resolved.is_file():
        return json.dumps({"error": f"Not a file: {resolved}"}, ensure_ascii=False)

    content, read_error = _read_text_file(resolved, encoding)
    if read_error:
        return json.dumps({"error": read_error, "path": str(resolved)}, ensure_ascii=False)
    assert content is not None

    old_text = args.get("old_text")
    start_line_raw = args.get("start_line")
    insert_before_line_raw = args.get("insert_before_line")
    edits = args.get("edits")

    mode = ""
    changed = 0
    updated = content

    if edits is not None:
        if not isinstance(edits, list) or not edits:
            return json.dumps({"error": "edits must be a non-empty list"}, ensure_ascii=False)
        mode = "batch_search_replace"
        for index, item in enumerate(edits, start=1):
            if not isinstance(item, dict):
                return json.dumps({"error": f"edits[{index - 1}] must be an object"}, ensure_ascii=False)
            patched, edit_error, replacements, match_lines = _apply_search_replace(
                updated,
                str(item.get("old_text", "")),
                str(item.get("new_text", "")),
                bool(item.get("replace_all", False)),
            )
            if edit_error:
                return _edit_error_payload(f"edits[{index - 1}]: {edit_error}", match_lines=match_lines or None)
            assert patched is not None
            updated = patched
            changed += replacements
    elif old_text is not None:
        mode = "search_replace"
        new_text = str(args.get("new_text", ""))
        replace_all = bool(args.get("replace_all", False))
        patched, edit_error, replacements, match_lines = _apply_search_replace(
            updated,
            str(old_text),
            new_text,
            replace_all,
        )
        if edit_error:
            return _edit_error_payload(edit_error, match_lines=match_lines or None)
        assert patched is not None
        updated = patched
        changed = replacements
    elif start_line_raw is not None and str(start_line_raw).strip() != "":
        mode = "replace_lines"
        start_line = int(start_line_raw)
        end_line = int(args.get("end_line", start_line))
        new_content = str(args.get("new_content", ""))
        patched, edit_error, replacements = _apply_line_replace(updated, start_line, end_line, new_content)
        if edit_error:
            return json.dumps({"error": edit_error}, ensure_ascii=False)
        assert patched is not None
        updated = patched
        changed = replacements
    elif insert_before_line_raw is not None and str(insert_before_line_raw).strip() != "":
        mode = "insert_lines"
        insert_before_line = int(insert_before_line_raw)
        new_content = str(args.get("new_content", ""))
        patched, edit_error, replacements = _apply_insert_lines(updated, insert_before_line, new_content)
        if edit_error:
            return json.dumps({"error": edit_error}, ensure_ascii=False)
        assert patched is not None
        updated = patched
        changed = replacements
    else:
        return json.dumps(
            {
                "error": (
                    "Provide old_text/new_text, start_line/new_content, insert_before_line/new_content, "
                    "or a non-empty edits list."
                )
            },
            ensure_ascii=False,
        )

    size_error = _validate_result_size(updated, encoding)
    if size_error:
        return json.dumps({"error": size_error}, ensure_ascii=False)

    try:
        resolved.write_text(updated, encoding=encoding)
    except OSError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)

    return json.dumps(
        {
            "path": str(resolved),
            "mode": mode,
            "encoding": encoding,
            "size": len(updated.encode(encoding)),
            "changes": changed,
        },
        ensure_ascii=False,
    )


def _is_protected_root(path: Path) -> bool:
    for root in allowed_roots():
        if path == root:
            return True
    return False


def delete_path(args: dict[str, Any]) -> str:
    path_str = str(args.get("path", "")).strip()
    recursive = bool(args.get("recursive", False))

    resolved, error = resolve_allowed_path(path_str)
    if error or resolved is None:
        return json.dumps({"error": error}, ensure_ascii=False)
    if not resolved.exists():
        return json.dumps({"error": f"Path not found: {resolved}"}, ensure_ascii=False)
    if _is_protected_root(resolved):
        return json.dumps(
            {"error": f"Refusing to delete allowed root directory: {resolved}"},
            ensure_ascii=False,
        )

    if resolved.is_dir():
        if not recursive:
            return json.dumps(
                {
                    "error": f"Path is a directory: {resolved}. Set recursive=true to delete directories."
                },
                ensure_ascii=False,
            )
        try:
            shutil.rmtree(resolved)
        except OSError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)
        return json.dumps(
            {"path": str(resolved), "type": "directory", "recursive": True, "deleted": True},
            ensure_ascii=False,
        )

    try:
        resolved.unlink()
    except OSError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)

    return json.dumps(
        {"path": str(resolved), "type": "file", "deleted": True},
        ensure_ascii=False,
    )


def move_path(args: dict[str, Any]) -> str:
    source_str = str(args.get("source", "")).strip()
    destination_str = str(args.get("destination", "")).strip()
    overwrite = bool(args.get("overwrite", False))
    create_directories = bool(args.get("create_directories", True))

    if not source_str or not destination_str:
        return json.dumps({"error": "source and destination are required"}, ensure_ascii=False)

    source, source_error = resolve_allowed_path(source_str)
    if source_error or source is None:
        return json.dumps({"error": source_error}, ensure_ascii=False)
    if not source.exists():
        return json.dumps({"error": f"Source not found: {source}"}, ensure_ascii=False)
    if _is_protected_root(source):
        return json.dumps(
            {"error": f"Refusing to move allowed root directory: {source}"},
            ensure_ascii=False,
        )

    destination, destination_error = resolve_allowed_path(destination_str)
    if destination_error or destination is None:
        return json.dumps({"error": destination_error}, ensure_ascii=False)

    if destination.exists():
        if destination.is_dir():
            destination = destination / source.name
            destination, destination_error = resolve_allowed_path(str(destination))
            if destination_error or destination is None:
                return json.dumps({"error": destination_error}, ensure_ascii=False)
        if destination.exists() and not overwrite:
            return json.dumps(
                {"error": f"Destination already exists: {destination}. Set overwrite=true to replace."},
                ensure_ascii=False,
            )

    parent_error = _ensure_parent_dir(destination, create_directories)
    if parent_error:
        return json.dumps({"error": parent_error}, ensure_ascii=False)

    try:
        if overwrite and destination.exists():
            if destination.is_dir():
                shutil.rmtree(destination)
            else:
                destination.unlink()
        shutil.move(str(source), str(destination))
    except OSError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)

    return json.dumps(
        {
            "source": str(source),
            "destination": str(destination),
            "overwrite": overwrite,
            "moved": True,
        },
        ensure_ascii=False,
    )


GLOB_FILES_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "pattern": {
            "type": "string",
            "description": "Glob pattern, e.g. '*.py', '**/*.md', 'src/**/*.json'",
        },
        "directory": {
            "type": "string",
            "description": "Optional directory to search in. Defaults to allowed roots.",
        },
        "max_results": {
            "type": "integer",
            "description": "Maximum number of files to return.",
        },
    },
    "required": ["pattern"],
}

LIST_DIRECTORY_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "directory": {
            "type": "string",
            "description": (
                "Directory to inspect. Must be under allowed directories. "
                "Alias: path. Defaults to the only allowed root when omitted."
            ),
        },
        "path": {
            "type": "string",
            "description": "Alias of directory.",
        },
        "max_depth": {
            "type": "integer",
            "description": (
                "Maximum recursion depth. Omit for full recursive listing to the deepest level."
            ),
        },
        "max_entries": {
            "type": "integer",
            "description": "Maximum files/directories/symlinks to return before truncation.",
        },
        "include_hidden": {
            "type": "boolean",
            "description": "Include dotfiles and dot-directories. Defaults to false.",
        },
        "use_gitignore": {
            "type": "boolean",
            "description": "Apply .gitignore rules from the listed directory. Defaults to true.",
        },
        "ignore_patterns": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Additional glob patterns to ignore, e.g. ['*.log', 'tmp/'].",
        },
        "include_files": {
            "type": "boolean",
            "description": "Include files in the result. Defaults to true.",
        },
        "include_directories": {
            "type": "boolean",
            "description": "Include subdirectories in the result. Defaults to true.",
        },
        "format": {
            "type": "string",
            "enum": ["tree", "flat", "both"],
            "description": (
                "Output format: indented tree text, flat entry list, or both. Defaults to tree."
            ),
        },
    },
}

READ_FILE_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "File path to read. Must be under allowed directories.",
        },
        "encoding": {
            "type": "string",
            "description": "Text encoding. Defaults to utf-8.",
        },
        "start_line": {
            "type": "integer",
            "description": (
                "1-based line number to start reading. Prefer this for large text/code files. "
                "When set, returns numbered lines and supports pagination via next_start_line."
            ),
        },
        "max_lines": {
            "type": "integer",
            "description": "Maximum lines to return when start_line is set. Defaults to a safe chunk size.",
        },
        "offset": {
            "type": "integer",
            "description": (
                "Byte offset for chunked reading when start_line is not used. "
                "Use next_offset from the previous response to continue."
            ),
        },
        "max_bytes": {
            "type": "integer",
            "description": "Maximum bytes per chunk when reading by offset. Defaults to a safe chunk size.",
        },
    },
    "required": ["path"],
}

CREATE_FILE_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "File path to create. Must be under allowed directories.",
        },
        "content": {
            "type": "string",
            "description": "Initial file content. Defaults to empty string.",
        },
        "encoding": {
            "type": "string",
            "description": "Text encoding. Defaults to utf-8.",
        },
        "overwrite": {
            "type": "boolean",
            "description": "Replace the file if it already exists. Defaults to false.",
        },
        "create_directories": {
            "type": "boolean",
            "description": "Create parent directories when missing. Defaults to true.",
        },
    },
    "required": ["path"],
}

WRITE_FILE_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "File path to write. Must be under allowed directories.",
        },
        "content": {
            "type": "string",
            "description": "Content to write into the file.",
        },
        "mode": {
            "type": "string",
            "enum": ["overwrite", "append"],
            "description": "Write mode: overwrite the file or append to it.",
        },
        "encoding": {
            "type": "string",
            "description": "Text encoding. Defaults to utf-8.",
        },
        "create_if_missing": {
            "type": "boolean",
            "description": "Create the file when it does not exist. Defaults to true.",
        },
        "create_directories": {
            "type": "boolean",
            "description": "Create parent directories when missing. Defaults to true.",
        },
    },
    "required": ["path", "content"],
}

EDIT_FILE_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "File path to edit. Must exist and be under allowed directories.",
        },
        "encoding": {
            "type": "string",
            "description": "Text encoding. Defaults to utf-8.",
        },
        "old_text": {
            "type": "string",
            "description": "Exact text to find and replace. Must be unique unless replace_all=true.",
        },
        "new_text": {
            "type": "string",
            "description": "Replacement text for search_replace mode.",
        },
        "replace_all": {
            "type": "boolean",
            "description": "Replace all matches of old_text. Defaults to false.",
        },
        "edits": {
            "type": "array",
            "description": "Batch search/replace edits applied in order.",
            "items": {
                "type": "object",
                "properties": {
                    "old_text": {"type": "string"},
                    "new_text": {"type": "string"},
                    "replace_all": {"type": "boolean"},
                },
                "required": ["old_text", "new_text"],
            },
        },
        "start_line": {
            "type": "integer",
            "description": "1-based start line for replace_lines mode.",
        },
        "end_line": {
            "type": "integer",
            "description": "1-based inclusive end line for replace_lines mode. Defaults to start_line.",
        },
        "insert_before_line": {
            "type": "integer",
            "description": "Insert new_content before this 1-based line. Use 0 for file start.",
        },
        "new_content": {
            "type": "string",
            "description": "Line content for replace_lines or insert_lines mode.",
        },
    },
    "required": ["path"],
}

DELETE_PATH_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            "description": "File or directory to delete. Must be under allowed directories.",
        },
        "recursive": {
            "type": "boolean",
            "description": "Required when deleting a directory. Defaults to false.",
        },
    },
    "required": ["path"],
}

MOVE_PATH_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "source": {
            "type": "string",
            "description": "Existing file or directory to move/rename.",
        },
        "destination": {
            "type": "string",
            "description": "Target path or existing directory. Must stay under allowed directories.",
        },
        "overwrite": {
            "type": "boolean",
            "description": "Replace destination if it already exists. Defaults to false.",
        },
        "create_directories": {
            "type": "boolean",
            "description": "Create parent directories for destination when missing. Defaults to true.",
        },
    },
    "required": ["source", "destination"],
}
