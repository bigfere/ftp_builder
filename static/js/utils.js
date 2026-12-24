/* Pure formatting, date and small UI helpers shared across the SPA. */

const DAY_MS = 86400000;

export function pad2(value) {
  return String(value).padStart(2, "0");
}

export function toISODate(dateObj) {
  return `${dateObj.getFullYear()}-${pad2(dateObj.getMonth() + 1)}-${pad2(dateObj.getDate())}`;
}

export function todayISO() {
  return toISODate(new Date());
}

export function parseISO(value) {
  if (typeof value !== "string") return new Date(NaN);
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return new Date(NaN);
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
}

export function isValidISODate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ""))) return false;
  const parsed = parseISO(value);
  return !Number.isNaN(parsed.getTime()) && toISODate(parsed) === value;
}

export function addDaysISO(value, offset) {
  const dateObj = parseISO(value);
  if (Number.isNaN(dateObj.getTime())) return value;
  dateObj.setDate(dateObj.getDate() + offset);
  return toISODate(dateObj);
}

export function daysBetweenISO(fromISO, toISO) {
  const from = parseISO(fromISO);
  const to = parseISO(toISO);
  if (Number.isNaN(from.getTime()) || Number.isNaN(to.getTime())) return null;
  return Math.round((to.getTime() - from.getTime()) / DAY_MS);
}

const WEEKDAYS_CN = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

export function weekdayCN(value) {
  const dateObj = parseISO(value);
  return Number.isNaN(dateObj.getTime()) ? "" : WEEKDAYS_CN[dateObj.getDay()];
}

export function formatMonthDayCN(value) {
  const dateObj = parseISO(value);
  if (Number.isNaN(dateObj.getTime())) return "--";
  return `${dateObj.getMonth() + 1}月${dateObj.getDate()}日`;
}

export function formatFullDateCN(value, { weekday = true } = {}) {
  const dateObj = parseISO(value);
  if (Number.isNaN(dateObj.getTime())) return "--";
  const base = `${dateObj.getFullYear()}年${dateObj.getMonth() + 1}月${dateObj.getDate()}日`;
  return weekday ? `${base} · ${WEEKDAYS_CN[dateObj.getDay()]}` : base;
}

export function formatDotDate(value) {
  const dateObj = parseISO(value);
  if (Number.isNaN(dateObj.getTime())) return "--";
  return `${dateObj.getFullYear()}.${pad2(dateObj.getMonth() + 1)}.${pad2(dateObj.getDate())}`;
}

export function formatMonthDay(value) {
  const dateObj = parseISO(value);
  if (Number.isNaN(dateObj.getTime())) return "--";
  return `${pad2(dateObj.getMonth() + 1)}.${pad2(dateObj.getDate())}`;
}

export function formatTime(value) {
  let dateObj;
  if (value instanceof Date) {
    dateObj = value;
  } else if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}T/.test(value)) {
    dateObj = new Date(value);
  } else {
    dateObj = new Date(value);
  }
  if (!dateObj || Number.isNaN(dateObj.getTime())) return "--";
  return `${pad2(dateObj.getHours())}:${pad2(dateObj.getMinutes())}`;
}

export function formatDateTime(value) {
  const dateObj = new Date(value);
  if (Number.isNaN(dateObj.getTime())) return "--";
  return `${toISODate(dateObj)} ${formatTime(dateObj)}`;
}

export function escapeHTML(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function isFiniteNumber(value) {
  return typeof value === "number" && Number.isFinite(value);
}

export function fmtNumber(value, digits = 0) {
  if (!isFiniteNumber(value)) return "--";
  return value.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtSigned(value, digits = 1) {
  if (!isFiniteNumber(value)) return "--";
  const formatted = Math.abs(value).toFixed(digits);
  if (value > 0) return `+${formatted}`;
  if (value < 0) return `-${formatted}`;
  return (0).toFixed(digits);
}

/** Loads are usually integers, but TSS can occasionally contain decimals. */
export function fmtLoad(value) {
  if (!isFiniteNumber(value)) return "--";
  const rounded = Math.round(value * 10) / 10;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
}

export function fmtDuration(seconds) {
  if (!isFiniteNumber(seconds) || seconds < 0) return "--";
  const total = Math.round(seconds);
  if (total < 60) return `${total}s`;
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  if (hours > 0) return minutes > 0 ? `${hours}h ${pad2(minutes)}m` : `${hours}h`;
  return `${minutes}m`;
}

export function fmtDurationLong(seconds) {
  if (!isFiniteNumber(seconds) || seconds < 0) return "--";
  const total = Math.round(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  if (hours > 0) return minutes > 0 ? `${hours} 小时 ${minutes} 分` : `${hours} 小时`;
  if (minutes > 0) return `${minutes} 分钟`;
  return `${total} 秒`;
}

export function fmtDistance(meters) {
  if (!isFiniteNumber(meters) || meters <= 0) return "--";
  if (meters < 1000) return `${Math.round(meters)} m`;
  return `${(meters / 1000).toFixed(1)} km`;
}

export function fmtKmValue(meters) {
  if (!isFiniteNumber(meters) || meters <= 0) return "--";
  return (meters / 1000).toFixed(1);
}

export function fmtPace(secondsPerKm) {
  if (!isFiniteNumber(secondsPerKm) || secondsPerKm <= 0) return "--";
  let total = Math.round(secondsPerKm);
  let minutes = Math.floor(total / 60);
  let seconds = total % 60;
  if (seconds === 60) {
    minutes += 1;
    seconds = 0;
  }
  return `${minutes}:${pad2(seconds)}`;
}

export function fmtSleep(seconds) {
  if (!isFiniteNumber(seconds) || seconds <= 0) return "--";
  let totalMinutes = Math.round(seconds / 60);
  let hours = Math.floor(totalMinutes / 60);
  let minutes = totalMinutes % 60;
  if (minutes === 60) {
    hours += 1;
    minutes = 0;
  }
  if (hours > 0) return `${hours}h ${pad2(minutes)}m`;
  return `${minutes}m`;
}

export function fmtHours(seconds) {
  if (!isFiniteNumber(seconds)) return "--";
  return `${(seconds / 3600).toFixed(1)}h`;
}

export function fmtHoursTarget(hours) {
  if (!isFiniteNumber(hours)) return "--";
  return `${Number.isInteger(hours) ? hours : hours.toFixed(1)}h`;
}

export function fmtPercent(value, digits = 0) {
  if (!isFiniteNumber(value)) return "--";
  return `${value.toFixed(digits)}%`;
}

export function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

/** Progress toward a target. mode "higher" = more is better; "lower" = lower is better. */
export function progressPercent(current, target, mode = "higher") {
  if (!isFiniteNumber(current) || !isFiniteNumber(target)) return null;
  if (mode === "lower") {
    if (current <= 0 || target <= 0) return null;
    return (target / current) * 100;
  }
  if (target <= 0) return null;
  return (current / target) * 100;
}

export function progressLabel(pct) {
  if (!isFiniteNumber(pct)) return "--";
  return `${Math.max(0, Math.round(pct))}%`;
}

export function progressWidth(pct) {
  if (!isFiniteNumber(pct)) return 0;
  return clamp(pct, 0, 100);
}

export function initialsFor(name) {
  const cleaned = String(name || "").trim();
  if (!cleaned) return "BU";
  if (/[\u3400-\u9fff]/.test(cleaned)) return cleaned.slice(0, 2);
  const parts = cleaned.split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] || "") + (parts[1]?.[0] || "")).toUpperCase() || "BU";
}

const SPORT_MAP = {
  Ride: { label: "骑行", icon: "i-bike", tone: "bike" },
  VirtualRide: { label: "室内骑行", icon: "i-bike", tone: "bike" },
  GravelRide: { label: "砾石路骑行", icon: "i-bike", tone: "bike" },
  MountainBikeRide: { label: "山地骑行", icon: "i-bike", tone: "bike" },
  EBikeRide: { label: "电助力骑行", icon: "i-bike", tone: "bike" },
  EMountainBikeRide: { label: "电助力山地", icon: "i-bike", tone: "bike" },
  TrackRide: { label: "场地骑行", icon: "i-bike", tone: "bike" },
  Cyclocross: { label: "公路越野", icon: "i-bike", tone: "bike" },
  Run: { label: "跑步", icon: "i-run", tone: "run" },
  TrailRun: { label: "越野跑", icon: "i-run", tone: "run" },
  VirtualRun: { label: "室内跑步", icon: "i-run", tone: "run" },
  TreadmillRun: { label: "跑步机", icon: "i-run", tone: "run" },
  Swim: { label: "游泳", icon: "i-swim", tone: "swim" },
  OpenWaterSwim: { label: "公开水域游泳", icon: "i-swim", tone: "swim" },
  WeightTraining: { label: "力量训练", icon: "i-strength", tone: "strength" },
  Workout: { label: "综合训练", icon: "i-strength", tone: "strength" },
  Crossfit: { label: "综合体能", icon: "i-strength", tone: "strength" },
  HighIntensityIntervalTraining: { label: "高强度间歇", icon: "i-strength", tone: "strength" },
  Yoga: { label: "瑜伽 / 拉伸", icon: "i-lotus", tone: "other" },
  Pilates: { label: "普拉提", icon: "i-lotus", tone: "other" },
  Walk: { label: "步行", icon: "i-run", tone: "other" },
  Hike: { label: "徒步", icon: "i-run", tone: "other" },
  Rowing: { label: "划船", icon: "i-activity", tone: "other" },
  VirtualRow: { label: "室内划船", icon: "i-activity", tone: "other" },
  AlpineSki: { label: "高山滑雪", icon: "i-activity", tone: "other" },
  NordicSki: { label: "越野滑雪", icon: "i-activity", tone: "other" },
  Other: { label: "其他训练", icon: "i-activity", tone: "other" },
};

export function sportMeta(type) {
  const raw = String(type || "").trim();
  if (!raw) return { label: "训练", icon: "i-activity", tone: "other" };
  if (SPORT_MAP[raw]) return SPORT_MAP[raw];
  const lower = raw.toLowerCase();
  if (/virtualride|gravel|bike|cycling|ride/.test(lower)) {
    return { label: raw, icon: "i-bike", tone: "bike" };
  }
  if (/trailrun|run/.test(lower)) return { label: raw, icon: "i-run", tone: "run" };
  if (/swim/.test(lower)) return { label: raw, icon: "i-swim", tone: "swim" };
  if (/weight|strength|workout|crossfit|hiit/.test(lower)) {
    return { label: raw, icon: "i-strength", tone: "strength" };
  }
  if (/yoga|pilates|mobility|stretch/.test(lower)) {
    return { label: raw, icon: "i-lotus", tone: "other" };
  }
  return { label: raw, icon: "i-activity", tone: "other" };
}

export function eventTone(category) {
  const cat = String(category || "").toUpperCase();
  if (cat === "WORKOUT") return "workout";
  if (cat === "RACE_A") return "race-a";
  if (cat === "RACE_B") return "race-b";
  if (cat === "RACE_C") return "race-c";
  if (cat === "NOTE") return "note";
  if (["SICK", "INJURED", "HOLIDAY"].includes(cat)) return "status";
  if (cat === "TARGET") return "race-a";
  return "note";
}

export function priorityClass(priority) {
  const p = String(priority || "").toUpperCase();
  if (p === "A" || p === "B" || p === "C") return `priority-badge--${p.toLowerCase()}`;
  return "";
}

export function priorityLabel(priority) {
  const p = String(priority || "").toUpperCase();
  return ["A", "B", "C"].includes(p) ? `${p} 级` : "目标";
}

export const RATING_DESCRIPTORS = {
  rpe: { 1: "很轻松", 2: "轻松", 3: "适中", 4: "吃力", 5: "极限" },
  fatigue: { 1: "精力充沛", 2: "状态不错", 3: "有些疲劳", 4: "明显疲劳", 5: "非常疲惫" },
  mood: { 1: "很低落", 2: "有些低落", 3: "一般", 4: "不错", 5: "很棒" },
};

export function ratingValueText(kind, value) {
  if (!Number.isInteger(value) || value < 1 || value > 5) return "未评分";
  const label = RATING_DESCRIPTORS[kind]?.[value];
  return label ? `${value} / 5 · ${label}` : `${value} / 5`;
}

export function ratingLabel(kind, value) {
  if (!Number.isInteger(value) || value < 1 || value > 5) return "未评分";
  const label = RATING_DESCRIPTORS[kind]?.[value];
  return label ? `${value} / 5 · ${label}` : `${value} / 5`;
}

export function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
