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

export function renderCompareCharts(rows, sectors, opts = {}) {
  const logScale = Boolean(opts.logScale);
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
    legend: { top: 0, textStyle: { fontSize: 11 } },
    grid: { left: 76, right: 24, top: 40, bottom: 42 },
    xAxis: {
      type: logScale ? "log" : "value",
      name: logScale ? "總用電量 (MWh, 對數)" : "總用電量 (MWh)",
      nameLocation: "middle",
      nameGap: 26,
      splitLine: { lineStyle: { color: "#F1F5F9" } },
    },
    yAxis: {
      type: logScale ? "log" : "value",
      name: logScale ? "公噸 CO2e (對數)" : "公噸 CO2e",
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
    grid: { left: 150, right: 24, top: 10, bottom: 30 },
    xAxis: { type: "value", splitLine: { lineStyle: { color: "#F1F5F9" } } },
    yAxis: {
      type: "category",
      data: topEm.map((r) => `${r.company_name} (${r.year})`),
      axisLabel: { interval: 0, fontSize: 11, color: "#334155" },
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
    grid: { left: 150, right: 24, top: 10, bottom: 30 },
    xAxis: { type: "value", splitLine: { lineStyle: { color: "#F1F5F9" } } },
    yAxis: {
      type: "category",
      data: topEl.map((r) => `${r.company_name} (${r.year})`),
      axisLabel: { interval: 0, fontSize: 11, color: "#334155" },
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
    tooltip: { trigger: "axis" },
    legend: { top: 0, textStyle: { fontSize: 11 } },
    grid: { left: 48, right: 16, top: 38, bottom: 36 },
    xAxis: { type: "category", data: secList, axisLabel: { interval: 0, fontSize: 11 } },
    yAxis: { type: "value", max: 100, axisLabel: { formatter: "{value}%" }, splitLine: { lineStyle: { color: "#F1F5F9" } } },
    series: [
      { name: "水回收率", type: "bar", data: secList.map((s) => secAvg(s, "water_pct")), itemStyle: { color: "#0F766E" } },
      { name: "再生能源", type: "bar", data: secList.map((s) => secAvg(s, "renewable_pct")), itemStyle: { color: "#D97706" } },
      { name: "廢棄物再利用", type: "bar", data: secList.map((s) => secAvg(s, "waste_pct")), itemStyle: { color: "#334155" } },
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
    grid: { left: 48, right: 24, top: 24, bottom: 40 },
    xAxis: { type: "value", name: "再生能源 (%)", nameLocation: "middle", nameGap: 24, splitLine: { lineStyle: { color: "#F1F5F9" } } },
    yAxis: { type: "value", name: "廢棄物 (%)", scale: true, splitLine: { lineStyle: { color: "#F1F5F9" } } },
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
          label: { fontSize: 11, color: "#64748B", formatter: "{b}: {c}%" },
          data: [
            { xAxis: avgRe, name: "綠電均線" },
            { yAxis: avgWa, name: "廢棄物均線" },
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
