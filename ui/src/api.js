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
  if (path !== "/api/health" && body.llm_status) {
    window.dispatchEvent(new CustomEvent("llm-status", { detail: body.llm_status }));
  }
  return body;
}

const post = (path, body) =>
  request(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  health: () => request("/api/health"),
  chat: (messages, signal) =>
    request("/api/chat", {
      method: "POST",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages }),
    }),
  lineage: () => request("/api/lineage"),
  columnLineage: (dataset, column) =>
    request(`/api/lineage/column?dataset=${encodeURIComponent(dataset)}&column=${encodeURIComponent(column)}`),
  quality: () => request("/api/quality"),
  suggestAbryMapping: (agency_id, local_account) => post("/api/abry/suggestions", { agency_id, local_account }),
  changeAbryMapping: (action, expected_version, agency_id, local_account, account, approver) =>
    post("/api/abry/mapping", { action, expected_version, agency_id, local_account, account, approver }),
  departmentDecision: (action, expected_version, agency_id, rule_id, approver) =>
    post("/api/abry/department", { action, expected_version, agency_id, rule_id, approver }),
  draftCommentary: (agency_id, account) => post("/api/abry/commentary/draft", { agency_id, account }),
  saveCommentary: (action, agency_id, account, approver, commentary) =>
    post("/api/abry/commentary", { action, agency_id, account, approver, commentary }),
  historyPackage: async () => {
    const res = await fetch("/api/abry/history", { headers: { "X-Data-Role": dataRole } });
    if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`);
    return res.blob();
  },
  reviewAbryHeatmap: (action, agency_id, account, reason) =>
    post("/api/abry/heatmap-review", { action, agency_id, account, reason }),
  abryCrosswalk: (action, content) => post("/api/abry/crosswalk", { action, content }),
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
