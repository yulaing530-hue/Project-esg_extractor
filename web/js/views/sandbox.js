import { STATE, PALETTE } from "../state.js";
import { api, esc } from "../api.js";
import { disposeCharts, makeChart } from "../charts.js";

function fmtTwd(num) {
  const n = Number(num || 0);
  if (n >= 1e8) return `NT$ ${(n / 1e8).toFixed(2)} 億`;
  if (n >= 1e4) return `NT$ ${(n / 1e4).toFixed(1)} 萬`;
  return `NT$ ${n.toLocaleString()}`;
}

function riskBadge(level) {
  if (level === "HIGH") return `<span class="badge badge-danger">高風險紅旗</span>`;
  if (level === "MEDIUM") return `<span class="badge badge-warn">中風險警示</span>`;
  return `<span class="badge badge-ok">綠燈合規</span>`;
}

export async function renderSandboxView() {
  const root = document.getElementById("view-root");
  root.innerHTML = `<div class="clean-card p-8 text-sm text-slate-500">載入 2026 碳費沙盤與漂綠稽核引擎中...</div>`;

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
        <h1 class="text-xl font-bold text-slate-900">2026 台灣碳費衝擊沙盤與漂綠稽核台</h1>
        <p class="text-xs text-slate-500 mt-1">模擬環境部 2.5 萬噸起徵門檻、RE100 供應鏈淘汰風險與跨廠漂綠紅旗偵測</p>
      </div>
      <span class="badge badge-ok">${esc(feeData.plan_label)}</span>
    </div>

    <div class="clean-card p-5 mb-5 grid grid-cols-1 lg:grid-cols-3 gap-5">
      <div>
        <div class="flex justify-between text-xs font-semibold text-slate-700 mb-1.5">
          <span>假設碳費費率</span>
          <span class="mono text-teal-700">NT$ ${rate} / 公噸</span>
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
          <span class="mono text-amber-700">${minRe}% 綠電</span>
        </div>
        <input id="sb-re" type="range" min="0" max="50" step="5" value="${minRe}" class="w-full accent-teal-700" />
        <div class="text-xs text-slate-500 mt-2">
          低於門檻廠家將標記為「供應鏈淘汰高風險」。
        </div>
      </div>

      <div class="grid grid-cols-2 gap-3">
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">產業總預估年碳費</div>
          <div class="text-lg font-bold text-slate-900 mono mt-1 whitespace-nowrap">${fmtTwd(feeData.total_fee_twd)}</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">優惠方案省下金額</div>
          <div class="text-lg font-bold text-teal-700 mono mt-1">${fmtTwd(feeData.total_savings_twd)}</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">RE100 未達標廠家</div>
          <div class="text-lg font-bold text-amber-700 mono mt-1">${feeData.re100_at_risk_count} / ${feeData.companies_count} 家</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">漂綠高風險紅旗</div>
          <div class="text-lg font-bold text-rose-700 mono mt-1">${gwSummary.high_risk} 家</div>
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
        <div class="flex flex-wrap gap-2 mb-3 max-h-[84px] overflow-y-auto">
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
      <div class="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
        <h3 class="text-sm font-bold text-slate-900">漂綠偵測與跨年度基準年稽核報告（Greenwashing Auditor）</h3>
        <span class="text-xs text-slate-500 mono">高風險 ${gwSummary.high_risk} · 中風險 ${gwSummary.medium_risk} · 綠燈 ${gwSummary.low_risk}</span>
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
        <span class="text-xs text-slate-500 mono">共 ${items.length} 家</span>
      </div>
      <div class="overflow-x-auto">
        <table class="data-table">
          <thead>
            <tr><th>企業</th><th>次產業</th><th class="num-col">課徵排放量(噸)</th><th class="num-col">預估年碳費</th><th class="num-col">省下金額</th><th class="num-col">再生能源</th><th>RE100 供應鏈</th></tr>
          </thead>
          <tbody>
            ${items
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
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  disposeCharts();

  const topFee = items.filter((r) => r.fee_twd > 0).slice(0, 15).reverse();
  makeChart("chart-carbon-fee", {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: 150, right: 24, top: 10, bottom: 30 },
    xAxis: {
      type: "value",
      splitNumber: 4,
      axisLabel: {
        fontSize: 11,
        color: "#64748B",
        formatter: (v) => (v >= 1e8 ? `${(v / 1e8).toFixed(1)}億` : v >= 1e4 ? `${Math.round(v / 1e4)}萬` : v),
      },
      splitLine: { lineStyle: { color: "#F1F5F9" } },
    },
    yAxis: {
      type: "category",
      data: topFee.map((r) => r.company_name),
      axisLabel: { interval: 0, fontSize: 11, color: "#334155" },
    },
    series: [{ type: "bar", data: topFee.map((r) => r.fee_twd), itemStyle: { color: "#0F766E", borderRadius: [0, 4, 4, 0] } }],
  });

  const picked = items.filter((r) => STATE.sandboxState.radarCompanies.includes(r.company_name));
  const maxEm = Math.max(1, ...items.map((r) => r.emissions_tonnes || 0));
  const maxEl = Math.max(1, ...items.map((r) => r.electricity_mwh || 0));
  makeChart("chart-radar", {
    tooltip: {},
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
    series: [
      {
        type: "radar",
        data: picked.map((r, idx) => ({
          name: r.company_name.split(" ")[0],
          itemStyle: { color: PALETTE[idx % PALETTE.length] },
          value: [
            r.water_pct || 0,
            r.renewable_pct || 0,
            r.waste_pct || 0,
            r.emissions_tonnes != null ? Math.round((1 - r.emissions_tonnes / maxEm) * 100) : 0,
            r.electricity_mwh != null ? Math.round((1 - r.electricity_mwh / maxEl) * 100) : 0,
          ],
        })),
      },
    ],
  });

  document.getElementById("sb-rate").onchange = (e) => {
    STATE.sandboxState.rate = Number(e.target.value);
    STATE.sandboxState.plan = "custom";
    renderSandboxView();
  };
  document.getElementById("sb-re").onchange = (e) => {
    STATE.sandboxState.minRe = Number(e.target.value);
    renderSandboxView();
  };
  document.querySelectorAll(".sb-plan-btn").forEach((btn) => {
    btn.onclick = () => {
      STATE.sandboxState.plan = btn.dataset.plan;
      STATE.sandboxState.rate = Number(btn.dataset.rate);
      renderSandboxView();
    };
  });
  document.querySelectorAll(".radar-pick-btn").forEach((btn) => {
    btn.onclick = () => {
      const name = btn.dataset.name;
      const list = STATE.sandboxState.radarCompanies;
      if (list.includes(name)) {
        if (list.length > 1) STATE.sandboxState.radarCompanies = list.filter((x) => x !== name);
      } else if (list.length < 4) {
        STATE.sandboxState.radarCompanies = [...list, name];
      }
      renderSandboxView();
    };
  });
}
