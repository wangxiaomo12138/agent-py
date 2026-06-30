---
name: page-scrape-builder
description: 引导用户从零创建页面取数 Skill（确认 URL → inspect_page → 选范围 → 生成脚本 → 测试 → 保存）
---

# 页面取数 Skill 构建向导

交互式引导用户创建**可复用的页面取数 Skill**：分析 DOM → 确认数据范围 → 生成注入 JS → 测试 → 写入 `skills/` 目录。

## When to Use

在以下场景**必须先 `read_skill` 加载本技能**：

- 用户说「帮我做一个取数 skill / 抓取某页面数据 / 创建页面爬虫技能」
- 用户想为某个业务页面建立可重复执行的取数流程
- 已有 URL 但还没有对应的 `skills/*/SKILL.md` + `extract.js`

**不要**在用户只是临时查一次数据时使用本技能；那种情况直接 `run_browser_script` 即可。

## Prerequisites

执行前确认：

1. 用户能提供或可推断**取数页面 URL**（完整地址，含路径）
2. 若页面需登录：Chrome 调试模式已启动且已登录
   ```bash
   ./scripts/start-chrome-debug.sh 9222
   ```
3. `.env` 中 `HTTP_TOOL_ALLOWED_HOSTS` 包含目标主机
4. `skills/` 在 `FILE_TOOL_ALLOWED_DIRS` 内

## 交互原则（必须遵守）

1. **逐步确认，不可跳步**：每一步需用户明确确认后再进入下一步
2. **不臆造 DOM**：选择器必须来自 `inspect_page` 返回结果
3. **先测试后保存**：未通过测试不得创建最终 Skill
4. **命名规范**：新 Skill 目录名用 kebab-case，如 `crm-order-list`
5. **目录结构强制**：所有产物必须放在 `skills/{skill-name}/` 子目录，**禁止**在 `skills/` 根目录直接创建 `.js` / `.md` 文件

## 目录结构（强制）

每个 Skill **必须**是独立子目录，结构与 `skills/saber-project-list/` 一致：

```
skills/{skill-name}/
├── SKILL.md      ← 必须叫 SKILL.md（含 YAML frontmatter），不能叫 xxx-scrape.md
└── extract.js    ← 取数脚本，固定文件名 extract.js
```

**错误示例（禁止）：**

```
skills/gitlab-group-projects.js     ❌
skills/gitlab-group-scrape.md       ❌
skills/extract.js                   ❌
```

**正确示例：**

```
skills/gitlab-group-scrape/SKILL.md
skills/gitlab-group-scrape/extract.js
```

SkillLoader 只会加载 `skills/**/SKILL.md`；根目录下的 `.md` **不会**被注册为 Skill。

---

## 标准流程

### Step 1 — 确认取数页面 URL

向用户说明需要完整 URL，并请求确认：

> 请确认要取数的页面地址是否为：  
> `{用户提供的 URL}`  
> 如需登录，请先在调试 Chrome 中打开该页并完成登录。确认请回复「确认」或给出正确 URL。

- 用户修改 URL 时，回到本步重新确认
- 记录：`TARGET_URL`、`PAGE_HOST`

**未获确认前不得调用 `inspect_page`。**

---

### Step 2 — 分析页面结构（`inspect_page`）

用户确认 URL 后调用：

```json
{
  "url": "{TARGET_URL}",
  "mode": "cdp",
  "selector": "body",
  "max_depth": 3,
  "max_nodes": 80,
  "wait_until": "networkidle",
  "wait_ms": 2000,
  "timeout": 60
}
```

若已知表格区域，可将 `selector` 设为 `.el-table` 等以缩小范围。

**向用户呈现结构摘要**（Markdown 表格）：

| 类型 | 数量 | 关键信息 |
|------|------|----------|
| 表格 `tables` | N | 表头、行数、`selector` |
| 列表 `lists` | N | 条目数、`selector` |
| 分页 `pagination` | 有/无 | 总数、当前页、是否有下一页 |
| 表单 `forms` | N | 是否影响筛选条件 |

同时说明页面标题、`final_url`（是否跳转到登录页）。

若 `pagination` 存在，告知用户可选择「仅当前页」或「自动翻页取全部」。

---

### Step 3 — 让用户选择数据范围

根据 Step 2 结果，给出**具体可选项**（不要开放式提问）：

**示例（有表格 + 分页）：**

> 检测到 1 个表格（Element UI），表头：项目全称、状态、负责人…，当前页 10 行，共 93 条。  
> 请选择数据范围：  
> **A.** 仅当前页（10 条）  
> **B.** 全部页自动翻页（约 93 条）  
> **C.** 指定列：请列出需要的列名  
> **D.** 其他：请说明

**示例（有列表无分页）：**

> 检测到列表容器 `.news-list`，约 15 条。  
> 请选择：  
> **A.** 全部列表项  
> **B.** 只要标题和链接  
> **C.** 其他字段：请说明

记录用户选择：

- `DATA_TYPE`：`table` | `list` | `custom`
- `SCOPE`：`current_page` | `all_pages` | `columns:...`
- `TABLE_SELECTOR` / `LIST_SELECTOR`（来自 inspect 结果）
- `NEEDS_PAGINATION`：`true` | `false`

**未获确认前不得生成脚本。**

---

### Step 4 — 生成取数 JS 脚本

根据 Step 3 选择生成 `extract.js`：

1. 先 `read_file` 参考模板（按需）：
   - 表格当前页：`skills/page-scrape-builder/templates/extract_table.js`
   - 列表当前页：`skills/page-scrape-builder/templates/extract_list.js`
   - 表格翻页：参考 `skills/saber-project-list/extract_project_table.js`

2. 将 `inspect_page` 返回的 **真实 selector** 写入 `SELECTORS` 或提取函数

3. 脚本要求：
   - 在页面上下文执行，**必须 `return` JSON 可序列化对象**
   - 返回结构建议：
     - 表格：`{ headers, count, rows, page, title }`
     - 列表：`{ count, items, page, title }`
     - 翻页：额外 `total_expected`, `total_pages_scraped`
   - 含等待逻辑（如 `.el-loading-mask` 消失）若页面为 SPA

4. 写入**临时路径**测试（尚未创建 Skill）：
   ```
   skills/_draft-{skill-name}/extract.js
   ```
   使用 `create_file`，**必须**带完整子目录路径且 `create_directories: true`（默认）：

   ```json
   {
     "path": "skills/_draft-gitlab-group-scrape/extract.js",
     "content": "...",
     "create_directories": true
   }
   ```

   **禁止**写入 `skills/extract.js` 或 `skills/{name}.js`。

5. **向用户展示脚本要点**（选择器、字段、是否翻页），询问是否开始测试

---

### Step 5 — 测试取数（`run_browser_script`）

用户同意测试后：

```json
{
  "url": "{TARGET_URL}",
  "script_path": "skills/_draft-{skill-name}/extract.js",
  "mode": "cdp",
  "wait_until": "networkidle",
  "wait_ms": 2000,
  "timeout": 120
}
```

**校验测试结果并向用户汇报：**

| 检查项 | 通过标准 |
|--------|----------|
| 无 `error` | 返回 `success: true` |
| 有数据 | `count > 0` 或 `rows.length > 0` |
| 字段完整 | 用户选的列均有值（抽样 2–3 行） |
| 翻页（若启用） | `count >= total_expected` 或接近分页总数 |

- **失败**：说明原因，修改脚本，最多重试 3 次；仍失败则请用户确认页面是否变更或手动调整选择器
- **成功**：展示前 5 条样例，询问「是否保存为正式 Skill？」

**未获确认前不得创建正式 Skill 目录。**

---

### Step 6 — 创建正式 Skill

用户确认保存后：

1. **确定 Skill 名称** `{skill-name}`（kebab-case，与用户确认）

2. **按顺序创建子目录内文件**（先脚本后 SKILL.md）：

   **6a. 写入 extract.js**

   ```json
   {
     "path": "skills/{skill-name}/extract.js",
     "content": "...测试通过的脚本内容...",
     "create_directories": true
   }
   ```

   **6b. 写入 SKILL.md**（文件名必须是 `SKILL.md`）

   ```json
   {
     "path": "skills/{skill-name}/SKILL.md",
     "content": "---\nname: {skill-name}\ndescription: ...\n---\n\n...",
     "create_directories": true
   }
   ```

   `create_directories: true` 会在写文件时自动创建 `skills/{skill-name}/` 目录，**无需**也不存在单独的 mkdir 工具。

3. **校验目录结构**（必须执行）：
   - 用 `glob_files` 检查：`pattern: "skills/{skill-name}/*"`
   - 应恰好有 `SKILL.md` 和 `extract.js`
   - 调用 `list_skills`，确认新 Skill 名称出现在列表中
   - 若未出现：说明 `SKILL.md` 路径或 frontmatter 有误，修正后重试

4. `SKILL.md` 内容基于模板生成  
   参考 `skills/page-scrape-builder/templates/SKILL.template.md`，替换占位符：

   | 占位符 | 来源 |
   |--------|------|
   | `{{SKILL_NAME}}` | 目录名 |
   | `{{SKILL_DESCRIPTION}}` | 一句话描述 |
   | `{{SKILL_TITLE}}` | 中文标题 |
   | `{{TARGET_URL}}` | Step 1 确认的 URL |
   | `{{PAGE_TITLE}}` | inspect 返回的 title |
   | `{{DATA_SCOPE_SUMMARY}}` | 用户选择摘要 |
   | `{{DATA_SCOPE_DETAIL}}` | 表头/字段说明 |
   | `{{WAIT_UNTIL}}` / `{{WAIT_MS}}` / `{{TIMEOUT}}` | 测试时有效参数 |
   | `{{PAGINATION_NOTE}}` | 「无分页」或「自动翻页至全部」 |

   `script_path` 在 SKILL.md 中**必须**写为 `skills/{skill-name}/extract.js`。

5. 删除草稿目录 `skills/_draft-{skill-name}/`（若存在）

6. 告知用户：
   - Skill 名称与路径：`skills/{skill-name}/`
   - 以后使用方式：`read_skill` → 按新 Skill 的 Workflow 执行
   - 可参考 `skills/saber-project-list` 作为完整示例

---

## 工具速查

| 步骤 | 工具 |
|------|------|
| 读模板 / 写脚本 / 写 Skill | `read_file`, `create_file`（`create_directories: true`） |
| 校验目录 | `glob_files`（`skills/{name}/*`） |
| 分析 DOM | `inspect_page` |
| 测试取数 | `run_browser_script` |
| 验证 Skill 已注册 | `list_skills` |

## 禁止事项

- 不要跳过 URL 确认或数据范围确认
- 不要用 `http_request` 分析 SPA 页面结构
- 不要未测试就写入正式 `skills/{name}/`
- **禁止**在 `skills/` 根目录创建 `.js`、`.md`（必须是 `skills/{name}/SKILL.md` + `extract.js`）
- **禁止**使用 `xxx-scrape.md`、`xxx-projects.js` 等非标准文件名
- 不要覆盖已有 Skill 除非用户明确要求
- 不要使用 `mode: launch` 测需登录页面

## 参考示例

- 完整取数 Skill：`skills/saber-project-list/`
- 列表模板：`skills/page-scrape-builder/templates/extract_list.js`
- 表格模板：`skills/page-scrape-builder/templates/extract_table.js`
