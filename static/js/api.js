/* Thin fetch wrapper around the local BUILDUP backend. */

import { directApi } from "./direct-engine.js";

export class ApiError extends Error {
  constructor(message, { status = 0, code = "request_failed", fields = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

function buildQuery(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === false || value === "") return;
    search.set(key, value === true ? "1" : String(value));
  });
  const query = search.toString();
  return query ? `?${query}` : "";
}

async function request(path, { method = "GET", body, signal } = {}) {
  let response;
  try {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    response = await fetch(path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
      cache: "no-store",
    });
  } catch (error) {
    if (error?.name === "AbortError") throw error;
    throw new ApiError("无法连接本地后端，请确认 BUILDUP 服务仍在运行。", {
      code: "local_unreachable",
    });
  }

  if (response.status === 204) return null;

  let payload = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const error = payload?.error || {};
    throw new ApiError(error.message || `请求失败（HTTP ${response.status}），请稍后重试。`, {
      status: response.status,
      code: error.code || "request_failed",
      fields: Array.isArray(error.fields) ? error.fields : null,
    });
  }

  if (payload === null) {
    throw new ApiError("本地服务返回了无法解析的响应。", {
      status: response.status,
      code: "invalid_response",
    });
  }
  return payload;
}

const encode = (value) => encodeURIComponent(String(value));

const backendApi = {
  getHealth(settings = {}) {
    return request("/api/health", settings);
  },

  getStatus() {
    return request("/api/status");
  },

  saveSettings(payload) {
    return request("/api/settings", { method: "POST", body: payload });
  },

  testConnection(payload) {
    return request("/api/connection/test", { method: "POST", body: payload });
  },

  getDay({ date, today, refresh = false } = {}) {
    return request(`/api/day${buildQuery({ date, today, refresh })}`);
  },

  getPlanning({ days = 90, today, refresh = false } = {}) {
    return request(`/api/planning${buildQuery({ days, today, refresh })}`);
  },

  getActivities(oldest, newest) {
    return request(`/api/activities${buildQuery({ oldest, newest })}`);
  },

  getWellness(oldest, newest) {
    return request(`/api/wellness${buildQuery({ oldest, newest })}`);
  },

  getEvents(oldest, newest) {
    return request(`/api/events${buildQuery({ oldest, newest })}`);
  },

  getReview(date) {
    return request(`/api/reviews/${encode(date)}`);
  },

  saveReview(date, review) {
    return request(`/api/reviews/${encode(date)}`, { method: "PUT", body: review });
  },

  deleteReview(date) {
    return request(`/api/reviews/${encode(date)}`, { method: "DELETE" });
  },

  listGoals() {
    return request("/api/goals");
  },

  createGoal(goal) {
    return request("/api/goals", { method: "POST", body: goal });
  },

  updateGoal(id, goal) {
    return request(`/api/goals/${encode(id)}`, { method: "PUT", body: goal });
  },

  deleteGoal(id) {
    return request(`/api/goals/${encode(id)}`, { method: "DELETE" });
  },

  getCoach({ today, refresh = false } = {}) {
    return request(`/api/coach${buildQuery({ today, refresh })}`);
  },

  saveCoachProfile(profile, { today } = {}) {
    return request(`/api/coach/profile${buildQuery({ today })}`, {
      method: "PUT",
      body: profile,
    });
  },

  saveStrengthCheckin(date, payload) {
    return request(`/api/coach/strength/${encode(date)}`, {
      method: "PUT",
      body: payload,
    });
  },

  pushCoach(payload) {
    return request("/api/coach/push", { method: "POST", body: payload });
  },
};

// Direct mode (index.html opened via file://) bypasses the local backend
// entirely: directApi talks to intervals.icu and keeps data in localStorage.
export const api = window.__BUILDUP_DIRECT__ ? directApi : backendApi;
