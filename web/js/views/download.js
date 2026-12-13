import { downloadBlob, toast } from "../api.js";

export function renderDownloadView() {
  const root = document.getElementById("view-root");
  root.innerHTML = `
    <div class="clean-card p-6 max-w-2xl space-y-5">
      <div>
        <h1 class="text-xl font-bold text-slate-900">下載數據與報告（ESG-04）</h1>
        <p class="text-xs text-slate-500 mt-1">匯出標準化 CSV（UTF-8 BOM，Excel 直開不亂碼）或結構化 JSON。</p>
      </div>
      <div class="flex gap-4 text-sm">
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input type="radio" name="dl-scope" value="comparison" checked class="accent-teal-700" />
          比較清單（每份報告最佳值）
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input type="radio" name="dl-scope" value="all" class="accent-teal-700" />
          全部指標明細
        </label>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <button id="dl-csv" class="btn-primary">下載 CSV（Excel 相容）</button>
        <button id="dl-json" class="btn-secondary">下載 JSON</button>
      </div>
    </div>
  `;

  const triggerDownload = async (fmt) => {
    const scope = document.querySelector('input[name="dl-scope"]:checked').value;
    try {
      await downloadBlob(
        `/api/export?scope=${encodeURIComponent(scope)}&format=${fmt}`,
        `esg_${scope}.${fmt}`
      );
      toast(`已下載 ${fmt.toUpperCase()} 報表`);
    } catch (err) {
      toast(err.message, "error");
    }
  };
  document.getElementById("dl-csv").onclick = () => triggerDownload("csv");
  document.getElementById("dl-json").onclick = () => triggerDownload("json");
}
