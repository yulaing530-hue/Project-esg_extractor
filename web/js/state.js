export const STATE = {
  token: localStorage.getItem("esg_token") || "",
  user: JSON.parse(localStorage.getItem("esg_user") || "null"),
  meta: null,
  demoAccounts: [],
  activeView: "compare",
  shellMounted: false,
  apiKeySession: sessionStorage.getItem("esg_api_key") || "",
  modelSession: sessionStorage.getItem("esg_model") || "",
  selectedSectors: [],
  compareState: { search: "", sortKey: "emissions_tonnes", sortDir: "desc", logScale: false, latestOnly: true },
  sandboxState: { rate: 300, plan: "general", minRe: 20, radarCompanies: [] },
  comparisonRows: null,
  queryFilter: { company: "" },
  qaCompany: "",
  queryRows: [],
  lastIngest: null,
  engineerData: { tasks: [], indicators: [], rules: [], showAll: false, selectedId: null, pageText: "", previewPage: 1, previewTab: "image", suggestedRule: null },
  auditData: { summary: null, sampled: [], records: [], logs: [] },
  qaHistory: [],
  charts: [],
};

export const PALETTE = ["#0F766E", "#D97706", "#2563EB", "#E11D48", "#7C3AED", "#0284C7", "#15803D", "#64748B"];

export const ICONS = {
  compare: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/></svg>`,
  sandbox: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v20"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>`,
  bills: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 2v20l3-2 3 2 3-2 3 2 3-2 3 2V2z"/><path d="M8 7h8"/><path d="M8 11h8"/><path d="M8 15h5"/></svg>`,
  qa: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`,
  upload: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>`,
  query: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>`,
  download: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`,
  engineer: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>`,
  rules: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 6h13"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M3 6h.01"/><path d="M3 12h.01"/><path d="M3 18h.01"/></svg>`,
  supervisor: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/><path d="m9 12 2 2 4-4"/></svg>`,
  logs: `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>`,
};

export function saveSession(token, user) {
  STATE.token = token;
  STATE.user = user;
  STATE.comparisonRows = null;
  STATE.shellMounted = false;
  localStorage.setItem("esg_token", token);
  localStorage.setItem("esg_user", JSON.stringify(user));
  if (user.role === "engineer") STATE.activeView = "engineer";
  else if (user.role === "supervisor") STATE.activeView = "supervisor";
  else STATE.activeView = "compare";
}

export function clearSession() {
  STATE.token = "";
  STATE.user = null;
  STATE.comparisonRows = null;
  STATE.queryFilter = { company: "" };
  STATE.qaCompany = "";
  STATE.shellMounted = false;
  localStorage.removeItem("esg_token");
  localStorage.removeItem("esg_user");
}
