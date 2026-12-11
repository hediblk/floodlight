import { API, CLERK_DEV_KEY, CLERK_KEY, CLERK_SCRIPT } from "./ask-config.js";

const SESSION = "floodlight.ask.session";
const query = new URLSearchParams(location.search);
const local = ["localhost", "127.0.0.1"].includes(location.hostname);
export const preview = local && query.get("ask") === "1";
export const stub = preview && query.get("askStub") === "1";
const localClerk = preview && !stub && query.get("askClerk") === "1";
export const hosted = (!local && Boolean(CLERK_KEY)) || localClerk;
export const development = preview && !stub && !localClerk;
const endpoint = preview && !stub ? "http://localhost:8787" : API;
const signedOut = () => Object.assign(new Error(), { code: "signed_out" });
let clerk;
let signIn;
const stay = () => {}; // A sign-out callback keeps Clerk from navigating away.

function loadClerk() {
  clerk ||= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = CLERK_SCRIPT;
    script.crossOrigin = "anonymous";
    script.dataset.clerkPublishableKey = localClerk ? CLERK_DEV_KEY : CLERK_KEY;
    script.onload = resolve;
    script.onerror = reject;
    document.head.append(script);
  }).then(async () => {
    await window.Clerk.load();
    return window.Clerk;
  });
  clerk.catch(() => { clerk = null; });
  return clerk;
}

function readSession() {
  try { return JSON.parse(localStorage.getItem(SESSION)); } catch { return null; }
}

async function savedSession() {
  if (stub) return query.get("askGuest") === "1" ? null : { access_token: "stub" };
  const saved = readSession();
  if (development) return saved?.development ? saved : null;
  if (!hosted || !saved) return null;
  try {
    const Clerk = saved.clerk && await loadClerk();
    if (Clerk?.user) return { clerk: true, user: { id: Clerk.user.id } };
  } catch { return null; }
  try { localStorage.removeItem(SESSION); } catch { /* Nothing to forget. */ }
  return null;
}

export let session = await savedSession();

export function setSession(value) {
  session = value;
  if (!stub) {
    try {
      if (value) localStorage.setItem(SESSION, JSON.stringify(value));
      else localStorage.removeItem(SESSION);
    } catch { /* The current page can still use the session. */ }
  }
}

function transport(url, options) {
  if (stub) return import("./ask-stub.js").then(({ stubFetch }) => stubFetch(url, options));
  return fetch(url, options);
}

async function failure(response) {
  const data = await response.json().catch(() => ({}));
  const code = typeof data.error === "string" ? data.error : data.error_code || data.code;
  return Object.assign(new Error(data.message || data.msg || ""), { code, status: response.status });
}

async function stubAuth(path, body) {
  const response = await transport(`/auth/${path}`, { method: "POST", body: JSON.stringify(body) });
  if (!response.ok) throw await failure(response);
  return response.json();
}

// Clerk API errors carry a status and codes; network failures carry neither.
async function clerkCall(action) {
  try {
    return await action();
  } catch (error) {
    const first = error?.errors?.[0];
    if (!first) throw new Error();
    const status = first.code === "form_identifier_not_found" ? 422 : error.status || 400;
    throw Object.assign(new Error(`${first.code} ${first.longMessage || ""}`), { code: first.code, status });
  }
}

export async function sendCode(email) {
  if (stub) return stubAuth("otp", { email });
  const Clerk = await loadClerk().catch(() => { throw new Error(); });
  await clerkCall(async () => {
    if (Clerk.session) await Clerk.signOut(stay);
    signIn = await Clerk.client.signIn.create({ identifier: email });
    const factor = signIn.supportedFirstFactors?.find((item) => item.strategy === "email_code");
    if (!factor) throw { status: 422, errors: [{ code: "form_identifier_not_found" }] };
    await signIn.prepareFirstFactor({ strategy: "email_code", emailAddressId: factor.emailAddressId });
  });
}

export async function verifyCode(email, code) {
  if (stub) return stubAuth("verify", { email, token: code });
  const Clerk = await loadClerk().catch(() => { throw new Error(); });
  return clerkCall(async () => {
    const result = await signIn.attemptFirstFactor({ strategy: "email_code", code });
    if (result.status !== "complete") throw { status: 403, errors: [{ code: result.status }] };
    await Clerk.setActive({ session: result.createdSessionId });
    return { clerk: true, user: { id: Clerk.user.id } };
  });
}

export function signOut() {
  if (hosted && !stub) loadClerk().then((Clerk) => Clerk.signOut(stay)).catch(() => {});
}

async function token(fresh) {
  if (!session?.clerk) return session.access_token;
  const Clerk = await loadClerk().catch(() => { throw new Error(); });
  const value = Clerk.session && await Clerk.session.getToken(fresh ? { skipCache: true } : undefined);
  if (!value) throw signedOut();
  return value;
}

export async function request(path, { body, signal }) {
  if (!session) throw signedOut();
  const send = (value) => transport(endpoint + path, {
    method: body ? "POST" : "GET",
    headers: { Authorization: `Bearer ${value}`, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body && JSON.stringify(body), signal: AbortSignal.any([signal, AbortSignal.timeout(120000)]),
  });
  let response = await send(await token());
  if (response.status === 401) {
    if (!session.clerk) throw signedOut();
    response = await send(await token(true));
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
