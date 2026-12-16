import { STATE, PALETTE } from "./state.js";
import { esc } from "./api.js";

export function disposeCharts() {
  for (const ch of STATE.charts) {
    try { ch.dispose(); } catch {}
  }
  STATE.charts = [];
}

export function makeChart(domId, option) {
  const el = document.getElementById(domId);
  if (!el || typeof window.echarts === "undefined") return null;
  const chart = window.echarts.init(el);
  chart.setOption(option);
  STATE.charts.push(chart);
  return chart;
}

let resizeTimer = null;
window.addEventListener("resize", () => {
  if (resizeTimer) clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    for (const ch of STATE.charts) {
      try { ch.resize(); } catch {}
    }
  }, 120);
});

function fmtCompactNum(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  if (n >= 1e7) return `${(n / 1e6).toFixed(0)}M`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e4) return `${Math.round(n / 1e3)}k`;
  return String(n);
}

export function renderCompareCharts(rows, sectors, opts = {}) {
  const logScale = Boolean(opts.logScale);
  const isMobile = window.innerWidth < 640;
  const onCompanyClick = typeof opts.onCompanyClick === "function" ? opts.onCompanyClick : null;

  const scatterSeries = sectors.map((sec, idx) => ({
    name: sec,
    type: "scatter",
    color: PALETTE[idx % PALETTE.length],
    symbolSize: (val) => Math.max(10, Math.min(40, (val[2] || 8) * 1.3)),
    data: rows
      .filter((r) => {
        if (r.sector !== sec || r.emissions_tonnes == null || r.electricity_mwh == null) return false;
        if (logScale && (r.emissions_tonnes <= 0 || r.electricity_mwh <= 0)) return false;
        return true;
      })
      .map((r) => ({
        value: [r.electricity_mwh, r.emissions_tonnes, r.renewable_pct || 8],
        raw: r,
      })),
  }));

  const scatterChart = makeChart("chart-hero-scatter", {
    tooltip: {
      trigger: "item",
      formatter: (p) => {
        const r = p.data.raw;
        return `<div class="text-xs"><b>${esc(r.company_name)}</b> (${esc(r.sector)})<br/>
          排放：${esc(r.scope_1_2_emissions)}<br/>
          用電：${esc(r.electricity_consumption)}<br/>
          綠電：${esc(r.renewable_energy_ratio)} ｜ 水回收：${esc(r.water_recycling_rate)}</div>`;
      },
    },
    legend: { top: 0, type: isMobile ? "scroll" : "plain", textStyle: { fontSize: 11 } },
    grid: { left: isMobile ? 16 : 24, right: isMobile ? 22 : 36, top: isMobile ? 54 : 52, bottom: 42, containLabel: true },
    xAxis: {
      type: logScale ? "log" : "value",
      name: logScale ? "總用電量 (MWh, 對數)" : "總用電量 (MWh)",
      nameLocation: "middle",
      nameGap: 26,
      splitNumber: isMobile ? 3 : 5,
      axisLabel: { fontSize: 10.5, color: "#64748B", formatter: fmtCompactNum, hideOverlap: true },
      splitLine: { lineStyle: { color: "#F1F5F9" } },
    },
    yAxis: {
      type: logScale ? "log" : "value",
      name: logScale ? "公噸 CO2e (對數)" : "公噸 CO2e",
      nameTextStyle: { align: "left", fontSize: 11, padding: [0, 0, 4, 0] },
      axisLabel: { fontSize: 10.5, color: "#64748B", formatter: fmtCompactNum },
      splitLine: { lineStyle: { color: "#F1F5F9" } },
    },
    series: scatterSeries,
  });
  if (scatterChart && onCompanyClick) {
    scatterChart.on("click", (p) => {
      if (p.data?.raw) onCompanyClick(p.data.raw);
    });
  }

  const topEm = rows
    .filter((r) => r.emissions_tonnes != null)
    .sort((a, b) => b.emissions_tonnes - a.emissions_tonnes)
    .slice(0, 15)
    .reverse();

  const emChart = makeChart("chart-emissions-bar", {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: isMobile ? 105 : 155, right: isMobile ? 26 : 34, top: 10, bottom: 30 },
    xAxis: {
      type: "value",
      splitNumber: isMobile ? 3 : 4,
      axisLabel: { fontSize: 10.5, color: "#64748B", formatter: fmtCompactNum, hideOverlap: true },
      splitLine: { lineStyle: { color: "#F1F5F9" } },
    },
    yAxis: {
      type: "category",
      data: topEm.map((r) => `${r.company_name} (${r.year})`),
      axisLabel: { interval: 0, fontSize: isMobile ? 10 : 11, color: "#334155", width: isMobile ? 96 : 142, overflow: "truncate" },
    },
    series: [
      {
        type: "bar",
        data: topEm.map((r) => ({ value: r.emissions_tonnes, raw: r })),
        itemStyle: { color: "#0F766E", borderRadius: [0, 4, 4, 0] },
      },
    ],
  });
  if (emChart && onCompanyClick) {
    emChart.on("click", (p) => {
      if (p.data?.raw) onCompanyClick(p.data.raw);
    });
  }

  const topEl = rows
    .filter((r) => r.electricity_mwh != null)
    .sort((a, b) => b.electricity_mwh - a.electricity_mwh)
    .slice(0, 15)
    .reverse();

  const elChart = makeChart("chart-electricity-bar", {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: isMobile ? 105 : 155, right: isMobile ? 26 : 34, top: 10, bottom: 30 },
    xAxis: {
      type: "value",
      splitNumber: isMobile ? 3 : 4,
      axisLabel: { fontSize: 10.5, color: "#64748B", formatter: fmtCompactNum, hideOverlap: true },
      splitLine: { lineStyle: { color: "#F1F5F9" } },
    },
    yAxis: {
      type: "category",
      data: topEl.map((r) => `${r.company_name} (${r.year})`),
      axisLabel: { interval: 0, fontSize: isMobile ? 10 : 11, color: "#334155", width: isMobile ? 96 : 142, overflow: "truncate" },
    },
    series: [
      {
        type: "bar",
        data: topEl.map((r) => ({ value: r.electricity_mwh, raw: r })),
        itemStyle: { color: "#334155", borderRadius: [0, 4, 4, 0] },
      },
    ],
  });
  if (elChart && onCompanyClick) {
    elChart.on("click", (p) => {
      if (p.data?.raw) onCompanyClick(p.data.raw);
    });
  }

  const secList = [...new Set(rows.map((r) => r.sector))];
  const secAvg = (sec, key) => {
    const vals = rows.filter((r) => r.sector === sec && r[key] != null).map((r) => r[key]);
    return vals.length ? Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(1)) : 0;
  };
  makeChart("chart-sector-ratios", {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    legend: { top: 0, textStyle: { fontSize: 11 } },
    grid: { left: 46, right: 16, top: 38, bottom: isMobile ? 54 : 36 },
    xAxis: {
      type: "category",
      data: secList,
      axisLabel: { interval: 0, fontSize: isMobile ? 10 : 11, color: "#475569", margin: 10, rotate: isMobile ? 28 : 0 },
      splitArea: {
        show: true,
        areaStyle: { color: ["rgba(241, 245, 249, 0.55)", "rgba(255, 255, 255, 0)"] },
      },
    },
    yAxis: { type: "value", max: 100, axisLabel: { formatter: "{value}%" }, splitLine: { lineStyle: { color: "#F1F5F9" } } },
    series: [
      {
        name: "水回收率",
        type: "bar",
        barGap: "12%",
        barCategoryGap: "42%",
        barMaxWidth: 18,
        data: secList.map((s) => secAvg(s, "water_pct")),
        itemStyle: { color: "#0F766E", borderRadius: [3, 3, 0, 0] },
      },
      {
        name: "再生能源",
        type: "bar",
        barGap: "12%",
        barCategoryGap: "42%",
        barMaxWidth: 18,
        data: secList.map((s) => secAvg(s, "renewable_pct")),
        itemStyle: { color: "#D97706", borderRadius: [3, 3, 0, 0] },
      },
      {
        name: "廢棄物再利用",
        type: "bar",
        barGap: "12%",
        barCategoryGap: "42%",
        barMaxWidth: 18,
        data: secList.map((s) => secAvg(s, "waste_pct")),
        itemStyle: { color: "#334155", borderRadius: [3, 3, 0, 0] },
      },
    ],
  });

  const quadRows = rows.filter((r) => r.renewable_pct != null && r.waste_pct != null);
  const avgRe = quadRows.length ? Number((quadRows.reduce((s, r) => s + r.renewable_pct, 0) / quadRows.length).toFixed(1)) : 0;
  const avgWa = quadRows.length ? Number((quadRows.reduce((s, r) => s + r.waste_pct, 0) / quadRows.length).toFixed(1)) : 0;
  const quadChart = makeChart("chart-quadrant", {
    tooltip: {
      trigger: "item",
      formatter: (p) => `<b>${esc(p.data.name)}</b><br/>再生能源：${p.value[0]}%<br/>廢棄物再利用：${p.value[1]}%`,
    },
    grid: { left: 52, right: 28, top: 38, bottom: 42 },
    xAxis: { type: "value", name: "再生能源 (%)", nameLocation: "middle", nameGap: 24, splitLine: { lineStyle: { color: "#F1F5F9" } } },
    yAxis: {
      type: "value",
      name: "廢棄物 (%)",
      nameTextStyle: { align: "left", fontSize: 11, padding: [0, 0, 4, 0] },
      scale: true,
      splitLine: { lineStyle: { color: "#F1F5F9" } },
    },
    series: [
      {
        type: "scatter",
        symbolSize: 12,
        itemStyle: { color: "#0F766E", opacity: 0.85 },
        data: quadRows.map((r) => ({ name: r.company_name, value: [r.renewable_pct, r.waste_pct], raw: r })),
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { type: "dashed", color: "#94A3B8", width: 1 },
          label: { fontSize: 10.5, color: "#475569", formatter: "{b}: {c}%" },
          data: [
            { xAxis: avgRe, name: "綠電均線", label: { position: "insideEndTop" } },
            { yAxis: avgWa, name: "廢棄物均線", label: { position: "insideEndTop" } },
          ],
        },
      },
    ],
  });
  if (quadChart && onCompanyClick) {
    quadChart.on("click", (p) => {
      if (p.data?.raw) onCompanyClick(p.data.raw);
    });
  }
}

export function renderSupervisorCharts(dash) {
  makeChart("sup-sector-chart", {
    tooltip: { trigger: "axis" },
    grid: { left: 110, right: 24, top: 10, bottom: 24 },
    xAxis: { type: "value", splitLine: { lineStyle: { color: "#F1F5F9" } } },
    yAxis: {
      type: "category",
      data: (dash.sector_counts || []).map((x) => x.sector),
      axisLabel: { interval: 0, fontSize: 11 },
    },
    series: [{ type: "bar", data: (dash.sector_counts || []).map((x) => x.count), itemStyle: { color: "#0F766E", borderRadius: [0, 4, 4, 0] } }],
  });

  makeChart("sup-status-chart", {
    tooltip: { trigger: "axis" },
    grid: { left: 110, right: 24, top: 10, bottom: 24 },
    xAxis: { type: "value", splitLine: { lineStyle: { color: "#F1F5F9" } } },
    yAxis: {
      type: "category",
      data: (dash.status_counts || []).map((x) => x.status),
      axisLabel: { interval: 0, fontSize: 11 },
    },
    series: [{ type: "bar", data: (dash.status_counts || []).map((x) => x.count), itemStyle: { color: "#334155", borderRadius: [0, 4, 4, 0] } }],
  });
}
