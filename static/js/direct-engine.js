/* Pure-frontend direct mode for BUILDUP.
 *
 * - All intervals.icu traffic goes directly from the browser to the configured
 *   API base with Basic auth (file:// -> Origin: null; intervals.icu allows it).
 * - Reviews, goals, coach settings, check-ins, weekly plan and dynamic state are
 *   stored in localStorage; backup export/import is exposed in Settings.
 * - The existing Python analytics/coach model runs in WebAssembly via Pyodide
 *   (loaded from CDN on first use) through app/direct_bridge.py.
 */

const PYODIDE_VERSION = "0.28.3";
const PYODIDE_MIRRORS = [
  {
    script: `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/pyodide.js`,
    index: `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`,
  },
  {
    script: `https://fastly.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/pyodide.js`,
    index: `https://fastly.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`,
  },
];

const STORAGE_KEY = "buildup.direct.v1";
const LEGACY_STATIC_KEY = "buildup.static.v1";
const DEFAULT_API_BASE = "https://intervals.icu/api/v1";
const APP_VERSION = "1.2.0";
const MODEL_DOC = () => (typeof window !== "undefined" && window.__BUILDUP_MODEL_DOC__) || "";
const PY_SOURCES = () => (typeof window !== "undefined" && window.__BUILDUP_PY_SOURCES__) || {};

export class ApiError extends Error {
  constructor(message, { status = 0, code = "request_failed", fields = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

function clone(value) {
  return value == null ? value : JSON.parse(JSON.stringify(value));
}

function pad(n) {
  return String(n).padStart(2, "0");
}

function localToday() {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function parseIso(value) {
  const [y, m, d] = String(value).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

function isoOf(d) {
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
}

function addDays(iso, days) {
  const d = parseIso(iso);
  d.setUTCDate(d.getUTCDate() + days);
  return isoOf(d);
}

function dayOfWeek(iso) {
  return parseIso(iso).getUTCDay(); // 0=Sun
}

function mondayOf(iso) {
  const dow = dayOfWeek(iso);
  return addDays(iso, dow === 0 ? -6 : 1 - dow);
}

function upcomingWeekAnchor(iso) {
  const dow = dayOfWeek(iso);
  const monday = mondayOf(iso);
  return dow === 1 ? monday : addDays(monday, 7);
}

function defaultStore() {
  return {
    version: 1,
    settings: { apiKey: "", athleteId: "0", apiBase: DEFAULT_API_BASE },
    reviews: {},
    goals: [],
    coachProfile: null,
    strengthCheckins: {},
    pushedEvents: [],
    weeklyPlan: null,
    dynamicState: null,
    updatedAt: null,
  };
}

function normalizeStore(raw) {
  const base = defaultStore();
  if (!raw || typeof raw !== "object") return base;
  base.settings = {
    ...base.settings,
    ...(raw.settings && typeof raw.settings === "object" ? raw.settings : {}),
  };
  base.settings.apiKey = String(base.settings.apiKey || "").trim();
  base.settings.athleteId = String(base.settings.athleteId || "0").trim() || "0";
  base.settings.apiBase = String(base.settings.apiBase || DEFAULT_API_BASE).trim() || DEFAULT_API_BASE;
  for (const key of ["reviews", "strengthCheckins"]) {
    if (raw[key] && typeof raw[key] === "object" && !Array.isArray(raw[key])) base[key] = raw[key];
  }
  if (Array.isArray(raw.goals)) base.goals = raw.goals;
  if (raw.coachProfile && typeof raw.coachProfile === "object") base.coachProfile = raw.coachProfile;
  if (Array.isArray(raw.pushedEvents)) base.pushedEvents = raw.pushedEvents;
  if (raw.weeklyPlan && typeof raw.weeklyPlan === "object") base.weeklyPlan = raw.weeklyPlan;
  if (raw.dynamicState && typeof raw.dynamicState === "object") base.dynamicState = raw.dynamicState;
  base.updatedAt = raw.updatedAt || null;
  return base;
}

function readLegacyStatic() {
  try {
    const raw = JSON.parse(window.localStorage.getItem(LEGACY_STATIC_KEY) || "null");
    if (!raw || typeof raw !== "object") return null;
    const settings = {};
    if (raw.status && raw.status.apiKeyMasked === "静态快照") {
      // No API key was ever stored in the snapshot; keep it empty.
    }
    return {
      reviews: raw.reviews && typeof raw.reviews === "object" ? raw.reviews : undefined,
      goals: Array.isArray(raw.goals) ? raw.goals : undefined,
      strengthCheckins: raw.checkins && typeof raw.checkins === "object" ? raw.checkins : undefined,
      settings,
    };
  } catch {
    return null;
  }
}

function loadStore() {
  try {
    const raw = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || "null");
    if (raw) return normalizeStore(raw);
  } catch {
    /* fall through */
  }
  const base = defaultStore();
  const legacy = readLegacyStatic();
  if (legacy) {
    if (legacy.reviews) base.reviews = legacy.reviews;
    if (legacy.goals) base.goals = legacy.goals;
    if (legacy.strengthCheckins) base.strengthCheckins = legacy.strengthCheckins;
  }
  return base;
}

let store = loadStore();

function persist() {
  store.updatedAt = new Date().toISOString();
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
  } catch (error) {
    throw new ApiError(
      "无法写入浏览器 localStorage（可能空间不足或被浏览器禁用）。请导出备份并清理浏览器数据。",
      { code: "storage_failed", status: 500 }
    );
  }
}

function settings() {
  return {
    apiKey: String(store.settings.apiKey || "").trim(),
    athleteId: String(store.settings.athleteId || "0").trim() || "0",
    apiBase: String(store.settings.apiBase || DEFAULT_API_BASE).trim() || DEFAULT_API_BASE,
  };
}

function validAthleteId(value) {
  return /^[A-Za-z0-9_.-]{1,64}$/.test(value || "");
}

function validApiBase(value) {
  try {
    const parsed = new URL(value);
    return ["http:", "https:"].includes(parsed.protocol) && Boolean(parsed.host);
  } catch {
    return false;
  }
}

function validateApiKey(value) {
  const key = String(value || "").trim();
  if (!key) return { ok: false, message: "请填写 intervals.icu API Key。" };
  if (/\s/.test(key) || key.length > 256) return { ok: false, message: "API Key 格式不正确：请检查是否含有空白或换行。" };
  return { ok: true, key };
}

function maskKey(key) {
  const value = String(key || "");
  if (!value) return "";
  return value.length <= 4 ? "••••" : `••••••••${value.slice(-4)}`;
}

function directStatus() {
  const s = settings();
  const keyCheck = validateApiKey(s.apiKey);
  const athleteValid = validAthleteId(s.athleteId);
  const baseValid = validApiBase(s.apiBase);
  const errors = [];
  if (!s.apiKey) errors.push("尚未配置 API Key；请填入 intervals.icu API Key。");
  else if (!keyCheck.ok) errors.push(keyCheck.message);
  if (!athleteValid) errors.push("Athlete ID 格式不正确：请填写 0 或类似 i12345 的 ID。");
  if (!baseValid) errors.push("API Base 地址格式不正确：请使用 http(s):// 开头的完整地址。");
  const configured = Boolean(s.apiKey) && keyCheck.ok && athleteValid && baseValid;
  return {
    configured,
    apiKeySet: Boolean(s.apiKey),
    apiKeyMasked: maskKey(s.apiKey),
    apiKeyValid: keyCheck.ok,
    athleteId: s.athleteId,
    athleteIdValid: athleteValid,
    apiBase: s.apiBase,
    apiBaseValid: baseValid,
    configError: errors.length ? errors[0] : null,
    version: APP_VERSION,
    mode: "direct",
  };
}

function notify(message, tone = "info") {
  window.dispatchEvent(new CustomEvent("buildup:toast", { detail: { message, tone } }));
}

let authPromptAt = 0;
function notifyAuth(message) {
  const now = Date.now();
  if (now - authPromptAt < 4000) return;
  authPromptAt = now;
  window.dispatchEvent(
    new CustomEvent("buildup:open-settings", {
      detail: { message: message || "API Key 无效或没有访问权限，请在设置中检查。" },
    })
  );
}

async function upstream(path, { method = "GET", query, body, settingsOverride, timeoutMs = 45000 } = {}) {
  const active = settingsOverride || settings();
  const keyCheck = validateApiKey(active.apiKey);
  if (!keyCheck.ok) {
    notifyAuth("请先在设置中填写 intervals.icu API Key。");
    throw new ApiError("尚未配置 intervals.icu API Key，请在设置中填写后重试。", {
      status: 401,
      code: "not_configured",
    });
  }
  const base = String(active.apiBase || DEFAULT_API_BASE).replace(/\/+$/, "");
  let url = `${base}${path}`;
  if (query) {
    const params = new URLSearchParams();
    Object.entries(query).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
    });
    const q = params.toString();
    if (q) url += `?${q}`;
  }
  const headers = {
    Accept: "application/json",
    Authorization: `Basic ${window.btoa(`API_KEY:${keyCheck.key}`)}`,
  };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  let response;
  try {
    response = await window.fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
      cache: "no-store",
    });
  } catch (error) {
    if (error?.name === "AbortError") {
      throw new ApiError("请求 intervals.icu 超时，请检查网络后重试。", {
        status: 504,
        code: "upstream_timeout",
      });
    }
    throw new ApiError(
      "无法直连 intervals.icu。请检查网络，以及当前 API Base 是否允许浏览器跨域访问（Origin: null 的 CORS）。",
      { status: 0, code: "upstream_unreachable" }
    );
  } finally {
    window.clearTimeout(timer);
  }

  let payload = null;
  const text = await response.text().catch(() => "");
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }
  if (!response.ok) {
    const detail = payload && typeof payload === "object" ? payload.message || payload.error || "" : "";
    if (response.status === 401 || response.status === 403) {
      const message = "API Key 无效或没有访问权限，请在设置中检查 API Key 与 Athlete ID。";
      notifyAuth(message);
      throw new ApiError(message, { status: response.status, code: "upstream_auth" });
    }
    if (response.status === 404) {
      throw new ApiError(`intervals.icu 未找到对应资源（Athlete ID 或接口路径）${detail ? `：${detail}` : "。"}`, {
        status: 404,
        code: "upstream_not_found",
      });
    }
    if (response.status === 429) {
      throw new ApiError("intervals.icu 请求过于频繁（HTTP 429），请稍后再试。", {
        status: 429,
        code: "upstream_rate_limited",
      });
    }
    throw new ApiError(`intervals.icu 请求失败（HTTP ${response.status}）${detail ? `：${detail}` : "，请稍后重试。"}`, {
      status: response.status,
      code: "upstream_error",
    });
  }
  if (payload === null) {
    throw new ApiError("intervals.icu 返回了无法解析的响应。", {
      status: 502,
      code: "upstream_invalid_response",
    });
  }
  return payload;
}

function athletePath(active) {
  return `/athlete/${encodeURIComponent(active.athleteId || "0")}`;
}

async function fetchAthlete(active = settings()) {
  return upstream(athletePath(active), { settingsOverride: active });
}

async function fetchActivities(oldest, newest, active = settings()) {
  const data = await upstream(`${athletePath(active)}/activities`, {
    query: { oldest, newest },
    settingsOverride: active,
  });
  return Array.isArray(data) ? data : [];
}

async function fetchWellness(oldest, newest, active = settings()) {
  const data = await upstream(`${athletePath(active)}/wellness`, {
    query: { oldest, newest },
    settingsOverride: active,
  });
  return Array.isArray(data) ? data : [];
}

async function fetchEvents(oldest, newest, active = settings()) {
  const data = await upstream(`${athletePath(active)}/events`, {
    query: { oldest, newest },
    settingsOverride: active,
  });
  return Array.isArray(data) ? data : [];
}

// --- Pyodide bridge ---------------------------------------------------------

let pyodide = null;
let pyodidePromise = null;

function loadScript(src, timeoutMs = 30000) {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    let done = false;
    const timer = window.setTimeout(() => {
      if (done) return;
      done = true;
      script.remove();
      reject(new Error("timeout"));
    }, timeoutMs);
    script.onload = () => {
      if (done) return;
      done = true;
      window.clearTimeout(timer);
      resolve();
    };
    script.onerror = () => {
      if (done) return;
      done = true;
      window.clearTimeout(timer);
      script.remove();
      reject(new Error("load failed"));
    };
    document.head.appendChild(script);
  });
}

async function ensurePyodide() {
  if (pyodide) return pyodide;
  if (pyodidePromise) return pyodidePromise;
  pyodidePromise = (async () => {
    const sources = PY_SOURCES();
    if (!sources || !Object.keys(sources).length) {
      throw new ApiError(
        "本地计算引擎资源缺失。请通过构建脚本生成的 index.html 打开，或运行 scripts/build_direct_index.py 重新生成。",
        { code: "direct_assets_missing", status: 500 }
      );
    }
    let lastError = null;
    for (const mirror of PYODIDE_MIRRORS) {
      try {
        if (typeof window.loadPyodide !== "function") {
          await loadScript(mirror.script);
        }
        const instance = await window.loadPyodide({ indexURL: mirror.index });
        pyodide = instance;
        break;
      } catch (error) {
        lastError = error;
        // A failed load may leave loadPyodide from the previous mirror attached;
        // continue to the next mirror anyway.
      }
    }
    if (!pyodide) {
      throw new ApiError(
        `无法加载本地计算引擎（Pyodide CDN）。请检查网络后刷新；${lastError ? String(lastError.message || lastError) : "CDN 不可用"}`,
        { code: "direct_engine_unavailable", status: 503 }
      );
    }
    try {
      for (const [name, content] of Object.entries(sources)) {
        const path = `/buildup/${name}`;
        const dir = path.slice(0, path.lastIndexOf("/"));
        pyodide.FS.mkdirTree(dir);
        pyodide.FS.writeFile(path, content);
      }
      await pyodide.runPythonAsync(
        "import sys\nsys.path.insert(0, '/buildup')\nimport app.direct_bridge as _buildup_bridge\n"
      );
    } catch (error) {
      throw new ApiError(`本地计算引擎初始化失败：${String(error.message || error)}`, {
        code: "direct_engine_init_failed",
        status: 500,
      });
    }
    return pyodide;
  })();
  try {
    return await pyodidePromise;
  } catch (error) {
    pyodidePromise = null;
    throw error;
  }
}

async function pyCall(action, payload) {
  const py = await ensurePyodide();
  py.globals.set("_buildup_action", action);
  py.globals.set("_buildup_payload", JSON.stringify(payload ?? {}));
  let raw;
  try {
    raw = await py.runPythonAsync("import app.direct_bridge as _db; await _db.call(_buildup_action, _buildup_payload)");
  } catch (error) {
    throw new ApiError(`本地计算引擎执行失败：${String(error.message || error)}`, {
      code: "direct_engine_error",
      status: 500,
    });
  }
  let result;
  try {
    result = JSON.parse(String(raw));
  } catch {
    throw new ApiError("本地计算引擎返回了无法解析的结果。", { code: "direct_engine_error", status: 500 });
  }
  if (!result || !result.ok) {
    const err = (result && result.error) || {};
    throw new ApiError(err.message || "本地计算引擎执行失败。", {
      status: err.status || 500,
      code: err.code || "direct_engine_error",
    });
  }
  return result.data;
}

function bridgeState() {
  return {
    reviews: store.reviews || {},
    goals: store.goals || [],
    coachProfile: store.coachProfile || null,
    strengthCheckins: store.strengthCheckins || {},
    pushedEvents: store.pushedEvents || [],
  };
}

function applyBridgeState(next) {
  if (!next || typeof next !== "object") return;
  if (next.reviews && typeof next.reviews === "object") store.reviews = next.reviews;
  if (Array.isArray(next.goals)) store.goals = next.goals;
  if (next.coachProfile && typeof next.coachProfile === "object") store.coachProfile = next.coachProfile;
  if (next.strengthCheckins && typeof next.strengthCheckins === "object") store.strengthCheckins = next.strengthCheckins;
  if (Array.isArray(next.pushedEvents)) store.pushedEvents = next.pushedEvents;
  persist();
}

function bridgeContext() {
  return { settings: settings() };
}

// --- Raw range helpers ------------------------------------------------------

async function rawForCoach(today, active) {
  const start = addDays(today, -27);
  const endEvents = addDays(today, 90);
  const [athlete, activities, wellness, events] = await Promise.all([
    fetchAthlete(active),
    fetchActivities(start, today, active),
    fetchWellness(start, today, active),
    fetchEvents(today, endEvents, active),
  ]);
  return { athlete, activities, wellness, events };
}

async function rawForPlanning(today, days, active) {
  const chartStart = addDays(today, -(days - 1));
  const monday = mondayOf(today);
  const previousMonday = addDays(monday, -7);
  const dataStart = chartStart < previousMonday ? chartStart : previousMonday;
  const eventsEnd = addDays(today, 365);
  const [athlete, activities, wellness, events] = await Promise.all([
    fetchAthlete(active),
    fetchActivities(dataStart, today, active),
    fetchWellness(dataStart, today, active),
    fetchEvents(today, eventsEnd, active),
  ]);
  return { athlete, activities, wellness, events };
}

async function rawForDay(today, selectedDate, active) {
  let actStart;
  let actEnd;
  let evStart;
  let evEnd;
  if (!selectedDate) {
    actStart = addDays(today, -29);
    actEnd = today;
    evStart = actStart;
    evEnd = today;
  } else {
    const currentMonday = mondayOf(today);
    const currentSunday = addDays(currentMonday, 6);
    const upcoming = upcomingWeekAnchor(today);
    const inContext =
      selectedDate === today ||
      (currentMonday <= selectedDate && selectedDate <= currentSunday) ||
      (upcoming !== today && upcoming <= selectedDate && selectedDate <= addDays(upcoming, 6));
    if (inContext) {
      actStart = addDays(today, -27) < selectedDate ? addDays(today, -27) : selectedDate;
      actEnd = selectedDate > today ? selectedDate : today;
    } else {
      actStart = selectedDate;
      actEnd = selectedDate;
    }
    evStart = addDays(selectedDate, -7);
    evEnd = selectedDate;
  }
  const [athlete, activities, wellness, events] = await Promise.all([
    fetchAthlete(active),
    fetchActivities(actStart, actEnd, active),
    fetchWellness(actStart, actEnd, active),
    fetchEvents(evStart, evEnd, active),
  ]);
  return { athlete, activities, wellness, events };
}

// --- Local data helpers -----------------------------------------------------

function emptyReview(date) {
  return {
    date,
    ratings: { rpe: null, fatigue: null, mood: null },
    highlights: "",
    issues: "",
    adjustments: "",
    createdAt: null,
    updatedAt: null,
  };
}

function reviewFor(date) {
  const raw = store.reviews && store.reviews[date];
  if (!raw || typeof raw !== "object") return emptyReview(date);
  const base = emptyReview(date);
  const ratings = raw.ratings && typeof raw.ratings === "object" ? raw.ratings : {};
  for (const key of ["rpe", "fatigue", "mood"]) {
    const value = Number(ratings[key]);
    base.ratings[key] = Number.isInteger(value) && value >= 1 && value <= 5 ? value : null;
  }
  for (const key of ["highlights", "issues", "adjustments"]) {
    base[key] = typeof raw[key] === "string" ? raw[key] : "";
  }
  base.createdAt = typeof raw.createdAt === "string" ? raw.createdAt : null;
  base.updatedAt = typeof raw.updatedAt === "string" ? raw.updatedAt : null;
  return base;
}

function validateReviewPayload(date, payload) {
  const body = payload && typeof payload === "object" ? payload : {};
  const ratings = body.ratings && typeof body.ratings === "object" ? body.ratings : {};
  const result = { ratings: { rpe: null, fatigue: null, mood: null } };
  for (const key of ["rpe", "fatigue", "mood"]) {
    const value = ratings[key];
    if (value !== undefined && value !== null) {
      const number = Number(value);
      if (!Number.isInteger(number) || number < 1 || number > 5) {
        throw new ApiError("评分必须是 1–5 的整数，或留空。", { status: 422, code: "invalid_review" });
      }
      result.ratings[key] = number;
    }
  }
  for (const key of ["highlights", "issues", "adjustments"]) {
    const value = body[key] ?? "";
    if (typeof value !== "string") {
      throw new ApiError("复盘文本必须是字符串。", { status: 422, code: "invalid_review" });
    }
    if (value.length > 4000) {
      throw new ApiError("复盘文本每段最多 4000 个字符。", { status: 422, code: "invalid_review" });
    }
    result[key] = value.trim();
  }
  const existing = reviewFor(date);
  const now = new Date().toISOString();
  return {
    date,
    ratings: result.ratings,
    highlights: result.highlights,
    issues: result.issues,
    adjustments: result.adjustments,
    createdAt: existing.createdAt || now,
    updatedAt: now,
  };
}

function validateGoalPayload(payload) {
  const body = payload && typeof payload === "object" ? payload : {};
  const name = String(body.name ?? "").trim();
  if (!name) throw new ApiError("目标名称不能为空。", { status: 422, code: "invalid_goal" });
  if (name.length > 80) throw new ApiError("目标名称最多 80 个字符。", { status: 422, code: "invalid_goal" });
  const eventDate = String(body.eventDate ?? "").trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(eventDate) || Number.isNaN(parseIso(eventDate).getTime())) {
    throw new ApiError("目标日期格式应为 YYYY-MM-DD。", { status: 422, code: "invalid_goal" });
  }
  const priority = ["A", "B", "C"].includes(body.priority) ? body.priority : "B";
  const numberOrNull = (value, label, min, max, integer = false) => {
    if (value === undefined || value === null || value === "") return null;
    const number = Number(value);
    if (!Number.isFinite(number) || number < min || number > max || (integer && !Number.isInteger(number))) {
      throw new ApiError(`${label} 超出允许范围。`, { status: 422, code: "invalid_goal" });
    }
    return integer ? Math.round(number) : number;
  };
  return {
    name,
    eventDate,
    priority,
    targetFtp: numberOrNull(body.targetFtp, "目标 FTP", 50, 1000),
    targetPaceSecs: numberOrNull(body.targetPaceSecs, "目标配速", 120, 1200, true),
    targetCtl: numberOrNull(body.targetCtl, "目标 CTL", 0, 200),
    weeklyHours: numberOrNull(body.weeklyHours, "每周训练时长", 0.5, 80),
    weeklyLoad: numberOrNull(body.weeklyLoad, "每周训练负荷", 10, 10000),
    notes: String(body.notes ?? "").slice(0, 800),
  };
}

function goalId() {
  let hex = "";
  try {
    const bytes = new Uint8Array(5);
    crypto.getRandomValues(bytes);
    hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  } catch {
    hex = Math.random().toString(16).slice(2, 12).padEnd(10, "0").slice(0, 10);
  }
  return `g_${hex}`;
}

// --- Public API (same method signatures as the server-backed api.js) --------

const directApi = {
  async getHealth() {
    return { ok: true, service: "BUILDUP", version: APP_VERSION, mode: "direct" };
  },

  getStatus() {
    return directStatus();
  },

  async saveSettings(payload = {}) {
    const active = settings();
    const apiKeyInput = String(payload.api_key ?? payload.apiKey ?? "").trim();
    const keyCheck = validateApiKey(apiKeyInput || active.apiKey);
    if (!keyCheck.ok) {
      throw new ApiError(keyCheck.message, { status: 422, code: "invalid_settings" });
    }
    const athleteId = String(payload.athlete_id ?? payload.athleteId ?? active.athleteId ?? "0").trim() || "0";
    if (!validAthleteId(athleteId)) {
      throw new ApiError("Athlete ID 格式不正确：请填写 0 或类似 i12345 的 ID。", {
        status: 422,
        code: "invalid_settings",
      });
    }
    const apiBaseInput = String(payload.api_base ?? payload.apiBase ?? active.apiBase ?? DEFAULT_API_BASE).trim();
    const apiBase = apiBaseInput ? apiBaseInput.replace(/\/+$/, "") : DEFAULT_API_BASE;
    if (!validApiBase(apiBase)) {
      throw new ApiError("API Base 地址格式不正确：请使用 http(s):// 开头的完整地址。", {
        status: 422,
        code: "invalid_settings",
      });
    }
    store.settings.apiKey = keyCheck.key;
    store.settings.athleteId = athleteId;
    store.settings.apiBase = apiBase;
    persist();
    return { ...directStatus(), savedAt: new Date().toISOString() };
  },

  async testConnection(payload = {}) {
    const active = settings();
    const apiKey = String(payload.api_key ?? payload.apiKey ?? "").trim() || active.apiKey;
    const athleteId = String(payload.athlete_id ?? payload.athleteId ?? active.athleteId ?? "0").trim() || "0";
    const apiBase = String(payload.api_base ?? payload.apiBase ?? active.apiBase ?? DEFAULT_API_BASE).trim() || DEFAULT_API_BASE;
    const keyCheck = validateApiKey(apiKey);
    if (!keyCheck.ok) throw new ApiError(keyCheck.message, { status: 422, code: "missing_api_key" });
    if (!validAthleteId(athleteId)) {
      throw new ApiError("Athlete ID 格式不正确：请填写 0 或类似 i12345 的 ID。", { status: 422, code: "invalid_settings" });
    }
    if (!validApiBase(apiBase)) {
      throw new ApiError("API Base 地址格式不正确：请使用 http(s):// 开头的完整地址。", { status: 422, code: "invalid_settings" });
    }
    const override = { apiKey: keyCheck.key, athleteId, apiBase: apiBase.replace(/\/+$/, "") };
    const started = performance.now();
    const raw = await fetchAthlete(override);
    const latencyMs = Math.max(0, Math.round(performance.now() - started));
    const pyReady = ensurePyodide();
    const normalized = await pyCall("normalize_athlete", { raw });
    await pyReady;
    return {
      ok: true,
      message: "连接成功，已读取运动员档案。",
      latencyMs,
      athlete: normalized.athlete,
    };
  },

  async getDay({ date, today, refresh = false } = {}) {
    const todayIso = today || localToday();
    const active = settings();
    const pyReady = ensurePyodide();
    const raw = await rawForDay(todayIso, date || null, active);
    const result = await pyCall("day", {
      today: todayIso,
      date: date || null,
      raw,
      state: bridgeState(),
      ...bridgeContext(),
    });
    await pyReady;
    applyBridgeState(result.state);
    return result.day;
  },

  async getPlanning({ days = 90, today, refresh = false } = {}) {
    const todayIso = today || localToday();
    const count = Math.max(7, Math.min(365, Number(days) || 90));
    const active = settings();
    const pyReady = ensurePyodide();
    const raw = await rawForPlanning(todayIso, count, active);
    const result = await pyCall("planning", {
      today: todayIso,
      days: count,
      raw,
      ...bridgeContext(),
    });
    await pyReady;
    return result;
  },

  async getActivities(oldest, newest) {
    const todayIso = localToday();
    const start = oldest || addDays(todayIso, -29);
    const end = newest || todayIso;
    const active = settings();
    const [athlete, activities] = await Promise.all([
      fetchAthlete(active),
      fetchActivities(start, end, active),
    ]);
    return pyCall("activities", {
      today: todayIso,
      oldest: start,
      newest: end,
      raw: { athlete, activities, wellness: [], events: [] },
      ...bridgeContext(),
    });
  },

  async getWellness(oldest, newest) {
    const todayIso = localToday();
    const start = oldest || addDays(todayIso, -29);
    const end = newest || todayIso;
    const active = settings();
    const [athlete, wellness] = await Promise.all([
      fetchAthlete(active),
      fetchWellness(start, end, active),
    ]);
    return pyCall("wellness", {
      today: todayIso,
      oldest: start,
      newest: end,
      raw: { athlete, activities: [], wellness, events: [] },
      ...bridgeContext(),
    });
  },

  async getEvents(oldest, newest) {
    const todayIso = localToday();
    const start = oldest || todayIso;
    const end = newest || addDays(todayIso, 29);
    const active = settings();
    const [athlete, events] = await Promise.all([
      fetchAthlete(active),
      fetchEvents(start, end, active),
    ]);
    return pyCall("events", {
      today: todayIso,
      oldest: start,
      newest: end,
      raw: { athlete, activities: [], wellness: [], events },
      ...bridgeContext(),
    });
  },

  async getReview(date) {
    return reviewFor(date);
  },

  async saveReview(date, review) {
    const saved = validateReviewPayload(date, review);
    if (!store.reviews || typeof store.reviews !== "object") store.reviews = {};
    store.reviews[date] = saved;
    persist();
    return saved;
  },

  async deleteReview(date) {
    if (store.reviews && typeof store.reviews === "object") delete store.reviews[date];
    persist();
    return null;
  },

  async listGoals() {
    return { goals: clone(store.goals || []) };
  },

  async createGoal(goal) {
    const clean = validateGoalPayload(goal);
    const now = new Date().toISOString();
    const created = { id: goalId(), ...clean, createdAt: now, updatedAt: now };
    store.goals = [...(store.goals || []), created];
    persist();
    return created;
  },

  async updateGoal(id, goal) {
    const goals = store.goals || [];
    const existing = goals.find((item) => item.id === id);
    if (!existing) throw new ApiError("未找到该长线目标，可能已被删除。", { status: 404, code: "goal_not_found" });
    const updated = {
      ...existing,
      ...validateGoalPayload(goal),
      id,
      createdAt: existing.createdAt || new Date().toISOString(),
      updatedAt: new Date().toISOString(),
    };
    store.goals = goals.map((item) => (item.id === id ? updated : item));
    persist();
    return updated;
  },

  async deleteGoal(id) {
    store.goals = (store.goals || []).filter((item) => item.id !== id);
    persist();
    return null;
  },

  async getCoach({ today, refresh = false } = {}) {
    const todayIso = today || localToday();
    const active = settings();
    const pyReady = ensurePyodide();
    const raw = await rawForCoach(todayIso, active);
    const result = await pyCall("coach", {
      today: todayIso,
      raw,
      state: bridgeState(),
      ...bridgeContext(),
    });
    await pyReady;
    applyBridgeState(result.state);
    store.weeklyPlan = result.payload;
    store.dynamicState = {
      lastGeneratedAt: new Date().toISOString(),
      today: todayIso,
      weekStart: result.payload.weekStart,
      weekEnd: result.payload.weekEnd,
      weekLabel: result.payload.weekLabel,
      focusDate: result.payload.focus && result.payload.focus.date,
    };
    persist();
    return result.payload;
  },

  async saveCoachProfile(profile, { today } = {}) {
    const todayIso = today || localToday();
    const active = settings();
    const pyReady = ensurePyodide();
    const raw = await rawForCoach(todayIso, active);
    const result = await pyCall("save_profile", {
      today: todayIso,
      updates: profile || {},
      raw,
      state: bridgeState(),
      ...bridgeContext(),
    });
    await pyReady;
    applyBridgeState(result.state);
    store.weeklyPlan = result.payload;
    store.dynamicState = {
      lastGeneratedAt: new Date().toISOString(),
      today: todayIso,
      weekStart: result.payload.weekStart,
      weekEnd: result.payload.weekEnd,
      weekLabel: result.payload.weekLabel,
      focusDate: result.payload.focus && result.payload.focus.date,
    };
    persist();
    result.payload.saved = true;
    return result.payload;
  },

  async saveStrengthCheckin(date, payload = {}) {
    const result = await pyCall("save_strength", {
      date,
      routineId: payload.routineId || "A",
      completed: payload.completed || [],
      state: bridgeState(),
      ...bridgeContext(),
    });
    applyBridgeState(result.state);
    return { checkin: result.checkin };
  },

  async pushCoach(payload = {}) {
    if (!payload.confirmed) {
      throw new ApiError("请先确认要推送的课程，再写入 intervals.icu 日历。", {
        status: 400,
        code: "confirmation_required",
      });
    }
    const scope = payload.scope === "today" ? "today" : "week";
    const todayIso = payload.today || localToday();
    const active = settings();
    const coachPayload = await this.getCoach({ today: todayIso, refresh: true });
    const prepared = await pyCall("prepare_push", {
      payload: coachPayload,
      pushedEvents: store.pushedEvents || [],
      scope,
      today: todayIso,
    });
    let rawEvents = [];
    if (prepared.events && prepared.events.length) {
      rawEvents = await upstream(`${athletePath(active)}/events/bulk`, {
        method: "POST",
        query: { upsert: "true", upsertOnUid: "false", updatePlanApplied: "false" },
        body: prepared.events,
        settingsOverride: active,
      });
      if (!Array.isArray(rawEvents) || !rawEvents.length) {
        throw new ApiError("intervals.icu 未返回已写入的日程，请稍后刷新确认后再试。", {
          status: 502,
          code: "upstream_invalid_response",
        });
      }
    }
    const byExternal = {};
    for (const item of rawEvents) {
      const ext = String(item.external_id || item.externalId || "");
      if (ext) byExternal[ext] = item;
    }
    const created = [];
    const updated = [];
    const pushedAt = new Date().toISOString();
    (prepared.eligible || []).forEach((eligible, index) => {
      const ext = eligible.externalId;
      const raw = byExternal[ext] || rawEvents[index] || {};
      const record = {
        date: eligible.date,
        eventId: raw && raw.id != null ? raw.id : null,
        name: eligible.name,
        estTss: eligible.estTss,
        sessionType: eligible.sessionType,
        pushedAt,
        externalId: ext,
        updated: Boolean(eligible.updated),
        weekStart: prepared.weekStart,
        weekEnd: prepared.weekEnd,
        weekLabel: prepared.weekLabel,
        scope,
      };
      created.push(record);
      if (eligible.updated) updated.push(record);
    });
    if (created.length) {
      store.pushedEvents = [...(store.pushedEvents || []), ...created];
      store.weeklyPlan = coachPayload;
      persist();
    }
    let message;
    if (created.length) {
      message = `已推送/更新 ${created.length} 节骑行课到 intervals.icu 日历`;
      if (updated.length) message += `（其中 ${updated.length} 节为覆盖更新）`;
      message += "。";
    } else {
      message = "没有可推送的骑行课程。";
    }
    return {
      scope,
      today: todayIso,
      weekStart: prepared.weekStart,
      weekEnd: prepared.weekEnd,
      weekLabel: prepared.weekLabel,
      created,
      updated,
      updatedCount: updated.length,
      skipped: prepared.skipped || [],
      errors: [],
      message,
    };
  },
};

// --- Backup export / import -------------------------------------------------

function backupPayload() {
  const active = settings();
  return {
    app: "BUILDUP",
    mode: "direct",
    version: 1,
    exportedAt: new Date().toISOString(),
    settings: {
      athleteId: active.athleteId,
      apiBase: active.apiBase,
      // API Key is intentionally omitted; enter it again after restoring.
    },
    reviews: store.reviews || {},
    goals: store.goals || [],
    coachProfile: store.coachProfile || null,
    strengthCheckins: store.strengthCheckins || {},
    pushedEvents: store.pushedEvents || [],
    weeklyPlan: store.weeklyPlan || null,
    dynamicState: store.dynamicState || null,
  };
}

function downloadBackup() {
  const payload = backupPayload();
  const text = JSON.stringify(payload, null, 2);
  const blob = new Blob([text], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `buildup-backup-${localToday()}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30000);
  notify("已导出备份（不含 API Key）；请妥善保存。", "success");
}

async function importBackupFile(file) {
  if (!file) return;
  let raw;
  try {
    raw = JSON.parse(await file.text());
  } catch {
    notify("备份文件不是有效的 JSON。", "error");
    return;
  }
  if (!raw || typeof raw !== "object" || raw.app !== "BUILDUP") {
    notify("备份文件格式不匹配：需要 BUILDUP 直连模式导出的 JSON。", "error");
    return;
  }
  const next = normalizeStore({
    settings: {
      ...store.settings,
      athleteId: raw.settings?.athleteId ?? store.settings.athleteId,
      apiBase: raw.settings?.apiBase ?? store.settings.apiBase,
      apiKey: store.settings.apiKey,
    },
    reviews: raw.reviews,
    goals: raw.goals,
    coachProfile: raw.coachProfile,
    strengthCheckins: raw.strengthCheckins,
    pushedEvents: raw.pushedEvents,
    weeklyPlan: raw.weeklyPlan,
    dynamicState: raw.dynamicState,
  });
  store = next;
  persist();
  notify("备份已导入；页面即将刷新。", "success");
  window.setTimeout(() => window.location.reload(), 900);
}

// --- Direct-mode UI additions ------------------------------------------------

function setupDirectUi() {
  if (!window.__BUILDUP_DIRECT__) return;
  const section = document.getElementById("directBackupSection");
  if (section) section.hidden = false;
  const exportBtn = document.getElementById("exportBackupBtn");
  const importBtn = document.getElementById("importBackupBtn");
  const fileInput = document.getElementById("importBackupFile");
  if (exportBtn) exportBtn.addEventListener("click", downloadBackup);
  if (importBtn && fileInput) {
    importBtn.addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", () => {
      const file = fileInput.files && fileInput.files[0];
      fileInput.value = "";
      void importBackupFile(file);
    });
  }
  const sidebarNote = document.querySelector(".sidebar-note p");
  if (sidebarNote) {
    sidebarNote.textContent =
      "纯前端直连：页面直接请求 intervals.icu；API Key 与数据只保存在当前浏览器 localStorage。";
  }
  const keyHint = document.getElementById("settingsApiKeyHint");
  if (keyHint) {
    keyHint.textContent =
      "Key 只保存在当前浏览器 localStorage，直接用于浏览器端 Basic Auth；不会上传到第三方服务器。清除浏览器数据前请先导出备份。";
  }
  const baseHint = document.getElementById("settingsApiBaseHint");
  if (baseHint) {
    baseHint.textContent = "默认官方地址；直连模式下需该地址允许浏览器 CORS（intervals.icu 已允许 file:// 的 Origin: null）。";
  }
  const footer = document.querySelector(".content-foot");
  if (footer) {
    const spans = footer.querySelectorAll("span");
    if (spans.length >= 2) {
      spans[1].textContent = "纯前端直连模式 · API Key、复盘、目标、课表与力量打卡保存在浏览器 localStorage";
    }
  }
  document.addEventListener(
    "click",
    (event) => {
      const target = event.target instanceof Element ? event.target : null;
      const link = target ? target.closest('a[href="/coach-model"]') : null;
      if (!link) return;
      event.preventDefault();
      try {
        const blob = new Blob([MODEL_DOC() || "# COACH_MODEL\n\n模型文档未包含。"], {
          type: "text/markdown;charset=utf-8",
        });
        const url = URL.createObjectURL(blob);
        const opened = window.open(url, "_blank");
        if (!opened) window.location.href = url;
        window.setTimeout(() => URL.revokeObjectURL(url), 60000);
      } catch {
        notify("模型文档无法打开。", "error");
      }
    },
    true
  );
  // Keep the honest direct-mode label in the topbar once the app settles.
  const labelSync = () => {
    const sync = document.querySelector("#syncState");
    if (sync) sync.title = "纯前端直连模式 · 数据直接来自 intervals.icu";
  };
  labelSync();
  window.setTimeout(labelSync, 800);
}

function bootDirectUi() {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setupDirectUi);
  } else {
    setupDirectUi();
  }
}

bootDirectUi();

window.__BUILDUP_DIRECT_API__ = directApi;

export { directApi };
