// Thin client for both services. Paths go through the nginx prefixes /api/control and /api/data.
const CONTROL = "/api/control";
const DATA = "/api/data";

async function call(base, path, { method = "GET", token, body } = {}) {
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  try {
    const response = await fetch(`${base}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await response.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    return { ok: response.ok, status: response.status, data };
  } catch (error) {
    return { ok: false, status: 0, data: { detail: "service unreachable" } };
  }
}

export const control = {
  login: (user_id) => call(CONTROL, "/v1/auth/login", { method: "POST", body: { user_id } }),
  repos: (token) => call(CONTROL, "/v1/repos", { token }),
  policy: (token) => call(CONTROL, "/v1/access/policy", { token }),
  matrix: (token) => call(CONTROL, "/v1/access/matrix", { token }),
  grant: (token, repo, subject_id) => call(CONTROL, `/v1/repos/${repo}/grants`, { method: "POST", token, body: { subject_id } }),
  removeGrant: (token, repo, subject) => call(CONTROL, `/v1/repos/${repo}/grants/${subject}`, { method: "DELETE", token }),
  revoke: (token, subject, reason) => call(CONTROL, `/v1/subjects/${subject}/revoke`, { method: "POST", token, body: { reason } }),
  restore: (token, subject) => call(CONTROL, `/v1/subjects/${subject}/revoke`, { method: "DELETE", token }),
  audit: (token) => call(CONTROL, "/v1/audit/events?limit=100", { token }),
  openapi: () => call(CONTROL, "/openapi.json"),
  health: () => call(CONTROL, "/health"),
};

export const data = {
  query: (token, question) => call(DATA, "/v1/query", { method: "POST", token, body: { question, top_k: 5 } }),
  indexStatus: (token) => call(DATA, "/v1/index/status", { token }),
  indexRuns: (token) => call(DATA, "/v1/index/runs?limit=20", { token }),
  runIndex: (token, repo, mode) => call(DATA, `/v1/repos/${repo}/index`, { method: "POST", token, body: { mode } }),
  deleteIndex: (token, repo) => call(DATA, `/v1/repos/${repo}/index`, { method: "DELETE", token }),
  findings: (token) => call(DATA, "/v1/secret-findings", { token }),
  deployments: (token) => call(DATA, "/v1/deployments", { token }),
  series: (token, service, environment) =>
    call(DATA, `/v1/telemetry/series?service=${service}&environment=${environment}`, { token }),
  contractDiff: (token, service, from, to) =>
    call(DATA, `/v1/contracts/diff?service=${service}&from_version=${from}&to_version=${to}`, { token }),
  openapi: () => call(DATA, "/openapi.json"),
  health: () => call(DATA, "/health"),
};
