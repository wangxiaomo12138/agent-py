from __future__ import annotations

import json
import logging
from typing import Any

from agent_demo.config import settings

logger = logging.getLogger("agent_demo.model")


def _truncate(text: str | None, max_chars: int | None = None) -> str:
    if not text:
        return ""
    limit = max_chars if max_chars is not None else settings.model_log_max_chars
    if len(text) <= limit:
        return text
    omitted = len(text) - limit
    return f"{text[:limit]}... [truncated {omitted} chars]"


def log_model_request(
    *,
    model: str,
    message_count: int,
    tools_count: int,
    stream: bool,
    round_index: int | None = None,
) -> None:
    if not settings.model_log_enabled:
        return
    parts = [
        f"model={model}",
        f"messages={message_count}",
        f"tools={tools_count}",
        f"stream={stream}",
    ]
    if round_index is not None:
        parts.append(f"round={round_index}")
    logger.info("model request %s", " ".join(parts))


def log_model_response(
    *,
    model: str,
    content: str | None = None,
    reasoning: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    response_id: str | None = None,
    finish_reason: str | None = None,
    usage: dict[str, Any] | None = None,
    round_index: int | None = None,
    stream: bool = False,
) -> None:
    if not settings.model_log_enabled:
        return

    header = [
        f"model={model}",
        f"stream={stream}",
    ]
    if response_id:
        header.append(f"id={response_id}")
    if round_index is not None:
        header.append(f"round={round_index}")
    if finish_reason:
        header.append(f"finish_reason={finish_reason}")
    logger.info("model response %s", " ".join(header))

    if reasoning:
        logger.info("  reasoning: %s", _truncate(reasoning))
    if content:
        logger.info("  content: %s", _truncate(content))
    if tool_calls:
        logger.info(
            "  tool_calls: %s",
            _truncate(json.dumps(tool_calls, ensure_ascii=False)),
        )
    if usage:
        logger.info("  usage: %s", usage)


def log_model_error(*, model: str, error: BaseException, stream: bool = False) -> None:
    if not settings.model_log_enabled:
        return
    logger.error(
        "model error model=%s stream=%s: %s: %s",
        model,
        stream,
        type(error).__name__,
        error,
        exc_info=True,
    )
