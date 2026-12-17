import { STATE } from "../state.js";
import { api, esc, fetchImageObjectUrl, statusBadge } from "../api.js";

let queryDialogUrl = "";

async function openGroundModal(row) {
  const dlg = document.getElementById("query-ground-dialog");
  if (!dlg || !row) return;
  const metricNames = STATE.meta?.metric_types || {};
  dlg.innerHTML = `
    <div class="p-4 border-b border-slate-200 flex items-center justify-between gap-4">
      <div>
        <h3 class="text-sm font-bold text-slate-900">#${row.metric_id} · ${esc(row.company_name)} (${row.year})</h3>
        <div class="text-xs text-slate-500 mt-0.5">${esc(metricNames[row.metric_type] || row.metric_type)}：<b class="mono text-teal-800">${esc(row.value)}</b>（p.${row.page_num || "—"}）</div>
      </div>
      <button id="qdlg-close" class="btn-secondary text-xs py-1 px-3">關閉</button>
    </div>
    <div class="p-4 space-y-3">
      <div class="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded p-3">
        <b>原文佐證：</b>${esc(row.evidence || "無")}
      </div>
      <div id="qdlg-img-box" class="text-xs text-slate-500">載入原頁螢光亮框中...</div>
    </div>
  `;
  document.getElementById("qdlg-close").onclick = () => dlg.close();
  dlg.onclick = (e) => {
    if (e.target === dlg) dlg.close();
  };
  dlg.showModal();

  const imgBox = document.getElementById("qdlg-img-box");
  const hasPdf = Boolean(row.file_path && row.source_type !== "SEED" && row.source_type !== "WEB_TEXT");
  if (!hasPdf) {
    imgBox.textContent = "此筆為公開永續報告書彙整數據（未附 PDF 原檔），上方已顯示完整來源摘要";
    return;
  }
  try {
    if (queryDialogUrl) URL.revokeObjectURL(queryDialogUrl);
    queryDialogUrl = await fetchImageObjectUrl(`/api/indicators/${encodeURIComponent(row.metric_id)}/page-image`);
    imgBox.innerHTML = `<img src="${queryDialogUrl}" alt="PDF grounding" class="w-full rounded border border-slate-200" />`;
  } catch (err) {
    imgBox.textContent = err.message;
  }
}

export async function renderQueryView() {
  const root = document.getElementById("view-root");
  const compRes = await api("/api/companies");
  const companies = compRes.companies || [];

  const preCompany = STATE.queryFilter?.company && companies.includes(STATE.queryFilter.company) ? STATE.queryFilter.company : "";

  root.innerHTML = `
    <div class="clean-card p-5 mb-5 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-xl font-bold text-slate-900">ESG 指標查詢</h1>
        <p class="text-xs text-slate-500 mt-1">篩選各企業年度指標與原文來源</p>
      </div>
      <button id="q-bar-reset" type="button" class="btn-secondary text-xs py-1 px-3 ${preCompany ? "" : "hidden"}">重設篩選</button>
    </div>
    <div class="clean-card p-4 mb-5 grid grid-cols-1 sm:grid-cols-4 gap-3">
      <select id="q-company" class="field-input">
        <option value="">（全部企業）</option>
        ${companies.map((c) => `<option value="${esc(c)}" ${preCompany === c ? "selected" : ""}>${esc(c)}</option>`).join("")}
      </select>
      <input id="q-year" type="number" class="field-input mono" placeholder="年度 (空白=全部)" />
      <select id="q-lang" class="field-input">
        <option value="">（全部語系）</option>
        <option value="zh-TW">繁體中文</option>
        <option value="en">English</option>
      </select>
      <select id="q-status" class="field-input">
        <option value="">（全部狀態）</option>
        <option value="VALIDATED">已驗證</option>
        <option value="MANUALLY_CORRECTED">人工補正</option>
        <option value="NEEDS_REVIEW">精確度待確認</option>
      </select>
    </div>
    <div id="q-table-wrap"></div>
    <dialog id="query-ground-dialog" class="esg-dialog"></dialog>
  `;

  const loadRows = async () => {
    const params = new URLSearchParams();
    const c = document.getElementById("q-company").value;
    const y = document.getElementById("q-year").value;
    const l = document.getElementById("q-lang").value;
    const s = document.getElementById("q-status").value;
    STATE.queryFilter = { company: c };
    const barReset = document.getElementById("q-bar-reset");
    if (barReset) barReset.classList.toggle("hidden", !(c || y || l || s));
    if (c) params.set("company", c);
    if (y) params.set("year", y);
    if (l) params.set("language", l);
    if (s) params.set("status", s);
    const data = await api(`/api/indicators?${params.toString()}`);
    const items = data.items || [];
    const metricNames = STATE.meta?.metric_types || {};
    const wrap = document.getElementById("q-table-wrap");
    if (!items.length) {
      wrap.innerHTML = `
        <div class="clean-card p-8 text-center space-y-3">
          <div class="text-sm text-slate-600">查無符合篩選條件的指標資料。</div>
          <button id="q-reset-btn" class="btn-secondary text-xs">重設所有篩選</button>
        </div>
      `;
      document.getElementById("q-reset-btn").onclick = () => {
        document.getElementById("q-company").value = "";
        document.getElementById("q-year").value = "";
        document.getElementById("q-lang").value = "";
        document.getElementById("q-status").value = "";
        loadRows();
      };
      return;
    }

    wrap.innerHTML = `
      <div class="clean-card overflow-hidden">
        <div class="px-5 py-3 border-b border-slate-200 text-xs text-slate-500 mono">共 ${items.length} 筆明細</div>
        <div class="overflow-x-auto">
          <table class="data-table">
            <thead>
              <tr><th>ID</th><th>企業</th><th>年度</th><th>指標</th><th>數值</th><th>頁碼</th><th>狀態</th><th>原文佐證</th><th>溯源</th></tr>
            </thead>
            <tbody>
              ${items
                .map(
                  (r, idx) => `
                <tr>
                  <td class="mono text-xs text-slate-500">#${r.metric_id}</td>
                  <td class="font-semibold">${esc(r.company_name)}</td>
                  <td class="mono">${esc(r.year)}</td>
                  <td>${esc(metricNames[r.metric_type] || r.metric_type)}</td>
                  <td class="mono font-medium">${esc(r.value)}</td>
                  <td class="mono text-xs">${r.page_num || "—"}</td>
                  <td>${statusBadge(r.status)}</td>
                  <td class="text-xs text-slate-600 max-w-md">${esc(r.evidence || "—")}</td>
                  <td><button class="btn-secondary text-xs py-1 px-2 q-ground-btn" data-idx="${idx}">檢視</button></td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    document.querySelectorAll(".q-ground-btn").forEach((btn) => {
      btn.onclick = () => openGroundModal(items[Number(btn.dataset.idx)]);
    });
  };

  const resetAllFilters = () => {
    document.getElementById("q-company").value = "";
    document.getElementById("q-year").value = "";
    document.getElementById("q-lang").value = "";
    document.getElementById("q-status").value = "";
    STATE.queryFilter = { company: "" };
    loadRows();
  };
  document.getElementById("q-bar-reset").onclick = resetAllFilters;

  ["q-company", "q-year", "q-lang", "q-status"].forEach((id) => {
    document.getElementById(id).onchange = loadRows;
  });
  await loadRows();
}
