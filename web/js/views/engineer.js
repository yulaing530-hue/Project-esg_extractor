import { STATE } from "../state.js";
import { api, esc, fetchImageObjectUrl, statusBadge, toast } from "../api.js";

let activeObjectUrl = "";

function hasPhysicalPdf(row) {
  return Boolean(row && row.file_path && row.source_type !== "SEED" && row.source_type !== "WEB_TEXT");
}

async function loadPagePreview(indicatorId, page, curRow = null) {
  const box = document.getElementById("eng-pdf-preview");
  const imgBox = document.getElementById("eng-pdf-image-wrap");
  const pageLbl = document.getElementById("eng-preview-page");
  if (!box || !imgBox) return;
  const targetPage = Math.max(1, Number(page) || 1);
  STATE.engineerData.previewPage = targetPage;
  if (pageLbl) pageLbl.textContent = String(targetPage);

  if (STATE.engineerData.previewTab === "image") {
    box.classList.add("hidden");
    imgBox.classList.remove("hidden");
    if (curRow && !hasPhysicalPdf(curRow)) {
      imgBox.innerHTML = `<div class="text-xs text-slate-500 p-4">此筆紀錄未附 PDF 原檔，請切換「純文字」檢視來源摘要</div>`;
      return;
    }
    imgBox.innerHTML = `<div class="text-xs text-slate-500 p-4">渲染第 ${targetPage} 頁螢光亮框圖片中...</div>`;
    try {
      if (activeObjectUrl) URL.revokeObjectURL(activeObjectUrl);
      activeObjectUrl = await fetchImageObjectUrl(
        `/api/indicators/${encodeURIComponent(indicatorId)}/page-image?page=${targetPage}`
      );
      imgBox.innerHTML = `<img src="${activeObjectUrl}" alt="PDF page ${targetPage}" class="w-full rounded border border-slate-200" />`;
    } catch (err) {
      imgBox.innerHTML = `<div class="text-xs text-slate-500 p-4">${esc(err.message)}，請切換上方「純文字」分頁檢視。</div>`;
    }
    return;
  }

  imgBox.classList.add("hidden");
  box.classList.remove("hidden");
  box.textContent = `載入第 ${targetPage} 頁原文中...`;
  try {
    const res = await api(`/api/engineer/page-text?indicator_id=${encodeURIComponent(indicatorId)}&page=${targetPage}`);
    box.textContent = res.text || "（此筆紀錄未附 PDF 原檔）";
  } catch (err) {
    box.textContent = `原文預覽失敗：${err.message}`;
  }
}

export async function renderEngineerView() {
  const prevY = window.scrollY;
  const root = document.getElementById("view-root");
  const data = await api(`/api/engineer/tasks?all=${STATE.engineerData.showAll}`);
  const rows = data.indicators || [];
  const metricNames = STATE.meta?.metric_types || {};
  if (!STATE.engineerData.selectedId || !rows.some((r) => r.metric_id === STATE.engineerData.selectedId)) {
    STATE.engineerData.selectedId = rows[0]?.metric_id || null;
  }
  const cur = rows.find((r) => r.metric_id === STATE.engineerData.selectedId);
  if (cur) {
    STATE.engineerData.previewPage = cur.page_num || 1;
    if (!hasPhysicalPdf(cur)) {
      STATE.engineerData.previewTab = "text";
    }
  }
  const sug = STATE.engineerData.suggestedRule;

  root.innerHTML = `
    <div class="clean-card p-5 mb-5 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-xl font-bold text-slate-900">指標人工覆核與補正</h1>
        <p class="text-xs text-slate-500 mt-1">未結案待補正任務：${data.tasks.length} 筆</p>
      </div>
      <label class="inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
        <input id="eng-show-all" type="checkbox" class="accent-teal-700" ${STATE.engineerData.showAll ? "checked" : ""} />
        顯示所有指標（含已驗證）
      </label>
    </div>

    ${
      sug
        ? `<div class="clean-card p-4 mb-5 border-teal-300 bg-teal-50 flex flex-wrap items-center justify-between gap-3">
            <div class="text-xs text-teal-900">
              <b>規則優化建議</b>：建議新增 <span class="mono font-bold">${esc(RULE_KIND_LABELS[sug.rule_kind]?.label || sug.rule_kind)}</span> 詞彙「<b>${esc(sug.pattern)}</b>」至萃取規則（${esc(sug.description)}）
            </div>
            <div class="flex items-center gap-2">
              <button id="accept-suggested-rule" class="btn-primary text-xs py-1 px-3">加入規則</button>
              <button id="dismiss-suggested-rule" class="btn-secondary text-xs py-1 px-2.5">略過</button>
            </div>
          </div>`
        : ""
    }

    ${
      !cur
        ? `<div class="clean-card p-8 text-sm text-teal-800 bg-teal-50 border-teal-200">目前沒有待補正項目。</div>`
        : `
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div class="lg:col-span-5 clean-card p-4 space-y-2 max-h-[600px] overflow-y-auto">
          <div class="text-xs font-semibold text-slate-600 mb-2">選擇要補正的指標</div>
          ${rows
            .map(
              (r) => `
            <button class="w-full text-left p-3 rounded-md border transition ${
              r.metric_id === cur.metric_id
                ? "border-teal-600 bg-teal-50/70"
                : "border-slate-200 hover:bg-slate-50"
            } eng-pick-btn" data-id="${r.metric_id}">
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-bold text-slate-900">#${r.metric_id} · ${esc(r.company_name)} (${r.year})</span>
                ${statusBadge(r.status)}
              </div>
              <div class="text-xs text-slate-600 mt-1">${esc(metricNames[r.metric_type])}：<span class="mono font-semibold">${esc(r.value)}</span></div>
            </button>
          `
            )
            .join("")}
        </div>

        <div id="eng-detail-pane" class="lg:col-span-7 space-y-5"></div>
      </div>
    `
    }
  `;

  if (sug) {
    document.getElementById("accept-suggested-rule").onclick = async () => {
      try {
        await api("/api/engineer/rules", { method: "POST", body: sug });
        STATE.engineerData.suggestedRule = null;
        toast(`已新增萃取規則「${sug.pattern}」`);
        renderEngineerView();
      } catch (err) {
        toast(err.message, "error");
      }
    };
    document.getElementById("dismiss-suggested-rule").onclick = () => {
      STATE.engineerData.suggestedRule = null;
      renderEngineerView();
    };
  }

  function renderDetailPane(item) {
    const pane = document.getElementById("eng-detail-pane");
    if (!pane || !item) return;
    STATE.engineerData.previewPage = item.page_num || 1;
    if (!hasPhysicalPdf(item)) {
      STATE.engineerData.previewTab = "text";
    }
    pane.innerHTML = `
      <form id="eng-fix-form" class="clean-card p-5 space-y-4">
        <div class="flex items-center justify-between border-b border-slate-200 pb-3">
          <div>
            <div class="text-sm font-bold text-slate-900">#${item.metric_id} · ${esc(item.company_name)} · ${esc(metricNames[item.metric_type])}</div>
            <div class="text-xs text-amber-700 mt-1">${esc(item.review_reason || "人工覆核")}</div>
          </div>
          ${statusBadge(item.status)}
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label class="block text-xs font-semibold text-slate-700 mb-1">補正後數值（含單位）</label>
            <input id="fix-value" class="field-input mono" value="${item.value === "無" ? "" : esc(item.value)}" required />
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-700 mb-1">來源頁碼</label>
            <input id="fix-page" type="number" class="field-input mono" value="${item.page_num || 1}" min="1" />
          </div>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-700 mb-1">原文佐證</label>
          <textarea id="fix-evidence" rows="3" class="field-input text-xs">${esc(item.evidence || "")}</textarea>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-700 mb-1">補正說明</label>
          <input id="fix-note" class="field-input text-xs" value="表格跨欄 / 斷字，人工確認" />
        </div>
        <button id="eng-fix-submit" type="submit" class="btn-primary">寫入補正並結案任務</button>
      </form>

      <div class="clean-card p-5 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <span class="text-sm font-bold text-slate-900">PDF 來源頁溯源</span>
            <button id="tab-preview-image" type="button" class="chip-pill text-xs ${STATE.engineerData.previewTab === "image" ? "selected" : ""}">亮框圖片</button>
            <button id="tab-preview-text" type="button" class="chip-pill text-xs ${STATE.engineerData.previewTab === "text" ? "selected" : ""}">純文字</button>
          </div>
          <div class="flex items-center gap-2">
            <button id="eng-prev-page" type="button" class="btn-secondary text-xs py-1 px-2.5">上一頁</button>
            <span class="text-xs mono text-slate-600">第 <b id="eng-preview-page">${STATE.engineerData.previewPage}</b> 頁</span>
            <button id="eng-next-page" type="button" class="btn-secondary text-xs py-1 px-2.5">下一頁</button>
          </div>
        </div>
        <div id="eng-pdf-image-wrap"></div>
        <div id="eng-pdf-preview" class="pdf-preview-box hidden">載入中...</div>
      </div>
    `;

    loadPagePreview(item.metric_id, STATE.engineerData.previewPage, item);
    document.getElementById("tab-preview-image").onclick = () => {
      STATE.engineerData.previewTab = "image";
      document.getElementById("tab-preview-image").classList.add("selected");
      document.getElementById("tab-preview-text").classList.remove("selected");
      loadPagePreview(item.metric_id, STATE.engineerData.previewPage, item);
    };
    document.getElementById("tab-preview-text").onclick = () => {
      STATE.engineerData.previewTab = "text";
      document.getElementById("tab-preview-text").classList.add("selected");
      document.getElementById("tab-preview-image").classList.remove("selected");
      loadPagePreview(item.metric_id, STATE.engineerData.previewPage, item);
    };
    document.getElementById("eng-prev-page").onclick = () => {
      loadPagePreview(item.metric_id, Math.max(1, (STATE.engineerData.previewPage || 1) - 1), item);
    };
    document.getElementById("eng-next-page").onclick = () => {
      loadPagePreview(item.metric_id, (STATE.engineerData.previewPage || 1) + 1, item);
    };
    document.getElementById("eng-fix-form").onsubmit = async (e) => {
      e.preventDefault();
      const btn = document.getElementById("eng-fix-submit");
      btn.disabled = true;
      try {
        const res = await api("/api/engineer/correct", {
          method: "POST",
          body: {
            indicator_id: item.metric_id,
            value: document.getElementById("fix-value").value.trim(),
            page_num: Number(document.getElementById("fix-page").value),
            evidence: document.getElementById("fix-evidence").value,
            note: document.getElementById("fix-note").value,
          },
        });
        STATE.comparisonRows = null;
        STATE.engineerData.suggestedRule = res.suggested_rule || null;
        toast(`#${item.metric_id} 已補正並結案任務`);
        await renderEngineerView();
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
      }
    };
  }

  document.getElementById("eng-show-all").onchange = (e) => {
    STATE.engineerData.showAll = e.target.checked;
    renderEngineerView();
  };
  document.querySelectorAll(".eng-pick-btn").forEach((btn) => {
    btn.onclick = () => {
      const nextId = Number(btn.dataset.id);
      STATE.engineerData.selectedId = nextId;
      document.querySelectorAll(".eng-pick-btn").forEach((b) => {
        const active = Number(b.dataset.id) === nextId;
        b.classList.toggle("border-teal-600", active);
        b.classList.toggle("bg-teal-50/70", active);
        b.classList.toggle("border-slate-200", !active);
        b.classList.toggle("hover:bg-slate-50", !active);
      });
      const picked = rows.find((r) => r.metric_id === nextId);
      if (picked) renderDetailPane(picked);
    };
  });

  if (cur) {
    renderDetailPane(cur);
  }
  window.scrollTo(0, prevY);
}

const RULE_KIND_LABELS = {
  STRONG_KEYWORD: { label: "強關鍵字", cls: "badge-ok" },
  KEYWORD: { label: "關鍵字", cls: "badge-neutral" },
  BLACKLIST: { label: "黑名單排除", cls: "badge-danger" },
};

export async function renderRulesView() {
  const prevY = window.scrollY;
  const root = document.getElementById("view-root");
  const data = await api("/api/engineer/rules");
  const rules = data.rules || [];
  const metricNames = STATE.meta?.metric_types || {};

  root.innerHTML = `
    <div class="clean-card p-5 mb-5">
      <h1 class="text-xl font-bold text-slate-900">萃取規則管理</h1>
      <p class="text-xs text-slate-500 mt-1">管理指標辨識關鍵字與排除詞彙</p>
    </div>

    <form id="add-rule-form" class="clean-card p-4 mb-5 grid grid-cols-1 sm:grid-cols-5 gap-3 items-end">
      <div>
        <label class="block text-xs font-semibold text-slate-700 mb-1">適用指標</label>
        <select id="rule-mt" class="field-input text-xs">
          <option value="ALL">全部指標</option>
          ${Object.entries(metricNames).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}
        </select>
      </div>
      <div>
        <label class="block text-xs font-semibold text-slate-700 mb-1">規則類型</label>
        <select id="rule-kind" class="field-input text-xs">
          <option value="STRONG_KEYWORD">強關鍵字</option>
          <option value="KEYWORD">關鍵字</option>
          <option value="BLACKLIST">黑名單排除</option>
        </select>
      </div>
      <div>
        <label class="block text-xs font-semibold text-slate-700 mb-1">關鍵字 / 排除詞</label>
        <input id="rule-pattern" class="field-input text-xs" required />
      </div>
      <div>
        <label class="block text-xs font-semibold text-slate-700 mb-1">說明</label>
        <input id="rule-desc" class="field-input text-xs" />
      </div>
      <button id="add-rule-btn" type="submit" class="btn-primary">新增規則</button>
    </form>

    <div class="clean-card overflow-hidden">
      <table class="data-table">
        <thead><tr><th>ID</th><th>類型</th><th>指標</th><th>詞彙</th><th>說明</th><th>狀態</th></tr></thead>
        <tbody>
          ${rules
            .map((r) => {
              const kindInfo = RULE_KIND_LABELS[r.rule_kind] || { label: r.rule_kind, cls: "badge-neutral" };
              const metricLabel = r.metric_type === "ALL" ? "全部指標" : metricNames[r.metric_type] || r.metric_type;
              return `
            <tr>
              <td class="mono text-xs">#${r.rule_id}</td>
              <td><span class="badge ${kindInfo.cls}">${esc(kindInfo.label)}</span></td>
              <td class="text-xs">${esc(metricLabel)}</td>
              <td class="font-semibold">${esc(r.pattern)}</td>
              <td class="text-xs text-slate-500">${esc(r.description)}</td>
              <td>
                <button class="btn-secondary text-xs py-1 px-2.5 toggle-rule-btn" data-id="${r.rule_id}" data-active="${r.is_active ? 1 : 0}">
                  ${r.is_active ? "啟用中" : "已停用"}
                </button>
              </td>
            </tr>
          `;
            })
            .join("")}
        </tbody>
      </table>
    </div>
  `;

  document.getElementById("add-rule-form").onsubmit = async (e) => {
    e.preventDefault();
    const btn = document.getElementById("add-rule-btn");
    btn.disabled = true;
    try {
      await api("/api/engineer/rules", {
        method: "POST",
        body: {
          metric_type: document.getElementById("rule-mt").value,
          rule_kind: document.getElementById("rule-kind").value,
          pattern: document.getElementById("rule-pattern").value.trim(),
          description: document.getElementById("rule-desc").value.trim(),
        },
      });
      toast("已新增規則");
      renderRulesView();
    } catch (err) {
      toast(err.message, "error");
      btn.disabled = false;
    }
  };

  document.querySelectorAll(".toggle-rule-btn").forEach((btn) => {
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await api("/api/engineer/rules/toggle", {
          method: "POST",
          body: { rule_id: Number(btn.dataset.id), is_active: btn.dataset.active !== "1" },
        });
        renderRulesView();
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
      }
    };
  });
}
