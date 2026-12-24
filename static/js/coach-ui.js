/* Shared presentation helpers for the local coach (Coach Center + daily fallback). */

import { escapeHTML, fmtDuration, fmtLoad } from "./utils.js";

const ROLE_LABELS = {
  warmup: "热身",
  main: "主体",
  padding: "补量",
  cooldown: "冷身",
};

const GROUP_LABELS = {
  base: "基础必选",
  intensity: "高强度加练",
  duration: "长距离加练",
};

export function minutesText(minutes) {
  if (minutes == null || !Number.isFinite(Number(minutes))) return "--";
  const value = Math.round(Number(minutes));
  if (value >= 60) {
    const hours = Math.floor(value / 60);
    const rest = value % 60;
    return rest ? `${hours} 小时 ${rest} 分钟` : `${hours} 小时`;
  }
  return `${value} 分钟`;
}

export function badgeHTML(badge) {
  const item = typeof badge === "string" ? { label: badge, tone: "muted" } : badge || {};
  const tone = ["today", "race", "danger", "warn", "info", "good", "muted", "strength", "coach"].includes(
    item.tone
  )
    ? item.tone
    : "muted";
  return `<span class="coach-badge coach-badge--${tone}">${escapeHTML(item.label || "")}</span>`;
}

export function badgesHTML(badges) {
  if (!Array.isArray(badges) || !badges.length) return "";
  return badges.map(badgeHTML).join("");
}

export function powerText(pct, watts) {
  const p = Array.isArray(pct) ? pct : [0, 0];
  const w = Array.isArray(watts) ? watts : [0, 0];
  return `${p[0]}–${p[1]}% FTP · ${w[0]}–${w[1]} W`;
}

function structureHead(role, label, duration) {
  return `
    <div class="structure-head">
      <span class="structure-role structure-role--${escapeHTML(role)}">${escapeHTML(
        ROLE_LABELS[role] || "训练"
      )}</span>
      <span class="structure-name">${escapeHTML(label || "")}</span>
      <span class="structure-duration">${escapeHTML(duration)}</span>
    </div>
  `;
}

function steadyStructureHTML(block, { compact = false } = {}) {
  const role = block.role || "main";
  const pct = block.powerPct || [0, 0];
  const watts = block.powerWatts || [0, 0];
  return `
    <div class="structure-block structure-block--${escapeHTML(role)}">
      ${structureHead(role, block.label || "", minutesText(block.durationMin))}
      <div class="structure-target">
        <span class="zone-tag">${escapeHTML(block.zoneLabel || "")}</span>
        <strong>${escapeHTML(powerText(pct, watts))}</strong>
        ${block.cadence ? `<span class="structure-cadence">踏频 ${escapeHTML(block.cadence)}</span>` : ""}
      </div>
      ${
        !compact && block.note
          ? `<p class="structure-note">${escapeHTML(block.note)}</p>`
          : ""
      }
    </div>
  `;
}

function intervalsStructureHTML(block, { compact = false } = {}) {
  const role = block.role || "main";
  const work = block.work || {};
  const rest = block.rest || null;
  const reps = Number(block.repeats) || 1;
  const workMin = Number(work.durationMin) || 0;
  const restMin = rest ? Number(rest.durationMin) || 0 : 0;
  const total = reps * workMin + Math.max(0, reps - 1) * restMin;
  const wp = work.powerPct || [0, 0];
  const ww = work.powerWatts || [0, 0];
  const restLine = rest
    ? `<div class="structure-rest"><span>组间恢复</span> ${escapeHTML(
        minutesText(restMin)
      )} · ${escapeHTML(rest.zoneLabel || "Z1 主动恢复")} · ${escapeHTML(
        powerText(rest.powerPct || [50, 58], rest.powerWatts || [0, 0])
      )}</div>`
    : "";
  return `
    <div class="structure-block structure-block--${escapeHTML(role)} structure-block--intervals">
      ${structureHead(role, block.label || "", `${minutesText(total)} · ${reps} 组`)}
      <div class="structure-target">
        <span class="zone-tag">${escapeHTML(work.zoneLabel || block.zoneLabel || "")}</span>
        <strong>${escapeHTML(`${reps} × ${minutesText(workMin)} @ ${powerText(wp, ww)}`)}</strong>
        ${
          work.cadence
            ? `<span class="structure-cadence">踏频 ${escapeHTML(work.cadence)}</span>`
            : ""
        }
      </div>
      ${restLine}
      ${
        !compact && block.note
          ? `<p class="structure-note">${escapeHTML(block.note)}</p>`
          : ""
      }
    </div>
  `;
}

export function rideStructureHTML(ride, { compact = true } = {}) {
  const blocks = Array.isArray(ride?.blocks) ? ride.blocks : [];
  if (!blocks.length) return "";
  return `<div class="ride-structure">${blocks
    .map((block) =>
      block.kind === "intervals"
        ? intervalsStructureHTML(block, { compact })
        : steadyStructureHTML(block, { compact })
    )
    .join("")}</div>`;
}

export function rideTargetChipsHTML(ride) {
  if (!ride) return "";
  const chips = [
    `<span class="coach-chip"><small>预计时长</small>${escapeHTML(minutesText(ride.durationMin))}</span>`,
    `<span class="coach-chip"><small>预计 TSS</small>${escapeHTML(fmtLoad(ride.estTss))}</span>`,
    `<span class="coach-chip coach-chip--zone"><small>主课</small>${escapeHTML(
      ride.targetSummary || "教练处方"
    )}</span>`,
  ];
  return `<div class="coach-chip-row">${chips.join("")}</div>`;
}

export function strengthTargetChipsHTML(strength) {
  if (!strength) return "";
  return `
    <div class="coach-chip-row">
      <span class="coach-chip"><small>预计时长</small>${escapeHTML(minutesText(strength.durationMin))}</span>
      <span class="coach-chip"><small>估算 TSS</small>${escapeHTML(fmtLoad(strength.estTss))}</span>
      <span class="coach-chip coach-chip--zone"><small>Routine</small>${escapeHTML(
        strength.routineId || ""
      )}</span>
    </div>
  `;
}

function strengthPreviewHTML(strength) {
  const exercises = Array.isArray(strength.exercises) ? strength.exercises : [];
  const list = exercises
    .slice(0, 4)
    .map(
      (exercise) =>
        `<li><span>${escapeHTML(exercise.name)}</span><small>${escapeHTML(
          exercise.prescription || ""
        )}</small></li>`
    )
    .join("");
  return `
    <ul class="strength-preview">${list}</ul>
    ${
      exercises.length > 4
        ? `<p class="coach-note">另有 ${exercises.length - 4} 个动作；完整动作要点与打卡请到「教练中心 → 无器械力量」。</p>`
        : ""
    }
  `;
}

function adjustmentsHTML(items) {
  if (!Array.isArray(items) || !items.length) return "";
  return `
    <ul class="coach-adjustments">
      ${items.map((item) => `<li>${escapeHTML(item)}</li>`).join("")}
    </ul>
  `;
}

function coachRideCard(ride, plan, { compact = true } = {}) {
  const adjustments = (plan.adjustments || []).filter(Boolean);
  const sessionNotes = Array.isArray(ride.notes) ? ride.notes : [];
  return `
    <article class="coach-plan-card coach-plan-card--ride">
      <div class="coach-plan-top">
        <span class="coach-source"><svg class="icon"><use href="#i-bolt"></use></svg>本地教练推荐</span>
        <span class="coach-plan-phase">${escapeHTML(plan.phase?.label || "")}${plan.dynamic === false ? " · 静态排课" : ""}</span>
      </div>
      <h4>${escapeHTML(ride.name)}</h4>
      <p class="coach-purpose">${escapeHTML(ride.purpose || "")}</p>
      ${rideTargetChipsHTML(ride)}
      ${rideStructureHTML(ride, { compact })}
      ${
        !compact && sessionNotes.length
          ? `<ul class="coach-session-notes">${sessionNotes
              .map((note) => `<li>${escapeHTML(note)}</li>`)
              .join("")}</ul>`
          : ""
      }
      ${adjustmentsHTML(adjustments)}
      ${
        plan.calendar?.hasPlanEvent
          ? `<p class="coach-inline-warning">intervals.icu 日历已有骑行计划；每日复盘会优先展示日历计划。</p>`
          : ""
      }
    </article>
  `;
}

function coachStrengthCard(strength, plan) {
  const focus = Array.isArray(strength.focus) ? strength.focus.join(" · ") : "";
  return `
    <article class="coach-plan-card coach-plan-card--strength">
      <div class="coach-plan-top">
        <span class="coach-source coach-source--strength"><svg class="icon"><use href="#i-strength"></use></svg>无器械力量</span>
        <span class="coach-plan-phase">${escapeHTML(plan.phase?.label || "")}</span>
      </div>
      <h4>${escapeHTML(strength.name)}</h4>
      <p class="coach-purpose">${escapeHTML(strength.purpose || focus)}</p>
      ${strengthTargetChipsHTML(strength)}
      ${strengthPreviewHTML(strength)}
    </article>
  `;
}

function coachRaceCard(plan) {
  const name = plan.raceName || plan.race?.name || "目标赛事日";
  return `
    <article class="coach-plan-card coach-plan-card--race">
      <div class="coach-plan-top">
        <span class="coach-source coach-source--race"><svg class="icon"><use href="#i-flag"></use></svg>目标赛事日</span>
      </div>
      <h4>${escapeHTML(name)}</h4>
      <p class="coach-purpose">按赛事策略与补给计划执行；教练课表不叠加额外骑行或力量。</p>
      <ul class="coach-session-notes">
        <li>赛前 2 小时完成简单碳水早餐；提前到场，按 15–20 分钟渐进热身。</li>
        <li>前半程控制强度，按计划补给；赛后 30 分钟内补碳水与蛋白质。</li>
      </ul>
    </article>
  `;
}

function coachRestCard(plan) {
  return `
    <article class="coach-plan-card coach-plan-card--rest">
      <div class="coach-plan-top">
        <span class="coach-source"><svg class="icon"><use href="#i-moon"></use></svg>教练安排 · 恢复日</span>
      </div>
      <h4>完全休息</h4>
      <p class="coach-purpose">${escapeHTML(plan.restReason || "今天没有骑行或力量安排，把恢复当成训练的一部分。")}</p>
      <ul class="coach-session-notes">
        <li>补充睡眠与蛋白质；可做 5–10 分钟轻柔活动或呼吸练习。</li>
        <li>如果今天已经完成训练，计划完成率会显示为 --；以主观恢复感为准。</li>
      </ul>
    </article>
  `;
}

/** Render the coach's today plan cards for the daily debrief plan column. */
export function coachPlanCardsHTML(plan, { compact = true } = {}) {
  if (!plan) return "";
  if (plan.race) return coachRaceCard(plan);
  const sessions = Array.isArray(plan.sessions) ? plan.sessions : [];
  if (!sessions.length) return coachRestCard(plan);
  return sessions
    .map((session) => {
      if (session.kind === "ride") return coachRideCard(session, plan, { compact });
      if (session.kind === "strength") return coachStrengthCard(session, plan);
      return "";
    })
    .join("");
}

export function strengthExerciseMeta(exercise) {
  return `${exercise.prescription || ""} · ${exercise.target || ""}`;
}

export { GROUP_LABELS };
