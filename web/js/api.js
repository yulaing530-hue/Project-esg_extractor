import { STATE, clearSession } from "./state.js";

export function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function toast(message, type = "ok") {
  const root = document.getElementById("toast-root");
  if (!root) return;
  root.querySelectorAll(`[data-toast-type="${type}"]`).forEach((n) => n.remove());
  while (root.children.length >= 2) {
    root.firstElementChild.remove();
  }
  const el = document.createElement("div");
  el.dataset.toastType = type;
  const cls =
    type === "error"
      ? "bg-white border-rose-300 text-rose-800"
      : type === "warn"
      ? "bg-white border-amber-300 text-amber-800"
      : "bg-white border-teal-300 text-teal-900";
  el.className = `px-4 py-3 rounded-lg border shadow-md text-sm font-medium ${cls}`;
  el.textContent = message;
  root.appendChild(el);
  setTimeout(() => el.remove(), 2600);
}

export async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (STATE.token) headers["X-Auth-Token"] = STATE.token;
  let body = opts.body;
  if (body && typeof body === "object" && !(body instanceof FormData) && !(body instanceof Blob) && !(body instanceof ArrayBuffer)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const resp = await fetch(path, { ...opts, body, headers });
  const contentType = resp.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await resp.json() : await resp.text();
  if (!resp.ok) {
    if (resp.status === 401 && STATE.token) {
      const hadUser = Boolean(STATE.user);
      clearSession();
      if (hadUser) {
        window.dispatchEvent(new CustomEvent("esg:session-expired"));
      }
    }
    const err = new Error((data && data.error) || `HTTP ${resp.status}`);
    err.status = resp.status;
    throw err;
  }
  return data;
}

export async function downloadBlob(path, fallbackFilename) {
  const headers = {};
  if (STATE.token) headers["X-Auth-Token"] = STATE.token;
  const resp = await fetch(path, { headers });
  if (!resp.ok) {
    let errMsg = `HTTP ${resp.status}`;
    try {
      const j = await resp.json();
      if (j.error) errMsg = j.error;
    } catch {}
    throw new Error(errMsg);
  }
  const disp = resp.headers.get("content-disposition") || "";
  const match = disp.match(/filename="([^"]+)"/);
  const filename = match ? match[1] : fallbackFilename;
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function fetchImageObjectUrl(path) {
  const headers = {};
  if (STATE.token) headers["X-Auth-Token"] = STATE.token;
  const resp = await fetch(path, { headers });
  if (!resp.ok) {
    let errMsg = `HTTP ${resp.status}`;
    try {
      const j = await resp.json();
      if (j.error) errMsg = j.error;
    } catch {}
    throw new Error(errMsg);
  }
  const blob = await resp.blob();
  return URL.createObjectURL(blob);
}

export function statusBadge(status) {
  const label = (STATE.meta?.status_labels || {})[status] || status;
  if (status === "VALIDATED" || status === "COMPLETED" || status === "RESOLVED" || status === "PASS") {
    return `<span class="badge badge-ok">${esc(label)}</span>`;
  }
  if (status === "NEEDS_REVIEW" || status === "OPEN" || status === "WARNING") {
    return `<span class="badge badge-warn">${esc(label)}</span>`;
  }
  if (status === "FAILED" || status === "FAIL") {
    return `<span class="badge badge-danger">${esc(label)}</span>`;
  }
  return `<span class="badge badge-neutral">${esc(label)}</span>`;
}
