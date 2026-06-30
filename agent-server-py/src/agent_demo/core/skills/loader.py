from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


FRONTMATTER_PATTERN = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


@dataclass
class Skill:
    name: str
    description: str
    content: str
    path: Path


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = FRONTMATTER_PATTERN.match(text)
    if not match:
        return {}, text

    metadata: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip().strip('"').strip("'")
    body = text[match.end() :].strip()
    return metadata, body


class SkillLoader:
    def __init__(self, skills_dir: Path) -> None:
        self.skills_dir = skills_dir
        self._skills: dict[str, Skill] = {}
        self.reload()

    def reload(self) -> None:
        self._skills.clear()
        if not self.skills_dir.exists():
            return

        for skill_file in sorted(self.skills_dir.rglob("SKILL.md")):
            skill = self._load_skill_file(skill_file)
            if skill:
                self._skills[skill.name] = skill

    def _load_skill_file(self, path: Path) -> Skill | None:
        text = path.read_text(encoding="utf-8")
        metadata, body = _parse_frontmatter(text)
        name = metadata.get("name") or path.parent.name
        description = metadata.get("description") or f"Skill loaded from {path.name}"
        return Skill(name=name, description=description, content=body, path=path)

    def list_skills(self) -> list[Skill]:
        return sorted(self._skills.values(), key=lambda item: item.name)

    def get_skill(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def build_system_prompt(self, enabled_skills: list[str] | None = None) -> str:
        skills = self.list_skills()
        if enabled_skills:
            selected = [self.get_skill(name) for name in enabled_skills]
            skills = [skill for skill in selected if skill is not None]

        if not skills:
            return (
                "You are a helpful AI assistant with access to tools. "
                "When a task matches an available skill, call list_skills and read_skill "
                "before following the skill instructions."
            )

        lines = [
            "You are a helpful AI assistant with access to tools and skills.",
            "Available skills:",
        ]
        for skill in skills:
            lines.append(f"- {skill.name}: {skill.description}")
        lines.append(
            "Use list_skills and read_skill when you need detailed skill instructions."
        )
        return "\n".join(lines)
