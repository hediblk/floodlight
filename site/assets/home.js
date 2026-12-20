import {
  COMPS, compBySlug, $, esc, num, pct, pct1, getJSON, setStatus, outcome, pick, clubName, clubCrest, clock, dayKey,
  bulb, baseWeek, utcDate, moveBadge, signed,
} from "./core.js";
import { placeLabel } from "./charts.js";
import { BIG_STAKE, PENDING, stakeKinds, stakeNow } from "./matches.js";

const DAY = 864e5, UCL = "champions-league", LN3 = Math.log(3);
const NOTE_ORDER = ["upset", "record", "winless", "unbeaten", "winning", "head_to_head", "clean_sheet", "scoring"];
let D = null, loading = null;

export async function showHome() {
  document.title = "Floodlight · Football forecasts";
  const el = $("view-home");
  if (!D) {
    loading ||= load();
    try { D = await loading; }
    catch (err) { loading = null; console.error(err); el.innerHTML = '<fieldset class="frame"><legend>This week</legend><p class="note">The summary could not be loaded. Try again shortly.</p></fieldset>'; return; }
    el.innerHTML = `<h1 class="vh">Floodlight: this week in European football</h1>${page()}`;
  }
  setStatus(D.run);
}

async function load() {
  const index = await getJSON("index.json"), run = index.reduce((a, b) => (a.generated_at > b.generated_at ? a : b)).generated_at;
  const year = (s) => s.split("/")[0];
  const [tables, fixtures, clubs, scorecard, highlights] = await Promise.all([
    Promise.all(COMPS.map((c) => getJSON(`${c.slug}.json`))), Promise.all(COMPS.map((c) => getJSON(`matches/${c.slug}.json`))),
    getJSON("clubs.json"), getJSON("scorecard.json").catch(() => null), getJSON("highlights.json").catch(() => null),
  ]);
  const [hist, ratings] = await Promise.all([
    Promise.all(COMPS.map((c, i) => getJSON(`history/${year(tables[i].season)}/${c.slug}.json`).catch(() => null))),
    getJSON(`history/${year(clubs.season)}/clubs.json`).catch(() => null),
  ]);
  const now = Date.parse(run), at = (m) => Date.parse(m.kickoff);
  const matches = fixtures.flatMap((f, i) => f.matches.map((m) => ({ ...m, comp: COMPS[i].slug })));
  const week = matches.filter((m) => m.score && m.p && at(m) <= now && at(m) > now - 7 * DAY);
  const next = matches.filter((m) => !m.score && m.p && !PENDING[m.status] && at(m) > now && at(m) <= now + 7 * DAY);
  const upsets = week.filter((m) => pick(m.p) !== outcome(m.score)).sort((a, b) => a.p[outcome(a.score)] - b.p[outcome(b.score)]);
  const shock = upsets[0] || null;
  const [detail, notes] = shock ? await Promise.all([
    getJSON(`match/${year(tables[COMPS.findIndex((c) => c.slug === shock.comp)].season)}/${shock.comp}/${shock.id}.json`).catch(() => null),
    getJSON(`notes/${shock.comp}.json`).catch(() => null),
  ]) : [null, null];
  return {
    run, now, matches, week, next, upsets, shock, detail, ratings, scorecard, highlights,
    note: shock ? [...(notes?.fixtures?.[shock.id]?.post || [])].sort((a, b) => NOTE_ORDER.indexOf(a.kind) - NOTE_ORDER.indexOf(b.kind))[0]?.text ?? null : null,
    tables: Object.fromEntries(COMPS.map((c, i) => [c.slug, tables[i]])), hist: Object.fromEntries(COMPS.map((c, i) => [c.slug, hist[i]])),
    clubs: new Map(clubs.clubs.map((c) => [c.id, c])), clubsRun: clubs.generated_at,
    byKey: new Map(matches.map((m) => [`${m.comp}/${m.id}`, m])), base: baseWeek(ratings, clubs.generated_at)?.date ?? null,
  };
}

const clamp = (v) => Math.max(0, Math.min(1, v));
const entropy = (p) => -p.reduce((s, x) => s + (x > 0 ? x * Math.log(x) : 0), 0) / LN3;
const kick = (iso) => `${new Date(iso).toLocaleDateString("en-GB", { weekday: "short" })} ${clock(iso)}`;
const score = (s) => `${s[0]}–${s[1]}`, nameOf = (id, fb = "") => D.clubs.get(id)?.name ?? fb;
const hName = (m) => nameOf(m.home_id, m.home), aName = (m) => nameOf(m.away_id, m.away), mHref = (m) => `#match/${m.comp}/${m.id}`;
const raceLbl = (s, k) => stakeKinds(s).find(([x]) => x === k)?.[1] ?? k;
const player = (n) => { const p = n.split(" "); return p.length > 1 ? `${p[0][0]}. ${p.slice(1).join(" ")}` : n; };
const more = (t, href) => `<a class="h-more" href="${href}">${t} →</a>`;
const club = (id, fb, sz = "inline") => { const c = D.clubs.get(id), l = clubName(id, c?.name ?? fb, sz); return c ? `<a class="h-club" href="#clubs/${c.slug}">${l}</a>` : `<span class="h-club">${l}</span>`; };
const fixture = (m, mid, sz = "inline") => `<span class="h-fix">${club(m.home_id, m.home, sz)}${mid}${club(m.away_id, m.away, sz)}</span>`;
const result = (m) => `<a class="h-sc" href="${mHref(m)}" title="Match page">${score(m.score)}</a>`;
const versus = '<span class="h-v">v</span>';
const wide = (l, t) => `<div class="scroll" role="region" tabindex="0" aria-label="${l}">${t}</div><p class="h-swipe">Swipe for more columns →</p>`;
const frame = (l, body, sp, cls = "") => (body ? `<fieldset class="frame h-${sp}${cls ? ` ${cls}` : ""}"><legend>${l}</legend>${body}</fieldset>` : "");
const mv = (d, digits = 0) => moveBadge(d, { digits, label: d === 0 ? "unchanged" : "" });
const diverging = (id, nm, d, scale, digs) => `<li>${club(id, nm)}<span class="h-dv ${d > 0 ? "pos" : "neg"}"><i style="width:${((Math.abs(d) / scale) * 50).toFixed(1)}%"></i></span><b class="${d > 0 ? "pos" : "neg"}">${signed(d, digs, true)}</b></li>`;

function spark(series, w = 84, h = 26, fixed = true) {
  const lo = fixed ? 0 : Math.min(...series), hi = fixed ? 100 : Math.max(lo + 1, ...series);
  const y = (v) => (h - 2 - ((v - lo) / (hi - lo)) * (h - 4)).toFixed(1), x = (i) => ((i * w) / Math.max(1, series.length - 1)).toFixed(1);
  return `<svg class="h-spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true">${fixed ? `<line x1="0" x2="${w}" y1="${y(50)}" y2="${y(50)}"/>` : ""}<polyline points="${series.map((v, i) => `${x(i)},${y(v)}`).join(" ")}"/><circle cx="${x(series.length - 1)}" cy="${y(series.at(-1))}" r="2.3"/></svg>`;
}

function stakeOf(m) {
  let best = null;
  for (const t of m.stakes?.teams || []) for (const [k, v] of Object.entries(t)) {
    if (!BIG_STAKE[k] || !Array.isArray(v)) continue;
    const mult = (Math.max(...v) - Math.min(...v)) / BIG_STAKE[k];
    if (!best || mult > best.mult) best = { mult, id: t.id, name: t.name, k, v };
  }
  return best;
}

function hero() {
  const m = D.shock;
  if (!m) return "";
  const r = outcome(m.score), p = m.p[r], winner = r === 0 ? hName(m) : r === 2 ? aName(m) : null;
  const gap = r === 1 || !m.xg ? 0 : (r === 0 ? 1 : -1) * (m.xg[0] - m.xg[1]);
  const xg = m.xg ? ` xG ${m.xg[0].toFixed(2)}–${m.xg[1].toFixed(2)}${r === 1 ? "." : gap >= 0.5 ? ": they had the better chances." : gap <= -0.5 ? ": the chances said otherwise." : ": close on chances."}` : "";
  let bestSwing = null;
  const h = D.hist[m.comp];
  if (h) {
    const day = m.kickoff.slice(0, 10), k0 = h.dates.findLastIndex((d) => d < day), k1 = h.dates.findIndex((d) => d > day);
    if (k0 >= 0 && k1 >= 0) for (const id of [m.home_id, m.away_id]) {
      const t = h.teams.find((x) => x.id === id);
      for (const k of m.comp === UCL ? ["top8", "title"] : ["title", "ucl", "releg"]) {
        const a = t?.[k]?.[k0], b = t?.[k]?.[k1];
        if (a != null && b != null && (!bestSwing || Math.abs(b - a) > Math.abs(bestSwing.b - bestSwing.a))) bestSwing = { id, k, a, b };
      }
    }
    if (bestSwing && Math.abs(bestSwing.b - bestSwing.a) < 3) bestSwing = null;
  }
  const moved = bestSwing ? ` ${esc(nameOf(bestSwing.id))}&rsquo;s ${bestSwing.k === "title" && m.comp === UCL ? "winning" : raceLbl(m.comp, bestSwing.k).toLowerCase()} chance went <b>${pct(bestSwing.a)} → ${pct(bestSwing.b)}</b>.` : "";
  const goals = (D.detail?.events || []).filter((e) => ["goal", "penalty_goal", "own_goal"].includes(e.type)).map((e) => ({ ...e, for: e.type === "own_goal" ? (e.side === "h" ? "a" : "h") : e.side }));
  let ruler = "";
  if (goals.length && goals.filter((g) => g.for === "h").length === m.score[0] && goals.filter((g) => g.for === "a").length === m.score[1]) {
    const won = ["h", null, "a"][r], end = Math.max(95, ...goals.map((g) => g.minute)), at = (min) => `${((Math.min(min, end) / end) * 100).toFixed(1)}%`;
    let hg = 0, ag = 0;
    const lbl = (g) => `${esc(g.players?.[0] ?? "")}${g.type === "own_goal" ? " (og)" : g.type === "penalty_goal" ? " (pen)" : ""}`;
    ruler = `<div class="h-ruler" aria-hidden="true"><span class="half" style="left:${at(45)}"></span>${goals.map((g) => `<i class="${g.for}${g.for === won ? " win" : ""}" style="left:${at(g.minute)}" data-tip="${esc(g.clock)}&rsquo; ${lbl(g)}"></i>`).join("")}<span class="l0">0&rsquo;</span><span class="lx" style="left:${at(45)}">45&rsquo;</span><span class="lx" style="left:${at(90)}">90&rsquo;</span></div>
      <ol class="h-feed" aria-label="Goals in order">${goals.map((g) => { if (g.for === "h") hg++; else ag++; return `<li${g.for === won ? ' class="win"' : ""}><span class="h-min">${esc(g.clock)}&rsquo;</span> ${lbl(g)} <b>${hg}–${ag}</b></li>`; }).join("")}</ol>`;
  }
  return frame(`Upset of the week · ${compBySlug[m.comp].label}${m.md ? ` · Matchday ${m.md}` : ""}`, `<div class="h-hero-in"><div class="h-hero-text">
    <p class="h-scoreline">${club(m.home_id, m.home, "card")}${result(m)}${club(m.away_id, m.away, "card")}</p>
    <p class="h-caption">${winner ? `We gave <b>${esc(winner)}</b> a <b>${pct1(p)}</b> chance` : `We gave the draw a <b>${pct1(p)}</b> chance`}, about 1 in ${Math.round(1 / p)}.${xg}</p>
    ${D.note || moved ? `<p class="h-caption">${D.note ? esc(D.note) : ""}${moved}</p>` : ""}${ruler}
    <p class="h-links">${more("Match page", mHref(m))}${more("That day&rsquo;s results", `#matches/${dayKey(new Date(m.kickoff))}`)}</p></div>
    <div class="numeral h-numeral" role="img" aria-label="${pct1(p)} chance given">${num(p * 100)}<sup>%</sup></div></div>`, "s7", "h-hero");
}

function races() {
  const rows = COMPS.map((c) => {
    const t = D.tables[c.slug]; if (!t?.teams?.length) return "";
    const [lead, second] = [...t.teams].sort((a, b) => b.title - a.title), h = D.hist[c.slug], past = h?.teams.find((x) => x.id === lead.id)?.title;
    const i = D.base && h ? h.dates.findLastIndex((d) => d < D.base) : -1, d = i >= 0 && past?.[i] != null ? Math.round(lead.title) - Math.round(past[i]) : null;
    return `<li><a class="h-comp" href="#${c.slug}" title="${c.label}">${c.short}</a><span class="h-who">${club(lead.id, lead.name, "row")}${second ? `<small>${esc(nameOf(second.id, second.name))} next, ${pct(second.title)}</small>` : ""}</span>${past?.length ? spark([...past, lead.title]) : '<span class="h-spark"></span>'}<span class="h-pc">${pct(lead.title)}</span>${mv(d) || "<span></span>"}</li>`;
  }).join("");
  return frame("Who wins it · six races", `<ol class="h-races-list">${rows}</ol><p class="note">${D.base ? `Arrows: points since Monday ${utcDate(D.base)}. ` : ""}<span>Line: the leader&rsquo;s chance since the season began.</span></p>`, "s5", "h-races");
}

function upsets() {
  const list = D.upsets.slice(1, 6), word = { won: "favourite won on xG", lost: "favourite outshot on xG", level: "level on xG" };
  return list.length ? frame("Upsets · chance we gave it", `<ol class="h-list h-upsets">${list.map((m) => `<li>${fixture(m, result(m))}<span class="h-ch">${pct1(m.p[outcome(m.score)])}</span><small>${compBySlug[m.comp].short} · ${outcome(m.score) === 1 ? "draw" : "upset"} · ${word[m.miss?.xg] ?? "no xG"}</small></li>`).join("")}</ol>${more("How we miss", "#model/misses")}`, "s6") : "";
}

function robbery() {
  const list = D.week.filter((m) => m.xg_p && m.xg && pick(m.xg_p) !== outcome(m.score)).map((m) => ({ m, gap: m.xg_p[pick(m.xg_p)] - m.xg_p[outcome(m.score)] })).sort((a, b) => b.gap - a.gap);
  if (!list.length) return "";
  const { m } = list[0], xp = m.xg_p, best = pick(xp), r = outcome(m.score), tot = m.xg[0] + m.xg[1];
  const others = list.slice(1, 3).map(({ m: o }) => `<li>${fixture(o, result(o))}<span class="h-dim">xG ${o.xg[0].toFixed(2)}–${o.xg[1].toFixed(2)}</span></li>`).join("");
  return frame("Robbery of the week", `<p class="h-scoreline h-sm">${club(m.home_id, m.home, "row")}${result(m)}${club(m.away_id, m.away, "row")}</p>
    <div class="h-xgbar" role="img" aria-label="xG ${m.xg[0].toFixed(2)} to ${m.xg[1].toFixed(2)}"><span style="width:${(tot > 0 ? (m.xg[0] / tot) * 100 : 50).toFixed(1)}%">${m.xg[0].toFixed(2)}</span><span>${m.xg[1].toFixed(2)}</span></div>
    <p class="h-lede">On those chances ${best === 1 ? "a draw comes up" : `${esc(best === 0 ? hName(m) : aName(m))} win`} <b class="h-amber">${Math.round(xp[best] * 100)} times in 100</b>. ${r === 1 ? "It ended level." : `${esc(r === 0 ? hName(m) : aName(m))} won it.`}</p>
    <p class="h-three"><span>Home ${pct1(xp[0])}</span><span>Draw ${pct1(xp[1])}</span><span>Away ${pct1(xp[2])}</span></p>
    ${others ? `<ol class="h-list h-mini">${others}</ol>` : ""}<p class="note">On chances: each side&rsquo;s goals drawn from its match xG. A description, not a forecast.</p>`, "s6");
}

function chaos() {
  const games = [...D.week].sort((a, b) => a.kickoff.localeCompare(b.kickoff));
  if (!games.length) return "";
  const counts = { called: 0, draw: 0, upset: 0 };
  const dots = games.map((m) => { const k = pick(m.p) === outcome(m.score) ? "called" : outcome(m.score) === 1 ? "draw" : "upset"; counts[k]++; return `<i class="${k}" data-tip="${esc(`${hName(m)} ${score(m.score)} ${aName(m)}`)}"></i>`; }).join("");
  const withElo = games.filter((m) => m.elo), ll = (ls, k) => ls.reduce((s, m) => s - Math.log(Math.max(m[k][outcome(m.score)], 1e-9)), 0) / ls.length;
  const rows = [["Blind guess", LN3], ...(withElo.length ? [["Floodlight", ll(withElo, "p")], ["Elo", ll(withElo, "elo")]] : [["Floodlight", ll(games, "p")]])].sort((a, b) => a[1] - b[1]);
  const line = { Floodlight: "We beat the blind guess this week.", Elo: "Elo edged us this week.", "Blind guess": "A week for the blind guess; the season record is below." }[rows[0][0]];
  return frame("Chaos meter · this week", `<div class="h-big"><b>${counts.draw + counts.upset}</b><span>favourites slipped<br><span class="h-dim">we expected ${Math.round(games.reduce((s, m) => s + 1 - Math.max(...m.p), 0))} of ${games.length}</span></span></div>
    <div class="h-dots" role="img" aria-label="${counts.called} called, ${counts.draw} draws, ${counts.upset} upsets">${dots}</div>
    <p class="h-key"><span><i class="called"></i>Called ${counts.called}</span><span><i class="draw"></i>Draw ${counts.draw}</span><span><i class="upset"></i>Upset ${counts.upset}</span></p>
    <table class="board h-tight"><thead><tr><th class="l">Log loss this week</th><th>lower wins</th></tr></thead><tbody>${rows.map(([n, v], i) => `<tr><td class="l">${n}</td><td class="${i ? "" : "lit"}">${v.toFixed(3)}</td></tr>`).join("")}</tbody></table>
    <p class="note">${line}${withElo.length && withElo.length < games.length ? ` Log loss over the ${withElo.length} games with an Elo forecast.` : ""}</p>`, "s6");
}

function lateShow() {
  const mins = (c) => c.split("+").reduce((s, x) => s + Number(x), 0);
  const rows = (D.highlights?.late_games || []).filter((g) => Date.parse(g.kickoff) <= D.now && Date.parse(g.kickoff) > D.now - 7 * DAY)
    .sort((a, b) => mins(b.clock) - mins(a.clock)).slice(0, 3).map((g) => {
      const m = D.byKey.get(`${g.competition}/${g.id}`);
      return m ? `<li><span class="h-late-min">${esc(g.clock)}&rsquo;</span>${fixture(m, result(m))}<small>${g.player ? `${esc(g.player)}${g.own_goal ? " (og)" : ""} · ` : ""}was ${score(g.at_85)} at 85&rsquo;</small></li>` : "";
    }).join("");
  return rows ? frame("The late show · after 85&rsquo;", `<ol class="h-list h-late">${rows}</ol><p class="note">Goals from the 85th minute on that changed this week&rsquo;s results.</p>`, "s6") : "";
}

function bigGame() {
  const ranked = D.next.map((m) => ({ m, s: stakeOf(m) })).filter((x) => x.s?.mult >= 1).sort((a, b) => b.s.mult - a.s.mult);
  if (!ranked.length) return "";
  const { m, s } = ranked[0], [win, draw, loss] = s.id === m.home_id ? s.v : [...s.v].reverse(), fav = pick(m.p);
  const body = m.stakes.teams.flatMap((t) => Object.entries(t).filter(([k, v]) => BIG_STAKE[k] && Array.isArray(v) && Math.max(...v) - Math.min(...v) >= 2)
    .map(([k, v]) => `<tr><td class="l">${club(t.id, t.name)} <span class="h-dim">${raceLbl(m.comp, k)}</span></td>${v.map((x, i) => `<td class="${i === fav ? "lit" : ""}">${pct(x)}</td>`).join("")}</tr>`)).join("");
  const rest = ranked.slice(1, 4).map(({ m: x, s: t }) => `<li><span class="h-when">${compBySlug[x.comp].short} · ${kick(x.kickoff)}</span>${fixture(x, versus)}<small>${raceLbl(x.comp, t.k)}: ${esc(nameOf(t.id, t.name))} ${pct(Math.min(...t.v))}–${pct(Math.max(...t.v))}</small></li>`).join("");
  const sw = Math.round(Math.max(...s.v) - Math.min(...s.v));
  return frame("The game that matters most", `<div class="h-bg-head"><div><p class="h-when">${compBySlug[m.comp].label} · ${new Date(m.kickoff).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })}, ${clock(m.kickoff)}</p>
    <p class="h-scoreline h-sm">${club(m.home_id, m.home, "row")}${versus}${club(m.away_id, m.away, "row")}</p>
    <p class="h-lede">${esc(nameOf(s.id, s.name))}&rsquo;s ${s.k === "title" && m.comp === UCL ? "winning" : raceLbl(m.comp, s.k).toLowerCase()} chance: <b class="h-amber">${pct(win)}</b> with a win, <b>${pct(draw)}</b> with a draw, <b>${pct(loss)}</b> with a defeat.</p></div>
    <div class="h-swing" role="img" aria-label="${sw} point swing"><b>${sw}</b><span>point<br>swing</span></div></div>
    <div class="scroll"><table class="board h-tight h-stakes"><thead><tr><th class="l">If it ends…</th>${["Home", "Draw", "Away"].map((h, i) => `<th>${h}<small>${pct1(m.p[i])}</small></th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>
    ${rest ? `<ol class="h-list h-next">${rest}</ol>` : ""}${more("Match page", mHref(m))}`, "s6");
}

function watchability() {
  const rows = D.next.map((m) => {
    const a = D.clubs.get(m.home_id)?.rating, b = D.clubs.get(m.away_id)?.rating;
    return a == null || b == null || !m.exp ? null : { m, q: (a + b) / 2, c: entropy(m.p), s: stakeOf(m)?.mult ?? 0, g: m.exp[0] + m.exp[1] };
  }).filter(Boolean);
  if (rows.length < 3) return "";
  const sc = (k) => { const lo = Math.min(...rows.map((r) => r[k])), hi = Math.max(...rows.map((r) => r[k])); return (v) => (hi > lo ? (v - lo) / (hi - lo) : 0.5); };
  const q = sc("q"), g = sc("g"), labels = ["Quality", "Closeness", "Stakes", "Goals"];
  rows.forEach((r) => { r.bars = [q(r.q), clamp((r.c - 0.6) / 0.4), Math.min(1, r.s / 2.5), g(r.g)]; r.score = Math.round(100 * (0.35 * r.bars[0] + 0.25 * r.bars[1] + 0.25 * r.bars[2] + 0.15 * r.bars[3])); });
  const body = rows.sort((a, b) => b.score - a.score).slice(0, 6).map((r, i) => {
    const said = r.bars.map((b, j) => `${labels[j]} ${Math.round(b * 100)}`).join(", ");
    return `<tr><td class="rk">${String(i + 1).padStart(2, "0")}</td><td class="l h-when">${compBySlug[r.m.comp].short} · ${kick(r.m.kickoff)}</td><td class="l h-game">${fixture(r.m, versus)}</td>
      <td class="h-q"><span class="h-qcsg" role="img" aria-label="${said}" data-tip="${said}">${r.bars.map((b) => `<i><b style="height:${Math.max(6, b * 100).toFixed(0)}%"></b></i>`).join("")}</span></td><td class="h-score"><a href="${mHref(r.m)}" title="Match page">${r.score}</a></td></tr>`;
  }).join("");
  return frame("Watchability · next 7 days", `<div class="scroll"><table class="board h-watch"><thead><tr><th></th><th class="l">When</th><th class="l">Game</th><th class="h-q">Q C S G</th><th>Score</th></tr></thead><tbody>${body}</tbody></table></div>
    <p class="note">The score ranks this week&rsquo;s games against each other, 0–100. Q quality (both clubs&rsquo; ratings) · C closeness (how even the three chances are) · S stakes (the biggest swing over its race bar) · G expected goals, weighted 35 · 25 · 25 · 15. Quality and goals run from this week&rsquo;s lowest to its highest.</p>`, "s6");
}

function specials() {
  const n = D.next; if (n.length < 3) return "";
  const most = (ls, f) => ls.reduce((a, b) => (f(b) > f(a) ? b : a));
  const side = (m, i) => (i === 0 ? [m.home_id, hName(m), aName(m), "v"] : [m.away_id, aName(m), hName(m), "at"]);
  const crests = (m) => `${clubCrest(m.home_id, "row")}${clubCrest(m.away_id, "row")}`, names = (m) => `${esc(hName(m))} v ${esc(aName(m))}`;
  const tile = (l, m, v, t) => `<li><a class="h-tile" href="${mHref(m)}"><span class="h-lab">${l}</span><span class="h-val">${v}</span><small>${t}</small></a></li>`;
  const tiles = [], banker = most(n, (m) => Math.max(...m.p)), [bid, bn, bo, bs] = side(banker, pick(banker.p));
  if (pick(banker.p) !== 1) tiles.push(tile("Banker", banker, `${clubCrest(bid, "card")}<b class="h-num">${pct1(Math.max(...banker.p))}</b>`, `${esc(bn)} ${bs} ${esc(bo)}`));
  const giants = n.filter((m) => pick(m.p) !== 1 && (D.clubs.get(pick(m.p) === 0 ? m.home_id : m.away_id)?.rating_rank ?? 99) <= 8);
  if (giants.length) { const g = most(giants, (m) => -Math.max(...m.p)), [gid, gn, go] = side(g, pick(g.p)); tiles.push(tile("Giant at risk", g, `${clubCrest(gid, "card")}<b class="h-num">${pct1(Math.max(...g.p))}</b>`, `${esc(gn)} to beat ${esc(go)}`)); }
  const goals = n.filter((m) => m !== banker && m.o25 != null);
  if (goals.length) { const f = most(goals, (m) => m.o25); tiles.push(tile("Goal fest", f, `${crests(f)}<b class="h-num">${pct1(f.o25)}</b>`, `over 2.5 goals · ${names(f)}`)); }
  const nil = (m) => (m.top || []).find(([h, a]) => h === 0 && a === 0)?.[2] ?? 0, dull = most(n, nil);
  if (nil(dull) > 0) tiles.push(tile("Likeliest 0–0", dull, `${crests(dull)}<b class="h-num">${pct1(nil(dull))}</b>`, names(dull)));
  const coin = most(n, (m) => entropy(m.p));
  tiles.push(tile("Coin flip", coin, `${crests(coin)}<b class="h-num h-sm3">${coin.p.map((x) => Math.round(x * 100)).join("·")}</b>`, names(coin)));
  tiles.push(`<li><a class="h-tile" href="#matches"><span class="h-lab">Chaos forecast</span><span class="h-val"><b class="h-num">${Math.round(n.reduce((s, m) => s + 1 - Math.max(...m.p), 0))}</b><span class="h-of">of ${n.length}</span></span><small>favourites we expect to slip in the next seven days</small></a></li>`);
  return frame("Specials · next 7 days", `<ul class="h-tiles">${tiles.join("")}</ul>`, "s12");
}

function power() {
  const base = baseWeek(D.ratings, D.clubsRun);
  const prev = base ? new Map([...D.clubs.keys()].filter((id) => base.clubs[id]).sort((a, b) => base.clubs[b][0] - base.clubs[a][0]).map((id, i) => [id, i + 1])) : null;
  const rows = [...D.clubs.values()].sort((a, b) => a.rating_rank - b.rating_rank).slice(0, 10).map((c) => `<tr><td class="rk">${String(c.rating_rank).padStart(2, "0")}</td>
    <td class="h-mvc">${!prev ? "" : prev.has(c.id) ? mv(prev.get(c.id) - c.rating_rank) : '<span class="mv new">new</span>'}</td>
    <td class="l">${club(c.id, c.name, "row")}</td><td class="l h-dim">${compBySlug[c.league]?.short ?? ""}</td>
    <td class="b">${c.rating.toFixed(1)}<span class="h-hair"><i style="width:${(clamp((c.rating - 60) / 40) * 100).toFixed(0)}%"></i></span></td><td>${c.attack.toFixed(1)}</td><td>${c.defense.toFixed(1)}</td></tr>`).join("");
  return frame("Power ranking · Europe", `${wide("Power ranking", `<table class="board h-power"><thead><tr><th class="rk">#</th><th></th><th class="l">Club</th><th class="l"></th><th>Rating</th><th>Att</th><th>Def</th></tr></thead><tbody>${rows}</tbody></table>`)}
    <p class="note">One scale for ${D.clubs.size} clubs.${D.base ? ` Arrows: places since Monday ${utcDate(D.base)}.` : ""}</p>${more("Full ranking", "#clubs")}`, "s5");
}

function strengthMap() {
  const pts = [...D.clubs.values()].sort((a, b) => a.rating_rank - b.rating_rank).slice(0, 32);
  if (pts.length < 8) return "";
  const xs = pts.map((p) => p.attack), ys = pts.map((p) => p.defense), x0 = Math.min(...xs) - 1.5, x1 = Math.max(...xs) + 1.5, y0 = Math.min(...ys) - 1.5, y1 = Math.max(...ys) + 1.5;
  const med = (v) => [...v].sort((a, b) => a - b)[v.length >> 1], X = (v) => ((v - x0) / (x1 - x0)) * 100, Y = (v) => 100 - ((v - y0) / (y1 - y0)) * 100;
  const W = 640, H = 400, LABELLED = 14, boxes = pts.slice(0, LABELLED).map((p) => { const cx = (X(p.attack) / 100) * W, cy = (Y(p.defense) / 100) * H; return [cx - 12, cy - 12, cx + 12, cy + 12]; });
  const marks = pts.map((p, i) => {
    const tip = esc(`${p.name} · attack ${p.attack.toFixed(1)} · defence ${p.defense.toFixed(1)}`), pos = `left:${X(p.attack).toFixed(2)}%;top:${Y(p.defense).toFixed(2)}%`;
    if (i >= LABELLED) return `<a class="h-pt dot" href="#clubs/${p.slug}" style="${pos}" data-tip="${tip}" aria-label="${tip}"><i></i></a>`;
    const cx = (X(p.attack) / 100) * W, cy = (Y(p.defense) / 100) * H, w = p.name.length * 7.2 + 6;
    const spot = placeLabel(boxes, [
      { d: "r", box: [cx + 14, cy - 6, cx + 14 + w, cy + 6] }, { d: "l", box: [cx - 14 - w, cy - 6, cx - 14, cy + 6] },
      { d: "t", box: [cx - w / 2, cy - 28, cx + w / 2, cy - 15] }, { d: "b", box: [cx - w / 2, cy + 15, cx + w / 2, cy + 28] },
    ], [0, 0, W, H]);
    return `<a class="h-pt" href="#clubs/${p.slug}" style="${pos}" data-tip="${tip}" aria-label="${tip}">${clubCrest(p.id, "row") || "<i></i>"}${spot ? `<em class="${spot.d}">${esc(p.name)}</em>` : ""}</a>`;
  }).join("");
  const ticks = (lo, hi) => { const out = []; for (let v = Math.ceil(lo / 5) * 5; v <= hi; v += 5) out.push(v); return out; };
  const grid = ticks(x0, x1).map((v) => `<span class="gx" style="left:${X(v).toFixed(2)}%"><b>${v}</b></span>`).join("") + ticks(y0, y1).map((v) => `<span class="gy" style="top:${Y(v).toFixed(2)}%"><b>${v}</b></span>`).join("");
  return frame("Strength map · Europe&rsquo;s top 32", `<div class="h-plot" role="group" aria-label="Attack against defence for Europe's 32 highest-rated clubs">${grid}<span class="mx" style="left:${X(med(xs)).toFixed(2)}%"></span><span class="my" style="top:${Y(med(ys)).toFixed(2)}%"></span><span class="q q1">Complete</span><span class="q q2">Built on defence</span><span class="q q3">Built on attack</span><span class="q q4">Chasing</span>${marks}<span class="h-ax h-axx">Attack →</span><span class="h-ax h-axy">Defence ↑</span></div>
    <p class="note">Crests: the top ${LABELLED} by rating. Dashed lines: the medians of these 32. Defence is higher when a club concedes less.</p>`, "s7", "h-map");
}

function luck() {
  const tbl = new Map();
  for (const m of D.matches) {
    if (m.comp === UCL || !m.score || !m.xg_p) continue;
    const pts = [[3, 0], [1, 1], [0, 3]][outcome(m.score)];
    [m.home_id, m.away_id].forEach((id, i) => { const t = tbl.get(id) || { pts: 0, xpts: 0 }; t.pts += pts[i]; t.xpts += 3 * m.xg_p[i ? 2 : 0] + m.xg_p[1]; tbl.set(id, t); });
  }
  const list = [...tbl].map(([id, t]) => ({ id, ...t, d: t.pts - t.xpts })).sort((a, b) => b.d - a.d);
  if (list.length < 8) return "";
  const lucky = list.slice(0, 4), unlucky = list.slice(-4).reverse(), sc = Math.max(...[...lucky, ...unlucky].map((x) => Math.abs(x.d)));
  return frame("Luck ledger", `<p class="h-sub">More points than their chances earned</p><ol class="h-list h-bars h-luck">${lucky.map((x) => diverging(x.id, "", x.d, sc, 1)).join("")}</ol>
    <p class="h-sub">Fewer</p><ol class="h-list h-bars h-luck">${unlucky.map((x) => diverging(x.id, "", x.d, sc, 1)).join("")}</ol>
    <p class="note">League points minus on-chances points (3 × win + draw from each game&rsquo;s xG). ${esc(nameOf(lucky[0].id))}: ${lucky[0].pts} points from chances worth ${lucky[0].xpts.toFixed(1)}.</p>`, "s3");
}

function boot() {
  const list = (D.highlights?.scorers || []).slice(0, 8);
  if (!list.length) return "";
  const most = list[0].league + list[0].ucl;
  return frame("Golden boot", `<ol class="h-list h-bars h-boot">${list.map((s, i) => `<li><span class="h-rk">${String(i + 1).padStart(2, "0")}</span><span class="h-who">${clubCrest(s.club_id, "inline")}<span class="h-nm" title="${esc(s.player)}">${esc(player(s.player))}</span></span><span class="h-stack"><i class="lg" style="width:${((s.league / most) * 100).toFixed(0)}%"></i><i class="cl" style="width:${((s.ucl / most) * 100).toFixed(0)}%"></i></span><b>${s.league + s.ucl}</b></li>`).join("")}</ol>
    <p class="h-key"><span><i class="lg"></i>League</span><span><i class="cl"></i>Champions League</span></p><p class="note">Goals in all six competitions from match timelines, penalties included. ${esc(list[0].player)}: ${list[0].pens} pen${list[0].pens === 1 ? "" : "s"}.</p>`, "s3");
}

function movers() {
  const weeks = D.ratings?.weeks; if (!weeks || weeks.length < 5) return "";
  const w0 = weeks.at(-5), list = [...D.clubs.values()].filter((c) => w0.clubs[c.id]).map((c) => ({ c, d: c.rating - w0.clubs[c.id][0], s: [...weeks.slice(-8).map((w) => w.clubs[c.id]?.[0]).filter((v) => v != null), c.rating] })).sort((a, b) => b.d - a.d);
  const row = ({ c, d, s }) => `<li>${club(c.id, c.name)}${spark(s, 64, 22, false)}${mv(d, 1)}</li>`;
  return frame("Seismograph", `<p class="h-sub">Risers since ${utcDate(w0.date)}</p><ol class="h-list h-bars h-movers">${list.slice(0, 3).map(row).join("")}</ol><p class="h-sub">Fallers</p><ol class="h-list h-bars h-movers">${list.slice(-3).reverse().map(row).join("")}</ol><p class="note">Club ratings on the last eight Mondays plus today.</p>`, "s3");
}

function latePoints() {
  const list = D.highlights?.late_points || [], gain = list.filter((x) => x.points > 0).slice(0, 4), loss = list.filter((x) => x.points < 0).slice(-3).reverse();
  if (!gain.length && !loss.length) return "";
  const sc = Math.max(...[...gain, ...loss].map((x) => Math.abs(x.points)));
  return frame("Points after 85&rsquo;", `${gain.length ? `<p class="h-sub">Won late</p><ol class="h-list h-bars h-luck">${gain.map((x) => diverging(x.club_id, x.club, x.points, sc, 0)).join("")}</ol>` : ""}${loss.length ? `<p class="h-sub">Thrown away late</p><ol class="h-list h-bars h-luck">${loss.map((x) => diverging(x.club_id, x.club, x.points, sc, 0)).join("")}</ol>` : ""}<p class="note">Points at full time minus points at 85&rsquo;, every competition, games whose timelines add up to the score.</p>`, "s3");
}

function road() {
  const t = D.tables[UCL]; if (!t?.teams?.length) return "";
  const st = [["round16", "Last 16"], ["quarterfinal", "QF"], ["semifinal", "SF"], ["final", "Final"]];
  const cell = (v, lit) => `<td${lit ? ' class="lit"' : ""}><i class="h-bulb" style="background:${bulb(v, 100)}"></i>${pct(v)}</td>`;
  const rows = [...t.teams].sort((a, b) => b.title - a.title).slice(0, 10).map((x) => `<tr><td class="l">${club(x.id, x.name, "row")}</td><td class="h-dim">${x.position}</td>${st.map(([k]) => cell(x.stages?.[k] ?? 0)).join("")}${cell(x.title, true)}</tr>`).join("");
  return frame("Road to the final", `${wide("Road to the final", `<table class="board h-road"><thead><tr><th class="l">Club</th><th>Now</th>${st.map(([, h]) => `<th>${h}</th>`).join("")}<th>Win</th></tr></thead><tbody>${rows}</tbody></table>`)}<p class="note">${t.n_sim.toLocaleString("en-US")} simulated tournaments. Bulb brightness is the chance.</p>${more("Projected bracket", `#${UCL}`)}`, "s7");
}

function bubble() {
  const t = D.tables[UCL]; if (!t?.teams?.length) return "";
  const near = (k) => t.teams.map((x) => ({ x, p: stakeNow(x, k) })).filter((r) => r.p > 4 && r.p < 96).sort((a, b) => Math.abs(a.p - 50) - Math.abs(b.p - 50)).slice(0, 5).sort((a, b) => a.x.position - b.x.position);
  const rows = (ls) => ls.map(({ x, p }) => `<li><span class="h-rk">${x.position}</span>${club(x.id, x.name)}<span class="h-dim h-pts">${x.points} pts</span><span class="h-track"><i style="width:${p.toFixed(0)}%"></i><em></em></span><b>${pct(p)}</b></li>`).join("");
  const top8 = near("top8"), top24 = near("top24"), tie = t.bracket?.stages?.final?.[0];
  let fin = "";
  if (tie) {
    const a = D.clubs.get(tie.team1_id), b = D.clubs.get(tie.team2_id);
    fin = `<div class="h-final"><span class="h-lab">Projected final</span>${club(tie.team1_id, tie.team1, "row")}${versus}${club(tie.team2_id, tie.team2, "row")}<span class="h-dim">${esc(nameOf(tie.winner_id, tie.winner))} ${pct(tie.advance)}</span></div>${a && b ? more("Play it in What if", `#whatif/${a.slug}/${b.slug}/final`) : ""}`;
  }
  if (!top8.length && !top24.length && !fin) return "";
  const left = Math.round(t.remaining_fixtures / 18);
  return frame(`On the line${left > 0 && (top8.length || top24.length) ? ` · ${left} matchday${left === 1 ? "" : "s"} left` : ""}`, `${top8.length ? `<p class="h-sub">Top 8: straight to the last 16</p><ol class="h-list h-bars h-bubble">${rows(top8)}</ol>` : ""}${top24.length ? `<p class="h-sub">Top 24: into the play-offs</p><ol class="h-list h-bars h-bubble">${rows(top24)}</ol>` : ""}${fin}`, "s5");
}

function record() {
  const sc = D.scorecard; if (!sc?.all?.n) return "";
  const rows = COMPS.map((c) => { const v = sc.competitions?.[c.slug]; if (!v?.n) return ""; const elo = v.baselines?.elo?.log_loss; return `<tr><td class="l h-name">${c.label}</td><td>${v.n}</td><td>${Math.round((v.called / v.n) * 100)}%</td><td class="lit">${v.model.log_loss.toFixed(3)}</td><td>${elo == null ? "–" : elo.toFixed(3)}</td><td>${mv(LN3 - v.model.log_loss, 3)}</td></tr>`; }).join("");
  const hits = D.week.filter((m) => m.call && m.call[0] === m.score[0] && m.call[1] === m.score[1]).sort((a, b) => a.call[2] - b.call[2]);
  const exact = hits[0] ? `<p class="h-lede">This week we called <b class="h-amber">${hits.length}</b> exact score${hits.length === 1 ? "" : "s"} in ${D.week.length} games. The rarest: <a href="${mHref(hits[0])}">${esc(hName(hits[0]))} ${score(hits[0].score)} ${esc(aName(hits[0]))}</a>, given ${pct1(hits[0].call[2])}.</p>` : "";
  return frame("Our record · this season", `${wide("Our record by competition", `<table class="board"><thead><tr><th class="l">Competition</th><th>Games</th><th>Called</th><th>Log loss</th><th>Elo</th><th>vs guess</th></tr></thead><tbody>${rows}</tbody></table>`)}${exact}<p class="note">${sc.all.called} of ${sc.all.n} favourites called, ${sc.all.exact} exact scores. Lower log loss is better; the blind guess scores ${LN3.toFixed(3)}.</p>${more("How we miss", "#model/misses")}`, "s8");
}

function calibration() {
  const bins = (D.scorecard?.all?.calibration || []).filter((b) => b.n > 0 && b.probability != null);
  if (!bins.length) return "";
  const near = bins.find((b) => b.lo <= 0.7 && 0.7 < b.hi), said = (b) => `said ${Math.round(b.probability * 100)}%, happened ${Math.round(b.observed * 100)}% (${b.n} outcomes)`;
  return frame("When we say 70%", `<div class="h-calib" role="img" aria-label="${esc(`Calibration, the chance we gave against how often it happened: ${bins.map(said).join("; ")}`)}"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><line x1="0" y1="100" x2="100" y2="0"/></svg>${[0, 50, 100].map((v) => `<span class="tx" style="left:${v}%">${v}%</span><span class="ty" style="bottom:${v}%">${v}%</span>`).join("")}${bins.map((b) => `<i style="left:${(b.probability * 100).toFixed(1)}%;bottom:${(b.observed * 100).toFixed(1)}%;--s:${Math.round(Math.max(5, Math.min(16, Math.sqrt(b.n) * 0.8)))}px" data-tip="${said(b)}"></i>`).join("")}<span class="h-ax h-axx">We said →</span><span class="h-ax h-axy">It happened ↑</span></div>
    ${near ? `<p class="h-lede">Outcomes we gave ${Math.round(near.lo * 100)}–${Math.round(near.hi * 100)}% happened <b class="h-amber">${Math.round(near.observed * 100)}%</b> of the time (${near.n} outcomes).</p>` : ""}<p class="note">Every outcome this season, binned by the chance we gave it. On the dashed line, 70% happens 70% of the time.</p>`, "s4");
}

function page() {
  const span = (a, b) => `${utcDate(new Date(a).toISOString())} – ${utcDate(new Date(b).toISOString())}`, ucl = D.tables[UCL];
  return [
    ["", "", [hero, races]],
    ["Coming up", `${span(D.now + DAY, D.now + 7 * DAY)} · ${D.next.length} games`, [bigGame, watchability, specials]],
    ["The week that was", `${span(D.now - 7 * DAY, D.now)} · ${D.week.length} games`, [upsets, robbery, chaos, lateShow]],
    ["The season", "Ratings on one European scale", [power, strengthMap, luck, boot, movers, latePoints]],
    ["Champions League", ucl ? `${ucl.played_fixtures} games played · ${ucl.remaining_fixtures} to go` : "", [road, bubble]],
    ["Under the floodlights", "How the forecasts are doing", [record, calibration]],
  ].map(([t, sub, mods]) => {
    const body = mods.map((m) => { try { return m(); } catch (err) { console.error(err); return ""; } }).join("");
    return body ? `${t ? `<header class="h-band"><h2>${t}</h2><p>${sub}</p></header>` : ""}<div class="h-grid">${body}</div>` : "";
  }).join("");
}
