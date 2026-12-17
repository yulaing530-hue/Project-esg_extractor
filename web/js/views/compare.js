import { STATE } from "../state.js";
import { api, esc } from "../api.js";
import { disposeCharts, renderCompareCharts } from "../charts.js";

function sortRows(rows, key, dir) {
  const factor = dir === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const va = a[key];
    const vb = b[key];
    if (va == null && vb == null) return 0;
    if (va == null) return 1;
    if (vb == null) return -1;
    if (typeof va === "number" && typeof vb === "number") {
      return (va - vb) * factor;
    }
    return String(va).localeCompare(String(vb), "zh-Hant") * factor;
  });
}

function openCompanyModal(row) {
  const dlg = document.getElementById("company-detail-dialog");
  if (!dlg || !row) return;
  dlg.innerHTML = `
    <div class="p-5 border-b border-slate-200 flex items-center justify-between gap-4">
      <div>
        <h3 class="text-base font-bold text-slate-900">${esc(row.company_name)}</h3>
        <div class="text-xs text-slate-500 mt-1">${esc(row.sector)} · ${esc(row.year)} 年度 (${esc(row.language)})</div>
      </div>
      <button id="dlg-close-btn" class="btn-secondary text-xs py-1 px-3">關閉</button>
    </div>
    <div class="p-5 space-y-4">
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">範疇一+二溫室氣體排放量</div>
          <div class="text-sm font-bold text-slate-900 mono mt-1">${esc(row.scope_1_2_emissions)}</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">總用電量</div>
          <div class="text-sm font-bold text-slate-900 mono mt-1">${esc(row.electricity_consumption)}</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">製程用水回收率</div>
          <div class="text-sm font-bold text-teal-800 mono mt-1">${esc(row.water_recycling_rate)}</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
          <div class="text-xs text-slate-500">再生能源使用比例</div>
          <div class="text-sm font-bold text-slate-900 mono mt-1">${esc(row.renewable_energy_ratio)}</div>
        </div>
        <div class="p-3 rounded-md border border-slate-200 bg-slate-50 sm:col-span-2">
          <div class="text-xs text-slate-500">廢棄物回收再利用率</div>
          <div class="text-sm font-bold text-slate-900 mono mt-1">${esc(row.waste_recycling_rate)}</div>
        </div>
      </div>
      <div class="flex flex-wrap justify-end gap-2 pt-3 border-t border-slate-200">
        <button id="dlg-go-query" type="button" class="btn-secondary text-xs py-1.5 px-3">查看指標原文明細</button>
        <button id="dlg-go-qa" type="button" class="btn-primary text-xs py-1.5 px-3">用 AI 追問此企業</button>
      </div>
    </div>
  `;
  document.getElementById("dlg-close-btn").onclick = () => dlg.close();
  document.getElementById("dlg-go-query").onclick = () => {
    dlg.close();
    STATE.queryFilter = { company: row.company_name || "" };
    window.location.hash = "#query";
  };
  document.getElementById("dlg-go-qa").onclick = () => {
    dlg.close();
    STATE.qaCompany = row.company_name || "";
    window.location.hash = "#qa";
  };
  dlg.onclick = (e) => {
    if (e.target === dlg) dlg.close();
  };
  dlg.showModal();
}

export async function renderCompareView(forceRefresh = false) {
  const root = document.getElementById("view-root");
  if (!STATE.comparisonRows || forceRefresh) {
    root.innerHTML = `<div class="clean-card p-8 text-sm text-slate-500">載入企業比較數據中...</div>`;
    const data = await api("/api/comparison");
    STATE.comparisonRows = data.items || [];
  }
  const allRows = STATE.comparisonRows;
  const sectors = [...new Set(allRows.map((r) => r.sector || "半導體產業"))].sort();
  if (!STATE.selectedSectors.length) STATE.selectedSectors = [...sectors];

  root.innerHTML = `
    <div class="clean-card p-5 mb-5 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-xl font-bold text-slate-900">企業 ESG 比較總覽</h1>
        <p class="text-xs text-slate-500 mt-1">點選圖表或列表可查看企業明細</p>
      </div>
      <span id="cmp-header-count" class="text-xs text-slate-500 mono"></span>
    </div>

    <div class="clean-card p-4 mb-5 space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2">
          <span class="text-xs font-semibold text-slate-600">次產業篩選</span>
          <button id="sector-all-btn" class="btn-secondary text-xs py-1 px-2.5">全選</button>
          <label class="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer ml-2">
            <input id="latest-only-chk" type="checkbox" class="accent-teal-700" ${STATE.compareState.latestOnly ? "checked" : ""} />
            僅顯示各企業最新年度
          </label>
        </div>
        <input id="compare-search" class="field-input text-xs w-full sm:w-64" placeholder="搜尋企業名稱（例如：台積電、聯電）" value="${esc(STATE.compareState.search)}" />
      </div>
      <div class="flex flex-wrap gap-2" id="sector-chips">
        ${sectors
          .map(
            (s) => `
          <button class="chip-pill ${STATE.selectedSectors.includes(s) ? "selected" : ""}" data-sector="${esc(s)}">
            ${esc(s)}
          </button>
        `
          )
          .join("")}
      </div>
    </div>

    <div class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
      <div class="clean-card p-4">
        <div class="text-xs text-slate-500 font-medium">比較企業數</div>
        <div id="cmp-kpi-count" class="text-2xl font-bold text-slate-900 mono mt-1">—</div>
      </div>
      <div class="clean-card p-4">
        <div class="text-xs text-slate-500 font-medium">平均製程水回收率</div>
        <div id="cmp-kpi-water" class="text-2xl font-bold text-teal-700 mono mt-1">—</div>
      </div>
      <div class="clean-card p-4">
        <div class="text-xs text-slate-500 font-medium">平均再生能源比例</div>
        <div id="cmp-kpi-renew" class="text-2xl font-bold text-slate-900 mono mt-1">—</div>
      </div>
      <div class="clean-card p-4">
        <div class="text-xs text-slate-500 font-medium">平均廢棄物再利用率</div>
        <div id="cmp-kpi-waste" class="text-2xl font-bold text-slate-900 mono mt-1">—</div>
      </div>
    </div>

    <div class="clean-card p-5 mb-5">
      <div class="flex flex-wrap items-center justify-between gap-3 mb-3">
        <div>
          <h3 class="text-sm font-bold text-slate-900">碳排放量與總用電量關聯分析</h3>
          <p class="text-xs text-slate-500">氣泡大小代表再生能源比例</p>
        </div>
        <button id="toggle-log-btn" class="btn-secondary text-xs py-1 px-3"></button>
      </div>
      <div id="chart-hero-scatter" class="chart-box"></div>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 mb-5">
      <div class="lg:col-span-7 clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900">範疇一+二排放量排行（前 15 家）</h3>
        <p class="text-xs text-slate-500 mb-3">單位：公噸 CO2e</p>
        <div id="chart-emissions-bar" class="chart-box-tall"></div>
      </div>
      <div class="lg:col-span-5 clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900">全廠區總用電量排行（前 15 家）</h3>
        <p class="text-xs text-slate-500 mb-3">單位：MWh（千度）</p>
        <div id="chart-electricity-bar" class="chart-box-tall"></div>
      </div>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 mb-5">
      <div class="lg:col-span-7 clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900">各次產業環境績效平均對比</h3>
        <p class="text-xs text-slate-500 mb-3">製程水回收率、再生能源比例與廢棄物再利用率 (%)</p>
        <div id="chart-sector-ratios" class="chart-box"></div>
      </div>
      <div class="lg:col-span-5 clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900">再生能源比例 vs. 廢棄物再利用率</h3>
        <p class="text-xs text-slate-500 mb-3">虛線為所選企業之雙指標平均值基準線</p>
        <div id="chart-quadrant" class="chart-box"></div>
      </div>
    </div>

    <div class="clean-card overflow-hidden">
      <div class="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
        <h3 class="text-sm font-bold text-slate-900">完整五項指標比較明細表</h3>
        <span id="cmp-table-count" class="text-xs text-slate-500 mono"></span>
      </div>
      <div id="cmp-table-wrap"></div>
    </div>
    <dialog id="company-detail-dialog" class="esg-dialog"></dialog>
  `;

  const sortArrow = (key) => {
    if (STATE.compareState.sortKey !== key) return "";
    return STATE.compareState.sortDir === "asc" ? " ↑" : " ↓";
  };

  function updateCompareContent({ rebuildCharts = true } = {}) {
    const dedupedRows = (() => {
      if (!STATE.compareState.latestOnly) return allRows;
      const map = new Map();
      for (const r of allRows) {
        const prev = map.get(r.company_name);
        if (!prev || Number(r.year) > Number(prev.year) || (Number(r.year) === Number(prev.year) && Number(r.report_id) > Number(prev.report_id))) {
          map.set(r.company_name, r);
        }
      }
      return Array.from(map.values());
    })();

    const kw = STATE.compareState.search.trim().toLowerCase();
    const filtered = dedupedRows.filter((r) => {
      if (!STATE.selectedSectors.includes(r.sector)) return false;
      if (kw && !String(r.company_name || "").toLowerCase().includes(kw)) return false;
      return true;
    });
    const rows = sortRows(filtered, STATE.compareState.sortKey, STATE.compareState.sortDir);

    const avg = (arr) => (arr.length ? (arr.reduce((a, b) => a + b, 0) / arr.length).toFixed(1) + "%" : "—");
    document.getElementById("cmp-header-count").textContent = `目前比較 ${rows.length} 家企業`;
    document.getElementById("cmp-kpi-count").textContent = `${rows.length} 家`;
    document.getElementById("cmp-kpi-water").textContent = avg(rows.map((r) => r.water_pct).filter((v) => v != null));
    document.getElementById("cmp-kpi-renew").textContent = avg(rows.map((r) => r.renewable_pct).filter((v) => v != null));
    document.getElementById("cmp-kpi-waste").textContent = avg(rows.map((r) => r.waste_pct).filter((v) => v != null));
    document.getElementById("cmp-table-count").textContent = `共 ${rows.length} 筆`;
    document.getElementById("toggle-log-btn").textContent = STATE.compareState.logScale ? "切換為線性尺度" : "切換為對數尺度 (Log)";

    document.querySelectorAll("[data-sector]").forEach((btn) => {
      btn.classList.toggle("selected", STATE.selectedSectors.includes(btn.dataset.sector));
    });

    const tableWrap = document.getElementById("cmp-table-wrap");
    if (!rows.length) {
      tableWrap.innerHTML = `<div class="p-8 text-center text-sm text-slate-500">沒有符合條件的企業資料</div>`;
    } else {
      tableWrap.innerHTML = `
        <div class="overflow-x-auto">
          <table class="data-table">
            <thead>
              <tr>
                <th class="sort-th" data-sort="company_name">企業${sortArrow("company_name")}</th>
                <th>次產業</th>
                <th class="num-col sort-th" data-sort="year">年度${sortArrow("year")}</th>
                <th>語系</th>
                <th class="num-col sort-th" data-sort="emissions_tonnes">範疇一+二排放量${sortArrow("emissions_tonnes")}</th>
                <th class="num-col sort-th" data-sort="water_pct">製程用水回收率${sortArrow("water_pct")}</th>
                <th class="num-col sort-th" data-sort="renewable_pct">再生能源比例${sortArrow("renewable_pct")}</th>
                <th class="num-col sort-th" data-sort="waste_pct">廢棄物再利用率${sortArrow("waste_pct")}</th>
                <th class="num-col sort-th" data-sort="electricity_mwh">總用電量${sortArrow("electricity_mwh")}</th>
              </tr>
            </thead>
            <tbody>
              ${rows
                .map(
                  (r, idx) => `
                <tr class="cursor-pointer compare-row" data-idx="${idx}">
                  <td class="font-semibold whitespace-nowrap">${esc(r.company_name)}</td>
                  <td class="whitespace-nowrap"><span class="badge badge-neutral">${esc(r.sector)}</span></td>
                  <td class="mono num-col whitespace-nowrap">${esc(r.year)}</td>
                  <td class="mono text-xs text-slate-500 whitespace-nowrap">${esc(r.language)}</td>
                  <td class="mono num-col whitespace-nowrap">${esc(r.scope_1_2_emissions)}</td>
                  <td class="mono num-col text-teal-800 font-medium whitespace-nowrap">${esc(r.water_recycling_rate)}</td>
                  <td class="mono num-col whitespace-nowrap">${esc(r.renewable_energy_ratio)}</td>
                  <td class="mono num-col whitespace-nowrap">${esc(r.waste_recycling_rate)}</td>
                  <td class="mono num-col whitespace-nowrap">${esc(r.electricity_consumption)}</td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;

      tableWrap.querySelectorAll("[data-sort]").forEach((th) => {
        th.onclick = () => {
          const key = th.dataset.sort;
          if (STATE.compareState.sortKey === key) {
            STATE.compareState.sortDir = STATE.compareState.sortDir === "desc" ? "asc" : "desc";
          } else {
            STATE.compareState.sortKey = key;
            STATE.compareState.sortDir = "desc";
          }
          updateCompareContent({ rebuildCharts: false });
        };
      });

      tableWrap.querySelectorAll(".compare-row").forEach((tr) => {
        tr.onclick = () => openCompanyModal(rows[Number(tr.dataset.idx)]);
      });
    }

    if (rebuildCharts) {
      disposeCharts();
      renderCompareCharts(rows, sectors, {
        logScale: STATE.compareState.logScale,
        onCompanyClick: openCompanyModal,
      });
    }
  }

  document.getElementById("sector-all-btn").onclick = () => {
    STATE.selectedSectors = [...sectors];
    updateCompareContent({ rebuildCharts: true });
  };

  document.getElementById("latest-only-chk").onchange = (e) => {
    STATE.compareState.latestOnly = e.target.checked;
    updateCompareContent({ rebuildCharts: true });
  };

  const searchInput = document.getElementById("compare-search");
  let isComposing = false;
  let searchTimer = null;
  searchInput.addEventListener("compositionstart", () => {
    isComposing = true;
  });
  searchInput.addEventListener("compositionend", () => {
    isComposing = false;
    clearTimeout(searchTimer);
    STATE.compareState.search = searchInput.value;
    updateCompareContent({ rebuildCharts: true });
  });
  searchInput.addEventListener("input", () => {
    if (isComposing) return;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      STATE.compareState.search = searchInput.value;
      updateCompareContent({ rebuildCharts: true });
    }, 120);
  });

  document.getElementById("toggle-log-btn").onclick = () => {
    STATE.compareState.logScale = !STATE.compareState.logScale;
    updateCompareContent({ rebuildCharts: true });
  };

  document.querySelectorAll("[data-sector]").forEach((btn) => {
    btn.onclick = () => {
      const s = btn.dataset.sector;
      if (STATE.selectedSectors.includes(s)) {
        if (STATE.selectedSectors.length > 1) {
          STATE.selectedSectors = STATE.selectedSectors.filter((x) => x !== s);
        }
      } else {
        STATE.selectedSectors.push(s);
      }
      updateCompareContent({ rebuildCharts: true });
    };
  });

  updateCompareContent({ rebuildCharts: true });
}
