/* Offline single-file snapshot shim for BUILDUP.html.
 * Intercepts same-origin /api/* calls and serves embedded snapshot data.
 * Reviews, goals and strength check-ins are persisted in this browser's
 * localStorage; live sync, profile re-planning and calendar push are disabled.
 */
(() => {
  "use strict";

  const DATA = window.__BUILDUP_STATIC__ || {};
  const KEY = "buildup.static.v1";
  const statusVersion = (DATA.status && DATA.status.version) || "1.2.0";
  const modelDoc = DATA.modelDoc || "";

  function readStore() {
    try {
      const parsed = JSON.parse(window.localStorage.getItem(KEY) || "{}");
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
      return {};
    }
  }

  const store = readStore();

  function saveStore() {
    try {
      window.localStorage.setItem(KEY, JSON.stringify(store));
      return true;
    } catch {
      return false;
    }
  }

  function clone(value) {
    return value == null ? value : JSON.parse(JSON.stringify(value));
  }

  function nowIso() {
    return new Date().toISOString();
  }

  function localToday() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }

  function json(data, status = 200) {
    return new Response(JSON.stringify(data), {
      status,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    });
  }

  function fail(status, code, message) {
    return json({ ok: false, error: { code, message } }, status);
  }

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

  function snapshotReview(date) {
    const reviews = DATA.reviews && typeof DATA.reviews === "object" ? DATA.reviews : {};
    return reviews[date] ? clone(reviews[date]) : emptyReview(date);
  }

  function reviewFor(date) {
    const local = store.reviews && typeof store.reviews === "object" ? store.reviews : {};
    if (Object.prototype.hasOwnProperty.call(local, date)) {
      const value = local[date];
      return value ? clone(value) : emptyReview(date);
    }
    return snapshotReview(date);
  }

  function goalsFor() {
    if (Array.isArray(store.goals)) return clone(store.goals);
    return clone(DATA.goals || []);
  }

  function coachFor() {
    const coach = clone(DATA.coach || {});
    const checkins = {
      ...(coach.strengthCheckins || {}),
      ...((store.checkins && typeof store.checkins === "object" && store.checkins) || {}),
    };
    coach.strengthCheckins = checkins;
    const push = coach.push || {};
    const reason = "离线快照模式不支持推送与实时同步；请启动本地 BUILDUP 服务后使用。";
    coach.push = {
      ...push,
      available: false,
      reason,
      todayPushable: false,
      weekPushableDates: [],
      today: { ...(push.today || {}), pushable: false, willUpdate: false, reason },
      week: (push.week || []).map((item) => ({
        ...item,
        pushable: false,
        willUpdate: false,
        reason: item.reason || reason,
      })),
    };
    return coach;
  }

  function statusFor() {
    return {
      ...(DATA.status || {}),
      configured: true,
      apiKeySet: true,
      apiKeyMasked: "静态快照",
      configError: null,
      version: statusVersion,
    };
  }

  function dayFor(date) {
    const days = DATA.days && typeof DATA.days === "object" ? DATA.days : {};
    if (date) {
      if (days[date]) return clone(days[date]);
      if (date === localToday() && DATA.defaultDay) return clone(DATA.defaultDay);
      return null;
    }
    return clone(DATA.defaultDay || days[DATA.snapshotDate] || null);
  }

  function planningFor(days) {
    const plans = DATA.planning && typeof DATA.planning === "object" ? DATA.planning : {};
    const key = String(days);
    const fallback = plans["90"] || plans[Object.keys(plans)[0]] || {};
    return clone(plans[key] || fallback);
  }

  function validDate(value) {
    return /^\d{4}-\d{2}-\d{2}$/.test(value || "");
  }

  function normalizeReviewPayload(date, payload) {
    const ratings = payload && typeof payload.ratings === "object" ? payload.ratings : {};
    const pick = (key) => {
      const value = ratings[key];
      return Number.isInteger(value) && value >= 1 && value <= 5 ? value : null;
    };
    const existing = reviewFor(date);
    return {
      date,
      ratings: { rpe: pick("rpe"), fatigue: pick("fatigue"), mood: pick("mood") },
      highlights: String(payload?.highlights ?? "").trim(),
      issues: String(payload?.issues ?? "").trim(),
      adjustments: String(payload?.adjustments ?? "").trim(),
      createdAt: existing.createdAt || nowIso(),
      updatedAt: nowIso(),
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

  function cleanGoal(payload) {
    const source = payload && typeof payload === "object" ? payload : {};
    return {
      name: String(source.name ?? "").trim(),
      eventDate: String(source.eventDate ?? "").trim(),
      priority: ["A", "B", "C"].includes(source.priority) ? source.priority : "B",
      targetFtp: source.targetFtp ?? null,
      targetPaceSecs: source.targetPaceSecs ?? null,
      targetCtl: source.targetCtl ?? null,
      weeklyHours: source.weeklyHours ?? null,
      weeklyLoad: source.weeklyLoad ?? null,
      notes: String(source.notes ?? ""),
    };
  }

  function parseBody(init) {
    if (!init || init.body == null) return {};
    try {
      return typeof init.body === "string" ? JSON.parse(init.body) : init.body;
    } catch {
      return {};
    }
  }

  async function handleApi(method, path, query, init) {
    const body = parseBody(init);

    if (method === "GET" && path === "/api/health") {
      return json({ ok: true, service: "BUILDUP", version: statusVersion, static: true, time: nowIso() });
    }
    if (method === "GET" && path === "/api/status") {
      return json(statusFor());
    }
    if (method === "POST" && path === "/api/settings") {
      return fail(403, "static_readonly", "离线快照模式不修改连接设置；如需切换账户或刷新数据，请启动本地 BUILDUP 服务。");
    }
    if (method === "POST" && path === "/api/connection/test") {
      return fail(403, "static_readonly", "离线快照不连接 intervals.icu；请启动本地服务后测试连接。");
    }

    if (method === "GET" && path === "/api/day") {
      const date = query.get("date") || "";
      if (date && !validDate(date)) return fail(400, "invalid_date", "日期格式应为 YYYY-MM-DD。");
      const day = dayFor(date);
      if (!day) {
        return fail(
          404,
          "static_date_missing",
          `离线快照只包含 ${DATA.rangeStart || "?"} 至 ${DATA.rangeEnd || "?"} 的日期；未找到 ${date}。`
        );
      }
      return json(day);
    }

    if (method === "GET" && path === "/api/planning") {
      return json(planningFor(Number(query.get("days") || 90)));
    }

    if (method === "GET" && (path === "/api/coach" || path === "/api/coach/profile")) {
      return json(coachFor());
    }
    if (method === "PUT" && path === "/api/coach/profile") {
      return fail(403, "static_readonly", "离线快照模式不重新排课；修改 FTP、目标或可用时间请启动本地服务后保存画像。");
    }
    if (method === "POST" && path === "/api/coach/push") {
      return fail(403, "static_readonly", "离线快照模式不支持推送 intervals.icu；请启动本地服务后使用整周推送。");
    }

    const strengthMatch = path.match(/^\/api\/coach\/strength\/([^/]+)$/);
    if (strengthMatch) {
      const date = decodeURIComponent(strengthMatch[1]);
      if (!validDate(date)) return fail(400, "invalid_date", "日期格式应为 YYYY-MM-DD。");
      if (method === "PUT") {
        const routineId = body.routineId === "B" ? "B" : "A";
        const completed = Array.isArray(body.completed)
          ? Array.from(new Set(body.completed.map((item) => String(item))))
          : [];
        if (!store.checkins || typeof store.checkins !== "object") store.checkins = {};
        const record = { date, routineId, completed, updatedAt: nowIso() };
        store.checkins[date] = record;
        saveStore();
        return json({ checkin: record });
      }
    }

    const reviewMatch = path.match(/^\/api\/reviews\/([^/]+)$/);
    if (reviewMatch) {
      const date = decodeURIComponent(reviewMatch[1]);
      if (!validDate(date)) return fail(400, "invalid_date", "日期格式应为 YYYY-MM-DD。");
      if (method === "GET") {
        let sourceDate = date;
        if (!DATA.days?.[sourceDate] && sourceDate === localToday() && DATA.snapshotDate) {
          sourceDate = DATA.snapshotDate;
        }
        return json(reviewFor(sourceDate));
      }
      if (method === "PUT") {
        if (!store.reviews || typeof store.reviews !== "object") store.reviews = {};
        const saved = normalizeReviewPayload(date, body);
        store.reviews[date] = saved;
        saveStore();
        return json(saved);
      }
      if (method === "DELETE") {
        if (!store.reviews || typeof store.reviews !== "object") store.reviews = {};
        store.reviews[date] = null;
        saveStore();
        return new Response(null, { status: 204 });
      }
    }

    if (path === "/api/goals") {
      if (method === "GET") return json({ goals: goalsFor() });
      if (method === "POST") {
        const now = nowIso();
        const goal = { id: goalId(), ...cleanGoal(body), createdAt: now, updatedAt: now };
        store.goals = [...goalsFor(), goal];
        saveStore();
        return json(goal, 201);
      }
    }
    const goalMatch = path.match(/^\/api\/goals\/([^/]+)$/);
    if (goalMatch) {
      const id = decodeURIComponent(goalMatch[1]);
      const goals = goalsFor();
      if (method === "PUT") {
        const existing = goals.find((goal) => goal.id === id);
        if (!existing) return fail(404, "goal_not_found", "未找到该长线目标，可能已被删除。");
        const updated = {
          ...existing,
          ...cleanGoal(body),
          id,
          createdAt: existing.createdAt || nowIso(),
          updatedAt: nowIso(),
        };
        store.goals = goals.map((goal) => (goal.id === id ? updated : goal));
        saveStore();
        return json(updated);
      }
      if (method === "DELETE") {
        store.goals = goals.filter((goal) => goal.id !== id);
        saveStore();
        return new Response(null, { status: 204 });
      }
    }

    return fail(404, "static_not_found", "离线快照未包含该接口；请启动本地服务后使用实时功能。");
  }

  const originalFetch = window.fetch ? window.fetch.bind(window) : null;

  window.fetch = async function (input, init = {}) {
    const rawUrl = typeof input === "string" ? input : input && input.url ? input.url : "";
    // Do not rely on resolving /api/... against a file:// base (browser
    // implementations differ); match the raw path instead.
    const marker = rawUrl.indexOf("/api/");
    if (marker < 0) {
      if (originalFetch) return originalFetch(input, init);
      throw new TypeError("fetch failed");
    }
    const rest = rawUrl.slice(marker);
    const queryStart = rest.indexOf("?");
    const path = queryStart >= 0 ? rest.slice(0, queryStart) : rest;
    const query = new URLSearchParams(queryStart >= 0 ? rest.slice(queryStart + 1) : "");
    const method = String(init.method || "GET").toUpperCase();
    return handleApi(method, path, query, init);
  };

  window.addEventListener("DOMContentLoaded", () => {
    const sidebarNote = document.querySelector(".sidebar-note p");
    if (sidebarNote) {
      sidebarNote.textContent =
        "离线快照：数据与页面已打包在本文件；复盘、长线目标与力量打卡保存在当前浏览器。";
    }

    // The normal UI marks the connection as live after loading; keep the chrome
    // honest in snapshot mode without disturbing the app's internal state.
    const markChrome = () => {
      const sync = document.querySelector("#syncState");
      if (sync) {
        const label = sync.querySelector("span");
        if (label && label.textContent !== "离线快照") label.textContent = "离线快照";
        sync.title = "离线快照，不连接实时数据";
      }
      const athleteMeta = document.querySelector(".athlete-copy small");
      if (athleteMeta) {
        const label = athleteMeta.querySelector("span");
        if (label && label.textContent !== "离线快照") label.textContent = "离线快照";
        athleteMeta.title = "离线快照，不连接实时数据";
      }
    };
    const observer = new MutationObserver(markChrome);
    ["#syncState", ".athlete-copy small"].forEach((selector) => {
      const node = document.querySelector(selector);
      if (node) {
        observer.observe(node, { childList: true, subtree: true, characterData: true });
      }
    });
    markChrome();
    window.setTimeout(markChrome, 300);
    window.setTimeout(markChrome, 900);
  });

  document.addEventListener(
    "click",
    (event) => {
      const target = event.target instanceof Element ? event.target : null;
      const link = target ? target.closest('a[href="/coach-model"]') : null;
      if (!link) return;
      event.preventDefault();
      try {
        const blob = new Blob([modelDoc || "# COACH_MODEL\n\n模型文档未包含在快照中。"], {
          type: "text/markdown;charset=utf-8",
        });
        const url = URL.createObjectURL(blob);
        const opened = window.open(url, "_blank");
        if (!opened) window.location.href = url;
        window.setTimeout(() => URL.revokeObjectURL(url), 60000);
      } catch {
        window.alert("模型文档未包含在快照中。");
      }
    },
    true
  );
})();
