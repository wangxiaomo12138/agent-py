from __future__ import annotations

from typing import Any, AsyncIterator

from openai import AsyncOpenAI

from agent_demo.core.model_logging import log_model_error


class ModelClient:
    def __init__(self, api_key: str, base_url: str) -> None:
        # Some local providers (e.g. Ollama) do not require a real key.
        self.client = AsyncOpenAI(api_key=api_key or "not-needed", base_url=base_url)

    async def chat_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        stream: bool = False,
    ) -> Any:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": stream,
        }
        if tools:
            kwargs["tools"] = tools
        if tool_choice is not None:
            kwargs["tool_choice"] = tool_choice
        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        try:
            return await self.client.chat.completions.create(**kwargs)
        except Exception as exc:
            log_model_error(model=model, error=exc, stream=stream)
            raise

    async def list_models(self) -> list[dict[str, Any]]:
        response = await self.client.models.list()
        return [
            {
                "id": model.id,
                "object": "model",
                "created": getattr(model, "created", 0),
                "owned_by": getattr(model, "owned_by", "upstream"),
            }
            for model in response.data
        ]

    async def stream_chat_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[Any]:
        stream = await self.chat_completion(
            model=model,
            messages=messages,
            tools=tools,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        async for chunk in stream:
            yield chunk
