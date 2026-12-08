import { $, clubCrest, esc } from "./core.js";
import { auth, development, health, hosted, preview, readAnswer, request, session, setSession, stub } from "./ask-client.js";

const ID = "floodlight.ask.conversation";
const MAX_QUESTIONS = 5;
const phone = matchMedia("(max-width: 767px)");
const account = $("ask-account");
const launch = $("ask-launch");
const page = document.querySelector(".page");
const background = [document.querySelector(".top"), page, document.querySelector(".foot")];
const panel = document.createElement("aside");
panel.id = "ask-panel";
panel.className = "ask";
panel.hidden = true;
panel.setAttribute("aria-labelledby", "ask-title");
panel.innerHTML = `
  <fieldset class="ask-frame">
    <legend id="ask-title">Ask</legend>
    <div class="ask-top">
      <div class="ask-budget" id="ask-budget" role="img"></div>
      <button type="button" class="ask-btn ask-point" id="ask-point" aria-pressed="false">⌖ Point</button>
      <button type="button" class="ask-btn" id="ask-new">New chat</button>
      <button type="button" class="ask-x ask-close" id="ask-close" aria-label="Close panel">×</button>
    </div>
    <div class="ask-auth" id="ask-auth" hidden>
      <form id="ask-auth-form">
        <label for="ask-credential" id="ask-auth-label"></label>
        <input id="ask-credential" required>
        <div class="ask-auth-actions">
          <button class="ask-btn" id="ask-auth-submit"></button>
          <button type="button" class="ask-text" id="ask-auth-change" hidden>Use a different email</button>
        </div>
        <p class="ask-fine" id="ask-auth-hint">Accounts are by invitation.</p>
        <p class="ask-error" id="ask-auth-error" role="alert"></p>
      </form>
    </div>
    <div class="ask-chat" id="ask-chat">
      <div class="ask-ticket" id="ask-ticket">
        <div class="ask-about">About</div>
        <div class="ask-who" id="ask-who"></div>
        <div class="ask-ticket-actions" id="ask-ticket-actions">
          <button type="button" class="ask-x" id="ask-jump" aria-label="Go to attached item" title="Go to attached item">↗</button>
          <button type="button" class="ask-x" id="ask-detach" aria-label="Detach subject" title="Detach subject">×</button>
        </div>
        <div class="ask-sub" id="ask-sub"></div>
      </div>
      <div class="ask-thread" id="ask-thread" role="region" aria-label="Conversation" tabindex="0">
        <div id="ask-turns"></div>
        <div class="ask-working" id="ask-working" role="status" hidden><span class="lamp" aria-hidden="true"></span><span id="ask-status"></span></div>
        <div class="ask-notice" id="ask-notice" hidden>
          <p id="ask-notice-text" role="status"></p>
          <button type="button" class="ask-btn" id="ask-retry">Retry</button>
        </div>
        <div class="ask-fu" id="ask-suggestions"></div>
      </div>
      <form class="ask-in" id="ask-form">
        <div class="ask-box">
          <textarea id="ask-question" aria-label="Question" rows="1" maxlength="500"></textarea>
          <button class="ask-send" id="ask-send" aria-label="Send question" title="Send question">↑</button>
        </div>
        <div class="ask-fine" id="ask-fine"></div>
      </form>
      <div class="ask-limit" id="ask-limit" aria-live="polite" hidden></div>
    </div>
    <div class="ask-sr" id="ask-announcement" aria-live="polite"></div>
  </fieldset>`;
document.body.append(panel);
const pointLabel = document.createElement("div");
pointLabel.className = "ask-point-label";
pointLabel.hidden = true;
pointLabel.setAttribute("aria-hidden", "true");
document.body.append(pointLabel);

const input = $("ask-question");
const thread = $("ask-thread");
let subject = null;
let source = null;
let chosen = false;
let autoAttach = false;
let id = storedId();
let turns = [];
let remaining = { chat: MAX_QUESTIONS, day: null };
let spendLimited = "";
let dayLimited = "";
let opener = null;
let pointing = false;
let mobileEntry = Boolean(history.state?.askPanel);
let leaving = false;
let ready = false;
let waking = null;
let operation = null;
let restoring = false;
let pending = null;
let retry = null;
let reauth = null;
let email = "";
let authShown = false;

const tags = { exact: "Exact from saved values", method: "Method, not this game's numbers", evidence: "Evidence, not cause" };
const methods = ["How does the simulation work?", "What is Elo here?", "Where does the xG come from?"];
const dailyMessage = "You've used today's 40 questions. Ask opens again at 00:00 UTC.";
const wakeMessage = "The service didn't wake. Try again in a minute.";
const day = () => new Date().toISOString().slice(0, 10);

function storedId() {
  try { return sessionStorage.getItem(ID); } catch { return null; }
}

function storeId(value) {
  id = value;
  try {
    if (value) sessionStorage.setItem(ID, value);
    else sessionStorage.removeItem(ID);
  } catch { /* The open page can keep the chat in memory. */ }
}

function readSubject(element) {
  return element?.dataset.ask ? JSON.parse(element.dataset.ask) : null;
}

function subjectKey(ticket) {
  if (!ticket) return "";
  const { kind, competition, fixture_id, club_id, metric, baseline, stage, team1_id, team2_id } = ticket;
  return [kind, competition, fixture_id, club_id, metric, baseline, stage, team1_id, team2_id].join("/");
}

function onPage(ticket, element) {
  return element?.getClientRects().length && !element.closest(".ask-match-link")
    && subjectKey(readSubject(element)) === subjectKey(ticket);
}

function findTarget(ticket) {
  if (!ticket) return null;
  if (onPage(ticket, source)) return source;
  return [...page.querySelectorAll("[data-ask]")].find((element) => onPage(ticket, element));
}

function routeSubject() {
  const [view, competition, fixture] = location.hash.slice(1).split("/");
  const ticket = readSubject(view === "match" ? page.querySelector(".mp-hero")
    : view === "champions-league" ? $("hero") : null);
  if (ticket?.kind === "match" && (ticket.competition !== competition || String(ticket.fixture_id) !== fixture)) return null;
  return ticket;
}

function markPage() {
  if (panel.hidden || !session) return;
  if (autoAttach && !restoring && !chosen) {
    const ticket = routeSubject();
    if (ticket) {
      attach(ticket);
      return;
    }
  }
  const target = findTarget(subject);
  const marked = page.querySelector(".ask-attached");
  if (marked !== target) {
    marked?.classList.remove("ask-attached");
    target?.classList.add("ask-attached");
  }
  if (pointing) preparePointTargets();
}

// Renderers replace their rows after data loads, sorting, and hash navigation.
const observer = new MutationObserver(markPage);

function syncAccount() {
  launch.hidden = !session;
  account.textContent = session ? "Sign out" : "Sign in";
  document.body.classList.toggle("ask-signed-in", Boolean(session));
}

function focusPanel() {
  const field = authShown ? $("ask-credential") : session ? input : $("ask-retry");
  (field.getClientRects().length && !field.disabled ? field : $("ask-close")).focus({ preventScroll: true });
}

function layout() {
  const modal = !panel.hidden && phone.matches;
  for (const element of background) element.inert = modal;
  if (modal) {
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");
    setPoint(false);
  } else {
    panel.removeAttribute("role");
    panel.removeAttribute("aria-modal");
  }
  window.dispatchEvent(new Event("resize"));
}

function open(trigger, attachPage = false, push = true) {
  opener = trigger;
  if (panel.hidden) {
    panel.hidden = false;
    launch.setAttribute("aria-expanded", "true");
    document.body.classList.add("ask-open");
    observer.observe(page, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden", "data-ask"] });
    if (push && phone.matches && !mobileEntry) {
      history.replaceState({ ...history.state, askPanel: false }, "");
      history.pushState({ ...history.state, askPanel: true }, "");
      mobileEntry = true;
    }
    layout();
  }
  if (session) {
    showChat();
    autoAttach = attachPage && !chosen;
    if (id && !turns.length && !operation) restore();
    else if (!operation) wake(true);
    markPage();
  } else showAuth();
  focusPanel();
}

function hide() {
  if (panel.hidden) return;
  panel.hidden = true;
  autoAttach = false;
  launch.setAttribute("aria-expanded", "false");
  document.body.classList.remove("ask-open");
  observer.disconnect();
  setPoint(false);
  page.querySelector(".ask-attached")?.classList.remove("ask-attached");
  layout();
  (opener?.getClientRects().length ? opener : session ? launch : account).focus({ preventScroll: true });
}

function close(after) {
  if (leaving) return;
  if (!mobileEntry || !history.state?.askPanel) {
    hide();
    after?.();
    return;
  }
  leaving = true;
  hide();
  if (after) window.addEventListener("popstate", after, { once: true });
  history.back();
}

window.addEventListener("popstate", (event) => {
  const wasMobile = mobileEntry;
  mobileEntry = Boolean(event.state?.askPanel);
  leaving = false;
  if (wasMobile && !mobileEntry) hide();
  else if (mobileEntry && panel.hidden) open(launch, false, false);
});

phone.addEventListener("change", layout);

function showChat() {
  authShown = false;
  $("ask-title").textContent = "Ask";
  $("ask-auth").hidden = true;
  $("ask-chat").hidden = false;
  render();
}

function showAuth() {
  authShown = true;
  $("ask-title").textContent = "Sign in";
  $("ask-chat").hidden = true;
  for (const key of ["budget", "point", "new"]) $(`ask-${key}`).hidden = true;
  $("ask-auth").hidden = false;
  const field = $("ask-credential");
  const code = Boolean(email);
  const available = hosted || development || stub;
  field.value = "";
  field.hidden = !available;
  field.disabled = !available;
  field.type = development ? "password" : code ? "text" : "email";
  field.inputMode = code ? "numeric" : development ? "text" : "email";
  field.autocomplete = development ? "off" : code ? "one-time-code" : "email";
  if (code) {
    field.pattern = "[0-9]{6,10}";
    field.maxLength = 10;
  } else {
    field.removeAttribute("pattern");
    field.removeAttribute("maxlength");
  }
  $("ask-auth-label").hidden = !available;
  $("ask-auth-label").textContent = development ? "Development token" : code ? "Email sign-in code" : "Email";
  $("ask-auth-submit").hidden = !available;
  $("ask-auth-submit").textContent = code || development ? "Sign in" : "Send code";
  $("ask-auth-change").hidden = !code;
  const masked = email.replace(/^(.).*?(@.*)$/, "$1…$2");
  $("ask-auth-hint").textContent = !available ? "Sign-in is unavailable."
    : development ? "Enter the token for your local Ask service."
    : code ? `Code sent to ${masked}` : "Accounts are by invitation.";
  $("ask-auth-error").textContent = reauth ? "Your sign-in expired." : "";
}

$("ask-auth-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = $("ask-auth-submit");
  const field = $("ask-credential");
  const value = field.value.trim();
  if (!value || button.disabled) return;
  button.disabled = true;
  field.disabled = true;
  $("ask-auth-change").disabled = true;
  $("ask-auth-error").textContent = "";
  try {
    if (!development && !email) {
      await auth("otp", { email: value, create_user: false });
      email = value;
      showAuth();
      if (!panel.hidden) focusPanel();
      return;
    }
    const valueSession = development ? { access_token: value, development: true }
      : await auth("verify", { type: "email", email, token: value });
    const saved = reauth;
    if (saved?.userId && saved.userId !== valueSession.user?.id) reset();
    setSession(valueSession);
    syncAccount();
    email = "";
    showChat();
    reauth = null;
    if (id && !turns.length) await restore();
    else wake();
    if (saved?.question && (!saved.userId || saved.userId === valueSession.user?.id)) ask(saved.question, saved.subject, false);
    if (!panel.hidden) focusPanel();
  } catch (error) {
    $("ask-auth-error").textContent = error.status === 429 ? "Too many tries. Wait a minute and send a new code."
      : !error.status ? "Couldn't reach sign-in. Check your connection."
      : email && /expired/i.test(error.message) ? "That code has expired. Send a new one."
      : email ? "That code doesn't match. Check the latest email."
      : [400, 403, 422].includes(error.status) ? "That email has no Floodlight account."
      : "Couldn't reach sign-in. Try again in a minute.";
  } finally {
    button.disabled = false;
    field.disabled = false;
    $("ask-auth-change").disabled = false;
  }
});

export function openAccount() {
  if (!session) {
    open(account);
    return;
  }
  const token = session.refresh_token && session.access_token;
  setSession(null);
  dayLimited = "";
  remaining.day = null;
  reset();
  syncAccount();
  hide();
  if (token) auth("logout?scope=local", null, token).catch(() => {});
}

$("ask-auth-change").addEventListener("click", () => { email = ""; showAuth(); focusPanel(); });

function status(message = "") {
  $("ask-working").hidden = !message;
  $("ask-status").textContent = message;
}

function notice(message = "", action = null, label = "Retry") {
  retry = action;
  $("ask-notice").hidden = !message;
  $("ask-notice-text").textContent = message;
  $("ask-retry").hidden = !action;
  $("ask-retry").textContent = label;
}

async function wake(force = false) {
  if (waking) return waking;
  if (ready && !force) return true;
  const delay = setTimeout(() => status("Waking the service · up to a minute"), 1500);
  waking = health().then(() => {
    ready = true;
    if (!restoring && !pending) status();
    return true;
  }).catch(() => {
    ready = false;
    if (!pending && !restoring && session) notice(wakeMessage, () => { notice(); wake(true); });
    return false;
  }).finally(() => {
    clearTimeout(delay);
    if (!ready && !pending && !restoring) status();
    waking = null;
  });
  return waking;
}

function attach(ticket, element = null) {
  chosen = true;
  subject = ticket;
  source = element;
  renderTicket();
  renderSuggestions();
  markPage();
}

function renderTicket() {
  const shown = readSubject(findTarget(subject)) || subject;
  const crest = shown?.crest || shown?.club_id;
  $("ask-ticket").classList.toggle("ask-empty", !shown);
  $("ask-who").innerHTML = shown ? `${clubCrest(crest, "inline")}${esc(shown.label)}` : "Nothing attached";
  $("ask-sub").textContent = shown?.detail || (phone.matches ? "Ask about the method." : "Point at a number, or ask about the method.");
  $("ask-ticket-actions").hidden = !shown;
  input.placeholder = shown?.placeholder || ({
    match: "Ask about this match…", cl: "Ask about the Champions League…",
    cl_club: "Ask about this club…", cl_tie: "Ask about this tie…",
  })[shown?.kind] || (shown ? `Ask about ${shown.label}…` : "Ask a question…");
}

function highlighted(text, pattern, tag, className = "") {
  return esc(text).replace(pattern, `<${tag}${className}>$1</${tag}>`);
}

function answerHTML(answer) {
  const rows = answer.evidence.map(({ label, value }) => `<tr><th scope="row">${esc(label)}</th><td>${esc(value)}</td></tr>`).join("");
  const tag = `<span class="ask-provenance${answer.tag === "exact" ? " ask-exact" : ""}">${esc(tags[answer.tag])}</span>`;
  const fields = [...new Set(answer.evidence.map(({ source }) => source).filter(Boolean))].join(", ");
  const math = answer.math && `<details class="ask-math"><summary>Show the math</summary>
    <ol>${answer.math.steps.map((step) => `<li>${highlighted(step, /`([^`]+)`/g, "code")}</li>`).join("")}</ol>
    ${tag}<p class="ask-src">${esc(answer.math.sources)}${fields ? ` · Fields: ${esc(fields)}` : ""}</p></details>`;
  return `<p class="ask-a">${highlighted(answer.lead, /\{\{(.+?)\}\}/g, "strong", ' class="ask-number"')}</p>
    ${rows ? `<table class="ask-ev" aria-label="Evidence"><tbody>${rows}</tbody></table>` : ""}
    ${math || tag}`;
}

const divider = (label) => `<div class="ask-divider">${esc(label)}</div>`;

function renderTurns() {
  const expanded = [...$("ask-turns").querySelectorAll("details")].map((node) => node.open);
  let previous = null;
  $("ask-turns").innerHTML = [...turns, ...(pending ? [pending] : [])].map((turn, i) => {
    const changed = i && subjectKey(previous) !== subjectKey(turn.subject);
    previous = turn.subject;
    return `<div class="ask-turn">${changed ? divider(`Now about · ${turn.subject?.label || "nothing attached"}`) : ""}
      <p class="ask-q">${esc(turn.question)}</p>
      ${turn.answer?.data_refreshed ? divider("Data refreshed") : ""}
      ${turn.answer ? answerHTML(turn.answer) : ""}</div>`;
  }).join("");
  $("ask-turns").querySelectorAll("details").forEach((node, i) => { node.open = Boolean(expanded[i]); });
}

function blocked() {
  if (spendLimited === day().slice(0, 7)) return "Ask is paused until next month.";
  if (dayLimited === day()) return dailyMessage;
  if (!remaining.chat) return "That's five questions for this chat.";
  return "";
}

function renderSuggestions() {
  const last = turns.at(-1);
  const suggestions = restoring || pending || blocked() ? []
    : last && subjectKey(last.subject) === subjectKey(subject) ? last.answer.follow_ups
    : (readSubject(findTarget(subject)) || subject)?.suggestions || methods;
  $("ask-suggestions").innerHTML = suggestions.map((question) =>
    `<button type="button" data-question="${esc(question)}">${esc(question)}</button>`).join("");
}

function renderInput() {
  const length = [...input.value.trim()].length;
  const limit = blocked();
  $("ask-form").hidden = !remaining.chat && dayLimited !== day() && spendLimited !== day().slice(0, 7);
  $("ask-limit").hidden = !limit;
  $("ask-limit").textContent = limit;
  input.disabled = !session || Boolean(limit);
  $("ask-send").disabled = input.disabled || !length || length > 500 || Boolean(operation);
  const fine = remaining.day > 0 && remaining.day <= 5 ? `${remaining.day} questions left today`
    : "Numbers come from Floodlight's saved data.";
  $("ask-fine").textContent = [stub && "Preview", fine, length >= 400 && `${length}/500`].filter(Boolean).join(" · ");
  input.style.height = "0";
  input.style.height = `${input.scrollHeight}px`;
}

function render() {
  for (const key of ["budget", "point", "new"]) $(`ask-${key}`).hidden = false;
  $("ask-budget").setAttribute("aria-label", `${remaining.chat} of ${MAX_QUESTIONS} questions left`);
  $("ask-budget").innerHTML = Array.from({ length: MAX_QUESTIONS }, (_, i) =>
    `<i class="${i < remaining.chat ? "ask-on" : ""}"></i>`).join("") + `<span>${remaining.chat} left</span>`;
  renderTicket();
  renderTurns();
  renderSuggestions();
  renderInput();
}

function setRemaining(value) {
  remaining = value;
  dayLimited = value.day === 0 ? day() : "";
}

function reset() {
  operation?.abort();
  operation = null;
  restoring = false;
  pending = null;
  reauth = null;
  storeId(null);
  turns = [];
  input.value = "";
  subject = null;
  source = null;
  chosen = true;
  remaining = { chat: MAX_QUESTIONS, day: dayLimited === day() ? 0 : remaining.day };
  $("ask-announcement").textContent = "";
  setPoint(false);
  status();
  notice();
  markPage();
  if (session) render();
  else renderTurns();
}

function expire(saved) {
  reauth = { ...saved, userId: session?.user?.id };
  setSession(null);
  syncAccount();
  setPoint(false);
  renderInput();
  notice("Your sign-in expired.", () => { showAuth(); focusPanel(); }, "Sign in");
  if (!panel.hidden) focusPanel();
}

async function restore() {
  if (!id || operation) return;
  const task = new AbortController();
  operation = task;
  restoring = true;
  status("Loading this chat…");
  render();
  let problem;
  try {
    if (!await wake()) throw Object.assign(new Error(), { code: "wake" });
    if (task.signal.aborted) return;
    const response = await request(`/conversations/${encodeURIComponent(id)}`, { signal: task.signal });
    const data = await response.json();
    if (task.signal.aborted) return;
    turns = data.turns;
    setRemaining(data.remaining);
    if (!chosen && turns.length) {
      subject = turns.at(-1).subject;
      chosen = true;
    }
  } catch (error) {
    if (task.signal.aborted) return;
    if (error.code === "unknown_conversation") storeId(null);
    else problem = error;
  } finally {
    if (operation === task) {
      operation = null;
      restoring = false;
      status();
      render();
      markPage();
      thread.scrollTop = thread.scrollHeight;
      if (problem?.code === "signed_out") expire({});
      else if (problem) notice(problem.code === "wake" ? wakeMessage : "Couldn't load this chat.", restore);
    }
  }
}

function requestSubject(ticket) {
  if (!ticket) return null;
  const { crest, href, suggestions, placeholder, ...data } = ticket;
  return data;
}

async function ask(question, attached = subject, clearInput = true) {
  question = question.trim();
  if (!session || !question || [...question].length > 500 || blocked() || operation) return;
  autoAttach = false;
  chosen = true;
  if (clearInput && input.value.trim() === question) input.value = "";
  pending = { question, subject: attached };
  const task = new AbortController();
  operation = task;
  status("Reading saved data…");
  notice();
  render();
  thread.scrollTop = thread.scrollHeight;
  let error;
  let answer;
  try {
    if (!await wake()) throw Object.assign(new Error(), { code: "wake" });
    if (task.signal.aborted) return;
    const response = await request("/ask", {
      body: { conversation_id: id, question, subject: requestSubject(attached) }, signal: task.signal,
    });
    answer = await readAnswer(response, status);
    if (task.signal.aborted) return;
    storeId(answer.conversation_id);
    setRemaining(answer.remaining);
    turns.push({ ...pending, answer });
    $("ask-announcement").textContent = answer.lead.replace(/\{\{(.+?)\}\}/g, "$1");
    pending = null;
  } catch (failure) {
    if (!task.signal.aborted) error = failure;
  } finally {
    if (operation === task) {
      operation = null;
      status();
      if (error) renderFailure(error, question, attached);
      if (!authShown) {
        render();
        if (answer) thread.scrollTop = Math.max(0, $("ask-turns").lastElementChild.offsetTop - 8);
        else thread.scrollTop = thread.scrollHeight;
      }
    }
  }
}

function renderFailure(error, question, ticket) {
  const again = () => ask(question, ticket, false);
  switch (error.code) {
    case "signed_out": expire({ question, subject: ticket }); break;
    case "chat_limit": remaining.chat = 0; pending = null; break;
    case "day_limit": remaining.day = 0; dayLimited = day(); pending = null; break;
    case "spend_limit": spendLimited = day().slice(0, 7); pending = null; break;
    case "unknown_subject":
      if (subjectKey(ticket) === subjectKey(subject)) attach(null);
      if (!input.value) input.value = question;
      pending = null;
      notice("That item isn't in today's data any more.");
      break;
    case "unknown_conversation":
      reset();
      input.value = question;
      notice("This chat could not be found.", () => ask(question, ticket));
      break;
    case "ungrounded": notice("Couldn't attach the supporting evidence for that answer. Not counted.", again); break;
    case "wake": notice(wakeMessage, again); break;
    default: notice("The service didn't answer. Not counted.", again);
  }
}

function preparePointTargets() {
  page.querySelectorAll("[data-ask]").forEach((element) => {
    if (element.closest("[data-ask-entry]") || element.matches("fieldset")) return;
    element.classList.add("ask-point-target");
    if (!element.hasAttribute("tabindex")) {
      element.tabIndex = 0;
      element.dataset.askTab = "";
    }
  });
}

function setPoint(active) {
  pointing = active && !phone.matches;
  document.body.classList.toggle("ask-pointing", pointing);
  $("ask-point").setAttribute("aria-pressed", String(pointing));
  pointLabel.hidden = true;
  if (pointing) preparePointTargets();
  else page.querySelectorAll(".ask-point-target").forEach((element) => {
    element.classList.remove("ask-point-target");
    if ("askTab" in element.dataset) {
      element.removeAttribute("tabindex");
      delete element.dataset.askTab;
    }
  });
}

function pointAt(target) {
  const element = target.closest(".ask-point-target");
  pointLabel.hidden = !pointing || !element;
  if (pointLabel.hidden) return;
  const { top, left, bottom } = element.getBoundingClientRect();
  const ticket = readSubject(element);
  pointLabel.textContent = ticket.kind === "ranking" ? [ticket.label, ticket.detail.match(/[▲▼]\d+/)?.[0]].filter(Boolean).join(" · ") : ticket.label;
  pointLabel.style.left = `${Math.max(4, Math.min(left, innerWidth - pointLabel.offsetWidth - 8))}px`;
  pointLabel.style.top = `${top > 28 ? top - 26 : bottom + 4}px`;
}

function activate(event) {
  const target = event.target;
  if (pointing && page.contains(target)) {
    const element = target.closest(".ask-point-target");
    const entry = target.closest("[data-ask-entry]");
    if (!entry || element) {
      event.preventDefault();
      event.stopPropagation();
      const ticket = readSubject(element);
      if (ticket) {
        attach(ticket, element);
        setPoint(false);
        focusPanel();
      }
      return;
    }
  }
  const entry = target.closest("[data-ask-entry]");
  if (!session || !entry) return;
  event.preventDefault();
  event.stopPropagation();
  open(entry);
  if (entry.dataset.askEntry === "ranking") {
    if (!phone.matches) setPoint(true);
    return;
  }
  const element = entry.closest("[data-ask]");
  const ticket = readSubject(element);
  if (ticket) attach(ticket, element);
}

function jump() {
  const ticket = subject;
  const backToSource = () => {
    const locate = () => {
      const target = findTarget(ticket);
      target?.scrollIntoView({ block: "center", inline: "nearest" });
      return Boolean(target);
    };
    if (locate()) return;
    const href = ticket.href || ({
      match: `#match/${ticket.competition}/${ticket.fixture_id}`,
      ranking: "#clubs",
    })[ticket.kind] || "#champions-league";
    if (location.hash !== href) {
      const arrival = new MutationObserver(() => { if (locate()) arrival.disconnect(); });
      arrival.observe(page, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden", "data-ask"] });
      setTimeout(() => arrival.disconnect(), 8000);
      location.hash = href;
    } else if (ticket.kind === "ranking") $("c-rank").scrollIntoView({ block: "center" });
  };
  if (matchMedia("(max-width: 1199px)").matches) close(backToSource);
  else backToSource();
}

document.addEventListener("click", activate, true);
page.addEventListener("pointerover", (event) => pointAt(event.target));
page.addEventListener("pointerleave", () => { pointLabel.hidden = true; });
page.addEventListener("focusin", (event) => pointAt(event.target));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && pointing) {
    event.preventDefault();
    setPoint(false);
    $("ask-point").focus();
  } else if (event.key === "Escape" && !panel.hidden && phone.matches) {
    event.preventDefault();
    close();
  } else if (pointing && page.contains(event.target) && ["Enter", " "].includes(event.key) && event.target.closest(".ask-point-target")) {
    activate(event);
  } else if (event.key === "Tab" && !panel.hidden && phone.matches) {
    const focusable = [...panel.querySelectorAll("button, input, textarea, summary, [tabindex]")].filter((node) =>
      !node.disabled && node.tabIndex >= 0 && node.getClientRects().length);
    const edge = focusable.at(event.shiftKey ? 0 : -1);
    if (document.activeElement === edge) {
      event.preventDefault();
      focusable.at(event.shiftKey ? -1 : 0).focus();
    }
  }
}, true);
launch.addEventListener("click", () => { if (panel.hidden) open(launch, true); else close(); });
$("ask-close").addEventListener("click", () => close());
$("ask-point").addEventListener("click", (event) => {
  setPoint(!pointing);
  if (pointing && event.detail === 0) {
    [...page.querySelectorAll(".ask-point-target")].find((element) => element.getClientRects().length)?.focus();
  }
});
$("ask-new").addEventListener("click", () => {
  reset();
  if (!session) showAuth();
  focusPanel();
});
$("ask-jump").addEventListener("click", jump);
$("ask-detach").addEventListener("click", () => { attach(null); focusPanel(); });
$("ask-retry").addEventListener("click", () => retry?.());
$("ask-suggestions").addEventListener("click", (event) => {
  const question = event.target.closest("[data-question]")?.dataset.question;
  if (question) { ask(question); input.focus(); }
});
$("ask-form").addEventListener("submit", (event) => { event.preventDefault(); ask(input.value); });
input.addEventListener("input", renderInput);
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("ask-form").requestSubmit();
  }
});

syncAccount();
if (mobileEntry || (preview && history.state?.askPanel !== false)) open(session ? launch : account, true);
