/* PMC chart: CTL / ATL / TSB lines with daily training-load bars. */

import { fmtNumber, fmtSigned, formatFullDateCN, formatMonthDay } from "./utils.js";

const FONT_FAMILY = "'Manrope', 'Segoe UI', 'Microsoft YaHei UI', sans-serif";
const COLORS = {
  ctl: "#38bdf8",
  atl: "#f87171",
  tsb: "#34d399",
  load: "rgba(56, 189, 248, 0.21)",
  loadHover: "rgba(56, 189, 248, 0.46)",
  grid: "rgba(148, 163, 184, 0.10)",
  tick: "#94a3b8",
  faint: "#64748b",
};

let chartInstance = null;

const zeroLinePlugin = {
  id: "buildupTsbZeroLine",
  afterDatasetsDraw(chart) {
    const scale = chart.scales?.y1;
    if (!scale) return;
    const y = scale.getPixelForValue(0);
    const { top, bottom, left, right } = chart.chartArea || {};
    if (y < top || y > bottom) return;
    const ctx = chart.ctx;
    ctx.save();
    ctx.beginPath();
    ctx.setLineDash([4, 4]);
    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(56, 189, 248, 0.22)";
    ctx.moveTo(left, y);
    ctx.lineTo(right, y);
    ctx.stroke();
    ctx.restore();
  },
};

export function isChartAvailable() {
  return typeof window !== "undefined" && typeof window.Chart === "function";
}

export function destroyPmcChart() {
  if (chartInstance) {
    try {
      chartInstance.destroy();
    } catch {
      /* ignore */
    }
    chartInstance = null;
  }
}

export function hasPmcChart() {
  return Boolean(chartInstance);
}

export function resizePmcChart() {
  if (chartInstance) {
    try {
      chartInstance.resize();
    } catch {
      /* ignore */
    }
  }
}

/**
 * Create the PMC chart. Returns true when Chart.js rendered it.
 * The caller is responsible for checking whether the canvas is visible.
 */
export function renderPmcChart(canvas, series) {
  if (!canvas || !isChartAvailable()) {
    destroyPmcChart();
    return false;
  }
  destroyPmcChart();

  const labels = series.map((item) => item.date);
  const loads = series.map((item) => item.load ?? 0);
  const ctl = series.map((item) => item.ctl);
  const atl = series.map((item) => item.atl);
  const tsb = series.map((item) => item.tsb);
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const dayCount = series.length;

  chartInstance = new window.Chart(canvas.getContext("2d"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          type: "bar",
          label: "训练负荷",
          data: loads,
          yAxisID: "y",
          backgroundColor: COLORS.load,
          hoverBackgroundColor: COLORS.loadHover,
          borderRadius: 2,
          borderSkipped: false,
          maxBarThickness: dayCount > 140 ? 7 : dayCount > 60 ? 10 : 15,
          categoryPercentage: 0.82,
          barPercentage: 0.88,
          order: 100,
        },
        {
          type: "line",
          label: "CTL 体能",
          data: ctl,
          yAxisID: "y",
          borderColor: COLORS.ctl,
          backgroundColor: "transparent",
          borderWidth: 2.3,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHoverBackgroundColor: COLORS.ctl,
          pointHoverBorderColor: "#0f172a",
          pointHoverBorderWidth: 2,
          tension: 0.35,
          spanGaps: true,
          order: 2,
        },
        {
          type: "line",
          label: "ATL 疲劳",
          data: atl,
          yAxisID: "y",
          borderColor: COLORS.atl,
          backgroundColor: "transparent",
          borderWidth: 1.9,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHoverBackgroundColor: COLORS.atl,
          pointHoverBorderColor: "#0f172a",
          pointHoverBorderWidth: 2,
          tension: 0.35,
          spanGaps: true,
          order: 3,
        },
        {
          type: "line",
          label: "TSB 状态",
          data: tsb,
          yAxisID: "y1",
          borderColor: COLORS.tsb,
          backgroundColor: "transparent",
          borderWidth: 1.8,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHoverBackgroundColor: COLORS.tsb,
          pointHoverBorderColor: "#0f172a",
          pointHoverBorderWidth: 2,
          tension: 0.3,
          spanGaps: true,
          fill: {
            target: "origin",
            above: "rgba(56, 189, 248, 0.10)",
            below: "rgba(248, 113, 113, 0.10)",
          },
          order: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: reducedMotion
        ? false
        : {
            duration: 650,
            easing: "easeOutQuart",
          },
      interaction: {
        mode: "index",
        intersect: false,
      },
      layout: {
        padding: { top: 6, right: 2, bottom: 0, left: 0 },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: "rgba(15, 23, 42, 0.97)",
          borderColor: "rgba(148, 163, 184, 0.22)",
          borderWidth: 1,
          titleColor: "#e2e8f0",
          bodyColor: "#cbd5e1",
          padding: 11,
          cornerRadius: 10,
          caretSize: 5,
          displayColors: true,
          boxWidth: 7,
          boxHeight: 7,
          boxPadding: 4,
          usePointStyle: true,
          titleFont: { family: FONT_FAMILY, size: 11.5, weight: "700" },
          bodyFont: { family: FONT_FAMILY, size: 11, weight: "500" },
          titleMarginBottom: 6,
          bodySpacing: 4,
          callbacks: {
            title(items) {
              if (!items.length) return "";
              return formatFullDateCN(items[0].label);
            },
            label(context) {
              const value = context.parsed.y;
              switch (context.datasetIndex) {
                case 0:
                  return `训练负荷  ${fmtNumber(Number(value) || 0, 0)} TSS`;
                case 1:
                  return `CTL 体能  ${fmtNumber(value, 1)}`;
                case 2:
                  return `ATL 疲劳  ${fmtNumber(value, 1)}`;
                case 3:
                  return `TSB 状态  ${fmtSigned(value, 1)}`;
                default:
                  return "";
              }
            },
            labelPointStyle(context) {
              if (context.datasetIndex === 0) {
                return { pointStyle: "rectRounded", rotation: 0 };
              }
              return { pointStyle: "circle", rotation: 0 };
            },
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          border: { display: false },
          ticks: {
            color: COLORS.tick,
            font: { family: FONT_FAMILY, size: 10, weight: "500" },
            maxRotation: 0,
            autoSkip: true,
            maxTicksLimit: dayCount <= 30 ? 8 : dayCount <= 90 ? 9 : 10,
            padding: 7,
            callback(value) {
              const label = this.getLabelForValue(value);
              return formatMonthDay(label);
            },
          },
        },
        y: {
          position: "left",
          beginAtZero: true,
          grace: "10%",
          grid: {
            color: COLORS.grid,
            drawTicks: false,
            lineWidth: 1,
          },
          border: { display: false },
          ticks: {
            color: COLORS.tick,
            font: { family: FONT_FAMILY, size: 10, weight: "500" },
            maxTicksLimit: 6,
            padding: 8,
            callback(value) {
              const num = Number(value);
              return Math.abs(num) >= 1000 ? `${(num / 1000).toFixed(1)}k` : String(Math.round(num));
            },
          },
          title: {
            display: true,
            text: "负荷 / CTL / ATL",
            color: COLORS.faint,
            font: { family: FONT_FAMILY, size: 9.5, weight: "500" },
            padding: { top: 0, bottom: 4 },
          },
        },
        y1: {
          position: "right",
          suggestedMin: -30,
          suggestedMax: 30,
          grace: "8%",
          grid: { display: false },
          border: { display: false },
          ticks: {
            color: "rgba(56, 189, 248, 0.7)",
            font: { family: FONT_FAMILY, size: 10, weight: "500" },
            maxTicksLimit: 5,
            padding: 8,
            callback(value) {
              const num = Number(value);
              return num > 0 ? `+${Math.round(num)}` : String(Math.round(num));
            },
          },
          title: {
            display: true,
            text: "TSB 状态",
            color: "rgba(56, 189, 248, 0.5)",
            font: { family: FONT_FAMILY, size: 9.5, weight: "500" },
            padding: { top: 0, bottom: 4 },
          },
        },
      },
    },
    plugins: [zeroLinePlugin],
  });

  return true;
}
