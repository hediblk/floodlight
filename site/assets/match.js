import {
  COMPS, compBySlug, $, esc, getJSON, setStatus, ordinal, dec, dayKey, pick, sidePair, clubName, clubCrest, loadForm, played,
  verdict, pct, pct1, num, xgBy, askData, askTag, loadSlugs, utcDate, when as runLabel, moveBadge, chips, boardTable,
} from "./core.js";
import { clubColors, watchChart, yGrid, spreadLabels } from "./charts.js";
import { forecastBlocks, stakesTable, stageLabel, probCells, PENDING, stakeKinds, stakeLines, matchSubject } from "./matches.js";
import { rankTag } from "./clubs.js";
import { cardChips, offerCard, matchCard } from "./cards.js";

const OUTCOMES = ["Home win", "Draw", "Away win"], STRENGTH = [["rating", "Rating"], ["attack", "Attack"], ["defense", "Defence"]], NOISE = 2;
const MISS_WORDS = { called: "Called it", draw: "Drew", upset: "Upset", missed_draw_call: "Missed draw call" };
const BOX_ROWS = [["shots", "Shots"], ["shots_on_target", "On target"], ["corners", "Corners"], ["saves", "Saves"], ["pass_accuracy", "Pass accuracy", true], ["fouls", "Fouls", false, true], ["offsides", "Offsides", false, true], ["yellow", "Yellow cards", false, true], ["red", "Red cards", false, true]];
const EVENT_WORDS = { goal: "Goal", own_goal: "Own goal", penalty_goal: "Penalty goal", missed_penalty: "Missed penalty", yellow: "Yellow card", red: "Red card", substitution: "Substitution" };
const SHOT_WORDS = { SavedShot: "Saved", MissedShots: "Missed", BlockedShot: "Blocked", ShotOnPost: "Post", OwnGoal: "Own goal", DirectFreekick: "Direct free kick", OtherBodyPart: "Other" };
const BALL = '<g transform="scale(.6667)"><circle class="ball" cx="12" cy="12" r="11"/><path class="patch" d="M12 8.3L15.52 10.86L14.17 14.99L9.83 14.99L8.48 10.86ZM14.66 1.33L14.85 1.93L12 4L9.15 1.93L9.34 1.33A11 11 0 0 1 14.66 1.33ZM22.97 11.23L22.46 11.6L19.61 9.53L20.7 6.17L21.33 6.17A11 11 0 0 1 22.97 11.23ZM16.12 22.2L15.61 21.83L16.7 18.47L20.23 18.47L20.42 19.07A11 11 0 0 1 16.12 22.2ZM3.58 19.07L3.77 18.47L7.3 18.47L8.39 21.83L7.88 22.2A11 11 0 0 1 3.58 19.07ZM2.67 6.17L3.3 6.17L4.39 9.53L1.54 11.6L1.03 11.23A11 11 0 0 1 2.67 6.17Z"/><path class="seam" d="M12 8.3L12 4M15.52 10.86L19.61 9.53M14.17 14.99L16.7 18.47M9.83 14.99L7.3 18.47M8.48 10.86L4.39 9.53"/></g>';
const ICONS = {
  goal: BALL, penalty_goal: BALL, own_goal: BALL, missed_penalty: `${BALL}<path class="miss" d="M2 14 14 2"/>`,
  yellow: '<rect class="card-y" x="4" y="1.5" width="8.5" height="12" rx="1.3" transform="rotate(8 8 8)"/>',
  red: '<rect class="card-r" x="4" y="1.5" width="8.5" height="12" rx="1.3" transform="rotate(8 8 8)"/>',
  substitution: '<path class="sub-on" d="M5 14V5H2l4-4 4 4H7v9z"/><path class="sub-off" d="M11 2v9h3l-4 4-4-4h3V2z"/>',
};
const icon = (t) => `<svg class="ev-ic ${t}" viewBox="0 0 16 16" aria-hidden="true">${ICONS[t]}</svg>`;
const other = (s) => (s === "h" ? "a" : "h");
const isGoal = (e) => ["goal", "own_goal", "penalty_goal"].includes(e.type);
const eventSide = (e) => (e.type === "own_goal" ? other(e.side) : e.side);
const eventLabel = (e, m) => `${e.clock}' ${EVENT_WORDS[e.type]} · ${e.type === "substitution" ? e.players.join(" ← ") : e.players[0]}${e.type === "own_goal" ? ` (${e.side === "h" ? m.home : m.away}), for ${eventSide(e) === "h" ? m.home : m.away}` : ` · ${e.side === "h" ? m.home : m.away}`}`;
const word = (s) => SHOT_WORDS[s] || String(s).replace(/([a-z])([A-Z])/g, (_, a, b) => `${a} ${b.toLowerCase()}`);
const own = (s) => s[5] === "OwnGoal", surname = (n) => String(n).split(" ").at(-1);
const holdsGame = (r, k) => r.cutoff != null && Date.parse(r.cutoff) >= k;
const happened = (m, v) => (v.actual === 1 ? "a draw" : `a ${v.actual ? m.away : m.home} win`);
const histVal = (hist, span, id, k, at) => (span && hist.teams.find((x) => x.id === id)?.[k]?.[span[at]]) ?? null;

let showing = 0, page = null;

export function pitchLines(h) {
  const c = h / 2, dy = Math.sqrt(9.15 ** 2 - 5.5 ** 2);
  const end = (x0, d) => {
    const box = (dep, half) => `<path d="M${x0} ${c - half}H${x0 + d * dep}V${c + half}H${x0}"/>`;
    return box(16.5, 20.16) + box(5.5, 9.16) + `<circle class="spot" cx="${x0 + d * 11}" cy="${c}" r=".35"/><path d="M${x0 + d * 16.5} ${(c - dy).toFixed(2)}A9.15 9.15 0 0 ${d > 0 ? 1 : 0} ${x0 + d * 16.5} ${(c + dy).toFixed(2)}"/><rect x="${d > 0 ? -1.6 : 105}" y="${c - 3.66}" width="1.6" height="7.32"/>`;
  };
  return `<rect x="0" y="0" width="105" height="${h}"/><path d="M52.5 0V${h}"/><circle cx="52.5" cy="${c}" r="9.15"/><circle class="spot" cx="52.5" cy="${c}" r=".35"/>${end(0, 1)}${end(105, -1)}`;
}

async function ratingRuns(season, kickoff, today) {
  const k = Date.parse(kickoff);
  const month = (off) => { const d = new Date(k); d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() + off); return d.toISOString().slice(0, 7); };
  const load = (off) => getJSON(`history/${season}/ratings/${month(off)}.json`).then((f) => f.runs, () => []);
  let runs = await load(0);
  if (!runs.some((r) => Date.parse(r.as_of) < k)) runs = [...await load(-1), ...runs];
  if (!runs.some((r) => holdsGame(r, k)) && today && today.slice(0, 7) > month(0)) runs = [...runs, ...await load(1)];
  return runs;
}

export async function showMatch(slug, id) {
  const ticket = ++showing, comp = compBySlug[slug];
  let file, table, clubs, all, slugs;
  try {
    [file, table, clubs, slugs, all] = comp ? await Promise.all([
      getJSON(`matches/${slug}.json`), getJSON(`${slug}.json`).catch(() => null), getJSON("clubs.json").catch(() => null),
      loadSlugs(), Promise.all(COMPS.map((c) => getJSON(`matches/${c.slug}.json`).catch(() => null))), loadForm().catch(() => {}),
    ]) : [];
  } catch (err) {
    if (ticket === showing) $("view-match").innerHTML = `<p class="note">This fixture could not be loaded (${esc(err.message)}). <a href="#matches">← Matches</a></p>`;
    return;
  }
  const m = file?.matches.find((x) => String(x.id) === id);
  if (!m) {
    document.title = "Match · Floodlight";
    if (ticket === showing) $("view-match").innerHTML = `<p class="note mp-none">No fixture ${esc(id || "")} in ${esc(comp ? comp.label : "our competitions")}. <a href="#matches">← Back to Matches</a></p>`;
    return;
  }
  const post = Boolean(m.score && m.p), season = (table || clubs)?.season.split("/")[0];
  const [stakes, hist, runs, events, notes] = await Promise.all([
    stakesTable(m, slug), post && season ? getJSON(`history/${season}/${slug}.json`).catch(() => null) : null,
    post && season ? ratingRuns(season, m.kickoff, clubs?.generated_at) : null,
    post && season ? getJSON(`match/${season}/${slug}/${m.id}.json`).catch(() => null) : null,
    getJSON(`notes/${slug}.json`).catch(() => null),
  ]);
  const span = (() => {
    if (!post || !hist?.dates) return null;
    const k = Date.parse(m.kickoff), last = hist.dates.length - 1, holds = hist.cutoff != null && Date.parse(hist.cutoff) >= k;
    let b = hist.dates.findLastIndex((d) => d <= new Date(m.kickoff).toISOString().slice(0, 10));
    if (b === last && holds) b -= 1;
    return b < 0 || b + 1 > last || (b + 1 === last && !holds) ? null : { b, a: b + 1 };
  })();
  const pastStakes = post && m.published ? await stakesTable(m, slug, { day: span ? utcDate(hist.dates[span.b]) : "–", before: (c, k) => histVal(hist, span, c, k, "b") }) : "";
  if (ticket !== showing) return;
  document.title = `${m.home} v ${m.away} · Floodlight`;
  setStatus(file.generated_at);
  page = { m, comp, slugs, stakes, pastStakes, file, table, clubs, files: all.filter(Boolean), hist, span, runs,
    note: notes?.fixtures?.[String(m.id)] || null, noteSeasons: notes?.seasons || [], mode: post ? "after" : "before",
    heatSide: "h", heatPlayer: "", positions: true, detail: events, shots: events?.shots?.length ? events : null };
  render();
}

function render() {
  const { m, comp, slugs, stakes, table, clubs, files } = page;
  $("view-match").innerHTML = hero(m, comp, slugs) + (page.mode === "after"
    ? against(m, comp, page.file) + shotReport(m) + matchStats(m) + wherePlayed(m) + changed(m, comp) + notesFrame()
    : notesFrame() + (m.p ? `<fieldset class="frame"><legend>${m.score ? "The forecast before kickoff" : "The forecast"}</legend><div class="panel mp-fc">${forecastBlocks(m)}</div></fieldset>` : "")
      + (stakes ? `<fieldset class="frame"><legend>What's at stake</legend>${stakes}</fieldset>` : "") + sides(m, comp, table, clubs, files));
  drawXg();
}

function missVerdict(m) {
  if (!m.miss || !MISS_WORDS[m.miss.kind]) return null;
  const fav = m.p[0] >= m.p[2] ? m.home : m.away, otherSide = fav === m.home ? m.away : m.home;
  const clause = { won: `${fav} had the better chances`, lost: `${otherSide} had the better chances`, level: "level on chances" }[m.miss.xg] || "";
  const w = MISS_WORDS[m.miss.kind];
  return { hit: m.miss.kind === "called", word: w, clause, text: clause ? `${w}; ${clause}` : w };
}

function hero(m, comp, slugs) {
  const day = new Date(m.kickoff), kickoff = day.toLocaleString("en-GB", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
  const side = (id, nm) => (slugs.has(id) ? `<a href="#clubs/${slugs.get(id)}">${clubName(id, nm, "hero")}</a>` : clubName(id, nm, "hero"));
  const pending = PENDING[m.reported || m.status], post = m.score && m.p, after = post && page.mode === "after";
  const when = m.score ? `Full time · ${esc(kickoff)}` : pending ? `${pending} · was set for ${esc(kickoff)}` : `Kickoff <b>${esc(kickoff)}</b>, your time${day < Date.now() ? " · result pending" : ""}`;
  if (m.p) {
    const [stake] = after ? [] : stakeLines(m, comp.slug), known = stake?.values.filter((v) => v != null);
    offerCard("match", () => matchCard(m, { legend: stageLabel(comp, [{ m }]), mode: page.mode, pending, verdict: after ? missVerdict(m)?.text : null,
      stake: stake && `${stake.race}: ${stake.team.name} ${num(Math.min(...known))}–${num(Math.max(...known))}%` }));
  }
  const fav = m.p ? pick(m.p) : -1;
  const board = m.score ? `<div class="numeral on" role="img" aria-label="Final score ${m.score[0]}–${m.score[1]}">${m.score[0]}–${m.score[1]}</div>`
    : m.p ? `<p class="mp-lbl">${OUTCOMES[fav]}</p><div class="numeral on" role="img" aria-label="${esc(`${OUTCOMES[fav]}: ${Math.round(m.p[fav] * 100)}% chance`)}">${Math.round(m.p[fav] * 100)}<sup>%</sup></div>` : "";
  let said = "", probs = m.p ? probCells(m) : "";
  if (after) {
    const v = verdict(m), tag = missVerdict(m);
    said = `<p class="mp-said">The model gave ${esc(happened(m, v))} ${pct1(v.given)}. ${m.published ? "Published before kickoff." : "Reconstructed from results before match day."}</p>`;
    probs = `<div class="mp-rows"><span class="mp-rlbl">Forecast</span>${probs}<span class="mp-rlbl">On chances</span>${m.xg_p ? probCells({ p: m.xg_p, score: m.score }) : '<span class="m-probs none">No xG for this game</span>'}</div>
      ${m.xg_p ? '<p class="mp-said mp-xgp">On chances: from each side\'s xG, not a forecast.</p>' : ""}
      ${tag ? `<p class="mp-verdict"><span class="m-verdict ${tag.hit ? "hit" : "miss"}">${tag.word}</span>${tag.clause ? `<span>${esc(tag.clause)}</span>` : ""}</p>` : ""}`;
  }
  return `<p class="crumbs"><a href="#matches/${dayKey(day)}">← Matches, ${esc(day.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" }))}</a></p>
    <fieldset class="frame hero mp-hero" ${askData(matchSubject(m, comp.slug))}><legend>${esc(stageLabel(comp, [{ m }]))}</legend>${askTag}
      <div class="hero-in"><div class="who"><h1>${side(m.home_id, m.home)}<span class="mp-v">v</span>${side(m.away_id, m.away)}</h1>
        <p class="caption">${when}${m.p ? ` · expected goals <b>${dec(m.exp[0])}–${dec(m.exp[1])}</b>` : ""}</p>
        ${post ? `<div class="chips mp-modes" role="group" aria-label="Show">${chips([["after", "After"], ["before", "Before"]], page.mode, "mode")}</div>` : ""}${m.p ? cardChips("match", after ? "full-time" : "match preview") : ""}</div>
        ${board || m.p ? `<div class="mp-board">${board}${probs}${said}</div>` : ""}</div></fieldset>`;
}

function notesFrame() {
  const { note, noteSeasons } = page, after = page.mode === "after";
  const notes = note ? (after ? note.post || [] : note.pre || []) : [], meets = !after && note?.meetings ? note.meetings : [];
  if (!notes.length && !meets.length) return "";
  const list = notes.map((i) => `<li><span class="mp-note-bulb" aria-hidden="true"></span>${esc(i.text)}</li>`).join("");
  const chipHtml = meets.map((i) => {
    const sc = `${i.score[0]}–${i.score[1]}`, det = `${utcDate(i.date, { day: "numeric", month: "short", year: "numeric" })} · at ${i.venue} (${i.home} v ${i.away})`;
    return `<details class="mp-meeting"><summary title="${esc(det)}" aria-label="${esc(`${sc}; ${det}`)}">${sc}</summary><span>${esc(det)}</span></details>`;
  }).join("");
  return `<fieldset class="frame mp-notes"><legend>Notes</legend><h4>${after ? "What it meant" : "On the line"}</h4>${list ? `<ul class="mp-note-list">${list}</ul>` : ""}
    ${chipHtml ? `<div class="mp-meetings"><h5>Last meetings</h5><div class="mp-meeting-chips">${chipHtml}</div></div>` : ""}
    ${noteSeasons.length ? `<p class="note">Results in our records: ${esc(noteSeasons.join(", "))}.</p>` : ""}</fieldset>`;
}

const sidesTable = (m, rows, cls = "") => `<div class="scroll"><table class="board mp-sides${cls ? ` ${cls}` : ""}"><thead><tr><th class="h">${clubName(m.home_id, m.home, "inline")}</th><th></th><th class="a">${clubName(m.away_id, m.away, "inline")}</th></tr></thead><tbody>${rows}</tbody></table></div>`;

function against(m, comp, file) {
  const v = verdict(m), [hs, as] = m.score, rank = m.top.findIndex(([h, a]) => h === hs && a === as), four = `${m.top.length} likeliest scores`;
  const chance = m.p_score == null ? `The actual <b>${hs}–${as}</b> was not among the ${four} saved.` : `The actual <b>${hs}–${as}</b> had <b>${pct1(m.p_score)}</b>, ${rank < 0 ? `outside the ${four}` : rank ? `the ${ordinal(rank + 1)} likeliest score` : "the likeliest score"}.`;
  const done = file.matches.filter((x) => x.score && x.p), given = done.map((x) => verdict(x).given);
  const least = 1 + given.filter((g) => g < v.given).length, most = 1 + given.filter((g) => g > v.given).length;
  const [n, w] = least <= most ? [least, "least"] : [most, "most"];
  const row = (l, pair, d) => `<tr><td class="h"><b>${dec(pair[0], d)}</b></td><th scope="row">${l}</th><td class="a"><b>${dec(pair[1], d)}</b></td></tr>`;
  return `<fieldset class="frame"><legend>Forecast against result</legend><p class="mp-line">${chance}</p>
    <p class="mp-line">${n === 1 ? `The ${w}` : `The ${ordinal(n)} ${w}`} expected result of ${done.length} in ${comp.slug === "champions-league" ? "the " : ""}${esc(comp.label)} this season, by the chance the model gave what happened (${esc(happened(m, v))}, ${pct1(v.given)}).</p>
    ${sidesTable(m, row("Expected before kickoff (model)", m.exp, 1) + row("Goals", m.score, 0) + (m.xg ? row(`Shot xG (${xgBy(m)})`, m.xg, 2) : ""), "mp-vs")}
    <p class="note">${m.published ? "Published before kickoff." : "Reconstructed from results before match day."} ${m.xg ? `Shot xG from ${xgBy(m)}.` : "No shot xG for this game."}</p></fieldset>`;
}

function changed(m, comp) {
  const { hist, span } = page, parts = [];
  if (span) {
    const seen = new Set(), rows = [];
    const add = (id, name, k, w, always) => {
      const [b, a] = [histVal(hist, span, id, k, "b"), histVal(hist, span, id, k, "a")];
      if (b == null || a == null || seen.has(`${id}/${k}`) || (!always && (Math.max(a, b) < 1 || Math.min(a, b) > 99))) return;
      seen.add(`${id}/${k}`);
      const d = Math.round(a) - Math.round(b);
      rows.push(`<tr><td class="l">${clubName(id, name, "inline")} <small>${w}</small></td><td>${pct(b)}</td><td class="b">${pct(a)}</td><td>${moveBadge(d, { good: k === "releg" ? d < 0 : d > 0, min: NOISE, label: Math.abs(d) < NOISE ? `Less than ${NOISE} points` : `${d > 0 ? "up" : "down"} ${Math.abs(d)} points` })}</td></tr>`);
    };
    for (const [id, nm] of [[m.home_id, m.home], [m.away_id, m.away]]) for (const [k, w] of stakeKinds(comp.slug)) add(id, nm, k, w, false);
    for (const l of stakeLines(m, comp.slug)) add(l.team.id, l.team.name, l.key, l.word, true);
    if (rows.length) parts.push(`<h4>Season chances</h4>${boardTable(["", utcDate(hist.dates[span.b]), utcDate(hist.dates[span.a]), "Change"], rows.slice(0, 8), { cls: "stakes-table mp-chances", leftFirst: true, raw: true })}<p class="note">Refreshes either side of the game, so other results count too. – is under ${NOISE} points (noise).</p>`);
  }
  if (page.pastStakes) parts.push(`<h4>What was at stake</h4>${page.pastStakes}`);
  const runs = page.runs || [], k = Date.parse(m.kickoff), before = runs.findLast((r) => Date.parse(r.as_of) < k), after = before && runs.find((r) => holdsGame(r, k));
  if (!before) parts.push(`<h4>Strength</h4><p class="note">Club ratings are saved at every refresh${runs.length ? ` since ${runLabel(runs[0].as_of)}` : ""}, which doesn't reach back to this game, so its rating change isn't shown.</p>`);
  else if (!after) parts.push('<h4>Strength</h4><p class="note">No refresh has included the result yet; the rating change appears once one does.</p>');
  else {
    const cell = (b, a) => { if (b == null || a == null) return ""; const d = Math.round((a - b) * 10) / 10; return `${dec(b)} → <b>${dec(a)}</b> ${moveBadge(d, { digits: 1, label: d ? `${d > 0 ? "up" : "down"} ${dec(Math.abs(d))}` : "unchanged" })}`; };
    const row = (l, fn) => { const [h, a] = [m.home_id, m.away_id].map((id) => cell(fn(before, id), fn(after, id))); return h || a ? `<tr><td class="h">${h}</td><th scope="row">${l}</th><td class="a">${a}</td></tr>` : ""; };
    const rows = STRENGTH.map(([, l], i) => row(l, (r, id) => r.clubs[String(id)]?.[i])).join("");
    const lgs = row("League average", (r, id) => r.leagues[page.clubs?.clubs.find((c) => c.id === id)?.league]);
    if (rows) parts.push(`<h4>Strength</h4>${sidesTable(m, rows + lgs)}<p class="note">${runLabel(before.as_of)} → ${runLabel(after.as_of)}; other results in between count too.${lgs ? " Read each change against its league average." : ""}</p>`);
  }
  return parts.length ? `<fieldset class="frame mp-after"><legend>What it changed</legend>${parts.join("")}</fieldset>` : "";
}

function matchStats(m) {
  const data = page.detail;
  if (!data || (!data.box && !data.events?.length && !(page.comp.slug === "champions-league" && data.physical))) return "";
  const box = data.box || {}, events = data.events || [], physical = page.comp.slug === "champions-league" ? data.physical : null;
  const leader = (p, fewer) => (p[0] === p[1] ? -1 : (p[0] > p[1]) !== Boolean(fewer) ? 0 : 1);
  const statRow = (p, l, pctFlag, lead, d = pctFlag ? 1 : 0, u = "") => {
    const tot = p[0] + p[1], val = (i) => `<span class="mp-stat-value${lead === i ? " best" : ""}">${dec(p[i], d)}${pctFlag ? "%" : u}${lead === i ? '<span class="vh"> (better)</span>' : ""}</span>`;
    const bar = (i) => `<span class="mp-stat-bar ${i ? "away" : "home"}" aria-hidden="true"><i class="${lead === i ? "best" : ""}" style="width:${(pctFlag ? p[i] : tot ? (p[i] / tot) * 100 : 0).toFixed(1)}%"></i></span>`;
    return `<div class="mp-stat-row">${val(0)}${bar(0)}<span class="mp-stat-label">${l}</span>${bar(1)}${val(1)}</div>`;
  };
  const rows = BOX_ROWS.filter(([k]) => box[k]).map(([k, l, pf, fw]) => statRow(box[k], l, pf, leader(box[k], fw))).join("")
    + (m.xg ? statRow(m.xg, `xG <small>${xgBy(m)}</small>`, false, leader(m.xg), 2) : "")
    + (physical ? [["distance", "Distance", " km", 1], ["sprints", "Sprints", "", 0], ["top_speed", "Top speed", " km/h", 1]].map(([k, l, u, d]) => statRow([physical.h[k], physical.a[k]], l, false, -1, d, u)).join("") : "");
  const poss = box.possession ? (() => {
    const p = box.possession, ld = leader(p), s = (i) => `<b class="${ld === i ? "best" : ""}">${dec(p[i], 0)}%</b>`;
    return `<div class="mp-poss"><span class="mp-stat-label">Possession</span><div class="mp-poss-in">${s(0)}<div class="mp-poss-bar" role="img" aria-label="Possession ${esc(m.home)} ${dec(p[0], 1)}%, ${esc(m.away)} ${dec(p[1], 1)}%">${[0, 1].map((i) => `<i class="${ld === i ? "best" : ""}" style="width:${(p[i] / (p[0] + p[1])) * 100}%"></i>`).join("")}</div>${s(1)}</div></div>`;
  })() : "";
  const scorers = (side) => {
    const lines = new Map();
    for (const e of events) {
      if (!(isGoal(e) && eventSide(e) === side) && !(e.type === "red" && e.side === side)) continue;
      const k = `${e.type === "red" ? "red" : "goal"}|${e.players[0]}`;
      (lines.get(k) || lines.set(k, { type: e.type === "red" ? "red" : "goal", name: e.players[0], mins: [] }).get(k)).mins.push(`${e.clock}'${e.type === "penalty_goal" ? " pen" : e.type === "own_goal" ? " og" : ""}`);
    }
    return lines.size ? `<ul class="mp-scorers">${[...lines.values()].map((l) => `<li>${icon(l.type)}<span>${esc(surname(l.name))} <small>${esc(l.mins.join(", "))}</small></span></li>`).join("")}</ul>` : "";
  };
  const head = `<div class="mp-stat-head">${["h", "a"].map((s) => `<div class="mp-stat-club ${s}">${clubName(s === "h" ? m.home_id : m.away_id, s === "h" ? m.home : m.away, "card")}${scorers(s)}</div>`).join(`<div class="mp-stat-score">${m.score[0]}<span>–</span>${m.score[1]}</div>`)}</div>`;
  const ruler = !page.shots && events.length ? (() => {
    const last = Math.max(90, ...events.map((e) => e.minute)), marks = events.filter((e) => isGoal(e) || ["red", "yellow"].includes(e.type)), pos = (t) => `${(t / last) * 100}%`;
    return `<h4>Through the game</h4><div class="mp-ruler" role="img" aria-label="${esc(`Match timeline. ${marks.map((e) => eventLabel(e, m)).join("; ") || "No goals or cards."}`)}"><div class="mp-ruler-rail"></div><div class="mp-ruler-ht" style="left:${pos(45)}"></div>${[0, 15, 30, 45, 60, 75, ...(last >= 100 ? [90] : []), last].map((t) => `<span class="mp-ruler-tick" style="left:${pos(t)}">${t}'</span>`).join("")}${marks.map((e) => `<span class="mp-event ${eventSide(e)}" style="left:${pos(e.minute)}" data-tip="${esc(esc(eventLabel(e, m)))}">${icon(e.type)}</span>`).join("")}</div><p class="mp-key"><span>${clubName(m.home_id, m.home, "inline")} above · ${clubName(m.away_id, m.away, "inline")} below</span><span>${icon("goal")} Goal</span><span>${icon("yellow")} Yellow</span><span>${icon("red")} Red</span></p>`;
  })() : "";
  let feedHtml = "";
  if (events.length) {
    const sc = [0, 0], mark = (t) => `<li class="mp-feed-mark"><span>${t}</span></li>`, fRows = [];
    let half = false;
    for (const e of events) {
      if (!half && !(e.minute <= 45 || String(e.clock).startsWith("45+"))) { fRows.push(mark(`Half-time · ${sc[0]}–${sc[1]}`)); half = true; }
      const s = eventSide(e);
      let body;
      if (isGoal(e)) {
        sc[s === "h" ? 0 : 1]++;
        const note = e.type === "penalty_goal" ? "Penalty" : e.type === "own_goal" ? `Own goal · ${esc(e.side === "h" ? m.home : m.away)}, for ${esc(s === "h" ? m.home : m.away)}` : e.players[1] ? `Assist ${esc(e.players[1])}` : "";
        body = `<span><b>${esc(e.players[0])}</b> <span class="mp-feed-score">${sc[0]}–${sc[1]}</span></span>${note ? `<small>${note}</small>` : ""}`;
      } else if (e.type === "substitution") body = `<span class="on"><span class="vh">On: </span>${esc(e.players[0])}</span><small class="off"><span class="vh">off: </span>${esc(e.players[1] || "")}</small>`;
      else body = `<span>${esc(e.players[0])}</span>${e.type === "missed_penalty" ? "<small>Missed penalty</small>" : ""}`;
      const cell = `<div class="mp-feed-ev">${icon(e.type)}<div class="mp-feed-txt"><span class="vh">${EVENT_WORDS[e.type]}, ${esc(s === "h" ? m.home : m.away)}: </span>${body}</div></div>`;
      fRows.push(`<li aria-label="${esc(eventLabel(e, m))}" class="mp-feed-row ${s} ${e.type}${isGoal(e) ? " goal" : ""}">${s === "h" ? cell : "<div></div>"}<span class="mp-feed-min">${e.clock}'</span>${s === "a" ? cell : "<div></div>"}</li>`);
    }
    fRows.push(mark(`Full time · ${m.score[0]}–${m.score[1]}`));
    const subs = events.filter((e) => e.type === "substitution").length;
    feedHtml = `<div class="mp-feed-head"><h4>Timeline</h4>${subs ? `<button type="button" class="chip mp-subs" aria-pressed="false">Substitutions<span>${subs}</span></button>` : ""}</div><ol class="mp-feed${subs ? " no-subs" : ""}">${mark("Kick-off")}${fRows.join("")}</ol>`;
  }
  return `<fieldset class="frame mp-after mp-stats${physical ? " mp-running" : ""}"><legend>Match stats</legend>${head}${poss}${rows ? `<div class="mp-stat-rows">${rows}</div>` : ""}${ruler}${feedHtml}
    <p class="note">Data: ${data.sources.espn ? "ESPN" : "match feed"}${physical ? ", UEFA" : ""}${m.xg ? `, xG ${xgBy(m)}` : ""}. The better figure is lit; fewer is better for fouls, offsides and cards${physical ? ", and running rows aren't judged" : ""}.</p></fieldset>`;
}

function heatImage(grid) {
  const c = Object.assign(document.createElement("canvas"), { width: 315, height: 207 }), ctx = c.getContext("2d"), px = ctx.createImageData(315, 207);
  const pal = Object.assign(document.createElement("canvas"), { width: 256, height: 1 }), pctx = pal.getContext("2d"), grad = pctx.createLinearGradient(0, 0, 255, 0);
  const css = getComputedStyle(document.documentElement);
  ["--heat-lo", "--heat-mid", "--heat-hi"].forEach((k, i) => grad.addColorStop(i / 2, css.getPropertyValue(k).trim()));
  pctx.fillStyle = grad; pctx.fillRect(0, 0, 256, 1);
  const ramp = pctx.getImageData(0, 0, 256, 1).data, peak = Math.max(...grid), at = (r, col) => grid[Math.min(13, r) * 21 + Math.min(20, col)];
  for (let y = 0; y < 207; y++) {
    const mt = (y + 0.5) / 3, gy = Math.max(0, Math.min(13, mt > 62.5 ? 12 + (mt - 62.5) / 4.5 : (mt - 2.5) / 5)), r = Math.floor(gy), fy = gy - r;
    for (let x = 0; x < 315; x++) {
      const gx = Math.max(0, Math.min(20, ((x + 0.5) / 3 - 2.5) / 5)), col = Math.floor(gx), fx = gx - col;
      const v = (at(r, col) * (1 - fx) + at(r, col + 1) * fx) * (1 - fy) + (at(r + 1, col) * (1 - fx) + at(r + 1, col + 1) * fx) * fy;
      const ci = Math.round((v / peak) * 255) * 4, i = (y * 315 + x) * 4;
      px.data.set(ramp.subarray(ci, ci + 3), i); px.data[i + 3] = 255;
    }
  }
  ctx.putImageData(px, 0, 0);
  return c.toDataURL();
}

function wherePlayed(m) {
  const data = page.detail;
  if (page.comp.slug !== "champions-league" || !data?.heat) return "";
  const side = page.heatSide, heat = data.heat[side], players = data.physical[side].players;
  const sel = heat.players.find((p) => String(p.id) === page.heatPlayer), grid = sel ? sel.grid : heat.team;
  const club = side === "h" ? m.home : m.away, crest = (s) => clubName(s === "h" ? m.home_id : m.away_id, s === "h" ? m.home : m.away, "inline");
  const name = sel ? players.find((p) => p.id === sel.id).player : club, total = grid.reduce((a, b) => a + b, 0), thirds = [0, 0, 0];
  grid.forEach((v, i) => { thirds[Math.floor((i % 21) / 7)] += v; });
  if (side === "a") thirds.reverse();
  const sh = (n) => `${dec((n / total) * 100, 0)}%`, positions = data.positions?.[side] || [];
  const dots = page.positions ? positions.map((p) => `<g class="heat-starter${sel ? (p.id === sel.id ? " on" : " off") : ""}"><title>${esc(`#${p.number} ${p.player}: average position`)}</title><circle cx="${p.x * 105}" cy="${p.y * 69}" r="2.8"/><text x="${p.x * 105}" y="${p.y * 69}" dy=".35em">${p.number}</text></g>`).join("") : "";
  return `<fieldset class="frame mp-after mp-where"><legend>Where they played</legend><div class="mp-heat-bar">
    <div class="mp-heat-sides" role="group" aria-label="Side">${["h", "a"].map((s) => `<button type="button" class="chip" data-heat-side="${s}" aria-pressed="${side === s}">${crest(s)}</button>`).join("")}</div>
    <label class="chip-select${sel ? " on" : ""}"><span class="vh">Player</span><select id="mp-heat-player"><option value="">Whole team</option>${heat.players.map((p) => { const pr = players.find((r) => r.id === p.id); return `<option value="${p.id}"${sel?.id === p.id ? " selected" : ""}>${esc(pr.player)} · ${dec(pr.minutes, 0)}′</option>`; }).join("")}</select></label>
    ${positions.length ? `<button type="button" class="chip" id="mp-heat-positions" aria-pressed="${page.positions}">Positions</button>` : ""}</div>
    <div class="mp-pitch mp-heat-pitch"><svg viewBox="-2 -2 109 73" role="img" aria-label="${esc(`Activity map, green for less and red for more activity. ${name}: ${thirds.map((n, i) => `${sh(n)} in the ${["defensive", "middle", "attacking"][i]} third`).join(", ")}. ${club} attacking ${side === "h" ? "right" : "left"}.${dots ? " Numbered dots are the starters' average positions, listed below." : ""}`)}"><image class="heat-surface" href="${heatImage(grid)}" x="0" y="0" width="105" height="69"/>${grid.map((n, i) => `<rect class="heat-cell" x="${(i % 21) * 5}" y="${Math.floor(i / 21) * 5}" width="5" height="${i >= 273 ? 4 : 5}"><title>${dec((n / total) * 100, 2)}% of activity in this cell</title></rect>`).join("")}<g class="pitch">${pitchLines(69)}</g>${dots}</svg>
      <p class="mp-dir">${side === "h" ? `<span>${crest("h")} attacking →</span>` : `<span></span><span>← ${crest("a")} attacking</span>`}</p></div>
    <p class="mp-key"><span>Less<i class="k heat"></i>More activity</span>${dots ? '<span><i class="k pos"></i>Starter\'s average position</span>' : ""}</p>
    <p class="mp-key"><span>Thirds</span>${thirds.map((n, i) => `<span>${["Defensive", "Middle", "Attacking"][i]} <b>${sh(n)}</b></span>`).join("")}</p>
    ${positions.length ? `<details class="mp-list"><summary>Starters' average positions</summary>${boardTable(["#", '<span class="l">Player</span>', "Across", "Down"], positions.map((p) => `<tr><td>${p.number}</td><td class="l">${esc(p.player)}</td><td>${dec(p.x * 100, 0)}%</td><td>${dec(p.y * 100, 0)}%</td></tr>`), { raw: true })}</details>` : ""}
    <p class="note">${esc(name)}'s activity, relative to the busiest cell. Player maps need 30 minutes; positions are averages, not the formation. Data: UEFA.</p></fieldset>`;
}

function xgLines(shots, m) {
  return ["h", "a"].map((side, i) => {
    const build = (comb) => {
      const by = new Map();
      for (const s of shots) if (s[1] === side && !own(s)) by.set(s[0], comb ? (by.get(s[0]) ?? 1) * (1 - s[4]) : (by.get(s[0]) ?? 0) + s[4]);
      let v = 0; return [...by].sort((a, b) => a[0] - b[0]).map(([t, x]) => ({ t, v: (v += comb ? 1 - x : x) }));
    };
    const tot = (st) => st.at(-1)?.v ?? 0, near = (st) => m.xg != null && Math.abs(tot(st) - m.xg[i]) < 0.0051;
    const comb = build(true), steps = near(comb) ? comb : build(false);
    return { steps, total: tot(steps), summed: !near(steps) };
  });
}

function shotReport(m) {
  const data = page.shots;
  if (!data) return "";
  const { shots } = data, names = { h: m.home, a: m.away }, ids = { h: m.home_id, a: m.away_id }, chances = shots.filter((s) => !own(s));
  const dots = [...chances].sort((a, b) => (a[5] === "Goal") - (b[5] === "Goal") || b[4] - a[4]).map((s) => {
    const [sx, sy] = s[1] === "h" ? [s[2], s[3]] : [1 - s[2], 1 - s[3]], r = Math.max(0.6, 3.6 * Math.sqrt(s[4]));
    const tip = esc(`<b>${esc(s[8])}</b> · ${esc(names[s[1]])}<br>${s[0] + 1}' · <b>${dec(s[4], 2)}</b> xG · ${esc(word(s[6]))}<br>${esc(word(s[5]))}, ${esc(word(s[7]).toLowerCase())}${s[9] ? ` · assist ${esc(s[9])}` : ""}`);
    return `<g data-tip="${tip}"><circle class="hit" cx="${(sx * 105).toFixed(2)}" cy="${(sy * 68).toFixed(2)}" r="${Math.max(r, 2.2).toFixed(2)}"/><circle class="shot ${s[5] === "Goal" ? "goal" : s[5] === "SavedShot" ? "saved" : "off"}" cx="${(sx * 105).toFixed(2)}" cy="${(sy * 68).toFixed(2)}" r="${r.toFixed(2)}"/></g>`;
  }).join("");
  const say = (s) => { const cs = chances.filter((x) => x[1] === s); return `${names[s]} ${cs.length} shots, ${cs.filter((x) => x[5] === "Goal").length} scored`; };
  const owns = shots.filter(own), sides = xgLines(shots, m), colors = clubColors([m.home_id, m.away_id]);
  const off = sides.map((l, i) => (l.summed && m.xg ? `${esc(names["ha"[i]])}'s line ends at summed shot xG, ${dec(l.total, 2)}, not the match xG of ${dec(m.xg[i], 2)}.` : "")).filter(Boolean);
  const top = data.players ? ["h", "a"].flatMap((s) => (data.players[s] || []).map((p) => ({ ...p, side: s }))).filter((p) => p.xg + p.xa > 0).sort((a, b) => b.xg + b.xa - (a.xg + a.xa)).slice(0, 3) : [];
  return `<fieldset class="frame mp-after mp-shots" data-series><legend>Chances</legend>
    <h4>Shot map</h4><div class="mp-pitch"><svg viewBox="-2 -2 109 72" role="img" aria-label="${esc(`Shot map: ${say("h")}, shooting right; ${say("a")}, shooting left. The shot list below has every shot.`)}"><g class="pitch">${pitchLines(68)}</g>${dots}</svg>
      <p class="mp-dir"><span>${clubName(m.home_id, m.home, "inline")} →</span><span>← ${clubName(m.away_id, m.away, "inline")}</span></p></div>
    <p class="mp-key"><span><i class="k goal"></i>Goal</span><span><i class="k saved"></i>Saved</span><span><i class="k off"></i>Missed, blocked or post</span><span>Circle area is the shot's xG</span></p>
    <details class="mp-list"><summary>Shot list</summary>${boardTable(["Min", "Player", "xG", "Result", "Situation", "Body", "Assist"], shots.map((s) => `<tr class="${s[5] === "Goal" || own(s) ? "lit" : ""}"><td>${s[0] + 1}'</td><td class="l">${clubCrest(ids[s[1]], "inline")} ${esc(s[8])}</td><td>${own(s) ? "–" : dec(s[4], 2)}</td><td class="l">${esc(word(s[5]))}</td><td class="l">${esc(word(s[6]))}</td><td class="l">${esc(word(s[7]))}</td><td class="l">${s[9] ? esc(s[9]) : ""}</td></tr>`), { raw: true })}</details>
    <h4>xG through the game</h4><p class="mp-key">${sides.map((l, i) => `<span class="k-item" data-s="${"ha"[i]}"><i class="sw" style="background:${colors[i]}"></i>${clubName(ids["ha"[i]], names["ha"[i]], "inline")} <b>${dec(l.total, 2)}</b>${l.summed ? " summed shot xG" : ""}</span>`).join("")}</p>
    <div class="mp-xgline" id="mp-xgline"></div><p class="note">Each step is a chance; amber bulbs are goals.${off.length ? ` ${off.join(" ")}` : ""}${owns.length ? ` Own goals are left off: ${owns.map((s) => `${esc(s[8])} (${s[0] + 1}') for ${esc(names[other(s[1])])}`).join("; ")}.` : ""}</p>
    ${data.retro ? `<h4>From the chances</h4><p class="mp-retro"><span><b>${pct1(data.retro[0])}</b> ${esc(m.home)} win</span><span><b>${pct1(data.retro[1])}</b> Draw</span><span><b>${pct1(data.retro[2])}</b> ${esc(m.away)} win</span></p><p class="note">How often these chances give each result. After the fact, not a forecast.</p>` : ""}
    ${top.length ? `<h4>Standouts</h4>${boardTable(["Player", "Min", "Shots", "xG", "xA", "Key passes"], top.map((p) => `<tr><td class="l">${clubCrest(ids[p.side], "inline")} <b>${esc(p.player)}</b></td><td>${p.minutes}</td><td>${p.shots}</td><td class="b">${dec(p.xg, 2)}</td><td class="b">${dec(p.xa, 2)}</td><td>${p.key_passes}</td></tr>`), { cls: "mp-stand", leftFirst: true, raw: true })}<p class="note">Top three by xG + xA.</p>` : ""}
    <p class="note">Data: Understat.</p></fieldset>`;
}

function drawXg() {
  const box = $("mp-xgline");
  if (!box || !page?.shots) return;
  const { m } = page, { shots } = page.shots, sides = xgLines(shots, m), lines = sides.map((l) => l.steps), totals = sides.map((l) => l.total);
  const W = Math.round(Math.max(300, box.clientWidth || 760)), H = W < 480 ? 210 : 270, pad = { l: 34, r: 40, t: 16, b: 24 };
  const events = page.detail?.events, last = Math.max(90, ...shots.map((s) => s[0] + 1), ...(events || []).map((e) => e.minute));
  const top = Math.max(1, Math.ceil(Math.max(...totals) * 2) / 2), step = top > 3 ? 1 : 0.5;
  const x = (t) => pad.l + (t / last) * (W - pad.l - pad.r), y = (v) => H - pad.b - (v / top) * (H - pad.t - pad.b);
  const yTicks = []; for (let v = 0; v <= top + 1e-9; v += step) yTicks.push(v);
  const grid = yGrid({ W, pad, y, ticks: yTicks, fmt: (v) => dec(v), offset: 6, dy: 3.5 })
    + [0, 15, 30, 45, 60, 75, 90].map((t) => `<line class="grid" x1="${x(t)}" x2="${x(t)}" y1="${H - pad.b}" y2="${H - pad.b + 4}"/><text class="tick" x="${x(t)}" y="${H - 8}" text-anchor="middle">${t}'</text>`).join("");
  const path = (st) => `M${x(0)} ${y(0)}${st.map((s) => `H${x(s.t).toFixed(1)}V${y(s.v).toFixed(1)}`).join("")}H${x(last)}`;
  const at = (st, t) => st.reduce((v, s) => (s.t <= t ? s.v : v), 0);
  const moments = events ? events.filter((e) => isGoal(e) || e.type === "red").map((e) => ({
    side: eventSide(e), t: Math.max(0, e.minute - 1), red: e.type === "red",
    text: `${e.clock}' ${surname(e.players[0])}${e.type === "own_goal" ? " (og)" : e.type === "red" ? " red card" : ""}`, label: eventLabel(e, m),
  })) : shots.filter((s) => s[5] === "Goal" || own(s)).map((s) => ({
    side: own(s) ? other(s[1]) : s[1], t: s[0], red: false, text: `${s[0] + 1}' ${surname(s[8])}${own(s) ? " (og)" : ""}`, label: `${s[0] + 1}' ${s[8]}${own(s) ? " (own goal)" : ""}`,
  }));
  const scorers = moments.map((e) => ({ ...e, cx: x(e.t), cy: y(at(lines[e.side === "h" ? 0 : 1], e.t)) }));
  const placed = scorers.map(({ cx, cy }) => ({ x0: cx - 5, x1: cx + 5, y0: cy - 5, y1: cy + 5 }));
  const goals = scorers.map(({ text, label, red, cx, cy }) => {
    const w = text.length * 6.2, right = cx + 6 + w > x(last), x0 = right ? cx - 6 - w : cx + 6;
    let ly = cy - 7;
    while (placed.some((p) => x0 < p.x1 && x0 + w > p.x0 && ly - 9 < p.y1 && ly + 2 > p.y0)) ly -= 11;
    placed.push({ x0, x1: x0 + w, y0: ly - 9, y1: ly + 2 });
    return { label, svg: `<g data-tip="${esc(esc(label))}">${red ? `<rect class="card" x="${(cx - 3).toFixed(1)}" y="${(cy - 5).toFixed(1)}" width="6" height="10"/>` : `<circle class="goal" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="4.5"/>`}<text class="glbl${red ? " card-label" : ""}" x="${(right ? cx - 6 : cx + 6).toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="${right ? "end" : "start"}">${esc(text)}</text></g>` };
  });
  const ends = spreadLabels(totals.map((v, i) => ({ i, y0: y(v) + 3.5 })), 12, null, H - pad.b + 4);
  const colors = clubColors([m.home_id, m.away_id]);
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`xG through the game: ${m.home} ${dec(totals[0], 2)}, ${m.away} ${dec(totals[1], 2)}.${goals.length ? ` Goals and red cards: ${goals.map((g) => g.label).join(", ")}.` : ""}`)}">${grid}
    <path class="xa" data-s="a" style="stroke:${colors[1]}" d="${path(lines[1])}"/><path class="xh" data-s="h" style="stroke:${colors[0]}" d="${path(lines[0])}"/>
    ${ends.map((e) => `<text class="end${e.i ? " away" : ""}" data-s="${"ha"[e.i]}" x="${x(last) + 5}" y="${e.y.toFixed(1)}">${dec(totals[e.i], 2)}</text>`).join("")}${goals.map((g) => g.svg).join("")}</svg>`;
}

function sides(m, comp, table, clubs, files) {
  const rated = clubs?.clubs || [], teams = table?.teams || [];
  const avg = Object.fromEntries(STRENGTH.map(([k]) => [k, rated.reduce((s, c) => s + c[k], 0) / Math.max(1, rated.length)]));
  const entry = (id) => { const i = teams.findIndex((t) => t.id === id); return i < 0 ? null : { t: teams[i], p: i + 1 }; };
  const row = (l, fn) => { const [h, a] = [fn(m.home_id), fn(m.away_id)]; return h || a ? `<tr><td class="h">${h}</td><th scope="row">${l}</th><td class="a">${a}</td></tr>` : ""; };
  const goals = Object.fromEntries([m.home_id, m.away_id].map((id) => {
    const gs = files.flatMap((f) => f.matches).filter((x) => x.score && x.kickoff < m.kickoff && (x.home_id === id || x.away_id === id));
    const tot = (rs, f) => rs.reduce(([a, b], x) => { const [gf, ga] = sidePair(x[f], x.home_id === id); return [a + gf, b + ga]; }, [0, 0]);
    const xgs = gs.filter((x) => x.xg);
    return [id, { n: gs.length, goals: tot(gs, "score"), nx: xgs.length, xg: tot(xgs, "xg") }];
  }));
  const gms = (n) => `${n} game${n === 1 ? "" : "s"}`, pg = ([f, a], n) => `<span class="mp-pair"><b>${dec(f / n, 2)}</b> – <b>${dec(a / n, 2)}</b></span>`;
  const rows = STRENGTH.map(([k, l]) => row(l, (id) => { const c = rated.find((x) => x.id === id); return c ? `<b>${dec(c[k])}</b> ${rankTag(c[`${k}_rank`], "span")}<span class="meter"><i style="width:${c[k]}%"></i><em style="left:${avg[k]}%" title="Average club"></em></span>` : ""; })).join("")
    + row(comp.slug === "champions-league" ? "League phase" : "Table", (id) => { const e = entry(id); return e ? `<b>${ordinal(e.t.position)}</b> · ${e.t.points} pts <small>after ${e.t.played}</small>` : ""; })
    + row("Projected finish", (id) => { const e = entry(id); return e ? `<b>${ordinal(e.p)}</b> · ${Math.round(e.t.xpts)} pts <small>80%: ${e.t.p10}–${e.t.p90}</small>` : ""; })
    + row("Last five", (id) => { const ls = played(id, m.kickoff).slice(-5); return ls.length ? `<span class="mp-form">${ls.map((x) => `<span data-tip="${x.tip}"><span class="res r${x.r}">${"WDL"[x.r]}</span><small>${x.gf}–${x.ga}</small></span>`).join("")}</span>` : ""; })
    + row("Goals per game", (id) => (goals[id].n ? `${pg(goals[id].goals, goals[id].n)} <small>for – against · ${gms(goals[id].n)}</small>` : ""))
    + (goals[m.home_id].nx || goals[m.away_id].nx ? row("xG per game", (id) => (!goals[id].n ? "" : goals[id].nx ? `${pg(goals[id].xg, goals[id].nx)} <small>for – against · xG for ${goals[id].nx} of ${gms(goals[id].n)}</small>` : `<small>No xG for its ${gms(goals[id].n)}</small>`)) : "");
  return rows ? `<fieldset class="frame"><legend>The two sides</legend>${sidesTable(m, rows)}<p class="note">Rating = share of points against an average European side; tick = average club. Last five and goals cover every competition before kickoff; xG covers the five leagues only.</p></fieldset>` : "";
}

const updateHeat = (focus) => { $("view-match").querySelector(".mp-where").outerHTML = wherePlayed(page.m); $("view-match").querySelector(focus)?.focus(); };
$("view-match").addEventListener("click", (e) => {
  const mode = e.target.closest("button[data-mode]"), hs = e.target.closest("[data-heat-side]"), sub = e.target.closest(".mp-subs");
  if (mode && page && mode.dataset.mode !== page.mode) { page.mode = mode.dataset.mode; render(); $("view-match").querySelector(`button[data-mode="${page.mode}"]`).focus(); }
  else if (hs && page) { page.heatSide = hs.dataset.heatSide; page.heatPlayer = ""; updateHeat(`[data-heat-side="${page.heatSide}"]`); }
  else if (e.target.closest("#mp-heat-positions") && page) { page.positions = !page.positions; updateHeat("#mp-heat-positions"); }
  else if (sub) { const on = sub.getAttribute("aria-pressed") !== "true"; sub.setAttribute("aria-pressed", String(on)); sub.closest(".mp-feed-head").nextElementSibling.classList.toggle("no-subs", !on); }
});
$("view-match").addEventListener("change", (e) => { if (e.target.id === "mp-heat-player" && page) { page.heatPlayer = e.target.value; updateHeat("#mp-heat-player"); } });
watchChart(() => { if (page && !$("view-match").hidden) drawXg(); }, () => {
  if (!page || $("view-match").hidden) return;
  drawXg();
  const colors = clubColors([page.m.home_id, page.m.away_id]);
  $("view-match").querySelectorAll(".mp-shots .k-item[data-s]").forEach((el) => { el.querySelector(".sw").style.backgroundColor = colors[el.dataset.s === "h" ? 0 : 1]; });
});
