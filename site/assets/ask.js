import { $, clubCrest, esc, utcDate } from "./core.js";
import { timeSeriesChart, watchChart } from "./charts.js";

const API = "https://floodlight-ask.onrender.com";
const CLERK_KEY = "pk_live_Y2xlcmsuZmxvb2RsaWdodHN0YXRzLmNvbSQ";
const CLERK_DEV_KEY = "pk_test_ZmFzdC1nYW5uZXQtMjg1Ni5jbGVyay5hY2NvdW50cy5kZXYk";
const CLERK_SCRIPT = "https://cdn.jsdelivr.net/npm/@clerk/clerk-js@6.46.3/dist/clerk.browser.js";
const SESSION = "floodlight.ask.session", CONV_ID = "floodlight.ask.conversation", MAX_Q = 5;

const q = new URLSearchParams(location.search);
const local = ["localhost", "127.0.0.1"].includes(location.hostname);
const preview = local && q.get("ask") === "1", localClerk = preview && q.get("askClerk") === "1";
const hosted = (!local && Boolean(CLERK_KEY)) || localClerk, dev = preview && !localClerk;
const endpoint = preview ? "http://localhost:8787" : API;
const signedOut = () => Object.assign(new Error(), { code: "signed_out" });
const stay = () => {};
let clerk, signIn;

function loadClerk() {
  clerk ||= new Promise((ok, fail) => {
    const s = document.createElement("script");
    s.src = CLERK_SCRIPT; s.crossOrigin = "anonymous";
    s.dataset.clerkPublishableKey = localClerk ? CLERK_DEV_KEY : CLERK_KEY;
    s.onload = ok; s.onerror = fail; document.head.append(s);
  }).then(async () => { await window.Clerk.load(); return window.Clerk; });
  clerk.catch(() => { clerk = null; });
  return clerk;
}
async function savedSession() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(SESSION)); } catch {}
  if (dev) return saved?.development ? saved : null;
  if (!hosted || !saved) return null;
  try { const C = saved.clerk && await loadClerk(); if (C?.user) return { clerk: true, user: { id: C.user.id } }; } catch { return null; }
  try { localStorage.removeItem(SESSION); } catch {}
  return null;
}
let session = await savedSession();
function setSession(v) {
  session = v;
  try { if (v) localStorage.setItem(SESSION, JSON.stringify(v)); else localStorage.removeItem(SESSION); } catch {}
}
async function failure(res) {
  const d = await res.json().catch(() => ({}));
  return Object.assign(new Error(d.message || d.msg || ""), { code: typeof d.error === "string" ? d.error : d.error_code || d.code, status: res.status });
}
async function clerkCall(fn) {
  try { return await fn(); } catch (err) {
    const first = err?.errors?.[0];
    if (!first) throw new Error();
    throw Object.assign(new Error(`${first.code} ${first.longMessage || ""}`), { code: first.code, status: first.code === "form_identifier_not_found" ? 422 : err.status || 400 });
  }
}
async function sendCode(addr) {
  const C = await loadClerk().catch(() => { throw new Error(); });
  await clerkCall(async () => {
    if (C.session) await C.signOut(stay);
    signIn = await C.client.signIn.create({ identifier: addr });
    const f = signIn.supportedFirstFactors?.find((x) => x.strategy === "email_code");
    if (!f) throw { status: 422, errors: [{ code: "form_identifier_not_found" }] };
    await signIn.prepareFirstFactor({ strategy: "email_code", emailAddressId: f.emailAddressId });
  });
}
async function verifyCode(code) {
  const C = await loadClerk().catch(() => { throw new Error(); });
  return clerkCall(async () => {
    const res = await signIn.attemptFirstFactor({ strategy: "email_code", code });
    if (res.status !== "complete") throw { status: 403, errors: [{ code: res.status }] };
    await C.setActive({ session: res.createdSessionId });
    return { clerk: true, user: { id: C.user.id } };
  });
}
async function getToken(fresh) {
  if (!session?.clerk) return session.access_token;
  const C = await loadClerk().catch(() => { throw new Error(); });
  const v = C.session && await C.session.getToken(fresh ? { skipCache: true } : undefined);
  if (!v) throw signedOut();
  return v;
}
async function request(path, { body, signal }) {
  if (!session) throw signedOut();
  const send = (tok) => fetch(endpoint + path, {
    method: body ? "POST" : "GET",
    headers: { Authorization: `Bearer ${tok}`, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body && JSON.stringify(body), signal: AbortSignal.any([signal, AbortSignal.timeout(120000)]),
  });
  let res = await send(await getToken());
  if (res.status === 401) { if (!session.clerk) throw signedOut(); res = await send(await getToken(true)); }
  if (!res.ok) throw await failure(res);
  return res;
}
async function readAnswer(res, onStatus) {
  if (!res.headers.get("content-type")?.includes("text/event-stream")) throw new Error();
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) throw new Error("The answer stream ended early.");
      buf += value;
      const evs = buf.split(/\r?\n\r?\n/); buf = evs.pop();
      for (const ev of evs) {
        const lines = ev.split(/\r?\n/), type = lines.find((l) => l.startsWith("event:"))?.slice(6).trim();
        if (!["status", "answer", "error"].includes(type)) continue;
        const payload = JSON.parse(lines.filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n"));
        if (type === "answer") return payload;
        if (type === "error") throw Object.assign(new Error(payload.message), { code: payload.error });
        onStatus(payload.text);
      }
    }
  } finally { reader.cancel().catch(() => {}); }
}

const shownVal = (v, unit) => `${Math.round(v * 10) / 10}${unit}`;
function chartHTML(chart, width) {
  if (!chart) return "";
  let body = "";
  if (chart.type === "bar") {
    const [s] = chart.series;
    body = `<ul class="ask-bars${s.tone === "red" ? " red" : ""}">${chart.x.map((l, i) => `<li><span>${esc(l)}</span><b>${esc(s.display?.[i] ?? shownVal(s.values[i], chart.unit))}</b><i class="meter big"><i style="width:${Math.max(0, Math.min(100, s.values[i]))}%"></i></i></li>`).join("")}</ul>`;
  } else if (chart.type === "line" && chart.x.length >= 2 && chart.series.length) {
    const peak = Math.max(...chart.series.flatMap((s) => s.values.filter((v) => v != null)));
    const top = peak > 50 ? 100 : peak > 25 ? 50 : peak > 10 ? 25 : 10;
    const series = chart.series.map((s) => ({ ...s, now: s.values.findLast((v) => v != null) }));
    const W = Math.round(Math.max(280, width));
    const ts = timeSeriesChart({
      dates: chart.x, series, W, H: Math.round(Math.min(230, Math.max(170, W * 0.5))), pad: { l: 34, r: 8, t: 10, b: 24 },
      top, ticks: top >= 50 ? [0, top / 4, top / 2, (3 * top) / 4, top] : [0, top / 2, top], unit: chart.unit, legend: true,
      formatEnd: (v) => shownVal(v, chart.unit), tipRow: (s, v) => `${esc(s.label)} <b>${shownVal(v, chart.unit)}</b>`,
      aria: `${chart.title} from ${utcDate(chart.x[0])} to ${utcDate(chart.x.at(-1))}: ${series.map((s) => `${s.label} ${shownVal(s.now, chart.unit)} now`).join(", ")}. The evidence table lists the quoted values.`,
    });
    body = `<div class="race-chart">${ts.html}</div>`;
  }
  return body ? `<figure class="ask-chart"${chart.type === "line" ? " data-series" : ""}><figcaption>${esc(chart.title)}</figcaption>${body}${chart.note ? `<p class="ask-chart-note">${esc(chart.note)}</p>` : ""}</figure>` : "";
}

const phone = matchMedia("(max-width: 767px)"), launch = $("ask-launch"), page = document.querySelector(".page");
const bgEls = [document.querySelector(".top"), page, document.querySelector(".foot")];
const panel = document.createElement("aside");
panel.id = "ask-panel"; panel.className = "ask"; panel.hidden = true; panel.setAttribute("aria-labelledby", "ask-title");
panel.innerHTML = `<fieldset class="ask-frame"><legend id="ask-title">Ask</legend>
  <div class="ask-top"><div class="ask-budget" id="ask-budget" role="img"></div><button type="button" class="ask-btn ask-point" id="ask-point" aria-pressed="false">⌖ Point</button><button type="button" class="ask-btn" id="ask-new">New chat</button><button type="button" class="ask-x ask-close" id="ask-close" aria-label="Close panel">×</button></div>
  <div class="ask-auth" id="ask-auth" hidden><form id="ask-auth-form"><label for="ask-credential" id="ask-auth-label"></label><input id="ask-credential" required><div class="ask-auth-actions"><button class="ask-btn" id="ask-auth-submit"></button><button type="button" class="ask-text" id="ask-auth-change" hidden>Use a different email</button></div><p class="ask-fine" id="ask-auth-hint">Accounts are by invitation.</p><p class="ask-error" id="ask-auth-error" role="alert"></p></form></div>
  <div class="ask-chat" id="ask-chat"><div class="ask-ticket" id="ask-ticket"><div class="ask-about">About</div><div class="ask-who" id="ask-who"></div><div class="ask-ticket-actions" id="ask-ticket-actions"><button type="button" class="ask-x" id="ask-jump" aria-label="Go to attached item" title="Go to attached item">↗</button><button type="button" class="ask-x" id="ask-detach" aria-label="Detach subject" title="Detach subject">×</button></div><div class="ask-sub" id="ask-sub"></div></div>
    <div class="ask-thread" id="ask-thread" role="region" aria-label="Conversation" tabindex="0"><div id="ask-turns"></div><div class="ask-working" id="ask-working" role="status" hidden><span class="lamp" aria-hidden="true"></span><span id="ask-status"></span></div><div class="ask-notice" id="ask-notice" hidden><p id="ask-notice-text" role="status"></p><button type="button" class="ask-btn" id="ask-retry">Retry</button></div><div class="ask-fu" id="ask-suggestions"></div></div>
    <form class="ask-in" id="ask-form"><div class="ask-box"><textarea id="ask-question" aria-label="Question" rows="1" maxlength="500"></textarea><button class="ask-send" id="ask-send" aria-label="Send question" title="Send question">↑</button></div><div class="ask-fine" id="ask-fine"></div></form>
    <div class="ask-limit" id="ask-limit" aria-live="polite" hidden></div><p class="ask-fine"><button type="button" class="ask-text" id="ask-sign-out">Sign out</button></p></div>
  <div class="ask-sr" id="ask-announcement" aria-live="polite"></div></fieldset>`;
const pointLabel = Object.assign(document.createElement("div"), { className: "ask-point-label", hidden: true });
pointLabel.setAttribute("aria-hidden", "true");
document.body.append(panel, pointLabel);

const input = $("ask-question"), thread = $("ask-thread");
const TAGS = { exact: "Exact from saved values", method: "Method, not this game's numbers", evidence: "Evidence, not cause" };
const METHODS = ["How does the simulation work?", "What is Elo here?", "Where does the xG come from?"];
const WAKE_MSG = "The service didn't wake. Try again in a minute.";
const today = () => new Date().toISOString().slice(0, 10);

let subject = null, source = null, chosen = false, autoAttach = false, turns = [];
let remaining = { chat: MAX_Q, day: null }, spendLim = "", dayLim = "", opener = null;
let pointing = false, mobileEntry = Boolean(history.state?.askPanel), leaving = false, ready = false;
let waking = null, op = null, restoring = false, pending = null, retry = null, reauth = null, email = "", authShown = false;
let id = (() => { try { return sessionStorage.getItem(CONV_ID); } catch { return null; } })();

function storeId(v) { id = v; try { if (v) sessionStorage.setItem(CONV_ID, v); else sessionStorage.removeItem(CONV_ID); } catch {} }
const readSubject = (el) => (el?.dataset.ask ? JSON.parse(el.dataset.ask) : null);
const subjectKey = (t) => (!t ? "" : [t.kind, t.competition, t.fixture_id, t.club_id, t.metric, t.baseline, t.stage, t.team1_id, t.team2_id].join("/"));
const onPage = (t, el) => el?.getClientRects().length && !el.closest(".ask-match-link") && subjectKey(readSubject(el)) === subjectKey(t);
const findTarget = (t) => (!t ? null : onPage(t, source) ? source : [...page.querySelectorAll("[data-ask]")].find((el) => onPage(t, el)));
const syncAccount = () => { launch.textContent = session ? "Ask" : "Sign in"; document.body.classList.toggle("ask-signed-in", Boolean(session)); };
const focusPanel = () => { const f = authShown ? $("ask-credential") : session ? input : $("ask-retry"); (f.getClientRects().length && !f.disabled ? f : $("ask-close")).focus({ preventScroll: true }); };

function markPage() {
  if (panel.hidden || !session) return;
  if (autoAttach && !restoring && !chosen) {
    const [view, c, f] = location.hash.slice(1).split("/");
    const t = readSubject(view === "match" ? page.querySelector(".mp-hero") : view === "champions-league" ? $("hero") : null);
    if (t && !(t.kind === "match" && (t.competition !== c || String(t.fixture_id) !== f))) return attach(t);
  }
  const target = findTarget(subject), marked = page.querySelector(".ask-attached");
  if (marked !== target) { marked?.classList.remove("ask-attached"); target?.classList.add("ask-attached"); }
  if (pointing) preparePointTargets();
}
const observer = new MutationObserver(markPage);

function layout() {
  const modal = !panel.hidden && phone.matches;
  for (const el of bgEls) el.inert = modal;
  if (modal) { panel.setAttribute("role", "dialog"); panel.setAttribute("aria-modal", "true"); setPoint(false); }
  else { panel.removeAttribute("role"); panel.removeAttribute("aria-modal"); }
  dispatchEvent(new Event("resize"));
}
function open(trigger, attachPage = false, push = true) {
  opener = trigger;
  if (panel.hidden) {
    panel.hidden = false; launch.setAttribute("aria-expanded", "true"); document.body.classList.add("ask-open");
    observer.observe(page, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden", "data-ask"] });
    if (push && phone.matches && !mobileEntry) { history.replaceState({ ...history.state, askPanel: false }, ""); history.pushState({ ...history.state, askPanel: true }, ""); mobileEntry = true; }
    layout();
  }
  if (session) { showChat(); autoAttach = attachPage && !chosen; if (id && !turns.length && !op) restore(); else if (!op) wake(true); markPage(); }
  else showAuth();
  focusPanel();
}
function hide() {
  if (panel.hidden) return;
  panel.hidden = true; autoAttach = false; launch.setAttribute("aria-expanded", "false"); document.body.classList.remove("ask-open");
  observer.disconnect(); setPoint(false); page.querySelector(".ask-attached")?.classList.remove("ask-attached");
  layout(); (opener?.getClientRects().length ? opener : launch).focus({ preventScroll: true });
}
function close(after) {
  if (leaving) return;
  if (!mobileEntry || !history.state?.askPanel) { hide(); after?.(); return; }
  leaving = true; hide(); if (after) addEventListener("popstate", after, { once: true }); history.back();
}
addEventListener("popstate", (e) => {
  const was = mobileEntry; mobileEntry = Boolean(e.state?.askPanel); leaving = false;
  if (was && !mobileEntry) hide(); else if (mobileEntry && panel.hidden) open(launch, false, false);
});
phone.addEventListener("change", layout);
watchChart(() => { if (!panel.hidden && turns.some((t) => t.answer?.chart)) renderTurns(); });

function showChat() { authShown = false; $("ask-title").textContent = "Ask"; $("ask-auth").hidden = true; $("ask-chat").hidden = false; render(); }
function showAuth() {
  authShown = true; $("ask-title").textContent = "Sign in"; $("ask-chat").hidden = true;
  ["budget", "point", "new"].forEach((k) => { $(`ask-${k}`).hidden = true; });
  $("ask-auth").hidden = false;
  const f = $("ask-credential"), code = Boolean(email), avail = hosted || dev;
  f.value = ""; f.hidden = f.disabled = !avail;
  f.type = dev ? "password" : code ? "text" : "email";
  f.inputMode = code ? "numeric" : dev ? "text" : "email";
  f.autocomplete = dev ? "off" : code ? "one-time-code" : "email";
  if (code) { f.pattern = "[0-9]{6,10}"; f.maxLength = 10; } else { f.removeAttribute("pattern"); f.removeAttribute("maxlength"); }
  $("ask-auth-label").hidden = $("ask-auth-submit").hidden = !avail;
  $("ask-auth-label").textContent = dev ? "Development token" : code ? "Email sign-in code" : "Email";
  $("ask-auth-submit").textContent = code || dev ? "Sign in" : "Send code";
  $("ask-auth-change").hidden = !code;
  $("ask-auth-hint").textContent = !avail ? "Sign-in is unavailable." : dev ? "Enter the token for your local Ask service." : code ? `Code sent to ${email.replace(/^(.).*?(@.*)$/, "$1…$2")}` : "Accounts are by invitation.";
  $("ask-auth-error").textContent = reauth ? "Your sign-in expired." : "";
}
$("ask-auth-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("ask-auth-submit"), f = $("ask-credential"), val = f.value.trim();
  if (!val || btn.disabled) return;
  btn.disabled = f.disabled = $("ask-auth-change").disabled = true; $("ask-auth-error").textContent = "";
  try {
    if (!dev && !email) { await sendCode(val); email = val; showAuth(); if (!panel.hidden) focusPanel(); return; }
    const s = dev ? { access_token: val, development: true } : await verifyCode(val);
    const saved = reauth;
    if (saved?.userId && saved.userId !== s.user?.id) reset();
    setSession(s); syncAccount(); email = ""; showChat(); reauth = null;
    if (id && !turns.length) await restore(); else wake();
    if (saved?.question && (!saved.userId || saved.userId === s.user?.id)) ask(saved.question, saved.subject, false);
    if (!panel.hidden) focusPanel();
  } catch (err) {
    $("ask-auth-error").textContent = err.status === 429 ? "Too many tries. Wait a minute and send a new code."
      : !err.status ? "Couldn't reach sign-in. Check your connection."
      : email && /expired/i.test(err.message) ? "That code has expired. Send a new one."
      : email ? "That code doesn't match. Check the latest email."
      : [400, 403, 422].includes(err.status) ? "That email has no Floodlight account."
      : "Couldn't reach sign-in. Try again in a minute.";
  } finally { btn.disabled = f.disabled = $("ask-auth-change").disabled = false; }
});

export function toggle() { if (panel.hidden) open(launch, true); else close(); }
const status = (msg = "") => { $("ask-working").hidden = !msg; $("ask-status").textContent = msg; };
const notice = (msg = "", act = null, lbl = "Retry") => { retry = act; $("ask-notice").hidden = !msg; $("ask-notice-text").textContent = msg; $("ask-retry").hidden = !act; $("ask-retry").textContent = lbl; };

async function wake(force = false) {
  if (waking) return waking;
  if (ready && !force) return true;
  const delay = setTimeout(() => status("Waking the service · up to a minute"), 1500);
  waking = fetch(`${endpoint}/health`, { signal: AbortSignal.timeout(90000) }).then((r) => {
    if (!r.ok) throw new Error();
    ready = true; if (!restoring && !pending) status(); return true;
  }).catch(() => {
    ready = false; if (!pending && !restoring && session) notice(WAKE_MSG, () => { notice(); wake(true); }); return false;
  }).finally(() => { clearTimeout(delay); if (!ready && !pending && !restoring) status(); waking = null; });
  return waking;
}

function attach(t, el = null) { chosen = true; subject = t; source = el; renderTicket(); renderSuggestions(); markPage(); }
function renderTicket() {
  const shown = readSubject(findTarget(subject)) || subject;
  $("ask-ticket").classList.toggle("ask-empty", !shown);
  $("ask-who").innerHTML = shown ? `${clubCrest(shown.crest || shown.club_id, "inline")}${esc(shown.label)}` : "Nothing attached";
  $("ask-sub").textContent = shown?.detail || (phone.matches ? "Ask about the method." : "Point at a number, or ask about the method.");
  $("ask-ticket-actions").hidden = !shown;
  input.placeholder = shown?.placeholder || ({ match: "Ask about this match…", cl: "Ask about the Champions League…", cl_club: "Ask about this club…", cl_tie: "Ask about this tie…" })[shown?.kind] || (shown ? `Ask about ${shown.label}…` : "Ask a question…");
}
function renderTurns() {
  let prev = null;
  const w = $("ask-turns").clientWidth || 380, div = (l) => `<div class="ask-divider">${esc(l)}</div>`;
  $("ask-turns").innerHTML = [...turns, ...(pending ? [pending] : [])].map((t, i) => {
    const ch = i && subjectKey(prev) !== subjectKey(t.subject); prev = t.subject;
    const a = t.answer;
    const ans = a ? `<p class="ask-a">${esc(a.lead).replace(/\{\{(.+?)\}\}/g, '<strong class="ask-number">$1</strong>')}</p>${chartHTML(a.chart, w)}${a.evidence.length ? `<table class="ask-ev" aria-label="Evidence"><tbody>${a.evidence.map(({ label, value }) => `<tr><th scope="row">${esc(label)}</th><td>${esc(value)}</td></tr>`).join("")}</tbody></table>` : ""}<span class="ask-provenance${a.tag === "exact" ? " ask-exact" : ""}">${esc(TAGS[a.tag])}</span>` : "";
    return `<div class="ask-turn">${ch ? div(`Now about · ${t.subject?.label || "nothing attached"}`) : ""}<p class="ask-q">${esc(t.question)}</p>${a?.data_refreshed ? div("Data refreshed") : ""}${ans}</div>`;
  }).join("");
}
const blocked = () => spendLim === today().slice(0, 7) ? "Ask is paused until next month." : dayLim === today() ? "You've used today's 40 questions. Ask opens again at 00:00 UTC." : !remaining.chat ? "That's five questions for this chat." : "";
function renderSuggestions() {
  const last = turns.at(-1);
  const list = restoring || pending || blocked() ? [] : last && subjectKey(last.subject) === subjectKey(subject) ? last.answer.follow_ups : (readSubject(findTarget(subject)) || subject)?.suggestions || METHODS;
  $("ask-suggestions").innerHTML = list.map((qs) => `<button type="button" data-question="${esc(qs)}">${esc(qs)}</button>`).join("");
}
function renderInput() {
  const len = [...input.value.trim()].length, lim = blocked();
  $("ask-form").hidden = !remaining.chat && dayLim !== today() && spendLim !== today().slice(0, 7);
  $("ask-limit").hidden = !lim; $("ask-limit").textContent = lim;
  input.disabled = !session || Boolean(lim);
  $("ask-send").disabled = input.disabled || !len || len > 500 || Boolean(op);
  const fine = remaining.day > 0 && remaining.day <= 5 ? `${remaining.day} questions left today` : "Numbers come from Floodlight's saved data.";
  $("ask-fine").textContent = [fine, len >= 400 && `${len}/500`].filter(Boolean).join(" · ");
  input.style.height = "0"; input.style.height = `${input.scrollHeight}px`;
}
function render() {
  ["budget", "point", "new"].forEach((k) => { $(`ask-${k}`).hidden = false; });
  $("ask-budget").setAttribute("aria-label", `${remaining.chat} of ${MAX_Q} questions left`);
  $("ask-budget").innerHTML = Array.from({ length: MAX_Q }, (_, i) => `<i class="${i < remaining.chat ? "ask-on" : ""}"></i>`).join("") + `<span>${remaining.chat} left</span>`;
  renderTicket(); renderTurns(); renderSuggestions(); renderInput();
}
function setRemaining(v) { remaining = v; dayLim = v.day === 0 ? today() : ""; }
function reset() {
  op?.abort(); op = null; restoring = false; pending = null; reauth = null; storeId(null);
  turns = []; input.value = ""; subject = source = null; chosen = true;
  remaining = { chat: MAX_Q, day: dayLim === today() ? 0 : remaining.day };
  $("ask-announcement").textContent = ""; setPoint(false); status(); notice(); markPage();
  if (session) render(); else renderTurns();
}
function expire(saved) {
  reauth = { ...saved, userId: session?.user?.id }; setSession(null); syncAccount(); setPoint(false); renderInput();
  notice("Your sign-in expired.", () => { showAuth(); focusPanel(); }, "Sign in"); if (!panel.hidden) focusPanel();
}
async function restore() {
  if (!id || op) return;
  const task = new AbortController(); op = task; restoring = true; status("Loading this chat…"); render();
  let prob;
  try {
    if (!await wake()) throw Object.assign(new Error(), { code: "wake" });
    if (task.signal.aborted) return;
    const d = await (await request(`/conversations/${encodeURIComponent(id)}`, { signal: task.signal })).json();
    if (task.signal.aborted) return;
    turns = d.turns; setRemaining(d.remaining);
    if (!chosen && turns.length) { subject = turns.at(-1).subject; chosen = true; }
  } catch (err) {
    if (task.signal.aborted) return;
    if (err.code === "unknown_conversation") storeId(null); else prob = err;
  } finally {
    if (op === task) {
      op = null; restoring = false; status(); render(); markPage(); thread.scrollTop = thread.scrollHeight;
      if (prob?.code === "signed_out") expire({});
      else if (prob) notice(prob.code === "wake" ? WAKE_MSG : "Couldn't load this chat.", restore);
    }
  }
}
async function ask(question, attached = subject, clearInput = true) {
  question = question.trim();
  if (!session || !question || [...question].length > 500 || blocked() || op) return;
  autoAttach = false; chosen = true;
  if (clearInput && input.value.trim() === question) input.value = "";
  pending = { question, subject: attached };
  const task = new AbortController(); op = task; status("Reading saved data…"); notice(); render(); thread.scrollTop = thread.scrollHeight;
  let err, ans;
  try {
    if (!await wake()) throw Object.assign(new Error(), { code: "wake" });
    if (task.signal.aborted) return;
    const sub = attached ? (({ crest, href, suggestions, placeholder, ...rest }) => rest)(attached) : null;
    ans = await readAnswer(await request("/ask", { body: { conversation_id: id, question, subject: sub }, signal: task.signal }), status);
    if (task.signal.aborted) return;
    storeId(ans.conversation_id); setRemaining(ans.remaining); turns.push({ ...pending, answer: ans });
    $("ask-announcement").textContent = ans.lead.replace(/\{\{(.+?)\}\}/g, "$1"); pending = null;
  } catch (f) { if (!task.signal.aborted) err = f; }
  finally {
    if (op === task) {
      op = null; status();
      if (err) {
        const again = () => ask(question, attached, false);
        const map = {
          signed_out: () => expire({ question, subject: attached }),
          chat_limit: () => { remaining.chat = 0; pending = null; },
          day_limit: () => { remaining.day = 0; dayLim = today(); pending = null; },
          spend_limit: () => { spendLim = today().slice(0, 7); pending = null; },
          unknown_subject: () => { if (subjectKey(attached) === subjectKey(subject)) attach(null); if (!input.value) input.value = question; pending = null; notice("That item isn't in today's data any more."); },
          unknown_conversation: () => { reset(); input.value = question; notice("This chat could not be found.", () => ask(question, attached)); },
          ungrounded: () => notice("Couldn't attach the supporting evidence for that answer. Not counted.", again),
          wake: () => notice(WAKE_MSG, again),
        };
        (map[err.code] || (() => notice("The service didn't answer. Not counted.", again)))();
      }
      if (!authShown) { render(); thread.scrollTop = ans ? Math.max(0, $("ask-turns").lastElementChild.offsetTop - 8) : thread.scrollHeight; }
    }
  }
}

function preparePointTargets() {
  page.querySelectorAll("[data-ask]").forEach((el) => {
    if (el.closest("[data-ask-entry]") || el.matches("fieldset")) return;
    el.classList.add("ask-point-target");
    if (!el.hasAttribute("tabindex")) { el.tabIndex = 0; el.dataset.askTab = ""; }
  });
}
function setPoint(active) {
  pointing = active && !phone.matches;
  document.body.classList.toggle("ask-pointing", pointing);
  $("ask-point").setAttribute("aria-pressed", String(pointing));
  pointLabel.hidden = true;
  if (pointing) preparePointTargets();
  else page.querySelectorAll(".ask-point-target").forEach((el) => { el.classList.remove("ask-point-target"); if ("askTab" in el.dataset) { el.removeAttribute("tabindex"); delete el.dataset.askTab; } });
}
function pointAt(t) {
  const el = t.closest(".ask-point-target");
  pointLabel.hidden = !pointing || !el;
  if (pointLabel.hidden) return;
  const { top, left, bottom } = el.getBoundingClientRect(), ticket = readSubject(el);
  pointLabel.textContent = ticket.kind === "ranking" ? [ticket.label, ticket.detail.match(/[▲▼]\d+/)?.[0]].filter(Boolean).join(" · ") : ticket.label;
  pointLabel.style.left = `${Math.max(4, Math.min(left, innerWidth - pointLabel.offsetWidth - 8))}px`;
  pointLabel.style.top = `${top > 28 ? top - 26 : bottom + 4}px`;
}
function activate(e) {
  if (pointing && page.contains(e.target)) {
    const el = e.target.closest(".ask-point-target"), entry = e.target.closest("[data-ask-entry]");
    if (!entry || el) {
      e.preventDefault(); e.stopPropagation();
      const t = readSubject(el);
      if (t) { attach(t, el); setPoint(false); focusPanel(); }
      return;
    }
  }
  const entry = e.target.closest("[data-ask-entry]");
  if (!session || !entry) return;
  e.preventDefault(); e.stopPropagation(); open(entry);
  if (entry.dataset.askEntry === "ranking") { if (!phone.matches) setPoint(true); return; }
  const el = entry.closest("[data-ask]"), t = readSubject(el);
  if (t) attach(t, el);
}
function jump() {
  const t = subject;
  const go = () => {
    const locate = () => { const el = findTarget(t); el?.scrollIntoView({ block: "center", inline: "nearest" }); return Boolean(el); };
    if (locate()) return;
    const href = t.href || ({ match: `#match/${t.competition}/${t.fixture_id}`, ranking: "#clubs" })[t.kind] || "#champions-league";
    if (location.hash !== href) {
      const obs = new MutationObserver(() => { if (locate()) obs.disconnect(); });
      obs.observe(page, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden", "data-ask"] });
      setTimeout(() => obs.disconnect(), 8000); location.hash = href;
    } else if (t.kind === "ranking") $("c-rank").scrollIntoView({ block: "center" });
  };
  if (matchMedia("(max-width: 1199px)").matches) close(go); else go();
}

document.addEventListener("click", activate, true);
page.addEventListener("pointerover", (e) => pointAt(e.target));
page.addEventListener("pointerleave", () => { pointLabel.hidden = true; });
page.addEventListener("focusin", (e) => pointAt(e.target));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && pointing) { e.preventDefault(); setPoint(false); $("ask-point").focus(); }
  else if (e.key === "Escape" && !panel.hidden && phone.matches) { e.preventDefault(); close(); }
  else if (pointing && page.contains(e.target) && ["Enter", " "].includes(e.key) && e.target.closest(".ask-point-target")) activate(e);
  else if (e.key === "Tab" && !panel.hidden && phone.matches) {
    const f = [...panel.querySelectorAll("button, input, textarea, summary, [tabindex]")].filter((n) => !n.disabled && n.tabIndex >= 0 && n.getClientRects().length);
    if (document.activeElement === f.at(e.shiftKey ? 0 : -1)) { e.preventDefault(); f.at(e.shiftKey ? -1 : 0).focus(); }
  }
}, true);
$("ask-sign-out").addEventListener("click", () => { setSession(null); dayLim = ""; remaining.day = null; reset(); syncAccount(); hide(); if (hosted) loadClerk().then((C) => C.signOut(stay)).catch(() => {}); });
$("ask-auth-change").addEventListener("click", () => { email = ""; showAuth(); focusPanel(); });
$("ask-close").addEventListener("click", () => close());
$("ask-point").addEventListener("click", (e) => { setPoint(!pointing); if (pointing && e.detail === 0) [...page.querySelectorAll(".ask-point-target")].find((el) => el.getClientRects().length)?.focus(); });
$("ask-new").addEventListener("click", () => { reset(); if (!session) showAuth(); focusPanel(); });
$("ask-jump").addEventListener("click", jump);
$("ask-detach").addEventListener("click", () => { attach(null); focusPanel(); });
$("ask-retry").addEventListener("click", () => retry?.());
$("ask-suggestions").addEventListener("click", (e) => { const qs = e.target.closest("[data-question]")?.dataset.question; if (qs) { ask(qs); input.focus(); } });
$("ask-form").addEventListener("submit", (e) => { e.preventDefault(); ask(input.value); });
input.addEventListener("input", renderInput);
input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("ask-form").requestSubmit(); } });

syncAccount();
if (mobileEntry || (preview && history.state?.askPanel !== false)) open(launch, true);
