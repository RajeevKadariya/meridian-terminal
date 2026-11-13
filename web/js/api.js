// Thin fetch wrapper. No dependencies, no build step.
const TOKEN_KEY = "meridian.api_token";

function token() {
  try { return localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; }
}

export function setToken(value) {
  try {
    if (value) localStorage.setItem(TOKEN_KEY, value);
    else localStorage.removeItem(TOKEN_KEY);
  } catch { /* storage may be disabled */ }
}

async function request(path, options = {}) {
  const headers = { Accept: "application/json", ...(options.headers || {}) };
  const t = token();
  if (t) headers["x-api-token"] = t;
  if (options.body !== undefined && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch (networkError) {
    const err = new Error("Cannot reach the Meridian API. Is the server running?");
    err.cause = networkError;
    throw err;
  }
  const text = await response.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch { data = { raw: text }; }
  }
  if (!response.ok) {
    const detail = (data && (data.detail || data.error)) || response.statusText || "Request failed";
    const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    err.status = response.status;
    err.data = data;
    throw err;
  }
  return data;
}

export const api = {
  get(path) { return request(path); },
  post(path, body) { return request(path, { method: "POST", body: JSON.stringify(body ?? {}) }); },
  del(path) { return request(path, { method: "DELETE" }); },
  setToken,
  token,
};
