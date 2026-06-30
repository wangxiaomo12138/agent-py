const STORAGE_KEY = "agent-demo-sessions";
const SETTINGS_KEY = "agent-demo-settings";

const state = {
  sessions: [],
  activeSessionId: null,
  loading: false,
  streamingMessageId: null,
  historySearch: "",
  sidebarOpen: false,
  stickToBottom: true,
  reloadingSkills: false,
  metaFlashTimer: null,
  toastTimer: null,
  settings: {
    apiKey: "",
    needAuth: false,
    model: "",
    maxTokens: 512,
    repoRoot: "",
  },
  workingDirValid: null,
  workingDirValidateTimer: null,
};

const els = {
  sidebar: document.getElementById("sidebar"),
  sidebarOverlay: document.getElementById("sidebarOverlay"),
  historyList: document.getElementById("historyList"),
  historyEmpty: document.getElementById("historyEmpty"),
  historyCount: document.getElementById("historyCount"),
  historySearch: document.getElementById("historySearch"),
  messagesViewport: document.getElementById("messagesViewport"),
  messages: document.getElementById("messages"),
  sessionTitle: document.getElementById("sessionTitle"),
  sessionMeta: document.getElementById("sessionMeta"),
  promptInput: document.getElementById("promptInput"),
  sendBtn: document.getElementById("sendBtn"),
  newChatBtn: document.getElementById("newChatBtn"),
  headerNewChatBtn: document.getElementById("headerNewChatBtn"),
  toggleHistoryBtn: document.getElementById("toggleHistoryBtn"),
  enableTools: document.getElementById("enableTools"),
  reloadSkillsBtn: document.getElementById("reloadSkillsBtn"),
  settingsBtn: document.getElementById("settingsBtn"),
  settingsDialog: document.getElementById("settingsDialog"),
  apiKeyInput: document.getElementById("apiKeyInput"),
  modelInput: document.getElementById("modelInput"),
  maxTokensInput: document.getElementById("maxTokensInput"),
  workingDirInput: document.getElementById("workingDirInput"),
  workingDirStatus: document.getElementById("workingDirStatus"),
  workingDirWrap: document.querySelector(".working-dir-wrap"),
  toast: document.getElementById("toast"),
};

function uid() {
  return crypto.randomUUID();
}

function nowLabel(ts) {
  return new Date(ts).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function loadState() {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved) {
    const parsed = JSON.parse(saved);
    state.sessions = (parsed.sessions || []).map(normalizeSession);
    state.activeSessionId = parsed.activeSessionId || null;
  }

  const settings = localStorage.getItem(SETTINGS_KEY);
  if (settings) {
    state.settings = { ...state.settings, ...JSON.parse(settings) };
  }
}

function normalizeSession(session) {
  return {
    id: session.id || uid(),
    title: session.title || "新对话",
    createdAt: session.createdAt || Date.now(),
    updatedAt: session.updatedAt || Date.now(),
    workingDir: session.workingDir || "",
    messages: (session.messages || []).map((message) => ({
      id: message.id || uid(),
      role: message.role,
      content: message.content || "",
      thinking: message.thinking || "",
      steps: message.steps || [],
      toolCalls: message.toolCalls || [],
      streaming: false,
      error: Boolean(message.error),
    })),
  };
}

function getSessionPreview(session) {
  const lastMessage = [...session.messages].reverse().find((item) => item.content || item.thinking);
  if (!lastMessage) return "暂无消息";
  const text = lastMessage.content || lastMessage.thinking || "";
  return text.replace(/\s+/g, " ").trim().slice(0, 60) || "暂无消息";
}

function countSessionMessages(session) {
  return session.messages.filter((item) => !item.streaming).length;
}

function getFilteredSessions() {
  const keyword = state.historySearch.trim().toLowerCase();
  if (!keyword) return state.sessions;
  return state.sessions.filter((session) => {
    const haystack = `${session.title} ${getSessionPreview(session)}`.toLowerCase();
    return haystack.includes(keyword);
  });
}

function openSidebar() {
  state.sidebarOpen = true;
  els.sidebar.classList.add("open");
  els.sidebarOverlay.classList.add("visible");
}

function closeSidebar() {
  state.sidebarOpen = false;
  els.sidebar.classList.remove("open");
  els.sidebarOverlay.classList.remove("visible");
}

function toggleSidebar() {
  if (state.sidebarOpen) closeSidebar();
  else openSidebar();
}

function saveState() {
  localStorage.setItem(
    STORAGE_KEY,
    JSON.stringify({
      sessions: state.sessions,
      activeSessionId: state.activeSessionId,
    }),
  );
}

function saveSettings() {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(state.settings));
}

function getActiveSession() {
  return state.sessions.find((item) => item.id === state.activeSessionId) || null;
}

function createSession(title = "新对话") {
  const session = {
    id: uid(),
    title,
    createdAt: Date.now(),
    updatedAt: Date.now(),
    workingDir: "",
    messages: [],
  };
  state.sessions.unshift(session);
  state.activeSessionId = session.id;
  saveState();
  syncWorkingDirInput();
  render();
  return session;
}

function startNewSession() {
  if (state.loading) return;

  const current = getActiveSession();
  if (current && current.messages.length === 0) {
    render();
    closeSidebar();
    els.promptInput.focus();
    return;
  }

  createSession();
  closeSidebar();
  els.promptInput.focus();
}

function ensureSession() {
  if (!getActiveSession()) createSession();
}

function deleteSession(id) {
  state.sessions = state.sessions.filter((item) => item.id !== id);
  if (state.activeSessionId === id) {
    state.activeSessionId = state.sessions[0]?.id || null;
    if (!state.activeSessionId && state.sessions.length === 0) createSession();
  }
  saveState();
  syncWorkingDirInput();
  render();
}

function selectSession(id) {
  if (state.loading && id !== state.activeSessionId) return;
  state.activeSessionId = id;
  state.stickToBottom = true;
  saveState();
  syncWorkingDirInput();
  render();
  closeSidebar();
  els.promptInput.focus();
}

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function setupMarkdownRenderer() {
  if (typeof marked === "undefined") return;
  marked.use({
    gfm: true,
    breaks: true,
  });
}

function renderMarkdownContent(text) {
  if (!text) return "";
  if (typeof marked === "undefined" || typeof DOMPurify === "undefined") {
    return escapeHtml(text);
  }
  try {
    const html = marked.parse(text);
    const clean = DOMPurify.sanitize(html, {
      USE_PROFILES: { html: true },
      ADD_ATTR: ["target", "rel"],
    });
    const template = document.createElement("template");
    template.innerHTML = clean;
    template.content.querySelectorAll("a").forEach((anchor) => {
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
    });
    return template.innerHTML;
  } catch {
    return escapeHtml(text);
  }
}

function renderAnswerContent(text, isError = false) {
  if (!text) return "";
  if (isError) {
    return `<div class="answer-block">${escapeHtml(text)}</div>`;
  }
  return `<div class="answer-block markdown-body">${renderMarkdownContent(text)}</div>`;
}

function collapseKey(messageId, suffix) {
  return `${messageId}:${suffix}`;
}

function collectDetailsState(root) {
  const map = new Map();
  if (!root) return map;
  root.querySelectorAll("details[data-key]").forEach((node) => {
    map.set(node.dataset.key, node.open);
  });
  return map;
}

function isNearBottom(container, threshold = 80) {
  return container.scrollHeight - container.scrollTop - container.clientHeight <= threshold;
}

function scrollMessagesToBottom(force = false) {
  const container = els.messages;
  if (!container) return;
  if (force || state.stickToBottom) {
    container.scrollTop = container.scrollHeight;
  }
}

function createAssistantMessage(extra = {}) {
  return {
    id: uid(),
    role: "assistant",
    content: "",
    thinking: "",
    steps: [],
    toolCalls: [],
    streaming: false,
    error: false,
    ...extra,
  };
}

function getRoundStep(message, round) {
  let step = message.steps.find((item) => item.type === "round" && item.round === round);
  if (!step) {
    step = { type: "round", round, thinking: "", content: "", tools: [] };
    message.steps.push(step);
  }
  return step;
}

function appendMessage(role, content, extra = {}) {
  const session = getActiveSession();
  if (!session) return null;

  const message = { id: uid(), role, content, ...extra };
  session.messages.push(message);
  session.updatedAt = Date.now();

  if (role === "user" && session.messages.filter((item) => item.role === "user").length === 1) {
    session.title = content.slice(0, 28) || "新对话";
  }

  saveState();
  state.stickToBottom = true;
  renderMessages();
  return message;
}

function renderHistory() {
  const sessions = getFilteredSessions();
  els.historyList.innerHTML = "";
  els.historyCount.textContent = String(state.sessions.length);
  els.historyEmpty.classList.toggle("hidden", sessions.length > 0);

  sessions.forEach((session) => {
    const li = document.createElement("li");
    li.className = `history-item${session.id === state.activeSessionId ? " active" : ""}`;

    const openBtn = document.createElement("button");
    openBtn.type = "button";
    openBtn.innerHTML = `
      <span class="history-title">${escapeHtml(session.title)}</span>
      <span class="history-preview">${escapeHtml(getSessionPreview(session))}</span>
      <span class="history-time">${nowLabel(session.updatedAt)} · ${countSessionMessages(session)} 条</span>
    `;
    openBtn.addEventListener("click", () => selectSession(session.id));

    const deleteBtn = document.createElement("button");
    deleteBtn.className = "delete-btn";
    deleteBtn.type = "button";
    deleteBtn.title = "删除会话";
    deleteBtn.textContent = "×";
    deleteBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      if (state.loading && session.id === state.activeSessionId) return;
      if (!confirm(`确定删除会话「${session.title}」吗？`)) return;
      deleteSession(session.id);
    });

    li.appendChild(openBtn);
    li.appendChild(deleteBtn);
    els.historyList.appendChild(li);
  });
}

function renderCollapseSummary(title, meta = "", badge = "", badgeClass = "done") {
  return `
    <span class="collapse-chevron" aria-hidden="true">▸</span>
    <span class="collapse-title">${title}</span>
    ${meta ? `<span class="collapse-meta">${meta}</span>` : ""}
    ${badge ? `<span class="collapse-badge ${badgeClass}">${badge}</span>` : ""}
  `;
}

function renderToolItem(tool, messageId, round, index, isLive) {
  const statusLabel = tool.status === "running" ? "执行中" : tool.status === "error" ? "失败" : "完成";
  const statusClass = tool.status === "running" ? "running" : tool.status === "error" ? "error" : "done";
  const key = collapseKey(messageId, `tool-${round}-${index}`);
  const shouldOpen = isLive && tool.status === "running";

  return `
    <details class="collapse-panel tool-item ${tool.status || "done"}" data-key="${key}" ${shouldOpen ? "open" : ""}>
      <summary>${renderCollapseSummary(escapeHtml(tool.name), `#${index + 1}`, statusLabel, statusClass)}</summary>
      <div class="collapse-body">
        ${tool.arguments ? `<div class="tool-block"><span class="tool-block-label">参数</span><pre>${escapeHtml(tool.arguments)}</pre></div>` : ""}
        ${tool.result ? `<div class="tool-block result"><span class="tool-block-label">结果</span><pre>${escapeHtml(tool.result)}</pre></div>` : ""}
        ${!tool.arguments && !tool.result ? `<div class="tool-block"><pre>等待工具返回...</pre></div>` : ""}
      </div>
    </details>
  `;
}

function renderRoundBlock(step, message, detailsState) {
  const isLive = message.streaming;
  const isError = message.error;
  const messageId = message.id;
  const round = step.round;
  const thinkingKey = collapseKey(messageId, `thinking-${round}`);
  const toolsKey = collapseKey(messageId, `tools-${round}`);
  const tools = step.tools || [];
  const runningCount = tools.filter((item) => item.status === "running").length;
  const thinkingOpen = detailsState.has(thinkingKey)
    ? detailsState.get(thinkingKey)
    : isLive && Boolean(step.thinking);
  const toolsOpen = detailsState.has(toolsKey)
    ? detailsState.get(toolsKey)
    : isLive && tools.length > 0;

  const thinkingHtml = step.thinking
    ? `
      <details class="collapse-panel thinking-panel" data-key="${thinkingKey}" ${thinkingOpen ? "open" : ""}>
        <summary>${renderCollapseSummary("思考过程", `${step.thinking.length} 字`)}</summary>
        <div class="collapse-body">
          <div class="thinking-text">${escapeHtml(step.thinking)}</div>
        </div>
      </details>
    `
    : "";

  const toolsHtml = tools.length
    ? `
      <details class="collapse-panel tools-group" data-key="${toolsKey}" ${toolsOpen ? "open" : ""}>
        <summary>${renderCollapseSummary("工具调用", `${tools.length} 项`, runningCount ? "进行中" : "已完成", runningCount ? "running" : "done")}</summary>
        <div class="collapse-body tools-group-body">
          ${tools.map((tool, index) => renderToolItem(tool, messageId, round, index, isLive)).join("")}
        </div>
      </details>
    `
    : "";

  const contentHtml = step.content ? renderAnswerContent(step.content, isError) : "";

  return `
    <section class="round-block">
      <div class="round-header">
        <span class="round-label">第 ${round} 轮</span>
      </div>
      <div class="round-body">
        ${thinkingHtml}
        ${toolsHtml}
        ${contentHtml}
      </div>
    </section>
  `;
}

function renderAssistantBubble(message, detailsState = new Map()) {
  const steps = message.steps || [];
  const roundsHtml = steps.map((step) => renderRoundBlock(step, message, detailsState)).join("");
  const fallbackContent = message.content && !steps.length
    ? renderAnswerContent(message.content, message.error)
    : "";
  const streamingHint = message.streaming
    ? `<div class="streaming-indicator"><span class="typing"><span></span><span></span><span></span></span>生成中...</div>`
    : "";

  return `
    <div class="assistant-card">
      ${roundsHtml || fallbackContent}
      ${streamingHint}
    </div>
  `;
}

function renderMessages() {
  const session = getActiveSession();
  els.messages.innerHTML = "";

  if (!session || session.messages.length === 0) {
    els.messages.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">✦</div>
        <h3>开始一段对话</h3>
        <p>支持流式回复、思考过程、工具调用与 MCP。会话保存在浏览器本地。</p>
      </div>
    `;
    els.sessionTitle.textContent = session?.title || "新对话";
    updateSessionMeta(session);
    return;
  }

  els.sessionTitle.textContent = session.title;
  updateSessionMeta(session);

  const list = document.createElement("div");
  list.className = "message-list";

  session.messages.forEach((message) => {
    const wrapper = document.createElement("article");
    wrapper.className = `message ${message.role}${message.error ? " error" : ""}`;
    wrapper.dataset.messageId = message.id;

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = message.role === "assistant" ? "AI" : "你";

    const body = document.createElement("div");
    body.className = "message-body";

    const content = document.createElement("div");
    content.className = "message-content";

    if (message.role === "assistant") {
      content.innerHTML = renderAssistantBubble(message);
    } else {
      content.textContent = message.content;
    }

    body.appendChild(content);
    wrapper.appendChild(avatar);
    wrapper.appendChild(body);
    list.appendChild(wrapper);
  });

  els.messages.appendChild(list);
  scrollMessagesToBottom(true);
}

function updateStreamingView(message) {
  const wrapper = els.messages.querySelector(`[data-message-id="${message.id}"]`);
  if (!wrapper) {
    renderMessages();
    return;
  }

  const content = wrapper.querySelector(".message-content");
  if (!content) return;

  const detailsState = collectDetailsState(content);
  content.innerHTML = renderAssistantBubble(message, detailsState);
  scrollMessagesToBottom(false);
}

function render() {
  renderHistory();
  renderMessages();
  els.sendBtn.disabled = state.loading;
  if (els.reloadSkillsBtn) {
    els.reloadSkillsBtn.disabled = state.loading || state.reloadingSkills;
    els.reloadSkillsBtn.textContent = state.reloadingSkills ? "重载中…" : "重载技能";
  }
}

async function loadConfig() {
  try {
    const response = await fetch("/ui/config");
    if (!response.ok) return;
    const config = await response.json();
    state.settings.needAuth = Boolean(config.needAuth);
    if (state.settings.needAuth && config.apiKey) {
      state.settings.apiKey = config.apiKey;
    } else {
      state.settings.apiKey = "";
    }
    if (!state.settings.model && config.defaultModel) {
      state.settings.model = config.defaultModel;
    }
    if (config.repoRoot) {
      state.settings.repoRoot = config.repoRoot;
    }
    if (els.workingDirInput && state.settings.repoRoot) {
      els.workingDirInput.placeholder = `留空使用默认目录，相对路径基于 ${state.settings.repoRoot}`;
    }
    saveSettings();
  } catch {
    // ignore
  }
}

function authHeaders() {
  const headers = { "Content-Type": "application/json" };
  if (state.settings.needAuth && state.settings.apiKey) {
    headers.Authorization = `Bearer ${state.settings.apiKey}`;
  }
  return headers;
}

function flashSessionMeta(message, { isError = false, duration = 3200 } = {}) {
  if (state.metaFlashTimer) {
    clearTimeout(state.metaFlashTimer);
    state.metaFlashTimer = null;
  }

  els.sessionMeta.textContent = message;
  els.sessionMeta.classList.toggle("is-error", isError);
  els.sessionMeta.classList.toggle("is-success", !isError);

  state.metaFlashTimer = window.setTimeout(() => {
    state.metaFlashTimer = null;
    els.sessionMeta.classList.remove("is-error", "is-success");
    updateSessionMeta(getActiveSession());
  }, duration);
}

function updateSessionMeta(session) {
  if (state.metaFlashTimer) return;
  if (!session || session.messages.length === 0) {
    if (session?.workingDir) {
      els.sessionMeta.textContent = `工作目录: ${session.workingDir}`;
      return;
    }
    els.sessionMeta.textContent = "准备就绪";
    return;
  }
  const parts = [`${countSessionMessages(session)} 条消息`, nowLabel(session.updatedAt)];
  if (session.workingDir) {
    parts.push(`目录: ${session.workingDir}`);
  }
  els.sessionMeta.textContent = parts.join(" · ");
}

function syncWorkingDirInput() {
  const session = getActiveSession();
  const value = session?.workingDir || "";
  if (els.workingDirInput) {
    els.workingDirInput.value = value;
  }
  state.workingDirValid = value ? null : true;
  updateWorkingDirStatus();
}

function setSessionWorkingDir(value) {
  const session = getActiveSession();
  if (!session) return;
  session.workingDir = value.trim();
  saveState();
  updateSessionMeta(session);
}

function updateWorkingDirStatus(message = "", status = "") {
  if (!els.workingDirStatus || !els.workingDirWrap) return;
  els.workingDirStatus.textContent = message;
  els.workingDirStatus.className = `working-dir-status${status ? ` ${status}` : ""}`;
  els.workingDirWrap.classList.toggle("is-valid", status === "valid");
  els.workingDirWrap.classList.toggle("is-invalid", status === "invalid");
}

async function validateWorkingDir(path, { silent = false } = {}) {
  const trimmed = path.trim();
  if (!trimmed) {
    state.workingDirValid = true;
    updateWorkingDirStatus("", "");
    return true;
  }

  try {
    const response = await fetch("/ui/validate-working-dir", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: trimmed }),
    });
    if (!response.ok) {
      throw new Error("校验失败");
    }
    const data = await response.json();
    if (!data.valid) {
      state.workingDirValid = false;
      updateWorkingDirStatus(data.error || "目录无效", "invalid");
      if (!silent) showToast(data.error || "工作目录无效", { isError: true });
      return false;
    }

    state.workingDirValid = true;
    setSessionWorkingDir(data.path);
    if (els.workingDirInput && data.path !== trimmed) {
      els.workingDirInput.value = data.path;
    }
    updateWorkingDirStatus("已授权", "valid");
    if (!silent) showToast("工作目录已设置并授权");
    return true;
  } catch (error) {
    state.workingDirValid = false;
    updateWorkingDirStatus(String(error), "invalid");
    if (!silent) showToast(String(error), { isError: true });
    return false;
  }
}

function scheduleWorkingDirValidation() {
  if (state.workingDirValidateTimer) {
    clearTimeout(state.workingDirValidateTimer);
  }
  const value = els.workingDirInput?.value || "";
  setSessionWorkingDir(value);
  if (!value.trim()) {
    state.workingDirValid = true;
    updateWorkingDirStatus("", "");
    return;
  }
  updateWorkingDirStatus("校验中…", "");
  state.workingDirValidateTimer = window.setTimeout(() => {
    state.workingDirValidateTimer = null;
    void validateWorkingDir(value, { silent: true });
  }, 400);
}

function showToast(message, { isError = false, duration = 3200 } = {}) {
  if (!els.toast) return;
  if (state.toastTimer) {
    clearTimeout(state.toastTimer);
    state.toastTimer = null;
  }
  els.toast.textContent = message;
  els.toast.classList.remove("hidden", "is-error", "is-success");
  els.toast.classList.add(isError ? "is-error" : "is-success");
  state.toastTimer = window.setTimeout(() => {
    els.toast.classList.add("hidden");
    state.toastTimer = null;
  }, duration);
}

async function reloadSkills() {
  if (state.loading || state.reloadingSkills) return;

  state.reloadingSkills = true;
  render();

  try {
    const response = await fetch("/v1/skills/reload", {
      method: "POST",
      headers: authHeaders(),
    });

    if (!response.ok) {
      let detail = "重载技能失败";
      try {
        const data = await response.json();
        detail = data.detail || detail;
      } catch {
        detail = `${response.status} ${response.statusText}`;
      }
      if (response.status === 401 && state.settings.needAuth) {
        detail = `${detail}。请在设置中填写 API Key`;
        await loadConfig();
      }
      flashSessionMeta(detail, { isError: true });
      showToast(detail, { isError: true });
      return;
    }

    const data = await response.json();
    const count = Number(data.count) || 0;
    const message = `技能已重载，共 ${count} 个`;
    flashSessionMeta(message);
    showToast(message);
  } catch (error) {
    const message = String(error);
    flashSessionMeta(message, { isError: true });
    showToast(message, { isError: true });
  } finally {
    state.reloadingSkills = false;
    render();
  }
}

function parseSSEBlock(block) {
  const lines = block.split("\n");
  const dataLines = lines.filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trim());
  if (!dataLines.length) return null;
  const payload = dataLines.join("\n");
  if (payload === "[DONE]") return { type: "done" };
  return JSON.parse(payload);
}

async function sendMessage() {
  const content = els.promptInput.value.trim();
  if (!content || state.loading) return;

  ensureSession();
  const session = getActiveSession();
  const workingDir = session?.workingDir?.trim() || "";
  if (workingDir) {
    const valid = await validateWorkingDir(workingDir, { silent: true });
    if (!valid) {
      showToast("请先设置有效的工作目录", { isError: true });
      els.workingDirInput?.focus();
      return;
    }
  }

  appendMessage("user", content);
  els.promptInput.value = "";
  resizeInput();

  const assistantMessage = createAssistantMessage({ streaming: true });
  session.messages.push(assistantMessage);
  state.streamingMessageId = assistantMessage.id;
  session.updatedAt = Date.now();
  saveState();

  state.loading = true;
  state.stickToBottom = true;
  render();

  const payload = {
    model: state.settings.model || undefined,
    messages: session.messages
      .filter((item) => item.role === "user" || (item.role === "assistant" && !item.streaming))
      .map((item) => ({ role: item.role, content: item.content })),
    enable_tools: els.enableTools.checked,
    max_tokens: Number(state.settings.maxTokens) || 512,
    stream: true,
    stream_format: "agent",
  };
  if (workingDir) {
    payload.working_dir = workingDir;
  }

  try {
    const headers = authHeaders();

    const response = await fetch("/v1/chat/completions", {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      let detail = "请求失败";
      try {
        const data = await response.json();
        detail = data.detail || detail;
      } catch {
        detail = `${response.status} ${response.statusText}`;
      }
      if (response.status === 401 && state.settings.needAuth) {
        detail = `${detail}。请在设置中填写与服务端 .env 中 API_KEY 一致的 Bearer Token`;
        await loadConfig();
      }
      assistantMessage.streaming = false;
      assistantMessage.error = true;
      assistantMessage.content = detail;
      saveState();
      renderMessages();
      return;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";

      for (const part of parts) {
        if (!part.trim()) continue;
        const event = parseSSEBlock(part);
        if (!event) continue;

        if (event.type === "thinking_delta") {
          const step = getRoundStep(assistantMessage, event.round);
          step.thinking += event.content || "";
          assistantMessage.thinking += event.content || "";
        }

        if (event.type === "content_delta") {
          const step = getRoundStep(assistantMessage, event.round);
          step.content += event.content || "";
          assistantMessage.content += event.content || "";
        }

        if (event.type === "round_end") {
          const step = getRoundStep(assistantMessage, event.round);
          if (event.thinking) step.thinking = event.thinking;
          if (event.content) step.content = event.content;
        }

        if (event.type === "tool_call_start") {
          const step = getRoundStep(assistantMessage, event.round);
          step.tools.push({
            name: event.name,
            arguments: event.arguments,
            result: "",
            status: "running",
          });
        }

        if (event.type === "tool_call_result") {
          const step = getRoundStep(assistantMessage, event.round);
          const tool = [...step.tools].reverse().find((item) => item.name === event.name && item.status === "running");
          if (tool) {
            tool.result = event.result;
            tool.status = "done";
          }
          assistantMessage.toolCalls.push({
            name: event.name,
            arguments: event.arguments,
            result: event.result,
          });
        }

        if (event.type === "message_done") {
          assistantMessage.content = event.content || assistantMessage.content;
          assistantMessage.thinking = event.thinking || assistantMessage.thinking;
          assistantMessage.toolCalls = (event.tool_calls_made || []).map((item) => ({
            name: item.name,
            arguments: item.arguments,
            result: item.result,
          }));
        }

        if (event.type === "error") {
          assistantMessage.error = true;
          assistantMessage.content = event.message || "请求失败";
        }

        updateStreamingView(assistantMessage);
      }
    }

    assistantMessage.streaming = false;
    session.updatedAt = Date.now();
    saveState();
    renderMessages();
  } catch (error) {
    assistantMessage.streaming = false;
    assistantMessage.error = true;
    assistantMessage.content = String(error);
    saveState();
    renderMessages();
  } finally {
    state.loading = false;
    state.streamingMessageId = null;
    render();
  }
}

function resizeInput() {
  els.promptInput.style.height = "auto";
  els.promptInput.style.height = `${Math.min(els.promptInput.scrollHeight, 160)}px`;
}

function openSettings() {
  els.apiKeyInput.value = state.settings.apiKey;
  els.apiKeyInput.disabled = !state.settings.needAuth;
  els.apiKeyInput.placeholder = state.settings.needAuth
    ? "Bearer token（与服务端 API_KEY 一致）"
    : "服务端未启用鉴权，无需填写";
  els.modelInput.value = state.settings.model;
  els.maxTokensInput.value = state.settings.maxTokens;
  els.settingsDialog.showModal();
}

function bindEvents() {
  els.sendBtn.addEventListener("click", sendMessage);
  els.newChatBtn.addEventListener("click", startNewSession);
  els.headerNewChatBtn.addEventListener("click", startNewSession);
  els.toggleHistoryBtn.addEventListener("click", toggleSidebar);
  els.sidebarOverlay.addEventListener("click", closeSidebar);
  els.historySearch.addEventListener("input", (event) => {
    state.historySearch = event.target.value;
    renderHistory();
  });
  els.settingsBtn.addEventListener("click", openSettings);
  if (els.reloadSkillsBtn) {
    els.reloadSkillsBtn.addEventListener("click", (event) => {
      event.preventDefault();
      void reloadSkills();
    });
  }
  els.promptInput.addEventListener("input", resizeInput);
  if (els.workingDirInput) {
    els.workingDirInput.addEventListener("input", scheduleWorkingDirValidation);
    els.workingDirInput.addEventListener("blur", () => {
      const value = els.workingDirInput.value;
      if (value.trim()) {
        void validateWorkingDir(value, { silent: true });
      }
    });
    els.workingDirInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        void validateWorkingDir(els.workingDirInput.value);
      }
    });
  }
  els.promptInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  });

  els.messages.addEventListener("scroll", () => {
    state.stickToBottom = isNearBottom(els.messages);
  });

  els.settingsDialog.addEventListener("close", () => {
    if (els.settingsDialog.returnValue !== "default") return;
    if (state.settings.needAuth) {
      state.settings.apiKey = els.apiKeyInput.value.trim();
    } else {
      state.settings.apiKey = "";
    }
    state.settings.model = els.modelInput.value.trim();
    state.settings.maxTokens = Number(els.maxTokensInput.value) || 512;
    saveSettings();
  });
}

async function init() {
  setupMarkdownRenderer();
  loadState();
  if (state.sessions.length === 0) {
    createSession();
  } else if (!state.activeSessionId) {
    state.activeSessionId = state.sessions[0].id;
  }
  await loadConfig();
  bindEvents();
  syncWorkingDirInput();
  render();
}

init();
