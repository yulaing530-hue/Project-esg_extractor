import { STATE, PALETTE } from "../state.js";
import { api, esc, toast } from "../api.js";
import { disposeCharts, makeChart } from "../charts.js";

const RADAR_PALETTE = ["#0F766E", "#D97706", "#2563EB", "#E11D48"];

function fmtTwd(num) {
  const n = Number(num || 0);
  if (n >= 1e8) return `NT$ ${(n / 1e8).toFixed(2)} 億`;
  if (n >= 1e4) return `NT$ ${(n / 1e4).toFixed(1)} 萬`;
  return `NT$ ${n.toLocaleString()}`;
}

function logInverseScore(val, minPos, maxPos) {
  if (val == null || val <= 0) return 0;
  if (maxPos <= minPos) return 100;
  const ratio = (Math.log10(val) - Math.log10(minPos)) / (Math.log10(maxPos) - Math.log10(minPos));
  return Math.round(Math.max(15, Math.min(100, 100 - ratio * 85)));
}

function renderRe100Rows(items) {
  return items
    .map(
      (r) => `
      <tr>
        <td class="font-semibold">${esc(r.company_name)}</td>
        <td><span class="badge badge-neutral">${esc(r.sector)}</span></td>
        <td class="mono num-col">${Number(r.taxable_tonnes || 0).toLocaleString()}</td>
        <td class="mono num-col font-semibold">${fmtTwd(r.fee_twd)}</td>
        <td class="mono num-col text-teal-700">${fmtTwd(r.savings_vs_general_twd)}</td>
        <td class="mono num-col">${esc(r.renewable_energy_ratio)}</td>
        <td>${r.re100_pass ? `<span class="badge badge-ok">達標</span>` : `<span class="badge badge-danger">缺口 ${r.re_gap_pct}%</span>`}</td>
      </tr>
    `
    )
    .join("");
}

function riskBadge(level) {
  if (level === "HIGH") return `<span class="badge badge-danger">高風險紅旗</span>`;
  if (level === "MEDIUM") return `<span class="badge badge-warn">中風險警示</span>`;
  return `<span class="badge badge-ok">綠燈合規</span>`;
}

export async function renderSandboxView() {
  const root = document.getElementById("view-root");
  root.innerHTML = `<div class="clean-card p-8 text-sm text-slate-500">載入碳費試算資料中...</div>`;

  const { rate, plan, minRe } = STATE.sandboxState;
  const [feeData, gwData] = await Promise.all([
    api(`/api/sandbox/carbon-fee?rate=${encodeURIComponent(rate)}&plan=${encodeURIComponent(plan)}&min_re=${encodeURIComponent(minRe)}`),
    api("/api/audit/greenwashing"),
  ]);

  const items = feeData.items || [];
  if (!STATE.sandboxState.radarCompanies.length && items.length >= 3) {
    STATE.sandboxState.radarCompanies = items.slice(0, 3).map((x) => x.company_name);
  }
  const gwItems = gwData.items || [];
  const gwSummary = gwData.summary || { high_risk: 0, medium_risk: 0, low_risk: 0 };

  root.innerHTML = `
    <div class="clean-card p-5 mb-5 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-xl font-bold text-slate-900">台灣碳費試算與風險檢核</h1>
        <p class="text-xs text-slate-500 mt-1">試算碳費費率衝擊與供應鏈綠電達標狀況</p>
      </div>
      <span id="sb-plan-badge" class="badge badge-ok">${esc(feeData.plan_label)}</span>
    </div>

    <div class="clean-card p-5 mb-5 grid grid-cols-1 lg:grid-cols-3 gap-5">
      <div>
        <div class="flex justify-between text-xs font-semibold text-slate-700 mb-1.5">
          <span>假設碳費費率</span>
          <span id="sb-rate-label" class="mono text-teal-700">NT$ ${rate} / 公噸</span>
        </div>
        <input id="sb-rate" type="range" min="50" max="1500" step="50" value="${rate}" class="w-full accent-teal-700" />
        <div class="flex gap-2 mt-2 flex-wrap">
          <button class="btn-secondary text-xs py-1 px-2.5 sb-plan-btn" data-plan="general" data-rate="300">一般 NT$300</button>
          <button class="btn-secondary text-xs py-1 px-2.5 sb-plan-btn" data-plan="preferential_b" data-rate="100">優惠B NT$100</button>
          <button class="btn-secondary text-xs py-1 px-2.5 sb-plan-btn" data-plan="preferential_a" data-rate="50">優惠A NT$50</button>
        </div>
      </div>

      <div>
        <div class="flex justify-between text-xs font-semibold text-slate-700 mb-1.5">
          <span>國際大廠 RE100 供應鏈要求門檻</span>
          <span id="sb-re-label" class="mono text-amber-700">${minRe}% 綠電</span>
        </div>
        <input id="sb-re" type="range" min="0" max="50" step="5" value="${minRe}" class="w-full accent-teal-700" />
        <div class="text-xs text-slate-500 mt-2">
          低於門檻的企業將標記為未達標
        </div>
      </div>

      <div class="grid grid-cols-2 gap-3">
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">產業總預估年碳費</div>
          <div id="sb-kpi-total-fee" class="text-base sm:text-lg font-bold text-slate-900 mono mt-1 whitespace-nowrap">${fmtTwd(feeData.total_fee_twd)}</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">優惠方案省下金額</div>
          <div id="sb-kpi-savings" class="text-base sm:text-lg font-bold text-teal-700 mono mt-1 whitespace-nowrap">${fmtTwd(feeData.total_savings_twd)}</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">RE100 未達標廠家</div>
          <div id="sb-kpi-re100" class="text-base sm:text-lg font-bold text-amber-700 mono mt-1">${feeData.re100_at_risk_count} / ${feeData.companies_count} 家</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">漂綠高風險紅旗</div>
          <div class="text-base sm:text-lg font-bold text-rose-700 mono mt-1">${gwSummary.high_risk} 家</div>
        </div>
      </div>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 mb-5">
      <div class="lg:col-span-7 clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900">年度碳費衝擊排行（前 15 家）</h3>
        <p class="text-xs text-slate-500 mb-3">單位：新台幣元（已扣除 2.5 萬噸免徵額）</p>
        <div id="chart-carbon-fee" class="chart-box-tall"></div>
      </div>
      <div class="lg:col-span-5 clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900">多企業 5 維度永續雷達對標</h3>
        <p class="text-xs text-slate-500 mb-2">勾選 2~4 家進行對標</p>
        <div class="flex flex-wrap gap-2 mb-3">
          ${items
            .slice(0, 12)
            .map((r) => {
              const checked = STATE.sandboxState.radarCompanies.includes(r.company_name);
              return `<button class="chip-pill text-xs ${checked ? "selected" : ""} radar-pick-btn" data-name="${esc(r.company_name)}">${esc(r.company_name.split(" ")[0])}</button>`;
            })
            .join("")}
        </div>
        <div id="chart-radar" class="chart-box"></div>
      </div>
    </div>

    <div class="clean-card overflow-hidden mb-5">
      <div class="px-5 py-3.5 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1.5">
        <h3 class="text-sm font-bold text-slate-900">異常與漂綠風險檢核</h3>
        <span class="text-xs text-slate-500 mono whitespace-nowrap">高風險 ${gwSummary.high_risk} · 中風險 ${gwSummary.medium_risk} · 綠燈 ${gwSummary.low_risk}</span>
      </div>
      <div class="overflow-x-auto">
        <table class="data-table">
          <thead>
            <tr><th>企業</th><th>次產業</th><th class="num-col">綠電比例</th><th class="num-col">水回收率</th><th>風險等級</th><th>偵測異常明細</th></tr>
          </thead>
          <tbody>
            ${gwItems
              .map(
                (g) => `
              <tr>
                <td class="font-semibold">${esc(g.company_name)}</td>
                <td><span class="badge badge-neutral">${esc(g.sector)}</span></td>
                <td class="mono num-col">${g.renewable_pct != null ? `${g.renewable_pct.toFixed(1)}%` : "—"}</td>
                <td class="mono num-col">${g.water_pct != null ? `${g.water_pct.toFixed(1)}%` : "—"}</td>
                <td>${riskBadge(g.risk_level)}</td>
                <td class="text-xs text-slate-600">
                  ${
                    g.yoy_summary
                      ? `<div class="mb-1"><span class="badge ${g.yoy_summary.yoy_change_pct > 0 ? "badge-warn" : "badge-ok"}">${g.yoy_summary.prior_year}→${g.yoy_summary.current_year} YoY ${g.yoy_summary.yoy_change_pct > 0 ? "+" : ""}${g.yoy_summary.yoy_change_pct}%</span></div>`
                      : ""
                  }
                  ${g.flags.length ? g.flags.map((f) => `<div>• <b>${esc(f.title)}</b>：${esc(f.detail)}</div>`).join("") : "未發現顯著漂綠紅旗"}
                </td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>

    <div class="clean-card overflow-hidden">
      <div class="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
        <h3 class="text-sm font-bold text-slate-900">RE100 供應鏈資格與各廠預估碳費明細</h3>
        <span id="sb-re100-count" class="text-xs text-slate-500 mono">共 ${items.length} 家</span>
      </div>
      <div class="overflow-x-auto">
        <table class="data-table">
          <thead>
            <tr><th>企業</th><th>次產業</th><th class="num-col">課徵排放量(噸)</th><th class="num-col">預估年碳費</th><th class="num-col">省下金額</th><th class="num-col">再生能源</th><th>RE100 供應鏈</th></tr>
          </thead>
          <tbody id="sb-re100-tbody">
            ${renderRe100Rows(items)}
          </tbody>
        </table>
      </div>
    </div>
  `;

  disposeCharts();

  let currentItems = items;
  const isMobile = window.innerWidth < 640;
  const getFeeSeriesOption = (list) => {
    const topFee = list.filter((r) => r.fee_twd > 0).slice(0, 15).reverse();
    return {
      yAxis: {
        type: "category",
        data: topFee.map((r) => r.company_name),
        axisLabel: { interval: 0, fontSize: isMobile ? 10 : 11, color: "#334155", width: isMobile ? 95 : 140, overflow: "truncate" },
      },
      series: [{ type: "bar", data: topFee.map((r) => r.fee_twd), itemStyle: { color: "#0F766E", borderRadius: [0, 4, 4, 0] } }],
    };
  };

  const feeChart = makeChart("chart-carbon-fee", {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: isMobile ? 105 : 150, right: 28, top: 10, bottom: 30 },
    xAxis: {
      type: "value",
      splitNumber: isMobile ? 2 : 4,
      axisLabel: {
        fontSize: 10.5,
        color: "#64748B",
        hideOverlap: true,
        formatter: (v) => (v >= 1e8 ? `${(v / 1e8).toFixed(1)}億` : v >= 1e4 ? `${Math.round(v / 1e4)}萬` : v),
      },
      splitLine: { lineStyle: { color: "#F1F5F9" } },
    },
    ...getFeeSeriesOption(currentItems),
  });

  const buildRadarSeries = (list) => {
    const picked = list.filter((r) => STATE.sandboxState.radarCompanies.includes(r.company_name));
    const posEm = list.map((r) => r.emissions_tonnes).filter((v) => v != null && v > 0);
    const posEl = list.map((r) => r.electricity_mwh).filter((v) => v != null && v > 0);
    const minEm = posEm.length ? Math.min(...posEm) : 1;
    const maxEm = posEm.length ? Math.max(...posEm) : 1;
    const minEl = posEl.length ? Math.min(...posEl) : 1;
    const maxEl = posEl.length ? Math.max(...posEl) : 1;
    return picked.map((r, idx) => ({
      name: r.company_name.split(" ")[0],
      itemStyle: { color: RADAR_PALETTE[idx % RADAR_PALETTE.length] },
      lineStyle: { width: 2.2 },
      areaStyle: { opacity: 0.12 },
      rawCompany: r,
      value: [
        r.water_pct || 0,
        r.renewable_pct || 0,
        r.waste_pct || 0,
        logInverseScore(r.emissions_tonnes, minEm, maxEm),
        logInverseScore(r.electricity_mwh, minEl, maxEl),
      ],
    }));
  };

  const radarChart = makeChart("chart-radar", {
    tooltip: {
      trigger: "item",
      formatter: (p) => {
        const r = p.data?.rawCompany;
        if (!r) return "";
        return `<div class="text-xs"><b>${esc(r.company_name)}</b><br/>
          水回收：${r.water_pct != null ? `${r.water_pct}%` : "—"} ｜ 再生能源：${r.renewable_pct != null ? `${r.renewable_pct}%` : "—"}<br/>
          廢棄物：${r.waste_pct != null ? `${r.waste_pct}%` : "—"}<br/>
          碳排總量：${r.emissions_tonnes != null ? `${Number(r.emissions_tonnes).toLocaleString()} 公噸` : "—"}（評分 ${p.value[3]}）<br/>
          總用電量：${r.electricity_mwh != null ? `${Number(r.electricity_mwh).toLocaleString()} MWh` : "—"}（評分 ${p.value[4]}）</div>`;
      },
    },
    legend: { bottom: 0, textStyle: { fontSize: 11 } },
    radar: {
      indicator: [
        { name: "水回收(%)", max: 100 },
        { name: "再生能源(%)", max: 100 },
        { name: "廢棄物(%)", max: 100 },
        { name: "低碳排表現", max: 100 },
        { name: "節電表現", max: 100 },
      ],
      center: ["50%", "47%"],
      radius: "52%",
      axisName: { fontSize: 11, color: "#334155" },
    },
    series: [{ type: "radar", data: buildRadarSeries(currentItems) }],
  });

  function updatePlanButtons() {
    document.querySelectorAll(".sb-plan-btn").forEach((btn) => {
      btn.classList.toggle("active-pill", btn.dataset.plan === STATE.sandboxState.plan);
    });
  }

  function updateRadarOnly() {
    const selectedSet = new Set(STATE.sandboxState.radarCompanies);
    document.querySelectorAll(".radar-pick-btn").forEach((btn) => {
      btn.classList.toggle("selected", selectedSet.has(btn.dataset.name));
    });
    if (radarChart) {
      radarChart.setOption({ series: [{ type: "radar", data: buildRadarSeries(currentItems) }] });
    }
  }

  async function refreshFeeSimulation() {
    const { rate: rVal, plan: pVal, minRe: reVal } = STATE.sandboxState;
    document.getElementById("sb-rate-label").textContent = `NT$ ${rVal} / 公噸`;
    document.getElementById("sb-re-label").textContent = `${reVal}% 綠電`;
    updatePlanButtons();
    const newFeeData = await api(
      `/api/sandbox/carbon-fee?rate=${encodeURIComponent(rVal)}&plan=${encodeURIComponent(pVal)}&min_re=${encodeURIComponent(reVal)}`
    );
    currentItems = newFeeData.items || [];
    document.getElementById("sb-plan-badge").textContent = newFeeData.plan_label || "";
    document.getElementById("sb-kpi-total-fee").textContent = fmtTwd(newFeeData.total_fee_twd);
    document.getElementById("sb-kpi-savings").textContent = fmtTwd(newFeeData.total_savings_twd);
    document.getElementById("sb-kpi-re100").textContent = `${newFeeData.re100_at_risk_count} / ${newFeeData.companies_count} 家`;
    document.getElementById("sb-re100-count").textContent = `共 ${currentItems.length} 家`;
    document.getElementById("sb-re100-tbody").innerHTML = renderRe100Rows(currentItems);
    if (feeChart) feeChart.setOption(getFeeSeriesOption(currentItems));
    updateRadarOnly();
  }

  updatePlanButtons();

  const rateInput = document.getElementById("sb-rate");
  const reInput = document.getElementById("sb-re");
  rateInput.oninput = (e) => {
    STATE.sandboxState.rate = Number(e.target.value);
    STATE.sandboxState.plan = "custom";
    document.getElementById("sb-rate-label").textContent = `NT$ ${STATE.sandboxState.rate} / 公噸`;
    updatePlanButtons();
  };
  rateInput.onchange = () => refreshFeeSimulation();

  reInput.oninput = (e) => {
    STATE.sandboxState.minRe = Number(e.target.value);
    document.getElementById("sb-re-label").textContent = `${STATE.sandboxState.minRe}% 綠電`;
  };
  reInput.onchange = () => refreshFeeSimulation();

  document.querySelectorAll(".sb-plan-btn").forEach((btn) => {
    btn.onclick = () => {
      STATE.sandboxState.plan = btn.dataset.plan;
      STATE.sandboxState.rate = Number(btn.dataset.rate);
      rateInput.value = String(STATE.sandboxState.rate);
      refreshFeeSimulation();
    };
  });
  document.querySelectorAll(".radar-pick-btn").forEach((btn) => {
    btn.onclick = () => {
      const name = btn.dataset.name;
      const list = STATE.sandboxState.radarCompanies;
      if (list.includes(name)) {
        if (list.length <= 1) {
          toast("至少需保留 1 家企業進行對標", "warn");
          return;
        }
        STATE.sandboxState.radarCompanies = list.filter((x) => x !== name);
      } else if (list.length >= 4) {
        toast("最多同時對標 4 家企業，請先取消其中一家", "warn");
        return;
      } else {
        STATE.sandboxState.radarCompanies = [...list, name];
      }
      updateRadarOnly();
    };
  });
}
