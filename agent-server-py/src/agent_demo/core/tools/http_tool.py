from __future__ import annotations

import ipaddress
import json
import socket
from typing import Any
from urllib.parse import urlparse

import httpx

from agent_demo.config import settings


def _is_blocked_host(hostname: str) -> bool:
    if not hostname:
        return True
    host = hostname.strip().lower().strip("[]")
    if host in {"localhost", "metadata.google.internal"}:
        return True
    if host.endswith(".local") or host.endswith(".internal"):
        return True
    try:
        address = ipaddress.ip_address(host)
        return not address.is_global
    except ValueError:
        pass
    try:
        for family, _, _, _, sockaddr in socket.getaddrinfo(host, None):
            if family == socket.AF_INET or family == socket.AF_INET6:
                ip = ipaddress.ip_address(sockaddr[0])
                if not ip.is_global:
                    return True
    except socket.gaierror:
        return False
    return False


def _validate_url(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return "Only http and https URLs are supported"
    if not parsed.netloc:
        return "Invalid URL"
    if (
        settings.http_tool_enforce_allowed_hosts
        and settings.http_tool_allowed_hosts
    ):
        allowed = {item.strip().lower() for item in settings.http_tool_allowed_hosts.split(",") if item.strip()}
        host = parsed.hostname or ""
        if host.lower() not in allowed:
            return f"Host not allowed: {host}"
    elif settings.http_tool_block_private_hosts and _is_blocked_host(parsed.hostname or ""):
        return f"Requests to private or local hosts are blocked: {parsed.hostname}"
    return None


def _truncate_text(text: str) -> tuple[str, bool]:
    limit = settings.http_tool_max_response_bytes
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return text, False
    truncated = encoded[:limit].decode("utf-8", errors="ignore")
    return truncated, True


async def execute_http_request(args: dict[str, Any]) -> str:
    method = str(args.get("method", "GET")).upper().strip()
    url = str(args.get("url", "")).strip()
    headers = args.get("headers") or {}
    params = args.get("params") or {}
    json_body = args.get("json")
    body = args.get("body")
    timeout = float(args.get("timeout", settings.http_tool_timeout))

    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"}:
        return json.dumps({"error": f"Unsupported method: {method}"}, ensure_ascii=False)
    if not url:
        return json.dumps({"error": "url is required"}, ensure_ascii=False)
    if url_error := _validate_url(url):
        return json.dumps({"error": url_error}, ensure_ascii=False)
    if not isinstance(headers, dict):
        return json.dumps({"error": "headers must be an object"}, ensure_ascii=False)
    if not isinstance(params, dict):
        return json.dumps({"error": "params must be an object"}, ensure_ascii=False)

    request_kwargs: dict[str, Any] = {
        "method": method,
        "url": url,
        "headers": {str(k): str(v) for k, v in headers.items()},
        "params": {str(k): v for k, v in params.items()},
        "timeout": timeout,
        "follow_redirects": True,
    }
    if json_body is not None:
        request_kwargs["json"] = json_body
    elif body is not None:
        request_kwargs["content"] = body if isinstance(body, (bytes, str)) else str(body)

    try:
        async with httpx.AsyncClient() as client:
            response = await client.request(**request_kwargs)
    except httpx.TimeoutException:
        return json.dumps({"error": f"Request timed out after {timeout}s"}, ensure_ascii=False)
    except httpx.RequestError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)

    content_type = response.headers.get("content-type", "")
    text = response.text
    text, truncated = _truncate_text(text)

    payload: dict[str, Any] = {
        "status_code": response.status_code,
        "url": str(response.url),
        "headers": dict(response.headers),
        "content_type": content_type,
        "truncated": truncated,
    }

    if "application/json" in content_type.lower():
        try:
            payload["json"] = response.json()
        except ValueError:
            payload["body"] = text
    else:
        payload["body"] = text

    return json.dumps(payload, ensure_ascii=False)


HTTP_REQUEST_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "method": {
            "type": "string",
            "enum": ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
            "description": "HTTP method. Defaults to GET.",
        },
        "url": {
            "type": "string",
            "description": "Full request URL, e.g. https://api.example.com/users",
        },
        "headers": {
            "type": "object",
            "description": "Optional HTTP headers.",
            "additionalProperties": {"type": "string"},
        },
        "params": {
            "type": "object",
            "description": "Optional query string parameters.",
            "additionalProperties": True,
        },
        "json": {
            "description": "Optional JSON request body. Use this for JSON APIs.",
        },
        "body": {
            "type": "string",
            "description": "Optional raw request body when json is not used.",
        },
        "timeout": {
            "type": "number",
            "description": "Request timeout in seconds.",
        },
    },
    "required": ["url"],
}
