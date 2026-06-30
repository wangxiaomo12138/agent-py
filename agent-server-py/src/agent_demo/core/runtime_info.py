from __future__ import annotations

import os
import platform
import sys
from functools import lru_cache
from typing import Any


def get_os_family() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    return "other"


def _detect_unix_shell_name(shell_path: str) -> str:
    name = os.path.basename(shell_path).lower()
    if "zsh" in name:
        return "zsh"
    if "bash" in name:
        return "bash"
    if "fish" in name:
        return "fish"
    return "sh"


@lru_cache(maxsize=1)
def get_runtime_info() -> dict[str, Any]:
    family = get_os_family()
    machine = platform.machine()
    release = platform.release()
    version = platform.version()

    if family == "windows":
        shell_executable = os.environ.get("ComSpec", "cmd.exe")
        shell_name = "powershell" if "powershell" in shell_executable.lower() else "cmd"
        command_style = "cmd" if shell_name == "cmd" else "powershell"
        examples = (
            "dir, type, copy, del, cd, where, npm test, pytest"
            if shell_name == "cmd"
            else "Get-ChildItem, Get-Content, Copy-Item, Remove-Item, npm test, pytest"
        )
        avoid = "POSIX-only shortcuts like ls, cat, rm, cp, touch, export VAR=..."
        path_separator = "\\"
    else:
        shell_executable = os.environ.get("SHELL", "/bin/sh")
        shell_name = _detect_unix_shell_name(shell_executable)
        command_style = "posix"
        examples = "ls, cat, rm, cp, pwd, npm test, pytest, git status"
        avoid = "Windows-only commands like dir, copy, del, type"
        path_separator = "/"

    os_label = {
        "windows": "Windows",
        "macos": "macOS",
        "linux": "Linux",
        "other": platform.system(),
    }[family]

    return {
        "os_family": family,
        "os_label": os_label,
        "platform": sys.platform,
        "machine": machine,
        "os_release": release,
        "os_version": version,
        "shell": shell_name,
        "shell_executable": shell_executable,
        "command_style": command_style,
        "path_separator": path_separator,
        "command_examples": examples,
        "commands_to_avoid": avoid,
    }


def build_runtime_system_prompt() -> str:
    info = get_runtime_info()
    return (
        "Runtime environment (use this when calling run_shell and writing shell commands):\n"
        f"- OS: {info['os_label']} ({info['platform']}, {info['machine']})\n"
        f"- Shell: {info['shell']} ({info['shell_executable']})\n"
        f"- Command style: {info['command_style']}\n"
        f"- Path separator: {info['path_separator']}\n"
        f"- Prefer commands such as: {info['command_examples']}\n"
        f"- Avoid on this host: {info['commands_to_avoid']}\n"
        "run_shell executes commands with shell=True in the detected shell above. "
        "Always choose commands for this OS/shell; do not assume Linux if the host is Windows, "
        "and do not assume Windows if the host is macOS/Linux."
    )


def build_run_shell_tool_description() -> str:
    info = get_runtime_info()
    return (
        f"Execute a shell command on {info['os_label']} using {info['shell']}. "
        f"Use {info['command_style']} command syntax. "
        f"Examples on this host: {info['command_examples']}. "
        "Returns stdout, stderr, exit code, and duration."
    )
