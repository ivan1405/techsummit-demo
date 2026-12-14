let dataRole = localStorage.getItem("dataRole") || "reader";
export const getRole = () => dataRole;
export const setRole = (role) => {
  dataRole = role;
  localStorage.setItem("dataRole", role);
};

async function request(path, options = {}) {
  const res = await fetch(path, { ...options, headers: { ...options.headers, "X-Data-Role": dataRole } });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
  return body;
}

const post = (path, body) =>
  request(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  health: () => request("/api/health"),
  chat: (messages) =>
    request("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages }),
    }),
  lineage: () => request("/api/lineage"),
  columnLineage: (dataset, column) =>
    request(`/api/lineage/column?dataset=${encodeURIComponent(dataset)}&column=${encodeURIComponent(column)}`),
  quality: () => request("/api/quality"),
  suggestExpenseMapping: (local_account) => post("/api/expense/suggestions", { local_account }),
  changeExpenseMapping: (action, expected_version, local_account, account) =>
    post("/api/expense/mappings", { action, expected_version, local_account, account }),
  reviewExpenseReconciliation: (action, period, branch_code, reason) =>
    post("/api/expense/reconciliation-review", { action, period, branch_code, reason }),
  expenseTrialBalance: (action, content) => post("/api/expense/trial-balance", { action, content }),
  changeMapping: (action, expected_version) => post("/api/insurance/mappings", { action, expected_version }),
  dictionary: () => request("/api/dictionary"),
  query: (sql, max_rows) => post("/api/query", { sql, max_rows }),
  contracts: () => request("/api/contracts"),
  runs: (limit = 20) => request(`/api/runs?limit=${limit}`),
  runDiff: (runId, base) =>
    request(`/api/runs/diff?run_id=${encodeURIComponent(runId)}&base=${encodeURIComponent(base)}`),
  runPipeline: () => post("/api/runs", {}),
  schedule: () => request("/api/schedule"),
  setSchedule: ({ enabled, interval_minutes }) =>
    request("/api/schedule", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled, interval_minutes }),
    }),
  arrivals: () => request("/api/arrivals"),
  delaySource: (source, minutes) => post(`/api/arrivals/${encodeURIComponent(source)}/late`, { minutes }),
  deliverSource: (source) => request(`/api/arrivals/${encodeURIComponent(source)}/late`, { method: "DELETE" }),
  alerts: () => request("/api/alerts"),
  stageSource: (source) => post("/api/sources", source),
  suggestLinks: (name) => post("/api/sources/suggest", { name }),
  validateLinks: (name, links, feed) => post("/api/sources/validate", { name, links, feed }),
  acceptSource: (source) => post("/api/sources/accept", source),
  plan: (name, links, feed) => post("/api/sources/plan", { name, links, feed }),
  publishPlan: (name, links, feed) => post("/api/sources/plan/publish", { name, links, feed }),
  confluenceStatus: () => request("/api/confluence/status"),
  confluenceSearch: (q, label) =>
    request(`/api/confluence/search?q=${encodeURIComponent(q)}&label=${encodeURIComponent(label)}`),
  confluencePage: (id) => request(`/api/confluence/pages/${encodeURIComponent(id)}`),
  connections: () => request("/api/connections"),
  saveConnection: (conn) => post("/api/connections", conn),
  deleteConnection: (name) => request(`/api/connections/${encodeURIComponent(name)}`, { method: "DELETE" }),
  connectionSchema: (name) => request(`/api/connections/${encodeURIComponent(name)}/schema`),
  registeredSources: () => request("/api/sources/registered"),
  removeSource: (name) => request(`/api/sources/registered/${encodeURIComponent(name)}`, { method: "DELETE" }),
  impact: (changes) =>
    request("/api/impact", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ changes }),
    }),
};
