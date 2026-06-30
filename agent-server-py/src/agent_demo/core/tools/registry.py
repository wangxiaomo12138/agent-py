from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable


ToolHandler = Callable[[dict[str, Any]], Awaitable[str] | str]


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler
    source: str = "builtin"

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


@dataclass
class ToolRegistry:
    skill_loader: Any
    enable_builtin: bool = True
    _tools: dict[str, ToolDefinition] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.reload()

    def reload(self) -> None:
        from agent_demo.core.tools.builtin import register_builtin_tools

        self._tools.clear()
        if self.enable_builtin:
            register_builtin_tools(self, self.skill_loader)

    def register(self, tool: ToolDefinition) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def list_tools(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def openai_schemas(self, *, include_skills: bool = True) -> list[dict[str, Any]]:
        tools = [tool.to_openai_schema() for tool in self._tools.values()]
        if include_skills:
            return tools
        return [
            schema
            for schema in tools
            if not schema["function"]["name"].startswith("skill_")
        ]

    async def execute(self, name: str, arguments: dict[str, Any] | str) -> str:
        tool = self.get(name)
        if tool is None:
            return json.dumps({"error": f"Unknown tool: {name}"}, ensure_ascii=False)

        if isinstance(arguments, str):
            try:
                parsed = json.loads(arguments) if arguments.strip() else {}
            except json.JSONDecodeError as exc:
                return json.dumps(
                    {"error": f"Invalid JSON arguments: {exc}"},
                    ensure_ascii=False,
                )
        else:
            parsed = arguments

        try:
            result = tool.handler(parsed)
            if hasattr(result, "__await__"):
                result = await result
            if isinstance(result, str):
                return result
            return json.dumps(result, ensure_ascii=False, default=str)
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)
