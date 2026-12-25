/* BUILDUP app shell: status, navigation, settings dialog, toasts and modals. */

import { api } from "buildup-api";
import { createDailyController } from "./daily.js";
import { createGoalsController } from "./goals.js";
import { createCoachController } from "./coach.js";
import {
  escapeHTML,
  fmtNumber,
  fmtPace,
  formatTime,
  initialsFor,
} from "./utils.js";

const $ = (selector) => document.querySelector(selector);

const els = {
  viewDaily: $("#view-daily"),
  viewGoals: $("#view-goals"),
  viewCoach: $("#view-coach"),
  topbarContext: $("#topbarContext"),
  syncState: $("#syncState"),
  refreshBtn: $("#refreshBtn"),
  settingsBtn: $("#settingsBtn"),
  athleteCard: $("#athleteCard"),
  sidebarName: $("#sidebarName"),
  sidebarMeta: $("#sidebarMeta"),
  sidebarAvatar: $("#sidebarAvatar"),
  toastStack: $("#toastStack"),
  settingsDialog: $("#settingsDialog"),
  settingsForm: $("#settingsForm"),
  settingsConnection: $("#settingsConnection"),
  settingsApiKey: $("#settingsApiKey"),
  toggleApiKeyBtn: $("#toggleApiKeyBtn"),
  settingsAthleteId: $("#settingsAthleteId"),
  settingsApiBase: $("#settingsApiBase"),
  settingsTestResult: $("#settingsTestResult"),
  settingsError: $("#settingsError"),
  settingsProfile: $("#settingsProfile"),
  testConnectionBtn: $("#testConnectionBtn"),
  saveSettingsBtn: $("#saveSettingsBtn"),
};

const state = {
  status: null,
  statusError: null,
  connection: "loading",
  connectionError: null,
  syncAt: null,
  athlete: null,
  view: "daily",
};

let daily = null;
let goals = null;
let coach = null;
let refreshBusy = false;
let testingConnection = false;
let savingSettings = false;

// --- Toast ----------------------------------------------------------------

function toast(message, type = "info", { duration = 3600 } = {}) {
  const icons = {
    success: "i-check-circle",
    error: "i-alert",
    info: "i-info",
  };
  const node = document.createElement("div");
  node.className = `toast toast--${["success", "error", "info"].includes(type) ? type : "info"}`;
  node.setAttribute("role", type === "error" ? "alert" : "status");
  node.innerHTML = `
    <span class="toast-icon"><svg class="icon"><use href="#${icons[type] || "i-info"}"></use></svg></span>
    <span class="toast-copy">${escapeHTML(message)}</span>
    <button class="toast-close" type="button" aria-label="关闭提示"><svg class="icon"><use href="#i-close"></use></svg></button>
  `;
  const remove = () => {
    if (!node.isConnected) return;
    node.classList.add("is-leaving");
    setTimeout(() => node.remove(), 220);
  };
  node.querySelector(".toast-close")?.addEventListener("click", remove);
  els.toastStack.appendChild(node);
  while (els.toastStack.children.length > 4) {
    els.toastStack.firstElementChild?.remove();
  }
  if (duration > 0) {
    setTimeout(remove, duration);
  }
}

// --- Shell rendering -------------------------------------------------------

function setConnection(status, error = null) {
  state.connection = status;
  if (status === "error") {
    state.connectionError = error || null;
  } else {
    state.connectionError = null;
  }
  if (status === "connected") state.syncAt = new Date();
  if (status === "unconfigured") state.syncAt = null;
  refreshShell();
}

function applyAthlete(athlete) {
  if (athlete && typeof athlete === "object" && athlete.name) {
    state.athlete = athlete;
    refreshShell();
  }
}

function sidebarMetaInfo() {
  switch (state.connection) {
    case "connected":
      return { dot: "is-ok", text: "intervals.icu · 已连接" };
    case "loading":
      return { dot: "is-loading", text: "intervals.icu · 同步中" };
    case "error":
      return { dot: "is-error", text: "intervals.icu · 连接异常" };
    case "unconfigured":
      return {
        dot: "is-idle",
        text: state.status?.configError ? "连接配置需检查" : "尚未配置 API Key",
      };
    default:
      return { dot: "is-idle", text: "等待连接" };
  }
}

function syncInfo() {
  switch (state.connection) {
    case "connected":
      return { tone: "is-ok", text: `已同步 ${formatTime(state.syncAt || new Date())}` };
    case "loading":
      return { tone: "is-loading", text: "正在同步…" };
    case "error":
      return { tone: "is-error", text: "同步失败" };
    case "unconfigured":
      return { tone: "is-idle", text: "未连接" };
    default:
      return { tone: "is-loading", text: "正在初始化" };
  }
}

function updateNav() {
  document.querySelectorAll("[data-view]").forEach((button) => {
    const active = button.dataset.view === state.view;
    button.classList.toggle("is-active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  els.viewDaily.hidden = state.view !== "daily";
  els.viewGoals.hidden = state.view !== "goals";
  els.viewCoach.hidden = state.view !== "coach";
  const contextLabels = {
    daily: "DAILY DEBRIEF",
    goals: "LONG GAME",
    coach: "COACH LAB",
  };
  const pageTitles = {
    daily: "每日复盘 · BUILDUP",
    goals: "长线目标 · BUILDUP",
    coach: "教练中心 · BUILDUP",
  };
  els.topbarContext.textContent = contextLabels[state.view] || "DAILY DEBRIEF";
  document.title = pageTitles[state.view] || "每日复盘 · BUILDUP";
}

function refreshShell() {
  updateNav();
  const sync = syncInfo();
  els.syncState.className = `sync-state ${sync.tone}`;
  els.syncState.innerHTML = `<i class="status-dot"></i><span>${escapeHTML(sync.text)}</span>`;

  const meta = sidebarMetaInfo();
  let name = state.athlete?.name;
  if (!name) {
    if (state.connection === "loading") name = "正在同步…";
    else if (state.connection === "error") name = "连接异常";
    else if (state.connection === "connected") name = "已连接";
    else name = "等待连接";
  }
  els.sidebarName.textContent = name;
  els.sidebarAvatar.textContent = state.athlete ? initialsFor(state.athlete.name) : "BU";
  elSidebarMeta(meta);

  if (els.settingsDialog.open) {
    renderSettingsConnection();
    renderSettingsProfile();
  }
}

function elSidebarMeta(meta) {
  const dot = els.sidebarMeta.querySelector(".status-dot");
  const text = els.sidebarMeta.querySelector("span");
  if (dot) dot.className = `status-dot ${meta.dot}`.trim();
  if (text) text.textContent = meta.text;
}

// --- Navigation ------------------------------------------------------------

function viewFromHash() {
  if (location.hash === "#goals") return "goals";
  if (location.hash === "#coach") return "coach";
  return "daily";
}

async function switchView(view, { initial = false, updateHash = true } = {}) {
  const target = ["daily", "goals", "coach"].includes(view) ? view : "daily";
  if (!initial && state.view === target) {
    window.scrollTo({ top: 0, behavior: "auto" });
    return;
  }
  if (!initial && state.view === "daily" && target !== "daily") {
    const saved = await daily.flush();
    if (!saved) {
      toast("复盘尚未保存成功，请手动保存后再切换页面。", "error");
      return;
    }
    daily.onHide?.();
  }
  state.view = target;
  updateNav();
  if (updateHash) {
    const nextHash = `#${target}`;
    if (location.hash !== nextHash) history.replaceState(null, "", nextHash);
  }
  refreshShell();
  window.scrollTo({ top: 0, behavior: "auto" });
  try {
    if (target === "daily") await daily.show();
    else if (target === "goals") await goals.show();
    else await coach.show();
  } catch (error) {
    toast(error?.message || "页面加载失败，请刷新后重试。", "error");
  }
}

async function handleRefresh() {
  if (refreshBusy) return;
  refreshBusy = true;
  els.refreshBtn.disabled = true;
  els.refreshBtn.classList.add("is-spinning");
  try {
    if (state.view === "daily") await daily.refresh();
    else if (state.view === "goals") await goals.refresh();
    else await coach.refresh();
  } catch (error) {
    toast(error?.message || "刷新失败，请稍后重试。", "error");
  } finally {
    refreshBusy = false;
    els.refreshBtn.disabled = false;
    els.refreshBtn.classList.remove("is-spinning");
  }
}

// --- Settings dialog -------------------------------------------------------

function hideSettingsMessages() {
  els.settingsError.hidden = true;
  els.settingsError.textContent = "";
  els.settingsTestResult.hidden = true;
  els.settingsTestResult.textContent = "";
  els.settingsTestResult.className = "test-result";
}

function showSettingsError(message) {
  els.settingsError.textContent = message;
  els.settingsError.hidden = false;
}

function showTestResult(kind, message) {
  const icons = {
    success: "i-check-circle",
    error: "i-alert",
    loading: "i-refresh",
  };
  els.settingsTestResult.className = `test-result is-${kind}`;
  els.settingsTestResult.hidden = false;
  els.settingsTestResult.innerHTML = `<svg class="icon"><use href="#${icons[kind] || "i-info"}"></use></svg><span>${escapeHTML(
    message
  )}</span>`;
}

function resetApiKeyVisibility() {
  els.settingsApiKey.type = "password";
  const use = els.toggleApiKeyBtn.querySelector("use");
  if (use) use.setAttribute("href", "#i-eye");
  els.toggleApiKeyBtn.setAttribute("aria-label", "显示 API Key");
}

function populateSettingsForm() {
  const status = state.status || {};
  els.settingsApiKey.value = "";
  els.settingsApiKey.placeholder = status.apiKeySet
    ? `已保存 ${status.apiKeyMasked || "••••••••"} · 留空保持不变`
    : "粘贴你的 intervals.icu API Key";
  els.settingsAthleteId.value = status.athleteId || "0";
  els.settingsApiBase.value = status.apiBase || "https://intervals.icu/api/v1";
  resetApiKeyVisibility();
}

function renderSettingsConnection() {
  const status = state.status || {};
  const conn = state.connection;
  let cardClass = "";
  let dot = "is-idle";
  let title = "尚未连接 intervals.icu";
  let description =
    status.configError ||
    "填写 API Key 与 Athlete ID 后即可同步计划、训练、恢复与赛事数据。";

  if (conn === "connected") {
    cardClass = "is-ok";
    dot = "is-ok";
    title = `已连接${state.athlete?.name ? ` · ${state.athlete.name}` : ""}`;
    description = "最近一次同步成功。训练、恢复与赛事数据已加载到当前页面。";
  } else if (conn === "loading") {
    dot = "is-loading";
    title = "正在同步数据…";
    description = "配置已生效，正在从 intervals.icu 读取数据。";
  } else if (conn === "error") {
    cardClass = "is-error";
    dot = "is-error";
    title = "连接异常";
    description = state.connectionError?.message || "无法访问 intervals.icu，请检查网络或连接设置。";
  } else if (status.configured) {
    dot = "is-loading";
    title = "配置已保存，等待同步";
    description = "连接配置已就绪，打开数据页后会自动同步。";
  }

  const keyChip = `<span class="meta-chip">Key <b>${escapeHTML(
    status.apiKeySet ? status.apiKeyMasked || "已保存" : "未设置"
  )}</b></span>`;
  const athleteChip = `<span class="meta-chip">Athlete ID <b>${escapeHTML(
    status.athleteId || "0"
  )}</b></span>`;
  const baseChip = `<span class="meta-chip">API Base <b>${escapeHTML(
    status.apiBase || "https://intervals.icu/api/v1"
  )}</b></span>`;
  els.settingsConnection.className = `connection-card ${cardClass}`.trim();
  els.settingsConnection.innerHTML = `
    <div class="connection-head">
      <span class="status-dot status-dot--large ${dot}"></span>
      <div>
        <strong>${escapeHTML(title)}</strong>
        <p>${escapeHTML(description)}</p>
      </div>
    </div>
    <div class="connection-meta">${keyChip}${athleteChip}${baseChip}</div>
  `;
}

function zoneChips(values, names, suffix) {
  if (!Array.isArray(values) || !values.length) return "";
  return values
    .map((value, index) => {
      const numeric = Number(value);
      if (!Number.isFinite(numeric)) return "";
      const name =
        Array.isArray(names) && names[index] ? String(names[index]) : `Z${index + 1}`;
      const bound = numeric >= 900 ? "∞" : `${Math.round(numeric)}`;
      return `<span class="zone-chip">${escapeHTML(name)} ≤ ${escapeHTML(bound)}${escapeHTML(
        suffix
      )}</span>`;
    })
    .join("");
}

function renderSettingsProfile() {
  const athlete = state.athlete;
  if (!athlete) {
    els.settingsProfile.innerHTML =
      '<p class="profile-empty">保存并同步后，这里会显示运动员档案、FTP / 阈值与训练区间。</p>';
    return;
  }
  const cells = [
    ["当前 FTP", athlete.ftp != null ? `${Math.round(athlete.ftp)} W` : "--"],
    ["阈值心率 LTHR", athlete.lthr != null ? `${Math.round(athlete.lthr)} bpm` : "--"],
    [
      "阈值配速",
      athlete.thresholdPaceSecs != null ? `${fmtPace(athlete.thresholdPaceSecs)} /km` : "--",
    ],
    ["最大心率", athlete.maxHr != null ? `${Math.round(athlete.maxHr)} bpm` : "--"],
    ["体重", athlete.weight != null ? `${fmtNumber(athlete.weight, 1)} kg` : "--"],
    ["静息心率", athlete.restingHR != null ? `${Math.round(athlete.restingHR)} bpm` : "--"],
  ]
    .map(
      ([label, value]) =>
        `<div class="profile-cell"><span>${escapeHTML(label)}</span><strong>${escapeHTML(
          value
        )}</strong></div>`
    )
    .join("");

  const power = zoneChips(athlete.powerZones, athlete.powerZoneNames, "%");
  const hr = zoneChips(athlete.hrZones, athlete.hrZoneNames, " bpm");
  const zoneDetails =
    power || hr
      ? `
        <details class="zone-details">
          <summary>查看功率 / 心率区间</summary>
          ${
            power
              ? `<div class="zone-group"><span class="zone-group-label">功率区间（% FTP）</span><div class="zone-row">${power}</div></div>`
              : ""
          }
          ${
            hr
              ? `<div class="zone-group"><span class="zone-group-label">心率区间（bpm）</span><div class="zone-row">${hr}</div></div>`
              : ""
          }
        </details>
      `
      : "";

  els.settingsProfile.innerHTML = `
    <div class="profile-head">
      <span class="avatar">${escapeHTML(initialsFor(athlete.name))}</span>
      <div>
        <strong>${escapeHTML(athlete.name || "运动员")}</strong>
        <small>当前已加载的运动员档案${athlete.timezone ? ` · ${escapeHTML(athlete.timezone)}` : ""}</small>
      </div>
    </div>
    <div class="profile-grid">${cells}</div>
    ${zoneDetails}
  `;
}

function openSettings() {
  populateSettingsForm();
  hideSettingsMessages();
  renderSettingsConnection();
  renderSettingsProfile();
  if (!els.settingsDialog.open) {
    els.settingsDialog.showModal();
  }
  window.setTimeout(() => els.settingsApiKey.focus(), 60);
}

function readSettingsForm() {
  const apiKey = els.settingsApiKey.value.trim();
  const athleteId = els.settingsAthleteId.value.trim();
  const apiBase = els.settingsApiBase.value.trim();
  const payload = {};
  if (apiKey) payload.api_key = apiKey;
  if (athleteId) payload.athlete_id = athleteId;
  if (apiBase) payload.api_base = apiBase;
  return { apiKey, athleteId, apiBase, payload };
}

function validateSettingsForm() {
  const { athleteId, apiBase } = readSettingsForm();
  if (!athleteId) {
    showSettingsError("Athlete ID 不能为空；默认请填写 0。");
    els.settingsAthleteId.focus();
    return false;
  }
  if (!/^[A-Za-z0-9_.-]{1,64}$/.test(athleteId)) {
    showSettingsError("Athlete ID 格式不正确：请填写 0 或类似 i12345 的 ID。");
    els.settingsAthleteId.focus();
    return false;
  }
  if (apiBase) {
    let valid = false;
    try {
      const parsed = new URL(apiBase);
      valid = ["http:", "https:"].includes(parsed.protocol) && Boolean(parsed.host);
    } catch {
      valid = false;
    }
    if (!valid) {
      showSettingsError("API Base 地址格式不正确：请使用 http(s):// 开头的完整地址。");
      els.settingsApiBase.focus();
      return false;
    }
  }
  return true;
}

function updateSettingsButtons() {
  const busy = testingConnection || savingSettings;
  els.testConnectionBtn.disabled = busy;
  els.saveSettingsBtn.disabled = busy;
  els.testConnectionBtn.innerHTML = testingConnection
    ? '<svg class="icon"><use href="#i-refresh"></use></svg><span>测试中…</span>'
    : '<svg class="icon"><use href="#i-plug"></use></svg><span>测试连接</span>';
  els.testConnectionBtn.classList.toggle("is-spinning", testingConnection);
  els.saveSettingsBtn.innerHTML = savingSettings
    ? '<svg class="icon"><use href="#i-refresh"></use></svg><span>保存中…</span>'
    : '<svg class="icon"><use href="#i-save"></use></svg><span>保存设置</span>';
  els.saveSettingsBtn.classList.toggle("is-spinning", savingSettings);
}

async function handleTestConnection() {
  if (testingConnection || savingSettings) return;
  hideSettingsMessages();
  const { apiKey, athleteId, apiBase, payload } = readSettingsForm();
  if (!apiKey && !state.status?.apiKeySet) {
    showTestResult("error", "请先填写 API Key，再测试连接。");
    els.settingsApiKey.focus();
    return;
  }
  if (athleteId && !/^[A-Za-z0-9_.-]{1,64}$/.test(athleteId)) {
    showTestResult("error", "Athlete ID 格式不正确：请填写 0 或类似 i12345 的 ID。");
    els.settingsAthleteId.focus();
    return;
  }
  if (apiBase) {
    try {
      const parsed = new URL(apiBase);
      if (!["http:", "https:"].includes(parsed.protocol) || !parsed.host) {
        throw new Error("invalid");
      }
    } catch {
      showTestResult("error", "API Base 地址格式不正确：请使用 http(s):// 开头的完整地址。");
      els.settingsApiBase.focus();
      return;
    }
  }
  testingConnection = true;
  updateSettingsButtons();
  showTestResult("loading", "正在连接 intervals.icu 并读取运动员档案…");
  try {
    const result = await api.testConnection(payload);
    const athlete = result.athlete || {};
    const bits = [athlete.name || "运动员", `${result.latencyMs ?? "--"} ms`];
    if (athlete.ftp != null) bits.push(`FTP ${Math.round(athlete.ftp)} W`);
    if (athlete.thresholdPaceSecs != null) {
      bits.push(`阈值配速 ${fmtPace(athlete.thresholdPaceSecs)} /km`);
    }
    showTestResult("success", `连接成功 · ${bits.join(" · ")}`);
  } catch (error) {
    showTestResult("error", error?.message || "连接失败，请检查 API Key、Athlete ID 与网络。");
  } finally {
    testingConnection = false;
    updateSettingsButtons();
  }
}

async function handleSettingsSubmit(event) {
  event.preventDefault();
  if (savingSettings || testingConnection) return;
  hideSettingsMessages();
  if (!validateSettingsForm()) return;

  // Make sure a pending debrief save is not lost when configuration reloads.
  let flushed = true;
  try {
    flushed = await daily.flush();
  } catch {
    flushed = false;
  }
  if (!flushed) {
    showSettingsError("每日复盘尚未保存成功，请先关闭设置并手动保存复盘，再重试保存配置。");
    return;
  }

  const previous = state.status || {};
  const { apiKey, athleteId, apiBase } = readSettingsForm();
  const payload = { athlete_id: athleteId };
  if (apiKey) payload.api_key = apiKey;
  payload.api_base = apiBase; // blank is normalized to the official default by the backend.

  savingSettings = true;
  updateSettingsButtons();
  try {
    const saved = await api.saveSettings(payload);
    state.status = saved;
    state.statusError = null;
    const credentialsChanged =
      Boolean(apiKey) ||
      saved.athleteId !== previous.athleteId ||
      saved.apiBase !== previous.apiBase;
    if (credentialsChanged) state.athlete = null;
    state.connection = saved.configured ? "loading" : "unconfigured";
    state.connectionError = null;
    state.syncAt = null;
    els.settingsDialog.close();
    daily.resetRemote();
    goals.resetRemote();
    coach.resetRemote();
    refreshShell();
    toast(
      saved.configured ? "设置已保存，正在同步数据…" : "设置已保存。填写 API Key 后即可连接。",
      "success"
    );
    if (state.view === "daily") await daily.show();
    else if (state.view === "goals") await goals.show();
    else await coach.show();
  } catch (error) {
    showSettingsError(error?.message || "设置保存失败，请稍后重试。");
  } finally {
    savingSettings = false;
    updateSettingsButtons();
  }
}

function bindSettings() {
  els.settingsBtn.addEventListener("click", openSettings);
  els.athleteCard.addEventListener("click", openSettings);
  els.settingsForm.addEventListener("submit", (event) => void handleSettingsSubmit(event));
  els.testConnectionBtn.addEventListener("click", () => void handleTestConnection());
  els.toggleApiKeyBtn.addEventListener("click", () => {
    const showing = els.settingsApiKey.type === "text";
    els.settingsApiKey.type = showing ? "password" : "text";
    const use = els.toggleApiKeyBtn.querySelector("use");
    if (use) use.setAttribute("href", showing ? "#i-eye" : "#i-eye-off");
    els.toggleApiKeyBtn.setAttribute("aria-label", showing ? "显示 API Key" : "隐藏 API Key");
    els.settingsApiKey.focus();
  });
  [els.settingsApiKey, els.settingsAthleteId, els.settingsApiBase].forEach((input) => {
    input.addEventListener("input", () => {
      if (!els.settingsError.hidden) {
        els.settingsError.hidden = true;
        els.settingsError.textContent = "";
      }
      if (!els.settingsTestResult.hidden) {
        els.settingsTestResult.hidden = true;
        els.settingsTestResult.textContent = "";
        els.settingsTestResult.className = "test-result";
      }
    });
  });
  els.settingsDialog.addEventListener("click", (event) => {
    if (event.target === els.settingsDialog) els.settingsDialog.close();
  });
  els.settingsDialog.addEventListener("close", () => {
    testingConnection = false;
    savingSettings = false;
    updateSettingsButtons();
  });

  // Direct-mode events: local storage backup/import notices, and an auth/401
  // prompt that opens the settings dialog so the user can fix the API key.
  window.addEventListener("buildup:toast", (event) => {
    const detail = event.detail || {};
    if (detail.message) toast(detail.message, detail.tone || "info");
  });
  window.addEventListener("buildup:open-settings", (event) => {
    const detail = event.detail || {};
    if (detail.message) toast(detail.message, "error");
    openSettings();
  });
}

// --- Global bindings --------------------------------------------------------

function bindGlobal() {
  document.querySelectorAll("[data-view]").forEach((button) => {
    button.addEventListener("click", () => void switchView(button.dataset.view));
  });
  document.querySelectorAll("[data-view-link]").forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      void switchView(link.dataset.viewLink || "daily");
    });
  });
  els.refreshBtn.addEventListener("click", () => void handleRefresh());
  window.addEventListener("hashchange", () => {
    const target = viewFromHash();
    if (target !== state.view) void switchView(target, { updateHash: false });
  });

  document.querySelectorAll("dialog.modal").forEach((dialog) => {
    dialog.addEventListener("toggle", () => {
      document.body.classList.toggle("modal-open", Boolean(document.querySelector("dialog[open]")));
    });
  });
  document.addEventListener("click", (event) => {
    const closer = event.target.closest("[data-close-dialog]");
    if (closer) {
      const dialog = closer.closest("dialog");
      if (dialog?.open) dialog.close();
    }
  });
}

// --- Status & startup ------------------------------------------------------

async function loadStatus() {
  try {
    const result = await api.getStatus();
    state.status = result;
    state.statusError = null;
    state.connection = result.configured ? "loading" : "unconfigured";
    state.connectionError = null;
  } catch (error) {
    state.statusError = error;
    state.status = {
      configured: false,
      apiKeySet: false,
      apiKeyMasked: "",
      athleteId: "0",
      athleteIdValid: true,
      apiBase: "https://intervals.icu/api/v1",
      apiBaseValid: true,
      configError: null,
    };
    state.connection = "error";
    state.connectionError = error;
    toast("无法读取本地配置，请确认 BUILDUP 后端运行正常。", "error");
  }
  refreshShell();
}

async function init() {
  bindGlobal();
  bindSettings();

  const ctx = {
    state,
    api,
    toast,
    openSettings,
    applyAthlete,
    setConnection,
  };

  daily = createDailyController(ctx);
  goals = createGoalsController(ctx);
  coach = createCoachController(ctx);

  updateSettingsButtons();
  await loadStatus();
  refreshShell();
  if (window.__BUILDUP_DIRECT__ && !state.status?.apiKeySet) {
    window.setTimeout(() => openSettings(), 80);
  }
  await switchView(viewFromHash(), { initial: true });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => void init());
} else {
  void init();
}
