import { STATE, ICONS, clearSession } from "./js/state.js";
import { api, esc, toast } from "./js/api.js";
import { disposeCharts } from "./js/charts.js";
import { signOutFirebase } from "./js/firebase_auth.js";
import { renderLogin } from "./js/views/login.js";
import { renderCompareView } from "./js/views/compare.js";
import { renderSandboxView } from "./js/views/sandbox.js";
import { renderBillsView } from "./js/views/bills.js";
import { renderQAView } from "./js/views/qa.js";
import { renderUploadView } from "./js/views/upload.js";
import { renderQueryView } from "./js/views/query.js";
import { renderDownloadView } from "./js/views/download.js";
import { renderEngineerView, renderRulesView } from "./js/views/engineer.js";
import { renderSupervisorView, renderLogsView } from "./js/views/supervisor.js";

function getNavItems(role) {
  if (role === "engineer") {
    return [
      { id: "engineer", label: "待補正標註任務" },
      { id: "rules", label: "萃取規則管理" },
    ];
  }
  if (role === "supervisor") {
    return [
      { id: "supervisor", label: "品質審查與抽驗" },
      { id: "sandbox", label: "碳費沙盤與漂綠稽核" },
      { id: "bills", label: "單據碳盤查與稽核" },
      { id: "qa", label: "AI 實證問答" },
      { id: "logs", label: "操作紀錄" },
    ];
  }
  if (role === "guest") {
    return [
      { id: "compare", label: "企業比較儀表板" },
      { id: "sandbox", label: "碳費沙盤與漂綠稽核" },
      { id: "bills", label: "單據碳盤查與稽核" },
      { id: "qa", label: "AI 實證問答" },
      { id: "query", label: "指標明細查詢" },
    ];
  }
  return [
    { id: "compare", label: "企業比較儀表板" },
    { id: "sandbox", label: "碳費沙盤與漂綠稽核" },
    { id: "bills", label: "單據碳盤查與稽核" },
    { id: "qa", label: "AI 實證問答" },
    { id: "upload", label: "上傳報告書" },
    { id: "query", label: "指標明細查詢" },
    { id: "download", label: "報表匯出下載" },
  ];
}

function resolveViewFromHash(navItems) {
  const hash = (window.location.hash || "").replace(/^#/, "").trim();
  if (hash && navItems.some((n) => n.id === hash)) {
    return hash;
  }
  return navItems[0].id;
}

function updateQuotaDisplay() {
  const el = document.getElementById("sidebar-quota-text");
  if (!el) return;
  const q = STATE.meta?.quota || { calls_used: 0, quota_limit: 200 };
  el.textContent = `今日已用 ${q.calls_used} / ${q.quota_limit} 次`;
}

function setMobileDrawer(open) {
  const drawer = document.getElementById("sidebar-drawer");
  const backdrop = document.getElementById("sidebar-backdrop");
  if (!drawer || !backdrop) return;
  drawer.classList.toggle("open", open);
  backdrop.classList.toggle("hidden", !open);
}

function mountShell() {
  const u = STATE.user;
  const roleLabel = (STATE.meta?.role_labels || {})[u.role] || u.role;
  const navItems = getNavItems(u.role);

  document.getElementById("app").innerHTML = `
    <div class="min-h-screen flex flex-col lg:flex-row">
      <header class="mobile-topbar">
        <div class="flex items-center gap-2.5">
          <img src="/assets/logo.svg?v=2" alt="ESG Logo" class="w-7 h-7 shrink-0 object-contain" />
          <span class="text-sm font-bold text-slate-900">ESG 指標萃取系統</span>
        </div>
        <button id="mobile-menu-btn" class="btn-secondary text-xs py-1 px-2.5">選單 (${esc(u.operator_code)})</button>
      </header>

      <div id="sidebar-backdrop" class="sidebar-backdrop hidden"></div>

      <aside id="sidebar-drawer" class="sidebar-drawer">
        <div class="space-y-6">
          <div class="flex items-center justify-between pt-1">
            <div class="flex items-center gap-2.5">
              <img src="/assets/logo.svg?v=2" alt="ESG Logo" class="w-7 h-7 shrink-0 object-contain" />
              <span class="text-base font-bold text-slate-900">ESG 指標萃取系統</span>
            </div>
          </div>

          <div class="p-3 rounded-md border border-slate-200 bg-slate-50">
            <div class="flex items-center justify-between gap-2">
              <div class="text-sm font-semibold text-slate-900">${esc(roleLabel)}</div>
              ${u.role === "guest" ? `<span class="badge badge-warn">唯讀訪客</span>` : ""}
            </div>
            <div class="flex items-center gap-2 text-xs text-teal-700 mono mt-1">
              <span class="w-2 h-2 rounded-full bg-teal-700 inline-block"></span>
              <span>${esc(u.operator_code)}</span>
            </div>
          </div>

          <nav class="space-y-1">
            ${navItems
              .map(
                (item) => `
              <button class="nav-item ${STATE.activeView === item.id ? "active" : ""}" data-view="${item.id}">
                ${ICONS[item.id] || ""}
                <span>${esc(item.label)}</span>
              </button>
            `
              )
              .join("")}
          </nav>

          <div class="pt-4 border-t border-slate-200 space-y-3">
            ${
              u.role === "guest"
                ? `<div class="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded px-3 py-2">訪客模式（唯讀瀏覽）</div>`
                : `
                  <details class="group">
                    <summary class="text-xs font-semibold text-slate-600 cursor-pointer select-none list-none flex items-center justify-between">
                      <span>進階設定（金鑰與模型）</span>
                      <span class="text-slate-400 group-open:rotate-180 transition-transform">▾</span>
                    </summary>
                    <div class="mt-3 space-y-2.5">
                      ${
                        STATE.meta?.has_env_api_key
                          ? `<div class="text-xs text-teal-700 bg-teal-50 border border-teal-200 rounded px-3 py-2">已使用系統預設金鑰</div>`
                          : ""
                      }
                      <div>
                        <label class="block text-xs text-slate-500 mb-1">自訂 Gemini API Key（選填）</label>
                        <input id="sidebar-apikey" type="password" class="field-input text-xs" value="${esc(STATE.apiKeySession)}" placeholder="${
                          STATE.meta?.has_env_api_key ? "留空則使用系統預設" : "AIza..."
                        }" />
                      </div>
                      <div>
                        <label class="block text-xs text-slate-500 mb-1">模型選擇</label>
                        <select id="sidebar-model" class="field-input text-xs">
                          ${(() => {
                            const models = STATE.meta?.available_models?.length
                              ? STATE.meta.available_models
                              : [
                                  { id: "gemini-3.8-flash", label: "Gemini 3.8 Flash（推薦・穩定）" },
                                  { id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash Lite（輕量省額度）" },
                                  { id: "gemini-3-flash-preview", label: "Gemini 3 Flash Preview" },
                                  { id: "gemini-4-hydrogen", label: "Gemini 4 Hydrogen（備用）" },
                                ];
                            const list = STATE.modelSession && !models.some((m) => m.id === STATE.modelSession)
                              ? [{ id: STATE.modelSession, label: STATE.modelSession }, ...models]
                              : models;
                            return list
                              .map((m) => `<option value="${esc(m.id)}" ${STATE.modelSession === m.id ? "selected" : ""}>${esc(m.label)}</option>`)
                              .join("");
                          })()}
                        </select>
                      </div>
                    </div>
                  </details>
                `
            }
            <div id="sidebar-quota-text" class="text-xs text-slate-500 mono"></div>
          </div>
        </div>

        <div class="pt-4 border-t border-slate-200 space-y-3">
          <div class="text-xs text-slate-500 flex items-center gap-1.5">
            <span class="inline-block w-2 h-2 rounded-full bg-teal-600"></span>
            <span>系統連線正常</span>
          </div>
          <button id="logout-btn" class="btn-secondary w-full">登出系統</button>
        </div>
      </aside>

      <main class="flex-1 p-5 lg:p-8 max-w-[1400px] w-full mx-auto">
        <div id="view-root"></div>
      </main>
    </div>
  `;

  STATE.shellMounted = true;
  updateQuotaDisplay();

  document.getElementById("mobile-menu-btn").onclick = () => setMobileDrawer(true);
  document.getElementById("sidebar-backdrop").onclick = () => setMobileDrawer(false);

  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.onclick = async () => {
      const next = btn.dataset.view;
      setMobileDrawer(false);
      if (window.location.hash !== `#${next}`) {
        window.location.hash = `#${next}`;
      } else {
        STATE.activeView = next;
        await renderActiveView();
      }
    };
  });

  const apiKeyEl = document.getElementById("sidebar-apikey");
  if (apiKeyEl) {
    apiKeyEl.oninput = () => {
      STATE.apiKeySession = apiKeyEl.value.trim();
      sessionStorage.setItem("esg_api_key", STATE.apiKeySession);
    };
  }
  const modelEl = document.getElementById("sidebar-model");
  if (modelEl) {
    modelEl.onchange = () => {
      STATE.modelSession = modelEl.value.trim();
      sessionStorage.setItem("esg_model", STATE.modelSession);
    };
  }

  document.getElementById("logout-btn").onclick = async () => {
    try { await api("/api/auth/logout", { method: "POST", body: {} }); } catch {}
    await signOutFirebase();
    clearSession();
    window.location.hash = "";
    await render();
  };
}

async function renderActiveView() {
  if (!STATE.user) return;
  window.scrollTo(0, 0);
  disposeCharts();
  const navItems = getNavItems(STATE.user.role);
  if (!navItems.some((n) => n.id === STATE.activeView)) {
    STATE.activeView = navItems[0].id;
  }

  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === STATE.activeView);
  });

  try {
    if (STATE.activeView === "compare") await renderCompareView();
    else if (STATE.activeView === "sandbox") await renderSandboxView();
    else if (STATE.activeView === "bills") await renderBillsView();
    else if (STATE.activeView === "qa") await renderQAView();
    else if (STATE.activeView === "upload") await renderUploadView();
    else if (STATE.activeView === "query") await renderQueryView();
    else if (STATE.activeView === "download") renderDownloadView();
    else if (STATE.activeView === "engineer") await renderEngineerView();
    else if (STATE.activeView === "rules") await renderRulesView();
    else if (STATE.activeView === "supervisor") await renderSupervisorView();
    else if (STATE.activeView === "logs") await renderLogsView();
  } catch (err) {
    if (err?.status === 401) return;
    throw err;
  }
}

async function render() {
  if (!STATE.user) {
    STATE.shellMounted = false;
    renderLogin(async () => {
      const navItems = getNavItems(STATE.user.role);
      STATE.activeView = navItems[0].id;
      history.replaceState(null, "", `#${STATE.activeView}`);
      await render();
    });
    return;
  }

  const navItems = getNavItems(STATE.user.role);
  STATE.activeView = resolveViewFromHash(navItems);
  if (window.location.hash !== `#${STATE.activeView}`) {
    history.replaceState(null, "", `#${STATE.activeView}`);
  }

  if (!STATE.shellMounted) {
    mountShell();
  }
  await renderActiveView();
}

window.addEventListener("hashchange", () => {
  if (!STATE.user) return;
  const navItems = getNavItems(STATE.user.role);
  const next = resolveViewFromHash(navItems);
  if (next !== STATE.activeView) {
    STATE.activeView = next;
    renderActiveView();
  }
});

window.addEventListener("esg:quota-updated", updateQuotaDisplay);

window.addEventListener("esg:session-expired", () => {
  toast("登入狀態已過期，請重新登入", "warn");
  window.location.hash = "";
  render();
});

async function bootstrap() {
  const [meta, demo] = await Promise.all([api("/api/meta"), api("/api/auth/demo-accounts")]);
  STATE.meta = meta;
  STATE.demoAccounts = demo.accounts || [];
  if (!STATE.modelSession || STATE.modelSession === "gemini-4-hydrogen") {
    STATE.modelSession = meta.default_model || "gemini-3.8-flash";
    sessionStorage.setItem("esg_model", STATE.modelSession);
  }
  await render();
}

bootstrap().catch((err) => {
  if (err?.status === 401) {
    clearSession();
    window.location.hash = "";
    render();
    return;
  }
  document.getElementById("app").innerHTML = `<div class="p-8 text-sm text-rose-700">系統初始化失敗：${esc(err.message)}</div>`;
});
