from __future__ import annotations

from agent_demo.config import settings
from agent_demo.core.agent import AgentRunner
from agent_demo.core.mcp.client_manager import MCPClientManager
from agent_demo.core.model_client import ModelClient
from agent_demo.core.skills.loader import SkillLoader
from agent_demo.core.tools.registry import ToolRegistry


class AppState:
    def __init__(self) -> None:
        self.model_client = ModelClient(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
        )
        self.skill_loader = SkillLoader(settings.skills_path)
        self.mcp_manager = MCPClientManager(config_path=str(settings.mcp_servers_config_path))
        self.tool_registry = ToolRegistry(
            skill_loader=self.skill_loader,
            enable_builtin=settings.enable_builtin_tools,
        )
        self.agent_runner = AgentRunner(
            model_client=self.model_client,
            tool_registry=self.tool_registry,
            skill_loader=self.skill_loader,
            max_tool_rounds=settings.max_tool_rounds,
        )

    async def startup(self) -> None:
        if settings.enable_mcp_client:
            await self.mcp_manager.connect_all()
            self.mcp_manager.register_tools(self.tool_registry)

    async def shutdown(self) -> None:
        await self.mcp_manager.disconnect_all()

    def reload_skills(self) -> None:
        self.skill_loader.reload()
        self.reload_tools()

    def reload_tools(self) -> None:
        self.tool_registry.reload()
        if settings.enable_mcp_client:
            self.mcp_manager.register_tools(self.tool_registry)

    async def reload_mcp(self) -> None:
        if not settings.enable_mcp_client:
            return
        await self.mcp_manager.connect_all()
        self.reload_tools()


app_state: AppState | None = None


def get_app_state() -> AppState:
    global app_state
    if app_state is None:
        app_state = AppState()
    return app_state
