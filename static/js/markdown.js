/* Build a copy-ready Markdown debrief from the current local state. */

import {
  fmtDistance,
  fmtDurationLong,
  fmtLoad,
  fmtNumber,
  fmtSigned,
  fmtSleep,
  formatDateTime,
  formatFullDateCN,
  ratingValueText,
  sportMeta,
} from "./utils.js";

function textOrEmpty(value, fallback = "_未填写_") {
  const text = String(value || "").trim();
  return text || fallback;
}

function blockquote(text) {
  return String(text || "")
    .split(/\r?\n/)
    .map((line) => `> ${line}`.trimEnd())
    .join("\n");
}

function listItem(label, value) {
  return `- **${label}**：${value}`;
}

export function buildReviewMarkdown({ date, day, review, athlete }) {
  const today = new Date();
  const lines = [];
  lines.push(`# 每日训练复盘 · ${date}`);
  lines.push("");
  lines.push(
    `> 导出时间：${formatDateTime(today.toISOString())} · 数据来源：intervals.icu + BUILDUP 本地复盘`
  );
  if (athlete?.name) {
    lines.push(`> 运动员：${athlete.name}`);
  }
  lines.push("");

  if (day) {
    const totals = day.totals || {};
    lines.push("## 今日概览");
    lines.push("");
    lines.push(
      listItem(
        "实际训练负荷",
        `${fmtLoad(totals.load)} TSS${
          totals.plannedLoad != null
            ? `（计划 ${fmtLoad(totals.plannedLoad)} TSS${
                totals.completionPct != null ? `，完成率 ${Math.round(totals.completionPct)}%` : ""
              }）`
            : "（今日没有设定计划负荷）"
        }`
      )
    );
    lines.push(
      listItem(
        "训练时长",
        `${fmtDurationLong(totals.durationSecs)} · ${totals.activityCount ?? 0} 次训练`
      )
    );
    lines.push(listItem("移动距离", fmtDistance(totals.distanceMeters)));
    if (day.wellness) {
      lines.push(
        listItem(
          "TSB / 状态",
          `${fmtSigned(day.wellness.tsb, 1)}${day.form?.label ? `（${day.form.label}）` : ""}`
        )
      );
    } else {
      lines.push(listItem("TSB / 状态", "--（暂无 wellness 记录）"));
    }
    lines.push("");

    lines.push("## 计划训练");
    lines.push("");
    if (day.events?.length) {
      day.events.forEach((event, index) => {
        lines.push(`### ${index + 1}. ${event.name}`);
        lines.push("");
        lines.push(
          listItem(
            "类型",
            `${event.categoryLabel || "日程"}${event.type ? ` · ${sportMeta(event.type).label}` : ""}`
          )
        );
        const targets = [];
        if (event.plannedLoad != null) targets.push(`${fmtLoad(event.plannedLoad)} TSS`);
        if (event.targetTimeSecs != null) targets.push(fmtDurationLong(event.targetTimeSecs));
        if (event.targetDistanceMeters != null) targets.push(fmtDistance(event.targetDistanceMeters));
        if (targets.length) lines.push(listItem("目标", targets.join(" · ")));
        if (event.description) {
          lines.push("");
          lines.push(blockquote(event.description));
        }
        lines.push("");
      });
    } else {
      lines.push("_今日没有计划训练或日程事件。_");
      lines.push("");
    }

    lines.push("## 实际完成");
    lines.push("");
    if (day.activities?.length) {
      day.activities.forEach((activity, index) => {
        const sport = sportMeta(activity.type);
        lines.push(
          `### ${index + 1}. ${activity.name}${activity.startTime ? `（${activity.startTime}）` : ""}`
        );
        lines.push("");
        lines.push(listItem("运动类型", sport.label));
        lines.push(
          listItem(
            "训练数据",
            [
              `时长 ${fmtDurationLong(activity.durationSecs)}`,
              `距离 ${fmtDistance(activity.distanceMeters)}`,
              `负荷 ${fmtLoad(activity.trainingLoad)} TSS`,
              `IF ${activity.intensityFactor != null ? activity.intensityFactor.toFixed(2) : "--"}`,
              `NP ${activity.normalizedPower != null ? `${Math.round(activity.normalizedPower)} W` : "--"}`,
              `平均心率 ${activity.averageHeartRate != null ? `${activity.averageHeartRate} bpm` : "--"}`,
              `活动 RPE ${activity.rpe != null ? `${activity.rpe}/10` : "--"}`,
            ].join(" · ")
          )
        );
        if (activity.compliancePct != null) {
          lines.push(listItem("计划吻合度", `${Math.round(activity.compliancePct)}%`));
        }
        if (activity.description) {
          lines.push("");
          lines.push(activity.description);
        }
        lines.push("");
      });
    } else {
      lines.push("_今日没有实际训练记录。_");
      lines.push("");
    }

    lines.push("## 身体与恢复");
    lines.push("");
    lines.push("| 指标 | 数值 |");
    lines.push("| --- | --- |");
    const wellness = day.wellness || {};
    lines.push(`| CTL（体能） | ${fmtNumber(wellness.ctl, 1)} |`);
    lines.push(`| ATL（疲劳） | ${fmtNumber(wellness.atl, 1)} |`);
    lines.push(
      `| TSB（状态） | ${fmtSigned(wellness.tsb, 1)}${day.form?.label ? ` · ${day.form.label}` : ""} |`
    );
    lines.push(
      `| 静息心率 RHR | ${wellness.restingHR != null ? `${wellness.restingHR} bpm` : "--"} |`
    );
    lines.push(`| HRV | ${wellness.hrv != null ? `${fmtNumber(wellness.hrv, 1)} ms` : "--"} |`);
    lines.push(`| 睡眠 | ${fmtSleep(wellness.sleepSecs)} |`);
    lines.push(`| 体重 | ${wellness.weight != null ? `${fmtNumber(wellness.weight, 1)} kg` : "--"} |`);
    lines.push("");
    if (day.form?.message) {
      lines.push(`> ${day.form.message}`);
      lines.push("");
    }
  } else {
    lines.push("## 今日概览");
    lines.push("");
    lines.push("_本次导出时未同步 intervals.icu 数据，以下仅包含本地复盘内容。_");
    lines.push("");
  }

  lines.push("## 主观感受");
  lines.push("");
  const ratings = review?.ratings || {};
  lines.push(listItem("主观强度（RPE）", ratingValueText("rpe", ratings.rpe)));
  lines.push(listItem("疲劳度", ratingValueText("fatigue", ratings.fatigue)));
  lines.push(listItem("心情", ratingValueText("mood", ratings.mood)));
  lines.push("");

  lines.push("## 今日亮点");
  lines.push("");
  lines.push(textOrEmpty(review?.highlights));
  lines.push("");
  lines.push("## 存在问题");
  lines.push("");
  lines.push(textOrEmpty(review?.issues));
  lines.push("");
  lines.push("## 明日调整建议");
  lines.push("");
  lines.push(textOrEmpty(review?.adjustments));
  lines.push("");
  lines.push("---");
  lines.push("");
  lines.push(`*复盘日期：${formatFullDateCN(date)} · 由 BUILDUP 本地训练复盘台生成*`);
  lines.push("");

  return lines.join("\n");
}

export function markdownFilename(date) {
  return `buildup-review-${date}.md`;
}
