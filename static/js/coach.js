/* Coach Center: local periodised FTP plan, strength check-ins and calendar push. */

import {
  escapeHTML,
  fmtLoad,
  fmtNumber,
  fmtSigned,
  fmtSleep,
  formatFullDateCN,
  formatMonthDay,
  formatMonthDayCN,
  isValidISODate,
  todayISO,
  weekdayCN,
} from "./utils.js";
import {
  badgesHTML,
  badgeHTML,
  minutesText,
  rideStructureHTML,
  rideTargetChipsHTML,
  strengthTargetChipsHTML,
} from "./coach-ui.js";

const $ = (selector) => document.querySelector(selector);
const ALERT_ICONS = {
  danger: "i-alert",
  warn: "i-alert",
  info: "i-info",
  good: "i-check-circle",
};

function sourceLabel(source) {
  switch (source) {
    case "manual":
      return "手动覆盖";
    case "auto":
      return "自动读取";
    default:
      return "默认估算";
  }
}

function readinessTone(tsb) {
  if (!Number.isFinite(tsb)) return "muted";
  if (tsb < -20) return "danger";
  if (tsb < -10) return "warn";
  if (tsb > 10) return "good";
  return "info";
}

function coachErrorHTML(title, text) {
  return `
    <div class="empty-state empty-state--compact coach-error">
      <span class="empty-icon"><svg class="icon"><use href="#i-alert"></use></svg></span>
      <h4>${escapeHTML(title)}</h4>
      <p>${escapeHTML(text)}</p>
      <button class="btn btn--soft btn--sm" type="button" data-coach-action="retry">重试</button>
    </div>
  `;
}

export function createCoachController(ctx) {
  const els = {
    view: $("#view-coach"),
    banner: $("#coachBanner"),
    overview: $("#coachOverview"),
    todayMeta: $("#coachTodayMeta"),
    todayBody: $("#coachTodayBody"),
    rail: $("#coachRail"),
    weekMeta: $("#coachWeekMeta"),
    weekList: $("#coachWeekList"),
    strengthCount: $("#coachStrengthCount"),
    strengthList: $("#coachStrengthList"),
    pushTodayBtn: $("#coachPushTodayBtn"),
    pushWeekBtn: $("#coachPushWeekBtn"),
    profileForm: $("#coachProfileForm"),
    profileError: $("#coachProfileError"),
    ftpAuto: $("#coachFtpAuto"),
    ftpOverride: $("#coachFtpOverride"),
    targetFtp: $("#coachTargetFtp"),
    effectiveFtp: $("#coachEffectiveFtp"),
    goalMode: $("#coachGoalMode"),
    targetEventDate: $("#coachTargetEventDate"),
    targetEventName: $("#coachTargetEventName"),
    eventDateField: $("#coachEventDateField"),
    eventNameField: $("#coachEventNameField"),
    phaseMode: $("#coachPhaseMode"),
    manualPhase: $("#coachManualPhase"),
    manualPhaseField: $("#coachManualPhaseField"),
    suggestedRow: $("#coachSuggestedRow"),
    suggestedText: $("#coachSuggestedText"),
    useSuggestedBtn: $("#coachUseSuggestedBtn"),
    availabilityInputs: Array.from(document.querySelectorAll("[data-coach-avail]")),
    availabilityTotal: $("#coachAvailTotal"),
    cycleAnchor: $("#coachCycleAnchor"),
    saveProfileBtn: $("#coachProfileSaveBtn"),
    pushDialog: $("#coachPushDialog"),
    pushTitle: $("#coachPushTitle"),
    pushIntro: $("#coachPushIntro"),
    pushList: $("#coachPushList"),
    pushNote: $("#coachPushNote"),
    pushError: $("#coachPushError"),
    pushConfirmBtn: $("#coachPushConfirmBtn"),
  };

  const s = {
    data: null,
    loaded: false,
    loading: false,
    dataError: null,
    requestSeq: 0,
    savingProfile: false,
    pushing: false,
    pushScope: "today",
    profileDirty: false,
  };

  // --- Small helpers --------------------------------------------------------

  function dayLabel(day) {
    return `${formatMonthDay(day.date)} ${day.weekdayLabel || weekdayCN(day.date)}`;
  }

  function alertHTML(alert) {
    const level = ["danger", "warn", "info", "good"].includes(alert.level) ? alert.level : "info";
    return `
      <div class="coach-alert coach-alert--${level}">
        <span class="coach-alert-icon"><svg class="icon"><use href="#${ALERT_ICONS[level]}"></use></svg></span>
        <div>
          <strong>${escapeHTML(alert.title || "教练提示")}</strong>
          <p>${escapeHTML(alert.message || "")}</p>
        </div>
      </div>
    `;
  }

  function intensityBarsHTML(distribution, label) {
    const low = Number(distribution?.lowPct) || 0;
    const mid = Number(distribution?.midPct) || 0;
    const high = Number(distribution?.highPct) || 0;
    const safe = (value) => Math.max(0, Math.min(100, value));
    return `
      <div class="intensity-block">
        <div class="intensity-title">${escapeHTML(label)}</div>
        <div class="intensity-bars">
          <div class="intensity-row"><span>低强度</span><div class="intensity-track"><i class="intensity-fill intensity-fill--low" style="width:${safe(low)}%"></i></div><b>${Math.round(low)}%</b></div>
          <div class="intensity-row"><span>中强度</span><div class="intensity-track"><i class="intensity-fill intensity-fill--mid" style="width:${safe(mid)}%"></i></div><b>${Math.round(mid)}%</b></div>
          <div class="intensity-row"><span>高强度</span><div class="intensity-track"><i class="intensity-fill intensity-fill--high" style="width:${safe(high)}%"></i></div><b>${Math.round(high)}%</b></div>
        </div>
      </div>
    `;
  }

  function adjustmentsHTML(items) {
    if (!Array.isArray(items) || !items.length) return "";
    return `<ul class="coach-adjustments">${items
      .map((item) => `<li>${escapeHTML(item)}</li>`)
      .join("")}</ul>`;
  }

  // --- Banner / connection --------------------------------------------------

  function renderBanner() {
    if (!s.data && !s.dataError) {
      els.banner.innerHTML = "";
      return;
    }
    const data = s.data;
    const ds = data?.dataStatus || {};
    if (s.dataError) {
      els.banner.innerHTML = `
        <div class="banner banner--error">
          <span class="banner-icon"><svg class="icon"><use href="#i-alert"></use></svg></span>
          <div class="banner-copy">
            <strong>教练数据读取失败</strong>
            <p>${escapeHTML(s.dataError.message || "无法读取本地教练排课接口，请稍后重试。")}</p>
          </div>
          <div class="banner-actions">
            <button class="btn btn--soft" type="button" data-coach-action="retry">重试</button>
            <button class="btn btn--ghost" type="button" data-coach-action="open-settings">检查设置</button>
          </div>
        </div>
      `;
      return;
    }
    if (!data) {
      els.banner.innerHTML = "";
      return;
    }
    if (ds.upstreamError) {
      els.banner.innerHTML = `
        <div class="banner banner--error">
          <span class="banner-icon"><svg class="icon"><use href="#i-alert"></use></svg></span>
          <div class="banner-copy">
            <strong>intervals.icu 读取失败，已切换为本地离线排课</strong>
            <p>${escapeHTML(ds.upstreamError.message || "无法读取 intervals.icu 数据")}。恢复相关保护暂不可用；FTP 使用本地画像/默认值。修复连接后可重试。</p>
          </div>
          <div class="banner-actions">
            <button class="btn btn--soft" type="button" data-coach-action="retry">重试</button>
            <button class="btn btn--ghost" type="button" data-coach-action="open-settings">检查设置</button>
          </div>
        </div>
      `;
      return;
    }
    if (!ds.configured) {
      els.banner.innerHTML = `
        <div class="banner banner--warn">
          <span class="banner-icon"><svg class="icon"><use href="#i-info"></use></svg></span>
          <div class="banner-copy">
            <strong>当前为本地离线排课模式</strong>
            <p>${escapeHTML(
              (ds.warnings && ds.warnings[0]) ||
                "尚未连接 intervals.icu。教练中心仍按本地画像与可用时间生成课表；连接后可启用恢复保护与日历推送。"
            )}</p>
          </div>
          <div class="banner-actions">
            <button class="btn btn--ghost" type="button" data-coach-action="open-settings">配置连接</button>
          </div>
        </div>
      `;
      return;
    }
    const warnings = Array.isArray(ds.warnings) ? ds.warnings : [];
    if (warnings.length) {
      els.banner.innerHTML = `
        <div class="banner banner--warn">
          <span class="banner-icon"><svg class="icon"><use href="#i-info"></use></svg></span>
          <div class="banner-copy">
            <strong>数据提示</strong>
            <p>${escapeHTML(warnings.slice(0, 3).join("；"))}</p>
          </div>
        </div>
      `;
      return;
    }
    els.banner.innerHTML = "";
  }

  function applyConnection() {
    const ds = s.data?.dataStatus || {};
    if (s.data?.athlete) ctx.applyAthlete(s.data.athlete);
    if (!s.data) return;
    if (ds.upstreamError) {
      ctx.setConnection("error", { message: ds.upstreamError.message });
    } else if (!ds.configured) {
      ctx.setConnection("unconfigured");
    } else if (ds.usedUpstream) {
      ctx.setConnection("connected");
    } else {
      ctx.setConnection("unconfigured");
    }
  }

  // --- Overview --------------------------------------------------------------

  function renderOverview() {
    const data = s.data;
    const phase = data.phase || {};
    const model = data.model || {};
    const ftp = data.ftp || {};
    const weekly = data.weekly || {};
    const current = data.inputs?.current || {};
    const cycle = Number(phase.cycleWeek) || 1;
    const isRecovery = phase.key === "recovery";
    const cycleLabel = isRecovery
      ? `第 ${cycle} / 4 周 · 减量周`
      : cycle === 3
        ? `第 ${cycle} / 4 周 · 下周减量`
        : `第 ${cycle} / 4 周 · 渐进负荷`;

    const heroBadges = [
      badgeHTML({ label: phase.label || "阶段", tone: isRecovery ? "info" : "coach" }),
      badgeHTML({ label: model.label || "模型", tone: model.key === "polarized" ? "info" : "muted" }),
      badgeHTML({ label: `Cycle ${cycle}`, tone: "muted" }),
    ];
    if (phase.source === "manual") heroBadges.push(badgeHTML({ label: "手动阶段", tone: "muted" }));
    if (data.inputs?.lowCtlGuard?.triggered) heroBadges.push(badgeHTML({ label: "低 CTL 保护", tone: "warn" }));
    if (data.inputs?.fatigue?.triggered) {
      heroBadges.push(badgeHTML({ label: "疲劳熔断", tone: "danger" }));
    }

    const stats = [
      {
        label: "有效 FTP",
        value: `${ftp.effective ?? "--"} W`,
        meta: `${sourceLabel(ftp.source)}${ftp.auto != null && ftp.source === "manual" ? ` · 自动 ${ftp.auto} W` : ""}`,
      },
      {
        label: "目标 FTP",
        value: data.profile?.targetFtp != null ? `${Math.round(data.profile.targetFtp)} W` : "--",
        meta:
          data.profile?.targetFtp != null
            ? `当前差距 ${Math.max(0, Math.round(data.profile.targetFtp - (ftp.effective || 0)))} W`
            : "可在画像中设置",
      },
      {
        label: "当前状态",
        value: current.tsb != null ? fmtSigned(current.tsb, 1) : "--",
        meta:
          current.ctl != null
            ? `CTL ${fmtNumber(current.ctl, 1)} · ATL ${fmtNumber(current.atl, 1)}`
            : "等待 wellness 数据",
      },
      {
        label: "本周可支配骑行",
        value: `${Number(weekly.weeklyAvailableHours ?? data.meta?.weeklyAvailableHours ?? 0).toFixed(1)} h`,
        meta: `质量课 ${weekly.qualitySessions ?? 0} 节 · 力量 ${weekly.strengthSessions ?? 0} 次`,
      },
    ]
      .map(
        (item) => `
          <div class="coach-stat">
            <span>${escapeHTML(item.label)}</span>
            <strong>${escapeHTML(item.value)}</strong>
            <small>${escapeHTML(item.meta)}</small>
          </div>
        `
      )
      .join("");

    let targetHTML = "";
    const targetDate = phase.targetEventDate;
    const days = phase.daysToEvent;
    if (targetDate && days != null) {
      targetHTML = `
        <span class="coach-target-kicker">NEXT TARGET</span>
        <h3>${escapeHTML(phase.targetEventName || "目标赛事")}</h3>
        <p class="coach-target-date">${escapeHTML(formatFullDateCN(targetDate))}</p>
        <div class="coach-target-days"><strong>${escapeHTML(String(days))}</strong><span>天后</span></div>
        <p class="coach-target-note">${escapeHTML(phase.reason || "")}</p>
      `;
    } else if (targetDate && days == null) {
      targetHTML = `
        <span class="coach-target-kicker">TARGET EXPIRED</span>
        <h3>目标赛事日期已过</h3>
        <p class="coach-target-date">${escapeHTML(formatFullDateCN(targetDate))}</p>
        <p class="coach-target-note">当前按持续提升模式排课。可在画像中更新下一场目标赛事。</p>
      `;
    } else {
      const targetFtp = data.profile?.targetFtp;
      const diff = targetFtp != null ? Math.max(0, Math.round(targetFtp - (ftp.effective || 0))) : null;
      targetHTML = `
        <span class="coach-target-kicker">CONTINUOUS BUILD</span>
        <h3>持续提升模式</h3>
        <p class="coach-target-date">无特定赛事倒计时 · 按 3:1 周期推进</p>
        <div class="coach-target-days"><strong>${targetFtp != null ? escapeHTML(String(Math.round(targetFtp))) : "--"}</strong><span>${targetFtp != null ? "W 目标 FTP" : "设置目标 FTP"}</span></div>
        <p class="coach-target-note">${
          targetFtp != null
            ? `当前有效 FTP ${ftp.effective ?? "--"} W，距离目标约 ${diff} W。`
            : `当前有效 FTP ${ftp.effective ?? "--"} W。可在画像中填写目标 FTP，或先按周期提升有氧与 TTE。`
        }</p>
      `;
      if (data.suggestedTarget) {
        targetHTML += `<p class="coach-target-suggestion">检测到下一场：${escapeHTML(
          data.suggestedTarget.name
        )} · ${escapeHTML(formatMonthDayCN(data.suggestedTarget.date))}（${escapeHTML(
          String(data.suggestedTarget.daysUntil)
        )} 天后）。可在画像中采用为赛事目标。</p>`;
      }
    }

    const alerts = Array.isArray(data.alerts) && data.alerts.length
      ? `<div class="coach-alerts">${data.alerts.map(alertHTML).join("")}</div>`
      : "";

    els.overview.innerHTML = `
      <section class="panel coach-hero">
        <div class="coach-hero-main">
          <div class="coach-hero-top">
            <span class="eyebrow eyebrow--sm">CURRENT BLOCK</span>
            <div class="coach-hero-badges">${heroBadges.join("")}</div>
          </div>
          <h2 class="coach-hero-title">${escapeHTML(phase.label || "训练阶段")}<span class="coach-hero-dot">·</span>${escapeHTML(
            model.label || "教练模型"
          )}</h2>
          <p class="coach-hero-reason">${escapeHTML(phase.reason || "")} ${escapeHTML(model.reason || "")}</p>
          <div class="coach-stat-grid">${stats}</div>
          ${alerts}
        </div>
        <aside class="coach-target-card" aria-label="目标与周期">
          ${targetHTML}
          <div class="coach-target-cycle">
            <span>${escapeHTML(cycleLabel)}</span>
            <span>周期锚点 ${escapeHTML(data.profile?.cycleAnchorDate || "--")}</span>
          </div>
        </aside>
      </section>
    `;
  }

  // --- Today's prescription --------------------------------------------------

  function rideNotesHTML(ride) {
    if (!Array.isArray(ride.notes) || !ride.notes.length) return "";
    return `<ul class="coach-session-notes">${ride.notes
      .map((note) => `<li>${escapeHTML(note)}</li>`)
      .join("")}</ul>`;
  }

  function strengthTodayHTML(strength, focus) {
    const exercises = Array.isArray(strength.exercises) ? strength.exercises : [];
    return `
      <article class="coach-plan-card coach-plan-card--strength">
        <div class="coach-plan-top">
          <span class="coach-source coach-source--strength"><svg class="icon"><use href="#i-strength"></use></svg>今日力量附加</span>
          <button class="btn btn--soft btn--sm" type="button" data-jump-strength="${escapeHTML(strength.date)}">去打卡</button>
        </div>
        <h4>${escapeHTML(strength.name)}</h4>
        <p class="coach-purpose">${escapeHTML(strength.purpose || "")}</p>
        ${strengthTargetChipsHTML(strength)}
        <ul class="strength-preview strength-preview--wide">
          ${exercises
            .map(
              (exercise) =>
                `<li><span>${escapeHTML(exercise.name)}</span><small>${escapeHTML(
                  exercise.prescription || ""
                )}</small></li>`
            )
            .join("")}
        </ul>
        <p class="coach-note">动作要点与打卡在页面下方「本周无器械力量」。${escapeHTML(
          (strength.notes || [])[0] || ""
        )}</p>
      </article>
    `;
  }

  function raceTodayHTML(focus) {
    return `
      <article class="coach-plan-card coach-plan-card--race">
        <div class="coach-plan-top">
          <span class="coach-source coach-source--race"><svg class="icon"><use href="#i-flag"></use></svg>目标赛事日</span>
        </div>
        <h4>${escapeHTML(focus.raceName || "目标赛事日")}</h4>
        <p class="coach-purpose">按赛事策略执行，不在比赛日叠加额外骑行或力量。教练已自动避开赛前 48 小时质量课。</p>
        <ul class="coach-session-notes">
          <li>赛前 2 小时完成简单碳水早餐；提前到场，按 15–20 分钟渐进热身。</li>
          <li>前半程控制强度，按计划补给；赛后 30 分钟内补碳水与蛋白质。</li>
          <li>比赛结束后 48 小时内进入恢复，不安排质量课。</li>
        </ul>
      </article>
    `;
  }

  function restTodayHTML(focus) {
    return `
      <article class="coach-plan-card coach-plan-card--rest">
        <div class="coach-plan-top">
          <span class="coach-source"><svg class="icon"><use href="#i-moon"></use></svg>今日安排 · 恢复</span>
        </div>
        <h4>完全休息</h4>
        <p class="coach-purpose">${escapeHTML(focus.restReason || "今天没有骑行或力量安排，把恢复当成训练的一部分。")}</p>
        <ul class="coach-session-notes">
          <li>补充睡眠与蛋白质；可做 5–10 分钟轻柔活动或呼吸练习。</li>
          <li>如果已经完成训练，说明身体比课表更有能量；记录到复盘，明天再根据状态调整。</li>
        </ul>
      </article>
    `;
  }

  function renderToday() {
    const data = s.data;
    const focus = data.focus || data.schedule?.[0];
    if (!focus) {
      els.todayBody.innerHTML = coachErrorHTML("暂无今日处方", "未能生成今日课表，请重试。");
      els.todayMeta.innerHTML = "";
      return;
    }
    const badges = Array.isArray(focus.badges) ? focus.badges : [];
    els.todayMeta.innerHTML = badgesHTML(badges);

    const cards = [];
    if (focus.race) {
      cards.push(raceTodayHTML(focus));
    } else {
      const sessions = Array.isArray(focus.sessions) ? focus.sessions : [];
      sessions.forEach((session) => {
        if (session.kind === "ride") {
          cards.push(`
            <article class="coach-plan-card coach-plan-card--ride">
              <div class="coach-plan-top">
                <span class="coach-source"><svg class="icon"><use href="#i-bolt"></use></svg>今日骑行处方</span>
                <span class="coach-plan-phase">${escapeHTML(session.type ? session.type.toUpperCase() : "RIDE")}</span>
              </div>
              <h4>${escapeHTML(session.name)}</h4>
              <p class="coach-purpose">${escapeHTML(session.purpose || "")}</p>
              ${rideTargetChipsHTML(session)}
              ${rideStructureHTML(session, { compact: false })}
              ${rideNotesHTML(session)}
            </article>
          `);
        } else if (session.kind === "strength") {
          cards.push(strengthTodayHTML(session, focus));
        }
      });
      if (!cards.length) cards.push(restTodayHTML(focus));
    }
    const adjustments = adjustmentsHTML(focus.adjustments);
    els.todayBody.innerHTML = `${adjustments}${cards.join("")}`;
  }

  // --- Rail: inputs & model evidence ----------------------------------------

  function metricHTML(label, value, meta = "") {
    return `
      <div class="coach-metric">
        <span>${escapeHTML(label)}</span>
        <strong>${escapeHTML(value)}</strong>
        ${meta ? `<small>${escapeHTML(meta)}</small>` : ""}
      </div>
    `;
  }

  function renderRail() {
    const data = s.data;
    const inputs = data.inputs || {};
    const current = inputs.current || {};
    const fatigue = inputs.fatigue || {};
    const guard = inputs.lowCtlGuard || {};
    const review = inputs.yesterdayReview || {};
    const recent = inputs.recentIntensity || {};
    const weekly = data.weekly || {};
    const weekLabel = data.weekLabel || "本周";
    const model = {
      key: weekly.modelKey || data.model?.key || "coach",
      label: weekly.modelLabel || data.model?.label || "教练模型",
      reason: weekly.modelReason || data.model?.reason || "",
    };
    const hasCurrent = Boolean(current.asOf);
    const tsbTone = readinessTone(Number(current.tsb));

    const flags = [];
    (fatigue.hardFlags || []).forEach((flag) => {
      flags.push(`<span class="coach-flag coach-flag--danger">${escapeHTML(flag.label)} ${escapeHTML(flag.value || "")}</span>`);
    });
    (fatigue.softFlags || []).forEach((flag) => {
      flags.push(`<span class="coach-flag coach-flag--warn">${escapeHTML(flag.label)} ${escapeHTML(flag.value || "")}</span>`);
    });
    if (guard.triggered) flags.push('<span class="coach-flag coach-flag--warn">低 CTL 保护生效</span>');
    if (!flags.length) {
      flags.push('<span class="coach-flag coach-flag--ok">未触发疲劳熔断</span>');
    }

    const readiness = hasCurrent
      ? `
        <div class="coach-readiness">
          <div class="coach-readiness-main">
            <span>TSB · 今日状态</span>
            <strong class="tone-${tsbTone}">${escapeHTML(current.tsb != null ? fmtSigned(current.tsb, 1) : "--")}</strong>
            <small>CTL ${escapeHTML(current.ctl != null ? fmtNumber(current.ctl, 1) : "--")} · ATL ${escapeHTML(
              current.atl != null ? fmtNumber(current.atl, 1) : "--"
            )}</small>
          </div>
          <div class="coach-metric-grid">
            ${metricHTML("Ramp Rate", current.rampRate != null ? fmtSigned(current.rampRate, 1) : "--", "周 CTL 变化")}
            ${metricHTML(
              "HRV",
              current.hrv != null ? `${fmtNumber(current.hrv, 1)} ms` : "--",
              current.hrvBaseline != null ? `基线 ${fmtNumber(current.hrvBaseline, 1)} ms` : "基线不足"
            )}
            ${metricHTML(
              "RHR",
              current.rhr != null ? `${fmtNumber(current.rhr, 0)} bpm` : "--",
              current.rhrBaseline != null ? `基线 ${fmtNumber(current.rhrBaseline, 1)} bpm` : "基线不足"
            )}
            ${metricHTML("睡眠", fmtSleep(current.sleepSecs), "昨夜时长")}
            ${metricHTML("CTL", current.ctl != null ? fmtNumber(current.ctl, 1) : "--", "长期训练负荷")}
            ${metricHTML("ATL", current.atl != null ? fmtNumber(current.atl, 1) : "--", "短期疲劳")}
          </div>
        </div>
        <div class="coach-review-line">
          <span>昨日复盘</span>
          <strong>${
            review.hasData
              ? `疲劳 ${review.fatigue != null ? `${review.fatigue}/5` : "--"} · RPE ${review.rpe != null ? `${review.rpe}/5` : "--"}`
              : "尚未填写"
          }</strong>
        </div>
        <div class="coach-flag-row">${flags.join("")}</div>
        <p class="coach-rail-foot">数据截至 ${escapeHTML(current.asOf || "--")}。熔断阈值：TSB &lt; −20、Ramp &gt; +7、HRV ≤ 基线 80%、RHR ≥ 基线 +7、昨日疲劳 5/5、睡眠 &lt;5h。</p>
      `
      : `
        <div class="coach-empty-note">
          <svg class="icon"><use href="#i-info"></use></svg>
          <p>暂未读取到 wellness 数据，无法评估 TSB、HRV、RHR 与睡眠。当前按周期与可用时间静态排课。</p>
        </div>
        <div class="coach-flag-row">${flags.join("")}</div>
      `;

    const weekSummary = `
      <div class="coach-week-summary">
        <div><span>${escapeHTML(weekLabel)}骑行 TSS</span><strong>${escapeHTML(fmtLoad(weekly.rideTss))}</strong></div>
        <div><span>${escapeHTML(weekLabel)}骑行时长</span><strong>${escapeHTML(minutesText(weekly.rideMinutes))}</strong></div>
        <div><span>力量</span><strong>${escapeHTML(`${weekly.strengthSessions ?? 0} 次 · 约 ${fmtLoad(weekly.strengthTss)} TSS`)}</strong></div>
        <div><span>质量课</span><strong>${escapeHTML(String(weekly.qualitySessions ?? 0))} 节</strong></div>
      </div>
    `;

    const actualRecent =
      Number(recent.totalMinutes) > 0
        ? `
          ${intensityBarsHTML(recent, "此前 7 天实际强度")}
          ${
            recent.heavy
              ? '<p class="coach-inline-warning">中高强度占比偏高：本周质量课自动减 1，优先补 Z2。</p>'
              : ""
          }
        `
        : '<p class="coach-empty-note coach-empty-note--inline">此前 7 天没有可用的骑行强度样本。</p>';

    const modelDocFoot = weekly.recoveryWeek
      ? `Recovery 周：骑行时长按 70% 排课，目标负荷约为常规周的 60–70%。<a class="coach-rail-link" href="/coach-model" target="_blank" rel="noopener">查看 COACH_MODEL.md</a>`
      : `训练量分档与阶段会每周重新评估；规则可审计。<a class="coach-rail-link" href="/coach-model" target="_blank" rel="noopener">查看 COACH_MODEL.md</a>`;

    els.rail.innerHTML = `
      <section class="panel coach-rail-panel" aria-label="今日身体信号">
        <header class="panel-head">
          <div>
            <div class="eyebrow eyebrow--sm">READINESS INPUT</div>
            <h3 class="coach-rail-title">今日身体信号</h3>
          </div>
          <span class="asof">${escapeHTML(current.asOf ? `${formatMonthDayCN(current.asOf)} 数据` : "无数据")}</span>
        </header>
        ${readiness}
      </section>
      <section class="panel coach-rail-panel" aria-label="模型与负荷">
        <header class="panel-head">
          <div>
            <div class="eyebrow eyebrow--sm">MODEL EVIDENCE</div>
            <h3 class="coach-rail-title">${escapeHTML(weekLabel)}计划模型与负荷</h3>
          </div>
          <span class="coach-pill">${escapeHTML(model.key || "coach")}</span>
        </header>
        <p class="coach-rail-reason">${escapeHTML(model.reason || "")}</p>
        ${weekSummary}
        ${intensityBarsHTML(weekly.intensityDistribution || {}, `${weekLabel}计划强度分布`)}
        ${actualRecent}
        <p class="coach-rail-foot">${modelDocFoot}</p>
      </section>
    `;
  }

  // --- 7-day schedule --------------------------------------------------------

  function dayDetailsHTML(day) {
    const ride = day.ride;
    if (!ride) return "";
    return `
      <details class="coach-day-details" ${day.isToday ? "open" : ""}>
        <summary>
          <span>完整课表结构</span>
          <span class="coach-details-meta">${escapeHTML(ride.targetSummary || "")}</span>
          <svg class="icon coach-details-chevron"><use href="#i-chevron-right"></use></svg>
        </summary>
        <div class="coach-day-details-body">
          ${rideTargetChipsHTML(ride)}
          ${rideStructureHTML(ride, { compact: false })}
          ${rideNotesHTML(ride)}
        </div>
      </details>
    `;
  }

  function renderWeek() {
    const data = s.data;
    const weekly = data.weekly || {};
    const schedule = Array.isArray(data.schedule) ? data.schedule : [];
    const weekLabel = data.weekLabel || "本周";
    const weekRange =
      weekly.weekStart && weekly.weekEnd
        ? `${formatMonthDay(weekly.weekStart)}–${formatMonthDay(weekly.weekEnd)}`
        : "";
    els.weekMeta.innerHTML = `
      <span class="coach-pill coach-pill--accent">${escapeHTML(weekLabel)}</span>
      ${weekRange ? `<span class="coach-pill">${escapeHTML(weekRange)}</span>` : ""}
      <span class="coach-pill">${escapeHTML(weekly.phaseLabel || "")} · ${escapeHTML(weekly.modelLabel || "")}</span>
      <span class="coach-pill"><svg class="icon"><use href="#i-bike"></use></svg>${escapeHTML(String(weekly.qualitySessions ?? 0))} 节质量课</span>
      <span class="coach-pill"><svg class="icon"><use href="#i-strength"></use></svg>${escapeHTML(String(weekly.strengthSessions ?? 0))} 次力量</span>
      <span class="coach-pill"><svg class="icon"><use href="#i-flame"></use></svg>约 ${escapeHTML(fmtLoad(weekly.totalTss))} TSS</span>
    `;
    if (!schedule.length) {
      els.weekList.innerHTML = coachErrorHTML("暂无课表", "没有生成整周训练计划，请重试。");
      return;
    }
    els.weekList.innerHTML = schedule
      .map((day) => {
        const ride = day.ride;
        const strength = day.strength;
        const badges = badgesHTML(day.badges || []);
        const adjustments = adjustmentsHTML(day.adjustments);
        const facts = [];
        if (ride) {
          facts.push(minutesText(ride.durationMin));
          facts.push(`${fmtLoad(ride.estTss)} TSS`);
          if (ride.targetSummary) facts.push(ride.targetSummary);
        }
        if (strength) {
          facts.push(`力量 ${strength.routineId} · ${minutesText(strength.durationMin)}`);
        }
        let mainHTML = "";
        if (day.race) {
          mainHTML = `
            <h4>${escapeHTML(day.raceName || "目标赛事日")}</h4>
            <p>按赛事策略执行；赛前 48 小时不安排质量课，比赛日不叠加训练。赛后可查看骑后拉伸与恢复安排。</p>
          `;
        } else if (ride) {
          mainHTML = `
            <div class="coach-day-title-row">
              <h4>${escapeHTML(ride.name)}</h4>
              <span class="coach-session-type coach-session-type--${escapeHTML(ride.type || "ride")}">${escapeHTML(
                (ride.type || "ride").toUpperCase()
              )}</span>
            </div>
            <p>${escapeHTML(ride.purpose || "")}</p>
          `;
        } else if (strength) {
          mainHTML = `
            <div class="coach-day-title-row">
              <h4>${escapeHTML(strength.name)}</h4>
              <span class="coach-session-type coach-session-type--strength">STRENGTH</span>
            </div>
            <p>${escapeHTML(strength.purpose || "")}</p>
          `;
        } else {
          mainHTML = `
            <div class="coach-day-title-row">
              <h4>完全休息</h4>
              <span class="coach-session-type coach-session-type--rest">REST</span>
            </div>
            <p>${escapeHTML(day.restReason || "今天不安排骑行或力量，把恢复当成训练的一部分。")}</p>
          `;
        }
        const strengthLink = strength
          ? `<button class="coach-strength-link" type="button" data-jump-strength="${escapeHTML(strength.date)}"><svg class="icon"><use href="#i-strength"></use></svg>力量 ${escapeHTML(strength.routineId)} · 看动作与打卡</button>`
          : "";
        return `
          <article class="coach-day ${day.isToday ? "is-today" : ""} ${day.race ? "is-race" : ""} ${!ride && !strength && !day.race ? "is-rest" : ""}" data-day-date="${escapeHTML(day.date)}">
            <div class="coach-day-date">
              <span class="coach-day-weekday">${escapeHTML(day.weekdayLabel || weekdayCN(day.date))}</span>
              <strong>${escapeHTML(formatMonthDay(day.date))}</strong>
              ${day.isToday ? '<span class="coach-day-today">今天</span>' : ""}
            </div>
            <div class="coach-day-body">
              <div class="coach-day-top">
                <div class="coach-day-badges">${badges}</div>
                ${
                  facts.length
                    ? `<div class="coach-day-facts">${facts
                        .map((fact) => `<span>${escapeHTML(fact)}</span>`)
                        .join('<i aria-hidden="true">·</i>')}</div>`
                    : ""
                }
              </div>
              <div class="coach-day-main">${mainHTML}</div>
              ${strengthLink}
              ${dayDetailsHTML(day)}
              ${adjustments}
              ${
                day.calendar?.hasPlanEvent && !adjustments.includes("日历")
                  ? `<p class="coach-inline-warning">日历已有计划：${escapeHTML((day.calendar.planEventNames || []).join("、"))}</p>`
                  : ""
              }
            </div>
          </article>
        `;
      })
      .join("");
  }

  // --- Strength --------------------------------------------------------------

  function checkinFor(strength) {
    const raw = s.data?.strengthCheckins?.[strength.date];
    if (raw && raw.routineId === strength.routineId && Array.isArray(raw.completed)) {
      return new Set(raw.completed);
    }
    return new Set();
  }

  function syncStrengthCard(card) {
    const inputs = Array.from(card.querySelectorAll("input[data-strength-exercise]"));
    const done = inputs.filter((input) => input.checked).length;
    inputs.forEach((input) => {
      input.closest(".strength-exercise")?.classList.toggle("is-done", input.checked);
    });
    card.querySelector("[data-strength-progress]").textContent = `${done}/${inputs.length}`;
    const fill = card.querySelector(".strength-progress-fill");
    if (fill) fill.style.width = `${inputs.length ? Math.round((done / inputs.length) * 100) : 0}%`;
    card.classList.toggle("is-complete", inputs.length > 0 && done === inputs.length);
  }

  function strengthCardHTML(strength) {
    const completed = checkinFor(strength);
    const exercises = Array.isArray(strength.exercises) ? strength.exercises : [];
    const doneCount = exercises.filter((exercise) => completed.has(exercise.id)).length;
    const checkin = s.data?.strengthCheckins?.[strength.date];
    const saved = checkin && checkin.routineId === strength.routineId;
    return `
      <article class="strength-card" id="strength-${escapeHTML(strength.date)}" data-strength-session="${escapeHTML(
        strength.date
      )}" data-routine-id="${escapeHTML(strength.routineId)}">
        <header class="strength-head">
          <div class="strength-date">
            <span>${escapeHTML(strength.date ? `${formatMonthDay(strength.date)} · ${weekdayCN(strength.date)}` : "")}</span>
            <small>Routine ${escapeHTML(strength.routineId)}</small>
          </div>
          <div class="strength-title">
            <h4>${escapeHTML(strength.name)}</h4>
            <p>${escapeHTML(strength.purpose || "")}</p>
          </div>
          <div class="strength-progress">
            <strong data-strength-progress>${doneCount}/${exercises.length}</strong>
            <span>完成</span>
          </div>
        </header>
        <div class="strength-meta-row">
          <span class="coach-chip"><small>时长</small>${escapeHTML(minutesText(strength.durationMin))}</span>
          <span class="coach-chip"><small>估算 TSS</small>${escapeHTML(fmtLoad(strength.estTss))}</span>
          <span class="strength-focus">${escapeHTML((strength.focus || []).join(" · "))}</span>
        </div>
        <div class="strength-progress-track"><i class="strength-progress-fill" style="width:${
          exercises.length ? Math.round((doneCount / exercises.length) * 100) : 0
        }%"></i></div>
        <div class="strength-exercises">
          ${exercises
            .map((exercise) => {
              const done = completed.has(exercise.id);
              return `
                <label class="strength-exercise ${done ? "is-done" : ""}">
                  <input type="checkbox" data-strength-exercise="${escapeHTML(exercise.id)}" ${
                    done ? "checked" : ""
                  }>
                  <span class="strength-checkbox" aria-hidden="true"><svg class="icon"><use href="#i-check"></use></svg></span>
                  <span class="strength-exercise-copy">
                    <span class="strength-exercise-line"><strong>${escapeHTML(exercise.name)}</strong><em>${escapeHTML(
                      exercise.prescription || ""
                    )}</em></span>
                    <span class="strength-exercise-target">${escapeHTML(exercise.target || "")}</span>
                    <span class="strength-exercise-cue">${escapeHTML(exercise.cues || "")}</span>
                  </span>
                </label>
              `;
            })
            .join("")}
        </div>
        <div class="strength-foot">
          <ul class="coach-session-notes">${(strength.notes || [])
            .map((note) => `<li>${escapeHTML(note)}</li>`)
            .join("")}</ul>
          <span class="strength-save-state" data-strength-save-state>${
            saved ? "已保存打卡进度" : "勾选动作即保存到本机"
          }</span>
        </div>
      </article>
    `;
  }

  function renderStrength() {
    const sessions = Array.isArray(s.data?.strengthSessions) ? s.data.strengthSessions : [];
    els.strengthCount.textContent = `${sessions.length} 次`;
    if (!sessions.length) {
      els.strengthList.innerHTML = `
        <div class="empty-state empty-state--compact">
          <span class="empty-icon"><svg class="icon"><use href="#i-strength"></use></svg></span>
          <h4>本周没有力量安排</h4>
          <p>当前可用时间或恢复状态暂时找不到合适的力量日；调整画像或恢复后再排课。</p>
        </div>
      `;
      return;
    }
    els.strengthList.innerHTML = sessions.map(strengthCardHTML).join("");
  }

  function handleStrengthChange(event) {
    const input = event.target.closest("input[data-strength-exercise]");
    if (!input) return;
    const card = input.closest("[data-strength-session]");
    if (!card) return;
    const date = card.dataset.strengthSession;
    const routineId = card.dataset.routineId;
    const inputs = Array.from(card.querySelectorAll("input[data-strength-exercise]"));
    const completed = inputs.filter((item) => item.checked).map((item) => item.dataset.strengthExercise);
    const saveState = card.querySelector("[data-strength-save-state]");
    const cardInputs = inputs;
    cardInputs.forEach((item) => {
      item.disabled = true;
    });
    card.classList.add("is-saving");
    if (saveState) saveState.textContent = "保存中…";
    syncStrengthCard(card);

    ctx.api
      .saveStrengthCheckin(date, { routineId, completed })
      .then((result) => {
        const record = result?.checkin;
        if (record) {
          if (!s.data.strengthCheckins || typeof s.data.strengthCheckins !== "object") {
            s.data.strengthCheckins = {};
          }
          s.data.strengthCheckins[date] = record;
        }
        if (saveState) saveState.textContent = "已保存打卡进度";
      })
      .catch((error) => {
        input.checked = !input.checked;
        syncStrengthCard(card);
        if (saveState) saveState.textContent = "保存失败，请重试";
        ctx.toast(error?.message || "力量打卡保存失败，请稍后重试。", "error");
      })
      .finally(() => {
        cardInputs.forEach((item) => {
          item.disabled = false;
        });
        card.classList.remove("is-saving");
        syncStrengthCard(card);
      });
  }

  // --- Profile form ----------------------------------------------------------

  function clearProfileError() {
    els.profileError.hidden = true;
    els.profileError.textContent = "";
    els.profileForm.querySelectorAll(".is-invalid").forEach((node) => node.classList.remove("is-invalid"));
  }

  function showProfileError(message, field = null) {
    els.profileError.textContent = message;
    els.profileError.hidden = false;
    if (field) {
      field.classList.add("is-invalid");
      field.focus?.();
    }
  }

  function markProfileDirty() {
    s.profileDirty = true;
    if (!els.profileError.hidden) clearProfileError();
  }

  function toggleEventFields() {
    const isEvent = els.goalMode.value === "event";
    els.eventDateField.hidden = !isEvent;
    els.eventNameField.hidden = !isEvent;
  }

  function toggleManualPhase() {
    els.manualPhaseField.hidden = els.phaseMode.value !== "manual";
  }

  function updateAvailabilityTotal() {
    const total = els.availabilityInputs.reduce((sum, input) => {
      const value = Number(input.value);
      return sum + (Number.isFinite(value) ? value : 0);
    }, 0);
    els.availabilityTotal.textContent = `${(total / 60).toFixed(1)} 小时`;
  }

  function populateProfileForm() {
    const data = s.data;
    if (!data) return;
    const profile = data.profile || {};
    const ftp = data.ftp || {};
    els.ftpAuto.textContent = `自动读取：${ftp.auto != null ? `${Math.round(ftp.auto)} W` : "未读取"}`;
    els.ftpOverride.value = profile.ftpOverride != null ? String(profile.ftpOverride) : "";
    els.targetFtp.value = profile.targetFtp != null ? String(profile.targetFtp) : "";
    els.effectiveFtp.textContent = `${ftp.effective ?? "--"} W（${sourceLabel(ftp.source)}）`;
    els.goalMode.value = profile.targetEventDate ? "event" : "continuous";
    els.targetEventDate.value = profile.targetEventDate || "";
    els.targetEventName.value = profile.targetEventName || "";
    els.phaseMode.value = profile.phaseMode === "manual" ? "manual" : "auto";
    els.manualPhase.value = profile.manualPhase || "base";
    els.availabilityInputs.forEach((input, index) => {
      const value = Array.isArray(profile.availability) ? profile.availability[index] : null;
      input.value = value != null ? String(value) : "0";
    });
    els.cycleAnchor.textContent = profile.cycleAnchorDate || "--";
    toggleEventFields();
    toggleManualPhase();
    updateAvailabilityTotal();

    const suggestion = data.suggestedTarget;
    const alreadyTarget = suggestion && profile.targetEventDate === suggestion.date;
    if (suggestion && !alreadyTarget) {
      els.suggestedRow.hidden = false;
      els.suggestedText.textContent = `${suggestion.name} · ${formatMonthDayCN(suggestion.date)} · ${suggestion.daysUntil} 天后${
        suggestion.source === "calendar" && suggestion.priority ? `（${suggestion.priority} 级）` : ""
      }`;
    } else {
      els.suggestedRow.hidden = true;
    }
    clearProfileError();
    s.profileDirty = false;
  }

  function readOptionalFtp(input, label) {
    const raw = input.value.trim();
    if (!raw) return { ok: true, value: null };
    const value = Number(raw);
    if (!Number.isFinite(value)) return { ok: false, message: `${label}需要填写数字。` };
    if (value < 100 || value > 600) return { ok: false, message: `${label}应在 100–600 W 之间。` };
    return { ok: true, value };
  }

  function readProfileForm() {
    clearProfileError();
    const ftpOverride = readOptionalFtp(els.ftpOverride, "当前 FTP");
    if (!ftpOverride.ok) {
      showProfileError(ftpOverride.message, els.ftpOverride);
      return null;
    }
    const targetFtp = readOptionalFtp(els.targetFtp, "目标 FTP");
    if (!targetFtp.ok) {
      showProfileError(targetFtp.message, els.targetFtp);
      return null;
    }
    const goalMode = els.goalMode.value === "event" ? "event" : "continuous";
    let targetEventDate = null;
    let targetEventName = "";
    if (goalMode === "event") {
      const dateValue = els.targetEventDate.value.trim();
      if (!isValidISODate(dateValue)) {
        showProfileError("请选择有效的目标赛事日期。", els.targetEventDate);
        return null;
      }
      targetEventDate = dateValue;
      targetEventName = els.targetEventName.value.trim().slice(0, 80);
    }
    const phaseMode = els.phaseMode.value === "manual" ? "manual" : "auto";
    const manualPhase = els.manualPhase.value;
    if (phaseMode === "manual" && !["base", "build", "peak", "recovery"].includes(manualPhase)) {
      showProfileError("请选择手动训练阶段。", els.manualPhase);
      return null;
    }
    const availability = [];
    for (const input of els.availabilityInputs) {
      const raw = input.value.trim();
      const value = raw === "" ? 0 : Number(raw);
      if (!Number.isInteger(value) || (value !== 0 && (value < 20 || value > 360))) {
        showProfileError("每天可支配分钟数必须为 0，或在 20–360 分钟之间。", input);
        return null;
      }
      availability.push(value);
    }
    if (availability.reduce((sum, value) => sum + value, 0) < 20) {
      showProfileError("每周至少需要一天可支配骑行时间（≥20 分钟）。", els.availabilityInputs[0]);
      return null;
    }
    return {
      ftpOverride: ftpOverride.value,
      targetFtp: targetFtp.value,
      targetEventDate,
      targetEventName,
      phaseMode,
      manualPhase: phaseMode === "manual" ? manualPhase : null,
      availability,
    };
  }

  function setProfileSaving(saving) {
    s.savingProfile = saving;
    els.saveProfileBtn.disabled = saving;
    els.saveProfileBtn.innerHTML = saving
      ? '<svg class="icon"><use href="#i-refresh"></use></svg><span>保存并排课中…</span>'
      : '<svg class="icon"><use href="#i-save"></use></svg><span>保存画像并重新排课</span>';
    els.saveProfileBtn.classList.toggle("is-spinning", saving);
    updatePushButtons();
  }

  async function handleProfileSubmit(event) {
    event.preventDefault();
    if (s.savingProfile || s.loading) return;
    if (!s.data) return;
    const payload = readProfileForm();
    if (!payload) return;
    setProfileSaving(true);
    try {
      const saved = await ctx.api.saveCoachProfile(payload, { today: todayISO() });
      s.data = saved;
      s.dataError = null;
      s.loaded = true;
      s.profileDirty = false;
      applyConnection();
      renderAll({ preserveProfile: false });
      ctx.toast("教练画像已保存，课表已按新 FTP 与可用时间重新生成。", "success");
    } catch (error) {
      showProfileError(error?.message || "教练画像保存失败，请稍后重试。");
    } finally {
      setProfileSaving(false);
      updatePushButtons();
    }
  }

  function handleUseSuggested() {
    const suggestion = s.data?.suggestedTarget;
    if (!suggestion) return;
    els.goalMode.value = "event";
    els.targetEventDate.value = suggestion.date;
    els.targetEventName.value = suggestion.name || "";
    toggleEventFields();
    els.suggestedRow.hidden = true;
    markProfileDirty();
    els.targetEventDate.focus();
  }

  // --- Push ------------------------------------------------------------------

  function pushButtonState() {
    const push = s.data?.push;
    const available = Boolean(push?.available) && !s.loading && !s.pushing;
    const weekLabel = push?.weekLabel || s.data?.weekLabel || "本周";
    const weekRange =
      push?.weekStart && push?.weekEnd
        ? `（${formatMonthDay(push.weekStart)}–${formatMonthDay(push.weekEnd)}）`
        : "";
    const weekButtonLabel = els.pushWeekBtn.querySelector("span");
    if (weekButtonLabel) {
      weekButtonLabel.textContent = `推送${weekLabel}计划`;
    }
    els.pushTodayBtn.disabled = !available;
    els.pushWeekBtn.disabled = !available;
    if (push && !push.available) {
      els.pushTodayBtn.title = push.reason || "当前无法推送到 intervals.icu 日历";
      els.pushWeekBtn.title = push.reason || "当前无法推送到 intervals.icu 日历";
    } else if (push?.today && !push.today.pushable) {
      els.pushTodayBtn.title = push.today.reason || "今日暂无可以推送的骑行课程";
      els.pushWeekBtn.title = `推送${weekLabel}骑行课程到 intervals.icu 日历${weekRange}`;
    } else {
      els.pushTodayBtn.title = "推送今日骑行课程到 intervals.icu 日历";
      els.pushWeekBtn.title = `推送${weekLabel}骑行课程到 intervals.icu 日历${weekRange}；重复推送会按 external_id 覆盖更新`;
    }
  }

  function updatePushButtons() {
    pushButtonState();
  }

  function pushItemHTML(item) {
    if (!item) return "";
    const status = item.pushable
      ? item.willUpdate
        ? '<span class="push-status push-status--ok">将覆盖更新已有课表</span>'
        : '<span class="push-status push-status--ok">将写入日历</span>'
      : `<span class="push-status">${escapeHTML(item.reason || "将跳过")}</span>`;
    return `
      <div class="push-item ${item.pushable ? "" : "is-skipped"}">
        <div class="push-item-main">
          <strong>${escapeHTML(item.weekdayLabel || weekdayCN(item.date))} · ${escapeHTML(
            formatMonthDayCN(item.date)
          )}${item.name ? ` · ${escapeHTML(item.name)}` : ""}</strong>
          <small>${
            item.hasRide
              ? `${escapeHTML(minutesText(item.durationMin))} · 约 ${escapeHTML(fmtLoad(item.estTss))} TSS`
              : "当日没有可推送的骑行课程"
          }</small>
          ${item.externalId ? `<small class="push-item-id">${escapeHTML(item.externalId)}</small>` : ""}
        </div>
        ${status}
      </div>
    `;
  }

  function openPushDialog(scope) {
    if (s.pushing || s.loading) return;
    const push = s.data?.push;
    if (!push?.available) {
      ctx.toast(push?.reason || "当前无法推送到 intervals.icu 日历。", "info");
      return;
    }
    const items = scope === "today" ? [push.today] : push.week || [];
    const pushable = items.filter((item) => item?.pushable);
    const updateCount = pushable.filter((item) => item?.willUpdate).length;
    const weekLabel = push.weekLabel || s.data?.weekLabel || "本周";
    const weekRange =
      push.weekStart && push.weekEnd
        ? `${formatMonthDay(push.weekStart)}–${formatMonthDay(push.weekEnd)}`
        : "";
    s.pushScope = scope;
    els.pushTitle.textContent =
      scope === "today" ? "推送今日骑行课程？" : `推送${weekLabel}训练计划？`;
    els.pushIntro.textContent =
      scope === "today"
        ? pushable.length
          ? "将把今日骑行课程写入 intervals.icu 计划日历。请确认课程内容后推送。"
          : "今日没有可以直接推送的骑行课程。"
        : `将把${weekLabel}训练计划（${weekRange}，周一至周日）的 ${pushable.length} 节骑行课程写入 intervals.icu 计划日历${
            updateCount ? `，其中 ${updateCount} 节会覆盖更新已有课表` : ""
          }。仅推送骑行课程，不推送力量与拉伸。`;
    els.pushList.innerHTML = items.length ? items.map(pushItemHTML).join("") : '<p class="push-empty">没有可以显示的课程。</p>';
    els.pushError.hidden = true;
    els.pushError.textContent = "";
    els.pushConfirmBtn.disabled = pushable.length === 0;
    els.pushConfirmBtn.innerHTML =
      pushable.length > 0
        ? `<svg class="icon"><use href="#i-external"></use></svg><span>${
            updateCount === pushable.length && updateCount > 0 ? "确认覆盖更新" : "确认推送"
          }（${pushable.length}）</span>`
        : '<svg class="icon"><use href="#i-check"></use></svg><span>没有可推送课程</span>';
    els.pushConfirmBtn.classList.remove("is-spinning");
    if (!els.pushDialog.open) els.pushDialog.showModal();
    window.setTimeout(() => {
      if (pushable.length) els.pushConfirmBtn.focus();
    }, 60);
  }

  async function handlePushConfirm() {
    if (s.pushing) return;
    const push = s.data?.push;
    if (!push?.available) {
      els.pushError.textContent = push?.reason || "当前无法推送到 intervals.icu 日历。";
      els.pushError.hidden = false;
      return;
    }
    s.pushing = true;
    updatePushButtons();
    els.pushConfirmBtn.disabled = true;
    els.pushConfirmBtn.innerHTML = '<svg class="icon"><use href="#i-refresh"></use></svg><span>推送中…</span>';
    els.pushConfirmBtn.classList.add("is-spinning");
    els.pushError.hidden = true;
    els.pushError.textContent = "";
    try {
      const result = await ctx.api.pushCoach({
        scope: s.pushScope,
        today: todayISO(),
        confirmed: true,
      });
      els.pushDialog.close();
      if (result?.created?.length) {
        ctx.toast(result.message || `已推送 ${result.created.length} 节课程到 intervals.icu 日历。`, "success");
      } else {
        ctx.toast(result?.message || "没有新的骑行课程被推送。", "info");
      }
      if (Array.isArray(result?.errors) && result.errors.length) {
        ctx.toast(
          `部分课程推送失败：${result.errors[0].message || "请稍后重试"}`,
          "error"
        );
      } else if (Array.isArray(result?.skipped) && result.skipped.length && !result?.created?.length) {
        const first = result.skipped[0];
        if (first?.reason) ctx.toast(`${first.reason}`, "info");
      }
      await load({ refresh: true });
    } catch (error) {
      els.pushError.textContent = error?.message || "推送 intervals.icu 日历失败，请稍后重试。";
      els.pushError.hidden = false;
    } finally {
      s.pushing = false;
      updatePushButtons();
      if (els.pushDialog.open) {
        els.pushConfirmBtn.disabled = !(s.data?.push?.available);
        els.pushConfirmBtn.classList.remove("is-spinning");
        els.pushConfirmBtn.innerHTML =
          '<svg class="icon"><use href="#i-external"></use></svg><span>重试推送</span>';
      }
    }
  }

  // --- Root rendering --------------------------------------------------------

  function renderSkeletons() {
    els.overview.innerHTML = '<div class="panel coach-hero-skeleton"><div class="skeleton skeleton-line skeleton-line--short"></div><div class="skeleton skeleton-line skeleton-line--wide"></div><div class="skeleton skeleton-line"></div></div>';
    els.todayMeta.innerHTML = "";
    els.todayBody.innerHTML = '<div class="skeleton skeleton-card"></div><div class="skeleton skeleton-card"></div>';
    els.rail.innerHTML = '<div class="panel coach-rail-skeleton"><div class="skeleton skeleton-line skeleton-line--short"></div><div class="skeleton skeleton-line skeleton-line--wide"></div><div class="skeleton skeleton-line"></div></div>';
    els.weekMeta.innerHTML = "";
    els.weekList.innerHTML = '<div class="skeleton skeleton-card"></div><div class="skeleton skeleton-card"></div><div class="skeleton skeleton-card"></div>';
    els.strengthCount.textContent = "--";
    els.strengthList.innerHTML = '<div class="skeleton skeleton-card"></div><div class="skeleton skeleton-card"></div>';
    els.banner.innerHTML = "";
  }

  function renderErrorState(message) {
    els.overview.innerHTML = coachErrorHTML("教练数据暂时不可用", message || "请稍后重试或检查本地服务。");
    els.todayMeta.innerHTML = "";
    els.todayBody.innerHTML = coachErrorHTML("今日处方暂时不可用", "无法读取本地教练排课接口。");
    els.rail.innerHTML = "";
    els.weekMeta.innerHTML = "";
      els.weekList.innerHTML = coachErrorHTML("课表暂时不可用", "无法读取整周训练计划。");
    els.strengthCount.textContent = "--";
    els.strengthList.innerHTML = coachErrorHTML("力量课暂时不可用", "无法读取力量训练安排。");
    updatePushButtons();
  }

  function renderAll({ preserveProfile = false } = {}) {
    if (!s.data) return;
    renderOverview();
    renderToday();
    renderRail();
    renderWeek();
    renderStrength();
    updatePushButtons();
    if (!preserveProfile) populateProfileForm();
    renderBanner();
  }

  async function load({ refresh = false } = {}) {
    if (s.loading) return;
    s.loading = true;
    s.dataError = null;
    const seq = ++s.requestSeq;
    if (!s.data) renderSkeletons();
    updatePushButtons();
    try {
      const result = await ctx.api.getCoach({ today: todayISO(), refresh });
      if (seq !== s.requestSeq) return;
      s.data = result;
      s.loaded = true;
      s.dataError = null;
      applyConnection();
      renderAll({ preserveProfile: s.profileDirty });
    } catch (error) {
      if (seq !== s.requestSeq) return;
      s.dataError = error;
      if (!s.data) {
        renderErrorState(error?.message || "无法读取教练数据。");
      }
      renderBanner();
      if (!s.data) {
        try {
          ctx.setConnection("error", error);
        } catch {
          /* ignore shell errors */
        }
      }
    } finally {
      if (seq === s.requestSeq) {
        s.loading = false;
        updatePushButtons();
      }
    }
  }

  async function show() {
    if (s.loading) return;
    if (!s.loaded) {
      await load();
      return;
    }
    renderAll({ preserveProfile: s.profileDirty });
  }

  async function refresh() {
    if (s.loading || s.savingProfile || s.pushing) return false;
    if (!s.loaded) {
      await show();
      return true;
    }
    await load({ refresh: true });
    return true;
  }

  function resetRemote() {
    s.requestSeq += 1;
    s.loading = false;
    s.loaded = false;
    s.data = null;
    s.dataError = null;
    s.pushing = false;
    s.profileDirty = false;
    s.savingProfile = false;
    if (els.pushDialog.open) els.pushDialog.close();
  }

  // --- Events ----------------------------------------------------------------

  function handleViewClick(event) {
    const jump = event.target.closest("[data-jump-strength]");
    if (jump) {
      const date = jump.dataset.jumpStrength;
      const card = document.getElementById(`strength-${date}`);
      if (card) {
        card.scrollIntoView({ behavior: "smooth", block: "center" });
        card.classList.add("is-highlight");
        window.setTimeout(() => card.classList.remove("is-highlight"), 1500);
        card.querySelector("input")?.focus({ preventScroll: true });
      }
      return;
    }
    const actionTarget = event.target.closest("[data-coach-action]");
    if (!actionTarget) return;
    const action = actionTarget.dataset.coachAction;
    if (action === "retry") {
      void load({ refresh: true });
    } else if (action === "open-settings") {
      ctx.openSettings();
    }
  }

  function bindEvents() {
    els.view.addEventListener("click", handleViewClick);
    els.pushTodayBtn.addEventListener("click", () => openPushDialog("today"));
    els.pushWeekBtn.addEventListener("click", () => openPushDialog("week"));
    els.pushConfirmBtn.addEventListener("click", () => void handlePushConfirm());
    els.pushDialog.addEventListener("close", () => {
      if (s.pushing) return;
      els.pushError.hidden = true;
      els.pushError.textContent = "";
      els.pushConfirmBtn.classList.remove("is-spinning");
    });
    els.pushDialog.addEventListener("click", (event) => {
      if (event.target === els.pushDialog && !s.pushing) els.pushDialog.close();
    });

    els.strengthList.addEventListener("change", handleStrengthChange);
    els.profileForm.addEventListener("submit", (event) => void handleProfileSubmit(event));
    els.goalMode.addEventListener("change", () => {
      toggleEventFields();
      markProfileDirty();
    });
    els.phaseMode.addEventListener("change", () => {
      toggleManualPhase();
      markProfileDirty();
    });
    els.useSuggestedBtn.addEventListener("click", handleUseSuggested);
    els.availabilityInputs.forEach((input) => {
      input.addEventListener("input", () => {
        updateAvailabilityTotal();
        markProfileDirty();
        input.classList.remove("is-invalid");
      });
    });
    [
      els.ftpOverride,
      els.targetFtp,
      els.targetEventDate,
      els.targetEventName,
      els.manualPhase,
    ].forEach((input) => {
      input.addEventListener("input", () => {
        markProfileDirty();
        input.classList.remove("is-invalid");
      });
      input.addEventListener("change", () => {
        markProfileDirty();
        input.classList.remove("is-invalid");
      });
    });
  }

  bindEvents();

  return {
    show,
    refresh,
    resetRemote,
    isBusy: () => s.loading || s.savingProfile || s.pushing,
  };
}
