import {
  COMPS, compBySlug, $, forecastHref, esc, num, pct, pct1, getJSON, setStatus, outcome, pick, clubName, clubCrest, clock,
  bulb, baseWeek, utcDate, moveBadge, ordinal, signed, share, dateText, shortDate, tipText,
} from "./core.js";
import { calibrationChart, strengthMap, watchChart } from "./charts.js";
import { BIG_STAKE, PENDING, stakeKinds, stakeNow } from "./matches.js";

const DAY = 864e5, UCL = "champions-league", LN3 = Math.log(3);
let D = null, loading = null;

export async function showHome() {
  const el = $("view-home");
  if (!D) {
    loading ||= load();
    try { D = await loading; }
    catch (err) {
      loading = null;
      if (!el.hidden) setStatus(null);
      console.error(err);
      if (!el.hasChildNodes()) el.innerHTML = '<fieldset class="frame"><legend>This week</legend><p class="note">The summary could not be loaded. Try again shortly.</p></fieldset>';
      return;
    }
    el.innerHTML = `<h1 class="vh">European football forecasts and projected tables</h1>${page()}`;
  }
  if (el.hidden) return;
  setStatus(D.run);
  drawCharts();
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
  const detail = shock && await getJSON(`match/${year(tables[COMPS.findIndex((c) => c.slug === shock.comp)].season)}/${shock.comp}/${shock.id}.json`).catch(() => null);
  return {
    run, now, matches, week, next, upsets, shock, detail, ratings, scorecard, highlights,
    tables: Object.fromEntries(COMPS.map((c, i) => [c.slug, tables[i]])), hist: Object.fromEntries(COMPS.map((c, i) => [c.slug, hist[i]])),
    clubs: new Map(clubs.clubs.map((c) => [c.id, c])), clubsRun: clubs.generated_at,
    byKey: new Map(matches.map((m) => [`${m.comp}/${m.id}`, m])), base: baseWeek(ratings, clubs.generated_at)?.date ?? null,
  };
}

const clamp = (v) => Math.max(0, Math.min(1, v));
const entropy = (p) => -p.reduce((s, x) => s + (x > 0 ? x * Math.log(x) : 0), 0) / LN3;
const kick = (iso) => `${dateText(iso, { weekday: "short" })} ${clock(iso)}`;
const score = (s) => `${s[0]}–${s[1]}`, nameOf = (id, fb = "") => D.clubs.get(id)?.name ?? fb;
const hName = (m) => nameOf(m.home_id, m.home), aName = (m) => nameOf(m.away_id, m.away), mHref = (m) => `#match/${m.comp}/${m.id}`;
const raceLbl = (s, k) => stakeKinds(s).find(([x]) => x === k)?.[1] ?? k;
const chanceLbl = (s, k) => `${k === "releg" ? "relegation" : k === "title" ? (s === UCL ? "winning" : "title") : raceLbl(s, k)} chance`;
const tips = (head, rows) => `data-tip="${esc(`${head ? `<b>${esc(head)}</b>` : ""}${rows.map(([l, v]) => `<span class="tip-row"><span>${esc(l)}</span><b>${v}</b></span>`).join("")}`)}"`;
const outcomes = (m, p) => tips("", [[hName(m), pct1(p[0])], ["Draw", pct1(p[1])], [aName(m), pct1(p[2])]]);
const more = (t, href) => `<a class="h-more" href="${href}">${t} →</a>`;
const club = (id, fb, sz = "inline") => { const c = D.clubs.get(id), l = clubName(id, c?.name ?? fb, sz); return c ? `<a class="h-club" href="#clubs/${c.slug}">${l}</a>` : `<span class="h-club">${l}</span>`; };
const fixture = (m, mid, sz = "inline") => `<span class="h-fix">${club(m.home_id, m.home, sz)}${mid}${club(m.away_id, m.away, sz)}</span>`;
const result = (m) => `<a class="h-sc" href="${mHref(m)}"><span>${m.score[0]}</span><i>–</i><span>${m.score[1]}</span></a>`;
const versus = '<span class="h-v">v</span>';
const whenOf = (m) => `<span class="h-when"><span>${compBySlug[m.comp].short}</span><span>${kick(m.kickoff)}</span></span>`;
const wide = (l, t) => `<div class="scroll" role="region" tabindex="0" aria-label="${l}">${t}</div><p class="h-swipe">Swipe for more columns →</p>`;
const frame = (l, body, sp, cls = "") => (body ? `<fieldset class="frame h-${sp}${cls ? ` ${cls}` : ""}"><legend>${l}</legend>${body}</fieldset>` : "");
const sinceBase = () => (D.base ? ` · change since ${utcDate(D.base)}` : "");
const mv = (d, digits = 0, was = "") => moveBadge(d, { digits, label: d === 0 ? "unchanged" : was && `was ${was}` });
const gained = (id, nm, d, scale, digs, rows) => `<li class="${d > 0 ? "pos" : "neg"}" ${tips(nameOf(id, nm), rows)}>${club(id, nm)}<span class="h-track"><i style="width:${((Math.abs(d) / scale) * 100).toFixed(1)}%"></i></span><b>${signed(d, digs)}</b></li>`;

function spark(series, tip, fixed = true) {
  const lo = fixed ? 0 : Math.min(...series), hi = fixed ? 100 : Math.max(lo + 1, ...series), y = (v) => (92 - ((v - lo) / (hi - lo)) * 84).toFixed(1);
  return `<span class="h-spark" ${tip}><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polyline points="${series.map((v, i) => `${((i * 100) / Math.max(1, series.length - 1)).toFixed(1)},${y(v)}`).join(" ")}"/></svg><i style="top:${y(series.at(-1))}%"></i></span>`;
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
  const moved = bestSwing ? `<p class="h-moved">${club(bestSwing.id, "")}<span>${chanceLbl(m.comp, bestSwing.k)}</span><b>${pct(bestSwing.a)} → ${pct(bestSwing.b)}</b></p>` : "";
  const goals = (D.detail?.events || []).filter((e) => ["goal", "penalty_goal", "own_goal"].includes(e.type)).map((e) => ({ ...e, for: e.type === "own_goal" ? (e.side === "h" ? "a" : "h") : e.side }));
  let feed = "";
  if (goals.length && goals.filter((g) => g.for === "h").length === m.score[0] && goals.filter((g) => g.for === "a").length === m.score[1]) {
    const now = { h: 0, a: 0 };
    feed = `<ol class="h-goals" aria-label="Goals">${goals.map((g) => { now[g.for]++; return `<li><span class="h-dim">${esc(g.clock)}&rsquo;</span><b>${now.h}–${now.a}</b>${clubCrest(g.for === "h" ? m.home_id : m.away_id, "inline")}<span>${esc(g.players?.[0] ?? "")}${g.type === "own_goal" ? " (og)" : g.type === "penalty_goal" ? " (pen)" : ""}</span></li>`; }).join("")}</ol>`;
  }
  return frame("Upset of the week", `<p class="h-scoreline">${club(m.home_id, m.home, "card")}${result(m)}${club(m.away_id, m.away, "card")}</p>
    <div class="h-hero-in"><div class="h-hero-text"><p class="h-when">${compBySlug[m.comp].label} · ${shortDate(m.kickoff)}</p>${feed}<div class="h-end">${moved}${more("Match page", mHref(m))}</div></div>
    <div class="h-gave"><span class="h-lab">We gave ${winner ? esc(winner) : "the draw"}</span><div class="numeral h-numeral" ${outcomes(m, m.p)} role="img" aria-label="${pct1(p)}">${num(p * 100)}<sup>%</sup></div></div></div>`, "s7", "h-hero");
}

function races() {
  const earlier = [];
  const rows = COMPS.map((c) => {
    const t = D.tables[c.slug]; if (!t?.teams?.length) return "";
    const date = t.generated_at.slice(0, 10);
    if (date < D.run.slice(0, 10)) earlier.push(`${c.label} · ${utcDate(date, { day: "numeric", month: "short", year: "numeric" })}`);
    const [lead, second] = [...t.teams].sort((a, b) => b.title - a.title), h = D.hist[c.slug], past = h?.teams.find((x) => x.id === (lead.id ?? lead.slug))?.title;
    const i = D.base && date >= D.base && h ? h.dates.findLastIndex((d) => d < D.base) : -1, d = i >= 0 && past?.[i] != null ? Math.round(lead.title) - Math.round(past[i]) : null;
    const start = past ? past.findLastIndex((v) => v == null) + 1 : 0;
    const known = past?.slice(start);
    const line = known?.length ? spark([...known, lead.title], tips("", [
      [utcDate(h.dates[start]), pct(known[0])], ["Lowest", pct(Math.min(...known, lead.title))], ["Highest", pct(Math.max(...known, lead.title))],
    ])) : "<span></span>";
    return `<li><a class="h-comp" href="${forecastHref(c.slug)}" aria-label="${c.label} forecast" ${tipText(c.label)}>${c.short}</a><span class="h-who">${club(lead.id, lead.name, "row")}${second?.title > 0 ? `<small>${esc(nameOf(second.id, second.name))} ${pct(second.title)}</small>` : ""}</span>${line}<span class="h-pc">${pct(lead.title)}</span>${mv(d, 0, d == null ? "" : pct(past[i])) || "<span></span>"}</li>`;
  }).join("");
  const note = earlier.length ? `<p class="note">Earlier forecasts<br>${earlier.join("<br>")}</p>` : "";
  return frame(`Who wins it${sinceBase()}`, `<ol class="h-races-list">${rows}</ol>${note}`, "s5", "h-races");
}

function upsets() {
  const list = D.upsets.slice(1, 6);
  return list.length ? frame("Upsets · chance we gave it", `<ol class="h-list h-upsets">${list.map((m) => `<li>${fixture(m, result(m))}<span class="h-ch">${pct1(m.p[outcome(m.score)])}</span></li>`).join("")}</ol>${more("How we miss", "#model/misses")}`, "s6") : "";
}

function robbery() {
  const list = D.week.filter((m) => m.xg_p && m.xg && pick(m.xg_p) !== outcome(m.score)).map((m) => ({ m, gap: m.xg_p[pick(m.xg_p)] - m.xg_p[outcome(m.score)] })).sort((a, b) => b.gap - a.gap);
  if (!list.length) return "";
  const { m } = list[0], xp = m.xg_p, best = pick(xp), tot = m.xg[0] + m.xg[1];
  const others = list.slice(1, 4).map(({ m: o }) => `<li>${fixture(o, result(o))}<span class="h-dim" ${outcomes(o, o.xg_p)}>xG ${o.xg[0].toFixed(2)}–${o.xg[1].toFixed(2)}</span></li>`).join("");
  return frame("Robbery of the week", `<p class="h-scoreline h-sm">${club(m.home_id, m.home, "row")}${result(m)}${club(m.away_id, m.away, "row")}</p>
    <div class="h-xgbar" ${outcomes(m, xp)} role="img" aria-label="xG ${m.xg[0].toFixed(2)} to ${m.xg[1].toFixed(2)}"><span style="width:${(tot > 0 ? (m.xg[0] / tot) * 100 : 50).toFixed(1)}%">xG ${m.xg[0].toFixed(2)}</span><span>${m.xg[1].toFixed(2)}</span></div>
    <p class="h-lede">On those chances ${best === 1 ? "a draw comes up" : `${esc(best === 0 ? hName(m) : aName(m))} win`} <b class="h-amber">${Math.round(xp[best] * 100)} times in 100</b>.</p>
    ${others ? `<ol class="h-list h-mini h-grow">${others}</ol>` : ""}`, "s6");
}

function chaos() {
  const games = [...D.week].sort((a, b) => a.kickoff.localeCompare(b.kickoff));
  if (!games.length) return "";
  const counts = { called: 0, draw: 0, upset: 0 };
  const dots = games.map((m) => { const k = pick(m.p) === outcome(m.score) ? "called" : outcome(m.score) === 1 ? "draw" : "upset"; counts[k]++; return `<i class="${k}" ${tips(`${hName(m)} ${score(m.score)} ${aName(m)}`, [["Chance we gave it", pct1(m.p[outcome(m.score)])]])}></i>`; }).join("");
  return frame("Chaos meter", `<div class="h-swing"><b>${counts.draw + counts.upset}</b><span><em>of ${games.length} favourites slipped</em>we expected ${Math.round(games.reduce((s, m) => s + 1 - Math.max(...m.p), 0))}</span></div>
    <div class="h-dots" role="img" aria-label="${counts.called} called, ${counts.draw} draws, ${counts.upset} upsets">${dots}</div>
    <p class="h-key"><span><i class="called"></i>Called ${counts.called}</span><span><i class="draw"></i>Draw ${counts.draw}</span><span><i class="upset"></i>Upset ${counts.upset}</span></p>`, "s6");
}

function lateShow() {
  const mins = (c) => c.split("+").reduce((s, x) => s + Number(x), 0);
  const rows = (D.highlights?.late_games || []).filter((g) => Date.parse(g.kickoff) <= D.now && Date.parse(g.kickoff) > D.now - 7 * DAY)
    .sort((a, b) => mins(b.clock) - mins(a.clock)).slice(0, 3).map((g) => {
      const m = D.byKey.get(`${g.competition}/${g.id}`);
      return m ? `<li><span class="h-late-min">${esc(g.clock)}&rsquo;</span>${fixture(m, result(m))}<small>${g.player ? `${esc(g.player)}${g.own_goal ? " (og)" : ""} · ` : ""}was ${score(g.at_85)} at 85&rsquo;</small></li>` : "";
    }).join("");
  return rows ? frame("The late show · after 85&rsquo;", `<ol class="h-list h-late">${rows}</ol>`, "s6") : "";
}

function bigGame() {
  const ranked = D.next.map((m) => ({ m, s: stakeOf(m) })).filter((x) => x.s?.mult >= 1).sort((a, b) => b.s.mult - a.s.mult);
  if (!ranked.length) return "";
  const { m, s } = ranked[0], race = `${nameOf(s.id, s.name)} ${chanceLbl(m.comp, s.k)}`, fav = pick(m.p), word = (slug, k) => (k === "releg" ? "Relegation" : raceLbl(slug, k));
  const body = m.stakes.teams.flatMap((t) => Object.entries(t).filter(([k, v]) => BIG_STAKE[k] && Array.isArray(v) && Math.max(...v) - Math.min(...v) >= 2)
    .map(([k, v]) => `<tr><td class="l">${club(t.id, t.name)}</td><td class="l h-dim">${word(m.comp, k)}</td>${v.map((x, i) => `<td${i === fav ? ' class="b"' : ""}>${pct(x)}</td>`).join("")}</tr>`)).join("");
  const rest = ranked.slice(1, 4).map(({ m: x, s: t }) => `<li>${whenOf(x)}${fixture(x, versus)}<a class="h-range" href="${mHref(x)}" aria-label="${esc(`${num(Math.min(...t.v))} to ${pct(Math.max(...t.v))}, match page`)}">${num(Math.min(...t.v))}–${pct(Math.max(...t.v))}</a><small>${esc(nameOf(t.id, t.name))} ${chanceLbl(x.comp, t.k)}</small></li>`).join("");
  const sw = Math.round(Math.max(...s.v) - Math.min(...s.v));
  return frame("The game that matters most", `<div class="h-bg-head"><div><p class="h-when">${compBySlug[m.comp].label} · ${dateText(m.kickoff, { weekday: "short", day: "numeric", month: "short" })}, ${clock(m.kickoff)}</p>
    <p class="h-scoreline h-sm">${club(m.home_id, m.home, "row")}${versus}${club(m.away_id, m.away, "row")}</p></div>
    <div class="h-swing" role="img" aria-label="${esc(`${race}: ${sw} percentage point swing`)}"><b>${sw}</b><span>point swing<em>${esc(race)}</em></span></div></div>
    <div class="scroll"><table class="board h-tight h-stakes"><thead><tr><th class="l">Club</th><th class="l">Chance of</th>${[`${clubName(m.home_id, hName(m), "inline")}<em>win</em>`, "Draw", `${clubName(m.away_id, aName(m), "inline")}<em>win</em>`].map((h, i) => `<th><span>${h}</span><small${i === fav ? ' class="h-amber"' : ""}>${pct1(m.p[i])}</small></th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>
    ${more("Match page", mHref(m))}${rest ? `<p class="h-sub">Others that matter</p><ol class="h-list h-next">${rest}</ol>` : ""}`, "s6");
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
  const body = rows.sort((a, b) => b.score - a.score).slice(0, 10).map((r) =>
    `<tr><td class="l">${whenOf(r.m)}</td><td class="l h-game">${fixture(r.m, versus)}</td><td class="h-score"><a href="${mHref(r.m)}" ${tips("", r.bars.map((b, j) => [labels[j], Math.round(b * 100)]))} aria-label="${r.score} out of 100, match page">${r.score}</a></td></tr>`).join("");
  return frame("Best to watch", `<div class="scroll"><table class="board h-watch"><thead><tr><th class="l">When</th><th class="l">Game</th><th>Out of 100</th></tr></thead><tbody>${body}</tbody></table></div><p class="note">Scored on quality, closeness, stakes and goals.</p>`, "s6");
}

function specials() {
  const n = D.next; if (n.length < 3) return "";
  const most = (ls, f) => ls.reduce((a, b) => (f(b) > f(a) ? b : a));
  const side = (m, i) => (i === 0 ? [m.home_id, hName(m), aName(m)] : [m.away_id, aName(m), hName(m)]);
  const crests = (m) => `${clubCrest(m.home_id, "row")}${clubCrest(m.away_id, "row")}`, names = (m) => `${esc(hName(m))} v ${esc(aName(m))}`;
  const tile = (l, m, v, t) => `<li><a class="h-tile" href="${mHref(m)}" ${outcomes(m, m.p)}><span class="h-lab">${l}</span><span class="h-val">${v}</span><small>${t}</small></a></li>`;
  const tiles = [], banker = most(n, (m) => Math.max(...m.p)), [bid, bn, bo] = side(banker, pick(banker.p));
  if (pick(banker.p) !== 1) tiles.push(tile("Banker", banker, `${clubCrest(bid, "card")}<b class="h-num">${pct1(Math.max(...banker.p))}</b>`, `${esc(bn)} to beat ${esc(bo)}`));
  const giants = n.filter((m) => pick(m.p) !== 1 && (D.clubs.get(pick(m.p) === 0 ? m.home_id : m.away_id)?.rating_rank ?? 99) <= 8);
  if (giants.length) { const g = most(giants, (m) => -Math.max(...m.p)), [gid, gn, go] = side(g, pick(g.p)); tiles.push(tile("Giant at risk", g, `${clubCrest(gid, "card")}<b class="h-num">${pct1(Math.max(...g.p))}</b>`, `${esc(gn)} to beat ${esc(go)}`)); }
  const goals = n.filter((m) => m !== banker && m.o25 != null);
  if (goals.length) { const f = most(goals, (m) => m.o25); tiles.push(tile("Over 2.5 goals", f, `${crests(f)}<b class="h-num">${pct1(f.o25)}</b>`, names(f))); }
  const nil = (m) => (m.top || []).find(([h, a]) => h === 0 && a === 0)?.[2] ?? 0, dull = most(n, nil);
  if (nil(dull) > 0) tiles.push(tile("Likeliest 0–0", dull, `${crests(dull)}<b class="h-num">${pct1(nil(dull))}</b>`, names(dull)));
  const coin = most(n, (m) => entropy(m.p));
  tiles.push(tile("Coin flip", coin, [[coin.home_id, 0], [coin.away_id, 2]].map(([id, i]) => `<span class="h-side">${clubCrest(id, "inline")}<b class="h-num h-sm3">${pct1(coin.p[i])}</b></span>`).join(""), names(coin)));
  tiles.push(`<li><a class="h-tile" href="#matches"><span class="h-lab">Chaos forecast</span><span class="h-val"><b class="h-num">${Math.round(n.reduce((s, m) => s + 1 - Math.max(...m.p), 0))}</b><span class="h-of">of ${n.length}</span></span><small>favourites to slip</small></a></li>`);
  return frame("Specials", `<ul class="h-tiles">${tiles.join("")}</ul>`, "s12");
}

function power() {
  const base = baseWeek(D.ratings, D.clubsRun);
  const prev = base ? new Map([...D.clubs.keys()].filter((id) => base.clubs[id]).sort((a, b) => base.clubs[b][0] - base.clubs[a][0]).map((id, i) => [id, i + 1])) : null;
  const rows = [...D.clubs.values()].sort((a, b) => a.rating_rank - b.rating_rank).slice(0, 10).map((c) => `<tr><td class="rk l">${String(c.rating_rank).padStart(2, "0")}</td>
    <td class="h-mvc">${!prev ? "" : prev.has(c.id) ? mv(prev.get(c.id) - c.rating_rank, 0, ordinal(prev.get(c.id))) : '<span class="mv new">new</span>'}</td>
    <td class="l club">${club(c.id, c.name, "row")}</td><td class="l h-dim">${compBySlug[c.league]?.short ?? ""}</td>
    <td class="b">${c.rating.toFixed(1)}</td><td>${c.attack.toFixed(1)}</td><td>${c.defense.toFixed(1)}</td></tr>`).join("");
  return frame(`Power ranking${sinceBase()}`, `${wide("Power ranking", `<table class="board h-power"><thead><tr><th class="rk l">#</th><th></th><th class="l club">Club</th><th class="l"></th><th>Rating</th><th>Attack</th><th>Defence</th></tr></thead><tbody>${rows}</tbody></table>`)}${more("Full ranking", forecastHref("clubs"))}`, "s5");
}

function map() {
  return D.clubs.size < 8 ? "" : frame("Strength map · Europe’s top 32", '<div id="h-map"></div>', "s7", "h-map");
}

function drawCharts() {
  const box = $("h-map"), calib = $("h-calib"), top = [...D.clubs.values()].sort((a, b) => a.rating_rank - b.rating_rank).slice(0, 32);
  if (box?.clientWidth) box.innerHTML = strengthMap(top, new Set(top.slice(0, 14).map((c) => c.id)), box.clientWidth, 467);
  if (calib?.clientWidth) calib.innerHTML = calibrationChart(D.scorecard.all.calibration, calib.clientWidth, calib.clientWidth < 420 ? 260 : 375);
}
watchChart(() => { if (D) drawCharts(); }, null);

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
  const row = (x) => gained(x.id, "", x.d, sc, 1, [["Points", x.pts], ["Expected from xG", x.xpts.toFixed(1)]]);
  return frame("Luck ledger", `<p class="h-sub">Points above expected</p><ol class="h-list h-bars h-luck">${lucky.map(row).join("")}</ol>
    <p class="h-sub">Points below expected</p><ol class="h-list h-bars h-luck">${unlucky.map(row).join("")}</ol>`, "s3");
}

function boot() {
  const list = (D.highlights?.scorers || []).slice(0, 8);
  if (!list.length) return "";
  const most = list[0].league + list[0].ucl;
  return frame("Golden boot", `<ol class="h-list h-bars h-boot h-grow">${list.map((s) => `<li ${tips(s.player, [["League", s.league], ["Champions League", s.ucl], ["Penalties", s.pens]])}><span class="h-who">${clubCrest(s.club_id, "inline")}<span class="h-nm">${esc(s.player)}</span></span><span class="h-stack"><i class="lg" style="width:${((s.league / most) * 100).toFixed(0)}%"></i><i class="cl" style="width:${((s.ucl / most) * 100).toFixed(0)}%"></i></span><b>${s.league + s.ucl}</b></li>`).join("")}</ol>
    <p class="h-key"><span><i class="lg"></i>League</span><span><i class="cl"></i>Champions League</span></p>`, "s3");
}

function movers() {
  const weeks = D.ratings?.weeks; if (!weeks || weeks.length < 5) return "";
  const w0 = weeks.at(-5), list = [...D.clubs.values()].filter((c) => w0.clubs[c.id]).map((c) => ({ c, d: c.rating - w0.clubs[c.id][0], s: [...weeks.slice(-5).map((w) => w.clubs[c.id]?.[0]).filter((v) => v != null), c.rating] })).sort((a, b) => b.d - a.d);
  const row = ({ c, d, s }) => `<li>${club(c.id, c.name)}${spark(s, tips(c.name, [[utcDate(w0.date), s[0].toFixed(1)], ["Now", c.rating.toFixed(1)]]), false)}${mv(d, 1)}</li>`;
  return frame("Rating movers", `<p class="h-sub">Risers since ${utcDate(w0.date)}</p><ol class="h-list h-bars h-movers">${list.slice(0, 4).map(row).join("")}</ol><p class="h-sub">Fallers</p><ol class="h-list h-bars h-movers">${list.slice(-4).reverse().map(row).join("")}</ol>`, "s3");
}

function latePoints() {
  const list = D.highlights?.late_points || [], gain = list.filter((x) => x.points > 0).slice(0, 4), loss = list.filter((x) => x.points < 0).slice(-4).reverse();
  if (!gain.length && !loss.length) return "";
  const sc = Math.max(...[...gain, ...loss].map((x) => Math.abs(x.points))), pts = (a, b) => (a > b ? 3 : a === b ? 1 : 0);
  const row = (x) => {
    const moved = D.highlights.late_games.map((g) => { const m = D.byKey.get(`${g.competition}/${g.id}`), i = [m?.home_id, m?.away_id].indexOf(x.club_id); return i < 0 ? 0 : pts(g.score[i], g.score[1 - i]) - pts(g.at_85[i], g.at_85[1 - i]); });
    const part = (keep) => moved.filter(keep), said = (l) => `${signed(l.reduce((a, b) => a + b, 0), 0) || 0} in ${l.length} game${l.length === 1 ? "" : "s"}`;
    return gained(x.club_id, x.club, x.points, sc, 0, [["Won late", said(part((d) => d > 0))], ["Lost late", said(part((d) => d < 0))]]);
  };
  return frame("Points after 85&rsquo;", `${gain.length ? `<p class="h-sub">Won late</p><ol class="h-list h-bars h-luck">${gain.map(row).join("")}</ol>` : ""}${loss.length ? `<p class="h-sub">Thrown away late</p><ol class="h-list h-bars h-luck">${loss.map(row).join("")}</ol>` : ""}`, "s3");
}

function road() {
  const t = D.tables[UCL]; if (!t?.teams?.length) return "";
  const st = [["round16", "Last 16"], ["quarterfinal", "QF"], ["semifinal", "SF"], ["final", "Final"]];
  const cell = (v, lit) => `<td${lit ? ' class="lit"' : ""}><i class="h-bulb" style="background:${bulb(v, 100)}"></i>${pct(v)}</td>`;
  const rows = [...t.teams].sort((a, b) => b.title - a.title).slice(0, 10).map((x) => `<tr><td class="l club">${club(x.id, x.name, "row")}</td>${st.map(([k]) => cell(x.stages?.[k] ?? 0)).join("")}${cell(x.title, true)}</tr>`).join("");
  return frame("Road to the final", `${wide("Road to the final", `<table class="board h-road"><thead><tr><th class="l club">Club</th>${st.map(([, h]) => `<th>${h}</th>`).join("")}<th>Winner</th></tr></thead><tbody>${rows}</tbody></table>`)}${more("Projected bracket", forecastHref(UCL))}`, "s7");
}

function bubble() {
  const t = D.tables[UCL]; if (!t?.teams?.length) return "";
  const near = (k) => t.teams.map((x) => ({ x, p: stakeNow(x, k) })).filter((r) => r.p > 4 && r.p < 96).sort((a, b) => Math.abs(a.p - 50) - Math.abs(b.p - 50)).slice(0, 5).sort((a, b) => a.x.position - b.x.position);
  const rows = (ls) => ls.map(({ x, p }) => `<li ${tips(nameOf(x.id, x.name), [["Top 8", pct(x.r16)], ["Play-offs", pct(x.playoff)], ["Out", pct(Math.max(0, 100 - x.r16 - x.playoff))]])}><span class="h-rk">${x.position}</span>${club(x.id, x.name)}<span class="h-dim h-pts">${x.points} pts</span><span class="h-track"><i style="width:${p.toFixed(0)}%"></i><em></em></span><b>${pct(p)}</b></li>`).join("");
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
  const row = (l, v, cls = "") => (v?.n ? `<tr><td class="l h-name">${l}</td>${[v.n, share(v.called, v.n), share(v.exact, v.n)].map((x) => `<td${cls}>${x}</td>`).join("")}</tr>` : "");
  const rows = COMPS.map((c) => row(c.label, sc.competitions?.[c.slug])).join("") + row("All", sc.all, ' class="b"');
  const hits = D.week.filter((m) => m.call && m.call[0] === m.score[0] && m.call[1] === m.score[1]).sort((a, b) => a.call[2] - b.call[2]);
  const exact = hits[0] ? `<p class="h-lede">Exact this week: <b class="h-amber">${hits.length} of ${D.week.length}</b>. Rarest: <a href="${mHref(hits[0])}">${esc(hName(hits[0]))} ${score(hits[0].score)} ${esc(aName(hits[0]))}</a>, given ${pct1(hits[0].call[2])}.</p>` : "";
  return frame("This season", `<div class="scroll"><table class="board"><thead><tr><th class="l">Competition</th><th>Games</th><th>Called</th><th>Exact</th></tr></thead><tbody>${rows}</tbody></table></div>${exact}<p class="note">${sc.all.n_published} published before kickoff, ${sc.all.n - sc.all.n_published} reconstructed.</p>${more("Scorecard", "#model/scorecard")}`, "s6");
}

function calibration() {
  const near = (D.scorecard?.all?.calibration || []).find((b) => b.n && b.lo <= 0.7 && 0.7 < b.hi);
  return near ? frame("When we say 70%", `<div id="h-calib"></div>
    <p class="h-lede">Outcomes we gave ${Math.round(near.lo * 100)}–${Math.round(near.hi * 100)}% happened <b class="h-amber">${Math.round(near.observed * 100)}%</b> of the time.</p>`, "s6") : "";
}

function page() {
  const span = (a, b) => `${utcDate(new Date(a).toISOString())} – ${utcDate(new Date(b).toISOString())}`;
  return [
    ["", "", [hero, races]],
    ["Coming up", `${span(D.now + DAY, D.now + 7 * DAY)} · ${D.next.length} games`, [bigGame, watchability, specials]],
    ["The week that was", `${span(D.now - 7 * DAY, D.now)} · ${D.week.length} games`, [upsets, robbery, chaos, lateShow]],
    ["The season", "", [power, map, luck, boot, movers, latePoints]],
    ["Champions League", "", [road, bubble]],
    ["Forecast accuracy", "", [record, calibration]],
  ].map(([t, sub, mods]) => {
    const body = mods.map((m) => { try { return m(); } catch (err) { console.error(err); return ""; } }).join("");
    return body ? `${t ? `<header class="h-band"><h2>${t}</h2>${sub ? `<p>${sub}</p>` : ""}</header>` : ""}<div class="h-grid">${body}</div>` : "";
  }).join("");
}
