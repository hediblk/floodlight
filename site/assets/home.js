// Home: the week across all six competitions, built from the published files. Each module is a short summary
// that links to the page holding the detail. "This week" is the seven days before the latest model run.
import { COMPS, compBySlug, $, esc, num, pct, pct1, getJSON, setStatus, outcome, pick, clubName, clubCrest, clock, dayKey, bulb } from "./core.js";
import { baseWeek } from "./clubs.js";
import { BIG_STAKE, PENDING, stakeKinds, stakeNow } from "./matches.js";

const DAY = 864e5;
const UCL = "champions-league";
const LN3 = Math.log(3);
let D = null;
let loading = null;

export async function showHome() {
  const el = $("view-home");
  if (!D) {
    loading ||= load();
    try {
      D = await loading;
    } catch (err) {
      loading = null;
      console.error(err);
      el.innerHTML = `<fieldset class="frame"><legend>This week</legend><p class="note">The summary could not be loaded. Try again shortly.</p></fieldset>`;
      return;
    }
    el.innerHTML = `<h1 class="vh">Floodlight: this week in European football</h1>${page()}`;
  }
  setStatus(D.run);
}

async function load() {
  const index = await getJSON("index.json");
  const run = index.reduce((a, b) => (a.generated_at > b.generated_at ? a : b)).generated_at;
  const year = (season) => season.split("/")[0];
  const [tables, fixtures, clubs, scorecard, highlights] = await Promise.all([
    Promise.all(COMPS.map((c) => getJSON(`${c.slug}.json`))),
    Promise.all(COMPS.map((c) => getJSON(`matches/${c.slug}.json`))),
    getJSON("clubs.json"),
    getJSON("scorecard.json").catch(() => null),
    getJSON("highlights.json").catch(() => null),
  ]);
  const [hist, ratings] = await Promise.all([
    Promise.all(COMPS.map((c, i) => getJSON(`history/${year(tables[i].season)}/${c.slug}.json`).catch(() => null))),
    getJSON(`history/${year(clubs.season)}/clubs.json`).catch(() => null),
  ]);
  const now = Date.parse(run);
  const at = (m) => Date.parse(m.kickoff);
  const matches = fixtures.flatMap((f, i) => f.matches.map((m) => ({ ...m, comp: COMPS[i].slug })));
  const week = matches.filter((m) => m.score && m.p && at(m) <= now && at(m) > now - 7 * DAY);
  const next = matches.filter((m) => !m.score && m.p && !PENDING[m.status] && at(m) > now && at(m) <= now + 7 * DAY);
  const upsets = week.filter((m) => pick(m.p) !== outcome(m.score)).sort((a, b) => a.p[outcome(a.score)] - b.p[outcome(b.score)]);
  const shock = upsets[0] || null;
  let detail = null, notes = null;
  if (shock) {
    const season = year(tables[COMPS.findIndex((c) => c.slug === shock.comp)].season);
    [detail, notes] = await Promise.all([
      getJSON(`match/${season}/${shock.comp}/${shock.id}.json`).catch(() => null),
      getJSON(`notes/${shock.comp}.json`).catch(() => null),
    ]);
  }
  return {
    run, now, matches, week, next, upsets, shock, detail, ratings, scorecard, highlights,
    note: shock ? postNote(notes?.fixtures?.[shock.id]?.post) : null,
    tables: Object.fromEntries(COMPS.map((c, i) => [c.slug, tables[i]])),
    hist: Object.fromEntries(COMPS.map((c, i) => [c.slug, hist[i]])),
    clubs: new Map(clubs.clubs.map((c) => [c.id, c])),
    clubsRun: clubs.generated_at,
    byKey: new Map(matches.map((m) => [`${m.comp}/${m.id}`, m])),
    base: baseWeek(ratings, clubs.generated_at)?.date ?? null,
  };
}

/* the post-match note that suits an upset best: a run that ended beats a run that went on */
const NOTE_ORDER = ["upset", "record", "winless", "unbeaten", "winning", "head_to_head", "clean_sheet", "scoring"];
const postNote = (notes) => [...(notes || [])].sort((a, b) => NOTE_ORDER.indexOf(a.kind) - NOTE_ORDER.indexOf(b.kind))[0]?.text ?? null;

/* ---------- small pieces ---------- */
const clamp = (v) => Math.max(0, Math.min(1, v));
const entropy = (p) => -p.reduce((s, x) => s + (x > 0 ? x * Math.log(x) : 0), 0) / LN3;
const utcDay = (t) => new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const kick = (iso) => `${new Date(iso).toLocaleDateString("en-GB", { weekday: "short" })} ${clock(iso)}`;
const score = (s) => `${s[0]}–${s[1]}`;
const nameOf = (id, fallback = "") => D.clubs.get(id)?.name ?? fallback;
const homeName = (m) => nameOf(m.home_id, m.home);
const awayName = (m) => nameOf(m.away_id, m.away);
const matchHref = (m) => `#match/${m.comp}/${m.id}`;
const raceLabel = (slug, key) => stakeKinds(slug).find(([k]) => k === key)?.[1] ?? key;
const player = (n) => { const p = n.split(" "); return p.length > 1 ? `${p[0][0]}. ${p.slice(1).join(" ")}` : n; };
const more = (text, href) => `<a class="h-more" href="${href}">${text} →</a>`;
function club(id, fallback, size = "inline") {
  const c = D.clubs.get(id), label = clubName(id, c?.name ?? fallback, size);
  return c ? `<a class="h-club" href="#clubs/${c.slug}">${label}</a>` : `<span class="h-club">${label}</span>`;
}
const fixture = (m, middle, size = "inline") => `<span class="h-fix">${club(m.home_id, m.home, size)}${middle}${club(m.away_id, m.away, size)}</span>`;
const result = (m) => `<a class="h-sc" href="${matchHref(m)}" title="Match page">${score(m.score)}</a>`;
const versus = '<span class="h-v">v</span>';
function frame(legend, body, span, cls = "") {
  return body ? `<fieldset class="frame h-${span}${cls ? ` ${cls}` : ""}"><legend>${legend}</legend>${body}</fieldset>` : "";
}
/* a signed change with the site's arrow; `digits` decimals; nothing for no baseline */
function mv(d, digits = 0) {
  if (d == null) return "";
  const r = Number(d.toFixed(digits));
  if (!r) return '<span class="mv flat" aria-label="unchanged">–</span>';
  return `<span class="mv ${r > 0 ? "up" : "down"}">${r > 0 ? "▲" : "▼"}<b>${Math.abs(r).toFixed(digits)}</b></span>`;
}
/* a small line chart; a fixed 0–100 scale for chances, otherwise the series' own range */
function spark(series, w = 84, h = 26, fixed = true) {
  const lo = fixed ? 0 : Math.min(...series), hi = fixed ? 100 : Math.max(lo + 1, ...series);
  const y = (v) => (h - 2 - ((v - lo) / (hi - lo)) * (h - 4)).toFixed(1);
  const x = (i) => ((i * w) / Math.max(1, series.length - 1)).toFixed(1);
  const mid = fixed ? `<line x1="0" x2="${w}" y1="${y(50)}" y2="${y(50)}"/>` : "";
  return `<svg class="h-spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true">${mid}
<polyline points="${series.map((v, i) => `${x(i)},${y(v)}`).join(" ")}"/><circle cx="${x(series.length - 1)}" cy="${y(series.at(-1))}" r="2.3"/></svg>`;
}
/* the result's biggest stake: the club and race whose chance its three outcomes spread most, against the race's bar */
function stakeOf(m) {
  let best = null;
  for (const t of m.stakes?.teams || []) for (const [k, v] of Object.entries(t)) {
    if (!BIG_STAKE[k] || !Array.isArray(v)) continue;
    const mult = (Math.max(...v) - Math.min(...v)) / BIG_STAKE[k];
    if (!best || mult > best.mult) best = { mult, id: t.id, name: t.name, k, v };
  }
  return best;
}

/* ---------- top: the week's shock and the six races ---------- */
function hero() {
  const m = D.shock;
  if (!m) return "";
  const r = outcome(m.score), p = m.p[r];
  const winner = r === 0 ? homeName(m) : r === 2 ? awayName(m) : null;
  const gap = r === 1 || !m.xg ? 0 : (r === 0 ? 1 : -1) * (m.xg[0] - m.xg[1]);
  const xg = m.xg ? ` xG ${m.xg[0].toFixed(2)}–${m.xg[1].toFixed(2)}${r === 1 ? "." : gap >= 0.5 ? ": they earned it." : gap <= -0.5 ? ": the chances said otherwise." : ": close on chances."}` : "";
  const given = winner ? `We gave <b>${esc(winner)}</b> a <b>${pct1(p)}</b> chance` : `We gave the draw a <b>${pct1(p)}</b> chance`;
  const s = swing(m);
  const word = s && (s.k === "title" && m.comp === UCL ? "winning" : raceLabel(m.comp, s.k).toLowerCase());
  const moved = s ? ` ${esc(nameOf(s.id))}&rsquo;s ${word} chance went <b>${pct(s.a)} → ${pct(s.b)}</b>.` : "";
  const second = D.note || moved ? `<p class="h-caption">${D.note ? esc(D.note) : ""}${moved}</p>` : "";
  return frame(`Upset of the week · ${compBySlug[m.comp].label}${m.md ? ` · Matchday ${m.md}` : ""}`, `
<div class="h-hero-in">
  <div class="h-hero-text">
    <p class="h-scoreline">${club(m.home_id, m.home, "card")}${result(m)}${club(m.away_id, m.away, "card")}</p>
    <p class="h-caption">${given}, about 1 in ${Math.round(1 / p)}.${xg}</p>${second}
    ${ruler(m)}
    <p class="h-links">${more("Match page", matchHref(m))}${more("That day&rsquo;s results", `#matches/${dayKey(new Date(m.kickoff))}`)}</p>
  </div>
  <div class="numeral h-numeral" role="img" aria-label="${pct1(p)} chance given">${num(p * 100)}<sup>%</sup></div>
</div>`, "s7", "h-hero");
}

/* the race chance the result moved most, from the history points either side of the match day */
function swing(m) {
  const h = D.hist[m.comp];
  if (!h) return null;
  const day = m.kickoff.slice(0, 10);
  const k0 = h.dates.findLastIndex((d) => d < day), k1 = h.dates.findIndex((d) => d > day);
  if (k0 < 0 || k1 < 0) return null;
  let best = null;
  for (const id of [m.home_id, m.away_id]) {
    const t = h.teams.find((x) => x.id === id);
    for (const k of m.comp === UCL ? ["top8", "title"] : ["title", "ucl", "releg"]) {
      const a = t?.[k]?.[k0], b = t?.[k]?.[k1];
      if (a != null && b != null && (!best || Math.abs(b - a) > Math.abs(best.b - best.a))) best = { id, k, a, b };
    }
  }
  return best && Math.abs(best.b - best.a) >= 3 ? best : null;
}

/* the goals on a minute line, home above and away below; only when the timeline adds up to the score */
function ruler(m) {
  const goals = (D.detail?.events || []).filter((e) => ["goal", "penalty_goal", "own_goal"].includes(e.type))
    .map((e) => ({ ...e, for: e.type === "own_goal" ? (e.side === "h" ? "a" : "h") : e.side }));
  const count = (s) => goals.filter((g) => g.for === s).length;
  if (!goals.length || count("h") !== m.score[0] || count("a") !== m.score[1]) return "";
  const won = ["h", null, "a"][outcome(m.score)];
  const end = Math.max(95, ...goals.map((g) => g.minute));
  const at = (min) => `${((Math.min(min, end) / end) * 100).toFixed(1)}%`;
  let h = 0, a = 0;
  const label = (g) => `${esc(g.players?.[0] ?? "")}${g.type === "own_goal" ? " (og)" : g.type === "penalty_goal" ? " (pen)" : ""}`;
  const feed = goals.map((g) => {
    if (g.for === "h") h++; else a++;
    return `<li${g.for === won ? ' class="win"' : ""}><span class="h-min">${esc(g.clock)}&rsquo;</span> ${label(g)} <b>${h}–${a}</b></li>`;
  }).join("");
  const ticks = goals.map((g) => `<i class="${g.for}${g.for === won ? " win" : ""}" style="left:${at(g.minute)}" data-tip="${esc(g.clock)}&rsquo; ${label(g)}"></i>`).join("");
  return `<div class="h-ruler" aria-hidden="true"><span class="half" style="left:${at(45)}"></span>${ticks}
<span class="l0">0&rsquo;</span><span class="lx" style="left:${at(45)}">45&rsquo;</span><span class="lx" style="left:${at(90)}">90&rsquo;</span></div>
<ol class="h-feed" aria-label="Goals in order">${feed}</ol>`;
}

function races() {
  const rows = COMPS.map((c) => {
    const t = D.tables[c.slug];
    if (!t?.teams?.length) return "";
    const [lead, second] = [...t.teams].sort((a, b) => b.title - a.title);
    const h = D.hist[c.slug], past = h?.teams.find((x) => x.id === lead.id)?.title;
    const i = D.base && h ? h.dates.findLastIndex((d) => d < D.base) : -1;
    const d = i >= 0 && past?.[i] != null ? Math.round(lead.title) - Math.round(past[i]) : null;
    const runnerUp = second ? `<small>${esc(nameOf(second.id, second.name))} next, ${pct(second.title)}</small>` : "";
    return `<li><a class="h-comp" href="#${c.slug}" title="${c.label}">${c.short}</a>
<span class="h-who">${club(lead.id, lead.name, "row")}${runnerUp}</span>
${past?.length ? spark([...past, lead.title]) : '<span class="h-spark"></span>'}<span class="h-pc">${pct(lead.title)}</span>${mv(d) || "<span></span>"}</li>`;
  }).join("");
  const since = D.base ? `Arrows: points since Monday ${utcDay(D.base)}. ` : "";
  return frame("Who wins it · six races", `<ol class="h-races-list">${rows}</ol>
<p class="note">${since}Line: the leader&rsquo;s chance since the season began.</p>`, "s5", "h-races");
}

/* ---------- the week that was ---------- */
function upsets() {
  const list = D.upsets.slice(1, 6);
  if (!list.length) return "";
  const word = { won: "favourite won on xG", lost: "deserved on xG", level: "level on xG" };
  const rows = list.map((m) => `<li>${fixture(m, result(m))}<span class="h-ch">${pct1(m.p[outcome(m.score)])}</span>
<small>${compBySlug[m.comp].short} · ${outcome(m.score) === 1 ? "draw" : "upset"} · ${word[m.miss?.xg] ?? "no xG"}</small></li>`).join("");
  return frame("Upsets · chance we gave it", `<ol class="h-list h-upsets">${rows}</ol>${more("How we miss", "#model/misses")}`, "s4");
}

function robbery() {
  const list = D.week.filter((m) => m.xg_p && m.xg && pick(m.xg_p) !== outcome(m.score))
    .map((m) => ({ m, gap: m.xg_p[pick(m.xg_p)] - m.xg_p[outcome(m.score)] })).sort((a, b) => b.gap - a.gap);
  if (!list.length) return "";
  const { m } = list[0], xp = m.xg_p, best = pick(xp), r = outcome(m.score);
  const who = best === 1 ? "a draw comes up" : `${esc(best === 0 ? homeName(m) : awayName(m))} win`;
  const happened = r === 1 ? "It ended level." : `${esc(r === 0 ? homeName(m) : awayName(m))} won it.`;
  const total = m.xg[0] + m.xg[1], share = total > 0 ? (m.xg[0] / total) * 100 : 50;
  const others = list.slice(1, 3).map(({ m: o }) => `<li>${fixture(o, result(o))}<span class="h-dim">xG ${o.xg[0].toFixed(2)}–${o.xg[1].toFixed(2)}</span></li>`).join("");
  return frame("Robbery of the week", `
<p class="h-scoreline h-sm">${club(m.home_id, m.home, "row")}${result(m)}${club(m.away_id, m.away, "row")}</p>
<div class="h-xgbar" role="img" aria-label="xG ${m.xg[0].toFixed(2)} to ${m.xg[1].toFixed(2)}"><span style="width:${share.toFixed(1)}%">${m.xg[0].toFixed(2)}</span><span>${m.xg[1].toFixed(2)}</span></div>
<p class="h-lede">On those chances ${who} <b class="h-amber">${Math.round(xp[best] * 100)} times in 100</b>. ${happened}</p>
<p class="h-three"><span>Home ${pct1(xp[0])}</span><span>Draw ${pct1(xp[1])}</span><span>Away ${pct1(xp[2])}</span></p>
${others ? `<ol class="h-list h-mini">${others}</ol>` : ""}
<p class="note">On chances: each side&rsquo;s goals drawn from its match xG. A description, not a forecast.</p>`, "s4");
}

function chaos() {
  const games = [...D.week].sort((a, b) => a.kickoff.localeCompare(b.kickoff));
  if (!games.length) return "";
  const counts = { called: 0, draw: 0, upset: 0 };
  const dots = games.map((m) => {
    const k = pick(m.p) === outcome(m.score) ? "called" : outcome(m.score) === 1 ? "draw" : "upset";
    counts[k]++;
    return `<i class="${k}" data-tip="${esc(`${homeName(m)} ${score(m.score)} ${awayName(m)}`)}"></i>`;
  }).join("");
  const expected = games.reduce((s, m) => s + 1 - Math.max(...m.p), 0);
  const withElo = games.filter((m) => m.elo);
  const ll = (list, key) => list.reduce((s, m) => s - Math.log(Math.max(m[key][outcome(m.score)], 1e-9)), 0) / list.length;
  const rows = [["Blind guess", LN3], ...(withElo.length ? [["Floodlight", ll(withElo, "p")], ["Elo", ll(withElo, "elo")]] : [["Floodlight", ll(games, "p")]])]
    .sort((a, b) => a[1] - b[1]);
  const board = rows.map(([n, v], i) => `<tr><td class="l">${n}</td><td class="${i === 0 ? "lit" : ""}">${v.toFixed(3)}</td></tr>`).join("");
  const line = { Floodlight: "We beat the blind guess this week.", Elo: "Elo edged us this week.", "Blind guess": "A week for the blind guess; the season record is below." }[rows[0][0]];
  const over = withElo.length && withElo.length < games.length ? ` Log loss over the ${withElo.length} games with an Elo forecast.` : "";
  return frame("Chaos meter · this week", `
<div class="h-big"><b>${counts.draw + counts.upset}</b><span>favourites slipped<br><span class="h-dim">we expected ${Math.round(expected)} of ${games.length}</span></span></div>
<div class="h-dots" role="img" aria-label="${counts.called} called, ${counts.draw} draws, ${counts.upset} upsets">${dots}</div>
<p class="h-key"><span><i class="called"></i>Called ${counts.called}</span><span><i class="draw"></i>Draw ${counts.draw}</span><span><i class="upset"></i>Upset ${counts.upset}</span></p>
<table class="board h-tight"><thead><tr><th class="l">Log loss this week</th><th>lower wins</th></tr></thead><tbody>${board}</tbody></table>
<p class="note">${line}${over}</p>`, "s4");
}

function lateShow() {
  const games = D.highlights?.late_games;
  if (!games) return "";
  const minutes = (c) => c.split("+").reduce((s, x) => s + Number(x), 0);
  const rows = games.filter((g) => Date.parse(g.kickoff) <= D.now && Date.parse(g.kickoff) > D.now - 7 * DAY)
    .sort((a, b) => minutes(b.clock) - minutes(a.clock)).slice(0, 3).map((g) => {
      const m = D.byKey.get(`${g.competition}/${g.id}`);
      if (!m) return "";
      const who = g.player ? `${esc(g.player)}${g.own_goal ? " (og)" : ""} · ` : "";
      return `<li><span class="h-late-min">${esc(g.clock)}&rsquo;</span>${fixture(m, result(m))}<small>${who}was ${score(g.at_85)} at 85&rsquo;</small></li>`;
    }).join("");
  return rows ? frame("The late show · after 85&rsquo;", `<ol class="h-list h-late">${rows}</ol>
<p class="note">Goals from the 85th minute on that changed this week&rsquo;s results.</p>`, "s4") : "";
}

function exact() {
  const hits = D.week.filter((m) => m.call && m.call[0] === m.score[0] && m.call[1] === m.score[1]).sort((a, b) => a.call[2] - b.call[2]);
  if (!hits.length) return "";
  const best = hits[0];
  const chips = hits.map((m) => `<li><a href="${matchHref(m)}" title="${esc(`${homeName(m)} v ${awayName(m)}`)}">${clubCrest(m.home_id, "inline")}<b>${score(m.score)}</b>${clubCrest(m.away_id, "inline")}<span class="h-p">${pct1(m.call[2])}</span></a></li>`).join("");
  return frame("Called it exactly", `
<div class="h-big"><b>${hits.length}</b><span>exact score${hits.length === 1 ? "" : "s"} called<br><span class="h-dim">out of ${D.week.length} games</span></span></div>
<p class="h-lede">Rarest: ${esc(homeName(best))} ${score(best.score)} ${esc(awayName(best))}, which we gave <b class="h-amber">${pct1(best.call[2])}</b> (1 in ${Math.round(1 / best.call[2])}).</p>
<ul class="h-chips">${chips}</ul>`, "s4");
}

function legs() {
  const r = D.highlights?.runners;
  if (!r?.speed.length) return "";
  const rows = r.speed.map((p) => `<li><span class="h-who">${clubCrest(p.club_id, "inline")}<span class="h-nm" title="${esc(p.player)}">${esc(player(p.player))}</span></span>
<span class="h-track"><i style="width:${(clamp((p.top_speed - 30) / 6) * 100).toFixed(0)}%"></i></span><b>${p.top_speed.toFixed(1)}</b></li>`).join("");
  const d = r.distance[0];
  const ground = d ? `<p class="h-lede">Most ground: <b>${esc(d.player)}</b> (${esc(nameOf(d.club_id))}), <b class="h-amber">${d.distance.toFixed(1)} km</b>.</p>` : "";
  return frame(`Fastest legs · UCL matchday ${r.md}`, `<ol class="h-list h-bars h-speed">${rows}</ol>${ground}
<p class="note">Top speed in km/h; bars start at 30. UEFA tracking data.</p>`, "s4");
}

/* ---------- coming up ---------- */
function bigGame() {
  const ranked = D.next.map((m) => ({ m, s: stakeOf(m) })).filter((x) => x.s && x.s.mult >= 1).sort((a, b) => b.s.mult - a.s.mult);
  if (!ranked.length) return "";
  const { m, s } = ranked[0];
  const [win, draw, loss] = s.id === m.home_id ? s.v : [...s.v].reverse();
  const word = s.k === "title" && m.comp === UCL ? "winning" : raceLabel(m.comp, s.k).toLowerCase();
  const fav = pick(m.p);
  const heads = ["Home", "Draw", "Away"].map((h, i) => `<th>${h}<small>${pct1(m.p[i])}</small></th>`).join("");
  const body = m.stakes.teams.flatMap((t) => Object.entries(t).filter(([k, v]) => BIG_STAKE[k] && Array.isArray(v) && Math.max(...v) - Math.min(...v) >= 2)
    .map(([k, v]) => `<tr><td class="l">${club(t.id, t.name)} <span class="h-dim">${raceLabel(m.comp, k)}</span></td>${v.map((x, i) => `<td class="${i === fav ? "lit" : ""}">${pct(x)}</td>`).join("")}</tr>`)).join("");
  const rest = ranked.slice(1, 4).map(({ m: x, s: t }) => `<li><span class="h-when">${compBySlug[x.comp].short} · ${kick(x.kickoff)}</span>${fixture(x, versus)}
<small>${raceLabel(x.comp, t.k)}: ${esc(nameOf(t.id, t.name))} ${pct(Math.min(...t.v))}–${pct(Math.max(...t.v))}</small></li>`).join("");
  const date = new Date(m.kickoff).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
  return frame("The game that matters most", `
<div class="h-bg-head">
  <div>
    <p class="h-when">${compBySlug[m.comp].label} · ${date}, ${clock(m.kickoff)}</p>
    <p class="h-scoreline h-sm">${club(m.home_id, m.home, "row")}${versus}${club(m.away_id, m.away, "row")}</p>
    <p class="h-lede">${esc(nameOf(s.id, s.name))}&rsquo;s ${word} chance: <b class="h-amber">${pct(win)}</b> with a win, <b>${pct(draw)}</b> with a draw, <b>${pct(loss)}</b> with a defeat.</p>
  </div>
  <div class="h-swing" role="img" aria-label="${Math.round(Math.max(...s.v) - Math.min(...s.v))} point swing"><b>${Math.round(Math.max(...s.v) - Math.min(...s.v))}</b><span>point<br>swing</span></div>
</div>
<div class="scroll"><table class="board h-tight h-stakes"><thead><tr><th class="l">If it ends…</th>${heads}</tr></thead><tbody>${body}</tbody></table></div>
${rest ? `<ol class="h-list h-next">${rest}</ol>` : ""}${more("Match page", matchHref(m))}`, "s6");
}

function watchability() {
  const rows = D.next.map((m) => {
    const a = D.clubs.get(m.home_id)?.rating, b = D.clubs.get(m.away_id)?.rating;
    return a == null || b == null || !m.exp ? null : { m, q: (a + b) / 2, c: entropy(m.p), s: stakeOf(m)?.mult ?? 0, g: m.exp[0] + m.exp[1] };
  }).filter(Boolean);
  if (rows.length < 3) return "";
  const scale = (k) => {
    const lo = Math.min(...rows.map((r) => r[k])), hi = Math.max(...rows.map((r) => r[k]));
    return (v) => (hi > lo ? (v - lo) / (hi - lo) : 0.5);
  };
  const q = scale("q"), g = scale("g");
  for (const r of rows) {
    r.bars = [q(r.q), clamp((r.c - 0.6) / 0.4), Math.min(1, r.s / 2.5), g(r.g)];
    r.score = Math.round(100 * (0.35 * r.bars[0] + 0.25 * r.bars[1] + 0.25 * r.bars[2] + 0.15 * r.bars[3]));
  }
  const labels = ["Quality", "Closeness", "Stakes", "Goals"];
  const body = rows.sort((a, b) => b.score - a.score).slice(0, 6).map((r, i) => {
    const said = r.bars.map((b, j) => `${labels[j]} ${Math.round(b * 100)}`).join(", ");
    const bars = r.bars.map((b) => `<i><b style="height:${Math.max(6, b * 100).toFixed(0)}%"></b></i>`).join("");
    return `<tr><td class="rk">${String(i + 1).padStart(2, "0")}</td><td class="l h-when">${compBySlug[r.m.comp].short} · ${kick(r.m.kickoff)}</td>
<td class="l h-game">${fixture(r.m, versus)}</td><td class="h-q"><span class="h-qcsg" role="img" aria-label="${said}" data-tip="${said}">${bars}</span></td>
<td class="h-score"><a href="${matchHref(r.m)}" title="Match page">${r.score}</a></td></tr>`;
  }).join("");
  return frame("Watchability · next 7 days", `<div class="scroll"><table class="board h-watch"><thead><tr><th></th><th class="l">When</th><th class="l">Game</th><th class="h-q">Q C S G</th><th>Score</th></tr></thead><tbody>${body}</tbody></table></div>
<p class="note">Q quality (both clubs&rsquo; ratings) · C closeness (how even the three chances are) · S stakes (the biggest swing over its race bar) · G expected goals. Weighted 35 · 25 · 25 · 15.</p>`, "s6");
}

function specials() {
  const n = D.next;
  if (n.length < 3) return "";
  const most = (list, f) => list.reduce((a, b) => (f(b) > f(a) ? b : a));
  const side = (m, i) => (i === 0 ? [m.home_id, homeName(m), awayName(m), "v"] : [m.away_id, awayName(m), homeName(m), "at"]);
  const crests = (m) => `${clubCrest(m.home_id, "row")}${clubCrest(m.away_id, "row")}`;
  const names = (m) => `${esc(homeName(m))} v ${esc(awayName(m))}`;
  const tile = (label, m, value, text) => `<li><a class="h-tile" href="${matchHref(m)}"><span class="h-lab">${label}</span><span class="h-val">${value}</span><small>${text}</small></a></li>`;
  const tiles = [];
  const banker = most(n, (m) => Math.max(...m.p));
  const [bid, bname, bopp, bsep] = side(banker, pick(banker.p));
  if (pick(banker.p) !== 1) tiles.push(tile("Banker", banker, `${clubCrest(bid, "card")}<b class="h-num">${pct1(Math.max(...banker.p))}</b>`, `${esc(bname)} ${bsep} ${esc(bopp)}`));
  const giants = n.filter((m) => pick(m.p) !== 1 && (D.clubs.get(pick(m.p) === 0 ? m.home_id : m.away_id)?.rating_rank ?? 99) <= 8);
  if (giants.length) {
    const g = most(giants, (m) => -Math.max(...m.p));
    const [gid, gname, gopp] = side(g, pick(g.p));
    tiles.push(tile("Giant at risk", g, `${clubCrest(gid, "card")}<b class="h-num">${pct1(Math.max(...g.p))}</b>`, `${esc(gname)} to beat ${esc(gopp)}`));
  }
  const goals = n.filter((m) => m !== banker && m.o25 != null);
  if (goals.length) { const f = most(goals, (m) => m.o25); tiles.push(tile("Goal fest", f, `${crests(f)}<b class="h-num">${pct1(f.o25)}</b>`, `over 2.5 goals · ${names(f)}`)); }
  const nil = (m) => (m.top || []).find(([h, a]) => h === 0 && a === 0)?.[2] ?? 0;
  const dull = most(n, nil);
  if (nil(dull) > 0) tiles.push(tile("Likeliest 0–0", dull, `${crests(dull)}<b class="h-num">${pct1(nil(dull))}</b>`, names(dull)));
  const coin = most(n, (m) => entropy(m.p));
  tiles.push(tile("Coin flip", coin, `${crests(coin)}<b class="h-num h-sm3">${coin.p.map((x) => Math.round(x * 100)).join("·")}</b>`, names(coin)));
  const slips = n.reduce((s, m) => s + 1 - Math.max(...m.p), 0);
  tiles.push(`<li><a class="h-tile" href="#matches"><span class="h-lab">Chaos forecast</span><span class="h-val"><b class="h-num">${Math.round(slips)}</b><span class="h-of">of ${n.length}</span></span><small>favourites we expect to slip in the next seven days</small></a></li>`);
  return frame("Specials · next 7 days", `<ul class="h-tiles">${tiles.join("")}</ul>`, "s12");
}

/* ---------- the season ---------- */
function prevRanks() {
  const base = baseWeek(D.ratings, D.clubsRun);
  if (!base) return null;
  const ids = [...D.clubs.keys()].filter((id) => base.clubs[id]).sort((a, b) => base.clubs[b][0] - base.clubs[a][0]);
  return new Map(ids.map((id, i) => [id, i + 1]));
}

function power() {
  const list = [...D.clubs.values()].sort((a, b) => a.rating_rank - b.rating_rank).slice(0, 10);
  const prev = prevRanks();
  const rows = list.map((c) => {
    const move = !prev ? "" : prev.has(c.id) ? mv(prev.get(c.id) - c.rating_rank) : '<span class="mv new">new</span>';
    return `<tr><td class="rk">${String(c.rating_rank).padStart(2, "0")}</td><td class="h-mvc">${move}</td><td class="l">${club(c.id, c.name, "row")}</td>
<td class="l h-dim">${compBySlug[c.league]?.short ?? ""}</td><td class="b">${c.rating.toFixed(1)}<span class="h-hair"><i style="width:${(clamp((c.rating - 60) / 40) * 100).toFixed(0)}%"></i></span></td>
<td>${c.attack.toFixed(1)}</td><td>${c.defense.toFixed(1)}</td></tr>`;
  }).join("");
  const since = D.base ? ` Arrows: places since Monday ${utcDay(D.base)}.` : "";
  return frame("Power ranking · Europe", `<div class="scroll"><table class="board h-power"><thead><tr><th class="rk">#</th><th></th><th class="l">Club</th><th class="l"></th><th>Rating</th><th>Att</th><th>Def</th></tr></thead><tbody>${rows}</tbody></table></div>
<p class="note">One scale for ${D.clubs.size} clubs.${since}</p>${more("Full ranking", "#clubs")}`, "s5");
}

function strengthMap() {
  const pts = [...D.clubs.values()].sort((a, b) => a.rating_rank - b.rating_rank).slice(0, 32);
  if (pts.length < 8) return "";
  const xs = pts.map((p) => p.attack), ys = pts.map((p) => p.defense);
  const x0 = Math.min(...xs) - 1.5, x1 = Math.max(...xs) + 1.5, y0 = Math.min(...ys) - 1.5, y1 = Math.max(...ys) + 1.5;
  const median = (v) => [...v].sort((a, b) => a - b)[v.length >> 1];
  const X = (v) => ((v - x0) / (x1 - x0)) * 100, Y = (v) => 100 - ((v - y0) / (y1 - y0)) * 100;
  // Labels go right, left, above or below a crest, wherever they clear every crest and earlier label (a 640 × 400 guide).
  const W = 640, H = 400, LABELLED = 14, boxes = [];
  const centre = (p) => [(X(p.attack) / 100) * W, (Y(p.defense) / 100) * H];
  for (const p of pts.slice(0, LABELLED)) { const [cx, cy] = centre(p); boxes.push([cx - 12, cy - 12, cx + 12, cy + 12]); }
  const free = (b) => b[0] >= 0 && b[2] <= W && b[1] >= 0 && b[3] <= H && boxes.every((o) => b[2] < o[0] || b[0] > o[2] || b[3] < o[1] || b[1] > o[3]);
  const marks = pts.map((p, i) => {
    const tip = esc(`${p.name} · attack ${p.attack.toFixed(1)} · defence ${p.defense.toFixed(1)}`);
    const pos = `left:${X(p.attack).toFixed(2)}%;top:${Y(p.defense).toFixed(2)}%`;
    if (i >= LABELLED) return `<a class="h-pt dot" href="#clubs/${p.slug}" style="${pos}" data-tip="${tip}" aria-label="${esc(p.name)}"><i></i></a>`;
    const [cx, cy] = centre(p), w = p.name.length * 7.2 + 6;
    const spots = [["r", [cx + 14, cy - 6, cx + 14 + w, cy + 6]], ["l", [cx - 14 - w, cy - 6, cx - 14, cy + 6]],
      ["t", [cx - w / 2, cy - 28, cx + w / 2, cy - 15]], ["b", [cx - w / 2, cy + 15, cx + w / 2, cy + 28]]];
    const spot = spots.find(([, b]) => free(b));
    if (spot) boxes.push(spot[1]);
    return `<a class="h-pt" href="#clubs/${p.slug}" style="${pos}" data-tip="${tip}" aria-label="${esc(p.name)}">${clubCrest(p.id, "row") || "<i></i>"}${spot ? `<em class="${spot[0]}">${esc(p.name)}</em>` : ""}</a>`;
  }).join("");
  const ticks = (lo, hi) => { const out = []; for (let v = Math.ceil(lo / 5) * 5; v <= hi; v += 5) out.push(v); return out; };
  const grid = ticks(x0, x1).map((v) => `<span class="gx" style="left:${X(v).toFixed(2)}%"><b>${v}</b></span>`).join("")
    + ticks(y0, y1).map((v) => `<span class="gy" style="top:${Y(v).toFixed(2)}%"><b>${v}</b></span>`).join("");
  return frame("Strength map · Europe&rsquo;s top 32", `
<div class="h-plot" role="group" aria-label="Attack against defence for Europe's 32 highest-rated clubs">${grid}
<span class="mx" style="left:${X(median(xs)).toFixed(2)}%"></span><span class="my" style="top:${Y(median(ys)).toFixed(2)}%"></span>
<span class="q q1">Complete</span><span class="q q2">Built on defence</span><span class="q q3">Built on attack</span><span class="q q4">Chasing</span>
${marks}<span class="h-ax h-axx">Attack →</span><span class="h-ax h-axy">Defence ↑</span></div>
<p class="note">Crests: the top ${LABELLED} by rating. Dashed lines: the medians of these 32. Defence is higher when a club concedes less.</p>`, "s7");
}

/* a diverging bar row: positive to the right in green, negative to the left in red */
function diverging(id, name, d, scale, digits) {
  const sign = d > 0 ? "pos" : "neg";
  return `<li>${club(id, name)}<span class="h-dv ${sign}"><i style="width:${((Math.abs(d) / scale) * 50).toFixed(1)}%"></i></span><b class="${sign}">${d > 0 ? "+" : "−"}${Math.abs(d).toFixed(digits)}</b></li>`;
}

function luck() {
  const table = new Map();
  for (const m of D.matches) {
    if (m.comp === UCL || !m.score || !m.xg_p) continue;
    const pts = [[3, 0], [1, 1], [0, 3]][outcome(m.score)];
    [m.home_id, m.away_id].forEach((id, i) => {
      const t = table.get(id) || { pts: 0, xpts: 0 };
      t.pts += pts[i];
      t.xpts += 3 * m.xg_p[i === 0 ? 0 : 2] + m.xg_p[1];
      table.set(id, t);
    });
  }
  const list = [...table].map(([id, t]) => ({ id, ...t, d: t.pts - t.xpts })).sort((a, b) => b.d - a.d);
  if (list.length < 8) return "";
  const lucky = list.slice(0, 4), unlucky = list.slice(-4).reverse();
  const scale = Math.max(...[...lucky, ...unlucky].map((x) => Math.abs(x.d)));
  const top = lucky[0];
  return frame("Luck ledger", `
<p class="h-sub">More points than their chances earned</p><ol class="h-list h-bars h-luck">${lucky.map((x) => diverging(x.id, "", x.d, scale, 1)).join("")}</ol>
<p class="h-sub">Fewer</p><ol class="h-list h-bars h-luck">${unlucky.map((x) => diverging(x.id, "", x.d, scale, 1)).join("")}</ol>
<p class="note">League points minus on-chances points (3 × win + draw from each game&rsquo;s xG). ${esc(nameOf(top.id))}: ${top.pts} points from chances worth ${top.xpts.toFixed(1)}.</p>`, "s3");
}

function boot() {
  const list = (D.highlights?.scorers || []).slice(0, 8);
  if (!list.length) return "";
  const most = list[0].league + list[0].ucl;
  const rows = list.map((s, i) => `<li><span class="h-rk">${String(i + 1).padStart(2, "0")}</span><span class="h-who">${clubCrest(s.club_id, "inline")}<span class="h-nm" title="${esc(s.player)}">${esc(player(s.player))}</span></span>
<span class="h-stack"><i class="lg" style="width:${((s.league / most) * 100).toFixed(0)}%"></i><i class="cl" style="width:${((s.ucl / most) * 100).toFixed(0)}%"></i></span><b>${s.league + s.ucl}</b></li>`).join("");
  return frame("Golden boot", `<ol class="h-list h-bars h-boot">${rows}</ol>
<p class="h-key"><span><i class="lg"></i>League</span><span><i class="cl"></i>Champions League</span></p>
<p class="note">Goals in all six competitions from match timelines, penalties included. ${esc(list[0].player)}: ${list[0].pens} pen${list[0].pens === 1 ? "" : "s"}.</p>`, "s3");
}

function movers() {
  const weeks = D.ratings?.weeks;
  if (!weeks || weeks.length < 5) return "";
  const w0 = weeks.at(-5);
  const list = [...D.clubs.values()].filter((c) => w0.clubs[c.id]).map((c) => ({
    c, d: c.rating - w0.clubs[c.id][0], series: [...weeks.slice(-8).map((w) => w.clubs[c.id]?.[0]).filter((v) => v != null), c.rating],
  })).sort((a, b) => b.d - a.d);
  const row = ({ c, d, series }) => `<li>${club(c.id, c.name)}${spark(series, 64, 22, false)}${mv(d, 1)}</li>`;
  return frame("Seismograph", `
<p class="h-sub">Risers since ${utcDay(w0.date)}</p><ol class="h-list h-bars h-movers">${list.slice(0, 3).map(row).join("")}</ol>
<p class="h-sub">Fallers</p><ol class="h-list h-bars h-movers">${list.slice(-3).reverse().map(row).join("")}</ol>
<p class="note">Club ratings on the last eight Mondays plus today.</p>`, "s3");
}

function latePoints() {
  const list = D.highlights?.late_points || [];
  const gain = list.filter((x) => x.points > 0).slice(0, 4), loss = list.filter((x) => x.points < 0).slice(-3).reverse();
  if (!gain.length && !loss.length) return "";
  const scale = Math.max(...[...gain, ...loss].map((x) => Math.abs(x.points)));
  const rows = (xs) => xs.map((x) => diverging(x.club_id, x.club, x.points, scale, 0)).join("");
  return frame("Points after 85&rsquo;", `
${gain.length ? `<p class="h-sub">Won late</p><ol class="h-list h-bars h-luck">${rows(gain)}</ol>` : ""}
${loss.length ? `<p class="h-sub">Thrown away late</p><ol class="h-list h-bars h-luck">${rows(loss)}</ol>` : ""}
<p class="note">Points at full time minus points at 85&rsquo;, every competition, games whose timelines add up to the score.</p>`, "s3");
}

/* ---------- Champions League ---------- */
function road() {
  const t = D.tables[UCL];
  if (!t?.teams?.length) return "";
  const stages = [["round16", "Last 16"], ["quarterfinal", "QF"], ["semifinal", "SF"], ["final", "Final"]];
  const cell = (v, lit) => `<td${lit ? ' class="lit"' : ""}><i class="h-bulb" style="background:${bulb(v, 100)}"></i>${pct(v)}</td>`;
  const rows = [...t.teams].sort((a, b) => b.title - a.title).slice(0, 10).map((x) => `<tr><td class="l">${club(x.id, x.name, "row")}</td><td class="h-dim">${x.position}</td>
${stages.map(([k]) => cell(x.stages?.[k] ?? 0)).join("")}${cell(x.title, true)}</tr>`).join("");
  return frame("Road to the final", `<div class="scroll"><table class="board h-road"><thead><tr><th class="l">Club</th><th>Now</th>${stages.map(([, h]) => `<th>${h}</th>`).join("")}<th>Win</th></tr></thead><tbody>${rows}</tbody></table></div>
<p class="note">${t.n_sim.toLocaleString("en-US")} simulated tournaments. Bulb brightness is the chance.</p>${more("Projected bracket", `#${UCL}`)}`, "s7");
}

function bubble() {
  const t = D.tables[UCL];
  if (!t?.teams?.length) return "";
  const near = (key) => t.teams.map((x) => ({ x, p: stakeNow(x, key) })).filter((r) => r.p > 4 && r.p < 96)
    .sort((a, b) => Math.abs(a.p - 50) - Math.abs(b.p - 50)).slice(0, 5).sort((a, b) => a.x.position - b.x.position);
  const rows = (list) => list.map(({ x, p }) => `<li><span class="h-rk">${x.position}</span>${club(x.id, x.name)}<span class="h-dim h-pts">${x.points} pts</span>
<span class="h-track"><i style="width:${p.toFixed(0)}%"></i><em></em></span><b>${pct(p)}</b></li>`).join("");
  const top8 = near("top8"), top24 = near("top24");
  const tie = t.bracket?.stages?.final?.[0];
  let final = "";
  if (tie) {
    const a = D.clubs.get(tie.team1_id), b = D.clubs.get(tie.team2_id);
    const link = a && b ? more("Play it in What if", `#whatif/${a.slug}/${b.slug}/final`) : "";
    final = `<div class="h-final"><span class="h-lab">Projected final</span>${club(tie.team1_id, tie.team1, "row")}${versus}${club(tie.team2_id, tie.team2, "row")}
<span class="h-dim">${esc(nameOf(tie.winner_id, tie.winner))} ${pct(tie.advance)}</span></div>${link}`;
  }
  if (!top8.length && !top24.length && !final) return "";
  const left = Math.round(t.remaining_fixtures / 18);
  return frame(`On the line${left > 0 && (top8.length || top24.length) ? ` · ${left} matchday${left === 1 ? "" : "s"} left` : ""}`, `
${top8.length ? `<p class="h-sub">Top 8: straight to the last 16</p><ol class="h-list h-bars h-bubble">${rows(top8)}</ol>` : ""}
${top24.length ? `<p class="h-sub">Top 24: into the play-offs</p><ol class="h-list h-bars h-bubble">${rows(top24)}</ol>` : ""}
${final}`, "s5");
}

/* ---------- the record ---------- */
function record() {
  const sc = D.scorecard;
  if (!sc?.all?.n) return "";
  const rows = COMPS.map((c) => {
    const v = sc.competitions?.[c.slug];
    if (!v?.n) return "";
    const elo = v.baselines?.elo?.log_loss;
    return `<tr><td class="l h-name">${c.label}</td><td>${v.n}</td><td>${Math.round((v.called / v.n) * 100)}%</td><td class="lit">${v.model.log_loss.toFixed(3)}</td>
<td>${elo == null ? "–" : elo.toFixed(3)}</td><td>${mv(LN3 - v.model.log_loss, 3)}</td></tr>`;
  }).join("");
  return frame("Our record · this season", `<div class="scroll"><table class="board"><thead><tr><th class="l">Competition</th><th>Games</th><th>Called</th><th>Log loss</th><th>Elo</th><th>vs guess</th></tr></thead><tbody>${rows}</tbody></table></div>
<p class="note">${sc.all.called} of ${sc.all.n} favourites called. Lower log loss is better; the blind guess scores ${LN3.toFixed(3)}.</p>${more("How we miss", "#model/misses")}`, "s8");
}

function calibration() {
  const bins = (D.scorecard?.all?.calibration || []).filter((b) => b.n > 0 && b.probability != null);
  if (!bins.length) return "";
  const dots = bins.map((b) => `<i style="left:${(b.probability * 100).toFixed(1)}%;bottom:${(b.observed * 100).toFixed(1)}%;--s:${Math.round(Math.max(5, Math.min(16, Math.sqrt(b.n) * 0.8)))}px"
data-tip="Said ${Math.round(b.probability * 100)}% · happened ${Math.round(b.observed * 100)}% · ${b.n} outcomes"></i>`).join("");
  return frame("When we say 70%", `<div class="h-calib" role="img" aria-label="Calibration: the chance we gave against how often it happened">
<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><line x1="0" y1="100" x2="100" y2="0"/></svg>${dots}
<span class="h-ax h-axx">We said →</span><span class="h-ax h-axy">It happened ↑</span></div>
<p class="note">Every outcome this season, binned by the chance we gave it. On the dashed line, 70% happens 70% of the time.</p>`, "s4");
}

/* ---------- page ---------- */
function safe(module) {
  try {
    return module();
  } catch (err) {
    console.error(err);
    return "";
  }
}

function page() {
  const span = (a, b) => `${utcDay(a)} – ${utcDay(b)}`;
  const ucl = D.tables[UCL];
  const sections = [
    ["", "", [hero, races]],
    ["The week that was", `${span(D.now - 7 * DAY, D.now)} · ${D.week.length} games`, [upsets, robbery, chaos, lateShow, exact, legs]],
    ["Coming up", `${span(D.now + DAY, D.now + 7 * DAY)} · ${D.next.length} games`, [bigGame, watchability, specials]],
    ["The season", "Ratings on one European scale", [power, strengthMap, luck, boot, movers, latePoints]],
    ["Champions League", ucl ? `${ucl.played_fixtures} games played · ${ucl.remaining_fixtures} to go` : "", [road, bubble]],
    ["Under the floodlights", "How the forecasts are doing", [record, calibration]],
  ];
  return sections.map(([title, sub, modules]) => {
    const body = modules.map(safe).join("");
    if (!body) return "";
    const band = title ? `<header class="h-band"><h2>${title}</h2><p>${sub}</p></header>` : "";
    return `${band}<div class="h-grid">${body}</div>`;
  }).join("");
}
