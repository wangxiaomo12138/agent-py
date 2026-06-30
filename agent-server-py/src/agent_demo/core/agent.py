from __future__ import annotations

import json
import uuid
from typing import Any, AsyncIterator

from agent_demo.core.model_client import ModelClient
from agent_demo.core.model_logging import log_model_error, log_model_request, log_model_response
from agent_demo.core.project_context import build_working_dir_system_prompt
from agent_demo.core.runtime_info import build_runtime_system_prompt
from agent_demo.core.skills.loader import SkillLoader
from agent_demo.core.tools.file_paths import working_dir_scope
from agent_demo.core.tools.registry import ToolRegistry


def _message_to_dict(message: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "role": message.role,
        "content": message.content or "",
    }
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        data["tool_calls"] = [
            {
                "id": call.id,
                "type": call.type,
                "function": {
                    "name": call.function.name,
                    "arguments": call.function.arguments,
                },
            }
            for call in tool_calls
        ]
    if getattr(message, "tool_call_id", None):
        data["tool_call_id"] = message.tool_call_id
    if getattr(message, "name", None):
        data["name"] = message.name
    return data


def _message_reasoning(message: Any) -> str:
    reasoning = getattr(message, "reasoning_content", None)
    if reasoning:
        return str(reasoning)
    model_extra = getattr(message, "model_extra", None) or {}
    if isinstance(model_extra, dict):
        value = model_extra.get("reasoning_content") or model_extra.get("reasoning")
        if value:
            return str(value)
    return ""


def _sse_event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _delta_reasoning(delta: Any) -> str:
    reasoning = getattr(delta, "reasoning_content", None)
    if reasoning:
        return reasoning
    model_extra = getattr(delta, "model_extra", None) or {}
    if isinstance(model_extra, dict):
        value = model_extra.get("reasoning_content") or model_extra.get("reasoning")
        if value:
            return str(value)
    return ""


def _merge_tool_call_deltas(
    accumulated: dict[int, dict[str, str]],
    tool_calls: Any,
) -> None:
    if not tool_calls:
        return
    for tool_call in tool_calls:
        index = tool_call.index
        if index not in accumulated:
            accumulated[index] = {"id": "", "name": "", "arguments": ""}
        if tool_call.id:
            accumulated[index]["id"] = tool_call.id
        if tool_call.function and tool_call.function.name:
            accumulated[index]["name"] += tool_call.function.name
        if tool_call.function and tool_call.function.arguments:
            accumulated[index]["arguments"] += tool_call.function.arguments


def _tool_calls_from_accumulated(accumulated: dict[int, dict[str, str]]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for index in sorted(accumulated):
        item = accumulated[index]
        calls.append(
            {
                "id": item["id"] or f"call_{index}",
                "type": "function",
                "function": {
                    "name": item["name"],
                    "arguments": item["arguments"],
                },
            }
        )
    return calls


def _tool_calls_summary(tool_calls: list[Any]) -> list[dict[str, str]]:
    return [
        {
            "name": call.function.name,
            "arguments": call.function.arguments,
        }
        for call in tool_calls
    ]


class AgentRunner:
    def __init__(
        self,
        *,
        model_client: ModelClient,
        tool_registry: ToolRegistry,
        skill_loader: SkillLoader,
        max_tool_rounds: int = 10,
    ) -> None:
        self.model_client = model_client
        self.tool_registry = tool_registry
        self.skill_loader = skill_loader
        self.max_tool_rounds = max_tool_rounds

    def _prepare_messages(
        self,
        messages: list[dict[str, Any]],
        *,
        enable_tools: bool,
        enabled_skills: list[str] | None,
        working_dir: str | None = None,
    ) -> list[dict[str, Any]]:
        system_prompt = self.skill_loader.build_system_prompt(enabled_skills)
        system_prompt = f"{system_prompt}\n\n{build_runtime_system_prompt()}".strip()
        if working_dir and working_dir.strip():
            system_prompt = f"{system_prompt}\n\n{build_working_dir_system_prompt(working_dir)}".strip()
        if not messages:
            return [{"role": "system", "content": system_prompt}]

        prepared = [dict(message) for message in messages]
        if prepared[0].get("role") == "system":
            existing = prepared[0].get("content") or ""
            prepared[0]["content"] = f"{system_prompt}\n\n{existing}".strip()
            return prepared

        return [{"role": "system", "content": system_prompt}, *prepared]

    async def run(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        enable_tools: bool = True,
        enabled_skills: list[str] | None = None,
        working_dir: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        try:
            with working_dir_scope(working_dir) as resolved_working_dir:
                return await self._run_with_scope(
                    model=model,
                    messages=messages,
                    enable_tools=enable_tools,
                    enabled_skills=enabled_skills,
                    working_dir=str(resolved_working_dir) if resolved_working_dir else working_dir,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
        except ValueError as exc:
            return {
                "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
                "model": model,
                "message": {
                    "role": "assistant",
                    "content": str(exc),
                },
                "usage": None,
                "tool_calls_made": [],
            }

    async def _run_with_scope(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        enable_tools: bool,
        enabled_skills: list[str] | None,
        working_dir: str | None,
        temperature: float | None,
        max_tokens: int | None,
    ) -> dict[str, Any]:
        working_messages = self._prepare_messages(
            messages,
            enable_tools=enable_tools,
            enabled_skills=enabled_skills,
            working_dir=working_dir,
        )
        tools = self.tool_registry.openai_schemas() if enable_tools else None
        tool_calls_made: list[dict[str, Any]] = []

        for round_index in range(1, self.max_tool_rounds + 1):
            log_model_request(
                model=model,
                message_count=len(working_messages),
                tools_count=len(tools or []),
                stream=False,
                round_index=round_index,
            )
            response = await self.model_client.chat_completion(
                model=model,
                messages=working_messages,
                tools=tools,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            choice = response.choices[0]
            assistant_message = _message_to_dict(choice.message)
            log_model_response(
                model=response.model or model,
                response_id=response.id,
                content=choice.message.content,
                reasoning=_message_reasoning(choice.message) or None,
                tool_calls=(
                    _tool_calls_summary(choice.message.tool_calls)
                    if choice.message.tool_calls
                    else None
                ),
                finish_reason=choice.finish_reason,
                usage=response.usage.model_dump() if response.usage else None,
                round_index=round_index,
                stream=False,
            )
            working_messages.append(assistant_message)

            if not enable_tools or not choice.message.tool_calls:
                return {
                    "id": response.id,
                    "model": response.model,
                    "message": assistant_message,
                    "usage": response.usage.model_dump() if response.usage else None,
                    "tool_calls_made": tool_calls_made,
                }

            for tool_call in choice.message.tool_calls:
                result = await self.tool_registry.execute(
                    tool_call.function.name,
                    tool_call.function.arguments,
                )
                tool_calls_made.append(
                    {
                        "name": tool_call.function.name,
                        "arguments": tool_call.function.arguments,
                        "result": result,
                    }
                )
                working_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result,
                    }
                )

        return {
            "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
            "model": model,
            "message": {
                "role": "assistant",
                "content": "Reached maximum tool rounds without finishing.",
            },
            "usage": None,
            "tool_calls_made": tool_calls_made,
        }

    async def stream_events(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        enable_tools: bool = True,
        enabled_skills: list[str] | None = None,
        working_dir: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        try:
            with working_dir_scope(working_dir) as resolved_working_dir:
                effective_working_dir = (
                    str(resolved_working_dir) if resolved_working_dir else working_dir
                )
                async for event in self._stream_events_with_scope(
                    model=model,
                    messages=messages,
                    enable_tools=enable_tools,
                    enabled_skills=enabled_skills,
                    working_dir=effective_working_dir,
                    temperature=temperature,
                    max_tokens=max_tokens,
                ):
                    yield event
        except ValueError as exc:
            yield _sse_event({"type": "error", "message": str(exc)})
            yield "data: [DONE]\n\n"

    async def _stream_events_with_scope(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        enable_tools: bool,
        enabled_skills: list[str] | None,
        working_dir: str | None,
        temperature: float | None,
        max_tokens: int | None,
    ) -> AsyncIterator[str]:
        working_messages = self._prepare_messages(
            messages,
            enable_tools=enable_tools,
            enabled_skills=enabled_skills,
            working_dir=working_dir,
        )
        tools = self.tool_registry.openai_schemas() if enable_tools else None
        tool_calls_made: list[dict[str, Any]] = []
        request_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"

        yield _sse_event({"type": "start", "id": request_id, "model": model})

        try:
            for round_index in range(1, self.max_tool_rounds + 1):
                yield _sse_event({"type": "round_start", "round": round_index})

                log_model_request(
                    model=model,
                    message_count=len(working_messages),
                    tools_count=len(tools or []),
                    stream=True,
                    round_index=round_index,
                )

                thinking_parts: list[str] = []
                content_parts: list[str] = []
                tool_call_accum: dict[int, dict[str, str]] = {}
                response_model = model

                async for chunk in self.model_client.stream_chat_completion(
                    model=model,
                    messages=working_messages,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                ):
                    if not chunk.choices:
                        continue
                    choice = chunk.choices[0]
                    delta = choice.delta
                    response_model = chunk.model or response_model

                    reasoning = _delta_reasoning(delta)
                    if reasoning:
                        thinking_parts.append(reasoning)
                        yield _sse_event(
                            {"type": "thinking_delta", "round": round_index, "content": reasoning}
                        )

                    if delta.content:
                        content_parts.append(delta.content)
                        yield _sse_event(
                            {"type": "content_delta", "round": round_index, "content": delta.content}
                        )

                    _merge_tool_call_deltas(tool_call_accum, delta.tool_calls)

                thinking = "".join(thinking_parts)
                content = "".join(content_parts)
                tool_calls = _tool_calls_from_accumulated(tool_call_accum)
                if tool_calls and not any(call["function"]["name"] for call in tool_calls):
                    tool_calls = []

                log_model_response(
                    model=response_model,
                    response_id=request_id,
                    content=content or None,
                    reasoning=thinking or None,
                    tool_calls=(
                        [
                            {
                                "name": call["function"]["name"],
                                "arguments": call["function"]["arguments"],
                            }
                            for call in tool_calls
                        ]
                        if tool_calls
                        else None
                    ),
                    round_index=round_index,
                    stream=True,
                )

                assistant_message: dict[str, Any] = {
                    "role": "assistant",
                    "content": content,
                }
                if thinking:
                    assistant_message["reasoning_content"] = thinking
                if tool_calls:
                    assistant_message["tool_calls"] = tool_calls

                working_messages.append(assistant_message)
                yield _sse_event(
                    {
                        "type": "round_end",
                        "round": round_index,
                        "thinking": thinking,
                        "content": content,
                        "tool_calls": [
                            {
                                "name": call["function"]["name"],
                                "arguments": call["function"]["arguments"],
                            }
                            for call in tool_calls
                        ],
                    }
                )

                if not enable_tools or not tool_calls:
                    yield _sse_event(
                        {
                            "type": "message_done",
                            "id": request_id,
                            "model": response_model,
                            "content": content,
                            "thinking": thinking,
                            "tool_calls_made": tool_calls_made,
                        }
                    )
                    yield _sse_event({"type": "done"})
                    yield "data: [DONE]\n\n"
                    return

                for call in tool_calls:
                    name = call["function"]["name"]
                    arguments = call["function"]["arguments"]
                    yield _sse_event(
                        {
                            "type": "tool_call_start",
                            "round": round_index,
                            "name": name,
                            "arguments": arguments,
                        }
                    )
                    result = await self.tool_registry.execute(name, arguments)
                    record = {"name": name, "arguments": arguments, "result": result}
                    tool_calls_made.append(record)
                    yield _sse_event(
                        {
                            "type": "tool_call_result",
                            "round": round_index,
                            "name": name,
                            "arguments": arguments,
                            "result": result,
                        }
                    )
                    working_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call["id"],
                            "content": result,
                        }
                    )

            fallback = "Reached maximum tool rounds without finishing."
            yield _sse_event(
                {
                    "type": "message_done",
                    "id": request_id,
                    "model": model,
                    "content": fallback,
                    "thinking": "",
                    "tool_calls_made": tool_calls_made,
                }
            )
            yield _sse_event({"type": "done"})
            yield "data: [DONE]\n\n"
        except Exception as exc:
            log_model_error(model=model, error=exc, stream=True)
            yield _sse_event({"type": "error", "message": str(exc)})
            yield "data: [DONE]\n\n"

    async def stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        enable_tools: bool = True,
        enabled_skills: list[str] | None = None,
        working_dir: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        async for event in self.stream_events(
            model=model,
            messages=messages,
            enable_tools=enable_tools,
            enabled_skills=enabled_skills,
            working_dir=working_dir,
            temperature=temperature,
            max_tokens=max_tokens,
        ):
            yield event
