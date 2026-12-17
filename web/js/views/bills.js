import { STATE, PALETTE } from "../state.js";
import { api, downloadBlob, esc, fetchImageObjectUrl, toast } from "../api.js";
import { disposeCharts, makeChart } from "../charts.js";

let billDialogUrl = "";
let billFilterOrg = "";
let billFilterStatus = "";

function hasPerm(perm) {
  return (STATE.user?.permissions || []).includes(perm);
}

function formatAuditFlags(raw) {
  const text = String(raw || "").trim();
  if (!text) return "正常";
  return text
    .replace(/DUPLICATE_INVOICE\s*[:：]\s*/g, "重複發票：")
    .replace(/USAGE_SPIKE\s*[:：]\s*/g, "用量異常：")
    .replace(/AMOUNT_MISMATCH\s*[:：]\s*/g, "金額異常：")
    .replace(/用量異常：用量高於/g, "用量異常：高於")
    .replace(/(\d+(?:\.\d+)?)x\b/g, "$1 倍");
}

function reviewStatusLabel(status) {
  if (status === "APPROVED") return "已核准";
  if (status === "REJECTED") return "已退件";
  if (status === "PENDING") return "待覆核";
  return status || "正常";
}

function billStatusLabel(status) {
  if (status === "FLAGGED") return "重複／違規攔截";
  if (status === "WARNING") return "用量異常警示";
  if (status === "APPROVED") return "主管已核准";
  if (status === "REJECTED") return "主管已退件";
  return "稽核通過";
}

function billBadge(status) {
  if (status === "FLAGGED") return `<span class="badge badge-danger">重複／違規攔截</span>`;
  if (status === "WARNING") return `<span class="badge badge-warn">用量異常警示</span>`;
  if (status === "APPROVED") return `<span class="badge badge-ok">主管已核准</span>`;
  if (status === "REJECTED") return `<span class="badge badge-danger">主管已退件</span>`;
  return `<span class="badge badge-ok">稽核通過</span>`;
}

async function openBillModal(row) {
  const dlg = document.getElementById("bill-preview-dialog");
  if (!dlg || !row) return;
  dlg.innerHTML = `
    <div class="p-4 border-b border-slate-200 flex items-center justify-between gap-4">
      <div>
        <h3 class="text-sm font-bold text-slate-900">單據憑證 #${row.bill_id} · ${esc(row.org_unit)}</h3>
        <div class="text-xs text-slate-500 mt-0.5 mono">${esc(row.billing_period)} · 發票 ${esc(row.invoice_no)} · ${esc(row.co2e_kg)} kg CO2e</div>
      </div>
      <button id="bdlg-close" class="btn-secondary text-xs py-1 px-3">關閉</button>
    </div>
    <div class="p-4 space-y-3">
      <div id="bdlg-img-box" class="text-xs text-slate-500">載入單據原圖／電子憑證中...</div>
      <div class="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded p-3 space-y-1 break-words overflow-hidden" style="overflow-wrap:anywhere;">
        <div><b>開立廠商：</b>${esc(row.vendor || "—")} ｜ <b>範疇：</b>${esc(row.scope_label)} ｜ <b>係數：</b>${row.emission_factor}</div>
        <div><b>辨識佐證：</b>${esc(row.raw_evidence || "無")}</div>
        <div><b>稽核說明：</b>${esc(formatAuditFlags(row.audit_flags))}</div>
        ${row.reviewed_by ? `<div><b>主管覆核：</b>${esc(row.reviewed_by)}（${esc(reviewStatusLabel(row.review_status))}）${row.review_note ? `— ${esc(row.review_note)}` : ""}</div>` : ""}
      </div>
    </div>
  `;
  document.getElementById("bdlg-close").onclick = () => dlg.close();
  dlg.onclick = (e) => {
    if (e.target === dlg) dlg.close();
  };
  dlg.showModal();

  const imgBox = document.getElementById("bdlg-img-box");
  try {
    if (billDialogUrl) URL.revokeObjectURL(billDialogUrl);
    billDialogUrl = await fetchImageObjectUrl(`/api/bills/${encodeURIComponent(row.bill_id)}/image`);
    imgBox.innerHTML = `<img src="${billDialogUrl}" alt="Bill voucher #${row.bill_id}" class="w-full rounded border border-slate-200" />`;
  } catch (err) {
    imgBox.textContent = err.message;
  }
}

function renderBillRowsHtml(items, canReview) {
  if (!items.length) {
    return `<tr><td colspan="11" class="text-center text-xs text-slate-500 py-6">查無符合篩選條件的單據。</td></tr>`;
  }
  return items
    .map(
      (r, idx) => `
      <tr>
        <td class="mono text-xs whitespace-nowrap">#${r.bill_id}</td>
        <td class="font-semibold whitespace-nowrap">${esc(r.org_unit)}</td>
        <td class="mono text-xs whitespace-nowrap">${esc(r.billing_period)}</td>
        <td class="whitespace-nowrap"><span class="badge badge-neutral">${esc(r.scope_label)}</span></td>
        <td class="mono text-xs whitespace-nowrap">${esc(r.invoice_no)}</td>
        <td class="mono num-col whitespace-nowrap">${Number(r.usage_amount).toLocaleString()} ${esc(r.usage_unit)}</td>
        <td class="mono num-col font-semibold text-teal-800 whitespace-nowrap">${Number(r.co2e_kg).toLocaleString()}</td>
        <td class="mono num-col whitespace-nowrap">NT$ ${Number(r.amount_twd).toLocaleString()}</td>
        <td class="whitespace-nowrap">${billBadge(r.audit_status)}</td>
        <td class="text-xs text-slate-600">
          <div>${esc(formatAuditFlags(r.audit_flags))}</div>
          ${r.reviewed_by ? `<div class="text-[11px] text-slate-500 mt-0.5">${esc(r.reviewed_by)}：${esc(r.review_note || reviewStatusLabel(r.review_status))}</div>` : ""}
        </td>
        <td>
          <div class="flex items-center gap-1.5">
            <button class="btn-secondary text-xs py-1 px-2 bill-preview-btn" data-idx="${idx}">憑證</button>
            ${
              canReview && (r.audit_status === "FLAGGED" || r.audit_status === "WARNING")
                ? `<button class="btn-secondary text-xs py-1 px-2 text-teal-800 bill-review-btn" data-id="${r.bill_id}" data-decision="APPROVED">核准</button>
                   <button class="btn-secondary text-xs py-1 px-2 text-rose-700 bill-review-btn" data-id="${r.bill_id}" data-decision="REJECTED">退件</button>`
                : ""
            }
          </div>
        </td>
      </tr>
    `
    )
    .join("");
}

export async function renderBillsView() {
  const root = document.getElementById("view-root");
  root.innerHTML = `<div class="clean-card p-8 text-sm text-slate-500">載入單據碳盤查與稽核資料中...</div>`;

  const qs = new URLSearchParams();
  if (billFilterOrg) qs.set("org_unit", billFilterOrg);
  if (billFilterStatus && billFilterStatus !== "PENDING_REVIEW") qs.set("audit_status", billFilterStatus);
  const data = await api(`/api/bills${qs.toString() ? `?${qs.toString()}` : ""}`);
  const summary = data.summary || {
    total_bills: 0,
    total_co2e_kg: 0,
    total_amount_twd: 0,
    flagged_count: 0,
    pending_review_count: 0,
    rejected_count: 0,
    by_scope: [],
    by_period: [],
    by_org: [],
  };
  let items = data.items || [];
  if (billFilterStatus === "PENDING_REVIEW") {
    items = items.filter((r) => r.audit_status === "FLAGGED" || r.audit_status === "WARNING");
  }
  const canUpload = hasPerm("ESG-02");
  const canExport = hasPerm("ESG-04");
  const canReview = hasPerm("ESG-07");
  const orgList = (summary.by_org || []).map((x) => x.org_unit);
  let fileQueue = [];

  root.innerHTML = `
    <div class="clean-card p-5 mb-5 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-xl font-bold text-slate-900">單據碳盤查與稽核</h1>
        <p class="text-xs text-slate-500 mt-1">上傳水電、油單或高鐵票根，自動換算碳排並檢查異常</p>
      </div>
      ${canExport ? `<button id="bills-export-btn" class="btn-primary text-xs">匯出 ISO 14064-1 盤查清冊 (CSV)</button>` : `<span class="badge badge-neutral">唯讀瀏覽模式</span>`}
    </div>

    <div id="bills-pending-banner" class="clean-card p-4 mb-5 border-amber-300 bg-amber-50 flex flex-wrap items-center justify-between gap-3 ${canReview && summary.pending_review_count > 0 ? "" : "hidden"}">
      <div class="text-xs text-amber-800">
        <b>待覆核異常單據提醒</b>：目前有 <b id="bills-pending-banner-count">${summary.pending_review_count}</b> 筆重複發票或用量暴衝單據待主管核准／退件。
      </div>
      <button id="filter-pending-btn" class="btn-secondary text-xs py-1 px-3">只看異常單據</button>
    </div>

    <div class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
      <div class="clean-card p-4"><div class="text-xs text-slate-500">已登錄單據</div><div id="bills-kpi-total" class="text-2xl font-bold mono mt-1">${summary.total_bills} 筆</div></div>
      <div class="clean-card p-4"><div class="text-xs text-slate-500">有效碳排放當量</div><div id="bills-kpi-co2e" class="text-2xl font-bold text-teal-700 mono mt-1">${Number(summary.total_co2e_kg).toLocaleString()} kg</div></div>
      <div class="clean-card p-4"><div class="text-xs text-slate-500">有效單據總金額</div><div id="bills-kpi-amount" class="text-2xl font-bold mono mt-1">NT$ ${Number(summary.total_amount_twd).toLocaleString()}</div></div>
      <div class="clean-card p-4"><div class="text-xs text-slate-500">待覆核／已退件</div><div id="bills-kpi-pending" class="text-2xl font-bold text-rose-700 mono mt-1">${summary.pending_review_count || 0} / ${summary.rejected_count || 0} 筆</div></div>
    </div>

    ${
      canUpload
        ? `
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 mb-5">
      <form id="bill-vision-form" class="lg:col-span-5 clean-card p-5 space-y-3">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-bold text-slate-900">上傳單據辨識</h3>
          <div class="flex items-center gap-2">
            <span class="text-[11px] text-slate-500 mono" id="queue-count-label">佇列 0 檔</span>
            <button type="button" id="queue-clear-btn" class="btn-secondary text-[11px] py-0.5 px-2 text-rose-700 hidden">清空佇列</button>
          </div>
        </div>
        <div id="bill-dropzone" class="dropzone">
          <input id="bill-file" type="file" accept=".png,.jpg,.jpeg,.webp,.pdf" multiple class="hidden" />
          <div id="bill-drop-label" class="text-xs text-slate-600">
            拖放一張或多張單據圖片／PDF 至此處，或 <span class="text-teal-700 font-semibold">點擊選擇檔案</span>
          </div>
        </div>
        <div id="bill-queue-list" class="space-y-1.5 hidden"></div>
        <div class="grid grid-cols-2 gap-2.5">
          <div>
            <label class="block text-[11px] font-medium text-slate-500 mb-1">單位名稱</label>
            <input id="bv-org" class="field-input text-xs" value="淡江資管智慧製造實驗室" placeholder="組織／實驗室單位" required />
          </div>
          <div>
            <label class="block text-[11px] font-medium text-slate-500 mb-1">排放係數年度</label>
            <select id="bv-year" class="field-input text-xs mono">
              <option value="2024">2024 係數 (0.494)</option>
              <option value="2023">2023 係數 (0.495)</option>
            </select>
          </div>
        </div>
        <button id="bv-submit-btn" type="submit" class="btn-primary w-full">開始辨識並登錄</button>
      </form>

      <form id="bill-manual-form" class="lg:col-span-7 clean-card p-5 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-bold text-slate-900">手動登錄單據</h3>
          <div class="flex flex-wrap gap-2">
            <button type="button" id="preset-normal" class="btn-secondary text-xs py-1 px-2.5">代入正常電費</button>
            <button type="button" id="preset-dup" class="btn-secondary text-xs py-1 px-2.5 text-rose-700">代入重複發票</button>
            <button type="button" id="preset-spike" class="btn-secondary text-xs py-1 px-2.5 text-amber-700">代入異常高用量</button>
          </div>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <div>
            <label class="block text-[11px] font-medium text-slate-500 mb-1">單位名稱</label>
            <input id="bm-org" class="field-input text-xs" value="淡江資管智慧製造實驗室" placeholder="單位名稱" required />
          </div>
          <div>
            <label class="block text-[11px] font-medium text-slate-500 mb-1">單據類別</label>
            <select id="bm-type" class="field-input text-xs">
              <option value="electricity">台電電費單 (Scope 2)</option>
              <option value="water">自來水費單 (Scope 3)</option>
              <option value="fuel">公務車油單 (Scope 1)</option>
              <option value="travel_hsr">高鐵差旅票根 (Scope 3)</option>
            </select>
          </div>
          <div>
            <label class="block text-[11px] font-medium text-slate-500 mb-1">計費期間</label>
            <input id="bm-period" class="field-input text-xs mono" value="2026-11" placeholder="YYYY-MM" required />
          </div>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <div>
            <label class="block text-[11px] font-medium text-slate-500 mb-1">發票／流水號</label>
            <input id="bm-inv" class="field-input text-xs mono" value="AB-84920999" placeholder="發票／流水號" required />
          </div>
          <div>
            <label class="block text-[11px] font-medium text-slate-500 mb-1">活動用量</label>
            <input id="bm-usage" type="number" step="0.1" class="field-input text-xs mono" value="2050" placeholder="用量 (度/L/km)" required />
          </div>
          <div>
            <label class="block text-[11px] font-medium text-slate-500 mb-1">報銷金額 (NTD)</label>
            <input id="bm-twd" type="number" class="field-input text-xs mono" value="7680" placeholder="金額 (NTD)" required />
          </div>
        </div>
        <button id="bm-submit-btn" type="submit" class="btn-secondary w-full">計算碳排並執行報銷稽核</button>
      </form>
    </div>`
        : ""
    }

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 mb-5">
      <div class="lg:col-span-4 clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900 mb-2">排放範疇佔比 (Scope 1/2/3)</h3>
        <div id="chart-bill-scope" class="h-[240px]"></div>
      </div>
      <div class="lg:col-span-4 clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900 mb-2">各計費期間碳排趨勢 (kg CO2e)</h3>
        <div id="chart-bill-period" class="h-[240px]"></div>
      </div>
      <div class="lg:col-span-4 clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900 mb-2">各單位／實驗室碳排排行 (點擊篩選)</h3>
        <div id="chart-bill-org" class="h-[240px]"></div>
      </div>
    </div>

    <div class="clean-card overflow-hidden">
      <div class="px-5 py-3.5 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="text-sm font-bold text-slate-900">單據碳盤查與報銷稽核明細表</h3>
          <span id="bills-count-label" class="text-xs text-slate-500 mono">共 ${items.length} 筆</span>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <select id="bill-filter-org" class="field-input text-xs py-1 px-2.5" style="width:auto">
            <option value="">全部單位</option>
            ${orgList.map((o) => `<option value="${esc(o)}" ${billFilterOrg === o ? "selected" : ""}>${esc(o)}</option>`).join("")}
          </select>
          <select id="bill-filter-status" class="field-input text-xs py-1 px-2.5" style="width:auto">
            <option value="">全部稽核狀態</option>
            <option value="PENDING_REVIEW" ${billFilterStatus === "PENDING_REVIEW" ? "selected" : ""}>全部待覆核異常</option>
            <option value="FLAGGED" ${billFilterStatus === "FLAGGED" ? "selected" : ""}>重複／違規攔截</option>
            <option value="WARNING" ${billFilterStatus === "WARNING" ? "selected" : ""}>用量異常警示</option>
            <option value="OK" ${billFilterStatus === "OK" ? "selected" : ""}>稽核通過</option>
            <option value="APPROVED" ${billFilterStatus === "APPROVED" ? "selected" : ""}>主管已核准</option>
            <option value="REJECTED" ${billFilterStatus === "REJECTED" ? "selected" : ""}>主管已退件</option>
          </select>
          <button id="bill-filter-reset" type="button" class="btn-secondary text-xs py-1 px-2.5 ${billFilterOrg || billFilterStatus ? "" : "hidden"}">重置篩選</button>
        </div>
      </div>
      <div class="overflow-x-auto">
        <table class="data-table">
          <thead>
            <tr><th>ID</th><th>單位</th><th>期間</th><th>類別</th><th>發票號</th><th class="num-col">用量</th><th class="num-col">碳排(kg)</th><th class="num-col">金額</th><th>稽核結果</th><th>異常／覆核說明</th><th>操作</th></tr>
          </thead>
          <tbody id="bills-tbody">
            ${renderBillRowsHtml(items, canReview)}
          </tbody>
        </table>
      </div>
    </div>
    <dialog id="bill-preview-dialog" class="esg-dialog"></dialog>
  `;

  disposeCharts();
  let currentItems = items;
  const scopeChart = makeChart("chart-bill-scope", {
    tooltip: { trigger: "item", formatter: "{b}: {c} kg ({d}%)" },
    color: PALETTE,
    series: [
      {
        type: "pie",
        radius: ["42%", "70%"],
        data: (summary.by_scope || []).map((x) => ({ name: x.scope, value: x.co2e_kg })),
      },
    ],
  });
  const periodChart = makeChart("chart-bill-period", {
    tooltip: { trigger: "axis" },
    grid: { left: 56, right: 16, top: 20, bottom: 30 },
    xAxis: { type: "category", data: (summary.by_period || []).map((x) => x.period) },
    yAxis: { type: "value", splitLine: { lineStyle: { color: "#F1F5F9" } } },
    series: [{ type: "bar", data: (summary.by_period || []).map((x) => x.co2e_kg), itemStyle: { color: "#0F766E", borderRadius: [4, 4, 0, 0] } }],
  });
  const orgRows = [...(summary.by_org || [])].slice(0, 8).reverse();
  const orgChart = makeChart("chart-bill-org", {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: 130, right: 20, top: 10, bottom: 26 },
    xAxis: {
      type: "value",
      splitNumber: 3,
      axisLabel: {
        fontSize: 11,
        color: "#64748B",
        formatter: (v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : v),
      },
      splitLine: { lineStyle: { color: "#F1F5F9" } },
    },
    yAxis: { type: "category", data: orgRows.map((x) => x.org_unit), axisLabel: { fontSize: 11, color: "#334155" } },
    series: [{ type: "bar", data: orgRows.map((x) => x.co2e_kg), itemStyle: { color: "#334155", borderRadius: [0, 4, 4, 0] } }],
  });

  function bindBillRowActions() {
    document.querySelectorAll(".bill-preview-btn").forEach((btn) => {
      btn.onclick = () => openBillModal(currentItems[Number(btn.dataset.idx)]);
    });
    document.querySelectorAll(".bill-review-btn").forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        const decision = btn.dataset.decision;
        try {
          await api("/api/bills/review", {
            method: "POST",
            body: {
              bill_id: Number(btn.dataset.id),
              decision,
              note: decision === "APPROVED" ? "主管覆核確認無誤" : "主管退件攔截報銷",
            },
          });
          toast(`單據 #${btn.dataset.id} 已${decision === "APPROVED" ? "核准" : "退件"}`);
          await refreshBillsInPlace();
        } catch (err) {
          toast(err.message, "error");
          btn.disabled = false;
        }
      };
    });
  }

  let filterReqSeq = 0;

  async function refreshBillsInPlace() {
    const seq = ++filterReqSeq;
    const q = new URLSearchParams();
    if (billFilterOrg) q.set("org_unit", billFilterOrg);
    if (billFilterStatus && billFilterStatus !== "PENDING_REVIEW") q.set("audit_status", billFilterStatus);
    const next = await api(`/api/bills${q.toString() ? `?${q.toString()}` : ""}`, { cache: "no-store" });
    if (seq !== filterReqSeq) return;
    const s = next.summary || summary;
    let nextItems = next.items || [];
    if (billFilterStatus === "PENDING_REVIEW") {
      nextItems = nextItems.filter((r) => r.audit_status === "FLAGGED" || r.audit_status === "WARNING");
    }
    currentItems = nextItems;

    const orgSel = document.getElementById("bill-filter-org");
    const statusSel = document.getElementById("bill-filter-status");
    const resetBtn = document.getElementById("bill-filter-reset");
    if (orgSel) {
      const nextOrgs = (s.by_org || []).map((x) => x.org_unit);
      orgSel.innerHTML = `<option value="">全部單位</option>` +
        nextOrgs.map((o) => `<option value="${esc(o)}">${esc(o)}</option>`).join("");
      orgSel.value = billFilterOrg;
    }
    if (statusSel) statusSel.value = billFilterStatus;
    if (resetBtn) resetBtn.classList.toggle("hidden", !(billFilterOrg || billFilterStatus));

    const banner = document.getElementById("bills-pending-banner");
    const bannerCount = document.getElementById("bills-pending-banner-count");
    if (banner) banner.classList.toggle("hidden", !(canReview && (s.pending_review_count || 0) > 0));
    if (bannerCount) bannerCount.textContent = String(s.pending_review_count || 0);

    document.getElementById("bills-kpi-total").textContent = `${s.total_bills} 筆`;
    document.getElementById("bills-kpi-co2e").textContent = `${Number(s.total_co2e_kg).toLocaleString()} kg`;
    document.getElementById("bills-kpi-amount").textContent = `NT$ ${Number(s.total_amount_twd).toLocaleString()}`;
    document.getElementById("bills-kpi-pending").textContent = `${s.pending_review_count || 0} / ${s.rejected_count || 0} 筆`;
    document.getElementById("bills-count-label").textContent = `共 ${currentItems.length} 筆`;
    document.getElementById("bills-tbody").innerHTML = renderBillRowsHtml(currentItems, canReview);
    bindBillRowActions();

    if (scopeChart) {
      scopeChart.setOption({ series: [{ data: (s.by_scope || []).map((x) => ({ name: x.scope, value: x.co2e_kg })) }] });
    }
    if (periodChart) {
      periodChart.setOption({
        xAxis: { data: (s.by_period || []).map((x) => x.period) },
        series: [{ data: (s.by_period || []).map((x) => x.co2e_kg) }],
      });
    }
    if (orgChart) {
      const nextOrgRows = [...(s.by_org || [])].slice(0, 8).reverse();
      orgChart.setOption({
        yAxis: { data: nextOrgRows.map((x) => x.org_unit) },
        series: [{ data: nextOrgRows.map((x) => x.co2e_kg) }],
      });
    }
  }

  orgChart.on("click", (params) => {
    if (params?.name) {
      billFilterOrg = billFilterOrg === params.name ? "" : params.name;
      refreshBillsInPlace();
    }
  });

  document.getElementById("bill-filter-org").onchange = (e) => {
    billFilterOrg = (e.target.value || "").trim();
    refreshBillsInPlace();
  };
  document.getElementById("bill-filter-status").onchange = (e) => {
    billFilterStatus = (e.target.value || "").trim();
    refreshBillsInPlace();
  };
  const resetFilterBtn = document.getElementById("bill-filter-reset");
  if (resetFilterBtn) {
    resetFilterBtn.onclick = () => {
      billFilterOrg = "";
      billFilterStatus = "";
      refreshBillsInPlace();
    };
  }
  const pendingBtn = document.getElementById("filter-pending-btn");
  if (pendingBtn) {
    pendingBtn.onclick = () => {
      billFilterStatus = "PENDING_REVIEW";
      refreshBillsInPlace();
    };
  }

  bindBillRowActions();

  const exportBtn = document.getElementById("bills-export-btn");
  if (exportBtn) {
    exportBtn.onclick = async () => {
      try {
        await downloadBlob("/api/bills/export", "iso14064_bills.csv");
        toast("已匯出 ISO 14064-1 盤查清冊 CSV");
      } catch (err) {
        toast(err.message, "error");
      }
    };
  }

  if (!canUpload) return;

  const dropzone = document.getElementById("bill-dropzone");
  const fileInput = document.getElementById("bill-file");
  const queueBox = document.getElementById("bill-queue-list");
  const queueLabel = document.getElementById("queue-count-label");
  const clearBtn = document.getElementById("queue-clear-btn");

  const renderQueue = () => {
    const isRunning = fileQueue.some((entry) => entry.state === "RUN");
    queueLabel.textContent = `佇列 ${fileQueue.length} 檔`;
    clearBtn.classList.toggle("hidden", !fileQueue.length);
    clearBtn.disabled = isRunning;
    if (!fileQueue.length) {
      queueBox.classList.add("hidden");
      queueBox.innerHTML = "";
      return;
    }
    queueBox.classList.remove("hidden");
    queueBox.innerHTML = fileQueue
      .map(
        (entry, i) => `
      <div class="queue-item">
        <span class="text-xs text-slate-800 truncate">${esc(entry.file.name)}</span>
        <div class="flex items-center gap-2 shrink-0">
          <span class="badge ${entry.state === "DONE" ? "badge-ok" : entry.state === "ERROR" ? "badge-danger" : "badge-neutral"}">${esc(entry.label)}</span>
          <button type="button" class="btn-secondary text-xs py-0.5 px-2 text-rose-700 queue-rm-btn" data-idx="${i}" ${isRunning ? "disabled" : ""}>刪除</button>
        </div>
      </div>
    `
      )
      .join("");
    queueBox.querySelectorAll(".queue-rm-btn").forEach((b) => {
      b.onclick = () => {
        if (fileQueue.some((entry) => entry.state === "RUN")) return;
        fileQueue.splice(Number(b.dataset.idx), 1);
        renderQueue();
      };
    });
  };

  clearBtn.onclick = () => {
    if (fileQueue.some((entry) => entry.state === "RUN")) return;
    fileQueue = [];
    renderQueue();
  };

  const addFiles = (files) => {
    for (const f of Array.from(files || [])) {
      fileQueue.push({ file: f, state: "WAIT", label: "等待中" });
    }
    renderQueue();
  };

  dropzone.onclick = () => fileInput.click();
  fileInput.onchange = () => {
    if (fileInput.files.length) addFiles(fileInput.files);
    fileInput.value = "";
  };
  dropzone.ondragover = (e) => { e.preventDefault(); dropzone.classList.add("dragover"); };
  dropzone.ondragleave = () => dropzone.classList.remove("dragover");
  dropzone.ondrop = (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer?.files?.length) addFiles(e.dataTransfer.files);
  };

  document.getElementById("bill-vision-form").onsubmit = async (e) => {
    e.preventDefault();
    if (!fileQueue.length) {
      toast("請先選擇至少一張單據圖片或 PDF", "warn");
      return;
    }
    const btn = document.getElementById("bv-submit-btn");
    btn.disabled = true;
    const orgUnit = document.getElementById("bv-org").value.trim();
    const factorYear = document.getElementById("bv-year").value;
    let okCount = 0;

    for (const entry of fileQueue) {
      if (entry.state === "DONE") continue;
      entry.state = "RUN";
      entry.label = "辨識中...";
      renderQueue();
      try {
        const qs = new URLSearchParams({ org_unit: orgUnit, factor_year: factorYear, filename: entry.file.name });
        const headers = { "Content-Type": entry.file.type || "image/png" };
        if (STATE.apiKeySession) headers["X-Gemini-Api-Key"] = STATE.apiKeySession;
        if (STATE.modelSession) headers["X-Gemini-Model"] = STATE.modelSession;
        const res = await api(`/api/bills/ingest?${qs.toString()}`, { method: "POST", headers, body: entry.file });
        if (res.quota) {
          STATE.meta.quota = res.quota;
          window.dispatchEvent(new CustomEvent("esg:quota-updated"));
        }
        entry.state = "DONE";
        entry.label = `入庫 #${res.bill_id}`;
        okCount += 1;
      } catch (err) {
        entry.state = "ERROR";
        entry.label = err.message.slice(0, 22);
      }
      renderQueue();
    }
    toast(`批次處理完成：成功入庫 ${okCount} 筆單據`, okCount > 0 ? "ok" : "warn");
    btn.disabled = false;
    if (okCount > 0) {
      await refreshBillsInPlace();
    }
  };

  document.getElementById("preset-normal").onclick = () => {
    document.getElementById("bm-org").value = "淡江資管智慧製造實驗室";
    document.getElementById("bm-type").value = "electricity";
    document.getElementById("bm-inv").value = `AB-${Math.floor(10000000 + Math.random() * 89999999)}`;
    document.getElementById("bm-usage").value = "1980";
    document.getElementById("bm-twd").value = "7420";
  };
  document.getElementById("preset-dup").onclick = () => {
    document.getElementById("bm-org").value = "淡江資管智慧製造實驗室";
    document.getElementById("bm-type").value = "electricity";
    document.getElementById("bm-inv").value = "AB-84920134";
    document.getElementById("bm-usage").value = "2080";
    document.getElementById("bm-twd").value = "7800";
  };
  document.getElementById("preset-spike").onclick = () => {
    document.getElementById("bm-org").value = "淡江資管智慧製造實驗室";
    document.getElementById("bm-type").value = "electricity";
    document.getElementById("bm-inv").value = `SP-${Math.floor(10000000 + Math.random() * 89999999)}`;
    document.getElementById("bm-usage").value = "9800";
    document.getElementById("bm-twd").value = "37240";
  };

  document.getElementById("bill-manual-form").onsubmit = async (e) => {
    e.preventDefault();
    const btn = document.getElementById("bm-submit-btn");
    btn.disabled = true;
    try {
      const res = await api("/api/bills/ingest", {
        method: "POST",
        body: {
          org_unit: document.getElementById("bm-org").value.trim(),
          bill_type: document.getElementById("bm-type").value,
          billing_period: document.getElementById("bm-period").value.trim(),
          invoice_no: document.getElementById("bm-inv").value.trim(),
          usage_amount: Number(document.getElementById("bm-usage").value),
          amount_twd: Number(document.getElementById("bm-twd").value),
        },
      });
      toast(`已入庫 #${res.bill_id}（${res.co2e_kg} kg CO2e · ${billStatusLabel(res.audit_status)}）`, res.audit_status === "OK" ? "ok" : "warn");
      await refreshBillsInPlace();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  };
}
