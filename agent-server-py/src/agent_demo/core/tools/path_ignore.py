from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_IGNORE_DIR_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".next",
        "target",
        ".idea",
        ".vscode",
        "coverage",
        ".tox",
        ".eggs",
        ".nox",
        "htmlcov",
    }
)


@dataclass
class _GitignoreRule:
    pattern: str
    negated: bool
    dir_only: bool
    anchored: bool


@dataclass
class PathIgnoreMatcher:
    root: Path
    include_hidden: bool = False
    use_gitignore: bool = True
    extra_patterns: list[str] = field(default_factory=list)
    _gitignore_cache: dict[Path, list[_GitignoreRule]] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.root = self.root.resolve()

    def should_ignore(self, relative_path: Path, *, is_dir: bool) -> bool:
        name = relative_path.name
        if not self.include_hidden:
            if name in DEFAULT_IGNORE_DIR_NAMES:
                return True
            if name.startswith("."):
                return True

        for pattern in self.extra_patterns:
            if self._fnmatch_pattern(pattern, relative_path, is_dir=is_dir):
                return True

        if self.use_gitignore and self._gitignore_ignored(relative_path, is_dir=is_dir):
            return True
        return False

    def should_ignore_name(self, name: str, parent_relative: Path, *, is_dir: bool) -> bool:
        return self.should_ignore(parent_relative / name, is_dir=is_dir)

    def ripgrep_glob_args(self) -> list[str]:
        args: list[str] = []
        if self.include_hidden:
            return args
        for ignored in sorted(DEFAULT_IGNORE_DIR_NAMES):
            args.extend(["--glob", f"!{ignored}"])
        for pattern in self.extra_patterns:
            args.extend(["--glob", f"!{pattern}"])
        return args

    def _ancestor_directories(self, relative_path: Path, *, is_dir: bool) -> list[Path]:
        parts = relative_path.parts
        directories = [self.root]
        count = len(parts) if is_dir else max(0, len(parts) - 1)
        for index in range(1, count + 1):
            directories.append(self.root.joinpath(*parts[:index]))
        return directories

    def _load_gitignore(self, directory: Path) -> list[_GitignoreRule]:
        directory = directory.resolve()
        if directory in self._gitignore_cache:
            return self._gitignore_cache[directory]
        rules: list[_GitignoreRule] = []
        if self.use_gitignore:
            gitignore = directory / ".gitignore"
            if gitignore.is_file():
                try:
                    rules = _parse_gitignore(gitignore.read_text(encoding="utf-8"))
                except OSError:
                    rules = []
        self._gitignore_cache[directory] = rules
        return rules

    def _ancestor_rule_sets(self, relative_path: Path, *, is_dir: bool) -> list[tuple[Path, list[_GitignoreRule]]]:
        collected: list[tuple[Path, list[_GitignoreRule]]] = []
        for directory in self._ancestor_directories(relative_path, is_dir=is_dir):
            rules = self._load_gitignore(directory)
            if rules:
                collected.append((directory, rules))
        return collected

    def _gitignore_ignored(self, relative_path: Path, *, is_dir: bool) -> bool:
        ignored = False
        for base_dir, rules in self._ancestor_rule_sets(relative_path, is_dir=is_dir):
            try:
                rel_to_base = relative_path.relative_to(base_dir.relative_to(self.root))
            except ValueError:
                rel_to_base = relative_path
            rel_to_base_posix = rel_to_base.as_posix()
            for rule in rules:
                if rule.dir_only and not is_dir:
                    continue
                if self._rule_matches(rule, rel_to_base_posix, relative_path.name):
                    ignored = not rule.negated
        return ignored

    def _rule_matches(self, rule: _GitignoreRule, rel_to_base_posix: str, name: str) -> bool:
        pattern = rule.pattern
        if rule.anchored:
            return fnmatch.fnmatch(rel_to_base_posix, pattern) or fnmatch.fnmatch(
                rel_to_base_posix, f"{pattern}/*"
            )
        if "/" in pattern:
            return fnmatch.fnmatch(rel_to_base_posix, pattern) or fnmatch.fnmatch(
                rel_to_base_posix, f"*/{pattern}"
            )
        return fnmatch.fnmatch(name, pattern)

    def _fnmatch_pattern(self, pattern: str, relative_path: Path, *, is_dir: bool) -> bool:
        if pattern.endswith("/"):
            if not is_dir:
                return False
            pattern = pattern.rstrip("/")
        rel_posix = relative_path.as_posix()
        return fnmatch.fnmatch(rel_posix, pattern) or fnmatch.fnmatch(relative_path.name, pattern)


def _parse_gitignore(content: str) -> list[_GitignoreRule]:
    rules: list[_GitignoreRule] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        if negated:
            line = line[1:].strip()
        if not line:
            continue
        dir_only = line.endswith("/")
        if dir_only:
            line = line.rstrip("/")
        anchored = line.startswith("/")
        if anchored:
            line = line.lstrip("/")
        rules.append(
            _GitignoreRule(
                pattern=line,
                negated=negated,
                dir_only=dir_only,
                anchored=anchored,
            )
        )
    return rules


def build_ignore_matcher(
    root: Path,
    *,
    include_hidden: bool,
    use_gitignore: bool,
    ignore_patterns: list[str] | None,
) -> PathIgnoreMatcher:
    return PathIgnoreMatcher(
        root=root,
        include_hidden=include_hidden,
        use_gitignore=use_gitignore,
        extra_patterns=list(ignore_patterns or []),
    )


def prune_walk_dirs(
    matcher: PathIgnoreMatcher,
    root: Path,
    parent_relative: Path,
    dirnames: list[str],
) -> list[str]:
    kept: list[str] = []
    for name in dirnames:
        if matcher.should_ignore_name(name, parent_relative, is_dir=True):
            continue
        kept.append(name)
    return kept


def iter_files_respecting_ignore(
    base: Path,
    matcher: PathIgnoreMatcher,
    *,
    glob_pattern: str | None,
) -> list[Path]:
    files: list[Path] = []
    base = base.resolve()
    root = matcher.root

    if base.is_file():
        rel = base.relative_to(root) if base.is_relative_to(root) else Path(base.name)
        if not matcher.should_ignore(rel, is_dir=False):
            if not glob_pattern or fnmatch.fnmatch(base.name, glob_pattern):
                files.append(base)
        return files

    for walk_root, dirnames, filenames in os.walk(base, followlinks=False):
        walk_path = Path(walk_root)
        try:
            parent_relative = walk_path.relative_to(root)
        except ValueError:
            parent_relative = Path()

        dirnames[:] = prune_walk_dirs(matcher, root, parent_relative, sorted(dirnames))

        for filename in sorted(filenames):
            rel_file = parent_relative / filename
            if matcher.should_ignore(rel_file, is_dir=False):
                continue
            if glob_pattern and not fnmatch.fnmatch(filename, glob_pattern):
                continue
            files.append(walk_path / filename)

    return files
