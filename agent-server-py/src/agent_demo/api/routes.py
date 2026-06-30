from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from agent_demo.app_state import AppState, get_app_state
from agent_demo.config import REPO_ROOT, settings
from agent_demo.core.runtime_info import get_runtime_info
from agent_demo.core.tools.file_paths import allowed_roots, resolve_user_working_dir


router = APIRouter()


class ChatMessage(BaseModel):
    role: str
    content: str | None = None
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


class ChatCompletionRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage]
    temperature: float | None = None
    max_tokens: int | None = None
    stream: bool = False
    tools: list[dict[str, Any]] | None = None
    tool_choice: str | dict[str, Any] | None = None
    enable_tools: bool | None = Field(
        default=None,
        description="Enable agent tool loop. Defaults to true when tools are not explicitly disabled.",
    )
    enabled_skills: list[str] | None = Field(
        default=None,
        description="Optional list of skill names to expose in the system prompt.",
    )
    stream_format: str | None = Field(
        default=None,
        description="When stream=true, use 'agent' for rich SSE events with thinking and tool calls.",
    )
    working_dir: str | None = Field(
        default=None,
        description="Session working directory. Automatically grants file/python tool access to this path.",
    )


class WorkingDirRequest(BaseModel):
    path: str


class SkillInfo(BaseModel):
    name: str
    description: str
    path: str


class ToolInfo(BaseModel):
    name: str
    description: str
    source: str


class MCPServerStatus(BaseModel):
    name: str
    transport: str
    enabled: bool
    connected: bool
    error: str | None = None
    tools: list[dict[str, Any]] = Field(default_factory=list)


def verify_api_key(authorization: str | None = Header(default=None)) -> None:
    if not settings.api_key.strip():
        return
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if token != settings.api_key.strip():
        raise HTTPException(status_code=401, detail="Invalid API key")


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ui/config")
async def ui_config() -> dict[str, Any]:
    api_key = settings.api_key.strip()
    return {
        "apiBase": "/v1",
        "apiKey": api_key,
        "defaultModel": settings.default_model,
        "needAuth": bool(api_key),
        "repoRoot": str(REPO_ROOT),
        "defaultAllowedDirs": [str(path) for path in allowed_roots()],
        "runtime": get_runtime_info(),
    }


@router.post("/ui/validate-working-dir")
async def validate_working_dir(body: WorkingDirRequest) -> dict[str, Any]:
    resolved, error = resolve_user_working_dir(body.path)
    if error or resolved is None:
        return {"valid": False, "error": error or "Invalid working directory"}
    return {"valid": True, "path": str(resolved)}


@router.get("/v1/models")
async def list_models(
    _: None = Depends(verify_api_key),
    state: AppState = Depends(get_app_state),
) -> dict[str, Any]:
    try:
        models = await state.model_client.list_models()
    except Exception:
        models = [
            {
                "id": settings.default_model,
                "object": "model",
                "created": 0,
                "owned_by": "agent-demo",
            }
        ]
    return {"object": "list", "data": models}


@router.get("/v1/skills", response_model=list[SkillInfo])
async def list_skills(
    _: None = Depends(verify_api_key),
    state: AppState = Depends(get_app_state),
) -> list[SkillInfo]:
    return [
        SkillInfo(name=skill.name, description=skill.description, path=str(skill.path))
        for skill in state.skill_loader.list_skills()
    ]


@router.get("/v1/tools", response_model=list[ToolInfo])
async def list_tools(
    _: None = Depends(verify_api_key),
    state: AppState = Depends(get_app_state),
) -> list[ToolInfo]:
    return [
        ToolInfo(name=tool.name, description=tool.description, source=tool.source)
        for tool in state.tool_registry.list_tools()
    ]


@router.post("/v1/chat/completions")
async def chat_completions(
    request_body: ChatCompletionRequest,
    request: Request,
    _: None = Depends(verify_api_key),
    state: AppState = Depends(get_app_state),
):
    model = request_body.model or settings.default_model
    messages = [message.model_dump(exclude_none=True) for message in request_body.messages]
    enable_tools = (
        True if request_body.enable_tools is None else request_body.enable_tools
    )

    if request_body.stream:
        from fastapi.responses import StreamingResponse

        use_agent_stream = (request_body.stream_format or "").lower() == "agent"
        stream = (
            state.agent_runner.stream_events(
                model=model,
                messages=messages,
                enable_tools=enable_tools,
                enabled_skills=request_body.enabled_skills,
                working_dir=request_body.working_dir,
                temperature=request_body.temperature,
                max_tokens=request_body.max_tokens,
            )
            if use_agent_stream
            else state.agent_runner.stream(
                model=model,
                messages=messages,
                enable_tools=enable_tools,
                enabled_skills=request_body.enabled_skills,
                working_dir=request_body.working_dir,
                temperature=request_body.temperature,
                max_tokens=request_body.max_tokens,
            )
        )
        return StreamingResponse(
            stream,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    result = await state.agent_runner.run(
        model=model,
        messages=messages,
        enable_tools=enable_tools,
        enabled_skills=request_body.enabled_skills,
        working_dir=request_body.working_dir,
        temperature=request_body.temperature,
        max_tokens=request_body.max_tokens,
    )

    return {
        "id": result["id"],
        "object": "chat.completion",
        "created": int(__import__("time").time()),
        "model": result["model"],
        "choices": [
            {
                "index": 0,
                "message": result["message"],
                "finish_reason": "stop",
            }
        ],
        "usage": result.get("usage"),
        "agent_demo": {
            "tool_calls_made": result.get("tool_calls_made", []),
        },
    }


@router.post("/v1/skills/reload")
async def reload_skills(
    _: None = Depends(verify_api_key),
    state: AppState = Depends(get_app_state),
) -> dict[str, Any]:
    state.reload_skills()
    skills = state.skill_loader.list_skills()
    return {"reloaded": True, "count": len(skills)}


@router.get("/v1/mcp/servers", response_model=list[MCPServerStatus])
async def list_mcp_servers(
    _: None = Depends(verify_api_key),
    state: AppState = Depends(get_app_state),
) -> list[MCPServerStatus]:
    return [MCPServerStatus(**item) for item in state.mcp_manager.status()]


@router.post("/v1/mcp/reload")
async def reload_mcp_servers(
    _: None = Depends(verify_api_key),
    state: AppState = Depends(get_app_state),
) -> dict[str, Any]:
    await state.reload_mcp()
    statuses = state.mcp_manager.status()
    connected = sum(1 for item in statuses if item["connected"])
    tool_count = sum(len(item.get("tools", [])) for item in statuses)
    return {
        "reloaded": True,
        "servers": len(statuses),
        "connected": connected,
        "tools": tool_count,
    }
