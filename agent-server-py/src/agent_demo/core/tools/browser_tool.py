from __future__ import annotations

import asyncio
import json
import ipaddress
import socket
import time
from typing import Any
from urllib.parse import urlparse

import httpx
import websockets

from agent_demo.config import settings
from agent_demo.core.tools.file_paths import resolve_allowed_path
from agent_demo.core.tools.http_tool import _validate_url

WAIT_UNTIL_VALUES = {"load", "domcontentloaded", "networkidle", "commit"}
BROWSER_MODES = {"launch", "cdp", "auto"}
READY_STATE_CHECKS = {
    "commit": lambda state: True,
    "domcontentloaded": lambda state: state in {"interactive", "complete"},
    "load": lambda state: state == "complete",
    "networkidle": lambda state: state == "complete",
}


def _truncate_text(text: str, max_bytes: int) -> tuple[str, bool]:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text, False
    return encoded[:max_bytes].decode("utf-8", errors="ignore"), True


def _serialize_result(value: Any) -> Any:
    try:
        json.dumps(value, ensure_ascii=False, default=str)
        return value
    except TypeError:
        return str(value)


def _is_local_host(hostname: str) -> bool:
    host = hostname.strip().lower().strip("[]")
    if host in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        address = ipaddress.ip_address(host)
        return address.is_loopback
    except ValueError:
        pass
    try:
        for family, _, _, _, sockaddr in socket.getaddrinfo(host, None):
            if family in {socket.AF_INET, socket.AF_INET6}:
                ip = ipaddress.ip_address(sockaddr[0])
                if ip.is_loopback:
                    return True
    except socket.gaierror:
        return False
    return False


def _validate_cdp_url(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https", "ws", "wss"}:
        return "CDP URL must use http, https, ws, or wss scheme"
    if not parsed.netloc:
        return "Invalid CDP URL"
    host = parsed.hostname or ""
    if settings.browser_tool_cdp_allow_remote:
        return None
    if not _is_local_host(host):
        return f"CDP URL must point to localhost for safety: {host}"
    return None


def _resolve_mode(mode: str, cdp_url: str) -> tuple[str, str | None]:
    normalized = (mode or "auto").strip().lower()
    if normalized not in BROWSER_MODES:
        allowed = ", ".join(sorted(BROWSER_MODES))
        return "", f"mode must be one of: {allowed}"

    if normalized == "auto":
        normalized = "cdp" if cdp_url else "launch"

    if normalized == "cdp" and not cdp_url:
        return "", "cdp mode requires cdp_url or BROWSER_TOOL_CDP_URL"

    if normalized == "cdp" and (error := _validate_cdp_url(cdp_url)):
        return "", error

    return normalized, None


async def _resolve_cdp_websocket_url(cdp_url: str) -> str:
    endpoint = cdp_url.rstrip("/")
    if endpoint.startswith("ws"):
        return endpoint

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(f"{endpoint}/json/version")
        response.raise_for_status()
        payload = response.json()
    websocket_url = payload.get("webSocketDebuggerUrl")
    if not websocket_url:
        raise RuntimeError("CDP endpoint did not return webSocketDebuggerUrl")
    return str(websocket_url)


class _CdpConnection:
    def __init__(self, websocket: Any) -> None:
        self._websocket = websocket
        self._next_id = 0
        self._pending: dict[int, asyncio.Future[Any]] = {}
        self._reader_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._reader_task = asyncio.create_task(self._reader())

    async def close(self) -> None:
        if self._reader_task is not None:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            self._reader_task = None
        for future in self._pending.values():
            if not future.done():
                future.set_exception(RuntimeError("CDP connection closed"))
        self._pending.clear()

    async def _reader(self) -> None:
        async for raw in self._websocket:
            message = json.loads(raw)
            message_id = message.get("id")
            if message_id is None:
                continue
            future = self._pending.pop(message_id, None)
            if future is None or future.done():
                continue
            if "error" in message:
                future.set_exception(RuntimeError(json.dumps(message["error"], ensure_ascii=False)))
            else:
                future.set_result(message.get("result"))

    async def send(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout: float = 60.0,
    ) -> Any:
        self._next_id += 1
        message_id = self._next_id
        payload: dict[str, Any] = {
            "id": message_id,
            "method": method,
            "params": params or {},
        }
        if session_id:
            payload["sessionId"] = session_id
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[message_id] = future
        await self._websocket.send(json.dumps(payload))
        return await asyncio.wait_for(future, timeout)


class _HiddenCdpSession:
    def __init__(self, cdp_url: str, *, timeout_ms: int) -> None:
        self._cdp_url = cdp_url
        self._timeout_ms = timeout_ms
        self._connection: _CdpConnection | None = None
        self._websocket: Any | None = None
        self._target_id: str | None = None
        self._session_id: str | None = None
        self.url = "about:blank"

    async def __aenter__(self) -> _HiddenCdpSession:
        websocket_url = await _resolve_cdp_websocket_url(self._cdp_url)
        self._websocket = await websockets.connect(
            websocket_url,
            max_size=settings.browser_tool_max_result_bytes * 4,
        )
        self._connection = _CdpConnection(self._websocket)
        await self._connection.start()

        create_result = await self._connection.send(
            "Target.createTarget",
            {"url": "about:blank", "hidden": True, "background": True},
            timeout=self._timeout_ms / 1000,
        )
        self._target_id = create_result["targetId"]
        attach_result = await self._connection.send(
            "Target.attachToTarget",
            {"targetId": self._target_id, "flatten": True},
            timeout=self._timeout_ms / 1000,
        )
        self._session_id = attach_result["sessionId"]
        await self._connection.send("Page.enable", session_id=self._session_id)
        await self._connection.send("Runtime.enable", session_id=self._session_id)
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    async def detach(self) -> None:
        if self._connection is not None:
            await self._connection.close()
            self._connection = None
        if self._websocket is not None:
            await self._websocket.close()
            self._websocket = None

    async def goto(self, url: str, *, wait_until: str) -> None:
        if self._connection is None or self._session_id is None:
            raise RuntimeError("Hidden CDP session is not connected")

        await self._connection.send(
            "Page.navigate",
            {"url": url},
            session_id=self._session_id,
            timeout=self._timeout_ms / 1000,
        )
        self.url = url
        if wait_until != "commit":
            await self._wait_for_ready_state(wait_until)

    async def wait_for_timeout(self, wait_ms: int) -> None:
        if wait_ms > 0:
            await asyncio.sleep(wait_ms / 1000)

    async def evaluate_fn(self, fn_source: str, arg: Any) -> Any:
        if self._connection is None or self._session_id is None:
            raise RuntimeError("Hidden CDP session is not connected")

        expression = f"({fn_source})({json.dumps(arg, ensure_ascii=False)})"
        result = await self._connection.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
            },
            session_id=self._session_id,
            timeout=self._timeout_ms / 1000,
        )
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            text = details.get("text") or details.get("exception", {}).get("description") or str(details)
            raise RuntimeError(text)
        return result.get("result", {}).get("value")

    async def evaluate_script(self, script_content: str) -> Any:
        if self._connection is None or self._session_id is None:
            raise RuntimeError("Hidden CDP session is not connected")

        wrapped = (
            "(async () => {"
            "const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;"
            f"const fn = new AsyncFunction({json.dumps(script_content)});"
            "return await fn();"
            "})()"
        )
        result = await self._connection.send(
            "Runtime.evaluate",
            {
                "expression": wrapped,
                "awaitPromise": True,
                "returnByValue": True,
            },
            session_id=self._session_id,
            timeout=self._timeout_ms / 1000,
        )
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            text = details.get("text") or details.get("exception", {}).get("description") or str(details)
            raise RuntimeError(text)
        return result.get("result", {}).get("value")

    async def title(self) -> str:
        value = await self.evaluate_script("return document.title || '';")
        return str(value or "")

    async def close(self) -> None:
        if self._connection is not None and self._target_id:
            try:
                await self._connection.send("Target.closeTarget", {"targetId": self._target_id})
            except Exception:
                pass
        await self.detach()
        self._target_id = None
        self._session_id = None

    async def _wait_for_ready_state(self, wait_until: str) -> None:
        if self._connection is None or self._session_id is None:
            return

        check = READY_STATE_CHECKS.get(wait_until, READY_STATE_CHECKS["load"])
        deadline = time.monotonic() + self._timeout_ms / 1000
        while time.monotonic() < deadline:
            result = await self._connection.send(
                "Runtime.evaluate",
                {"expression": "document.readyState", "returnByValue": True},
                session_id=self._session_id,
                timeout=max(1.0, deadline - time.monotonic()),
            )
            ready_state = result.get("result", {}).get("value")
            if check(ready_state):
                if wait_until == "networkidle":
                    await asyncio.sleep(0.5)
                return
            await asyncio.sleep(0.05)
        raise TimeoutError(f"Timed out waiting for navigation ({wait_until})")


async def _launch_browser(playwright: Any, *, headless: bool) -> Any:
    return await playwright.chromium.launch(headless=headless)


async def _connect_browser(playwright: Any, cdp_url: str) -> Any:
    endpoint = cdp_url.rstrip("/")
    if endpoint.startswith("ws"):
        return await playwright.chromium.connect(endpoint)
    return await playwright.chromium.connect_over_cdp(endpoint)


async def _acquire_page(
    browser: Any,
    *,
    mode: str,
    new_tab: bool,
    background: bool,
) -> tuple[Any, bool]:
    if mode == "cdp":
        context = browser.contexts[0] if browser.contexts else await browser.new_context()
        if new_tab or not context.pages:
            if background:
                anchor = context.pages[0] if context.pages else await context.new_page()
                cdp = await context.new_cdp_session(anchor)
                async with context.expect_page() as page_info:
                    await cdp.send(
                        "Target.createTarget",
                        {"url": "about:blank", "background": True},
                    )
                return await page_info.value, True
            return await context.new_page(), True
        return context.pages[0], False

    return await browser.new_page(), True


async def _release_page(browser: Any, page: Any, *, mode: str, created_page: bool, close_page: bool) -> None:
    if created_page and close_page:
        await page.close()
    if mode == "launch":
        await browser.close()


async def _run_with_hidden_cdp(
    *,
    url: str,
    script_content: str,
    cdp_url: str,
    wait_until: str,
    wait_ms: int,
    timeout_ms: int,
    close_page: bool,
) -> tuple[Any, str, str]:
    session = _HiddenCdpSession(cdp_url, timeout_ms=timeout_ms)
    await session.__aenter__()
    try:
        await session.goto(url, wait_until=wait_until)
        await session.wait_for_timeout(wait_ms)
        result = await session.evaluate_script(script_content)
        final_url = str(await session.evaluate_script("return location.href") or url)
        title = await session.title()
        return result, final_url, title
    finally:
        if close_page:
            await session.close()
        else:
            await session.detach()


async def run_browser_script(args: dict[str, Any]) -> str:
    url = str(args.get("url", "")).strip()
    script_path = str(args.get("script_path", "")).strip()
    wait_until = str(args.get("wait_until", settings.browser_tool_wait_until)).strip().lower()
    wait_ms = int(args.get("wait_ms", settings.browser_tool_wait_ms) or 0)
    timeout = float(args.get("timeout", settings.browser_tool_timeout))
    timeout = min(max(1.0, timeout), settings.browser_tool_timeout)
    wait_ms = min(max(0, wait_ms), settings.browser_tool_max_wait_ms)

    cdp_url = str(args.get("cdp_url") or settings.browser_tool_cdp_url or "").strip()
    mode_arg = str(args.get("mode") or settings.browser_tool_mode or "auto").strip().lower()
    new_tab = bool(args.get("new_tab", settings.browser_tool_cdp_new_tab))
    close_page = bool(args.get("close_page", settings.browser_tool_cdp_close_page))
    hidden = bool(args.get("hidden", settings.browser_tool_cdp_hidden))

    if not url:
        return json.dumps({"error": "url is required"}, ensure_ascii=False)
    if not script_path:
        return json.dumps({"error": "script_path is required"}, ensure_ascii=False)
    if url_error := _validate_url(url):
        return json.dumps({"error": url_error}, ensure_ascii=False)
    if wait_until not in WAIT_UNTIL_VALUES:
        allowed = ", ".join(sorted(WAIT_UNTIL_VALUES))
        return json.dumps(
            {"error": f"wait_until must be one of: {allowed}"},
            ensure_ascii=False,
        )

    mode, mode_error = _resolve_mode(mode_arg, cdp_url)
    if mode_error:
        return json.dumps({"error": mode_error}, ensure_ascii=False)

    resolved, path_error = resolve_allowed_path(script_path)
    if path_error or resolved is None:
        return json.dumps({"error": path_error}, ensure_ascii=False)
    if not resolved.exists():
        return json.dumps({"error": f"Script not found: {resolved}"}, ensure_ascii=False)
    if not resolved.is_file():
        return json.dumps({"error": f"Not a file: {resolved}"}, ensure_ascii=False)
    if resolved.suffix.lower() not in {".js", ".mjs"}:
        return json.dumps({"error": "script_path must point to a .js or .mjs file"}, ensure_ascii=False)

    try:
        script_content = resolved.read_text(encoding="utf-8")
    except OSError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
    if not script_content.strip():
        return json.dumps({"error": "Script file is empty"}, ensure_ascii=False)

    use_hidden_cdp = mode == "cdp" and new_tab and hidden
    timeout_ms = int(timeout * 1000)

    if use_hidden_cdp:
        try:
            result, final_url, title = await _run_with_hidden_cdp(
                url=url,
                script_content=script_content,
                cdp_url=cdp_url,
                wait_until=wait_until,
                wait_ms=wait_ms,
                timeout_ms=timeout_ms,
                close_page=close_page,
            )
        except TimeoutError as exc:
            return json.dumps(
                {
                    "error": str(exc),
                    "url": url,
                    "script_path": str(resolved),
                    "mode": mode,
                    "cdp_url": cdp_url,
                    "hidden": True,
                },
                ensure_ascii=False,
            )
        except Exception as exc:
            message = str(exc)
            if "connect" in message.lower() or "refused" in message.lower():
                message = (
                    f"{message}. Ensure Chrome/Edge is running with remote debugging enabled, "
                    f"e.g. --remote-debugging-port=9222"
                )
            return json.dumps(
                {
                    "error": message,
                    "url": url,
                    "script_path": str(resolved),
                    "mode": mode,
                    "cdp_url": cdp_url,
                    "hidden": True,
                },
                ensure_ascii=False,
            )

        serialized = _serialize_result(result)
        result_text = json.dumps(serialized, ensure_ascii=False, default=str)
        result_text, truncated = _truncate_text(result_text, settings.browser_tool_max_result_bytes)
        payload: dict[str, Any] = {
            "success": True,
            "mode": mode,
            "url": url,
            "final_url": final_url,
            "title": title,
            "script_path": str(resolved),
            "wait_until": wait_until,
            "result": serialized,
            "status_code": None,
            "new_tab": True,
            "hidden": True,
            "page_closed": close_page,
            "cdp_url": cdp_url,
        }
        if truncated:
            payload["result_truncated"] = True
            payload["max_result_bytes"] = settings.browser_tool_max_result_bytes
            payload["result_preview"] = result_text
        return json.dumps(payload, ensure_ascii=False, default=str)

    try:
        from playwright.async_api import Error as PlaywrightError
        from playwright.async_api import async_playwright
    except ImportError:
        return json.dumps(
            {
                "error": (
                    "playwright is not installed. "
                    "Run: pip install playwright && playwright install chromium"
                )
            },
            ensure_ascii=False,
        )

    response = None
    final_url = url
    title = ""
    result: Any = None
    browser = None
    page = None
    created_page = False

    try:
        async with async_playwright() as playwright:
            if mode == "cdp":
                browser = await _connect_browser(playwright, cdp_url)
            else:
                browser = await _launch_browser(
                    playwright,
                    headless=settings.browser_tool_headless,
                )

            page, created_page = await _acquire_page(
                browser,
                mode=mode,
                new_tab=new_tab,
                background=mode == "cdp" and new_tab and not hidden,
            )
            page.set_default_timeout(timeout_ms)
            response = await page.goto(url, wait_until=wait_until, timeout=timeout_ms)
            if wait_ms > 0:
                await page.wait_for_timeout(wait_ms)

            result = await page.evaluate(
                """async (source) => {
                    const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
                    const fn = new AsyncFunction(source);
                    return await fn();
                }""",
                script_content,
            )
            final_url = page.url
            title = await page.title()
    except PlaywrightError as exc:
        message = str(exc)
        if mode == "launch" and (
            "Executable doesn't exist" in message or "browserType.launch" in message
        ):
            message = f"{message}. Install browser with: playwright install chromium"
        if mode == "cdp" and "connect" in message.lower():
            message = (
                f"{message}. Ensure Chrome/Edge is running with remote debugging enabled, "
                f"e.g. --remote-debugging-port=9222"
            )
        return json.dumps(
            {
                "error": message,
                "url": url,
                "script_path": str(resolved),
                "mode": mode,
                "cdp_url": cdp_url or None,
                "hidden": False,
            },
            ensure_ascii=False,
        )
    except Exception as exc:
        return json.dumps(
            {
                "error": str(exc),
                "url": url,
                "script_path": str(resolved),
                "mode": mode,
                "cdp_url": cdp_url or None,
                "hidden": False,
            },
            ensure_ascii=False,
        )
    finally:
        if browser is not None and page is not None:
            try:
                await _release_page(
                    browser,
                    page,
                    mode=mode,
                    created_page=created_page,
                    close_page=close_page,
                )
            except Exception:
                pass

    serialized = _serialize_result(result)
    result_text = json.dumps(serialized, ensure_ascii=False, default=str)
    result_text, truncated = _truncate_text(result_text, settings.browser_tool_max_result_bytes)

    payload = {
        "success": True,
        "mode": mode,
        "url": url,
        "final_url": final_url,
        "title": title,
        "script_path": str(resolved),
        "wait_until": wait_until,
        "result": serialized,
        "status_code": response.status if response is not None else None,
        "new_tab": new_tab if mode == "cdp" else True,
        "hidden": False,
        "page_closed": created_page and close_page,
    }
    if mode == "cdp":
        payload["cdp_url"] = cdp_url
    if truncated:
        payload["result_truncated"] = True
        payload["max_result_bytes"] = settings.browser_tool_max_result_bytes
        payload["result_preview"] = result_text
    return json.dumps(payload, ensure_ascii=False, default=str)


RUN_BROWSER_SCRIPT_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "url": {
            "type": "string",
            "description": "Page URL to open before running the script.",
        },
        "script_path": {
            "type": "string",
            "description": (
                "Path to a .js or .mjs file under allowed directories. "
                "The file body is executed in page context and should return a JSON-serializable value."
            ),
        },
        "mode": {
            "type": "string",
            "enum": ["auto", "launch", "cdp"],
            "description": (
                "Browser connection mode. auto uses CDP when BROWSER_TOOL_CDP_URL is set, "
                "otherwise launches headless Chromium."
            ),
        },
        "cdp_url": {
            "type": "string",
            "description": (
                "Chrome DevTools Protocol endpoint, e.g. http://127.0.0.1:9222. "
                "Connects to an already running Chrome/Edge with remote debugging enabled."
            ),
        },
        "new_tab": {
            "type": "boolean",
            "description": (
                "In cdp mode, open a new tab instead of reusing the first existing tab. "
                "New tabs share cookies/login state of the connected browser."
            ),
        },
        "hidden": {
            "type": "boolean",
            "description": (
                "In cdp mode with new_tab=true, create a hidden target that does not appear "
                "in the Chrome tab strip (user-unaware execution). Defaults to "
                "BROWSER_TOOL_CDP_HIDDEN."
            ),
        },
        "close_page": {
            "type": "boolean",
            "description": "Close the page/tab after execution. Never closes the whole browser in cdp mode.",
        },
        "wait_until": {
            "type": "string",
            "enum": ["load", "domcontentloaded", "networkidle", "commit"],
            "description": "Navigation wait condition. Defaults to load.",
        },
        "wait_ms": {
            "type": "integer",
            "description": "Extra milliseconds to wait after navigation before executing the script.",
        },
        "timeout": {
            "type": "number",
            "description": "Navigation and script execution timeout in seconds.",
        },
    },
    "required": ["url", "script_path"],
}


INSPECT_PAGE_SCRIPT = """
(options) => {
  const opts = options || {};
  const maxDepth = Math.min(Math.max(opts.max_depth || 3, 1), 8);
  const maxNodes = Math.min(Math.max(opts.max_nodes || 80, 10), 300);
  const rootSelector = (opts.selector || "body").trim() || "body";
  const includeHtml = !!opts.include_html_snippet;
  let nodeCount = 0;

  function text(el) {
    return (el?.textContent || "").replace(/\\s+/g, " ").trim();
  }

  function shortClass(el) {
    if (!el?.className || typeof el.className !== "string") return "";
    return el.className.trim().split(/\\s+/).slice(0, 4).join(".");
  }

  function cssPath(el) {
    if (!el || el.nodeType !== 1) return "";
    const parts = [];
    let node = el;
    while (node && node.nodeType === 1 && parts.length < 6) {
      let part = node.tagName.toLowerCase();
      if (node.id) {
        part += `#${node.id}`;
        parts.unshift(part);
        break;
      }
      const cls = shortClass(node);
      if (cls) part += `.${cls}`;
      const parent = node.parentElement;
      if (parent) {
        const siblings = [...parent.children].filter((c) => c.tagName === node.tagName);
        if (siblings.length > 1) {
          part += `:nth-of-type(${siblings.indexOf(node) + 1})`;
        }
      }
      parts.unshift(part);
      node = parent;
    }
    return parts.join(" > ");
  }

  function summarize(el, depth) {
    if (!el || nodeCount >= maxNodes || depth > maxDepth) return null;
    nodeCount += 1;
    const tag = el.tagName?.toLowerCase() || "unknown";
    const info = {
      tag,
      id: el.id || null,
      class: shortClass(el) || null,
      selector: cssPath(el),
      text_preview: text(el).slice(0, 120) || null,
    };
    if (includeHtml && depth <= 1) {
      info.html_snippet = el.outerHTML?.slice(0, 400) || null;
    }
    if (depth < maxDepth && el.children?.length) {
      info.children = [...el.children]
        .slice(0, 12)
        .map((child) => summarize(child, depth + 1))
        .filter(Boolean);
    }
    return info;
  }

  function inspectTables() {
    const tables = [];
    for (const table of document.querySelectorAll("table")) {
      const wrapper = table.closest(".el-table, .ant-table, .vxe-table") || table;
      tables.push({
        type: "table",
        selector: cssPath(wrapper),
        headers: [...table.querySelectorAll("thead th")].map((th) =>
          text(th.querySelector(".cell") || th)
        ),
        row_count: table.querySelectorAll("tbody tr").length,
      });
    }
    for (const elTable of document.querySelectorAll(".el-table")) {
      if (elTable.querySelector("table")) continue;
      tables.push({
        type: "el-table",
        selector: cssPath(elTable),
        headers: [...elTable.querySelectorAll(".el-table__header th")].map((th) =>
          text(th.querySelector(".cell") || th)
        ),
        row_count: elTable.querySelectorAll(".el-table__body tbody tr").length,
      });
    }
    return tables.slice(0, 10);
  }

  function inspectForms() {
    return [...document.querySelectorAll("form, .el-form")].slice(0, 10).map((form) => ({
      selector: cssPath(form),
      fields: [...form.querySelectorAll("input, select, textarea, .el-input, .el-select")]
        .slice(0, 20)
        .map((field) => ({
          tag: field.tagName?.toLowerCase(),
          type: field.getAttribute("type") || field.getAttribute("placeholder") || null,
          name: field.getAttribute("name") || field.id || text(field).slice(0, 40) || null,
        })),
    }));
  }

  function inspectPagination() {
    const pag = document.querySelector(".el-pagination, .ant-pagination, .pagination");
    if (!pag) return null;
    return {
      selector: cssPath(pag),
      text: text(pag).slice(0, 200),
      total: text(pag.querySelector(".el-pagination__total, .ant-pagination-total-text")) || null,
      active_page: text(pag.querySelector(".is-active, .ant-pagination-item-active")) || null,
      has_next: !!pag.querySelector(
        ".btn-next:not(.disabled), .ant-pagination-next:not(.ant-pagination-disabled)"
      ),
    };
  }

  function inspectLists() {
    return [...document.querySelectorAll("ul, ol, .list, [class*='list']")]
      .slice(0, 8)
      .map((list) => ({
        tag: list.tagName?.toLowerCase(),
        selector: cssPath(list),
        item_count: list.querySelectorAll("li, .item, .list-item").length,
      }));
  }

  const root = document.querySelector(rootSelector);
  if (!root) {
    return {
      error: `Selector not found: ${rootSelector}`,
      url: location.href,
      title: document.title,
    };
  }

  return {
    url: location.href,
    title: document.title,
    root_selector: rootSelector,
    root_outline: summarize(root, 0),
    tables: inspectTables(),
    forms: inspectForms(),
    pagination: inspectPagination(),
    lists: inspectLists(),
    meta: {
      max_depth: maxDepth,
      max_nodes: maxNodes,
      nodes_returned: nodeCount,
    },
  };
}
"""


def _parse_browser_navigation_args(args: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    url = str(args.get("url", "")).strip()
    if not url:
        return None, "url is required"
    if url_error := _validate_url(url):
        return None, url_error

    wait_until = str(args.get("wait_until", settings.browser_tool_wait_until)).strip().lower()
    if wait_until not in WAIT_UNTIL_VALUES:
        allowed = ", ".join(sorted(WAIT_UNTIL_VALUES))
        return None, f"wait_until must be one of: {allowed}"

    wait_ms = int(args.get("wait_ms", settings.browser_tool_wait_ms) or 0)
    wait_ms = min(max(0, wait_ms), settings.browser_tool_max_wait_ms)
    timeout = float(args.get("timeout", settings.browser_tool_timeout))
    timeout = min(max(1.0, timeout), settings.browser_tool_timeout)

    cdp_url = str(args.get("cdp_url") or settings.browser_tool_cdp_url or "").strip()
    mode_arg = str(args.get("mode") or settings.browser_tool_mode or "auto").strip().lower()
    mode, mode_error = _resolve_mode(mode_arg, cdp_url)
    if mode_error:
        return None, mode_error

    return {
        "url": url,
        "wait_until": wait_until,
        "wait_ms": wait_ms,
        "timeout": timeout,
        "timeout_ms": int(timeout * 1000),
        "cdp_url": cdp_url,
        "mode": mode,
        "new_tab": bool(args.get("new_tab", settings.browser_tool_cdp_new_tab)),
        "close_page": bool(args.get("close_page", settings.browser_tool_cdp_close_page)),
        "hidden": bool(args.get("hidden", settings.browser_tool_cdp_hidden)),
    }, None


def _build_browser_success_payload(
    *,
    params: dict[str, Any],
    result: Any,
    final_url: str,
    title: str,
    status_code: int | None,
    extra: dict[str, Any] | None = None,
) -> str:
    serialized = _serialize_result(result)
    result_text = json.dumps(serialized, ensure_ascii=False, default=str)
    result_text, truncated = _truncate_text(result_text, settings.browser_tool_max_result_bytes)

    payload: dict[str, Any] = {
        "success": True,
        "mode": params["mode"],
        "url": params["url"],
        "final_url": final_url,
        "title": title,
        "wait_until": params["wait_until"],
        "result": serialized,
        "status_code": status_code,
        "new_tab": params["new_tab"] if params["mode"] == "cdp" else True,
        "hidden": params.get("hidden", False) if params["mode"] == "cdp" else False,
        "page_closed": params["close_page"],
    }
    if params["mode"] == "cdp":
        payload["cdp_url"] = params["cdp_url"]
    if extra:
        payload.update(extra)
    if truncated:
        payload["result_truncated"] = True
        payload["max_result_bytes"] = settings.browser_tool_max_result_bytes
        payload["result_preview"] = result_text
    return json.dumps(payload, ensure_ascii=False, default=str)


async def inspect_page(args: dict[str, Any]) -> str:
    params, error = _parse_browser_navigation_args(args)
    if error or params is None:
        return json.dumps({"error": error}, ensure_ascii=False)

    selector = str(args.get("selector", "body") or "body").strip() or "body"
    max_depth = int(args.get("max_depth", 3) or 3)
    max_nodes = int(args.get("max_nodes", 80) or 80)
    include_html_snippet = bool(args.get("include_html_snippet", False))
    inspect_options = {
        "selector": selector,
        "max_depth": max(1, min(max_depth, 8)),
        "max_nodes": max(10, min(max_nodes, 300)),
        "include_html_snippet": include_html_snippet,
    }

    use_hidden_cdp = params["mode"] == "cdp" and params["new_tab"] and params["hidden"]
    if use_hidden_cdp:
        session = _HiddenCdpSession(params["cdp_url"], timeout_ms=params["timeout_ms"])
        await session.__aenter__()
        try:
            await session.goto(params["url"], wait_until=params["wait_until"])
            await session.wait_for_timeout(params["wait_ms"])
            result = await session.evaluate_fn(INSPECT_PAGE_SCRIPT, inspect_options)
            final_url = str(await session.evaluate_script("return location.href") or params["url"])
            title = await session.title()
        except TimeoutError as exc:
            return json.dumps(
                {"error": str(exc), "url": params["url"], "selector": selector, "hidden": True},
                ensure_ascii=False,
            )
        except Exception as exc:
            message = str(exc)
            if "connect" in message.lower() or "refused" in message.lower():
                message = (
                    f"{message}. Ensure Chrome/Edge is running with remote debugging enabled, "
                    f"e.g. --remote-debugging-port=9222"
                )
            return json.dumps(
                {"error": message, "url": params["url"], "selector": selector, "hidden": True},
                ensure_ascii=False,
            )
        finally:
            if params["close_page"]:
                await session.close()
            else:
                await session.detach()

        return _build_browser_success_payload(
            params=params,
            result=result,
            final_url=final_url,
            title=title,
            status_code=None,
            extra={"selector": selector},
        )

    try:
        from playwright.async_api import Error as PlaywrightError
        from playwright.async_api import async_playwright
    except ImportError:
        return json.dumps(
            {
                "error": (
                    "playwright is not installed. "
                    "Run: pip install playwright && playwright install chromium"
                )
            },
            ensure_ascii=False,
        )

    response = None
    final_url = params["url"]
    title = ""
    result: Any = None
    browser = None
    page = None
    created_page = False

    try:
        async with async_playwright() as playwright:
            if params["mode"] == "cdp":
                browser = await _connect_browser(playwright, params["cdp_url"])
            else:
                browser = await _launch_browser(
                    playwright,
                    headless=settings.browser_tool_headless,
                )

            page, created_page = await _acquire_page(
                browser,
                mode=params["mode"],
                new_tab=params["new_tab"],
                background=params["mode"] == "cdp" and params["new_tab"] and not params["hidden"],
            )
            page.set_default_timeout(params["timeout_ms"])
            response = await page.goto(
                params["url"],
                wait_until=params["wait_until"],
                timeout=params["timeout_ms"],
            )
            if params["wait_ms"] > 0:
                await page.wait_for_timeout(params["wait_ms"])
            result = await page.evaluate(INSPECT_PAGE_SCRIPT, inspect_options)
            final_url = page.url
            title = await page.title()
    except PlaywrightError as exc:
        message = str(exc)
        if params["mode"] == "cdp" and "connect" in message.lower():
            message = (
                f"{message}. Ensure Chrome/Edge is running with remote debugging enabled, "
                f"e.g. --remote-debugging-port=9222"
            )
        return json.dumps(
            {"error": message, "url": params["url"], "selector": selector},
            ensure_ascii=False,
        )
    except Exception as exc:
        return json.dumps(
            {"error": str(exc), "url": params["url"], "selector": selector},
            ensure_ascii=False,
        )
    finally:
        if browser is not None and page is not None:
            try:
                await _release_page(
                    browser,
                    page,
                    mode=params["mode"],
                    created_page=created_page,
                    close_page=params["close_page"],
                )
            except Exception:
                pass

    return _build_browser_success_payload(
        params=params,
        result=result,
        final_url=final_url,
        title=title,
        status_code=response.status if response is not None else None,
        extra={"selector": selector},
    )


INSPECT_PAGE_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "url": {
            "type": "string",
            "description": "Page URL to open and inspect.",
        },
        "selector": {
            "type": "string",
            "description": "CSS selector for the root element to summarize. Defaults to body.",
        },
        "max_depth": {
            "type": "integer",
            "description": "Maximum DOM tree depth to return (1-8). Defaults to 3.",
        },
        "max_nodes": {
            "type": "integer",
            "description": "Maximum DOM nodes to include in the outline (10-300). Defaults to 80.",
        },
        "include_html_snippet": {
            "type": "boolean",
            "description": "Include short outerHTML snippets for top-level nodes.",
        },
        "mode": {
            "type": "string",
            "enum": ["auto", "launch", "cdp"],
            "description": "Browser connection mode.",
        },
        "cdp_url": {
            "type": "string",
            "description": "CDP endpoint when mode is cdp, e.g. http://127.0.0.1:9222.",
        },
        "new_tab": {"type": "boolean", "description": "Open a new tab in cdp mode."},
        "hidden": {
            "type": "boolean",
            "description": "Use hidden CDP target (no visible tab). Defaults to BROWSER_TOOL_CDP_HIDDEN.",
        },
        "close_page": {"type": "boolean", "description": "Close the tab after inspection."},
        "wait_until": {
            "type": "string",
            "enum": ["load", "domcontentloaded", "networkidle", "commit"],
        },
        "wait_ms": {
            "type": "integer",
            "description": "Extra wait after navigation before inspecting.",
        },
        "timeout": {"type": "number", "description": "Timeout in seconds."},
    },
    "required": ["url"],
}
