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
// The published site has static competition pages. A plain checkout uses hash links.
export const forecastPages = JSON.parse($("forecast-pages")?.textContent || "{}");
export const forecastHref = (slug) => slug === "home" ? "/" : Object.hasOwn(forecastPages, slug) ? `/${slug}/` : `#${slug}`;
export const currentRoute = () => location.hash.slice(1) || location.pathname.split("/")[1];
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
// en-GB shortens September to four letters; every other month gets three.
export const dateText = (d, opts) => new Date(d).toLocaleString("en-GB", opts).replace(/\bSept\b/, "Sep");
export const utcDate = (iso, opts = { day: "numeric", month: "short" }) =>
  dateText(iso.length === 10 ? `${iso}T00:00:00Z` : iso, { ...opts, timeZone: "UTC" });
export const when = (iso) => `${dateText(iso, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC`;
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
export const shortDate = (iso) => dateText(iso, { day: "numeric", month: "short" });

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

// data-tip holds HTML inside an attribute, so plain text is escaped twice.
export const tipText = (s) => `data-tip="${esc(esc(s))}"`;

export function moveBadge(d, { good = d > 0, digits = 0, label = "", plus = false, suffix = "", min = 0 } = {}) {
  if (d == null) return "";
  if (d === "new") return `<span class="mv new" aria-label="${esc(label || "new this week")}" ${tipText(label || "new this week")}>new</span>`;
  const r = Number(d.toFixed(digits));
  const attrs = label ? ` aria-label="${esc(label)}" ${tipText(label)}` : "";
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
export function getJSON(path, { refresh = false } = {}) {
  if (refresh || !cache.has(path)) {
    const req = fetch(`/data/${path}`, { cache: "no-cache" }).then((res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    });
    req.catch(() => { if (cache.get(path) === req) cache.delete(path); });
    cache.set(path, req);
  }
  return cache.get(path);
}

export const loadSlugs = () => getJSON("clubs.json").then((c) => new Map(c.clubs.map((x) => [x.id, x.slug])), () => new Map());
export const loadScheduleRaw = () => getJSON("schedule.json").catch(() => null);

let crests = {};
export async function loadCrests() { crests = await getJSON("crests.json"); }
export function crestPath(id, name) {
  if (id != null) return crests[id]?.path ? `/${crests[id].path}` : null;
  const key = extraCrests.get(name);
  return key ? `/assets/crests/extra/${key}.png` : null;
}
const crestSizes = { inline: 18, row: 24, card: 36, hero: 80 };
export function clubCrest(id, size = "row", name) {
  const path = crestPath(id, name);
  if (!path) return "";
  const px = crestSizes[size];
  return `<span class="crest"><img class="club-crest" src="${esc(path)}" width="${px}" height="${px}" alt="" decoding="async"${size === "hero" ? "" : ' loading="lazy"'}></span>`;
}
export const clubName = (id, name, size = "row", label = name) =>
  `<span class="club-name club-name--${size}"${size === "hero" ? ` style="--ch:${Math.max(...label.split(/\s+/).map(w => w.length))}"` : ""}>${clubCrest(id, size, name)}<span class="club-label">${esc(label)}</span></span>`;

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
    // Retain partial results for this view, but rebuild on the next visit.
    // getJSON reuses successful files. The extra schedule is optional.
    if (!index || res.includes(null)) formLoaded = null;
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

let statusSource = null;
export function clearStatus(label = "Offline") {
  statusSource = null;
  $("lamp").classList.add("stale");
  $("status-text").textContent = label;
  delete $("status-text").dataset.tip;
  $("foot-updated").textContent = "";
}
export function setStatus(generatedAt, cutoff) {
  if (!generatedAt) return clearStatus();
  statusSource = { generatedAt, cutoff };
  $("lamp").classList.toggle("stale", (Date.now() - new Date(generatedAt)) / 3.6e6 > STALE_HOURS);
  $("status-text").textContent = `Updated ${ago(generatedAt)}`;
  const through = cutoff ? ` · results through ${when(cutoff)}` : "";
  $("status-text").dataset.tip = esc(`Model run ${when(generatedAt)}${through}`);
  $("foot-updated").textContent = `Last run ${when(generatedAt)}${cutoff ? `\nResults through ${when(cutoff)}` : ""}`.replaceAll(" UTC", "\u00a0UTC");
}
setInterval(() => { if (statusSource) setStatus(statusSource.generatedAt, statusSource.cutoff); }, 60000);

const tip = $("tip");
let tipTimer, tipHtml, tipEl = null;
// Charts listen for tip-change to light the points under the open column.
function setTipTarget(el) {
  if (el === tipEl) return;
  clearTimeout(tipTimer);
  tipEl = el;
  tip.hidden = !el;
  document.dispatchEvent(new CustomEvent("tip-change", { detail: el }));
}
function showTip(el, x, y) {
  // Rebuilding on every mouse move, or loading lazily, makes the crest blink.
  if (tipHtml !== el.dataset.tip) {
    tipHtml = el.dataset.tip;
    tip.innerHTML = tipHtml.replaceAll('decoding="async" loading="lazy"', 'decoding="sync"');
  }
  setTipTarget(el);
  const r = tip.getBoundingClientRect();
  const left = x + 14 + r.width <= innerWidth - 8 ? x + 14 : x - r.width - 14;
  const top = y - r.height - 12;
  tip.style.left = `${Math.max(8, left)}px`;
  tip.style.top = `${Math.max(8, Math.min(innerHeight - r.height - 8, top < 8 ? y + 18 : top))}px`;
}
const tipTarget = (e) => {
  const el = e.target.closest?.("[data-tip]"), name = e.target.closest?.(".club-label");
  if (el && el !== name) return el;
  // A name cut short by its column shows in full.
  if (!name || name.scrollWidth <= name.clientWidth) return null;
  name.dataset.tip = esc(name.textContent);
  return name;
};
document.addEventListener("mousemove", (e) => {
  const el = tipTarget(e);
  if (el) showTip(el, e.clientX, e.clientY); else setTipTarget(null);
});
document.documentElement.addEventListener("mouseleave", () => setTipTarget(null));
function touchTip(el, touch) {
  if (!el) return setTipTarget(null);
  showTip(el, touch.clientX, touch.clientY);
  clearTimeout(tipTimer);
  tipTimer = setTimeout(() => setTipTarget(null), 2500);
}
document.addEventListener("touchstart", (e) => touchTip(tipTarget(e), e.touches[0]), { passive: true });
document.addEventListener("touchmove", (e) => {
  if (!e.target.matches?.(".lc .hit") || e.touches.length !== 1) return;
  // Touch events keep their initial target as the finger crosses the chart.
  const touch = e.touches[0], hit = document.elementFromPoint(touch.clientX, touch.clientY);
  touchTip(hit?.matches(".hit") && hit.ownerSVGElement === e.target.ownerSVGElement ? hit : null, touch);
}, { passive: true });
document.addEventListener("focusin", (e) => {
  const el = e.target.closest?.("[data-tip]");
  if (!el && e.target.contains(tipEl)) return;
  if (!el) return setTipTarget(null);
  const r = el.getBoundingClientRect();
  showTip(el, r.left + r.width / 2, r.top);
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") setTipTarget(null); });
export const clearTip = () => setTipTarget(null);
addEventListener("scroll", () => setTipTarget(null), { passive: true, capture: true });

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
