/* Daily debrief: date navigation, plan vs actual, recovery snapshot, local review. */

import {
  addDaysISO,
  clamp,
  escapeHTML,
  eventTone,
  fmtDistance,
  fmtDuration,
  fmtKmValue,
  fmtLoad,
  fmtNumber,
  fmtSigned,
  fmtSleep,
  formatMonthDayCN,
  formatTime,
  formatDateTime,
  isValidISODate,
  ratingValueText,
  sportMeta,
  todayISO,
  weekdayCN,
} from "./utils.js";
import { buildReviewMarkdown, markdownFilename } from "./markdown.js";
import { GROUP_LABELS, coachPlanCardsHTML } from "./coach-ui.js";

const $ = (selector) => document.querySelector(selector);
const RATING_KINDS = ["rpe", "fatigue", "mood"];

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

function normalizeReview(raw, date) {
  const base = emptyReview(date);
  if (!raw || typeof raw !== "object") return base;
  const ratings = raw.ratings && typeof raw.ratings === "object" ? raw.ratings : {};
  RATING_KINDS.forEach((kind) => {
    const value = Number(ratings[kind]);
    base.ratings[kind] = Number.isInteger(value) && value >= 1 && value <= 5 ? value : null;
  });
  base.highlights = typeof raw.highlights === "string" ? raw.highlights : "";
  base.issues = typeof raw.issues === "string" ? raw.issues : "";
  base.adjustments = typeof raw.adjustments === "string" ? raw.adjustments : "";
  base.createdAt = typeof raw.createdAt === "string" ? raw.createdAt : null;
  base.updatedAt = typeof raw.updatedAt === "string" ? raw.updatedAt : null;
  return base;
}

function skeletonCards(count = 2) {
  return Array.from({ length: count }, () => '<div class="skeleton skeleton-card"></div>').join("");
}

function emptyState({ icon, title, text, action = null }) {
  return `
    <div class="empty-state empty-state--compact">
      <span class="empty-icon"><svg class="icon"><use href="#${icon}"></use></svg></span>
      <h4>${escapeHTML(title)}</h4>
      <p>${escapeHTML(text)}</p>
      ${
        action
          ? `<button class="btn btn--soft btn--sm" type="button" data-action="${action.action}">${escapeHTML(action.label)}</button>`
          : ""
      }
    </div>
  `;
}

function errorTitle(code) {
  switch (code) {
    case "upstream_auth":
      return "API Key 无效或没有访问权限";
    case "upstream_not_found":
      return "找不到对应的运动员数据";
    case "upstream_timeout":
      return "连接 intervals.icu 超时";
    case "upstream_unreachable":
      return "暂时无法连接 intervals.icu";
    case "rate_limited":
      return "请求过于频繁，稍后再试";
    case "not_configured":
    case "invalid_config":
      return "连接配置需要更新";
    default:
      return "训练数据同步失败";
  }
}

function recoveryZoneClass(tone) {
  return `status-pill tone-${["good", "warn", "danger", "info"].includes(tone) ? tone : "muted"}`;
}

export function createDailyController(ctx) {
  const els = {
    view: $("#view-daily"),
    dayTitle: $("#dayTitle"),
    dayHint: $("#dayHint"),
    dayHintText: $("#dayHintText"),
    dateInput: $("#dateInput"),
    prevBtn: $("#prevDayBtn"),
    nextBtn: $("#nextDayBtn"),
    todayBtn: $("#todayBtn"),
    banner: $("#dailyBanner"),
    kpiLoad: $("#kpiLoad"),
    kpiLoadMeta: $("#kpiLoadMeta"),
    kpiDuration: $("#kpiDuration"),
    kpiDurationMeta: $("#kpiDurationMeta"),
    kpiDistance: $("#kpiDistance"),
    kpiDistanceMeta: $("#kpiDistanceMeta"),
    kpiCompletion: $("#kpiCompletion"),
    kpiCompletionMeta: $("#kpiCompletionMeta"),
    planCount: $("#planCount"),
    actualCount: $("#actualCount"),
    compareChips: $("#compareChips"),
    planList: $("#planList"),
    actualList: $("#actualList"),
    mobilityPanel: $("#mobilityPanel"),
    mobilityContent: $("#mobilityContent"),
    mobilityMeta: $("#mobilityMeta"),
    mobilityCount: $("#mobilityCount"),
    recoveryAsOf: $("#recoveryAsOf"),
    tsbZone: $("#tsbZone"),
    tsbValue: $("#tsbValue"),
    tsbNote: $("#tsbNote"),
    tsbMarker: $("#tsbMarker"),
    recCtl: $("#recCtl"),
    recAtl: $("#recAtl"),
    recRhr: $("#recRhr"),
    recHrv: $("#recHrv"),
    recSleep: $("#recSleep"),
    recWeight: $("#recWeight"),
    saveState: $("#saveState"),
    copyBtn: $("#copyMdBtn"),
    downloadBtn: $("#downloadMdBtn"),
    saveBtn: $("#saveReviewBtn"),
    reviewFields: $("#reviewFields"),
    reviewUpdated: $("#reviewUpdated"),
    noteHighlights: $("#noteHighlights"),
    noteIssues: $("#noteIssues"),
    noteAdjustments: $("#noteAdjustments"),
    ratingButtons: Array.from(document.querySelectorAll(".star-btn")),
    ratingValues: Object.fromEntries(
      RATING_KINDS.map((kind) => [kind, document.querySelector(`[data-rating-value="${kind}"]`)])
    ),
    ratingItems: Object.fromEntries(
      RATING_KINDS.map((kind) => [kind, document.querySelector(`[data-rating-item="${kind}"]`)])
    ),
  };
  const ratingButtonsByKind = Object.fromEntries(
    RATING_KINDS.map((kind) => [
      kind,
      Array.from(document.querySelectorAll(`.star-btn[data-rating="${kind}"]`)),
    ])
  );

  const s = {
    loaded: false,
    loading: false,
    dateTransition: false,
    currentDate: todayISO(),
    autoSelected: false,
    day: null,
    dayError: null,
    requestSeq: 0,
    lastRequestAuto: true,
    review: emptyReview(todayISO()),
    reviewDirty: false,
    reviewSaving: false,
    reviewSavePromise: null,
    reviewSaveTimer: null,
    reviewSaveError: null,
    lastSavedAt: null,
    editVersion: 0,
    autoErrorToastShown: false,
    epoch: 0,
    mobilityTimers: new Map(),
  };

  // --- Initial rendering ----------------------------------------------------

  function initialize() {
    els.dateInput.value = s.currentDate;
    updateReviewButtons();
    updateSaveState();
    renderDateHeader();
  }

  // --- Date controls --------------------------------------------------------

  function renderDateHeader() {
    const date = s.currentDate;
    els.dayTitle.innerHTML = `${escapeHTML(formatMonthDayCN(date))}<span class="title-weekday">${escapeHTML(weekdayCN(date))}</span>`;
    els.dateInput.value = date;
    const busy = s.loading || s.dateTransition || !s.loaded;
    els.prevBtn.disabled = busy;
    els.nextBtn.disabled = busy;
    els.dateInput.disabled = busy;
    els.todayBtn.disabled = busy || date === todayISO();
    const showHint = Boolean(s.autoSelected && date !== todayISO() && !s.loading);
    els.dayHint.hidden = !showHint;
    if (showHint) {
      els.dayHintText.textContent = `今天暂无训练或恢复记录，已定位到最近有数据的 ${formatMonthDayCN(date)}（${weekdayCN(date)}）。`;
    }
  }

  async function changeDate(target) {
    if (s.loading || s.dateTransition || !s.loaded) return;
    if (!isValidISODate(target)) {
      renderDateHeader();
      return;
    }
    if (target === s.currentDate) {
      renderDateHeader();
      return;
    }
    s.dateTransition = true;
    renderDateHeader();
    updateReviewButtons();
    try {
      const saved = await flushReview();
      if (!saved) {
        s.dateTransition = false;
        renderDateHeader();
        updateReviewButtons();
        ctx.toast("复盘尚未保存，暂未切换日期。请稍后重试。", "error");
        return;
      }
      s.dateTransition = false;
      await loadDay({ auto: false, date: target, refresh: false });
    } catch (error) {
      s.dateTransition = false;
      renderDateHeader();
      updateReviewButtons();
      ctx.toast(error?.message || "日期切换失败，请重试。", "error");
    }
  }

  // --- Review state & persistence ------------------------------------------

  function populateReviewFields() {
    els.noteHighlights.value = s.review.highlights || "";
    els.noteIssues.value = s.review.issues || "";
    els.noteAdjustments.value = s.review.adjustments || "";
    renderRatings();
  }

  function renderRatings() {
    RATING_KINDS.forEach((kind) => {
      const value = s.review.ratings[kind] ?? null;
      els.ratingItems[kind]?.classList.toggle("has-rating", value != null);
      if (els.ratingValues[kind]) {
        els.ratingValues[kind].textContent = ratingValueText(kind, value);
      }
      ratingButtonsByKind[kind].forEach((button) => {
        const buttonValue = Number(button.dataset.value);
        button.classList.toggle("is-filled", value != null && buttonValue <= value);
        button.classList.remove("is-hover");
        button.setAttribute("aria-pressed", value === buttonValue ? "true" : "false");
      });
    });
  }

  function updateReviewButtons() {
    const busy = s.loading || s.dateTransition || !s.loaded;
    els.reviewFields.disabled = busy;
    els.saveBtn.disabled = busy || s.reviewSaving;
    els.copyBtn.disabled = busy || s.dateTransition;
    els.downloadBtn.disabled = busy || s.dateTransition;
  }

  function updateSaveState() {
    let tone = "";
    let text = "";
    if (s.reviewSaving) {
      tone = "is-saving";
      text = "保存中…";
    } else if (s.reviewSaveError) {
      tone = "is-error";
      text = "保存失败 · 请重试";
    } else if (s.reviewDirty) {
      tone = "is-dirty";
      text = "有未保存更改";
    } else if (s.lastSavedAt) {
      tone = "is-saved";
      text = `已保存 ${formatTime(s.lastSavedAt)}`;
    } else if (!s.loaded || s.loading) {
      tone = "is-saving";
      text = "加载中…";
    } else {
      tone = "";
      text = "更改会自动保存";
    }
    els.saveState.className = `save-state ${tone}`.trim();
    const dot = els.saveState.querySelector(".status-dot");
    const label = els.saveState.querySelector("span");
    if (dot) dot.className = "status-dot";
    if (label) label.textContent = text;

    if (s.reviewSaveError) {
      els.reviewUpdated.textContent = "复盘保存失败，请检查本地服务或 data/ 目录权限后重试。";
    } else if (s.reviewSaving) {
      els.reviewUpdated.textContent = "正在写入本机 data/reviews.json…";
    } else if (s.lastSavedAt) {
      els.reviewUpdated.textContent = `复盘已保存于 ${formatDateTime(s.lastSavedAt)} · 仅保存在本机 data/reviews.json。`;
    } else if (s.loading || !s.loaded) {
      els.reviewUpdated.textContent = "正在读取本机复盘与训练数据…";
    } else {
      els.reviewUpdated.textContent = "复盘仅保存在本机 data/reviews.json，更改会自动保存。";
    }
  }

  function markDirty() {
    if (s.loading) return;
    s.editVersion += 1;
    s.reviewDirty = true;
    s.reviewSaveError = null;
    s.autoErrorToastShown = false;
    updateSaveState();
    updateReviewButtons();
    scheduleAutoSave();
  }

  function scheduleAutoSave(delay = 1300) {
    if (s.reviewSaveTimer) clearTimeout(s.reviewSaveTimer);
    s.reviewSaveTimer = setTimeout(() => {
      s.reviewSaveTimer = null;
      void saveReview({ silent: true });
    }, delay);
  }

  async function saveReview({ silent = false, force = false } = {}) {
    if (s.reviewSaveTimer) {
      clearTimeout(s.reviewSaveTimer);
      s.reviewSaveTimer = null;
    }
    if (s.loading) return false;

    if (s.reviewSaving && s.reviewSavePromise) {
      const prior = await s.reviewSavePromise.catch(() => false);
      if (!prior) return false;
      if (!s.reviewDirty && !force) return true;
    }
    if (!s.reviewDirty && !force) return true;

    const dateToSave = s.currentDate;
    const epochAtStart = s.epoch;
    const versionAtStart = s.editVersion;
    const payload = {
      ratings: {
        rpe: s.review.ratings.rpe ?? null,
        fatigue: s.review.ratings.fatigue ?? null,
        mood: s.review.ratings.mood ?? null,
      },
      highlights: s.review.highlights,
      issues: s.review.issues,
      adjustments: s.review.adjustments,
    };

    s.reviewSaving = true;
    s.reviewSaveError = null;
    updateReviewButtons();
    updateSaveState();

    const promise = (async () => {
      try {
        const saved = await ctx.api.saveReview(dateToSave, payload);
        if (s.epoch !== epochAtStart || s.currentDate !== dateToSave) {
          return true;
        }
        s.review.updatedAt = saved?.updatedAt || null;
        s.review.createdAt = saved?.createdAt || s.review.createdAt;
        s.lastSavedAt = saved?.updatedAt || null;
        if (versionAtStart === s.editVersion) s.reviewDirty = false;
        s.reviewSaveError = null;
        if (s.reviewDirty) scheduleAutoSave(700);
        return true;
      } catch (error) {
        if (s.epoch !== epochAtStart || s.currentDate !== dateToSave) return false;
        s.reviewSaveError = error;
        if (!silent) {
          ctx.toast(error?.message || "复盘保存失败，请重试。", "error");
        } else if (!s.autoErrorToastShown) {
          s.autoErrorToastShown = true;
          ctx.toast("自动保存失败，请稍后点击「保存复盘」重试。", "error");
        }
        return false;
      } finally {
        if (s.epoch === epochAtStart) {
          s.reviewSaving = false;
          s.reviewSavePromise = null;
          updateReviewButtons();
          updateSaveState();
        }
      }
    })();
    s.reviewSavePromise = promise;
    return promise;
  }

  async function flushReview() {
    if (s.loading) return true;
    if (s.reviewSaveTimer) {
      clearTimeout(s.reviewSaveTimer);
      s.reviewSaveTimer = null;
    }
    if (s.reviewSaving && s.reviewSavePromise) {
      const ok = await s.reviewSavePromise.catch(() => false);
      if (!ok) return false;
    }
    if (!s.reviewDirty) return true;
    return saveReview({ silent: true });
  }

  function applyReview(raw, date) {
    s.review = normalizeReview(raw, date);
    s.reviewDirty = false;
    s.reviewSaveError = null;
    s.lastSavedAt = s.review.updatedAt || null;
    s.autoErrorToastShown = false;
    populateReviewFields();
    updateReviewButtons();
    updateSaveState();
  }

  function resetReviewForDate(date) {
    s.review = emptyReview(date);
    s.reviewDirty = false;
    s.reviewSaveError = null;
    s.lastSavedAt = null;
    s.autoErrorToastShown = false;
    s.editVersion += 1;
    populateReviewFields();
  }

  // --- Local actions --------------------------------------------------------

  async function handleManualSave() {
    if (s.loading || !s.loaded) return;
    const saved = await saveReview({ force: true, silent: false });
    if (saved) ctx.toast("复盘已保存到本机。", "success");
  }

  function markdownText() {
    return buildReviewMarkdown({
      date: s.currentDate,
      day: s.day,
      review: s.review,
      athlete: ctx.state.athlete,
    });
  }

  function fallbackCopy(text) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.left = "-9999px";
    area.style.top = "0";
    document.body.appendChild(area);
    area.select();
    let success = false;
    try {
      success = document.execCommand("copy");
    } catch {
      success = false;
    }
    area.remove();
    if (!success) throw new Error("copy-failed");
  }

  async function copyMarkdown() {
    if (s.loading || !s.loaded) return;
    const markdown = markdownText();
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(markdown);
      } else {
        fallbackCopy(markdown);
      }
      ctx.toast("今日复盘 Markdown 已复制到剪贴板。", "success");
    } catch {
      try {
        fallbackCopy(markdown);
        ctx.toast("今日复盘 Markdown 已复制到剪贴板。", "success");
      } catch {
        ctx.toast("复制失败，请尝试右侧的下载 Markdown 按钮。", "error");
      }
    }
  }

  function downloadMarkdown() {
    if (s.loading || !s.loaded) return;
    const markdown = markdownText();
    const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = markdownFilename(s.currentDate);
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    ctx.toast("Markdown 文件已生成。", "success");
  }

  // --- Banners & empty states ----------------------------------------------

  function setupBanner(reason = "") {
    return `
      <div class="banner banner--setup">
        <span class="banner-icon"><svg class="icon"><use href="#i-plug"></use></svg></span>
        <div class="banner-copy">
          <strong>连接 intervals.icu，开始同步训练数据</strong>
          <p>${escapeHTML(
            reason ||
              "填入 API Key 后即可自动同步计划、训练、恢复与赛事。当前仍可使用本地复盘与长线目标。"
          )}</p>
        </div>
        <div class="banner-actions">
          <button class="btn btn--primary" type="button" data-action="open-settings">配置连接</button>
        </div>
      </div>
    `;
  }

  function errorBanner(error) {
    const code = error?.code || "";
    return `
      <div class="banner banner--error">
        <span class="banner-icon"><svg class="icon"><use href="#i-alert"></use></svg></span>
        <div class="banner-copy">
          <strong>${escapeHTML(errorTitle(code))}</strong>
          <p>${escapeHTML(error?.message || "无法读取今日训练数据，请稍后重试。")} 本地复盘仍可正常记录。</p>
        </div>
        <div class="banner-actions">
          <button class="btn btn--soft" type="button" data-action="retry-day">重试</button>
          <button class="btn btn--ghost" type="button" data-action="open-settings">检查设置</button>
        </div>
      </div>
    `;
  }

  function renderBanners() {
    if (!s.loaded) {
      els.banner.innerHTML = "";
      return;
    }
    if (!ctx.state.status?.configured) {
      els.banner.innerHTML = setupBanner(ctx.state.status?.configError || "");
      return;
    }
    if (s.dayError) {
      els.banner.innerHTML = errorBanner(s.dayError);
      return;
    }
    els.banner.innerHTML = "";
  }

  function renderRecoveryEmpty(zone = "暂无记录", note = "当天暂无 wellness 记录；如已佩戴设备，请检查 intervals.icu 同步。") {
    els.recoveryAsOf.textContent = "";
    els.tsbZone.textContent = zone;
    els.tsbZone.className = recoveryZoneClass("muted");
    els.tsbValue.textContent = "--";
    els.tsbNote.textContent = note;
    els.tsbMarker.classList.remove("is-visible");
    ["recCtl", "recAtl", "recRhr", "recHrv", "recSleep", "recWeight"].forEach((key) => {
      els[key].textContent = "--";
    });
  }

  // --- Post-ride mobility & timers -----------------------------------------

  function timerIdleHTML(seconds) {
    return `<svg class="icon"><use href="#i-clock"></use></svg><span>${escapeHTML(String(seconds))}s</span>`;
  }

  function timerDoneHTML() {
    return '<svg class="icon"><use href="#i-check"></use></svg><span>完成</span>';
  }

  function countdownText(seconds) {
    const safe = Math.max(0, Math.round(seconds));
    return `${String(Math.floor(safe / 60)).padStart(2, "0")}:${String(safe % 60).padStart(2, "0")}`;
  }

  function resetMobilityTimers({ buttonsOnly = false } = {}) {
    s.mobilityTimers.forEach((entry) => {
      clearInterval(entry.intervalId);
    });
    s.mobilityTimers.clear();
    if (!buttonsOnly) {
      els.mobilityContent.querySelectorAll(".timer-btn").forEach((button) => {
        const seconds = Number(button.dataset.timerSecs) || 60;
        button.classList.remove("is-running", "is-done");
        button.innerHTML = timerIdleHTML(seconds);
        button.setAttribute("aria-label", `开始 ${seconds} 秒倒计时`);
        button.removeAttribute("title");
      });
    }
  }

  function playTimerBeep() {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      const audio = new AudioCtx();
      const oscillator = audio.createOscillator();
      const gain = audio.createGain();
      oscillator.type = "sine";
      oscillator.frequency.value = 880;
      gain.gain.setValueAtTime(0.0001, audio.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.12, audio.currentTime + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + 0.3);
      oscillator.connect(gain);
      gain.connect(audio.destination);
      oscillator.start();
      oscillator.stop(audio.currentTime + 0.32);
      oscillator.addEventListener("ended", () => {
        audio.close?.().catch(() => {});
      });
    } catch {
      /* Audio is a nice-to-have; countdown remains fully functional without it. */
    }
  }

  function stopMobilityTimer(key) {
    const entry = s.mobilityTimers.get(key);
    if (!entry) return;
    clearInterval(entry.intervalId);
    s.mobilityTimers.delete(key);
    const button = entry.button;
    const seconds = Number(button.dataset.timerSecs) || 60;
    button.classList.remove("is-running", "is-done");
    button.innerHTML = timerIdleHTML(seconds);
    button.setAttribute("aria-label", `开始 ${seconds} 秒倒计时`);
  }

  function startMobilityTimer(button) {
    const key = button.dataset.timerKey;
    if (!key) return;
    const total = Number(button.dataset.timerSecs) || 60;
    let remaining = total;
    button.classList.remove("is-done");
    button.classList.add("is-running");
    button.innerHTML = `<svg class="icon"><use href="#i-clock"></use></svg><span>${countdownText(remaining)}</span>`;
    button.setAttribute("aria-label", `倒计时 ${remaining} 秒，点击停止并重置`);
    const entry = { button, total, remaining, intervalId: null };
    entry.intervalId = window.setInterval(() => {
      remaining -= 1;
      entry.remaining = remaining;
      if (remaining <= 0) {
        clearInterval(entry.intervalId);
        s.mobilityTimers.delete(key);
        button.classList.remove("is-running");
        button.classList.add("is-done");
        button.innerHTML = timerDoneHTML();
        button.setAttribute("aria-label", "倒计时完成，点击重新开始");
        playTimerBeep();
        return;
      }
      button.innerHTML = `<svg class="icon"><use href="#i-clock"></use></svg><span>${countdownText(remaining)}</span>`;
      button.setAttribute("aria-label", `倒计时还剩 ${remaining} 秒，点击停止并重置`);
    }, 1000);
    s.mobilityTimers.set(key, entry);
  }

  function toggleMobilityTimer(button) {
    const key = button.dataset.timerKey;
    if (!key) return;
    if (s.mobilityTimers.has(key)) {
      stopMobilityTimer(key);
    } else {
      startMobilityTimer(button);
    }
  }

  function mobilityPlanHTML(plan, planIndex) {
    const exercises = Array.isArray(plan.exercises) ? plan.exercises : [];
    const metaBits = [];
    if (plan.durationSecs) metaBits.push(`骑行 ${fmtDuration(plan.durationSecs)}`);
    if (plan.intensityFactor != null) metaBits.push(`IF ${Number(plan.intensityFactor).toFixed(2)}`);
    if (plan.trainingLoad != null) metaBits.push(`TSS ${fmtLoad(plan.trainingLoad)}`);
    const tags = (plan.tags || [])
      .map((tag) => `<span class="mobility-tag">${escapeHTML(tag)}</span>`)
      .join("");
    const triggers = Array.isArray(plan.triggers) && plan.triggers.length
      ? plan.triggers
          .map(
            (trigger) =>
              `<span class="mobility-trigger"><svg class="icon"><use href="#i-flame"></use></svg>${escapeHTML(
                trigger
              )}</span>`
          )
          .join("")
      : '<span class="mobility-trigger mobility-trigger--calm"><svg class="icon"><use href="#i-lotus"></use></svg>基础恢复流程</span>';
    const rows = exercises
      .map((exercise, exerciseIndex) => {
        const seconds = Number(exercise.timerSecs) || 60;
        const sides = Number(exercise.sides) || 1;
        const group = exercise.group || "base";
        const groupLabel = exercise.groupLabel || GROUP_LABELS[group] || "拉伸";
        const timerTitle =
          sides > 1
            ? `开始 ${seconds} 秒倒计时（每侧）；完成后换另一侧`
            : `开始 ${seconds} 秒倒计时`;
        return `
          <li class="mobility-item">
            <span class="mobility-index">${String(exerciseIndex + 1).padStart(2, "0")}</span>
            <div class="mobility-copy">
              <div class="mobility-item-head">
                <h5>${escapeHTML(exercise.name)}</h5>
                <span class="mobility-group mobility-group--${escapeHTML(group)}">${escapeHTML(groupLabel)}</span>
              </div>
              <p class="mobility-dose"><span>${escapeHTML(exercise.target || "")}</span>${escapeHTML(
                exercise.dose || ""
              )}</p>
              <p class="mobility-cue">${escapeHTML(exercise.cues || "")}</p>
            </div>
            <button class="timer-btn" type="button" data-timer-key="${planIndex}:${escapeHTML(
              exercise.id
            )}" data-timer-secs="${seconds}" title="${escapeHTML(timerTitle)}" aria-label="开始 ${seconds} 秒倒计时">
              ${timerIdleHTML(seconds)}
            </button>
          </li>
        `;
      })
      .join("");
    return `
      <article class="mobility-plan">
        <header class="mobility-plan-head">
          <div class="mobility-plan-title">
            <span class="mobility-plan-icon"><svg class="icon"><use href="#i-bike"></use></svg></span>
            <div>
              <h4>${escapeHTML(plan.activityName || "骑行")}</h4>
              <p class="mobility-plan-meta">${escapeHTML(metaBits.join(" · ") || "骑行后恢复")}</p>
            </div>
          </div>
          <div class="mobility-plan-tags">
            <span class="mobility-plan-time">约 ${escapeHTML(String(plan.estimatedMinutes ?? "--"))} 分钟</span>
            ${tags}
          </div>
        </header>
        <div class="mobility-triggers">${triggers}</div>
        <ol class="mobility-list">${rows}</ol>
      </article>
    `;
  }

  function renderMobility() {
    const plans = Array.isArray(s.day?.mobilityPlans) ? s.day.mobilityPlans : [];
    resetMobilityTimers();
    if (!plans.length) {
      els.mobilityPanel.hidden = true;
      els.mobilityContent.innerHTML = "";
      els.mobilityCount.textContent = "";
      els.mobilityMeta.textContent = "";
      return;
    }
    const totalMinutes = plans.reduce((sum, plan) => sum + (Number(plan.estimatedMinutes) || 0), 0);
    els.mobilityCount.textContent = `${plans.length} 条`;
    els.mobilityMeta.textContent = `共约 ${totalMinutes} 分钟 · 点击动作右侧计时`;
    els.mobilityContent.innerHTML = plans.map((plan, index) => mobilityPlanHTML(plan, index)).join("");
    els.mobilityPanel.hidden = false;
  }

  function renderNoDay() {
    const configured = Boolean(ctx.state.status?.configured);
    const hasError = Boolean(s.dayError);
    els.kpiLoad.textContent = "--";
    els.kpiDuration.textContent = "--";
    els.kpiDistance.textContent = "--";
    els.kpiCompletion.textContent = "--";
    els.planCount.textContent = "--";
    els.actualCount.textContent = "--";
    els.compareChips.innerHTML = "";
    renderMobility();

    if (hasError) {
      els.kpiLoadMeta.textContent = "同步失败，暂无数据";
      els.kpiDurationMeta.textContent = "同步失败，暂无数据";
      els.kpiDistanceMeta.textContent = "同步失败，暂无数据";
      els.kpiCompletionMeta.textContent = "同步失败，暂无数据";
    } else if (!configured) {
      els.kpiLoadMeta.textContent = "连接后同步训练负荷";
      els.kpiDurationMeta.textContent = "连接后同步训练时长";
      els.kpiDistanceMeta.textContent = "连接后同步移动距离";
      els.kpiCompletionMeta.textContent = "连接后统计完成率";
    } else {
      els.kpiLoadMeta.textContent = "暂无训练记录";
      els.kpiDurationMeta.textContent = "暂无训练记录";
      els.kpiDistanceMeta.textContent = "暂无距离记录";
      els.kpiCompletionMeta.textContent = "今日无计划负荷";
    }

    if (hasError) {
      els.planList.innerHTML = emptyState({
        icon: "i-calendar",
        title: "计划数据暂时不可用",
        text: "请查看上方错误提示，重试或检查连接设置。",
        action: { action: "retry-day", label: "重试同步" },
      });
      els.actualList.innerHTML = emptyState({
        icon: "i-activity",
        title: "训练记录暂时不可用",
        text: "本地复盘不受影响，仍可记录今天的主观感受。",
        action: { action: "retry-day", label: "重试同步" },
      });
      renderRecoveryEmpty("同步失败", "训练与恢复数据暂时不可用，请重试或检查设置。");
    } else if (!configured) {
      els.planList.innerHTML = emptyState({
        icon: "i-calendar",
        title: "连接后查看今日计划",
        text: "计划训练、赛事与日程备注会从 intervals.icu 日历同步到这里；也可以在「教练中心」离线查看本地建议。",
      });
      els.actualList.innerHTML = emptyState({
        icon: "i-activity",
        title: "连接后自动同步训练记录",
        text: "骑行、跑步、游泳与力量训练都会按天汇总到这里。",
        action: { action: "open-settings", label: "配置连接" },
      });
      renderRecoveryEmpty("未连接", "连接 intervals.icu 后查看 CTL、ATL、TSB、RHR、HRV 与睡眠。");
    } else {
      els.planList.innerHTML = emptyState({
        icon: "i-calendar",
        title: "今天没有安排",
        text: "休整也是训练的一部分。",
      });
      els.actualList.innerHTML = emptyState({
        icon: "i-activity",
        title: "还没有训练记录",
        text: "如果已经完成训练，检查 intervals.icu 是否完成同步。",
      });
      renderRecoveryEmpty();
    }
  }

  // --- Day rendering --------------------------------------------------------

  function activityStat(label, value, missing = false) {
    return `<div class="activity-stat"><span>${escapeHTML(label)}</span><b class="${
      missing ? "is-missing" : ""
    }">${escapeHTML(value)}</b></div>`;
  }

  function planCardHTML(event) {
    const tone = eventTone(event.category);
    const sport = event.type ? sportMeta(event.type) : null;
    const chips = [];
    if (event.plannedLoad != null) {
      chips.push(
        `<span class="target-chip"><small>目标负荷</small>${escapeHTML(fmtLoad(event.plannedLoad))} TSS</span>`
      );
    }
    if (event.targetTimeSecs != null) {
      chips.push(
        `<span class="target-chip"><small>目标时长</small>${escapeHTML(fmtDuration(event.targetTimeSecs))}</span>`
      );
    }
    if (event.targetDistanceMeters != null) {
      chips.push(
        `<span class="target-chip target-chip--cyan"><small>目标距离</small>${escapeHTML(
          fmtDistance(event.targetDistanceMeters)
        )}</span>`
      );
    }
    const description = event.description || "";
    const isLong = description.length > 150 || description.split("\n").length > 4;
    return `
      <article class="plan-card plan-card--${escapeHTML(tone)}">
        <div class="plan-card-top">
          <span class="cat-chip cat-chip--${escapeHTML(tone)}">${escapeHTML(
            event.categoryLabel || "日程"
          )}</span>
          ${
            sport
              ? `<span class="plan-sport"><svg class="icon"><use href="#${sport.icon}"></use></svg>${escapeHTML(
                  sport.label
                )}</span>`
              : ""
          }
        </div>
        <h4>${escapeHTML(event.name)}</h4>
        ${chips.length ? `<div class="plan-targets">${chips.join("")}</div>` : ""}
        ${
          description
            ? `<p class="plan-desc ${isLong ? "clamp-4" : ""}">${escapeHTML(description)}</p>
               ${
                 isLong
                   ? '<button class="text-btn desc-toggle" type="button" data-expand data-more="展开计划" data-less="收起">展开计划</button>'
                   : ""
               }`
            : ""
        }
      </article>
    `;
  }

  function activityCardHTML(activity) {
    const sport = sportMeta(activity.type);
    const metaBits = [];
    if (activity.startTime) metaBits.push(escapeHTML(activity.startTime));
    metaBits.push(escapeHTML(sport.label));
    if (activity.trainer) metaBits.push("室内");
    let matchChip = "";
    if (activity.pairedEventId != null) {
      const extra =
        activity.compliancePct != null ? ` · ${Math.round(activity.compliancePct)}%` : "";
      matchChip = `<span class="match-chip">已匹配计划${extra}</span>`;
    } else if (activity.compliancePct != null) {
      matchChip = `<span class="match-chip">计划吻合 ${Math.round(activity.compliancePct)}%</span>`;
    }
    const metaHTML = metaBits
      .map((bit) => `<span>${bit}</span>`)
      .join('<span class="meta-sep" aria-hidden="true"></span>');
    const load = activity.trainingLoad != null ? fmtLoad(activity.trainingLoad) : "--";
    const description = activity.description || "";
    const isLong = description.length > 110;
    const stats = [
      activityStat("时长", fmtDuration(activity.durationSecs), activity.durationSecs == null),
      activityStat("距离", fmtDistance(activity.distanceMeters), activity.distanceMeters == null),
      activityStat(
        "IF",
        activity.intensityFactor != null ? activity.intensityFactor.toFixed(2) : "--",
        activity.intensityFactor == null
      ),
      activityStat(
        "NP",
        activity.normalizedPower != null ? `${Math.round(activity.normalizedPower)} W` : "--",
        activity.normalizedPower == null
      ),
      activityStat(
        "平均心率",
        activity.averageHeartRate != null ? `${Math.round(activity.averageHeartRate)} bpm` : "--",
        activity.averageHeartRate == null
      ),
      activityStat("活动 RPE", activity.rpe != null ? `${activity.rpe}/10` : "--", activity.rpe == null),
    ].join("");
    return `
      <article class="activity-card">
        <div class="activity-top">
          <span class="activity-icon activity-icon--${escapeHTML(sport.tone)}">
            <svg class="icon"><use href="#${sport.icon}"></use></svg>
          </span>
          <div class="activity-main">
            <h4>${escapeHTML(activity.name)}</h4>
            <div class="activity-meta">
              ${metaHTML}
              ${matchChip}
            </div>
          </div>
          <div class="activity-load">
            <strong>${escapeHTML(load)}</strong>
            <span>TSS</span>
          </div>
        </div>
        <div class="activity-stats">${stats}</div>
        ${
          description
            ? `<p class="activity-desc ${isLong ? "clamp-2" : ""}">${escapeHTML(description)}</p>
               ${
                 isLong
                   ? '<button class="text-btn desc-toggle" type="button" data-expand data-more="展开备注" data-less="收起">展开备注</button>'
                   : ""
               }`
            : ""
        }
      </article>
    `;
  }

  function renderKpis() {
    const totals = s.day?.totals || {};
    const planSource = s.day?.planSource || "none";
    const coachPlan = s.day?.coachPlan || null;
    const hasActivities = (totals.activityCount || 0) > 0;
    const actual = totals.load;
    const planned = totals.plannedLoad;
    const completion = totals.completionPct;
    const plannedLabel = planSource === "coach" ? "教练计划" : "计划";

    els.kpiLoad.textContent = hasActivities ? fmtLoad(actual) : "--";
    if (!hasActivities) {
      els.kpiLoadMeta.textContent =
        planned != null ? `${plannedLabel} ${fmtLoad(planned)} TSS · 等待训练记录` : "今天还没有训练记录";
    } else if (actual == null) {
      els.kpiLoadMeta.textContent = "训练记录未包含负荷字段";
    } else if (planned != null) {
      els.kpiLoadMeta.textContent = `${plannedLabel} ${fmtLoad(planned)} TSS${
        completion != null ? ` · 完成 ${Math.round(completion)}%` : ""
      }`;
    } else {
      els.kpiLoadMeta.textContent = "今日没有设定计划负荷";
    }

    els.kpiDuration.textContent = hasActivities ? fmtDuration(totals.durationSecs) : "--";
    els.kpiDurationMeta.textContent = hasActivities
      ? `${totals.activityCount} 次训练`
      : "暂无训练记录";

    els.kpiDistance.textContent = hasActivities ? fmtKmValue(totals.distanceMeters) : "--";
    els.kpiDistanceMeta.textContent = hasActivities
      ? totals.distanceMeters != null
        ? "已同步活动的移动距离合计"
        : "本次训练没有距离数据"
      : "暂无距离记录";

    els.kpiCompletion.textContent = completion != null ? Math.round(completion) : "--";
    if (planned == null) {
      if (planSource === "coach" && coachPlan?.race) {
        els.kpiCompletionMeta.textContent = "目标赛事日，不计算计划完成率";
      } else if (planSource === "coach") {
        els.kpiCompletionMeta.textContent = "教练安排恢复日";
      } else {
        els.kpiCompletionMeta.textContent = "今日无计划负荷";
      }
    } else if (actual == null) {
      els.kpiCompletionMeta.textContent = "等待训练记录";
    } else if (completion != null) {
      els.kpiCompletionMeta.textContent = `实际 ${fmtLoad(actual)} / ${plannedLabel} ${fmtLoad(planned)} TSS`;
    } else {
      els.kpiCompletionMeta.textContent = "计划负荷为 0，无法计算";
    }
  }

  function renderCompareChips() {
    const totals = s.day?.totals || {};
    const planSource = s.day?.planSource || "none";
    const coachPlan = s.day?.coachPlan || null;
    const actual = totals.load;
    const planned = totals.plannedLoad;
    const chips = [];
    if (planSource === "coach" && planned == null && coachPlan) {
      chips.push(
        `<span class="compare-chip"><i>COACH</i>${coachPlan.race ? "比赛日" : "恢复日"}</span>`
      );
    }
    if (planned != null) {
      chips.push(
        `<span class="compare-chip"><i>${planSource === "coach" ? "COACH" : "PLAN"}</i>${escapeHTML(
          fmtLoad(planned)
        )} TSS</span>`
      );
    }
    if (planned != null && totals.activityCount > 0) {
      chips.push('<span class="compare-arrow" aria-hidden="true">→</span>');
    }
    if (totals.activityCount > 0) {
      chips.push(
        `<span class="compare-chip compare-chip--volt"><i>ACTUAL</i>${escapeHTML(
          fmtLoad(actual)
        )} TSS</span>`
      );
    }
    els.compareChips.innerHTML = chips.join("");
  }

  function renderLists() {
    const events = s.day?.events || [];
    const activities = s.day?.activities || [];
    const coachPlan = s.day?.coachPlan || null;
    const coachCount = coachPlan
      ? Math.max(
          1,
          Array.isArray(coachPlan.sessions) ? coachPlan.sessions.length : 0
        )
      : 0;
    els.planCount.textContent = events.length ? `${events.length} 项` : coachPlan ? `${coachCount} 项` : "0 项";
    els.actualCount.textContent = `${activities.length} 次`;

    if (events.length) {
      els.planList.innerHTML = events.map(planCardHTML).join("");
    } else if (coachPlan) {
      els.planList.innerHTML = coachPlanCardsHTML(coachPlan, { compact: true });
    } else {
      els.planList.innerHTML = emptyState({
        icon: "i-calendar",
        title: "今天没有安排",
        text: "休整也是训练的一部分，或者计划还没有同步到日历。",
      });
    }

    if (activities.length) {
      els.actualList.innerHTML = activities.map(activityCardHTML).join("");
    } else {
      els.actualList.innerHTML = emptyState({
        icon: "i-activity",
        title: "还没有训练记录",
        text: "如果已经完成训练，检查 intervals.icu 是否完成同步。",
      });
    }
  }

  function renderRecovery() {
    const wellness = s.day?.wellness || null;
    const form = s.day?.form || null;
    if (!wellness) {
      renderRecoveryEmpty("暂无记录", "当天没有 wellness 记录；如已佩戴设备，检查 intervals.icu 同步。");
      return;
    }
    const tsb = wellness.tsb;
    const tone = form?.tone || "muted";
    els.recoveryAsOf.textContent = `${formatMonthDayCN(wellness.date)} 数据`;
    els.tsbZone.textContent = form?.label || "数据不足";
    els.tsbZone.className = recoveryZoneClass(tone);
    els.tsbValue.textContent = tsb != null ? fmtSigned(tsb, 1) : "--";
    els.tsbNote.textContent = form?.message || "记录 wellness 后即可查看状态评估。";
    if (tsb != null) {
      const pct = clamp(((tsb + 30) / 60) * 100, 0, 100);
      els.tsbMarker.style.left = `${pct}%`;
      els.tsbMarker.classList.add("is-visible");
    } else {
      els.tsbMarker.classList.remove("is-visible");
    }
    els.recCtl.textContent = fmtNumber(wellness.ctl, 1);
    els.recAtl.textContent = fmtNumber(wellness.atl, 1);
    els.recRhr.textContent = wellness.restingHR != null ? fmtNumber(wellness.restingHR, 0) : "--";
    els.recHrv.textContent = wellness.hrv != null ? fmtNumber(wellness.hrv, 1) : "--";
    els.recSleep.textContent = fmtSleep(wellness.sleepSecs);
    els.recWeight.textContent = wellness.weight != null ? fmtNumber(wellness.weight, 1) : "--";
  }

  function renderDay() {
    if (!s.day) {
      renderNoDay();
      return;
    }
    renderKpis();
    renderCompareChips();
    renderLists();
    renderRecovery();
    renderMobility();
  }

  function renderLoading() {
    resetMobilityTimers();
    els.mobilityPanel.hidden = true;
    els.mobilityContent.innerHTML = "";
    els.mobilityCount.textContent = "";
    els.mobilityMeta.textContent = "";
    els.planCount.textContent = "--";
    els.actualCount.textContent = "--";
    els.compareChips.innerHTML = "";
    els.kpiLoad.textContent = "--";
    els.kpiDuration.textContent = "--";
    els.kpiDistance.textContent = "--";
    els.kpiCompletion.textContent = "--";
    els.kpiLoadMeta.textContent = "正在同步…";
    els.kpiDurationMeta.textContent = "正在同步…";
    els.kpiDistanceMeta.textContent = "正在同步…";
    els.kpiCompletionMeta.textContent = "正在同步…";
    els.planList.innerHTML = skeletonCards(2);
    els.actualList.innerHTML = skeletonCards(2);
    renderRecoveryEmpty("同步中", "正在读取恢复数据…");
    els.banner.innerHTML = "";
  }

  // --- Loading pipeline -----------------------------------------------------

  async function loadDay({ auto = false, date = null, refresh = false } = {}) {
    if (s.loading || s.dateTransition) return;
    const seq = ++s.requestSeq;
    s.epoch += 1;
    s.loading = true;
    s.lastRequestAuto = auto;
    if (s.reviewSaveTimer) {
      clearTimeout(s.reviewSaveTimer);
      s.reviewSaveTimer = null;
    }
    s.reviewSaving = false;
    s.reviewSavePromise = null;
    s.day = null;
    s.dayError = null;
    s.autoSelected = false;
    s.currentDate = auto ? todayISO() : date || s.currentDate;
    resetReviewForDate(s.currentDate);
    updateReviewButtons();
    updateSaveState();
    renderDateHeader();
    renderLoading();

    const status = ctx.state.status || {};
    if (!status.configured) {
      if (!ctx.state.statusError) ctx.setConnection("unconfigured");
      try {
        let reviewRaw = null;
        try {
          reviewRaw = await ctx.api.getReview(s.currentDate);
        } catch (error) {
          ctx.toast(error?.message || "读取本地复盘失败。", "error");
        }
        if (seq !== s.requestSeq) return;
        applyReview(reviewRaw, s.currentDate);
        s.day = null;
        renderDay();
        renderBanners();
      } finally {
        if (seq === s.requestSeq) {
          s.loading = false;
          renderDateHeader();
          updateReviewButtons();
          updateSaveState();
          renderBanners();
        }
      }
      return;
    }

    const targetDate = auto ? null : s.currentDate;
    let reviewPromise = null;
    if (targetDate) {
      reviewPromise = ctx.api.getReview(targetDate).catch((error) => ({ __error: error }));
    }

    try {
      const dayRes = await ctx.api.getDay({
        date: targetDate || undefined,
        today: todayISO(),
        refresh,
      });
      if (seq !== s.requestSeq) return;
      s.day = dayRes;
      s.currentDate = dayRes.date;
      s.autoSelected = Boolean(dayRes.autoSelected);
      s.dayError = null;
      ctx.applyAthlete(dayRes.athlete);
      ctx.setConnection("connected");

      const reviewResult = targetDate
        ? await reviewPromise
        : await ctx.api.getReview(s.currentDate).catch((error) => ({ __error: error }));
      if (seq !== s.requestSeq) return;
      if (reviewResult && reviewResult.__error) {
        applyReview(null, s.currentDate);
        ctx.toast(reviewResult.__error.message || "读取本地复盘失败，可继续编辑并保存。", "error");
      } else {
        applyReview(reviewResult, s.currentDate);
      }
      renderDateHeader();
      renderDay();
      renderBanners();
    } catch (error) {
      if (seq !== s.requestSeq) return;
      s.day = null;
      s.dayError = error;
      s.autoSelected = false;
      s.currentDate = targetDate || todayISO();
      ctx.setConnection("error", error);
      let reviewResult = targetDate && reviewPromise ? await reviewPromise : null;
      if (!reviewResult) {
        try {
          reviewResult = await ctx.api.getReview(s.currentDate);
        } catch (reviewError) {
          reviewResult = { __error: reviewError };
        }
      }
      if (seq !== s.requestSeq) return;
      if (reviewResult && reviewResult.__error) {
        applyReview(null, s.currentDate);
      } else {
        applyReview(reviewResult, s.currentDate);
      }
      renderDateHeader();
      renderDay();
      renderBanners();
    } finally {
      if (seq === s.requestSeq) {
        s.loading = false;
        renderDateHeader();
        updateReviewButtons();
        updateSaveState();
        renderBanners();
      }
    }
  }

  async function show() {
    if (s.loading) return;
    if (s.loaded) {
      renderDateHeader();
      renderDay();
      renderBanners();
      updateReviewButtons();
      updateSaveState();
      return;
    }
    s.loaded = true;
    await loadDay({ auto: true, refresh: false });
  }

  async function refresh() {
    if (s.loading || s.dateTransition) return false;
    if (!s.loaded) {
      await show();
      return true;
    }
    const saved = await flushReview();
    if (!saved) {
      ctx.toast("复盘保存失败，暂未刷新数据。", "error");
      return false;
    }
    await loadDay({ auto: false, date: s.currentDate, refresh: true });
    return true;
  }

  async function retryDay() {
    if (s.loading) return;
    if (!ctx.state.status?.configured) {
      ctx.openSettings();
      return;
    }
    await loadDay({
      auto: s.lastRequestAuto,
      date: s.lastRequestAuto ? null : s.currentDate,
      refresh: true,
    });
  }

  function resetRemote() {
    s.requestSeq += 1;
    s.epoch += 1;
    s.loading = false;
    s.dateTransition = false;
    s.loaded = false;
    s.day = null;
    s.dayError = null;
    s.autoSelected = false;
    s.currentDate = todayISO();
    s.lastRequestAuto = true;
    if (s.reviewSaveTimer) {
      clearTimeout(s.reviewSaveTimer);
      s.reviewSaveTimer = null;
    }
    s.reviewSaving = false;
    s.reviewSavePromise = null;
    s.reviewSaveError = null;
    s.reviewDirty = false;
    s.lastSavedAt = null;
    s.review = emptyReview(s.currentDate);
    s.editVersion += 1;
    resetMobilityTimers();
    els.mobilityPanel.hidden = true;
    els.mobilityContent.innerHTML = "";
    els.mobilityCount.textContent = "";
    els.mobilityMeta.textContent = "";
    populateReviewFields();
    updateReviewButtons();
    updateSaveState();
    renderDateHeader();
    renderNoDay();
    renderBanners();
  }

  // --- Events ---------------------------------------------------------------

  function handleViewClick(event) {
    const timerTarget = event.target.closest("[data-timer-key]");
    if (timerTarget) {
      toggleMobilityTimer(timerTarget);
      return;
    }
    const actionTarget = event.target.closest("[data-action]");
    if (actionTarget) {
      const action = actionTarget.dataset.action;
      if (action === "open-settings") {
        ctx.openSettings();
      } else if (action === "retry-day") {
        void retryDay();
      }
      return;
    }
    const expandTarget = event.target.closest("[data-expand]");
    if (expandTarget) {
      const card = expandTarget.closest(".plan-card, .activity-card");
      if (!card) return;
      const expanded = card.classList.toggle("is-expanded");
      expandTarget.textContent = expanded
        ? expandTarget.dataset.less || "收起"
        : expandTarget.dataset.more || "展开全部";
    }
  }

  function bindHoverPreview() {
    document.querySelectorAll(".rating-stars").forEach((group) => {
      group.addEventListener("mouseover", (event) => {
        const button = event.target.closest(".star-btn");
        if (!button || s.loading) return;
        const hoverValue = Number(button.dataset.value);
        group.querySelectorAll(".star-btn").forEach((item) => {
          const match =
            Number(item.dataset.value) <= hoverValue && !item.classList.contains("is-filled");
          item.classList.toggle("is-hover", match);
        });
      });
      group.addEventListener("mouseleave", () => {
        group.querySelectorAll(".star-btn").forEach((item) => item.classList.remove("is-hover"));
      });
    });
  }

  function bindEvents() {
    els.view.addEventListener("click", handleViewClick);
    els.prevBtn.addEventListener("click", () => void changeDate(addDaysISO(s.currentDate, -1)));
    els.nextBtn.addEventListener("click", () => void changeDate(addDaysISO(s.currentDate, 1)));
    els.todayBtn.addEventListener("click", () => void changeDate(todayISO()));
    els.dateInput.addEventListener("change", () => {
      const value = els.dateInput.value;
      if (!isValidISODate(value)) {
        renderDateHeader();
        return;
      }
      void changeDate(value);
    });

    els.noteHighlights.addEventListener("input", () => {
      if (s.loading) return;
      s.review.highlights = els.noteHighlights.value;
      markDirty();
    });
    els.noteIssues.addEventListener("input", () => {
      if (s.loading) return;
      s.review.issues = els.noteIssues.value;
      markDirty();
    });
    els.noteAdjustments.addEventListener("input", () => {
      if (s.loading) return;
      s.review.adjustments = els.noteAdjustments.value;
      markDirty();
    });

    els.ratingButtons.forEach((button) => {
      button.addEventListener("click", () => {
        if (s.loading) return;
        const kind = button.dataset.rating;
        const value = Number(button.dataset.value);
        const current = s.review.ratings[kind];
        s.review.ratings[kind] = current === value ? null : value;
        renderRatings();
        markDirty();
      });
    });

    els.saveBtn.addEventListener("click", () => void handleManualSave());
    els.copyBtn.addEventListener("click", () => void copyMarkdown());
    els.downloadBtn.addEventListener("click", downloadMarkdown);

    window.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        if (ctx.state.view !== "daily" || document.querySelector("dialog[open]")) return;
        if (s.loading || !s.loaded) return;
        event.preventDefault();
        void handleManualSave();
      }
    });

    window.addEventListener("beforeunload", (event) => {
      if (s.reviewDirty || s.reviewSaving) {
        event.preventDefault();
        event.returnValue = "";
      }
    });

    bindHoverPreview();
  }

  bindEvents();
  initialize();

  function onHide() {
    resetMobilityTimers();
  }

  return {
    show,
    refresh,
    resetRemote,
    flush: flushReview,
    isBusy: () => s.loading || s.dateTransition,
    onHide,
  };
}
