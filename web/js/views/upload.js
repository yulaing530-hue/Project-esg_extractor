import { STATE } from "../state.js";
import { api, esc, statusBadge, toast } from "../api.js";

const MAX_PDF_BYTES = 50 * 1024 * 1024;
const CHUNK_THRESHOLD_BYTES = 20 * 1024 * 1024;
const CHUNK_SIZE_BYTES = 4 * 1024 * 1024;

function notifyQuotaUpdated() {
  window.dispatchEvent(new CustomEvent("esg:quota-updated"));
}

function renderIngestResult() {
  const box = document.getElementById("ingest-result-box");
  if (!box || !STATE.lastIngest) return;
  const res = STATE.lastIngest;
  if (res.status === "ERROR") {
    box.innerHTML = `<div class="clean-card p-5 border-rose-300 bg-rose-50 text-sm text-rose-800">${esc(res.message)}</div>`;
    return;
  }
  const metrics = res.metrics || [];
  const metricNames = STATE.meta?.metric_types || {};
  box.innerHTML = `
    <div class="clean-card p-5 space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div class="text-sm font-bold text-slate-900">${esc(res.message)}</div>
          ${res.candidate_pages != null ? `<div class="text-xs text-slate-500 mt-0.5 mono">已分析 ${res.pages_scanned} 頁關鍵內容</div>` : ""}
        </div>
        ${statusBadge(res.status)}
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        ${Object.entries(metricNames)
          .map(([mt, label]) => {
            const row = metrics.find((m) => m.metric_type === mt);
            return `
            <div class="p-3.5 rounded-md border border-slate-200 bg-slate-50">
              <div class="text-xs text-slate-500">${esc(label)}</div>
              <div class="text-base font-bold text-slate-900 mono mt-1">${esc(row ? row.value : "無")}</div>
              <div class="mt-2 flex items-center justify-between">
                ${row ? statusBadge(row.status) : ""}
                <span class="text-[11px] text-slate-500 mono">p.${row?.page_num || "—"}</span>
              </div>
            </div>
          `;
          })
          .join("")}
      </div>
    </div>
  `;
}

async function pollJob(jobId) {
  const box = document.getElementById("ingest-result-box");
  while (true) {
    const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
    if (job.quota) {
      STATE.meta.quota = job.quota;
      notifyQuotaUpdated();
    }
    if (job.status === "RUNNING") {
      const done = job.progress?.done || 0;
      const total = job.progress?.total || 0;
      const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 12;
      if (box) {
        box.innerHTML = `
          <div class="clean-card p-5 space-y-3">
            <div class="flex items-center justify-between text-xs text-slate-700 font-semibold">
              <span>${esc(job.progress?.message || "背景解析萃取中...")}</span>
              <span class="mono">${total > 0 ? `${done} / ${total}` : "初始化"}</span>
            </div>
            <div class="w-full h-2 bg-slate-200 rounded-full overflow-hidden">
              <div class="h-2 bg-teal-700 rounded-full" style="width:${pct}%"></div>
            </div>
          </div>
        `;
      }
      await new Promise((r) => setTimeout(r, 700));
      continue;
    }
    if (job.status === "ERROR") {
      throw new Error(job.error || "背景解析失敗");
    }
    STATE.lastIngest = job.result;
    STATE.comparisonRows = null;
    renderIngestResult();
    return;
  }
}

export async function renderUploadView() {
  const root = document.getElementById("view-root");
  const quota = await api("/api/quota");
  STATE.meta.quota = quota;
  notifyQuotaUpdated();

  let droppedFile = null;

  root.innerHTML = `
    <div class="clean-card p-5 mb-5 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-xl font-bold text-slate-900">上傳 ESG 報告書</h1>
        <p class="text-xs text-slate-500 mt-1">上傳 PDF 自動擷取 5 項永續指標並對照原文頁碼</p>
      </div>
      <span class="badge ${quota.warning_level === "OK" ? "badge-ok" : "badge-warn"}">今日剩餘 ${quota.remaining_calls} / ${quota.quota_limit} 次</span>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 mb-5">
      <form id="pdf-upload-form" class="lg:col-span-7 clean-card p-5 space-y-4">
        <h3 class="text-sm font-bold text-slate-900">PDF 報告書上傳</h3>
        <div>
          <div id="pdf-dropzone" class="dropzone">
            <input id="pdf-file" type="file" accept=".pdf" class="hidden" />
            <div id="dropzone-label" class="text-xs text-slate-600">
              拖放 PDF 檔案至此處，或 <span class="text-teal-700 font-semibold">點擊選擇檔案</span>（上限 50 MB）
            </div>
          </div>
        </div>
        ${
          STATE.meta?.has_sample_pdf
            ? `<label class="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                <input id="use-sample-chk" type="checkbox" class="accent-teal-700 w-4 h-4" />
                改用內建範例報告（台積電 2025）
               </label>`
            : ""
        }
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label class="block text-xs font-semibold text-slate-700 mb-1">企業名稱</label>
            <input id="up-company" class="field-input" placeholder="例如：台積電 TSMC" required />
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-700 mb-1">報告年度</label>
            <input id="up-year" type="number" class="field-input mono" value="2025" min="2000" max="2100" required />
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-700 mb-1">報告語系</label>
            <select id="up-lang" class="field-input">
              <option value="zh-TW">繁體中文</option>
              <option value="en">English</option>
            </select>
          </div>
        </div>
        <div class="flex flex-wrap gap-4">
          <label class="inline-flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
            <input id="up-force" type="checkbox" class="accent-teal-700" />
            此檔案若已上傳過，仍強制重新解析
          </label>
          <label class="inline-flex items-center gap-2 text-xs text-teal-800 font-medium cursor-pointer">
            <input id="up-vision" type="checkbox" class="accent-teal-700" checked />
            掃描檔／圖片表格啟用自動辨識
          </label>
        </div>
        <div>
          <button id="up-submit-btn" type="submit" class="btn-primary">開始解析 PDF</button>
        </div>
      </form>

      <form id="web-fallback-form" class="lg:col-span-5 clean-card p-5 space-y-3">
        <h3 class="text-sm font-bold text-slate-900">貼上公開網頁文字</h3>
        <p class="text-xs text-slate-500">若 PDF 加密或無法讀取，可直接貼上永續網頁文字</p>
        <div class="grid grid-cols-2 gap-2.5">
          <div>
            <label class="block text-xs font-semibold text-slate-700 mb-1">企業名稱</label>
            <input id="fb-company" class="field-input text-xs" placeholder="例：台積電 TSMC" required />
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-700 mb-1">報告年度</label>
            <input id="fb-year" type="number" class="field-input text-xs mono" value="2025" required />
          </div>
        </div>
        <div class="grid grid-cols-2 gap-2.5">
          <div>
            <label class="block text-xs font-semibold text-slate-700 mb-1">報告語系</label>
            <select id="fb-lang" class="field-input text-xs">
              <option value="zh-TW">繁體中文</option>
              <option value="en">English</option>
            </select>
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-700 mb-1">公開網頁 URL</label>
            <input id="fb-url" class="field-input text-xs" placeholder="https://..." />
          </div>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-700 mb-1">永續網頁純文字內容</label>
          <textarea id="fb-text" rows="5" class="field-input text-xs" placeholder="貼上永續網頁純文字內容..." required></textarea>
        </div>
        <button id="fb-submit-btn" type="submit" class="btn-secondary w-full">從網頁文字擷取</button>
      </form>
    </div>

    <div id="ingest-result-box"></div>
  `;

  const dropzone = document.getElementById("pdf-dropzone");
  const fileInput = document.getElementById("pdf-file");
  const dropLabel = document.getElementById("dropzone-label");

  const selectPdfFile = (file) => {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      toast("僅支援 .pdf 檔案格式", "warn");
      return;
    }
    if (file.size > MAX_PDF_BYTES) {
      toast(`檔案大小 ${(file.size / (1024 * 1024)).toFixed(1)} MB 超過 50 MB 上限`, "error");
      return;
    }
    droppedFile = file;
    const mb = (file.size / (1024 * 1024)).toFixed(2);
    dropLabel.innerHTML = `已選擇：<b class="text-slate-900">${esc(file.name)}</b> <span class="mono text-slate-500">(${mb} MB)</span>`;
  };

  dropzone.onclick = () => fileInput.click();
  fileInput.onchange = () => {
    if (fileInput.files.length) selectPdfFile(fileInput.files[0]);
  };
  dropzone.ondragover = (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  };
  dropzone.ondragleave = () => dropzone.classList.remove("dragover");
  dropzone.ondrop = (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer?.files?.length) selectPdfFile(e.dataTransfer.files[0]);
  };

  const sampleChk = document.getElementById("use-sample-chk");
  if (sampleChk) {
    sampleChk.onchange = () => {
      if (sampleChk.checked && !document.getElementById("up-company").value) {
        document.getElementById("up-company").value = "台積電 TSMC";
      }
    };
  }

  document.getElementById("pdf-upload-form").onsubmit = async (e) => {
    e.preventDefault();
    const btn = document.getElementById("up-submit-btn");
    const useSample = Boolean(sampleChk && sampleChk.checked);
    const activeFile = droppedFile || (fileInput.files.length ? fileInput.files[0] : null);
    const company = document.getElementById("up-company").value.trim();
    const year = Number(document.getElementById("up-year").value);
    const language = document.getElementById("up-lang").value;
    const force = document.getElementById("up-force").checked;
    const visionFallback = document.getElementById("up-vision").checked;

    if (!useSample && !activeFile) {
      toast("請先選擇或拖放 PDF 檔案", "warn");
      return;
    }

    btn.disabled = true;
    btn.textContent = "解析萃取中，請稍候...";
    try {
      let res;
      if (useSample) {
        res = await api("/api/reports/upload?async=true", {
          method: "POST",
          body: {
            company,
            year,
            language,
            force,
            vision_fallback: visionFallback,
            use_sample: true,
            async: true,
            api_key: STATE.apiKeySession,
            model: STATE.modelSession,
          },
        });
      } else if (activeFile.size > CHUNK_THRESHOLD_BYTES) {
        const uploadId = `up_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
        const totalChunks = Math.ceil(activeFile.size / CHUNK_SIZE_BYTES);
        const box = document.getElementById("ingest-result-box");
        for (let idx = 0; idx < totalChunks; idx += 1) {
          const start = idx * CHUNK_SIZE_BYTES;
          const end = Math.min(activeFile.size, start + CHUNK_SIZE_BYTES);
          const pct = Math.round(((idx + 1) / totalChunks) * 100);
          if (box) {
            box.innerHTML = `
              <div class="clean-card p-5 space-y-3">
                <div class="flex items-center justify-between text-xs text-slate-700 font-semibold">
                  <span>正在分片上傳大型報告書（第 ${idx + 1} / ${totalChunks} 片）...</span>
                  <span class="mono">${pct}%</span>
                </div>
                <div class="w-full h-2 bg-slate-200 rounded-full overflow-hidden">
                  <div class="h-2 bg-teal-700 rounded-full" style="width:${pct}%"></div>
                </div>
              </div>
            `;
          }
          const cqs = new URLSearchParams({
            upload_id: uploadId,
            chunk_index: String(idx),
            total_chunks: String(totalChunks),
          });
          await api(`/api/reports/upload-chunk?${cqs.toString()}`, {
            method: "POST",
            headers: { "Content-Type": "application/octet-stream" },
            body: activeFile.slice(start, end),
          });
        }
        res = await api("/api/reports/upload-complete?async=true", {
          method: "POST",
          body: {
            upload_id: uploadId,
            filename: activeFile.name,
            company,
            year,
            language,
            force,
            vision_fallback: visionFallback,
            async: true,
            api_key: STATE.apiKeySession,
            model: STATE.modelSession,
          },
        });
      } else {
        const qs = new URLSearchParams({
          company,
          year: String(year),
          language,
          force: String(force),
          vision_fallback: String(visionFallback),
          filename: activeFile.name,
          async: "true",
        });
        const headers = { "Content-Type": "application/pdf" };
        if (STATE.apiKeySession) headers["X-Gemini-Api-Key"] = STATE.apiKeySession;
        if (STATE.modelSession) headers["X-Gemini-Model"] = STATE.modelSession;
        res = await api(`/api/reports/upload?${qs.toString()}`, {
          method: "POST",
          headers,
          body: activeFile,
        });
      }
      if (res.job_id) {
        await pollJob(res.job_id);
      } else if (activeFile.size > CHUNK_THRESHOLD_BYTES) {
        const uploadId = `up_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
        const totalChunks = Math.ceil(activeFile.size / CHUNK_SIZE_BYTES);
        const box = document.getElementById("ingest-result-box");
        for (let idx = 0; idx < totalChunks; idx += 1) {
          const start = idx * CHUNK_SIZE_BYTES;
          const end = Math.min(activeFile.size, start + CHUNK_SIZE_BYTES);
          const pct = Math.round(((idx + 1) / totalChunks) * 100);
          if (box) {
            box.innerHTML = `
              <div class="clean-card p-5 space-y-3">
                <div class="flex items-center justify-between text-xs text-slate-700 font-semibold">
                  <span>正在分片上傳大型報告書（第 ${idx + 1} / ${totalChunks} 片）...</span>
                  <span class="mono">${pct}%</span>
                </div>
                <div class="w-full h-2 bg-slate-200 rounded-full overflow-hidden">
                  <div class="h-2 bg-teal-700 rounded-full" style="width:${pct}%"></div>
                </div>
              </div>
            `;
          }
          const cqs = new URLSearchParams({
            upload_id: uploadId,
            chunk_index: String(idx),
            total_chunks: String(totalChunks),
          });
          await api(`/api/reports/upload-chunk?${cqs.toString()}`, {
            method: "POST",
            headers: { "Content-Type": "application/octet-stream" },
            body: activeFile.slice(start, end),
          });
        }
        res = await api("/api/reports/upload-complete?async=true", {
          method: "POST",
          body: {
            upload_id: uploadId,
            filename: activeFile.name,
            company,
            year,
            language,
            force,
            vision_fallback: visionFallback,
            async: true,
            api_key: STATE.apiKeySession,
            model: STATE.modelSession,
          },
        });
      } else {
        STATE.lastIngest = res;
        if (res.quota) {
          STATE.meta.quota = res.quota;
          notifyQuotaUpdated();
        }
        renderIngestResult();
      }
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "開始解析 PDF";
    }
  };

  document.getElementById("web-fallback-form").onsubmit = async (e) => {
    e.preventDefault();
    const btn = document.getElementById("fb-submit-btn");
    btn.disabled = true;
    try {
      const res = await api("/api/reports/web-fallback?async=true", {
        method: "POST",
        body: {
          company: document.getElementById("fb-company").value.trim(),
          year: Number(document.getElementById("fb-year").value),
          language: document.getElementById("fb-lang").value,
          source_url: document.getElementById("fb-url").value.trim(),
          raw_text: document.getElementById("fb-text").value,
          async: true,
          api_key: STATE.apiKeySession,
          model: STATE.modelSession,
        },
      });
      if (res.job_id) {
        await pollJob(res.job_id);
      } else if (activeFile.size > CHUNK_THRESHOLD_BYTES) {
        const uploadId = `up_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
        const totalChunks = Math.ceil(activeFile.size / CHUNK_SIZE_BYTES);
        const box = document.getElementById("ingest-result-box");
        for (let idx = 0; idx < totalChunks; idx += 1) {
          const start = idx * CHUNK_SIZE_BYTES;
          const end = Math.min(activeFile.size, start + CHUNK_SIZE_BYTES);
          const pct = Math.round(((idx + 1) / totalChunks) * 100);
          if (box) {
            box.innerHTML = `
              <div class="clean-card p-5 space-y-3">
                <div class="flex items-center justify-between text-xs text-slate-700 font-semibold">
                  <span>正在分片上傳大型報告書（第 ${idx + 1} / ${totalChunks} 片）...</span>
                  <span class="mono">${pct}%</span>
                </div>
                <div class="w-full h-2 bg-slate-200 rounded-full overflow-hidden">
                  <div class="h-2 bg-teal-700 rounded-full" style="width:${pct}%"></div>
                </div>
              </div>
            `;
          }
          const cqs = new URLSearchParams({
            upload_id: uploadId,
            chunk_index: String(idx),
            total_chunks: String(totalChunks),
          });
          await api(`/api/reports/upload-chunk?${cqs.toString()}`, {
            method: "POST",
            headers: { "Content-Type": "application/octet-stream" },
            body: activeFile.slice(start, end),
          });
        }
        res = await api("/api/reports/upload-complete?async=true", {
          method: "POST",
          body: {
            upload_id: uploadId,
            filename: activeFile.name,
            company,
            year,
            language,
            force,
            vision_fallback: visionFallback,
            async: true,
            api_key: STATE.apiKeySession,
            model: STATE.modelSession,
          },
        });
      } else {
        STATE.lastIngest = res;
        if (res.quota) {
          STATE.meta.quota = res.quota;
          notifyQuotaUpdated();
        }
        renderIngestResult();
      }
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  };

  renderIngestResult();
}
