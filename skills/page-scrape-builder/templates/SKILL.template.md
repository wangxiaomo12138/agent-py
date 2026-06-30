---
name: {{SKILL_NAME}}
description: {{SKILL_DESCRIPTION}}
---

# {{SKILL_TITLE}}

> 本 Skill 位于 `skills/{{SKILL_NAME}}/` 目录，含 `SKILL.md` 与 `extract.js` 两个文件。

从 **{{PAGE_TITLE}}** 抓取数据。

目标 URL：`{{TARGET_URL}}`

## When to Use

- 用户要从该页面获取 {{DATA_SCOPE_SUMMARY}}
- 目标 URL 为 `{{TARGET_URL}}`

## Prerequisites

1. Chrome 调试模式已启动：`./scripts/start-chrome-debug.sh 9222`
2. 已在调试 Chrome 中登录目标站点（如需登录）
3. `.env` 已配置 CDP 与 `HTTP_TOOL_ALLOWED_HOSTS` 包含目标主机
4. `BROWSER_TOOL_CDP_HIDDEN=true`（默认，无感知取数）

## Standard Workflow

### Step 1 — 调用 `run_browser_script`

| 参数 | 值 |
|------|-----|
| `url` | `{{TARGET_URL}}` |
| `script_path` | `skills/{{SKILL_NAME}}/extract.js` |
| `mode` | `cdp` |
| `wait_until` | `{{WAIT_UNTIL}}` |
| `wait_ms` | {{WAIT_MS}} |
| `timeout` | {{TIMEOUT}} |

### Step 2 — 校验返回

- 成功时检查 `result.count` / `result.rows` / `result.items`
- 若 `error`：检查 CDP、登录态、选择器是否仍匹配页面

### Step 3 — 向用户呈现

- 用 Markdown 表格或列表展示
- 数据量大时先汇总再展示前 20 条

## 脚本说明

```
skills/{{SKILL_NAME}}/
├── SKILL.md
└── extract.js
```

数据范围：{{DATA_SCOPE_DETAIL}}

分页：{{PAGINATION_NOTE}}

## 禁止事项

- 不要用 `http_request` 直接抓 SPA 页面
- 不要猜测数据，必须以 `run_browser_script` 返回为准
