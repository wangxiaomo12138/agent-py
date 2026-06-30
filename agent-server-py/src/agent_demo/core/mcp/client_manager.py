from __future__ import annotations

import json
import logging
import re
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

import httpx
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from agent_demo.core.mcp.config import MCPServerConfig, load_mcp_servers_config
from agent_demo.core.tools.registry import ToolDefinition, ToolRegistry

logger = logging.getLogger(__name__)


def _sanitize_segment(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", value)


def build_mcp_tool_name(server_name: str, tool_name: str) -> str:
    return f"mcp_{_sanitize_segment(server_name)}_{_sanitize_segment(tool_name)}"[:64]


def format_call_tool_result(result: types.CallToolResult) -> str:
    parts: list[str] = []
    for block in result.content:
        if isinstance(block, types.TextContent):
            parts.append(block.text)
        elif isinstance(block, types.ImageContent):
            parts.append(f"[image:{block.mimeType}]")
        elif isinstance(block, types.EmbeddedResource):
            parts.append(json.dumps(block.model_dump(), ensure_ascii=False, default=str))
        else:
            parts.append(str(block))

    if result.isError:
        return json.dumps({"error": "\n".join(parts) or "MCP tool failed"}, ensure_ascii=False)

    if parts:
        return parts[0] if len(parts) == 1 else "\n".join(parts)

    if result.structuredContent is not None:
        return json.dumps(result.structuredContent, ensure_ascii=False, default=str)

    return json.dumps({"ok": True}, ensure_ascii=False)


@dataclass
class ConnectedMCPServer:
    config: MCPServerConfig
    session: ClientSession | None = None
    tools: list[types.Tool] = field(default_factory=list)
    error: str | None = None


@dataclass
class MCPClientManager:
    config_path: str
    _stack: AsyncExitStack = field(default_factory=AsyncExitStack, init=False)
    _servers: dict[str, ConnectedMCPServer] = field(default_factory=dict, init=False)
    _tool_index: dict[str, tuple[str, str]] = field(default_factory=dict, init=False)

    @property
    def servers(self) -> dict[str, ConnectedMCPServer]:
        return self._servers

    def load_configs(self) -> list[MCPServerConfig]:
        return load_mcp_servers_config(__import__("pathlib").Path(self.config_path))

    async def connect_all(self) -> None:
        await self.disconnect_all()
        configs = [cfg for cfg in self.load_configs() if cfg.enabled]
        for config in configs:
            try:
                await self._connect_server(config)
            except Exception as exc:
                logger.exception("Failed to connect MCP server %s", config.name)
                self._servers[config.name] = ConnectedMCPServer(
                    config=config,
                    error=str(exc),
                )

    async def _connect_server(self, config: MCPServerConfig) -> None:
        if config.transport == "stdio":
            assert config.command is not None
            server_params = StdioServerParameters(
                command=config.command,
                args=config.args,
                env=config.env or None,
            )
            read, write = await self._stack.enter_async_context(stdio_client(server_params))
        else:
            assert config.url is not None
            http_client = httpx.AsyncClient(headers=config.headers or None, timeout=60.0)
            transport = await self._stack.enter_async_context(
                streamable_http_client(config.url, http_client=http_client)
            )
            read, write, _ = transport

        session = await self._stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        tools_result = await session.list_tools()
        connected = ConnectedMCPServer(
            config=config,
            session=session,
            tools=list(tools_result.tools),
        )
        self._servers[config.name] = connected
        logger.info(
            "Connected MCP server '%s' with %d tools",
            config.name,
            len(connected.tools),
        )

    async def disconnect_all(self) -> None:
        self._servers.clear()
        self._tool_index.clear()
        await self._stack.aclose()
        self._stack = AsyncExitStack()

    def register_tools(self, registry: ToolRegistry) -> None:
        self._tool_index.clear()
        for server_name, connected in self._servers.items():
            if connected.error or connected.session is None:
                continue
            for tool in connected.tools:
                registered_name = build_mcp_tool_name(server_name, tool.name)
                self._tool_index[registered_name] = (server_name, tool.name)
                parameters = tool.inputSchema or {"type": "object", "properties": {}}

                async def handler(
                    args: dict[str, Any],
                    *,
                    _server_name: str = server_name,
                    _tool_name: str = tool.name,
                ) -> str:
                    return await self.call_tool(_server_name, _tool_name, args)

                registry.register(
                    ToolDefinition(
                        name=registered_name,
                        description=f"[MCP:{server_name}] {tool.description or tool.name}",
                        parameters=parameters,
                        handler=handler,
                        source=f"mcp:{server_name}",
                    )
                )

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> str:
        connected = self._servers.get(server_name)
        if connected is None:
            return json.dumps(
                {"error": f"MCP server not connected: {server_name}"},
                ensure_ascii=False,
            )
        if connected.error or connected.session is None:
            return json.dumps(
                {"error": connected.error or f"MCP server unavailable: {server_name}"},
                ensure_ascii=False,
            )
        try:
            result = await connected.session.call_tool(tool_name, arguments=arguments)
            return format_call_tool_result(result)
        except Exception as exc:
            logger.exception(
                "MCP tool call failed: server=%s tool=%s", server_name, tool_name
            )
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    def status(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for name, connected in self._servers.items():
            items.append(
                {
                    "name": name,
                    "transport": connected.config.transport,
                    "enabled": connected.config.enabled,
                    "connected": connected.error is None and connected.session is not None,
                    "error": connected.error,
                    "tools": [
                        {
                            "name": tool.name,
                            "registered_name": build_mcp_tool_name(name, tool.name),
                            "description": tool.description,
                        }
                        for tool in connected.tools
                    ],
                }
            )
        return items
