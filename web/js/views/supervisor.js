import { STATE } from "../state.js";
import { api, esc, statusBadge, toast } from "../api.js";
import { renderSupervisorCharts } from "../charts.js";

export async function renderSupervisorView() {
  const prevY = window.scrollY;
  const root = document.getElementById("view-root");
  const [dash, recData, usersData] = await Promise.all([
    api("/api/audit/summary"),
    api("/api/audit/records"),
    api("/api/admin/users"),
  ]);
  const accStr = dash.accuracy != null ? `${(dash.accuracy * 100).toFixed(1)}%` : "—";
  const metricNames = STATE.meta?.metric_types || {};
  const usersList = usersData.users || [];
  const roleLabels = STATE.meta?.role_labels || {};

  root.innerHTML = `
    <div class="clean-card p-5 mb-5 flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-xl font-bold text-slate-900">品質審查與管理</h1>
        <p class="text-xs text-slate-500 mt-1">追蹤收錄企業、抽驗正確率與帳號權限</p>
      </div>
      <span class="badge ${dash.g2_audit_ok && dash.g2_companies_ok ? "badge-ok" : "badge-warn"}">
        ${dash.g2_audit_ok && dash.g2_companies_ok ? "品質達標" : "審查進行中"}
      </span>
    </div>

    <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4 mb-5">
      <div class="clean-card p-4"><div class="text-xs text-slate-500">已收錄企業</div><div class="text-2xl font-bold mono mt-1">${dash.companies} 家</div></div>
      <div class="clean-card p-4"><div class="text-xs text-slate-500">報告書總數</div><div class="text-2xl font-bold mono mt-1">${dash.reports} 份</div></div>
      <div class="clean-card p-4"><div class="text-xs text-slate-500">待補正任務</div><div class="text-2xl font-bold mono mt-1">${dash.pending_tasks} 筆</div></div>
      <div class="clean-card p-4"><div class="text-xs text-slate-500">已抽驗筆數</div><div class="text-2xl font-bold mono mt-1">${dash.audited} 筆</div></div>
      <div class="clean-card p-4"><div class="text-xs text-slate-500">抽驗正確率</div><div class="text-2xl font-bold text-teal-700 mono mt-1">${accStr}</div></div>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5 mb-5">
      <div class="clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900 mb-2">各半導體次產業收錄家數</h3>
        <div id="sup-sector-chart" class="h-[240px]"></div>
      </div>
      <div class="clean-card p-5">
        <h3 class="text-sm font-bold text-slate-900 mb-2">指標驗證狀態結構分佈</h3>
        <div id="sup-status-chart" class="h-[240px]"></div>
      </div>
    </div>

    <div class="clean-card p-5 mb-5">
      <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
        <h3 class="text-sm font-bold text-slate-900">隨機抽樣核對</h3>
        <div class="flex items-center gap-2">
          <input id="sample-n" type="number" class="field-input mono w-24" value="5" min="1" max="50" />
          <button id="sample-btn" class="btn-primary">隨機抽樣</button>
        </div>
      </div>
      <div id="sample-list" class="space-y-3">
        ${
          !STATE.auditData.sampled.length
            ? `<div class="text-xs text-slate-500 py-2">點擊右上角「隨機抽樣」抽取待核對指標</div>`
            : STATE.auditData.sampled
                .map(
                  (m) => `
          <div class="p-4 rounded-md border border-slate-200 bg-slate-50 flex flex-wrap items-center justify-between gap-3">
            <div>
              <div class="text-sm font-bold text-slate-900">#${m.metric_id} · ${esc(m.company_name)} (${m.year}) · ${esc(metricNames[m.metric_type])}：<span class="mono text-teal-800">${esc(m.value)}</span></div>
              <div class="text-xs text-slate-500 mt-1">來源頁碼：${m.page_num || "—"} ｜ 佐證：${esc(m.evidence || "—")}</div>
            </div>
            <div class="flex items-center gap-2">
              <button class="btn-secondary text-xs audit-submit-btn" data-id="${m.metric_id}" data-res="PASS">正確</button>
              <button class="btn-secondary text-xs text-rose-700 audit-submit-btn" data-id="${m.metric_id}" data-res="FAIL">錯誤</button>
            </div>
          </div>
        `
                )
                .join("")
        }
      </div>
    </div>

    <div class="clean-card overflow-hidden mb-5">
      <div class="px-5 py-3.5 border-b border-slate-200 text-sm font-bold text-slate-900">抽驗歷史紀錄</div>
      <div class="overflow-x-auto">
        <table class="data-table">
          <thead><tr><th>ID</th><th>企業</th><th>指標</th><th>數值</th><th>結果</th><th>抽驗者</th><th>備註</th></tr></thead>
          <tbody>
            ${(recData.records || [])
              .slice(0, 30)
              .map(
                (r) => `
              <tr>
                <td class="mono text-xs">#${r.audit_id}</td>
                <td class="font-semibold">${esc(r.company_name)}</td>
                <td>${esc(metricNames[r.metric_type] || r.metric_type)}</td>
                <td class="mono">${esc(r.value)}</td>
                <td>${statusBadge(r.result)}</td>
                <td class="mono text-xs">${esc(r.auditor)}</td>
                <td class="text-xs text-slate-500">${esc(r.notes)}</td>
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
        <h3 class="text-sm font-bold text-slate-900">使用者權限與帳號管理</h3>
        <span class="text-xs text-slate-500 mono">共 ${usersList.length} 名帳號</span>
      </div>
      <div class="overflow-x-auto">
        <table class="data-table">
          <thead><tr><th>ID</th><th>操作代碼</th><th>顯示名稱</th><th>角色</th><th>狀態</th><th>管理操作</th></tr></thead>
          <tbody>
            ${usersList
              .map((u) => {
                const locked = u.operator_code === "SUP-01" || u.user_id === STATE.user?.user_id;
                return `
                <tr>
                  <td class="mono text-xs">#${u.user_id}</td>
                  <td><span class="badge badge-ok">${esc(u.operator_code)}</span></td>
                  <td class="text-xs font-semibold">${esc(u.display_label)}</td>
                  <td>
                    <select class="field-input text-xs user-role-select" data-id="${u.user_id}" ${locked ? "disabled" : ""}>
                      ${["student", "researcher", "engineer", "supervisor"]
                        .map((r) => `<option value="${r}" ${u.role === r ? "selected" : ""}>${esc(roleLabels[r] || r)}</option>`)
                        .join("")}
                    </select>
                  </td>
                  <td>${u.is_active ? `<span class="badge badge-ok">啟用中</span>` : `<span class="badge badge-danger">已停用</span>`}</td>
                  <td>
                    <button class="btn-secondary text-xs py-1 px-2.5 user-toggle-btn" data-id="${u.user_id}" data-active="${u.is_active ? 1 : 0}" ${locked ? "disabled" : ""}>
                      ${u.is_active ? "停用帳號" : "重新啟用"}
                    </button>
                  </td>
                </tr>
              `;
              })
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  renderSupervisorCharts(dash);

  document.getElementById("sample-btn").onclick = async () => {
    const btn = document.getElementById("sample-btn");
    btn.disabled = true;
    try {
      const n = Number(document.getElementById("sample-n").value || 5);
      const res = await api("/api/audit/sample", { method: "POST", body: { n } });
      STATE.auditData.sampled = res.items || [];
      renderSupervisorView();
    } catch (err) {
      toast(err.message, "error");
      btn.disabled = false;
    }
  };

  document.querySelectorAll(".audit-submit-btn").forEach((btn) => {
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await api("/api/audit/submit", {
          method: "POST",
          body: { indicator_id: Number(btn.dataset.id), result: btn.dataset.res, notes: "Web 抽驗核對" },
        });
        toast(`#${btn.dataset.id} 抽驗結果已記錄（${btn.dataset.res === "PASS" ? "正確" : "錯誤"}）`);
        STATE.auditData.sampled = STATE.auditData.sampled.filter((x) => x.metric_id !== Number(btn.dataset.id));
        renderSupervisorView();
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
      }
    };
  });

  document.querySelectorAll(".user-role-select").forEach((sel) => {
    sel.onchange = async () => {
      sel.disabled = true;
      try {
        await api("/api/admin/users/update", {
          method: "POST",
          body: { user_id: Number(sel.dataset.id), role: sel.value },
        });
        toast("已更新使用者角色");
        renderSupervisorView();
      } catch (err) {
        toast(err.message, "error");
        sel.disabled = false;
      }
    };
  });

  document.querySelectorAll(".user-toggle-btn").forEach((btn) => {
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await api("/api/admin/users/update", {
          method: "POST",
          body: { user_id: Number(btn.dataset.id), is_active: btn.dataset.active !== "1" },
        });
        toast("已更新帳號狀態");
        renderSupervisorView();
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
      }
    };
  });
  window.scrollTo(0, prevY);
}

export async function renderLogsView() {
  const root = document.getElementById("view-root");
  const data = await api("/api/audit/logs");
  const logs = data.logs || [];
  const roleLabels = STATE.meta?.role_labels || {};
  root.innerHTML = `
    <div class="clean-card p-5 mb-5">
      <h1 class="text-xl font-bold text-slate-900">操作紀錄</h1>
      <p class="text-xs text-slate-500 mt-1">檢視系統近期操作紀錄</p>
    </div>
    <div class="clean-card overflow-hidden">
      <table class="data-table">
        <thead><tr><th>ID</th><th>操作代碼</th><th>角色</th><th>動作</th><th>明細</th><th>時間</th></tr></thead>
        <tbody>
          ${logs
            .map(
              (l) => `
            <tr>
              <td class="mono text-xs">#${l.log_id}</td>
              <td><span class="badge badge-ok">${esc(l.operator_code)}</span></td>
              <td class="text-xs">${esc(roleLabels[l.role] || l.role)}</td>
              <td class="mono text-xs font-semibold">${esc(l.action)}</td>
              <td class="text-xs text-slate-600">${esc(l.detail)}</td>
              <td class="mono text-xs text-slate-500 whitespace-nowrap">${esc(l.created_at)}</td>
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}
