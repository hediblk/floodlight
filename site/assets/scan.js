import { COMPS, compBySlug, $, esc, dec, dayKey, parseDay, shiftDay, played, chips, getJSON } from "./core.js";
import { PENDING, BIG_STAKE, matchRow, stakeLines, spread } from "./matches.js";

const WINDOW = 5;
const RANGES = [["today", "Today"], ["tomorrow", "Tomorrow"], ["weekend", "Weekend"], ["7d", "Next 7 days"]];
const SORTS = [["kickoff", "Kickoff"], ["btts", "Both score"], ["o25", "Over 2.5"], ["exp", "Expected goals"], ["fav", "Favourite"], ["stakes", "Stakes swing"]];
const favP = (m) => Math.max(m.p[0], m.p[2]);
const MODEL = [
  ["btts", "Both score 60%+", (m) => m.btts >= 0.6, (m) => ["Both score", m.btts]],
  ["o25", "Over 2.5 65%+", (m) => m.o25 >= 0.65, (m) => ["Over 2.5", m.o25]],
  ["fav", "Favourite 65%+", (m) => favP(m) >= 0.65, (m) => [`${m.p[0] >= m.p[2] ? m.home : m.away} win`, favP(m)]],
  ["close", "Close game", (m) => Math.max(...m.p) <= 0.42, (m) => ["Top outcome", Math.max(...m.p)]],
  ["stakes", "Stakes", (m, slug) => stakeLines(m, slug).length > 0, null],
].map(([key, label, test, tag]) => ({ key, label, test, tag }));
const FORM = [
  ["scored5", "Scored", "scored in", (x) => x.gf > 0],
  ["clean5", "Clean sheet", "clean sheets in", (x) => x.ga === 0],
  ["btts5", "Both scored", "both scored in", (x) => x.gf > 0 && x.ga > 0],
  ["over5", "Over 2.5", "over 2.5 in", (x) => x.gf + x.ga >= 3],
  ["unbeaten5", "Unbeaten", "unbeaten in", (x) => x.r !== 2],
  ["winless5", "Winless", "winless in", (x) => x.r !== 0],
].map(([key, label, says, ok]) => ({ key, label, says, ok }));
const SORT_BY = { btts: (m) => m.btts, o25: (m) => m.o25, exp: (m) => m.exp[0] + m.exp[1], fav: favP,
  stakes: (m, slug) => Math.max(0, ...stakeLines(m, slug).map((l) => spread(l.values) / BIG_STAKE[l.key])) };
const norm = (s) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
const dayLabel = (k, o = { weekday: "short", day: "numeric" }) => parseDay(k).toLocaleDateString("en-GB", o);

let data = null, full = new Map(), st = null, pool = [], ranges = {};

function parse(query) {
  const p = new URLSearchParams(query), pick = (k, list, d) => (list.some(([v]) => v === p.get(k)) ? p.get(k) : d);
  return {
    range: pick("range", RANGES, "7d"), sort: pick("sort", SORTS, "kickoff"), leagues: new Set((p.get("league") || "").split(",").filter((k) => compBySlug[k])),
    f: new Set([...MODEL, ...FORM].map((f) => f.key).filter((k) => p.has(k))), venue: p.has("venue"), q: p.get("q") || "",
  };
}
function hashOf(s) {
  const parts = [s.range !== "7d" && `range=${s.range}`, ...s.f, s.venue && "venue", s.leagues.size && `league=${[...s.leagues].join(",")}`,
    s.sort !== "kickoff" && `sort=${s.sort}`, s.q && `q=${encodeURIComponent(s.q)}`].filter(Boolean);
  return `#matches/scan${parts.length ? `?${parts.join("&")}` : ""}`;
}

function buildPool() {
  const now = new Date(), today = dayKey(now), days = Array.from({ length: 7 }, (_, i) => shiftDay(today, i)), dow = now.getDay();
  const fri = shiftDay(today, [-2, -3, 3, 2, 1, 0, -1][dow]);
  ranges = { today: [today], tomorrow: [days[1]], weekend: [0, 1, 2, 3].map((i) => shiftDay(fri, i)), "7d": days };
  for (const k in ranges) ranges[k] = new Set(ranges[k]);
  pool = data.comps.flatMap(({ slug, file }) => file.matches
    .filter((m) => m.p && !m.score && !PENDING[m.reported || m.status] && new Date(m.kickoff) > now && ranges["7d"].has(dayKey(new Date(m.kickoff))))
    .map((m) => ({ comp: slug, m, day: dayKey(new Date(m.kickoff)), runs: {},
      text: norm([m.home, m.away, full.get(m.home_id), full.get(m.away_id), compBySlug[slug].label].filter(Boolean).join(" ")) })))
    .sort((a, b) => a.m.kickoff.localeCompare(b.m.kickoff));
}

const runOf = (list, ok) => { let n = 0; for (let i = list.length - 1; i >= 0 && ok(list[i]); i--) n++; return n; };
// side 0 = home, 1 = away; with venue on, the home side counts home games only and the away side away games only.
const formRun = (x, side, venue, f) => (x.runs[`${f.key}${side}${venue}`] ??=
  runOf(played(side ? x.m.away_id : x.m.home_id, x.m.kickoff, venue ? !side : undefined), f.ok));
const sides = (x, f, venue) => [0, 1].filter((s) => formRun(x, s, venue, f) >= WINDOW);

function passes(x, s) {
  if (!ranges[s.range].has(x.day) || (s.leagues.size && !s.leagues.has(x.comp)) || (s.q && !x.text.includes(norm(s.q)))) return false;
  return MODEL.every((f) => !s.f.has(f.key) || f.test(x.m, x.comp)) && FORM.every((f) => !s.f.has(f.key) || sides(x, f, s.venue).length);
}
const count = (s) => pool.filter((x) => passes(x, s)).length;
const plus = (key) => ({ ...st, f: new Set([...st.f, key]) });

function tags(x) {
  const tile = (label, value) => `<span class="s-tag">${esc(label)} <b>${value}</b> <small>model</small></span>`, out = [];
  for (const f of MODEL) if (f.tag && (st.f.has(f.key) || st.sort === f.key)) { const [label, v] = f.tag(x.m); out.push(tile(label, `${Math.round(v * 100)}%`)); }
  if (st.sort === "exp") out.push(tile("Exp goals", dec(x.m.exp[0] + x.m.exp[1])));
  for (const f of FORM) if (st.f.has(f.key)) for (const s of sides(x, f, st.venue)) {
    const venue = st.venue ? (s ? " away" : " home") : "";
    out.push(`<span class="s-tag">${esc(s ? x.m.away : x.m.home)}: ${f.says} <b>last ${formRun(x, s, st.venue, f)}</b>${venue}</span>`);
  }
  return out.length ? `<span class="s-tags">${out.join("")}</span>` : "";
}

function renderControls() {
  const key = document.activeElement?.closest?.("#m-scan button")?.dataset.key;
  const offsets = Array.from($("s-chips").children, (row) => row.scrollLeft);
  const toggle = (f) => { const on = st.f.has(f.key), n = count(plus(f.key)); return `<button type="button" class="chip" data-key="f:${f.key}" aria-pressed="${on}"${on || n ? "" : " disabled"}>${esc(f.label)}<span>${n}</span></button>`; };
  const row = (label, html) => `<div class="chips s-row" role="group" aria-label="${label}"><span class="m-lens-label">${label}</span>${html}</div>`;
  const keyed = (list, cur, prefix, at) => chips(list.map(([v, l]) => [v, l, count({ ...st, [at]: v })]), cur, "key").replace(/data-key="/g, `data-key="${prefix}:`);
  $("s-chips").innerHTML = row("When", keyed(RANGES, st.range, "r", "range"))
    + row("Model", MODEL.map(toggle).join(""))
    + row("Form · last 5", FORM.map(toggle).join("")
      + `<button type="button" class="chip" data-key="venue" aria-pressed="${st.venue}" title="Home side's home games, away side's away games">Home/away only<span>${count({ ...st, venue: true })}</span></button>`)
    + row("League", [["all", "All"], ...COMPS.map((c) => [c.slug, c.label])].map(([v, l]) => {
      const on = v === "all" ? !st.leagues.size : st.leagues.has(v), n = count({ ...st, leagues: new Set(v === "all" ? [] : [v]) });
      return `<button type="button" class="chip" data-key="l:${v}" aria-pressed="${on}">${esc(l)}<span>${n}</span></button>`;
    }).join(""));
  // Safari doesn't focus tapped buttons, so replacing the rows loses the scrolled position.
  offsets.forEach((left, i) => { $("s-chips").children[i].scrollLeft = left; });
  const label = (k) => [...MODEL, ...FORM].find((f) => f.key === k);
  const active = [...[...st.f].map((k) => [`f:${k}`, FORM.includes(label(k)) ? `${label(k).label} · last 5` : label(k).label]),
    st.venue && ["venue", "Home/away only"], ...[...st.leagues].map((k) => [`l:${k}`, compBySlug[k].label]), st.q && ["q", `"${st.q}"`]].filter(Boolean);
  $("s-active").innerHTML = active.length ? `<div class="chips s-row s-active">${active.map(([k, l]) => `<button type="button" class="chip s-x" data-key="x:${k}" aria-label="Remove ${esc(l)}">${esc(l)}</button>`).join("")}<button type="button" class="chip" data-key="clear">Clear all</button></div>` : "";
  // a removed chip or Clear all is gone after the re-render, so focus moves to the next active chip or the search box
  if (key) ($("m-scan").querySelector(`[data-key="${CSS.escape(key)}"]`) || $("s-active").querySelector("button") || $("s-q")).focus();
}

function renderList() {
  const list = pool.filter((x) => passes(x, st)), by = SORT_BY[st.sort], total = count({ ...parse(""), range: st.range });
  if (by) list.sort((a, b) => by(b.m, b.comp) - by(a.m, a.comp) || a.m.kickoff.localeCompare(b.m.kickoff));
  $("m-scan-n").textContent = list.length;
  const filtered = st.f.size || st.leagues.size || st.q;
  const summary = filtered ? `<b>${list.length}</b> of ${total} fixture${total === 1 ? "" : "s"} match every filter` : `${total} upcoming fixture${total === 1 ? "" : "s"}`;
  const when = (x) => (status) => `<b>${compBySlug[x.comp].short}</b><br>${by ? `${esc(dayLabel(x.day))}<br>` : ""}${status}`;
  const rows = (xs) => `<div class="mlist by-team">${xs.map((x) => matchRow(x.m, x.comp, when(x), tags(x))).join("")}</div>`;
  let body;
  if (!list.length) body = `<p class="note">${total ? "No fixtures match every filter. Remove one or widen the range." : "No upcoming fixtures in this range."}</p>`;
  else if (by) body = `<fieldset class="frame comp-day"><legend>By ${esc(SORTS.find(([v]) => v === st.sort)[1].toLowerCase())}</legend>${rows(list)}</fieldset>`;
  else body = `<fieldset class="frame comp-day"><legend>Fixtures</legend>${[...new Set(list.map((x) => x.day))].map((d) =>
    `<h3 class="dgroup">${esc(dayLabel(d, { weekday: "long", day: "numeric", month: "short" }))}</h3>${rows(list.filter((x) => x.day === d))}`).join("")}</fieldset>`;
  $("m-day").innerHTML = `<div class="day-head"><h1>${esc(RANGES.find(([v]) => v === st.range)[1])}</h1><p>${summary}${FORM.some((f) => st.f.has(f.key)) ? " · form from this season, all competitions" : ""}</p></div>${body}`;
}

function commit(controls = true) {
  const hash = hashOf(st);
  history.replaceState(null, "", hash);
  $("m-mode-scan").href = hash;
  if (controls) renderControls();
  renderList();
}

export async function showScan(d, query) {
  data = d;
  const clubs = await getJSON("clubs.json").catch(() => null);
  if (!location.hash.startsWith("#matches/scan")) return; // left Scanner while clubs.json loaded
  full = new Map((clubs?.clubs || []).map((c) => [c.id, c.full]));
  st = parse(query);
  $("s-q").value = st.q;
  $("s-sort").innerHTML = SORTS.map(([v, l]) => `<option value="${v}"${v === st.sort ? " selected" : ""}>Sort: ${l}</option>`).join("");
  buildPool();
  commit();
}

export function scanCount(d) {
  data = d; buildPool();
  return count(parse(""));
}

$("m-scan").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-key]");
  if (!b) return;
  const [kind, ...rest] = b.dataset.key.split(":"), v = rest.join(":"), f = new Set(st.f);
  if (kind === "r") st.range = v;
  else if (kind === "l") { const l = new Set(v === "all" ? [] : st.leagues); if (v !== "all") l.has(v) ? l.delete(v) : l.add(v); st.leagues = l; }
  else if (kind === "venue") st.venue = !st.venue;
  else if (kind === "f") { f.has(v) ? f.delete(v) : f.add(v); st.f = f; }
  else if (kind === "clear") { st = { ...st, range: "7d", f: new Set(), venue: false, leagues: new Set(), q: "" }; $("s-q").value = ""; }
  else if (kind === "x") {
    const [k, ...more] = rest, val = more.join(":");
    if (k === "f") { f.delete(val); st.f = f; } else if (k === "venue") st.venue = false; else if (k === "l") st.leagues = new Set([...st.leagues].filter((l) => l !== val)); else if (k === "q") { st.q = ""; $("s-q").value = ""; }
  }
  commit();
});
$("s-q").addEventListener("input", (e) => { st.q = e.target.value; commit(); });
$("s-sort").addEventListener("change", (e) => { st.sort = e.target.value; commit(); });
