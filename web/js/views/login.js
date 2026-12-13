import { STATE, saveSession } from "../state.js";
import { api, esc, toast } from "../api.js";
import { disposeCharts } from "../charts.js";
import { signInWithGooglePopup } from "../firebase_auth.js";

const LOGO_IMG = `<img src="/assets/logo.png" alt="ESG 指標萃取系統 Logo" class="w-10 h-10 rounded-lg shrink-0 object-cover border border-slate-200" />`;

const GOOGLE_G_SVG = `
  <svg class="w-5 h-5 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
    <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"/>
    <path fill="#34A853" d="M12 24c3.3 0 6.08-1.09 8.1-2.96l-3.88-3.05c-1.09.73-2.48 1.16-4.22 1.16-3.24 0-5.99-2.19-6.97-5.13H1.03v3.14C3.04 21.14 7.21 24 12 24Z"/>
    <path fill="#FBBC05" d="M5.03 14.02A7.2 7.2 0 0 1 4.65 12c0-.7.13-1.38.38-2.02V6.84H1.03A11.99 11.99 0 0 0 0 12c0 1.94.46 3.77 1.03 5.16l4-3.14Z"/>
    <path fill="#EA4335" d="M12 4.75c1.8 0 3.41.62 4.68 1.84l3.51-3.51C18.07 1.19 15.3 0 12 0 7.21 0 3.04 2.86 1.03 6.84l4 3.14C6.01 6.94 8.76 4.75 12 4.75Z"/>
  </svg>
`;

export function renderLogin(onSuccess) {
  disposeCharts();
  const roleLabels = STATE.meta?.role_labels || {};
  let logoClicks = 0;
  let lastClickAt = 0;

  document.getElementById("app").innerHTML = `
    <div class="login-shell">
      <div class="clean-card login-card p-6 sm:p-8 space-y-5">
        <div id="login-logo-trigger" class="login-logo-trigger flex items-center gap-3.5 select-none" title="半導體產業 ESG 指標萃取系統">
          ${LOGO_IMG}
          <div>
            <h1 class="text-xl font-bold text-slate-900 tracking-tight">半導體產業 ESG 指標萃取系統</h1>
            <p class="text-xs text-slate-500 mt-0.5">永續報告書解析、碳費沙盤與單據碳盤查稽核平台</p>
          </div>
        </div>

        <div class="space-y-3 pt-1">
          <button id="google-login-btn" type="button" class="btn-google w-full">
            ${GOOGLE_G_SVG}
            <span>使用 Google 帳號登入</span>
          </button>

          <div class="divider-row"><span>或</span></div>

          <button id="guest-login-btn" type="button" class="btn-secondary w-full py-2.5">
            以訪客身分體驗（免登入・唯讀）
          </button>
        </div>

        <p class="text-xs text-slate-500 text-center">
          依專案章程 A7 規範，系統僅記錄去識別化操作代碼，不保存個人隱私資料。
        </p>

        <div id="test-mode-panel" class="hidden pt-4 border-t border-slate-200 space-y-4">
          <div class="flex items-center justify-between">
            <span class="text-xs font-bold text-teal-800">測試帳號模式（開發與展示專用）</span>
            <button id="close-test-mode-btn" type="button" class="btn-secondary text-xs py-1 px-2.5">隱藏測試模式</button>
          </div>

          <div class="space-y-2">
            ${STATE.demoAccounts
              .map(
                (acc) => `
              <div class="flex items-center justify-between gap-2 p-2.5 rounded-md border border-slate-200 bg-slate-50">
                <div>
                  <div class="flex items-center gap-2">
                    <span class="font-semibold text-xs text-slate-900">${esc(roleLabels[acc.role] || acc.role)}</span>
                    <span class="badge badge-ok">${esc(acc.operator_code)}</span>
                  </div>
                  <div class="text-[11px] text-slate-500 mt-0.5 mono">${esc(acc.username)} / ${esc(acc.password)}</div>
                </div>
                <button type="button" class="btn-secondary text-xs py-1 px-2.5 demo-login-btn" data-username="${esc(acc.username)}">
                  以 ${esc(acc.operator_code)} 登入
                </button>
              </div>
            `
              )
              .join("")}
          </div>

          <form id="login-form" class="space-y-2.5 pt-2 border-t border-slate-200">
            <div class="grid grid-cols-2 gap-2.5">
              <input id="login-username" class="field-input text-xs" placeholder="帳號" required />
              <input id="login-password" type="password" class="field-input text-xs" placeholder="密碼" required />
            </div>
            <button id="login-submit-btn" type="submit" class="btn-primary w-full text-xs">帳密登入</button>
          </form>
        </div>
      </div>
    </div>
  `;

  const testPanel = document.getElementById("test-mode-panel");
  document.getElementById("login-logo-trigger").onclick = () => {
    const now = Date.now();
    if (now - lastClickAt > 4000) logoClicks = 0;
    lastClickAt = now;
    logoClicks += 1;
    if (logoClicks === 3 || logoClicks === 4) {
      toast(`再點擊 ${5 - logoClicks} 次開啟測試帳號模式`, "warn");
    } else if (logoClicks >= 5) {
      logoClicks = 0;
      const isHidden = testPanel.classList.contains("hidden");
      testPanel.classList.toggle("hidden", !isHidden);
      if (isHidden) toast("已開啟測試帳號模式");
    }
  };

  document.getElementById("close-test-mode-btn").onclick = () => {
    testPanel.classList.add("hidden");
  };

  document.getElementById("google-login-btn").onclick = async () => {
    const btn = document.getElementById("google-login-btn");
    btn.disabled = true;
    try {
      const idToken = await signInWithGooglePopup();
      const res = await api("/api/auth/firebase", {
        method: "POST",
        body: { id_token: idToken },
      });
      saveSession(res.token, res.user);
      await onSuccess();
    } catch (err) {
      toast(err.message, "error");
      btn.disabled = false;
    }
  };

  document.getElementById("guest-login-btn").onclick = async () => {
    const btn = document.getElementById("guest-login-btn");
    btn.disabled = true;
    try {
      const res = await api("/api/auth/guest", { method: "POST", body: {} });
      saveSession(res.token, res.user);
      await onSuccess();
    } catch (err) {
      toast(err.message, "error");
      btn.disabled = false;
    }
  };

  document.getElementById("login-form").onsubmit = async (e) => {
    e.preventDefault();
    const btn = document.getElementById("login-submit-btn");
    btn.disabled = true;
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        body: {
          username: document.getElementById("login-username").value.trim(),
          password: document.getElementById("login-password").value,
        },
      });
      saveSession(res.token, res.user);
      await onSuccess();
    } catch (err) {
      toast(err.message, "error");
      btn.disabled = false;
    }
  };

  document.querySelectorAll(".demo-login-btn").forEach((btn) => {
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        const res = await api("/api/auth/login", {
          method: "POST",
          body: { demo_username: btn.dataset.username },
        });
        saveSession(res.token, res.user);
        await onSuccess();
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
      }
    };
  });
}
