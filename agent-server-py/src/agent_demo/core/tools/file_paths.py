from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterator

from agent_demo.config import REPO_ROOT, settings

_request_extra_roots: ContextVar[tuple[Path, ...]] = ContextVar(
    "request_extra_roots",
    default=(),
)


def _resolve_repo_path(value: str) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path.resolve()
    return (REPO_ROOT / path).resolve()


def _base_allowed_roots() -> list[Path]:
    raw = settings.file_tool_allowed_dirs.strip()
    if not raw:
        return [REPO_ROOT.resolve()]
    roots: list[Path] = []
    for item in raw.split(","):
        item = item.strip()
        if item:
            roots.append(_resolve_repo_path(item))
    return roots or [REPO_ROOT.resolve()]


def allowed_roots() -> list[Path]:
    roots = list(_base_allowed_roots())
    for root in _request_extra_roots.get():
        if root not in roots:
            roots.append(root)
    return roots


def get_request_working_dir() -> Path | None:
    for root in _request_extra_roots.get():
        if root.is_dir():
            return root
    return None


def resolve_user_working_dir(path_str: str) -> tuple[Path | None, str | None]:
    if not path_str.strip():
        return None, "working directory is required"

    path = Path(path_str.strip()).expanduser()
    if not path.is_absolute():
        path = REPO_ROOT / path

    try:
        resolved = path.resolve()
    except OSError as exc:
        return None, str(exc)

    if not resolved.exists():
        return None, f"Directory not found: {resolved}"
    if not resolved.is_dir():
        return None, f"Not a directory: {resolved}"
    return resolved, None


@contextmanager
def working_dir_scope(path_str: str | None) -> Iterator[Path | None]:
    if not path_str or not path_str.strip():
        yield None
        return

    resolved, error = resolve_user_working_dir(path_str)
    if error or resolved is None:
        raise ValueError(error or "Invalid working directory")

    token = _request_extra_roots.set((resolved,))
    try:
        yield resolved
    finally:
        _request_extra_roots.reset(token)


def resolve_allowed_path(path_str: str) -> tuple[Path | None, str | None]:
    if not path_str.strip():
        return None, "path is required"

    path = Path(path_str.strip()).expanduser()
    if not path.is_absolute():
        path = REPO_ROOT / path

    try:
        resolved = path.resolve()
    except OSError as exc:
        return None, str(exc)

    for root in allowed_roots():
        try:
            resolved.relative_to(root)
            return resolved, None
        except ValueError:
            continue

    allowed = ", ".join(str(root) for root in allowed_roots())
    return None, f"Path not in allowed directories: {allowed}"


def resolve_search_base(directory: str | None) -> tuple[Path | None, str | None]:
    if directory:
        return resolve_allowed_path(directory)

    roots = allowed_roots()
    if len(roots) == 1:
        base = roots[0]
        return (base, None) if base.is_dir() else (None, f"Directory not found: {base}")

    existing = [root for root in roots if root.is_dir()]
    if not existing:
        return None, "No allowed directories exist"
    return existing[0], None


def resolve_allowed_directory(path_str: str) -> tuple[Path | None, str | None]:
    resolved, error = resolve_allowed_path(path_str)
    if error or resolved is None:
        return None, error
    if not resolved.exists():
        return None, f"Directory not found: {resolved}"
    if not resolved.is_dir():
        return None, f"Not a directory: {resolved}"
    return resolved, None
