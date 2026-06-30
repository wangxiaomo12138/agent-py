from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_demo.config import REPO_ROOT


def _resolve_working_path(working_dir: str) -> Path:
    path = Path(working_dir.strip()).expanduser()
    if not path.is_absolute():
        path = REPO_ROOT / path
    return path.resolve()


def _read_json_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _detect_project_type(directory: Path) -> tuple[str, list[str]]:
    markers: list[tuple[str, str]] = [
        ("package.json", "node"),
        ("pnpm-lock.yaml", "node"),
        ("yarn.lock", "node"),
        ("pyproject.toml", "python"),
        ("requirements.txt", "python"),
        ("setup.py", "python"),
        ("go.mod", "go"),
        ("Cargo.toml", "rust"),
        ("pom.xml", "java"),
        ("build.gradle", "java"),
        ("Gemfile", "ruby"),
    ]
    for filename, project_type in markers:
        if (directory / filename).exists():
            return project_type, [filename]

    return "unknown", []


def _command_hints(project_type: str, directory: Path) -> list[str]:
    hints: list[str] = []

    if project_type == "node":
        package = _read_json_file(directory / "package.json") or {}
        scripts = package.get("scripts") if isinstance(package.get("scripts"), dict) else {}
        if isinstance(scripts, dict):
            for name in ("test", "lint", "build", "dev", "start"):
                if name in scripts:
                    hints.append(f"npm run {name}")
            if not hints:
                hints.extend(["npm test", "npm run build"])
        else:
            hints.extend(["npm test", "npm install"])

    elif project_type == "python":
        if (directory / "pyproject.toml").exists():
            hints.extend(["pytest", "python -m pytest", "ruff check ."])
        elif (directory / "requirements.txt").exists():
            hints.extend(["pytest", "python -m pytest"])
        else:
            hints.append("pytest")

    elif project_type == "go":
        hints.extend(["go test ./...", "go build ./..."])

    elif project_type == "rust":
        hints.extend(["cargo test", "cargo build"])

    elif project_type == "java":
        if (directory / "pom.xml").exists():
            hints.extend(["mvn test", "mvn package"])
        else:
            hints.extend(["./gradlew test", "./gradlew build"])

    elif project_type == "ruby":
        hints.append("bundle exec rspec")

    if (directory / ".git").exists():
        hints.append("git status")

    return hints


def build_working_dir_system_prompt(working_dir: str) -> str:
    directory = _resolve_working_path(working_dir)
    if not directory.exists():
        return (
            f"Current session working directory: {working_dir.strip()}\n"
            "The path could not be resolved on the server. Verify it exists before using file tools."
        )

    project_type, markers = _detect_project_type(directory)
    commands = _command_hints(project_type, directory)
    marker_text = ", ".join(markers) if markers else "no common manifest detected"

    lines = [
        f"Current session working directory: {directory}",
        "File, shell, and Python tools may access this directory and its subdirectories.",
        "Prefer paths relative to this directory when using file tools.",
        f"Detected project type: {project_type} ({marker_text}).",
    ]
    if commands:
        lines.append(f"Common commands for this project: {', '.join(commands)}")
    return "\n".join(lines)
