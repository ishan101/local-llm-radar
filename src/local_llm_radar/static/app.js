"use strict";

const STATUSES = ["online", "offline", "unauthorized", "unsupported"];
const numberFormat = new Intl.NumberFormat();

const state = {
  dashboard: null,
  filter: "",
  selectedModel: "",
  requestId: 0,
  suggestionId: 0,
  autoTimer: null,
};

function byId(id) {
  return document.getElementById(id);
}

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined && text !== null) {
    node.textContent = String(text);
  }
  return node;
}

function clear(node) {
  node.replaceChildren();
}

function formatNumber(value) {
  return typeof value === "number" && Number.isFinite(value)
    ? numberFormat.format(value)
    : "—";
}

function formatBytes(value) {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
    return null;
  }
  const gb = value / 1_000_000_000;
  return gb >= 1 ? `${gb.toFixed(1)} GB` : `${Math.round(value / 1_000_000)} MB`;
}

function formatLatency(value) {
  return typeof value === "number" && Number.isFinite(value)
    ? `${value.toFixed(1)} ms`
    : "—";
}

function statusLabel(status) {
  return STATUSES.includes(status)
    ? status.charAt(0).toUpperCase() + status.slice(1)
    : "Unknown";
}

function timeNode(iso, fallback) {
  if (typeof iso !== "string" || !iso) {
    return document.createTextNode(fallback);
  }
  const time = make("time", null, iso);
  time.dateTime = iso;
  time.title = `${iso} (UTC)`;
  return time;
}

function modelMeta(model) {
  const parts = [];
  if (model.parameter_size) {
    parts.push(model.parameter_size);
  }
  if (model.quantization) {
    parts.push(model.quantization);
  }
  const size = formatBytes(model.size_bytes);
  if (size) {
    parts.push(size);
  }
  return parts.join(" · ");
}

async function fetchJSON(url) {
  const response = await fetch(url, {
    headers: { Accept: "application/json" },
    cache: "no-store",
    credentials: "same-origin",
  });
  if (!response.ok) {
    let detail = "";
    try {
      const body = await response.json();
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch (_) {
      detail = "";
    }
    throw new Error(detail || `Request failed with HTTP ${response.status}`);
  }
  return response.json();
}

function setBusy(busy) {
  const button = byId("refresh-button");
  button.disabled = busy;
  button.setAttribute("aria-busy", String(busy));
  byId("nodes").setAttribute("aria-busy", String(busy));
}

function showError(message) {
  byId("error-detail").textContent = message;
  byId("error-banner").hidden = false;
}

function hideError() {
  byId("error-banner").hidden = true;
  byId("error-detail").textContent = "";
}

function scheduleAutoRefresh() {
  if (state.autoTimer !== null) {
    clearTimeout(state.autoTimer);
    state.autoTimer = null;
  }
  if (!byId("auto-refresh").checked) {
    return;
  }
  const seconds = Number(byId("refresh-interval").value) || 20;
  state.autoTimer = setTimeout(() => {
    if (document.hidden) {
      scheduleAutoRefresh();
      return;
    }
    loadDashboard(false);
  }, seconds * 1000);
}

async function loadDashboard(force) {
  const requestId = ++state.requestId;
  setBusy(true);
  try {
    const url = force ? "/api/dashboard?refresh=1" : "/api/dashboard";
    const data = await fetchJSON(url);
    if (requestId !== state.requestId) {
      return;
    }
    hideError();
    renderDashboard(data);
  } catch (error) {
    if (requestId !== state.requestId) {
      return;
    }
    showError(error instanceof Error ? error.message : "Unknown request failure.");
  } finally {
    if (requestId === state.requestId) {
      setBusy(false);
      scheduleAutoRefresh();
    }
  }
}

function renderDashboard(data) {
  const firstLoad = state.dashboard === null;
  state.dashboard = data;

  const demo = Boolean(data.demo);
  byId("demo-badge").hidden = !demo;
  byId("footer-mode").textContent = demo
    ? "DEMO · simulated data, no network probes"
    : "LIVE · configured local nodes";
  document.body.classList.toggle("is-demo", demo);

  const summary = data.summary || {};
  byId("count-online").textContent = formatNumber(summary.online);
  byId("count-offline").textContent = formatNumber(summary.offline);
  byId("count-unauthorized").textContent = formatNumber(summary.unauthorized);
  byId("count-unsupported").textContent = formatNumber(summary.unsupported);
  byId("count-models").textContent = formatNumber(summary.models);
  byId("count-loaded").textContent = formatNumber(summary.loaded_models);
  byId("count-gpu").textContent = formatNumber(summary.gpu_nodes);
  byId("version").textContent = data.version || "0.1.0";

  const updated = byId("updated");
  if (typeof data.generated_at === "string") {
    updated.textContent = `Last check ${data.generated_at}`;
    updated.title = `${data.generated_at} (UTC)`;
  }

  if (firstLoad) {
    configureInterval(data.refresh_interval_seconds);
  }
  renderNodes(data);
  const modelChanged = updateModelSelect(data);
  markSelectedChips();
  applyFilter();
  if (modelChanged || state.selectedModel) {
    fetchSuggestion();
  }
}

function configureInterval(seconds) {
  const select = byId("refresh-interval");
  const value = String(seconds || 20);
  if (!Array.from(select.options).some((option) => option.value === value)) {
    const option = make("option", null, `${value} s`);
    option.value = value;
    select.append(option);
  }
  select.value = value;
}

function renderNodes(data) {
  const container = byId("nodes");
  clear(container);
  const nodes = Array.isArray(data.nodes) ? data.nodes : [];

  for (const node of nodes) {
    container.append(buildNodeCard(node, data));
  }

  const summary = data.summary || {};
  byId("node-summary").textContent =
    `${summary.online || 0} of ${summary.total || nodes.length} online · ` +
    `${summary.models || 0} unique model names`;
  markSelectedChips();
}

function buildNodeCard(node, dashboard) {
  const status = STATUSES.includes(node.status) ? node.status : "unsupported";
  const card = make("article", `node-card status-${status}`);
  const modelNames = Array.isArray(node.models)
    ? node.models.map((model) => String(model.name || ""))
    : [];
  card.dataset.models = modelNames.join("\n").toLowerCase();

  const head = make("div", "node-head");
  const identity = make("div");
  identity.append(make("h3", "node-name", node.name));
  const url = make("p", "node-url");
  const urlCode = make("code", null, node.base_url);
  url.append(urlCode);
  identity.append(url);
  const badge = make("span", "status-badge", statusLabel(status));
  head.append(identity, badge);
  card.append(head);

  if (node.error) {
    card.append(make("p", "node-error", node.error));
  }

  const metrics = make("dl", "metric-grid");
  metrics.append(
    metric("Latency", formatLatency(node.latency_ms), dashboard.latency_note),
    metric("Last success", timeNode(node.last_success_at, "Never")),
    metric("Checked", timeNode(node.checked_at, "Unknown")),
  );
  card.append(metrics);

  card.append(buildModelsSection(node));
  card.append(buildGpuSection(node));

  if (Array.isArray(node.notices) && node.notices.length > 0) {
    const notices = make("ul", "notices");
    for (const notice of node.notices) {
      notices.append(make("li", null, notice));
    }
    card.append(notices);
  }

  const footer = make("div", "node-footer");
  const type = make("span", null, node.type);
  const auth = node.auth || {};
  let authText = "auth: none";
  if (auth.mode === "bearer_env") {
    authText = `auth: env ${auth.env_var} (${auth.configured ? "set" : "not set"})`;
  }
  const authSpan = make("span", null, authText);
  footer.append(type, authSpan);
  card.append(footer);

  return card;
}

function metric(label, value, title) {
  const wrapper = make("div", "metric");
  wrapper.append(make("dt", null, label));
  const dd = make("dd");
  dd.append(value);
  if (title) {
    dd.title = title;
  }
  wrapper.append(dd);
  return wrapper;
}

function buildModelsSection(node) {
  const section = make("div", "node-section");
  const models = Array.isArray(node.models) ? node.models : [];
  section.append(make("h4", null, `Available models (${models.length})`));

  if (models.length === 0) {
    section.append(
      make(
        "p",
        "muted-line",
        node.status === "online" ? "No models reported." : "No inventory available.",
      ),
    );
  } else {
    const list = make("ul", "chips");
    for (const model of models) {
      const name = String(model.name || "");
      const chip = make("button", "model-chip");
      chip.type = "button";
      chip.dataset.model = name;
      chip.append(make("span", null, name));
      const meta = modelMeta(model);
      if (meta) {
        chip.append(make("span", "chip-meta", meta));
      }
      chip.title = `Show node suggestion for ${name}`;
      chip.addEventListener("click", () => selectModel(name));
      const item = make("li");
      item.append(chip);
      list.append(item);
    }
    section.append(list);
  }

  const loadedHeading = make(
    "h4",
    null,
    Array.isArray(node.loaded_models)
      ? `Loaded in memory (${node.loaded_models.length})`
      : "Loaded in memory",
  );
  section.append(loadedHeading);

  if (!node.loaded_supported) {
    section.append(
      make("p", "muted-line", "Loaded status is unavailable for this node."),
    );
  } else if (!Array.isArray(node.loaded_models) || node.loaded_models.length === 0) {
    section.append(make("p", "muted-line", "None reported."));
  } else {
    const list = make("ul", "chips");
    for (const model of node.loaded_models) {
      const item = make("li");
      const name = String(model.name || "");
      const chip = make("span", "model-chip is-loaded", name);
      chip.dataset.model = name;
      item.append(chip);
      list.append(item);
    }
    section.append(list);
  }

  return section;
}

function buildGpuSection(node) {
  const section = make("div", "node-section");
  section.append(make("h4", null, "GPU memory"));

  const gpu = node.gpu;
  if (!gpu) {
    section.append(make("p", "muted-line", "No GPU agent configured for this node."));
    return section;
  }
  if (!gpu.available) {
    section.append(
      make("p", "muted-line", `Unknown — ${gpu.error || "GPU agent data unavailable"}.`),
    );
    return section;
  }

  const total = Number(gpu.total_memory_mb) || 0;
  const used = Number(gpu.used_memory_mb) || 0;
  const free = Number(gpu.free_memory_mb) || 0;
  const line = make("div", "gpu-line");
  const usedText = make("span");
  usedText.append(
    document.createTextNode("Used "),
    make("strong", null, `${formatNumber(used)} MB`),
    document.createTextNode(` of ${formatNumber(total)} MB`),
  );
  line.append(usedText, make("span", null, `${formatNumber(free)} MB free`));
  section.append(line);

  const bar = make("progress");
  bar.max = total;
  bar.value = Math.min(used, total);
  bar.setAttribute("aria-label", `GPU memory used on ${node.name}`);
  bar.setAttribute(
    "aria-valuetext",
    `${formatNumber(used)} of ${formatNumber(total)} MB used, ${formatNumber(free)} MB free`,
  );
  section.append(bar);

  if (Array.isArray(gpu.gpus) && gpu.gpus.length > 0) {
    const details = make("details", "gpu-details");
    details.append(make("summary", null, "Per-GPU details"));
    const list = make("ul");
    for (const item of gpu.gpus) {
      list.append(
        make(
          "li",
          null,
          `${item.name || "GPU"} · ${formatNumber(item.used_memory_mb)} / ` +
            `${formatNumber(item.total_memory_mb)} MB used`,
        ),
      );
    }
    details.append(list);
    section.append(details);
  }

  const sourceLabel = gpu.source === "demo" ? "simulated" : "nvidia-smi totals";
  const source = make("p", "muted-line", `Source: ${gpu.source || "agent"} · ${sourceLabel}.`);
  section.append(source);
  return section;
}

function updateModelSelect(data) {
  const select = byId("suggestion-model");
  const models = Array.isArray(data.models) ? data.models : [];
  const previous = state.selectedModel;
  clear(select);

  if (models.length === 0) {
    const option = make("option", null, "No models available");
    option.value = "";
    select.append(option);
    select.disabled = true;
    state.selectedModel = "";
    return previous !== "";
  }

  select.disabled = false;
  for (const model of models) {
    const count = Array.isArray(model.nodes) ? model.nodes.length : 0;
    const loaded = Array.isArray(model.loaded_on) ? model.loaded_on.length : 0;
    const suffix = `${count} node${count === 1 ? "" : "s"}${loaded ? `, ${loaded} loaded` : ""}`;
    const option = make("option", null, `${model.name} (${suffix})`);
    option.value = model.name;
    select.append(option);
  }

  const match = models.find(
    (model) => String(model.name).toLowerCase() === previous.toLowerCase(),
  );
  const defaultModel = models.reduce((best, model) => {
    if (!best) {
      return model;
    }
    const count = Array.isArray(model.nodes) ? model.nodes.length : 0;
    const bestCount = Array.isArray(best.nodes) ? best.nodes.length : 0;
    return count > bestCount ? model : best;
  }, null);
  const next = match ? match.name : (defaultModel || models[0]).name;
  select.value = next;
  state.selectedModel = next;
  return next !== previous;
}

function markSelectedChips() {
  const selected = state.selectedModel.toLowerCase();
  document.querySelectorAll("button.model-chip[data-model]").forEach((chip) => {
    const pressed = chip.dataset.model.toLowerCase() === selected;
    chip.setAttribute("aria-pressed", String(pressed));
  });
}

function selectModel(model) {
  state.selectedModel = model;
  const select = byId("suggestion-model");
  const match = Array.from(select.options).find((option) => option.value === model);
  if (match) {
    select.value = model;
  }
  markSelectedChips();
  fetchSuggestion();
}

function applyFilter() {
  const query = state.filter.trim().toLowerCase();
  const cards = Array.from(document.querySelectorAll(".node-card"));
  let visible = 0;

  for (const card of cards) {
    const matches = query === "" || (card.dataset.models || "").includes(query);
    card.classList.toggle("filtered-out", !matches);
    if (matches) {
      visible += 1;
    }
    card.querySelectorAll(".model-chip[data-model]").forEach((chip) => {
      const chipMatches =
        query === "" || chip.dataset.model.toLowerCase().includes(query);
      chip.classList.toggle("filtered-out", !chipMatches);
    });
  }

  const total = cards.length;
  const online = state.dashboard?.summary?.online || 0;
  byId("node-summary").textContent =
    `${online} of ${state.dashboard?.summary?.total || total} online · ` +
    `${visible} of ${total} node${total === 1 ? "" : "s"} shown` +
    (query ? ` · filter “${state.filter.trim()}”` : "");
  byId("nodes-empty").hidden = visible !== 0 || total === 0;
}

async function fetchSuggestion() {
  const model = state.selectedModel;
  const body = byId("suggestion-body");
  const panel = byId("suggestion-panel");

  if (!model) {
    clear(body);
    body.append(
      make("p", "empty-state", "Select a model to see which online nodes advertise it."),
    );
    return;
  }

  const suggestionId = ++state.suggestionId;
  panel.setAttribute("aria-busy", "true");
  try {
    const data = await fetchJSON(`/api/suggestions?model=${encodeURIComponent(model)}`);
    if (suggestionId !== state.suggestionId) {
      return;
    }
    renderSuggestion(data);
  } catch (error) {
    if (suggestionId !== state.suggestionId) {
      return;
    }
    clear(body);
    body.append(
      make(
        "p",
        "node-error",
        `Could not load a suggestion: ${
          error instanceof Error ? error.message : "unknown error"
        }`,
      ),
    );
  } finally {
    if (suggestionId === state.suggestionId) {
      panel.setAttribute("aria-busy", "false");
    }
  }
}

function renderSuggestion(data) {
  const body = byId("suggestion-body");
  clear(body);
  body.append(make("p", "suggestion-rule", data.rule));

  const candidates = Array.isArray(data.candidates) ? data.candidates : [];
  if (candidates.length === 0) {
    body.append(
      make(
        "p",
        "empty-state",
        `No online node currently advertises “${data.selected_model}”.`,
      ),
    );
  } else {
    const list = make("ol", "suggestion-candidates");
    for (const candidate of candidates) {
      list.append(buildCandidate(candidate));
    }
    body.append(list);
  }

  body.append(make("p", "disclaimer", data.disclaimer));
  body.append(
    make(
      "p",
      "muted-line",
      "Based only on configured node metadata and the latest health check. No inference benchmark was run.",
    ),
  );
}

function buildCandidate(candidate) {
  const item = make("li", "candidate");
  item.append(make("span", "candidate-rank", String(candidate.rank)));

  const content = make("div");
  const head = make("div", "candidate-head");
  head.append(make("h3", null, candidate.name));
  if (candidate.loaded) {
    head.append(make("span", "mini-tag", "loaded"));
  }
  content.append(head);

  const meta = make("p", "candidate-meta");
  const free = document.createElement("span");
  free.append(document.createTextNode("Free VRAM "));
  free.append(
    make(
      "strong",
      null,
      candidate.free_vram_known
        ? `${formatNumber(candidate.free_vram_mb)} MB`
        : "unknown",
    ),
  );
  const latency = document.createElement("span");
  latency.append(document.createTextNode("Latency "));
  latency.append(make("strong", null, formatLatency(candidate.latency_ms)));
  meta.append(free, latency);
  content.append(meta);

  const reasons = make("ul", "candidate-reasons");
  for (const reason of candidate.reasons || []) {
    reasons.append(make("li", null, reason));
  }
  content.append(reasons);
  item.append(content);
  return item;
}

function init() {
  byId("refresh-button").addEventListener("click", () => loadDashboard(true));

  byId("auto-refresh").addEventListener("change", () => {
    scheduleAutoRefresh();
    if (byId("auto-refresh").checked && state.dashboard === null) {
      loadDashboard(false);
    }
  });

  byId("refresh-interval").addEventListener("change", scheduleAutoRefresh);

  byId("model-filter").addEventListener("input", (event) => {
    state.filter = event.target.value;
    applyFilter();
  });

  byId("suggestion-model").addEventListener("change", (event) => {
    const value = event.target.value;
    if (!value) {
      state.selectedModel = "";
      markSelectedChips();
      fetchSuggestion();
      return;
    }
    selectModel(value);
  });

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      scheduleAutoRefresh();
    }
  });

  loadDashboard(false);
}

init();
