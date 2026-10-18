/* global echarts */

const state = {
  draft: null,
  drafts: [],
  fields: [],
  profile: null,
  quality: null,
  selectedId: null,
  session: null,
  messages: [],
  lastRun: null,
  lastResult: null,
  charts: {},
  validatedRevision: null,
};

const $ = (selector) => document.querySelector(selector);
const escapeHtml = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (char) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[char],
  );

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!response.ok) {
    let detail = await response.text();
    try {
      const parsed = JSON.parse(detail);
      detail = parsed.detail || detail;
    } catch (_) {
      // Keep the original text for non-JSON errors.
    }
    throw new Error(`${response.status}: ${detail}`);
  }
  return response.json();
}

function labelForNode(node) {
  return `${node.tag || node.id} [${node.action}]`;
}

function actionClass(action) {
  return `action-${action || "pass"}`;
}

function setStatus(text, kind = "muted") {
  const target = $("#sample-status");
  target.textContent = text;
  target.className = `status status-${kind}`;
}

function setValidation(message, kind = "ok") {
  const box = $("#validation-box");
  box.classList.remove("hidden", "ok", "bad", "warn");
  box.classList.add(kind);
  box.textContent = message;
}

function setWorkflowStep(step, stateName) {
  const target = document.querySelector(`[data-step="${step}"]`);
  if (!target) return;
  target.classList.remove("is-active", "is-done");
  if (stateName === "active") target.classList.add("is-active");
  if (stateName === "done") target.classList.add("is-done");
}

function updateWorkflow() {
  if (!state.draft) {
    setWorkflowStep("draft", "");
    setWorkflowStep("validate", "");
    setWorkflowStep("run", "");
    return;
  }
  setWorkflowStep("draft", "done");
  setWorkflowStep("validate", state.validatedRevision === state.draft.revision ? "done" : "active");
  if (state.lastRun?.status === "COMPLETED") {
    setWorkflowStep("run", "done");
  } else if (state.lastRun && ["QUEUED", "RUNNING"].includes(state.lastRun.status)) {
    setWorkflowStep("run", "active");
  } else {
    setWorkflowStep("run", "");
  }
}

function updateDraftChrome() {
  if (!state.draft) return;
  const ruleCount = state.draft.nodes?.length || 0;
  $("#header-policy-name").textContent = state.draft.name || "策略草稿";
  $("#header-policy-id").textContent = `${state.draft.id} · v${state.draft.version}`;
  $("#sidebar-rule-count").textContent = `${ruleCount} 条规则`;
  $("#agent-context-name").textContent = state.draft.name || "策略草稿";
  $("#agent-context-count").textContent = `${ruleCount} 条规则`;
  updateWorkflow();
}

function updateSampleProfile() {
  if (!state.profile) return;
  $("#profile-rows").textContent = formatNumber(state.profile.rows);
  $("#profile-bad-rate").textContent = formatRate(state.profile.bad_rate);
  const start = state.profile.start_date
    ? state.profile.start_date.slice(0, 7).replace("-", ".")
    : "--";
  const end = state.profile.end_date ? state.profile.end_date.slice(0, 7).replace("-", ".") : "--";
  $("#profile-window").textContent = `申请窗口 ${start} — ${end} · 标签窗口 12 个月`;
  const health = $("#sample-health");
  const quality = state.quality;
  if (health && quality) {
    const healthy =
      quality.rows > 0 && quality.unknown_target === 0 && quality.duplicate_customer_rows === 0;
    health.textContent = healthy ? "样本就绪" : "需关注";
    health.classList.toggle("health-warn", !healthy);
  }
}

function formatRate(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return `${(Number(value) * 100).toFixed(2)}%`;
}

function formatNumber(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return Number(value).toLocaleString("zh-CN");
}

function nodeMap() {
  return Object.fromEntries((state.draft?.nodes || []).map((node) => [node.id, node]));
}

function descendantsOf(nodeId, nodes = state.draft?.nodes || []) {
  const result = new Set();
  let changed = true;
  while (changed) {
    changed = false;
    for (const node of nodes) {
      if (node.parent_id === nodeId || result.has(node.parent_id)) {
        if (!result.has(node.id)) {
          result.add(node.id);
          changed = true;
        }
      }
    }
  }
  return result;
}

function sortedRootNodes() {
  return (state.draft?.nodes || [])
    .filter((node) => !node.parent_id)
    .sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
}

function childrenOf(parentId) {
  return (state.draft?.nodes || [])
    .filter((node) => (node.parent_id || null) === (parentId || null))
    .sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
}

function buildTree(parentId = null) {
  return childrenOf(parentId).map((node) => ({
    ...node,
    children: buildTree(node.id),
  }));
}

function renderTree() {
  const container = $("#policy-tree");
  const nodes = buildTree();
  if (!nodes.length) {
    container.className = "policy-tree empty-state";
    container.textContent = "当前策略还没有规则，点击“新增规则”开始。";
    return;
  }
  container.className = "policy-tree";
  const metrics = Object.fromEntries(
    (state.lastResult?.node_metrics || []).map((item) => [item.node_id, item]),
  );
  const list = document.createElement("ul");
  list.className = "tree-list root";
  nodes.forEach((node) => list.appendChild(renderTreeItem(node, metrics)));
  container.replaceChildren(list);
}

function renderTreeItem(node, metrics) {
  const item = document.createElement("li");
  item.className = "tree-item";
  const row = document.createElement("div");
  row.className = `tree-node node-action-${node.action} ${state.selectedId === node.id ? "selected" : ""}`;
  row.draggable = true;
  row.dataset.nodeId = node.id;
  row.addEventListener("click", () => selectNode(node.id));
  row.addEventListener("dragstart", (event) => {
    event.dataTransfer.setData("text/plain", node.id);
  });
  row.addEventListener("dragover", (event) => {
    event.preventDefault();
    row.classList.add("drag-over");
  });
  row.addEventListener("dragleave", () => row.classList.remove("drag-over"));
  row.addEventListener("drop", async (event) => {
    event.preventDefault();
    row.classList.remove("drag-over");
    const draggedId = event.dataTransfer.getData("text/plain");
    if (!draggedId || draggedId === node.id) return;
    const dragged = nodeMap()[draggedId];
    if (!dragged) return;
    if (descendantsOf(draggedId).has(node.id)) {
      setValidation("不能把父节点移动到自己的子树中。", "bad");
      return;
    }
    dragged.parent_id = node.id;
    dragged.order = Math.max(0, ...childrenOf(node.id).map((child) => child.order)) + 10;
    await saveDraft();
  });
  const metric = metrics[node.id];
  row.innerHTML = `
    <div class="tree-node-title">
      <span>${escapeHtml(node.tag || node.id)}</span>
      <span class="action-badge ${actionClass(node.action)}">${escapeHtml(node.action)}</span>
    </div>
    <div class="tree-node-meta">
      <span>#${escapeHtml(node.order)}</span>
      <span>${escapeHtml(node.reason_code || "无原因码")}</span>
      ${metric ? `<span>命中 ${formatNumber(metric.matched_total)}</span><span>坏率 ${formatRate(metric.risk)}</span>` : ""}
    </div>
  `;
  item.appendChild(row);
  if (node.children?.length) {
    const childList = document.createElement("ul");
    childList.className = "tree-list";
    node.children.forEach((child) => childList.appendChild(renderTreeItem(child, metrics)));
    item.appendChild(childList);
  }
  return item;
}

function populateFieldOptions() {
  const select = $("#condition-field");
  select.innerHTML = "";
  const fields = state.fields.filter((field) => field.is_risk_feature);
  fields.forEach((field) => {
    const option = document.createElement("option");
    option.value = field.name;
    option.textContent = `${field.description} · ${field.name}`;
    select.appendChild(option);
  });
  if (state.selectedId) {
    const node = nodeMap()[state.selectedId];
    const clause = simpleClause(node?.condition || {});
    if (clause?.field) select.value = clause.field;
  }
}

function populateParentOptions() {
  const select = $("#node-parent");
  select.innerHTML = '<option value="">根级节点</option>';
  const blocked = state.selectedId ? descendantsOf(state.selectedId) : new Set();
  (state.draft?.nodes || []).forEach((node) => {
    if (node.id === state.selectedId || blocked.has(node.id)) return;
    const option = document.createElement("option");
    option.value = node.id;
    option.textContent = labelForNode(node);
    select.appendChild(option);
  });
}

function simpleClause(condition) {
  if (!condition || typeof condition !== "object") return null;
  if (condition.all && condition.all.length) return condition.all[0];
  if (condition.any && condition.any.length) return condition.any[0];
  if (condition.field) return condition;
  return null;
}

function fillNodeForm() {
  const node = state.selectedId ? nodeMap()[state.selectedId] : null;
  const hasNode = Boolean(node);
  $("#node-form")
    .querySelectorAll("input, select, textarea, button")
    .forEach((control) => {
      if (control.id !== "add-node" && control.id !== "new-draft") control.disabled = !hasNode;
    });
  if (!node) {
    $("#node-heading").textContent = "选择一个节点";
    $("#node-action-badge").textContent = "--";
    $("#node-action-badge").className = "action-badge";
    return;
  }
  $("#node-heading").textContent = node.tag || node.id;
  $("#node-id").value = node.id;
  $("#node-tag").value = node.tag || "";
  $("#node-action").value = node.action || "reject";
  $("#node-order").value = node.order ?? 0;
  populateParentOptions();
  $("#node-parent").value = node.parent_id || "";
  $("#node-reason").value = node.reason_code || "";
  $("#node-expr").value = node.expr || "";
  const badge = $("#node-action-badge");
  badge.textContent = node.action || "pass";
  badge.className = `action-badge ${actionClass(node.action)}`;
  const clause = simpleClause(node.condition) || {};
  $("#condition-field").value = clause.field || "";
  $("#condition-operator").value = clause.operator || "lt";
  $("#condition-value").value =
    clause.value === undefined || clause.value === null ? "" : String(clause.value);
  $("#condition-json").value = JSON.stringify(node.condition || {}, null, 2);
}

function selectNode(nodeId) {
  state.selectedId = nodeId;
  fillNodeForm();
  renderTree();
}

function parseConditionValue(raw) {
  const text = String(raw ?? "").trim();
  if (text === "") return null;
  if (/^-?\d+(\.\d+)?$/.test(text)) return Number(text);
  if (
    (text.startsWith("[") && text.endsWith("]")) ||
    (text.startsWith('"') && text.endsWith('"'))
  ) {
    try {
      return JSON.parse(text);
    } catch (_) {
      return text;
    }
  }
  return text;
}

function simpleConditionFromForm() {
  const field = $("#condition-field").value;
  const operator = $("#condition-operator").value;
  if (!field || !operator) return {};
  if (operator === "is_null" || operator === "not_null") return { field, operator };
  return { field, operator, value: parseConditionValue($("#condition-value").value) };
}

function readNodeForm() {
  const node = { ...(nodeMap()[state.selectedId] || {}) };
  node.tag = $("#node-tag").value.trim() || node.id;
  node.action = $("#node-action").value;
  node.order = Number($("#node-order").value || 0);
  node.parent_id = $("#node-parent").value || null;
  node.reason_code = $("#node-reason").value.trim();
  node.expr = $("#node-expr").value.trim() || null;
  const rawJson = $("#condition-json").value.trim();
  if (rawJson) {
    try {
      node.condition = JSON.parse(rawJson);
    } catch (error) {
      throw new Error(`条件 JSON 无法解析：${error.message}`);
    }
  } else {
    node.condition = simpleConditionFromForm();
  }
  return node;
}

function replaceNode(node) {
  state.draft.nodes = state.draft.nodes.map((item) => (item.id === node.id ? node : item));
}

async function saveDraft() {
  if (!state.draft) return null;
  try {
    const saved = await api(`/api/v1/policy-drafts/${state.draft.id}`, {
      method: "PUT",
      body: JSON.stringify({
        revision: state.draft.revision,
        name: state.draft.name,
        version: state.draft.version,
        min_sample: state.draft.min_sample || 30,
        nodes: state.draft.nodes,
      }),
    });
    setDraft(saved, false);
    setValidation(`草稿已保存，revision ${saved.revision}。`, "ok");
    return saved;
  } catch (error) {
    setValidation(`保存失败：${error.message}`, "bad");
    return null;
  }
}

async function validateDraft() {
  try {
    const result = await api(`/api/v1/policy-drafts/${state.draft.id}/validate`, {
      method: "POST",
    });
    const errorCount = result.issues.filter((item) => item.severity === "error").length;
    const warningCount = result.warnings.length;
    if (errorCount) {
      state.validatedRevision = null;
      setValidation(result.issues.map((item) => item.message).join("；"), "bad");
    } else if (warningCount) {
      state.validatedRevision = state.draft.revision;
      setValidation(`校验通过，有 ${warningCount} 条提示。`, "warn");
    } else {
      state.validatedRevision = state.draft.revision;
      setValidation(`校验通过，共 ${result.execution_plan.length} 条执行规则。`, "ok");
    }
    updateWorkflow();
    return result;
  } catch (error) {
    state.validatedRevision = null;
    setValidation(`校验失败：${error.message}`, "bad");
    updateWorkflow();
    return null;
  }
}

function setRunStatus(text, kind = "muted") {
  const target = $("#run-status");
  target.innerHTML = `<span class="run-status-dot"></span>${escapeHtml(text)}`;
  target.dataset.kind = kind;
  if (kind === "busy") setWorkflowStep("run", "active");
  if (kind === "ok") setWorkflowStep("run", "done");
}

async function startBacktest() {
  if (!state.draft) return;
  const saved = await saveDraft();
  if (!saved) return;
  try {
    setWorkflowStep("run", "active");
    setRunStatus("正在提交回测…", "busy");
    const run = await api("/api/v1/backtests", {
      method: "POST",
      body: JSON.stringify({
        draft_id: saved.id,
        revision: saved.revision,
        sample_id: "risk_test_wide",
        split: $("#split-select").value,
        manual_resolution: "separate",
      }),
    });
    state.lastRun = run;
    setRunStatus(`已排队 ${run.id}`, "busy");
    updateWorkflow();
    await pollRun(run.id);
  } catch (error) {
    setRunStatus(`提交失败：${error.message}`, "bad");
  }
}

async function pollRun(runId) {
  for (let attempt = 0; attempt < 240; attempt += 1) {
    try {
      const run = await api(`/api/v1/backtests/${runId}`);
      state.lastRun = run;
      setRunStatus(`${run.status} · ${run.progress}%`, run.status === "COMPLETED" ? "ok" : "busy");
      if (run.status === "COMPLETED") {
        state.lastResult = run.result;
        renderResult(run.result);
        renderTree();
        updateWorkflow();
        return run;
      }
      if (run.status === "FAILED") {
        setRunStatus(`回测失败：${run.error || "未知错误"}`, "bad");
        setWorkflowStep("run", "");
        return run;
      }
    } catch (error) {
      setRunStatus(`查询失败：${error.message}`, "bad");
      return null;
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  setRunStatus("回测仍在运行，请点击刷新结果。", "warn");
  return null;
}

function metricCard(label, value, detail = "", tone = "neutral") {
  return `
    <div class="metric-card tone-${escapeHtml(tone)}">
      <div class="metric-label">${escapeHtml(label)}</div>
      <div class="metric-value">${escapeHtml(value)}</div>
      <div class="metric-detail">${escapeHtml(detail)}</div>
    </div>
  `;
}

function renderResult(result) {
  $("#result-empty").classList.add("hidden");
  $("#result-content").classList.remove("hidden");
  const summary = result.summary || {};
  $("#metric-cards").innerHTML = [
    metricCard(
      "样本量",
      formatNumber(summary.total),
      `坏样本 ${formatNumber(summary.bad)}`,
      "primary",
    ),
    metricCard("基准坏账率", formatRate(summary.bad_rate), "全样本基准", "risk"),
    metricCard("通过率", formatRate(summary.approval_rate), "accept + 默认通过", "good"),
    metricCard(
      "剩余坏账率",
      formatRate(summary.remaining_bad_rate),
      `剩余坏样本 ${formatNumber(summary.remaining_bad)}`,
      "risk",
    ),
    metricCard("坏账捕获率", formatRate(summary.bad_capture), "拒件 + 阻断 + 人工", "good"),
    metricCard("拒绝率", formatRate(summary.reject_rate), "拒绝规则", "neutral"),
    metricCard("人工复核率", formatRate(summary.manual_rate), "需要后续复核", "warn"),
    metricCard("风险下降", formatRate(summary.risk_reduction), "相对基准坏账率", "good"),
    metricCard(
      "未知标签",
      formatNumber(summary.unknown || 0),
      "未成熟或无法判定，已排除",
      "neutral",
    ),
  ].join("");
  renderCharts(result);
  renderNodeTable(result.node_metrics || []);
  const link = $("#report-link");
  link.href = `/api/v1/backtests/${state.lastRun.id}/report`;
  link.classList.remove("hidden");
  $("#approve-button").classList.remove("hidden");
}

function initChart(target, option) {
  if (!window.echarts) return;
  const node = document.getElementById(target);
  if (!node) return;
  const existing = state.charts[target];
  if (existing) existing.dispose();
  const chart = echarts.init(node);
  chart.setOption(option);
  state.charts[target] = chart;
}

function renderCharts(result) {
  const colors = ["#0e7c86", "#53b9b4", "#d4a145", "#b84e60", "#8899aa", "#24775b"];
  const decisions = result.charts?.decisions || [];
  initChart("decision-chart", {
    tooltip: { trigger: "item" },
    legend: { bottom: 0, textStyle: { fontSize: 10 } },
    series: [
      {
        type: "pie",
        radius: ["40%", "68%"],
        center: ["50%", "45%"],
        data: decisions.map((item) => ({ name: item.action, value: item.count })),
        label: { formatter: "{b}\n{d}%", fontSize: 10, color: "#5f7286" },
        itemStyle: { borderRadius: 5, borderColor: "#fff", borderWidth: 2 },
      },
    ],
    color: colors,
  });
  const nodes = result.charts?.nodes || [];
  initChart("node-chart", {
    tooltip: { trigger: "axis" },
    grid: { left: 42, right: 18, top: 16, bottom: 56 },
    xAxis: {
      type: "category",
      data: nodes.map((item) => item.tag || item.node_id),
      axisLabel: { rotate: 24, fontSize: 9, color: "#5f7084", width: 90, overflow: "truncate" },
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#5f7084", formatter: (v) => `${(v * 100).toFixed(0)}%` },
      splitLine: { lineStyle: { color: "#edf2f6" } },
    },
    series: [
      {
        type: "bar",
        name: "坏账率",
        data: nodes.map((item) => Number(item.risk || 0)),
        itemStyle: { color: "#238d99", borderRadius: [4, 4, 0, 0] },
      },
    ],
  });
  const cumulative = result.charts?.cumulative || [];
  initChart("cumulative-chart", {
    tooltip: { trigger: "axis" },
    grid: { left: 46, right: 18, top: 16, bottom: 50 },
    xAxis: {
      type: "category",
      data: cumulative.map((item) => item.tag || item.node_id),
      axisLabel: { rotate: 24, fontSize: 9, color: "#5f7084", width: 90, overflow: "truncate" },
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#5f7084", formatter: (v) => `${(v * 100).toFixed(0)}%` },
      splitLine: { lineStyle: { color: "#edf2f6" } },
    },
    series: [
      {
        type: "line",
        smooth: true,
        name: "累计坏账捕获",
        data: cumulative.map((item) => Number(item.cum_bad_capture || 0)),
        areaStyle: { color: "rgba(74, 167, 184, .15)" },
        lineStyle: { color: "#239da4", width: 2.5 },
        itemStyle: { color: "#239da4" },
      },
    ],
  });
  const monthly = result.charts?.monthly || [];
  initChart("monthly-chart", {
    tooltip: { trigger: "axis" },
    legend: { top: 0, textStyle: { fontSize: 10 } },
    grid: { left: 46, right: 18, top: 34, bottom: 45 },
    xAxis: {
      type: "category",
      data: monthly.map((item) => item.month),
      axisLabel: { color: "#5f7084", fontSize: 9 },
    },
    yAxis: {
      type: "value",
      max: 1,
      axisLabel: { color: "#5f7084", formatter: (v) => `${(v * 100).toFixed(0)}%` },
      splitLine: { lineStyle: { color: "#edf2f6" } },
    },
    series: [
      {
        type: "line",
        name: "通过率",
        smooth: true,
        data: monthly.map((item) => item.approval_rate),
        lineStyle: { color: "#24775b" },
      },
      {
        type: "line",
        name: "坏账率",
        smooth: true,
        data: monthly.map((item) => item.bad_rate),
        lineStyle: { color: "#b84e60" },
      },
    ],
  });
}

function renderNodeTable(nodes) {
  const rows = nodes
    .map(
      (item) => `
    <tr>
      <td>${escapeHtml(item.order)}</td>
      <td>${escapeHtml(item.node_id)}</td>
      <td>${escapeHtml(item.tag)}</td>
      <td><span class="action-badge ${actionClass(item.action)}">${escapeHtml(item.action)}</span></td>
      <td>${formatNumber(item.scope_total)}</td>
      <td>${formatNumber(item.matched_total)}</td>
      <td>${formatRate(item.risk)}</td>
      <td>${Number(item.lift || 0).toFixed(2)}</td>
      <td>${formatRate(item.bad_capture)}</td>
    </tr>
  `,
    )
    .join("");
  $("#node-table-wrap").innerHTML = `
    <table class="data-table">
      <thead><tr><th>顺序</th><th>节点</th><th>名称</th><th>动作</th><th>输入样本</th><th>命中样本</th><th>坏账率</th><th>lift</th><th>坏账捕获</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="9">暂无节点指标</td></tr>'}</tbody>
    </table>
  `;
}

function renderAgentMessages() {
  const container = $("#agent-messages");
  if (!state.messages.length) {
    container.innerHTML =
      '<div class="agent-empty">试试：“新增规则：人行征信评分低于 420 且 3 个月查询次数大于 3，拒绝”</div>';
    return;
  }
  container.innerHTML = state.messages
    .map((message) => {
      const proposal = message.payload?.proposal;
      const run = message.payload?.run;
      return `
      <div class="message ${message.role === "user" ? "user" : ""}">
        <div class="message-bubble">${escapeHtml(message.content)}</div>
        ${
          proposal
            ? `
          <div class="proposal-card">
            <strong>待确认变更</strong>
            <pre>${escapeHtml(JSON.stringify(proposal.operations, null, 2))}</pre>
            <div class="proposal-actions">
              <button class="button button-secondary" data-apply="${escapeHtml(proposal.id)}" data-run="false">应用提案</button>
              <button class="button button-primary" data-apply="${escapeHtml(proposal.id)}" data-run="true">应用并回测</button>
            </div>
          </div>
        `
            : ""
        }
        ${run ? `<div class="tiny muted" style="margin-top:5px">run ${escapeHtml(run.id)} · ${escapeHtml(run.status || "QUEUED")}</div>` : ""}
      </div>
    `;
    })
    .join("");
  container.querySelectorAll("[data-apply]").forEach((button) => {
    button.addEventListener("click", () =>
      applyProposal(button.dataset.apply, button.dataset.run === "true"),
    );
  });
  container.scrollTop = container.scrollHeight;
}

async function ensureSession() {
  if (state.session) return state.session;
  if (!state.draft) return null;
  state.session = await api("/api/v1/agent/sessions", {
    method: "POST",
    body: JSON.stringify({ draft_id: state.draft.id }),
  });
  state.messages = state.session.messages || [];
  return state.session;
}

async function sendAgentMessage(content) {
  if (!content.trim()) return;
  try {
    const session = await ensureSession();
    state.messages.push({ role: "user", content, payload: {} });
    renderAgentMessages();
    const response = await api(`/api/v1/agent/sessions/${session.id}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    });
    state.messages.push({
      role: "assistant",
      content: response.reply || "已完成。",
      payload: response,
    });
    renderAgentMessages();
    if (response.draft) setDraft(response.draft, false);
    if (response.run) {
      state.lastRun = response.run;
      await pollRun(response.run.id);
    }
  } catch (error) {
    state.messages.push({ role: "assistant", content: `操作失败：${error.message}`, payload: {} });
    renderAgentMessages();
  }
}

async function applyProposal(proposalId, runAfter) {
  try {
    const result = await api(`/api/v1/agent/proposals/${proposalId}/apply`, {
      method: "POST",
      body: JSON.stringify({ run_after: runAfter }),
    });
    setDraft(result.draft, false);
    state.messages.push({
      role: "assistant",
      content: runAfter ? "提案已应用，回测已提交。" : "提案已应用到草稿，请检查后运行回测。",
      payload: { run: result.run },
    });
    renderAgentMessages();
    if (result.run) {
      state.lastRun = result.run;
      await pollRun(result.run.id);
    }
  } catch (error) {
    setValidation(`应用提案失败：${error.message}`, "bad");
  }
}

function setDraft(draft, resetSelection = true) {
  state.draft = draft;
  if (resetSelection || !draft.nodes.some((node) => node.id === state.selectedId)) {
    state.selectedId = draft.nodes[0]?.id || null;
  }
  $("#draft-version").textContent = `v${draft.version}`;
  $("#draft-revision").textContent = `revision ${draft.revision}`;
  $("#draft-status").textContent = draft.status || "draft";
  $("#draft-select").value = draft.id;
  state.validatedRevision = null;
  populateFieldOptions();
  renderTree();
  fillNodeForm();
  updateDraftChrome();
}

function addNode() {
  if (!state.draft) return;
  const selected = state.selectedId ? nodeMap()[state.selectedId] : null;
  const parentId = selected && !["accept", "manual"].includes(selected.action) ? selected.id : null;
  const siblings = childrenOf(parentId);
  const maxOrder = Math.max(0, ...siblings.map((node) => Number(node.order || 0)));
  const node = {
    id: `n_${crypto.randomUUID().replaceAll("-", "").slice(0, 8)}`,
    parent_id: parentId,
    order: maxOrder + 10,
    action: "reject",
    tag: "新规则",
    condition: {},
    expr: null,
    reason_code: "",
    owner: "策略分析师",
    note: "",
  };
  state.draft.nodes.push(node);
  state.selectedId = node.id;
  renderTree();
  fillNodeForm();
  updateDraftChrome();
  setValidation("已新增本地节点，请填写规则并保存草稿。", "warn");
}

async function removeSelectedNode() {
  if (!state.selectedId) return;
  const node = nodeMap()[state.selectedId];
  if (!node) return;
  if (!window.confirm(`确认删除「${node.tag || node.id}」？子节点将上移到其父节点。`)) return;
  state.draft.nodes = state.draft.nodes
    .filter((item) => item.id !== node.id)
    .map((item) =>
      item.parent_id === node.id ? { ...item, parent_id: node.parent_id || null } : item,
    );
  state.selectedId = state.draft.nodes[0]?.id || null;
  await saveDraft();
  renderTree();
  fillNodeForm();
  updateDraftChrome();
}

async function applyNode() {
  if (!state.selectedId) return;
  try {
    const node = readNodeForm();
    replaceNode(node);
    await saveDraft();
    renderTree();
  } catch (error) {
    setValidation(error.message, "bad");
  }
}

function bindEvents() {
  $("#draft-select").addEventListener("change", async (event) => {
    try {
      const draft = await api(`/api/v1/policy-drafts/${event.target.value}`);
      setDraft(draft);
      state.session = null;
      state.messages = [];
      renderAgentMessages();
    } catch (error) {
      setValidation(`加载草稿失败：${error.message}`, "bad");
    }
  });
  $("#new-draft").addEventListener("click", async () => {
    try {
      const draft = await api("/api/v1/policy-drafts", {
        method: "POST",
        body: JSON.stringify({ name: "新策略草稿", version: "0.1.0", nodes: [] }),
      });
      state.drafts.unshift(draft);
      const select = $("#draft-select");
      const option = document.createElement("option");
      option.value = draft.id;
      option.textContent = `${draft.name} · ${draft.id}`;
      select.appendChild(option);
      setDraft(draft);
      state.session = null;
      state.messages = [];
      renderAgentMessages();
    } catch (error) {
      setValidation(`新建草稿失败：${error.message}`, "bad");
    }
  });
  $("#validate-button").addEventListener("click", validateDraft);
  $("#save-button").addEventListener("click", saveDraft);
  $("#freeze-button").addEventListener("click", async () => {
    if (!state.draft) return;
    try {
      const version = await api(`/api/v1/policy-drafts/${state.draft.id}/freeze`, {
        method: "POST",
        body: JSON.stringify({ revision: state.draft.revision }),
      });
      const fresh = await api(`/api/v1/policy-drafts/${state.draft.id}`);
      setDraft(fresh, false);
      setValidation(
        `已冻结版本 ${version.id}，策略哈希 ${version.spec_hash.slice(0, 12)}…。`,
        "ok",
      );
    } catch (error) {
      setValidation(`冻结失败：${error.message}`, "bad");
    }
  });
  $("#run-button").addEventListener("click", startBacktest);
  $("#add-node").addEventListener("click", addNode);
  $("#apply-node").addEventListener("click", applyNode);
  $("#delete-node").addEventListener("click", removeSelectedNode);
  $("#select-parent").addEventListener("click", async () => {
    if (!state.selectedId) return;
    const node = nodeMap()[state.selectedId];
    node.parent_id = null;
    await saveDraft();
    renderTree();
    fillNodeForm();
  });
  $("#condition-field").addEventListener("change", syncConditionJSON);
  $("#condition-operator").addEventListener("change", syncConditionJSON);
  $("#condition-value").addEventListener("input", syncConditionJSON);
  $("#agent-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#agent-input");
    const content = input.value;
    input.value = "";
    await sendAgentMessage(content);
  });
  document.querySelectorAll("[data-prompt]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = $("#agent-input");
      input.value = button.dataset.prompt || "";
      input.focus();
    });
  });
  $("#refresh-results").addEventListener("click", async () => {
    if (state.lastRun?.id) await pollRun(state.lastRun.id);
  });
  $("#approve-button").addEventListener("click", async () => {
    if (!state.lastRun?.id) return;
    const reviewer = window.prompt("审批人", "策略审批人");
    if (!reviewer) return;
    const comment = window.prompt("审批意见", "回测指标与规则口径已复核。") || "";
    try {
      await api(`/api/v1/backtests/${state.lastRun.id}/approve`, {
        method: "POST",
        body: JSON.stringify({ reviewer, decision: "approved", comment }),
      });
      setRunStatus("APPROVED · 审批记录已保存", "ok");
      setValidation(`已记录 ${reviewer} 的审批意见。`, "ok");
    } catch (error) {
      setValidation(`审批失败：${error.message}`, "bad");
    }
  });
  window.addEventListener("resize", () =>
    Object.values(state.charts).forEach((chart) => chart.resize()),
  );
}

function syncConditionJSON() {
  const json = $("#condition-json");
  if (!json) return;
  json.value = JSON.stringify(simpleConditionFromForm(), null, 2);
}

async function bootstrap() {
  bindEvents();
  try {
    const sampleResponse = await api("/api/v1/samples");
    state.profile = sampleResponse.samples?.[0]?.profile || null;
    if (state.profile) {
      setStatus(
        `样本 ${formatNumber(state.profile.rows)} 行 · 坏率 ${formatRate(state.profile.bad_rate)}`,
        "ok",
      );
      updateSampleProfile();
    }
    const fieldsResponse = await api("/api/v1/samples/risk_test_wide/fields");
    state.fields = fieldsResponse.fields || [];
    state.quality = fieldsResponse.quality || null;
    populateFieldOptions();
    updateSampleProfile();
    const draftsResponse = await api("/api/v1/policy-drafts");
    state.drafts = draftsResponse.drafts || [];
    const select = $("#draft-select");
    select.innerHTML = state.drafts
      .map(
        (draft) =>
          `<option value="${escapeHtml(draft.id)}">${escapeHtml(draft.name)} · ${escapeHtml(draft.id)}</option>`,
      )
      .join("");
    if (state.drafts.length) {
      const draft = await api(`/api/v1/policy-drafts/${state.drafts[0].id}`);
      setDraft(draft);
    } else {
      setStatus("没有可用草稿", "warn");
    }
  } catch (error) {
    setStatus("工作台初始化失败", "warn");
    setValidation(`初始化失败：${error.message}`, "bad");
  }
}

bootstrap();
