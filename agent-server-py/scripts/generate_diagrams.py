#!/usr/bin/env python3
"""Generate presentation-ready SVG architecture diagrams."""

from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "docs" / "images"

# Palette
C_BG = "#F8FAFC"
C_TITLE = "#0F172A"
C_SUB = "#475569"
C_BLUE = "#2563EB"
C_BLUE_LIGHT = "#DBEAFE"
C_GREEN = "#059669"
C_GREEN_LIGHT = "#D1FAE5"
C_AMBER = "#D97706"
C_AMBER_LIGHT = "#FEF3C7"
C_PURPLE = "#7C3AED"
C_PURPLE_LIGHT = "#EDE9FE"
C_BORDER = "#CBD5E1"
C_WHITE = "#FFFFFF"


def svg_header(w: int, h: int, title: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <marker id="arrow" markerWidth="10" markerHeight="8" refX="9" refY="4" orient="auto">
      <polygon points="0 0, 10 4, 0 8" fill="{C_SUB}"/>
    </marker>
    <filter id="shadow" x="-2%" y="-2%" width="104%" height="108%">
      <feDropShadow dx="0" dy="2" stdDeviation="4" flood-color="#0F172A" flood-opacity="0.08"/>
    </filter>
  </defs>
  <rect width="100%" height="100%" fill="{C_BG}"/>
  <text x="{w/2}" y="48" text-anchor="middle" font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif"
        font-size="28" font-weight="700" fill="{C_TITLE}">{title}</text>
"""


def box(x: float, y: float, w: float, h: float, label: str, *, fill: str, stroke: str, sub: str = "", fs: int = 16) -> str:
    lines = label.split("\n")
    sub_y = y + h / 2 + (len(lines) - 1) * 9 + (12 if sub else 0)
    text = ""
    start_y = y + h / 2 - (len(lines) - 1) * 11 - (8 if sub else 0)
    for i, line in enumerate(lines):
        text += (
            f'<text x="{x + w/2}" y="{start_y + i*22}" text-anchor="middle" '
            f'font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif" '
            f'font-size="{fs}" font-weight="600" fill="{C_TITLE}">{line}</text>\n'
        )
    if sub:
        text += (
            f'<text x="{x + w/2}" y="{sub_y}" text-anchor="middle" '
            f'font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif" '
            f'font-size="13" fill="{C_SUB}">{sub}</text>\n'
        )
    return f"""
  <g filter="url(#shadow)">
    <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>
    {text}
  </g>"""


def group_box(x: float, y: float, w: float, h: float, title: str, stroke: str) -> str:
    return f"""
  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="none" stroke="{stroke}" stroke-width="2" stroke-dasharray="6 4"/>
  <text x="{x + 16}" y="{y + 28}" font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif"
        font-size="14" font-weight="700" fill="{stroke}">{title}</text>"""


def arrow(x1: float, y1: float, x2: float, y2: float) -> str:
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{C_SUB}" stroke-width="2" marker-end="url(#arrow)"/>'


def anchor(x: float, y: float, w: float, h: float, side: str) -> tuple[float, float]:
    """Anchor point on a box edge (x, y = top-left)."""
    match side:
        case "top":
            return x + w / 2, y
        case "bottom":
            return x + w / 2, y + h
        case "left":
            return x, y + h / 2
        case "right":
            return x + w, y + h / 2
        case _:
            raise ValueError(f"unknown anchor side: {side}")


def arrow_route(*points: tuple[float, float]) -> str:
    """Orthogonal polyline arrow; marker follows the last segment."""
    pts = " ".join(f"{px},{py}" for px, py in points)
    return (
        f'<polyline points="{pts}" fill="none" stroke="{C_SUB}" stroke-width="2" '
        f'stroke-linejoin="round" marker-end="url(#arrow)"/>'
    )


def architecture_overview() -> str:
    w, h = 1600, 960
    s = svg_header(w, h, "Agent Demo 总体架构")
    s += f'<text x="{w/2}" y="78" text-anchor="middle" font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif" font-size="15" fill="{C_SUB}">OpenAI 兼容 Agent 服务 · 工具调用 · Skill · MCP</text>\n'

    # Column-aligned layout: upstream / service / downstream share vertical lanes
    ay, ah = 150, 70
    r1y, r1h = 305, 60
    r2y, r2h = 395, 60
    r3y, r3h = 485, 55
    by, bh = 655, 70
    b2y = 750

    web = (100, ay, 200, ah)
    openai = (330, ay, 260, ah)
    mcp_acc = (600, ay, 220, ah)
    admin = (900, ay, 260, ah)

    api = (100, r1y, 200, r1h)
    auth = (330, r1y, 140, r1h)
    agent = (500, r1y, 220, r1h)
    model = (860, r1y, 180, r1h)
    toolreg = (1070, r1y, 200, r1h)
    skill = (1300, r1y, 180, r1h)

    mcp_mgr = (100, r2y, 200, r2h)
    mcp_srv = (600, r2y, 220, r2h)
    infra = (500, r3y, 220, r3h)

    mcp_remote = (600, by, 220, bh)
    builtin = (1070, by, 200, bh)
    skill_tools = (1307, by, 166, bh)
    llm = (830, b2y, 240, bh)
    files = (1180, b2y, 160, bh)
    http = (1370, b2y, 130, bh)

    bus_access = 285
    bus_cross = 570

    s += '<g id="arrows">\n'
    # Access → service (column-aligned vertical drops)
    s += arrow_route(anchor(*web, "bottom"), anchor(*api, "top"))
    s += arrow_route(
        anchor(*openai, "bottom"),
        (anchor(*openai, "bottom")[0], bus_access),
        (anchor(*auth, "top")[0], bus_access),
        anchor(*auth, "top"),
    )
    mcp_acc_b = anchor(*mcp_acc, "bottom")
    mcp_srv_t = anchor(*mcp_srv, "top")
    s += arrow_route(
        mcp_acc_b,
        (mcp_acc_b[0], bus_access),
        (320, bus_access),
        (320, mcp_srv_t[1]),
        mcp_srv_t,
    )
    # Core pipeline (horizontal gaps between row-1 boxes)
    s += arrow(*anchor(*agent, "right"), *anchor(*model, "left"))
    s += arrow(*anchor(*model, "right"), *anchor(*toolreg, "left"))
    s += arrow(*anchor(*toolreg, "right"), *anchor(*skill, "left"))
    # Service → tools / external (vertical lanes, no crossing middle infra)
    s += arrow_route(anchor(*model, "bottom"), anchor(*llm, "top"))
    s += arrow_route(anchor(*toolreg, "bottom"), anchor(*builtin, "top"))
    s += arrow_route(anchor(*skill, "bottom"), anchor(*skill_tools, "top"))
    # MCP Mgr → MCP remote (left margin corridor, strictly orthogonal)
    mcp_mgr_b = anchor(*mcp_mgr, "bottom")
    mcp_remote_t = anchor(*mcp_remote, "top")
    s += arrow_route(
        mcp_mgr_b,
        (mcp_mgr_b[0], bus_cross),
        (72, bus_cross),
        (72, mcp_remote_t[1] - 10),
        (mcp_remote_t[0], mcp_remote_t[1] - 10),
        mcp_remote_t,
    )
    s += "</g>\n"

    s += group_box(60, 110, 1480, 130, "接入层", C_BLUE)
    s += box(*web[:4], "Web UI", fill=C_BLUE_LIGHT, stroke=C_BLUE, sub="/ui · SSE 流式")
    s += box(*openai[:4], "OpenAI 兼容客户端", fill=C_BLUE_LIGHT, stroke=C_BLUE, sub="SDK / Cursor / curl")
    s += box(*mcp_acc[:4], "MCP Client", fill=C_BLUE_LIGHT, stroke=C_BLUE, sub="外部 MCP 调用方")
    s += box(*admin[:4], "管理 / 运维", fill=C_BLUE_LIGHT, stroke=C_BLUE, sub="server.sh · 日志")

    s += group_box(60, 270, 1480, 300, "Agent Demo 服务层 (FastAPI)", C_GREEN)
    s += box(*api[:4], "API Routes", fill=C_GREEN_LIGHT, stroke=C_GREEN, sub="REST + SSE")
    s += box(*auth[:4], "鉴权", fill=C_GREEN_LIGHT, stroke=C_GREEN, sub="可选 API_KEY")
    s += box(*agent[:4], "AgentRunner", fill=C_WHITE, stroke=C_GREEN, sub="多轮工具循环", fs=17)
    s += box(*model[:4], "ModelClient", fill=C_GREEN_LIGHT, stroke=C_GREEN, sub="AsyncOpenAI")
    s += box(*toolreg[:4], "ToolRegistry", fill=C_GREEN_LIGHT, stroke=C_GREEN, sub="统一工具注册")
    s += box(*skill[:4], "SkillLoader", fill=C_GREEN_LIGHT, stroke=C_GREEN, sub="skills/*.md")
    s += box(*mcp_mgr[:4], "MCP Client Mgr", fill=C_GREEN_LIGHT, stroke=C_GREEN, sub="stdio / HTTP")
    s += box(*mcp_srv[:4], "MCP Server", fill=C_GREEN_LIGHT, stroke=C_GREEN, sub="/mcp 对外暴露")
    s += box(
        *infra[:4],
        "Model Logging\nAppState · WebUI",
        fill=C_WHITE,
        stroke=C_BORDER,
        sub="配置驱动 · 生命周期",
        fs=15,
    )

    s += group_box(60, 600, 1430, 125, "工具与扩展能力", C_AMBER)
    s += box(*mcp_remote[:4], "MCP 远程工具", fill=C_AMBER_LIGHT, stroke=C_AMBER, sub="动态挂载")
    s += box(*builtin[:4], "Builtin Tools", fill=C_AMBER_LIGHT, stroke=C_AMBER, sub="文件·HTTP·Python")
    s += box(*skill_tools[:4], "Skill Tools", fill=C_AMBER_LIGHT, stroke=C_AMBER, sub="list/read skill")

    s += group_box(60, 735, 1480, 110, "外部依赖", C_PURPLE)
    s += box(*llm[:4], "上游 LLM 服务", fill=C_PURPLE_LIGHT, stroke=C_PURPLE, sub="OpenAI / Ollama / vLLM")
    s += box(*files[:4], "本地文件", fill=C_PURPLE_LIGHT, stroke=C_PURPLE, sub="FILE_TOOL_DIRS")
    s += box(*http[:4], "HTTP 目标", fill=C_PURPLE_LIGHT, stroke=C_PURPLE, sub="白名单主机")

    s += f'<text x="{w/2}" y="{h - 24}" text-anchor="middle" font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif" font-size="12" fill="{C_SUB}">agent-demo · 架构总览 · 适用于技术汇报 / 方案评审</text>\n'
    s += "</svg>"
    return s


def agent_flow() -> str:
    w, h = 1600, 900
    s = svg_header(w, h, "Agent 工具调用流程")
    s += f'<text x="{w/2}" y="78" text-anchor="middle" font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif" font-size="15" fill="{C_SUB}">多轮 ReAct 式循环 · 标准 OpenAI tool_calls</text>\n'

    steps = [
        (80, 140, "1", "用户请求", "POST /v1/chat/completions", C_BLUE, C_BLUE_LIGHT),
        (80, 260, "2", "注入 Skill", "system prompt 构建", C_BLUE, C_BLUE_LIGHT),
        (80, 380, "3", "调用上游模型", "携带 tools schema", C_GREEN, C_GREEN_LIGHT),
        (80, 500, "4", "解析响应", "content / tool_calls", C_GREEN, C_GREEN_LIGHT),
        (80, 620, "5", "执行工具", "ToolRegistry.execute", C_AMBER, C_AMBER_LIGHT),
        (80, 740, "6", "回传结果", "role: tool 消息", C_AMBER, C_AMBER_LIGHT),
    ]
    for x, y, num, title, sub, stroke, fill in steps:
        s += f'<circle cx="{x + 30}" cy="{y + 35}" r="22" fill="{stroke}"/>'
        s += f'<text x="{x + 30}" y="{y + 42}" text-anchor="middle" font-family="Arial" font-size="16" font-weight="700" fill="white">{num}</text>'
        s += box(x + 70, y, 320, 70, title, fill=fill, stroke=stroke, sub=sub)

    # Decision diamond area
    s += group_box(520, 480, 520, 200, "分支判断", C_PURPLE)
    s += box(560, 530, 200, 70, "有 tool_calls ?", fill=C_PURPLE_LIGHT, stroke=C_PURPLE, sub="finish_reason / delta")
    s += box(800, 520, 200, 55, "是 → 执行工具", fill=C_AMBER_LIGHT, stroke=C_AMBER, fs=15)
    s += box(800, 590, 200, 55, "否 → 返回最终回复", fill=C_GREEN_LIGHT, stroke=C_GREEN, fs=15)

    # Right side outputs
    s += box(1120, 520, 380, 70, "SSE 流式输出", fill=C_BLUE_LIGHT, stroke=C_BLUE, sub="thinking · content · tool_call 事件")
    s += box(1120, 630, 380, 70, "JSON 同步输出", fill=C_BLUE_LIGHT, stroke=C_BLUE, sub="message + tool_calls_made")

    # Loop back
    s += group_box(520, 720, 980, 120, "工具循环 (最多 MAX_TOOL_ROUNDS 轮)", C_GREEN)
    s += box(560, 760, 420, 60, "工具结果追加到 messages → 回到步骤 3 继续推理", fill=C_WHITE, stroke=C_GREEN, fs=15)

    # Arrows vertical
    for y in (210, 330, 450, 570):
        s += arrow(250, y, 250, y + 50)
    s += arrow(250, 690, 250, 740)
    s += arrow(390, 535, 560, 565)
    s += arrow(760, 575, 800, 547)
    s += arrow(760, 605, 800, 617)
    s += arrow(1000, 617, 1120, 655)
    s += arrow(1000, 547, 1120, 555)
    s += arrow(900, 645, 900, 720)
    s += arrow(560, 790, 390, 415)

    s += f'<text x="{w/2}" y="{h - 24}" text-anchor="middle" font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif" font-size="12" fill="{C_SUB}">agent-demo · 请求时序 · 适用于技术汇报 / 方案评审</text>\n'
    s += "</svg>"
    return s


def tech_layers() -> str:
    w, h = 1600, 780
    s = svg_header(w, h, "技术路线分层")
    s += f'<text x="{w/2}" y="78" text-anchor="middle" font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif" font-size="15" fill="{C_SUB}">自顶向下：协议 → 运行时 → Agent → 扩展 → 基础设施</text>\n'

    layers = [
        ("L1 协议层", "OpenAI Chat API · MCP · SSE Agent Events", C_BLUE, C_BLUE_LIGHT, 120),
        ("L2 运行时层", "FastAPI · Uvicorn · Pydantic Settings · AppState", C_GREEN, C_GREEN_LIGHT, 250),
        ("L3 Agent 层", "AgentRunner · 工具循环 · model_logging", "#0891B2", "#CFFAFE", 380),
        ("L4 扩展层", "ToolRegistry · Skills · MCP Client/Server", C_AMBER, C_AMBER_LIGHT, 510),
        ("L5 基础设施", "OpenAI SDK · httpx · 文件/文档/Py 执行", C_PURPLE, C_PURPLE_LIGHT, 640),
    ]
    for title, desc, stroke, fill, y in layers:
        s += box(120, y, 1360, 90, title, fill=fill, stroke=stroke, sub=desc, fs=20)
        if y < 640:
            s += arrow(800, y + 90, 800, y + 118)

    # Side tech stack
    s += group_box(1240, 120, 300, 480, "核心技术栈", C_SUB)
    items = ["Python 3.12", "FastAPI", "OpenAI SDK", "MCP SDK", "marked + DOMPurify", "openpyxl / pypdf"]
    for i, item in enumerate(items):
        s += f'<text x="1260" y="{170 + i*38}" font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif" font-size="14" fill="{C_TITLE}">• {item}</text>'

    s += f'<text x="{w/2}" y="{h - 24}" text-anchor="middle" font-family="PingFang SC, Microsoft YaHei, Arial, sans-serif" font-size="12" fill="{C_SUB}">agent-demo · 技术路线 · 适用于技术汇报 / 方案评审</text>\n'
    s += "</svg>"
    return s


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "01-architecture-overview.svg": architecture_overview(),
        "02-agent-flow.svg": agent_flow(),
        "03-tech-layers.svg": tech_layers(),
    }
    for name, content in files.items():
        path = OUT / name
        path.write_text(content, encoding="utf-8")
        print(f"Wrote {path}")


if __name__ == "__main__":
    main()
