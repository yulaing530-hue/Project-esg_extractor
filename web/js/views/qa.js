import { STATE } from "../state.js";
import { api, esc, fetchImageObjectUrl, toast } from "../api.js";

let qaDialogUrl = "";

const STARTER_QUESTIONS = [
  "台積電 2025 年範疇一與範疇二排放量及用電量是多少？",
  "台積電 2025 年製程用水回收率與廢棄物回收率分別為多少？",
  "台積電 2025 年再生能源比例與 RE60／RE100 目標為何？",
  "半導體產業中台灣預估碳費最高的前幾家企業是哪些？",
];

async function openCitationModal(cit) {
  const dlg = document.getElementById("qa-ground-dialog");
  if (!dlg || !cit) return;
  dlg.innerHTML = `
    <div class="p-4 border-b border-slate-200 flex items-center justify-between gap-4">
      <div>
        <h3 class="text-sm font-bold text-slate-900">${esc(cit.tag)}</h3>
        <div class="text-xs text-slate-500 mt-0.5">${esc(cit.metric_label || cit.metric_type)}：<b class="mono text-teal-800">${esc(cit.value || "—")}</b></div>
      </div>
      <button id="qadlg-close" class="btn-secondary text-xs py-1 px-3">關閉</button>
    </div>
    <div class="p-4 space-y-3">
      <div class="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded p-3">
        <b>原文佐證：</b>${esc(cit.quote || "無")}
      </div>
      <div id="qadlg-img-box" class="text-xs text-slate-500">載入 PDF 原頁亮框圖中...</div>
    </div>
  `;
  document.getElementById("qadlg-close").onclick = () => dlg.close();
  dlg.onclick = (e) => {
    if (e.target === dlg) dlg.close();
  };
  dlg.showModal();

  const imgBox = document.getElementById("qadlg-img-box");
  if (!cit.has_pdf || !cit.page_num) {
    imgBox.textContent = "此筆為示範或彙整指標，無實體 PDF 頁面圖；上方原文佐證已綁定資料庫紀錄。";
    return;
  }

  try {
    if (qaDialogUrl) URL.revokeObjectURL(qaDialogUrl);
    const url = cit.indicator_id
      ? `/api/indicators/${encodeURIComponent(cit.indicator_id)}/page-image?page=${encodeURIComponent(cit.page_num)}`
      : `/api/reports/${encodeURIComponent(cit.report_id)}/page-image?page=${encodeURIComponent(cit.page_num)}&q=${encodeURIComponent(cit.highlight_term || "")}`;
    qaDialogUrl = await fetchImageObjectUrl(url);
    imgBox.innerHTML = `<img src="${qaDialogUrl}" alt="PDF grounding p.${cit.page_num}" class="w-full rounded border border-slate-200" />`;
  } catch (err) {
    imgBox.textContent = err.message;
  }
}

function formatAnswerHtml(answer, citations) {
  const map = new Map((citations || []).map((c, idx) => [`[${c.tag}]`, idx]));
  const escaped = esc(answer);
  const withBadges = escaped.replace(/\[([^\[\]]+)\]/g, (full, inner) => {
    const key = `[${inner}]`;
    if (map.has(key)) {
      const idx = map.get(key);
      return `<button type="button" class="citation-pill qa-cit-btn" data-cit-idx="${idx}">${esc(inner)}</button>`;
    }
    return full;
  });
  return withBadges.replace(/\n/g, "<br/>");
}

export async function renderQAView() {
  const root = document.getElementById("view-root");
  const compRes = await api("/api/companies");
  const companies = compRes.companies || [];

  root.innerHTML = `
    <div class="clean-card p-5 mb-5 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-xl font-bold text-slate-900">實證優先 AI 永續問答助理（Evidence-First Q&A）</h1>
        <p class="text-xs text-slate-500 mt-1">所有回答皆嚴格綁定資料庫指標與報告書原文頁碼，點擊青色引用標籤可直接檢視 PDF 螢光亮框原圖</p>
      </div>
      <span class="badge badge-ok">防幻覺引用鎖定</span>
    </div>

    <form id="qa-form" class="clean-card p-5 mb-5 space-y-3">
      <div class="grid grid-cols-1 sm:grid-cols-12 gap-3">
        <div class="sm:col-span-3">
          <select id="qa-company" class="field-input text-xs">
            <option value="">（全部企業自動檢索）</option>
            ${companies.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("")}
          </select>
        </div>
        <div class="sm:col-span-7">
          <input id="qa-question" class="field-input text-sm" placeholder="輸入 ESG 指標、碳費、減碳目標或報告書內容提問..." required />
        </div>
        <div class="sm:col-span-2">
          <button id="qa-submit-btn" type="submit" class="btn-primary w-full">實證回答</button>
        </div>
      </div>
      <div class="flex flex-wrap gap-2">
        ${STARTER_QUESTIONS.map(
          (q) => `<button type="button" class="chip-pill text-xs qa-starter-btn" data-q="${esc(q)}">${esc(q)}</button>`
        ).join("")}
      </div>
    </form>

    <div id="qa-history-box" class="space-y-4">
      ${
        !STATE.qaHistory.length
          ? `<div class="clean-card p-8 text-center text-sm text-slate-500">請輸入問題或點擊上方範例提問，系統將附上可點擊溯源之 [企業 年度 頁碼] 實證標籤。</div>`
          : STATE.qaHistory
              .map(
                (entry, hIdx) => `
            <div class="clean-card p-5 space-y-3" data-hist="${hIdx}">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="text-sm font-bold text-slate-900">Q：${esc(entry.question)}</div>
                <span class="badge ${entry.mode === "gemini_rag" ? "badge-ok" : "badge-neutral"}">
                  ${entry.mode === "gemini_rag" ? "Gemini 實證生成" : "本地實證檢索"}
                </span>
              </div>
              <div class="qa-answer text-sm text-slate-800 leading-relaxed">
                ${formatAnswerHtml(entry.answer, entry.citations)}
              </div>
              ${
                entry.citations?.length
                  ? `<div class="pt-3 border-t border-slate-200">
                      <div class="text-xs font-semibold text-slate-600 mb-2">實證來源清單（點擊開啟 PDF 原頁溯源）：</div>
                      <div class="flex flex-wrap gap-2">
                        ${entry.citations
                          .map(
                            (c, cIdx) => `
                          <button type="button" class="citation-pill qa-cit-btn" data-hist-idx="${hIdx}" data-cit-idx="${cIdx}">
                            ${esc(c.tag)} · ${esc(c.value || "")}
                          </button>
                        `
                          )
                          .join("")}
                      </div>
                    </div>`
                  : ""
              }
            </div>
          `
              )
              .join("")
      }
    </div>
    <dialog id="qa-ground-dialog" class="esg-dialog"></dialog>
  `;

  document.querySelectorAll(".qa-starter-btn").forEach((btn) => {
    btn.onclick = () => {
      document.getElementById("qa-question").value = btn.dataset.q;
      document.getElementById("qa-form").requestSubmit();
    };
  });

  document.querySelectorAll(".qa-cit-btn").forEach((btn) => {
    btn.onclick = () => {
      const card = btn.closest("[data-hist]");
      const hIdx = Number(btn.dataset.histIdx ?? card?.dataset.hist ?? 0);
      const cIdx = Number(btn.dataset.citIdx ?? 0);
      const cit = STATE.qaHistory[hIdx]?.citations?.[cIdx];
      if (cit) openCitationModal(cit);
    };
  });

  document.getElementById("qa-form").onsubmit = async (e) => {
    e.preventDefault();
    const q = document.getElementById("qa-question").value.trim();
    if (!q) return;
    const btn = document.getElementById("qa-submit-btn");
    btn.disabled = true;
    btn.textContent = "檢索回答中...";
    try {
      const res = await api("/api/qa/ask", {
        method: "POST",
        body: {
          question: q,
          company: document.getElementById("qa-company").value || null,
          api_key: STATE.apiKeySession,
          model: STATE.modelSession,
        },
      });
      if (res.quota) {
        STATE.meta.quota = res.quota;
        window.dispatchEvent(new CustomEvent("esg:quota-updated"));
      }
      STATE.qaHistory.unshift(res);
      if (STATE.qaHistory.length > 10) STATE.qaHistory.pop();
      renderQAView();
    } catch (err) {
      toast(err.message, "error");
      btn.disabled = false;
      btn.textContent = "實證回答";
    }
  };
}
