import { extraCrests } from "./extra-crests.js";

export const COMPS = [
  { slug: "la-liga", label: "La Liga", short: "ESP" },
  { slug: "premier-league", label: "Premier League", short: "ENG" },
  { slug: "bundesliga", label: "Bundesliga", short: "GER" },
  { slug: "ligue-1", label: "Ligue 1", short: "FRA" },
  { slug: "serie-a", label: "Serie A", short: "ITA" },
  { slug: "champions-league", label: "Champions League", short: "UCL" },
];
export const LEAGUES = COMPS.filter((c) => c.slug !== "champions-league");
export const compBySlug = Object.fromEntries(COMPS.map((c) => [c.slug, c]));
export const REFRESH_UTC = { hour: 1, minute: 0 };
const STALE_HOURS = 30;

export const $ = (id) => document.getElementById(id);
export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
export const ordinal = (n) => {
  const s = ["th", "st", "nd", "rd"], v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
};

export const num = (p) => (p <= 0 ? "–" : p < 0.5 ? "<1" : p > 99.5 ? ">99" : String(Math.round(p)));
export const pct = (p) => (p <= 0 ? "0%" : `${num(p)}%`);
export const pct1 = (p) => pct(p * 100);
export const dec = (v, d = 1) => (v == null ? "–" : Number(v).toFixed(d));
export const signed = (v, d = 1, plusZero = false) => `${v < 0 ? "−" : v > 0 || plusZero ? "+" : ""}${Math.abs(v).toFixed(d)}`;
export const share = (v, n = 1) => (v == null || !n ? "–" : `${Math.round((100 * v) / n)}%`);

export const dayMs = (iso) => Date.parse(`${iso.slice(0, 10)}T00:00:00Z`);
export const utcDate = (iso, opts = { day: "numeric", month: "short" }) =>
  new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso).toLocaleDateString("en-GB", { ...opts, timeZone: "UTC" }).replace("Sept", "Sep");
export const when = (iso) => `${new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC`;
export function ago(iso) {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso)) / 60000));
  if (mins < 60) return `${mins} min ago`;
  const h = Math.round(mins / 60);
  return h < 48 ? `${h} h ago` : `${Math.round(h / 24)} days ago`;
}
export const clock = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
export const dayKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const parseDay = (key) => { const [y, m, d] = key.split("-").map(Number); return new Date(y, m - 1, d); };
export const shiftDay = (key, n) => { const d = parseDay(key); d.setDate(d.getDate() + n); return dayKey(d); };
export const shortDate = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

export const mondayOf = (iso) => {
  const d = new Date(iso);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
};
export const baseWeek = (history, iso) => (history?.weeks || []).filter((w) => w.date < mondayOf(iso)).at(-1);

export function bulb(p, top, min = 0) {
  const t = Math.min(1, Math.pow(Math.max(0, p) / top, 0.9));
  return p < min || t < 0.02 ? "var(--bulb-off)" : `color-mix(in srgb, var(--amber) ${Math.round(t * 100)}%, var(--bulb-off))`;
}

export function moveBadge(d, { good = d > 0, digits = 0, label = "", plus = false, suffix = "", min = 0 } = {}) {
  if (d == null) return "";
  if (d === "new") return `<span class="mv new" aria-label="${esc(label || "new this week")}" title="${esc(label || "new this week")}">new</span>`;
  const r = Number(d.toFixed(digits));
  const attrs = label ? ` aria-label="${esc(label)}" title="${esc(label)}"` : "";
  if (!r || Math.abs(r) < min) return `<span class="mv flat"${attrs}>–${suffix}</span>`;
  const val = `${plus ? (r > 0 ? "+" : "−") : ""}${Math.abs(r).toFixed(digits)}`;
  return `<span class="mv ${good ? "up" : "down"}"${attrs}>${r > 0 ? "▲" : "▼"}<b>${val}</b>${suffix}</span>`;
}

export const chips = (list, current, attr) =>
  list.map(([v, l, n]) => `<button type="button" class="chip" data-${attr}="${v}" aria-pressed="${v === current}">${esc(l)}${n == null ? "" : `<span>${n}</span>`}</button>`).join("");

export function boardTable(headers, rows, { cls = "", leftFirst = false, wrap = true, raw = false } = {}) {
  const th = headers.map((h, i) => `<th scope="col"${leftFirst && !i ? ' class="l"' : ""}>${h}</th>`).join("");
  const body = raw ? rows.join("") : rows.map((r) => `<tr>${r.map((v, i) => `<td${leftFirst && !i ? ' class="l"' : ""}>${v}</td>`).join("")}</tr>`).join("");
  const html = `<table class="board${cls ? ` ${cls}` : ""}"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table>`;
  return wrap ? `<div class="scroll">${html}</div>` : html;
}

const cache = new Map();
export function getJSON(path) {
  if (!cache.has(path)) {
    const req = fetch(`data/${path}`, { cache: "no-cache" }).then((res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    });
    req.catch(() => cache.delete(path));
    cache.set(path, req);
  }
  return cache.get(path);
}

export const loadSlugs = () => getJSON("clubs.json").then((c) => new Map(c.clubs.map((x) => [x.id, x.slug])), () => new Map());
export const loadScheduleRaw = () => getJSON("schedule.json").catch(() => null);

let crests = {};
export async function loadCrests() { crests = await getJSON("crests.json"); }
export function crestPath(id, name) {
  if (id != null) return crests[id]?.path || null;
  const key = extraCrests.get(name);
  return key ? `assets/crests/extra/${key}.png` : null;
}
const crestSizes = { inline: 18, row: 24, card: 36, hero: 80 };
export function clubCrest(id, size = "row", name) {
  const path = crestPath(id, name);
  if (!path) return "";
  const px = crestSizes[size];
  return `<span class="crest"><img class="club-crest" src="${esc(path)}" width="${px}" height="${px}" alt="" decoding="async"${size === "hero" ? "" : ' loading="lazy"'}></span>`;
}
export const clubName = (id, name, size = "row") =>
  `<span class="club-name club-name--${size}">${clubCrest(id, size, name)}<span class="club-label" title="${esc(name)}">${esc(name)}</span></span>`;

document.addEventListener("error", (e) => {
  const img = e.target;
  if (!img.classList?.contains("club-crest")) return;
  if (img.dataset.retried) { img.parentElement.hidden = true; return; }
  img.dataset.retried = "1";
  setTimeout(() => { img.src = img.getAttribute("src"); }, 500 + Math.random() * 1500);
}, true);

export const outcome = (score) => (score[0] > score[1] ? 0 : score[0] === score[1] ? 1 : 2);
export const pick = (p) => p.indexOf(Math.max(...p));
export const xgBy = (m) => (m.xg_source === "espn" ? "ESPN" : "Understat");
export function callScore(m) {
  if (m.call) return m.call;
  const fav = pick(m.p);
  return m.top.find(([h, a]) => outcome([h, a]) === fav) || m.top[0];
}
export function verdict(m) {
  if (!m.score || !m.p) return null;
  const actual = outcome(m.score), [h, a] = callScore(m);
  return { hit: pick(m.p) === actual, exact: h === m.score[0] && a === m.score[1], given: m.p[actual], actual };
}
export const sideProbs = (m, home) => (!m.p ? null : home ? m.p : [m.p[2], m.p[1], m.p[0]]);
export const sidePair = (pair, home) => (home ? [pair[0], pair[1]] : [pair[1], pair[0]]);
export const askData = (subject) => `data-ask="${esc(JSON.stringify(subject))}"`;
export const askTag = '<button type="button" class="ask-tag" data-ask-entry>Ask</button>';

const results = new Map();
let formLoaded = null;
export function loadForm() {
  return formLoaded ||= Promise.all([...COMPS.map((c) => getJSON(`matches/${c.slug}.json`).catch(() => null)), loadScheduleRaw(), getJSON("index.json").catch(() => null)]).then((res) => {
    const index = res.pop(), sched = res.pop(), season = index?.[0]?.season;
    const files = [...res, sched && season && sched.season === season ? sched : null];
    results.clear();
    const add = (id, m, h) => {
      if (id == null) return;
      const o = outcome(m.score), [gf, ga] = sidePair(m.score, h), r = h ? o : 2 - o;
      const pen = m.pens ? ` (${sidePair(m.pens, h).join("–")} pen)` : m.ended === "AET" ? " (AET)" : "";
      const vs = m.neutral || h ? "v" : "at";
      (results.get(id) || results.set(id, []).get(id)).push({
        k: m.kickoff, r, h, neutral: Boolean(m.neutral), o: h ? m.away_id : m.home_id, gf, ga,
        tip: `${["Win", "Draw", "Loss"][r]} ${gf}–${ga}${pen} ${vs} ${esc(h ? m.away : m.home)} · ${shortDate(m.kickoff)}`,
      });
    };
    for (const f of files) for (const m of f?.matches || []) if (m.score) { add(m.home_id, m, true); add(m.away_id, m, false); }
    for (const list of results.values()) list.sort((a, b) => a.k.localeCompare(b.k));
  });
}
export const played = (id, before = "9999", home) =>
  (id == null ? [] : results.get(id) || []).filter((x) => x.k < before && (home == null || (!x.neutral && x.h === home)));
export function formDots(id, before, n = 5, home) {
  const last = played(id, before, home).slice(-n);
  return last.length ? `<span class="fdots" role="img" aria-label="Last ${last.length}: ${last.map((x) => "WDL"[x.r]).join(" ")}">${last.map((x) => `<i class="r${x.r}" data-tip="${x.tip}"></i>`).join("")}</span>` : "";
}
export const formPoints = (id) => played(id).slice(-5).reduce((t, x) => t + [3, 1, 0][x.r], 0);
export function streak(id, before) {
  const list = played(id, before).reverse();
  const run = (ok) => { const i = list.findIndex((x) => !ok(x)); return i < 0 ? list.length : i; };
  const won = run((x) => x.r === 0), lost = run((x) => x.r === 2), unbeaten = run((x) => x.r !== 2), winless = run((x) => x.r !== 0);
  return won >= 3 ? `Won ${won} straight` : lost >= 3 ? `Lost ${lost} straight` : unbeaten >= 4 ? `Unbeaten in ${unbeaten}` : winless >= 4 ? `Winless in ${winless}` : "";
}
export const meetings = (a, b, before, n = 5) => (a == null || b == null ? [] : played(a, before).filter((x) => x.o === b).slice(-n).reverse());

let siteRun = null, statusSource = null;
export async function loadRun() {
  const index = await getJSON("index.json");
  siteRun = index.reduce((a, b) => (a.generated_at > b.generated_at ? a : b)).generated_at;
}
function nextRunText(generatedAt) {
  const now = new Date(), last = new Date(now);
  last.setUTCHours(REFRESH_UTC.hour, REFRESH_UTC.minute, 0, 0);
  if (last > now) last.setUTCDate(last.getUTCDate() - 1);
  if (new Date(generatedAt) < last) return "updating now";
  const mins = Math.ceil((last.getTime() + 864e5 - now) / 60000);
  return mins < 60 ? `next in ${mins} min` : `next in ${Math.round(mins / 60)} h`;
}
export function setStatus(pageRun, cutoff) {
  const generatedAt = siteRun || pageRun;
  if (!generatedAt) {
    $("status-text").textContent = "Offline";
    return;
  }
  statusSource = { generatedAt, cutoff };
  $("lamp").classList.toggle("stale", (Date.now() - new Date(generatedAt)) / 3.6e6 > STALE_HOURS);
  $("status-text").textContent = `Updated ${ago(generatedAt)} · ${nextRunText(generatedAt)}`;
  const through = cutoff ? ` · results through ${when(cutoff)}` : "";
  $("status-text").title = `Model run ${when(generatedAt)}${through} · refreshes daily at 01:00 UTC`;
  $("foot-updated").textContent = `Model run ${when(generatedAt)}${through}`;
}
setInterval(() => { if (statusSource) setStatus(statusSource.generatedAt, statusSource.cutoff); }, 60000);

const tip = $("tip");
let tipTimer;
function showTip(el, x, y) {
  tip.innerHTML = el.dataset.tip;
  tip.hidden = false;
  const r = tip.getBoundingClientRect();
  tip.style.left = `${Math.min(innerWidth - r.width - 8, Math.max(8, x + 14))}px`;
  tip.style.top = `${y - r.height - 12 < 8 ? y + 18 : y - r.height - 12}px`;
}
document.addEventListener("mousemove", (e) => {
  const el = e.target.closest?.("[data-tip]");
  if (el) showTip(el, e.clientX, e.clientY); else tip.hidden = true;
});
document.addEventListener("touchstart", (e) => {
  const el = e.target.closest?.("[data-tip]");
  if (!el) { tip.hidden = true; return; }
  showTip(el, e.touches[0].clientX, e.touches[0].clientY);
  clearTimeout(tipTimer);
  tipTimer = setTimeout(() => { tip.hidden = true; }, 2500);
}, { passive: true });
document.addEventListener("focusin", (e) => {
  const el = e.target.closest?.("[data-tip]");
  if (!el) { tip.hidden = true; return; }
  const r = el.getBoundingClientRect();
  showTip(el, r.left + r.width / 2, r.top);
});
addEventListener("scroll", () => { tip.hidden = true; }, { passive: true });

let seriesRoot = null;
const fadeSeries = (root, s) => root.querySelectorAll("[data-s]").forEach((el) => el.classList.toggle("faded", s != null && el.dataset.s !== s));
function followSeries(e) {
  const el = e.target.closest?.("[data-s]"), root = el?.closest("[data-series]");
  if (seriesRoot && seriesRoot !== root) fadeSeries(seriesRoot, null);
  seriesRoot = root || null;
  if (root) fadeSeries(root, el.dataset.s);
}
document.addEventListener("pointerover", followSeries);
document.addEventListener("focusin", followSeries);

export function expandable(container, selector, build) {
  const toggle = (row) => {
    const open = row.getAttribute("aria-expanded") === "true";
    if (row.nextElementSibling?.classList.contains("panel")) row.nextElementSibling.remove();
    row.setAttribute("aria-expanded", String(!open));
    if (!open) row.after(build(row));
  };
  container.addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    const row = e.target.closest(selector);
    if (row && container.contains(row)) toggle(row);
  });
  container.addEventListener("keydown", (e) => {
    const row = e.target.closest(selector);
    if (row && e.target === row && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); toggle(row); }
  });
}
