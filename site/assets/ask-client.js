import { API, SUPABASE_URL, SUPABASE_KEY } from "./ask-config.js";

const SESSION = "floodlight.ask.session";
const query = new URLSearchParams(location.search);
const local = ["localhost", "127.0.0.1"].includes(location.hostname);
export const preview = local && query.get("ask") === "1";
export const stub = preview && query.get("askStub") === "1";
export const hosted = !local && Boolean(SUPABASE_URL && SUPABASE_KEY);
export const development = preview && !stub;
const endpoint = development ? "http://localhost:8787" : API;

function readSession() {
  try {
    const saved = JSON.parse(localStorage.getItem(SESSION));
    return saved?.access_token ? saved : null;
  } catch { return null; }
}

function savedSession() {
  if (stub) return query.get("askGuest") === "1" ? null : { access_token: "stub" };
  const saved = readSession();
  if (saved?.development) return development ? saved : null;
  return hosted ? saved : null;
}

export let session = savedSession();
let timer;
let refreshing;

export function setSession(value) {
  session = value;
  if (!stub) {
    try {
      if (value) localStorage.setItem(SESSION, JSON.stringify(value));
      else localStorage.removeItem(SESSION);
    } catch { /* The current page can still use the session. */ }
  }
  scheduleRefresh();
}

function scheduleRefresh() {
  clearTimeout(timer);
  if (session?.refresh_token && session.expires_at) {
    timer = setTimeout(() => refresh(session.access_token).catch(() => {}),
      Math.max(1000, session.expires_at * 1000 - Date.now() - 60000));
  }
}

scheduleRefresh();

function transport(url, options) {
  if (stub) return import("./ask-stub.js").then(({ stubFetch }) => stubFetch(url, options));
  return fetch(url, options);
}

async function failure(response) {
  const data = await response.json().catch(() => ({}));
  const code = typeof data.error === "string" ? data.error : data.error_code || data.code;
  return Object.assign(new Error(data.message || data.msg || ""), { code, status: response.status });
}

export async function auth(path, body, token) {
  const response = await transport(`${SUPABASE_URL}/auth/v1/${path}`, {
    method: "POST",
    headers: {
      apikey: SUPABASE_KEY,
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(20000),
  });
  if (!response.ok) throw await failure(response);
  return response.status === 204 ? null : response.json();
}

async function refresh(rejected) {
  if (session?.access_token && session.access_token !== rejected) return session.access_token;
  if (!session?.refresh_token) throw Object.assign(new Error(), { code: "signed_out" });
  const renew = async () => {
    const original = session;
    if (!original?.refresh_token) throw Object.assign(new Error(), { code: "signed_out" });
    const saved = savedSession();
    if (saved && saved.access_token !== rejected) {
      session = saved;
      scheduleRefresh();
      return saved.access_token;
    }
    try {
      const renewed = await auth("token?grant_type=refresh_token", { refresh_token: original.refresh_token });
      if (session !== original) return session?.access_token;
      setSession(renewed);
      return renewed.access_token;
    } catch (error) {
      if (error.status === 400 || error.status === 401 || error.status === 403) error.code = "signed_out";
      throw error;
    }
  };
  refreshing ||= (navigator.locks ? navigator.locks.request(SESSION, renew) : renew())
    .finally(() => { refreshing = null; });
  return refreshing;
}

export async function request(path, { body, signal }) {
  if (!session) throw Object.assign(new Error(), { code: "signed_out" });
  const send = (token) => transport(endpoint + path, {
    method: body ? "POST" : "GET",
    headers: { Authorization: `Bearer ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body && JSON.stringify(body), signal: AbortSignal.any([signal, AbortSignal.timeout(120000)]),
  });
  let token = session.access_token;
  if (session.refresh_token && session.expires_at * 1000 - Date.now() < 60000) token = await refresh(token);
  let response = await send(token);
  if (response.status === 401) {
    token = await refresh(token);
    response = await send(token);
  }
  if (!response.ok) throw await failure(response);
  return response;
}

export async function health() {
  const response = await transport(endpoint + "/health", { signal: AbortSignal.timeout(90000) });
  if (!response.ok) throw new Error();
}

export async function readAnswer(response, onStatus) {
  if (!response.headers.get("content-type")?.includes("text/event-stream")) throw new Error();
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) throw new Error("The answer stream ended early.");
      buffer += value;
      const events = buffer.split(/\r?\n\r?\n/);
      buffer = events.pop();
      for (const event of events) {
        const lines = event.split(/\r?\n/);
        const type = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
        if (!["status", "answer", "error"].includes(type)) continue;
        const payload = JSON.parse(lines.filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart()).join("\n"));
        if (type === "answer") return payload;
        if (type === "error") throw Object.assign(new Error(payload.message), { code: payload.error });
        onStatus(payload.text);
      }
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}
