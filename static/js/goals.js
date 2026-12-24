/* Long-term goals, PMC chart, weekly load and readiness risk. */

import {
  addDaysISO,
  daysBetweenISO,
  escapeHTML,
  fmtDuration,
  fmtHours,
  fmtHoursTarget,
  fmtLoad,
  fmtNumber,
  fmtPace,
  fmtSigned,
  formatDotDate,
  formatFullDateCN,
  formatMonthDay,
  isValidISODate,
  parseISO,
  priorityClass,
  priorityLabel,
  progressLabel,
  progressPercent,
  progressWidth,
  todayISO,
  weekdayCN,
} from "./utils.js";
import {
  destroyPmcChart,
  isChartAvailable,
  renderPmcChart,
  resizePmcChart,
} from "./charts.js";

const $ = (selector) => document.querySelector(selector);
const PRIORITY_RANK = { A: 0, B: 1, C: 2 };

function priorityBadge(priority, { fallback = "目标" } = {}) {
  const p = ["A", "B", "C"].includes(String(priority || "").toUpperCase())
    ? String(priority).toUpperCase()
    : null;
  const cls = p ? priorityClass(p) : "";
  const label = p ? priorityLabel(p) : fallback;
  return `<span class="priority-badge ${cls}">${escapeHTML(label)}</span>`;
}

function eventBadge(event) {
  if (["A", "B", "C"].includes(String(event.priority || "").toUpperCase())) {
    return priorityBadge(event.priority);
  }
  return priorityBadge(null, { fallback: event.isRace ? "赛事" : "目标" });
}

function inputNumber(value) {
  if (value == null || value === "") return "";
  const num = Number(value);
  if (!Number.isFinite(num)) return "";
  return Number.isInteger(num) ? String(num) : String(num);
}

function currentWeekRange() {
  const today = todayISO();
  const dateObj = parseISO(today);
  const mondayOffset = (dateObj.getDay() + 6) % 7;
  const monday = addDaysISO(today, -mondayOffset);
  return { start: monday, end: addDaysISO(monday, 6) };
}

function raceDateParts(dateStr) {
  const parsed = parseISO(dateStr);
  if (Number.isNaN(parsed.getTime())) return { month: "--", day: "--" };
  return { month: `${parsed.getMonth() + 1}月`, day: String(parsed.getDate()) };
}

export function createGoalsController(ctx) {
  const els = {
    view: $("#view-goals"),
    banner: $("#goalsBanner"),
    addTopBtn: $("#addGoalTopBtn"),
    addBtn: $("#addGoalBtn"),
    rangeSwitch: $("#rangeSwitch"),
    rangeButtons: Array.from(document.querySelectorAll(".range-btn")),
    hero: $("#targetHero"),
    heroName: $("#heroName"),
    heroPriority: $("#heroPriority"),
    heroDate: $("#heroDate"),
    heroNote: $("#heroNote"),
    heroActions: $("#heroActions"),
    heroBaseline: $("#heroBaseline"),
    heroCountLabel: $("#heroCountLabel"),
    heroDays: $("#heroDays"),
    heroDaysUnit: $("#heroDaysUnit"),
    heroSource: $("#heroSource"),
    pmcCtl: $("#pmcCtl"),
    pmcAtl: $("#pmcAtl"),
    pmcTsb: $("#pmcTsb"),
    pmcTsbSub: $("#pmcTsbSub"),
    pmcRamp: $("#pmcRamp"),
    pmcRampSub: $("#pmcRampSub"),
    pmcAsOf: $("#pmcAsOf"),
    chartWrap: $("#chartWrap"),
    chart: $("#pmcChart"),
    chartSkeleton: $("#chartSkeleton"),
    chartEmpty: $("#chartEmpty"),
    chartEmptyTitle: $("#chartEmptyTitle"),
    chartEmptyText: $("#chartEmptyText"),
    chartEmptyAction: $("#chartEmptyAction"),
    weekRange: $("#weekRange"),
    weekLoad: $("#weekLoad"),
    weekDelta: $("#weekDelta"),
    weekTargetRows: $("#weekTargetRows"),
    weekDuration: $("#weekDuration"),
    weekDurationDelta: $("#weekDurationDelta"),
    weekPrevLoad: $("#weekPrevLoad"),
    weekTargetNote: $("#weekTargetNote"),
    riskAsOf: $("#riskAsOf"),
    riskContent: $("#riskContent"),
    riskTsb: $("#riskTsb"),
    riskRamp: $("#riskRamp"),
    riskDate: $("#riskDate"),
    goalCount: $("#goalCount"),
    goalList: $("#goalList"),
    eventsCount: $("#eventsCount"),
    eventsList: $("#eventsList"),
    goalDialog: $("#goalDialog"),
    goalDialogTitle: $("#goalDialogTitle"),
    goalForm: $("#goalForm"),
    goalFormIntro: $("#goalFormIntro"),
    goalFormError: $("#goalFormError"),
    goalId: $("#goalId"),
    goalName: $("#goalName"),
    goalDate: $("#goalDate"),
    goalPriority: $("#goalPriority"),
    goalFtp: $("#goalFtp"),
    goalPace: $("#goalPace"),
    goalCtl: $("#goalCtl"),
    goalWeeklyHours: $("#goalWeeklyHours"),
    goalWeeklyLoad: $("#goalWeeklyLoad"),
    goalNotes: $("#goalNotes"),
    saveGoalBtn: $("#saveGoalBtn"),
    confirmDialog: $("#confirmDialog"),
    confirmTitle: $("#confirmTitle"),
    confirmMessage: $("#confirmMessage"),
    confirmOk: $("#confirmOk"),
    confirmCancel: $("#confirmCancel"),
  };

  const s = {
    loaded: false,
    loading: false,
    viewToken: 0,
    goalsLoaded: false,
    goalsLoading: false,
    goalsError: null,
    goals: [],
    goalsSeq: 0,
    planning: null,
    planningError: null,
    planningLoaded: false,
    planningLoading: false,
    planningSeq: 0,
    days: 90,
    editingGoalId: null,
    savingGoal: false,
    pendingDeleteId: null,
    deletingGoal: false,
  };

  // --- Data helpers ---------------------------------------------------------

  function upcomingGoals() {
    const today = todayISO();
    return s.goals
      .filter((goal) => goal.eventDate >= today)
      .sort(
        (a, b) =>
          a.eventDate.localeCompare(b.eventDate) ||
          (PRIORITY_RANK[a.priority] ?? 3) - (PRIORITY_RANK[b.priority] ?? 3)
      );
  }

  function sortedGoalsForDisplay() {
    const today = todayISO();
    const upcoming = s.goals
      .filter((goal) => goal.eventDate >= today)
      .sort(
        (a, b) =>
          a.eventDate.localeCompare(b.eventDate) ||
          (PRIORITY_RANK[a.priority] ?? 3) - (PRIORITY_RANK[b.priority] ?? 3)
      );
    const past = s.goals
      .filter((goal) => goal.eventDate < today)
      .sort((a, b) => b.eventDate.localeCompare(a.eventDate));
    return [...upcoming, ...past];
  }

  function pickNextTarget() {
    const today = todayISO();
    const localTargets = s.goals
      .filter((goal) => goal.eventDate >= today)
      .map((goal) => ({
        source: "local",
        id: goal.id,
        goal,
        name: goal.name,
        date: goal.eventDate,
        priority: goal.priority,
        notes: goal.notes || "",
      }));
    const calendarTargets = (s.planning?.goalEvents || [])
      .filter((event) => event.startDate && event.startDate >= today)
      .map((event) => ({
        source: "calendar",
        id: String(event.id ?? ""),
        event,
        name: event.name,
        date: event.startDate,
        priority: event.priority,
        notes: event.description || "",
      }));
    const all = [...localTargets, ...calendarTargets].sort((a, b) => {
      const dateCmp = a.date.localeCompare(b.date);
      if (dateCmp !== 0) return dateCmp;
      const priorityCmp = (PRIORITY_RANK[a.priority] ?? 3) - (PRIORITY_RANK[b.priority] ?? 3);
      if (priorityCmp !== 0) return priorityCmp;
      return a.source === "local" ? -1 : 1;
    });
    return all[0] || null;
  }

  function currentValues() {
    const current = s.planning?.current || {};
    const athlete = ctx.state.athlete || s.planning?.athlete || {};
    return {
      ftp: current.ftp ?? athlete.ftp ?? null,
      pace: current.thresholdPaceSecs ?? athlete.thresholdPaceSecs ?? null,
      ctl: current.ctl ?? null,
      weekLoad: s.planning?.weekly?.current?.load ?? null,
      weekDurationSecs: s.planning?.weekly?.current?.durationSecs ?? null,
    };
  }

  function baselineHTML() {
    const values = currentValues();
    const athlete = ctx.state.athlete || s.planning?.athlete || {};
    const lthr = athlete.lthr;
    return `
      <span class="baseline-label">当前基线</span>
      <span class="baseline-chip">FTP <b>${values.ftp != null ? `${Math.round(values.ftp)} W` : "--"}</b></span>
      <span class="baseline-chip">阈值配速 <b>${values.pace != null ? `${fmtPace(values.pace)} /km` : "--"}</b></span>
      <span class="baseline-chip">CTL <b>${values.ctl != null ? fmtNumber(values.ctl, 1) : "--"}</b></span>
      <span class="baseline-chip">阈值心率 <b>${lthr != null ? `${Math.round(lthr)} bpm` : "--"}</b></span>
    `;
  }

  // --- Hero -----------------------------------------------------------------

  function renderHero() {
    const target = pickNextTarget();
    els.heroBaseline.innerHTML = baselineHTML();

    if (!target) {
      els.hero.classList.add("is-empty");
      els.heroName.textContent = "下一场目标，还在路上。";
      els.heroPriority.hidden = true;
      els.heroDate.textContent = "添加长线目标，或连接 intervals.icu 同步未来赛事。";
      els.heroNote.hidden = true;
      els.heroNote.textContent = "";
      els.heroActions.innerHTML =
        '<button class="btn btn--primary" type="button" data-goal-action="add"><svg class="icon"><use href="#i-plus"></use></svg><span>添加长线目标</span></button>';
      els.heroCountLabel.textContent = "READY WHEN YOU ARE";
      els.heroDays.textContent = "—";
      els.heroDaysUnit.textContent = "";
      els.heroDaysUnit.hidden = true;
      els.heroSource.textContent = "";
      els.heroSource.hidden = true;
      return;
    }

    const today = todayISO();
    const days = Math.max(0, daysBetweenISO(today, target.date) ?? 0);
    els.hero.classList.remove("is-empty");
    els.heroName.textContent = target.name;
    if (target.priority) {
      els.heroPriority.hidden = false;
      els.heroPriority.className = `priority-badge ${priorityClass(target.priority)}`;
      els.heroPriority.textContent = priorityLabel(target.priority);
    } else {
      els.heroPriority.hidden = true;
    }
    els.heroDate.textContent = formatFullDateCN(target.date);
    els.heroNote.hidden = !target.notes;
    els.heroNote.textContent = target.notes || "";
    els.heroActions.innerHTML =
      target.source === "local"
        ? `<button class="btn btn--soft" type="button" data-goal-action="edit" data-goal-id="${escapeHTML(
            target.id
          )}"><svg class="icon"><use href="#i-edit"></use></svg><span>编辑目标</span></button>`
        : "";
    els.heroCountLabel.textContent = days === 0 ? "RACE DAY" : "DAYS TO GO";
    els.heroDays.textContent = String(days);
    els.heroDaysUnit.hidden = false;
    els.heroDaysUnit.textContent = days === 0 ? "就是今天" : "天";
    els.heroSource.hidden = false;
    els.heroSource.textContent = target.source === "local" ? "来自本地目标" : "来自 intervals.icu 日历";
  }

  // --- PMC ------------------------------------------------------------------

  function setRangeButtons() {
    els.rangeButtons.forEach((button) => {
      const active = Number(button.dataset.range) === s.days;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function setPlanningBusy(busy) {
    els.rangeButtons.forEach((button) => {
      button.disabled = busy;
    });
    els.chartWrap.classList.toggle("is-loading", busy);
    if (busy) {
      els.chartEmpty.hidden = true;
      els.chartWrap.classList.remove("is-empty");
    }
  }

  function chartEmptyState(title, text, actionHTML = "") {
    destroyPmcChart();
    els.chartWrap.classList.add("is-empty");
    els.chartWrap.classList.remove("is-loading");
    els.chartEmpty.hidden = false;
    els.chartEmptyTitle.textContent = title;
    els.chartEmptyText.textContent = text;
    els.chartEmptyAction.innerHTML = actionHTML;
  }

  function renderPmc() {
    const current = s.planning?.current || {};
    const form = s.planning?.form || null;
    els.pmcCtl.textContent = fmtNumber(current.ctl, 1);
    els.pmcAtl.textContent = fmtNumber(current.atl, 1);
    els.pmcTsb.textContent = fmtSigned(current.tsb, 1);
    els.pmcRamp.textContent = fmtSigned(current.rampRate, 1);
    els.pmcTsbSub.textContent =
      current.tsb != null && form?.label ? `Form = CTL − ATL · ${form.label}` : "Form = CTL − ATL";
    els.pmcRampSub.textContent = "CTL 每周变化";
    els.pmcAsOf.textContent = current.date ? `数据截至 ${formatDotDate(current.date)}` : "";

    const configured = Boolean(ctx.state.status?.configured);
    if (!isChartAvailable()) {
      chartEmptyState(
        "图表库未加载",
        "请确认 static/vendor/chart.umd.min.js 存在，然后刷新页面。"
      );
      return;
    }
    if (!configured) {
      chartEmptyState(
        "连接 intervals.icu 查看体能曲线",
        "配置 API Key 后，这里会显示 CTL、ATL、TSB 与每日训练负荷。",
        '<button class="btn btn--primary btn--sm" type="button" data-action="open-settings">配置连接</button>'
      );
      return;
    }
    if (s.planningError) {
      chartEmptyState(
        "PMC 数据加载失败",
        s.planningError.message || "无法读取体能数据，请稍后重试。",
        '<button class="btn btn--soft btn--sm" type="button" data-action="retry-planning">重试</button>'
      );
      return;
    }
    const series = s.planning?.series || [];
    const hasData = series.some(
      (item) => item.ctl != null || item.atl != null || (item.load || 0) > 0
    );
    if (!hasData) {
      chartEmptyState(
        "近期暂无可视化数据",
        `最近 ${s.days} 天里没有 wellness 或训练负荷记录。完成一次训练或记录恢复数据后再来看看。`
      );
      return;
    }

    const viewVisible = ctx.state.view === "goals" && !els.view.hidden;
    if (!viewVisible) {
      destroyPmcChart();
      els.chartEmpty.hidden = true;
      els.chartWrap.classList.remove("is-empty", "is-loading");
      return;
    }

    els.chartWrap.classList.remove("is-empty");
    els.chartWrap.classList.remove("is-loading");
    els.chartEmpty.hidden = true;
    const rendered = renderPmcChart(els.chart, series);
    if (!rendered) {
      chartEmptyState(
        "图表库未加载",
        "请确认 static/vendor/chart.umd.min.js 存在，然后刷新页面。"
      );
      return;
    }
    requestAnimationFrame(() => resizePmcChart());
  }

  // --- Weekly ---------------------------------------------------------------

  function weekTargetRow(label, valueText, pct) {
    const width = progressWidth(pct).toFixed(1);
    return `
      <div class="week-target">
        <div class="week-target-head">
          <span>${escapeHTML(label)}</span>
          <span class="week-target-values"><b>${escapeHTML(valueText)}</b><span class="week-target-pct ${
            pct == null ? "is-off" : ""
          }">${progressLabel(pct)}</span></span>
        </div>
        <div class="week-target-bar"><i style="width: ${width}%"></i></div>
      </div>
    `;
  }

  function goalActionButton(action, goalId, label) {
    return `<button class="text-btn" type="button" data-goal-action="${action}" data-goal-id="${escapeHTML(
      goalId
    )}">${escapeHTML(label)}</button>`;
  }

  function renderWeekly() {
    const weekly = s.planning?.weekly || null;
    const upcoming = upcomingGoals();
    const targetGoal =
      upcoming.find((goal) => goal.weeklyHours != null || goal.weeklyLoad != null) || null;
    const suggestGoal = upcoming[0] || null;
    const range = weekly
      ? { start: weekly.weekStart, end: weekly.weekEnd }
      : currentWeekRange();
    els.weekRange.textContent = `${formatMonthDay(range.start)} – ${formatMonthDay(range.end)}`;

    els.weekLoad.textContent = weekly ? fmtLoad(weekly.current.load) : "--";
    const loadDelta = weekly?.changePct?.load;
    els.weekDelta.className = "delta-pill";
    if (loadDelta == null) {
      els.weekDelta.innerHTML = '<span class="delta-arrow">–</span><span>较上周同期 --</span>';
    } else {
      const up = loadDelta >= 0;
      els.weekDelta.classList.add(up ? "is-up" : "is-down");
      els.weekDelta.innerHTML = `<span class="delta-arrow">${up ? "↑" : "↓"}</span><span>较上周同期 ${
        up ? "+" : ""
      }${Math.round(loadDelta)}%</span>`;
    }

    els.weekDuration.textContent = weekly ? fmtDuration(weekly.current.durationSecs) : "--";
    const durationDelta = weekly?.changePct?.duration;
    els.weekDurationDelta.textContent =
      durationDelta == null
        ? "较上周同期 --"
        : `较上周同期 ${durationDelta >= 0 ? "+" : ""}${Math.round(durationDelta)}%`;
    els.weekPrevLoad.textContent = weekly ? fmtLoad(weekly.previous.load) : "--";

    if (targetGoal) {
      const rows = [];
      const currentLoad = weekly?.current?.load ?? null;
      const currentDurationSecs = weekly?.current?.durationSecs ?? null;
      if (targetGoal.weeklyLoad != null) {
        const pct = progressPercent(currentLoad, targetGoal.weeklyLoad, "higher");
        rows.push(
          weekTargetRow(
            "周负荷目标",
            `${
              currentLoad != null ? fmtLoad(currentLoad) : "--"
            } / ${fmtLoad(targetGoal.weeklyLoad)} TSS`,
            pct
          )
        );
      }
      if (targetGoal.weeklyHours != null) {
        const currentHours = currentDurationSecs != null ? currentDurationSecs / 3600 : null;
        const pct = progressPercent(currentHours, targetGoal.weeklyHours, "higher");
        rows.push(
          weekTargetRow(
            "周时长目标",
            `${currentHours != null ? fmtHours(currentDurationSecs) : "--"} / ${fmtHoursTarget(
              targetGoal.weeklyHours
            )}`,
            pct
          )
        );
      }
      els.weekTargetRows.innerHTML = rows.join("");
      let note = `<span>目标来自 <strong>${escapeHTML(targetGoal.name)}</strong></span>${goalActionButton(
        "edit",
        targetGoal.id,
        "调整"
      )}`;
      if (s.planningError) {
        note = `<span>本周数据暂不可用，目标完成率待同步后更新。</span>${goalActionButton(
          "edit",
          targetGoal.id,
          "调整"
        )}`;
      } else if (!weekly) {
        note = `<span>等待本周训练数据同步，目标完成率会自动更新。</span>${goalActionButton(
          "edit",
          targetGoal.id,
          "调整"
        )}`;
      }
      els.weekTargetNote.innerHTML = note;
    } else if (suggestGoal) {
      els.weekTargetRows.innerHTML = "";
      els.weekTargetNote.innerHTML = `<span>尚未设置周目标</span><button class="text-btn" type="button" data-goal-action="edit" data-goal-id="${escapeHTML(
        suggestGoal.id
      )}">为「${escapeHTML(suggestGoal.name)}」设置</button>`;
    } else {
      els.weekTargetRows.innerHTML = "";
      els.weekTargetNote.innerHTML =
        '<span>还没有长线目标</span><button class="text-btn" type="button" data-goal-action="add">添加目标</button>';
    }
  }

  // --- Risk -----------------------------------------------------------------

  function taperNote(target) {
    if (!target) return "";
    const today = todayISO();
    const days = daysBetweenISO(today, target.date);
    if (days == null || days < 0 || days > 14) return "";
    const tsb = s.planning?.current?.tsb ?? null;
    const name = escapeHTML(target.name);
    let tone = "";
    let title = "赛前减量窗口";
    let message = "";
    if (days === 0) {
      title = "比赛日";
      if (tsb != null && tsb >= -10) {
        message = `今天就是 ${name}。TSB ${fmtSigned(
          tsb,
          1
        )} 处于可比赛区间，按既定节奏执行，别被情绪带快。`;
      } else if (tsb != null) {
        tone = "risk-taper--warn";
        message = `今天就是 ${name}，但 TSB ${fmtSigned(
          tsb,
          1
        )} 仍偏低；前半程控制强度，把余力留给后半程。`;
      } else {
        message = `今天就是 ${name}。先专注热身、补给与稳定节奏。`;
      }
    } else if (tsb == null) {
      message = `距离 ${name} 还有 ${days} 天，进入赛前减量窗口；注意睡眠与碳水补充，避免临时加量。`;
    } else if (tsb >= -10) {
      message = `距离 ${name} 还有 ${days} 天，TSB ${fmtSigned(
        tsb,
        1
      )} 处于可比赛区间；保持低强度唤醒，避免临时加量。`;
    } else {
      tone = "risk-taper--warn";
      title = "赛前恢复不足";
      message = `距离 ${name} 还有 ${days} 天，但 TSB ${fmtSigned(
        tsb,
        1
      )} 仍偏低；接下来优先恢复，谨慎安排强度。`;
    }
    return `
      <div class="risk-taper ${tone}">
        <svg class="icon"><use href="#i-flag"></use></svg>
        <div><strong>${escapeHTML(title)}</strong> · ${message}</div>
      </div>
    `;
  }

  function renderRisk() {
    const target = pickNextTarget();
    const parts = [];
    if (s.planning) {
      const alerts = Array.isArray(s.planning.alerts) ? s.planning.alerts : [];
      if (alerts.length) {
        alerts.slice(0, 3).forEach((alert) => {
          const level = ["danger", "warn", "good", "info"].includes(alert.level)
            ? alert.level
            : "info";
          const icon =
            level === "danger" || level === "warn"
              ? "i-alert"
              : level === "good"
              ? "i-check-circle"
              : "i-info";
          parts.push(`
            <div class="risk-alert risk-alert--${level}">
              <span class="risk-alert-icon"><svg class="icon"><use href="#${icon}"></use></svg></span>
              <div class="risk-alert-copy">
                <strong>${escapeHTML(alert.title || "状态提示")}</strong>
                <p>${escapeHTML(alert.message || "")}</p>
              </div>
            </div>
          `);
        });
      } else {
        parts.push(
          '<div class="risk-empty">暂无可用于评估的 TSB 或 Ramp Rate 数据，记录几天 wellness 后再来看看。</div>'
        );
      }
    } else if (s.planningError) {
      parts.push('<div class="risk-empty">风险数据暂时不可用，请稍后重试同步。</div>');
    } else if (!ctx.state.status?.configured) {
      parts.push('<div class="risk-empty">连接 intervals.icu 后，根据 Ramp Rate 与 TSB 评估当前负荷风险。</div>');
    } else {
      parts.push('<div class="risk-empty">正在等待体能数据…</div>');
    }
    const taper = taperNote(target);
    if (taper) parts.push(taper);
    els.riskContent.innerHTML = parts.join("");

    const current = s.planning?.current || {};
    els.riskTsb.textContent = fmtSigned(current.tsb, 1);
    els.riskRamp.textContent = fmtSigned(current.rampRate, 1);
    els.riskDate.textContent = current.date ? formatDotDate(current.date) : "--";
    els.riskAsOf.textContent = current.date ? `截至 ${formatMonthDay(current.date)}` : "";
  }

  // --- Goal cards -----------------------------------------------------------

  function goalMetricHTML({ name, currentHTML, targetHTML, pct }) {
    const width = progressWidth(pct).toFixed(1);
    const achieved = pct != null && pct >= 100;
    return `
      <div class="goal-metric ${achieved ? "is-complete" : ""}">
        <div class="goal-metric-line">
          <span class="goal-metric-name">${escapeHTML(name)}</span>
          <span class="goal-metric-values">${currentHTML} / 目标 ${targetHTML}</span>
          <span class="goal-metric-pct ${pct == null ? "is-off" : ""}">${progressLabel(pct)}</span>
        </div>
        <div class="goal-metric-bar"><i style="width: ${width}%"></i></div>
      </div>
    `;
  }

  function goalCardHTML(goal) {
    const today = todayISO();
    const days = daysBetweenISO(today, goal.eventDate);
    const isPast = days != null && days < 0;
    const values = currentValues();
    const metrics = [];

    if (goal.targetFtp != null) {
      const pct = progressPercent(values.ftp, goal.targetFtp, "higher");
      metrics.push(
        goalMetricHTML({
          name: "FTP",
          currentHTML: values.ftp != null ? `<b>${Math.round(values.ftp)} W</b>` : "<b>--</b>",
          targetHTML: `${fmtNumber(goal.targetFtp, 0)} W`,
          pct,
        })
      );
    }
    if (goal.targetPaceSecs != null) {
      const pct = progressPercent(values.pace, goal.targetPaceSecs, "lower");
      metrics.push(
        goalMetricHTML({
          name: "阈值配速",
          currentHTML: values.pace != null ? `<b>${fmtPace(values.pace)}</b>` : "<b>--</b>",
          targetHTML: `${fmtPace(goal.targetPaceSecs)} /km`,
          pct,
        })
      );
    }
    if (goal.targetCtl != null) {
      const pct = progressPercent(values.ctl, goal.targetCtl, "higher");
      metrics.push(
        goalMetricHTML({
          name: "CTL",
          currentHTML: values.ctl != null ? `<b>${fmtNumber(values.ctl, 1)}</b>` : "<b>--</b>",
          targetHTML: fmtNumber(goal.targetCtl, 1),
          pct,
        })
      );
    }
    if (goal.weeklyHours != null) {
      const currentHours = values.weekDurationSecs != null ? values.weekDurationSecs / 3600 : null;
      const pct = progressPercent(currentHours, goal.weeklyHours, "higher");
      metrics.push(
        goalMetricHTML({
          name: "周训练时长",
          currentHTML:
            values.weekDurationSecs != null
              ? `<b>${fmtHours(values.weekDurationSecs)}</b>`
              : "<b>--</b>",
          targetHTML: fmtHoursTarget(goal.weeklyHours),
          pct,
        })
      );
    }
    if (goal.weeklyLoad != null) {
      const pct = progressPercent(values.weekLoad, goal.weeklyLoad, "higher");
      metrics.push(
        goalMetricHTML({
          name: "周训练负荷",
          currentHTML:
            values.weekLoad != null ? `<b>${fmtLoad(values.weekLoad)}</b>` : "<b>--</b>",
          targetHTML: `${fmtLoad(goal.weeklyLoad)} TSS`,
          pct,
        })
      );
    }

    let countdownHTML = "";
    if (days != null) {
      if (days > 0) {
        countdownHTML = `<span>距离目标还有</span><strong>${days}</strong><span>天</span>`;
      } else if (days === 0) {
        countdownHTML = "<strong>就是今天</strong>";
      } else {
        countdownHTML = `<span>目标日期已过去</span><strong>${Math.abs(days)}</strong><span>天</span>`;
      }
    }

    return `
      <article class="goal-card priority-${escapeHTML(
        String(goal.priority || "b").toLowerCase()
      )} ${isPast ? "is-past" : ""}" data-goal-card="${escapeHTML(goal.id)}">
        <div class="goal-card-top">
          <div class="goal-badges">
            ${priorityBadge(goal.priority, { fallback: "目标" })}
            <span class="goal-date">${escapeHTML(formatDotDate(goal.eventDate))}</span>
          </div>
          <div class="goal-actions">
            <button class="icon-btn" type="button" data-goal-action="edit" data-goal-id="${escapeHTML(
              goal.id
            )}" aria-label="编辑目标：${escapeHTML(goal.name)}" title="编辑目标">
              <svg class="icon"><use href="#i-edit"></use></svg>
            </button>
            <button class="icon-btn" type="button" data-goal-action="delete" data-goal-id="${escapeHTML(
              goal.id
            )}" aria-label="删除目标：${escapeHTML(goal.name)}" title="删除目标">
              <svg class="icon"><use href="#i-trash"></use></svg>
            </button>
          </div>
        </div>
        <h3 class="goal-name">${escapeHTML(goal.name)}</h3>
        <div class="goal-countdown">${countdownHTML}</div>
        ${goal.notes ? `<p class="goal-notes">${escapeHTML(goal.notes)}</p>` : ""}
        ${
          metrics.length
            ? `<div class="goal-metrics">${metrics.join("")}</div>`
            : '<p class="goal-nometrics">未设置量化指标，仅追踪日期与倒计时。编辑目标可加入 FTP、配速、CTL 或周训练量。</p>'
        }
      </article>
    `;
  }

  function renderGoals() {
    const list = sortedGoalsForDisplay();
    els.goalCount.textContent = s.goalsLoaded ? String(s.goals.length) : "--";
    if (s.goalsError && !s.goalsLoaded) {
      els.goalList.classList.add("is-empty");
      els.goalList.innerHTML = `
        <div class="goal-empty">
          <div class="empty-state">
            <span class="empty-icon"><svg class="icon"><use href="#i-target"></use></svg></span>
            <h4>本地长线目标读取失败</h4>
            <p>${escapeHTML(s.goalsError.message || "请检查本地服务与 data/ 目录权限后重试。")}</p>
            <button class="btn btn--soft btn--sm" type="button" data-action="retry-goals">重新读取</button>
          </div>
        </div>
      `;
      return;
    }
    if (!s.goalsLoaded) {
      els.goalList.classList.add("is-empty");
      els.goalList.innerHTML =
        '<div class="skeleton skeleton-goal"></div><div class="skeleton skeleton-goal"></div>';
      return;
    }
    if (!list.length) {
      els.goalList.classList.add("is-empty");
      els.goalList.innerHTML = `
        <div class="goal-empty">
          <div class="empty-state">
            <span class="empty-icon"><svg class="icon"><use href="#i-target"></use></svg></span>
            <h4>还没有本地长线目标</h4>
            <p>把下一场比赛、FTP 里程碑或每周训练量写下来，让当前数据自动计算进度。</p>
            <button class="btn btn--primary btn--sm" type="button" data-goal-action="add">添加第一个目标</button>
          </div>
        </div>
      `;
      return;
    }
    els.goalList.classList.remove("is-empty");
    els.goalList.innerHTML = list.map(goalCardHTML).join("");
  }

  // --- Upcoming calendar events ---------------------------------------------

  function renderEvents() {
    const events = s.planning?.goalEvents || [];
    const configured = Boolean(ctx.state.status?.configured);
    if (!configured) {
      els.eventsCount.textContent = "--";
      els.eventsList.innerHTML = `
        <div class="events-empty">
          连接 intervals.icu 后，自动同步未来 12 个月的赛事与目标事件。
          <br><button class="btn btn--soft btn--sm" type="button" data-action="open-settings">配置连接</button>
        </div>
      `;
      return;
    }
    if (s.planningError) {
      els.eventsCount.textContent = "--";
      els.eventsList.innerHTML = `
        <div class="events-empty">
          赛事日历暂时无法读取。
          <br><button class="btn btn--soft btn--sm" type="button" data-action="retry-planning">重试同步</button>
        </div>
      `;
      return;
    }
    if (!s.planning) {
      els.eventsCount.textContent = "--";
      els.eventsList.innerHTML =
        '<div class="skeleton skeleton-event"></div><div class="skeleton skeleton-event"></div>';
      return;
    }
    els.eventsCount.textContent = String(events.length);
    if (!events.length) {
      els.eventsList.innerHTML =
        '<div class="events-empty">未来 12 个月暂无赛事或目标事件。在 intervals.icu 日历中添加 RACE / TARGET 事件后会自动出现。</div>';
      return;
    }
    const today = todayISO();
    els.eventsList.innerHTML = events
      .map((event) => {
        const parts = raceDateParts(event.startDate);
        const days =
          typeof event.daysUntil === "number" ? event.daysUntil : daysBetweenISO(today, event.startDate);
        const countdown =
          days == null ? "" : days <= 0 ? "就是今天" : `还有 ${days} 天`;
        return `
          <article class="race-item">
            <div class="race-date" aria-hidden="true">
              <span>${escapeHTML(parts.month)}</span>
              <strong>${escapeHTML(parts.day)}</strong>
            </div>
            <div class="race-info">
              <div class="race-top">
                <h3>${escapeHTML(event.name)}</h3>
                ${eventBadge(event)}
              </div>
              <div class="race-meta">
                <span>${escapeHTML(formatDotDate(event.startDate))}</span>
                <span class="sep" aria-hidden="true"></span>
                <span>${escapeHTML(weekdayCN(event.startDate))}</span>
                ${
                  countdown
                    ? `<span class="sep" aria-hidden="true"></span><span class="race-countdown">${escapeHTML(
                        countdown
                      )}</span>`
                    : ""
                }
              </div>
              ${
                event.description
                  ? `<p class="race-desc" title="${escapeHTML(event.description)}">${escapeHTML(
                      event.description
                    )}</p>`
                  : ""
              }
            </div>
          </article>
        `;
      })
      .join("");
  }

  // --- Banners --------------------------------------------------------------

  function renderBanners() {
    const banners = [];
    if (!ctx.state.status?.configured) {
      banners.push(`
        <div class="banner banner--setup">
          <span class="banner-icon"><svg class="icon"><use href="#i-plug"></use></svg></span>
          <div class="banner-copy">
            <strong>连接 intervals.icu，同步赛事与体能数据</strong>
            <p>${escapeHTML(
              ctx.state.status?.configError ||
                "本地长线目标现在就能使用；配置 API Key 后还会自动同步未来赛事与 PMC 曲线。"
            )}</p>
          </div>
          <div class="banner-actions">
            <button class="btn btn--primary" type="button" data-action="open-settings">配置连接</button>
          </div>
        </div>
      `);
    } else if (s.planningError) {
      banners.push(`
        <div class="banner banner--error">
          <span class="banner-icon"><svg class="icon"><use href="#i-alert"></use></svg></span>
          <div class="banner-copy">
            <strong>赛事与体能数据同步失败</strong>
            <p>${escapeHTML(
              s.planningError.message || "无法读取 intervals.icu 数据，请稍后重试。"
            )} 本地目标仍可正常编辑。</p>
          </div>
          <div class="banner-actions">
            <button class="btn btn--soft" type="button" data-action="retry-planning">重试</button>
            <button class="btn btn--ghost" type="button" data-action="open-settings">检查设置</button>
          </div>
        </div>
      `);
    }
    if (s.goalsError) {
      banners.push(`
        <div class="banner banner--error">
          <span class="banner-icon"><svg class="icon"><use href="#i-alert"></use></svg></span>
          <div class="banner-copy">
            <strong>本地目标读取失败</strong>
            <p>${escapeHTML(
              s.goalsError.message || "无法读取 data/goals.json，请检查本地服务或文件权限。"
            )}</p>
          </div>
          <div class="banner-actions">
            <button class="btn btn--soft" type="button" data-action="retry-goals">重试</button>
          </div>
        </div>
      `);
    }
    els.banner.innerHTML = banners.join("");
  }

  function renderAll() {
    setRangeButtons();
    renderHero();
    renderPmc();
    renderWeekly();
    renderRisk();
    renderGoals();
    renderEvents();
    renderBanners();
  }

  function renderGoalDependent() {
    renderHero();
    renderWeekly();
    renderRisk();
    renderGoals();
    renderBanners();
  }

  // --- Loading --------------------------------------------------------------

  async function loadGoals() {
    const seq = ++s.goalsSeq;
    s.goalsLoading = true;
    try {
      const result = await ctx.api.listGoals();
      if (seq !== s.goalsSeq) return;
      s.goals = Array.isArray(result.goals) ? result.goals : [];
      s.goalsLoaded = true;
      s.goalsError = null;
    } catch (error) {
      if (seq !== s.goalsSeq) return;
      s.goalsError = error;
      if (!s.goalsLoaded) s.goals = [];
    } finally {
      if (seq === s.goalsSeq) s.goalsLoading = false;
    }
  }

  async function loadPlanning({ refresh = false } = {}) {
    if (!ctx.state.status?.configured) {
      s.planning = null;
      s.planningError = null;
      s.planningLoaded = true;
      s.planningLoading = false;
      if (!ctx.state.statusError) ctx.setConnection("unconfigured");
      return;
    }
    const seq = ++s.planningSeq;
    s.planningLoading = true;
    s.planningError = null;
    setPlanningBusy(true);
    setRangeButtons();
    ctx.setConnection("loading");
    try {
      const result = await ctx.api.getPlanning({
        days: s.days,
        today: todayISO(),
        refresh,
      });
      if (seq !== s.planningSeq) return;
      s.planning = result;
      s.planningLoaded = true;
      s.planningError = null;
      ctx.applyAthlete(result.athlete);
      ctx.setConnection("connected");
    } catch (error) {
      if (seq !== s.planningSeq) return;
      s.planning = null;
      s.planningLoaded = true;
      s.planningError = error;
      ctx.setConnection("error", error);
    } finally {
      if (seq === s.planningSeq) {
        s.planningLoading = false;
        setPlanningBusy(false);
      }
    }
  }

  async function load({ refresh = false, reloadGoals = false } = {}) {
    if (s.loading) return;
    s.loading = true;
    const token = ++s.viewToken;
    const tasks = [];
    if (!s.goalsLoaded || reloadGoals) tasks.push(loadGoals());
    if (ctx.state.status?.configured) {
      tasks.push(loadPlanning({ refresh }));
    } else {
      s.planning = null;
      s.planningError = null;
      s.planningLoaded = true;
      s.planningLoading = false;
      if (!ctx.state.statusError) ctx.setConnection("unconfigured");
    }
    await Promise.all(tasks);
    if (token !== s.viewToken) return;
    s.loading = false;
    s.loaded = true;
    renderAll();
  }

  async function show() {
    if (s.loading) return;
    if (!s.loaded) {
      await load();
      return;
    }
    renderAll();
  }

  async function refresh() {
    if (s.loading || s.planningLoading || s.goalsLoading) return;
    await load({ refresh: true, reloadGoals: true });
  }

  function resetRemote() {
    s.viewToken += 1;
    s.planningSeq += 1;
    s.goalsSeq += 1;
    s.loading = false;
    s.planningLoading = false;
    s.goalsLoading = false;
    s.loaded = false;
    s.planning = null;
    s.planningError = null;
    s.planningLoaded = false;
    s.goalsError = null;
    setPlanningBusy(false);
    setRangeButtons();
  }

  async function retryPlanning() {
    if (s.planningLoading || s.loading) return;
    if (!ctx.state.status?.configured) {
      ctx.openSettings();
      return;
    }
    const token = s.viewToken;
    await loadPlanning({ refresh: true });
    if (token === s.viewToken) renderAll();
  }

  async function retryGoals() {
    if (s.goalsLoading || s.loading) return;
    const token = s.viewToken;
    await loadGoals();
    if (token === s.viewToken) renderAll();
  }

  async function handleRangeClick(event) {
    const button = event.target.closest(".range-btn");
    if (!button || s.loading || s.planningLoading) return;
    const target = Number(button.dataset.range);
    if (![30, 90, 180].includes(target) || target === s.days) return;
    s.days = target;
    setRangeButtons();
    if (!ctx.state.status?.configured) {
      renderAll();
      return;
    }
    const token = s.viewToken;
    await loadPlanning({ refresh: false });
    if (token === s.viewToken) renderAll();
  }

  // --- Goal form ------------------------------------------------------------

  function clearGoalError() {
    els.goalFormError.hidden = true;
    els.goalFormError.textContent = "";
    els.goalForm.querySelectorAll(".is-invalid").forEach((el) => el.classList.remove("is-invalid"));
  }

  function setGoalError(message, field = null) {
    els.goalFormError.textContent = message;
    els.goalFormError.hidden = false;
    els.goalForm.querySelectorAll(".is-invalid").forEach((el) => el.classList.remove("is-invalid"));
    if (field) {
      field.classList.add("is-invalid");
      field.focus();
      field.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  function validateGoalForm() {
    const name = els.goalName.value.trim();
    if (!name) return { ok: false, field: els.goalName, message: "请填写目标名称。" };
    const eventDate = els.goalDate.value.trim();
    if (!isValidISODate(eventDate)) {
      return { ok: false, field: els.goalDate, message: "请选择有效的目标日期。" };
    }
    const priority = els.goalPriority.value;
    if (!["A", "B", "C"].includes(priority)) {
      return { ok: false, field: els.goalPriority, message: "请选择 A、B 或 C 优先级。" };
    }

    const readOptionalNumber = (input) => {
      const raw = input.value.trim();
      if (!raw) return { ok: true, value: null };
      const value = Number(raw);
      if (!Number.isFinite(value)) return { ok: false, value: null };
      return { ok: true, value };
    };

    const ftp = readOptionalNumber(els.goalFtp);
    if (!ftp.ok) return { ok: false, field: els.goalFtp, message: "目标 FTP 需要填写数字。" };
    if (ftp.value != null && (ftp.value < 50 || ftp.value > 1000)) {
      return { ok: false, field: els.goalFtp, message: "目标 FTP 应在 50–1000 W 之间。" };
    }

    const paceRaw = els.goalPace.value.trim();
    let targetPaceSecs = null;
    if (paceRaw) {
      const match = /^(\d{1,2}):([0-5]\d)$/.exec(paceRaw);
      if (!match) {
        return {
          ok: false,
          field: els.goalPace,
          message: "目标阈值配速格式应为 mm:ss，例如 4:30。",
        };
      }
      const seconds = Number(match[1]) * 60 + Number(match[2]);
      if (seconds < 120 || seconds > 1200) {
        return {
          ok: false,
          field: els.goalPace,
          message: "目标阈值配速应在 2:00–20:00 /km 之间。",
        };
      }
      targetPaceSecs = seconds;
    }

    const ctl = readOptionalNumber(els.goalCtl);
    if (!ctl.ok) return { ok: false, field: els.goalCtl, message: "目标 CTL 需要填写数字。" };
    if (ctl.value != null && (ctl.value < 0 || ctl.value > 200)) {
      return { ok: false, field: els.goalCtl, message: "目标 CTL 应在 0–200 之间。" };
    }

    const weeklyHours = readOptionalNumber(els.goalWeeklyHours);
    if (!weeklyHours.ok) {
      return { ok: false, field: els.goalWeeklyHours, message: "每周训练时长需要填写数字。" };
    }
    if (weeklyHours.value != null && (weeklyHours.value < 0.5 || weeklyHours.value > 80)) {
      return {
        ok: false,
        field: els.goalWeeklyHours,
        message: "每周训练时长应在 0.5–80 小时之间。",
      };
    }

    const weeklyLoad = readOptionalNumber(els.goalWeeklyLoad);
    if (!weeklyLoad.ok) {
      return { ok: false, field: els.goalWeeklyLoad, message: "每周训练负荷需要填写数字。" };
    }
    if (weeklyLoad.value != null && (weeklyLoad.value < 10 || weeklyLoad.value > 10000)) {
      return {
        ok: false,
        field: els.goalWeeklyLoad,
        message: "每周训练负荷应在 10–10000 TSS 之间。",
      };
    }

    return {
      ok: true,
      payload: {
        name,
        eventDate,
        priority,
        targetFtp: ftp.value,
        targetPaceSecs,
        targetCtl: ctl.value,
        weeklyHours: weeklyHours.value,
        weeklyLoad: weeklyLoad.value,
        notes: els.goalNotes.value.trim(),
      },
    };
  }

  function setGoalSaving(saving) {
    els.saveGoalBtn.disabled = saving;
    els.saveGoalBtn.innerHTML = saving
      ? '<svg class="icon"><use href="#i-refresh"></use></svg><span>保存中…</span>'
      : '<svg class="icon"><use href="#i-check"></use></svg><span>保存目标</span>';
  }

  function openGoalDialog(goal = null) {
    if (els.goalDialog.open) return;
    s.editingGoalId = goal?.id || null;
    els.goalForm.reset();
    clearGoalError();
    els.goalId.value = s.editingGoalId || "";
    els.goalDialogTitle.textContent = goal ? "编辑长线目标" : "添加长线目标";
    els.goalFormIntro.textContent = goal
      ? "调整目标日期、能力里程碑或每周训练量，进度会立即重新计算。"
      : "把比赛、能力里程碑或周训练量拆成可追踪的数字。留空的指标不会被纳入进度计算。";
    if (goal) {
      els.goalName.value = goal.name || "";
      els.goalDate.value = goal.eventDate || "";
      els.goalPriority.value = ["A", "B", "C"].includes(goal.priority) ? goal.priority : "B";
      els.goalFtp.value = inputNumber(goal.targetFtp);
      els.goalPace.value = goal.targetPaceSecs != null ? fmtPace(goal.targetPaceSecs) : "";
      els.goalCtl.value = inputNumber(goal.targetCtl);
      els.goalWeeklyHours.value = inputNumber(goal.weeklyHours);
      els.goalWeeklyLoad.value = inputNumber(goal.weeklyLoad);
      els.goalNotes.value = goal.notes || "";
    } else {
      els.goalPriority.value = "B";
    }
    setGoalSaving(false);
    els.goalDialog.showModal();
    window.setTimeout(() => els.goalName.focus(), 40);
  }

  async function handleGoalSubmit(event) {
    event.preventDefault();
    if (s.savingGoal) return;
    clearGoalError();
    const validation = validateGoalForm();
    if (!validation.ok) {
      setGoalError(validation.message, validation.field);
      return;
    }
    const goalId = s.editingGoalId;
    s.savingGoal = true;
    setGoalSaving(true);
    try {
      const saved = goalId
        ? await ctx.api.updateGoal(goalId, validation.payload)
        : await ctx.api.createGoal(validation.payload);
      if (goalId) {
        s.goals = s.goals.map((goal) => (goal.id === goalId ? saved : goal));
      } else {
        s.goals = [...s.goals, saved];
      }
      s.goalsLoaded = true;
      s.goalsError = null;
      els.goalDialog.close();
      ctx.toast(goalId ? "长线目标已更新。" : "长线目标已添加。", "success");
      renderGoalDependent();
    } catch (error) {
      if (els.goalDialog.open) {
        setGoalError(error?.message || "目标保存失败，请稍后重试。");
      } else {
        ctx.toast(error?.message || "目标保存失败，请稍后重试。", "error");
      }
    } finally {
      s.savingGoal = false;
      setGoalSaving(false);
    }
  }

  function openDeleteConfirm(goal) {
    s.pendingDeleteId = goal.id;
    els.confirmTitle.textContent = "删除这个长线目标？";
    els.confirmMessage.innerHTML = `<strong>${escapeHTML(
      goal.name
    )}</strong> 将从本地目标中移除，历史复盘与训练数据不受影响。`;
    els.confirmOk.disabled = false;
    els.confirmDialog.showModal();
    window.setTimeout(() => els.confirmCancel.focus(), 40);
  }

  async function handleDeleteConfirm() {
    if (!s.pendingDeleteId || s.deletingGoal) return;
    const goalId = s.pendingDeleteId;
    const target = s.goals.find((goal) => goal.id === goalId);
    s.deletingGoal = true;
    els.confirmOk.disabled = true;
    try {
      await ctx.api.deleteGoal(goalId);
      s.goals = s.goals.filter((goal) => goal.id !== goalId);
      s.goalsError = null;
      s.pendingDeleteId = null;
      els.confirmDialog.close();
      ctx.toast(`已删除目标${target ? `「${target.name}」` : ""}。`, "success");
      renderGoalDependent();
    } catch (error) {
      els.confirmDialog.close();
      ctx.toast(error?.message || "删除目标失败，请稍后重试。", "error");
    } finally {
      s.deletingGoal = false;
      els.confirmOk.disabled = false;
    }
  }

  // --- Events ---------------------------------------------------------------

  function handleGoalAction(event) {
    const actionTarget = event.target.closest("[data-goal-action]");
    if (actionTarget) {
      const action = actionTarget.dataset.goalAction;
      if (action === "add") {
        openGoalDialog(null);
        return true;
      }
      if (action === "edit") {
        const goal = s.goals.find((item) => item.id === actionTarget.dataset.goalId);
        if (goal) openGoalDialog(goal);
        return true;
      }
      if (action === "delete") {
        const goal = s.goals.find((item) => item.id === actionTarget.dataset.goalId);
        if (goal) openDeleteConfirm(goal);
        return true;
      }
    }
    const dataAction = event.target.closest("[data-action]");
    if (dataAction) {
      const action = dataAction.dataset.action;
      if (action === "open-settings") {
        ctx.openSettings();
        return true;
      }
      if (action === "retry-planning") {
        void retryPlanning();
        return true;
      }
      if (action === "retry-goals") {
        void retryGoals();
        return true;
      }
    }
    return false;
  }

  function bindEvents() {
    els.view.addEventListener("click", handleGoalAction);
    els.rangeSwitch.addEventListener("click", (event) => void handleRangeClick(event));
    els.addTopBtn.addEventListener("click", () => openGoalDialog(null));
    els.addBtn.addEventListener("click", () => openGoalDialog(null));
    els.goalForm.addEventListener("submit", (event) => void handleGoalSubmit(event));
    els.goalForm.addEventListener("input", (event) => {
      if (event.target?.classList?.contains("is-invalid")) {
        event.target.classList.remove("is-invalid");
      }
    });
    els.goalDialog.addEventListener("close", () => {
      if (!s.savingGoal) {
        s.editingGoalId = null;
        els.goalId.value = "";
      }
      clearGoalError();
    });
    els.confirmCancel.addEventListener("click", () => els.confirmDialog.close());
    els.confirmOk.addEventListener("click", () => void handleDeleteConfirm());
    els.confirmDialog.addEventListener("close", () => {
      if (!s.deletingGoal) s.pendingDeleteId = null;
    });
    els.goalDialog.addEventListener("click", (event) => {
      if (event.target === els.goalDialog) els.goalDialog.close();
    });
    els.confirmDialog.addEventListener("click", (event) => {
      if (event.target === els.confirmDialog) els.confirmDialog.close();
    });
  }

  bindEvents();
  setRangeButtons();

  return {
    show,
    refresh,
    resetRemote,
    isBusy: () => s.loading || s.planningLoading,
  };
}
