from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from agent_demo.app_state import get_app_state
from agent_demo.config import settings


def create_mcp_server_app() -> Any:
    mcp = FastMCP(
        "agent-demo",
        instructions=(
            "Agent Demo MCP server. Exposes agent chat, skills, and tool discovery "
            "over the Model Context Protocol."
        ),
    )

    @mcp.tool(
        name="agent_chat",
        description="Run the agent with a user message. Supports tool calling and skills.",
    )
    async def agent_chat(
        message: str,
        model: str | None = None,
        enable_tools: bool = True,
        enabled_skills: list[str] | None = None,
    ) -> str:
        state = get_app_state()
        result = await state.agent_runner.run(
            model=model or settings.default_model,
            messages=[{"role": "user", "content": message}],
            enable_tools=enable_tools,
            enabled_skills=enabled_skills,
        )
        content = result["message"].get("content") or ""
        tool_calls = result.get("tool_calls_made") or []
        if not tool_calls:
            return content
        return (
            f"{content}\n\n---\nTool calls:\n"
            + "\n".join(
                f"- {item['name']}: {item['result'][:200]}"
                for item in tool_calls
            )
        )

    @mcp.tool(name="list_skills", description="List available agent skills.")
    async def list_skills() -> str:
        state = get_app_state()
        skills = state.skill_loader.list_skills()
        lines = [f"{skill.name}: {skill.description}" for skill in skills]
        return "\n".join(lines) if lines else "No skills configured."

    @mcp.tool(name="read_skill", description="Read full instructions for a skill by name.")
    async def read_skill(name: str) -> str:
        state = get_app_state()
        skill = state.skill_loader.get_skill(name)
        if skill is None:
            return f"Skill not found: {name}"
        return skill.content

    @mcp.tool(name="list_tools", description="List all tools available to the agent.")
    async def list_tools() -> str:
        state = get_app_state()
        tools = state.tool_registry.list_tools()
        lines = [f"{tool.name} [{tool.source}]: {tool.description}" for tool in tools]
        return "\n".join(lines) if lines else "No tools registered."

    @mcp.tool(name="list_mcp_servers", description="List connected MCP servers and their tools.")
    async def list_mcp_servers() -> str:
        state = get_app_state()
        statuses = state.mcp_manager.status()
        if not statuses:
            return "No MCP servers configured."
        chunks: list[str] = []
        for item in statuses:
            header = (
                f"{item['name']} ({item['transport']}) "
                f"connected={item['connected']}"
            )
            if item.get("error"):
                header += f" error={item['error']}"
            tool_lines = [
                f"  - {tool['registered_name']}: {tool['description'] or tool['name']}"
                for tool in item.get("tools", [])
            ]
            chunks.append(header + ("\n" + "\n".join(tool_lines) if tool_lines else ""))
        return "\n\n".join(chunks)

    return mcp.streamable_http_app()
