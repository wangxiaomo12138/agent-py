from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class MCPServerConfig(BaseModel):
    name: str
    transport: Literal["stdio", "streamable_http"] = "stdio"
    enabled: bool = True
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_transport(self) -> MCPServerConfig:
        if self.transport == "stdio" and not self.command:
            raise ValueError(f"MCP server '{self.name}' requires command for stdio transport")
        if self.transport == "streamable_http" and not self.url:
            raise ValueError(
                f"MCP server '{self.name}' requires url for streamable_http transport"
            )
        return self


class MCPServersFile(BaseModel):
    servers: list[MCPServerConfig] = Field(default_factory=list)


def load_mcp_servers_config(path: Path) -> list[MCPServerConfig]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return [MCPServerConfig.model_validate(item) for item in data]
    return MCPServersFile.model_validate(data).servers


def dump_mcp_servers_config(path: Path, servers: list[MCPServerConfig]) -> None:
    payload: dict[str, Any] = {
        "servers": [server.model_dump(exclude_none=True) for server in servers]
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
