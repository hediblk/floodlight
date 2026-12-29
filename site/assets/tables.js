import {
  $, esc, ordinal, num, pct, bulb, forecastPages, getJSON, setStatus, clubName, clubCrest, loadForm, formDots, formPoints,
  askData, askTag, dayKey, parseDay, shortDate, verdict, expandable, baseWeek, utcDate, moveBadge, chips, signed, tipText, dateText,
} from "./core.js";
import { crestPlot, percentAxis, timeSeriesChart, watchChart } from "./charts.js";
import { matchRow, matchPanel, stakeNow } from "./matches.js";
import { pointsByClub } from "./scorecard.js";
import { cardChips, offerCard, raceCard } from "./cards.js";

const STAGES = [["playoffs", "Play-offs"], ["round16", "Round of 16"], ["quarterfinal", "Quarter-finals"], ["semifinal", "Semi-finals"], ["final", "Final"]];
const KNOCKOUTS = [["PLAYOFFS", "Knockout play-offs", "PO"], ["LAST_16", "Round of 16", "R16"], ["QUARTER_FINALS", "Quarter-finals", "QF"], ["SEMI_FINALS", "Semi-finals", "SF"], ["FINAL", "Final", "F"]];
const B_SHORT = { "Atlético Madrid": "Atlético", "Atletico Madrid": "Atlético", "Bayern München": "Bayern", "Bayern Munchen": "Bayern", "Man United": "Man Utd", "Sporting CP": "Sporting", "Club Brugge": "Brugge", "Slovan Bratislava": "Slovan", "Real Sociedad": "Sociedad", "Eintracht Frankfurt": "Frankfurt", "Newcastle United": "Newcastle", "Nottingham Forest": "Forest", "Crystal Palace": "Palace", "Borussia Dortmund": "Dortmund", "Bournemouth": "B’mouth", "Viktoria Plzeň": "Plzeň" };
const UCL_METRICS = [["top8", "Top 8"], ["top24", "Top 24"], ["last16", "Last 16"], ["qf", "Quarter-finals"], ["sf", "Semi-finals"], ["final", "Final"], ["title", "Winner"]];
const RACE_STAGES = { last16: "round16", qf: "quarterfinal", sf: "semifinal", final: "final" };
const WIDE = new Set(["title", "final", "sf"]);
const MOVE = 3;

// Chance cells: a dash for none, amber for a live chance, red once the danger is real.
export const chanceCell = (v, tone = "") => `<td class="${v <= 0 ? "off" : tone === "warn" ? (v >= 10 ? "warn" : "") : tone === "lit" ? (v >= 1 ? "lit" : "") : tone}">${num(v)}</td>`;

let slugMap = new Map(), sort = null;
let rounds = [], rTeams = [], rMode = "round", rChosen = null, rTeam = null;
const raceChoice = {};
let tableToken = 0, raceState = null, formReady = false, redrawTable = () => {};

const sortValue = (t, key) => (key === "form" ? formPoints(t.id) : key === "projected" ? t.xpts : t[key]);
const liveOf = (t, key) => (RACE_STAGES[key] ? t.stages[RACE_STAGES[key]] : stakeNow(t, key));
const nowOf = (t, key) => Math.round(liveOf(t, key));

export async function showTables(slug, refresh = false) {
  const mine = ++tableToken, view = $("view-tables"), state = $("table-state");
  // Keep the matching static forecast visible while loading, never another league's rows.
  const saved = view.dataset.slug === slug;
  state.hidden = saved;
  state.classList.toggle("blocking", !saved);
  $("table-message").textContent = "Loading forecast…";
  $("table-retry").hidden = true;
  let data, matches, clubs, form;
  try {
    const files = Promise.all([
      getJSON(`${slug}.json`, { refresh }),
      getJSON(`matches/${slug}.json`).catch(() => null),
      getJSON("clubs.json").then(c => c.clubs, () => []),
    ]);
    formReady = false;
    form = loadForm().catch(() => {}).then(() => { if (mine === tableToken) formReady = true; });
    [data, matches, clubs] = await files;
    if (data?.slug !== slug) throw new Error("competition mismatch");
    if (!Array.isArray(data.teams) || !data.teams.length) throw new Error("no teams");
  } catch (err) {
    if (mine !== tableToken || view.hidden) return;
    setStatus(null);
    state.hidden = false;
    $("table-message").textContent = saved ? "Showing the saved forecast. The interactive table could not be loaded." : `This forecast could not be loaded (${err.message}).`;
    $("table-retry").hidden = false;
    // A valid JSON response can still belong to a different competition.
    $("table-retry").onclick = () => showTables(slug, true);
    return;
  }
  if (mine !== tableToken || view.hidden) return;
  state.hidden = true;
  view.dataset.slug = slug;
  render(data, matches, clubs);
  // Other leagues' fixtures only affect the form dots. Keep open rows intact as they arrive.
  if (formReady) return;
  await form;
  if (mine !== tableToken || view.hidden) return;
  if (sort?.slug === slug && sort.key === "form") return renderTable(data, matches);
  for (const cell of $("table").querySelectorAll("td[aria-busy]")) {
    cell.innerHTML = formDots(data.teams[cell.parentElement.dataset.i].id);
    cell.removeAttribute("aria-busy");
  }
}

function render(data, matches, clubs) {
  slugMap = new Map(clubs.map(t => [t.id, t.slug]));
  const ucl = data.kind === "ucl";
  if (!forecastPages[data.slug]) document.title = `${data.name} forecast ${data.season} | Floodlight`;
  setStatus(data.generated_at, data.data_cutoff);
  const [fav] = [...data.teams].sort((a, b) => b.title - a.title);
  $("hero-legend").innerHTML = `<h1>${esc(data.name)} ${esc(data.season)} · Title forecast</h1>`;
  $("hero-in").innerHTML = `<div class="who"><h2>${clubName(fav.id, fav.name, "hero")}</h2>
    <p class="caption">${ucl ? `<b>${pct(fav.stages.final)}</b> to reach the final` : `Projected <b>${Math.round(fav.xpts)}</b> pts (${fav.p10}–${fav.p90})`}</p></div>
    <div class="numeral on" role="img" aria-label="${esc(`${fav.name}: ${pct(fav.title)} chance of ${ucl ? "winning it" : "the title"}`)}">${num(fav.title)}<sup>%</sup></div>`;
  const hero = $("hero");
  hero.querySelector(".ask-tag")?.remove();
  delete hero.dataset.ask;
  renderRaces(data);
  showRace(data);
  renderTable(data, matches);
  showOpponents(data, matches?.matches || [], clubs);
  $("rounds-frame").hidden = $("ko-frame").hidden = $("bracket-frame").hidden = !ucl;
  if (ucl) {
    const subject = { kind: "cl", label: "Champions League", detail: `${data.n_sim.toLocaleString("en-GB")} simulations`, href: "#champions-league",
      suggestions: ["Who are the favourites and why?", `Why does the bracket show ${data.bracket.champion} winning?`, "What changed since last week?"] };
    for (const f of [hero, $("bracket-frame")]) {
      f.dataset.ask = JSON.stringify(subject);
      if (!f.querySelector(".ask-tag")) f.insertAdjacentHTML("beforeend", askTag);
    }
    showRounds(data);
    renderKnockouts(data);
    renderBracket(data);
  }
}

function renderRaces(data) {
  const t = data.teams, pick = (f, lo, hi) => t.filter((x) => x[f] >= lo && x[f] <= hi).sort((a, b) => b[f] - a[f]).slice(0, 6);
  const line = (title, rows, f, tone, empty) => `<div class="race ${tone}"><h2>${title}</h2>${rows.length
    ? `<ol>${rows.map((x) => `<li><span class="nm">${clubName(x.id, x.name)}</span><span class="v">${pct(x[f])}</span></li>`).join("")}</ol>`
    : `<span class="empty">${empty}</span>`}</div>`;
  $("races").innerHTML = (data.kind === "ucl" ? [
    line("Final", [...t].sort((a, b) => b.stages.final - a.stages.final).slice(0, 6).map((x) => ({ ...x, final: x.stages.final })), "final", "", ""),
    line("Top 8", pick("r16", 15, 92), "r16", "", "No close calls right now."),
    line("Out", pick("out", 10, 95), "out", "red", "Nobody in real danger."),
  ] : [
    line("Title", t.filter((x) => x.title >= 0.5).sort((a, b) => b.title - a.title).slice(0, 6), "title", "", ""),
    line(`Top ${data.zones.find((z) => z.key === "ucl").to}`, pick("ucl", 4, 97), "ucl", "", "The top places look settled."),
    line("Relegation", t.filter((x) => x.releg >= 4).sort((a, b) => b.releg - a.releg).slice(0, 6), "releg", "red", "Nobody in real danger."),
  ]).join("");
}

function renderTable(data, matches) {
  const ucl = data.kind === "ucl", modelPoints = pointsByClub(matches?.matches || [], ucl), phone = innerWidth < 700;
  const n = data.teams.length, size = ucl ? 8 : 13, gaps = ucl ? new Set([9, 25]) : new Set();
  const top = Math.min(ucl ? 25 : 50, Math.max(...data.teams.flatMap((t) => t.probs)));
  const lo = Math.min(...data.teams.map((t) => Math.min(t.points, t.p10))), hi = Math.max(...data.teams.map((t) => t.p90));
  const x = (v) => (((v - lo) / Math.max(1, hi - lo)) * 100).toFixed(1);
  const good = data.zones[0], bad = data.zones.at(-1), playoffDrop = !ucl && n === 18;
  const zones = ucl ? [["r16", "Top 8 %", "lit"], ["playoff", "Play-off %", ""], ["out", "Out %", "warn"]]
    : [["title", "Title %", "lit"], ["ucl", `Top ${good.to} %`, "b"], ["europe", `${ordinal(data.zones[1].from)}–${ordinal(data.zones[1].to)} %`, "", "Europa and Conference League places, unless a cup winner takes one"],
      ["releg", "Drop %", "warn", playoffDrop ? `${ordinal(bad.from)}–${ordinal(n)}. The ${ordinal(bad.from)} goes to a play-off` : ""]];
  const head = Array.from({ length: n }, (_, i) => {
    const pos = i + 1;
    return `<span class="${pos <= good.to ? "z-good" : pos >= bad.from ? "z-bad" : ""}${gaps.has(pos) ? " gap" : ""}">${!ucl || [1, 8, 9, 24, 25, 36].includes(pos) ? pos : ""}</span>`;
  }).join("");
  const cuts = ucl ? { 8: ["▲ Round of 16 · ▼ Play-offs", ""], 24: ["▼ Eliminated", "bad"] }
    : { [good.to]: ["▲ Champions League", ""], ...(playoffDrop && { [bad.from - 1]: ["▼ Relegation play-off", "bad"] }), [playoffDrop ? bad.from : bad.from - 1]: ["▼ Relegation", "bad"] };
  const by = sort?.slug === data.slug ? sort.key : null;
  const order = data.teams.map((_, i) => i);
  if (by) order.sort((a, b) => sortValue(data.teams[b], by) - sortValue(data.teams[a], by) || a - b);
  const th = (k, l, cls = "", tip = "") => `<th class="sortable ${cls}${by === k ? " sorted" : ""}" data-sort="${k}" tabindex="0" aria-sort="${by === k ? "descending" : "none"}" ${tip && tipText(tip)}>${l}</th>`;
  const row = (k, v) => `<span class="tip-row"><span>${k}</span><b>${v}</b></span>`;
  const versus = (t) => {
    const m = modelPoints.get(t.id);
    if (!m?.n) return '<td class="vsm off">–</td>';
    const tip = `<b>${m.n} finished games with a forecast</b>${row("Points won", m.actual)}${row("Expected", m.expected.toFixed(1))}${row("Published before kickoff", `${m.published} of ${m.n}`)}`;
    return `<td class="vsm" data-tip="${esc(tip)}">${signed(m.delta, 1, true)}</td>`;
  };
  const strip = (t) => {
    const tip = `<b>${clubName(t.id, t.name, "inline")}</b>${row("Projected", t.xpts.toFixed(1))}${row("80% range", `${t.p10}–${t.p90}`)}${row(`Now, after ${t.played}`, t.points)}`;
    return `data-tip="${esc(tip)}"><span class="rg"><span class="band" style="left:${x(t.p10)}%;width:${x(t.p90) - x(t.p10)}%"></span><span class="now" style="left:${x(t.points)}%"></span><span class="proj" style="left:${x(t.xpts)}%"></span></span>`;
  };
  const bulbs = (t) => t.probs.map((p, j) => `<i class="${gaps.has(j + 1) ? "gap" : ""}" style="background:${bulb(p, top, 1)}" data-tip="${esc(`${clubName(t.id, t.name, "inline")} ${ordinal(j + 1)}: <b>${pct(p)}</b>`)}"></i>`).join("");
  const cols = {
    form: [th("form", "Form", "l"), (t) => formReady ? `<td class="l">${formDots(t.id)}</td>` : '<td class="l" aria-busy="true">…</td>'],
    played: ["<th>P</th>", (t) => `<td>${t.played}</td>`],
    points: [th("points", "Pts"), (t) => `<td class="b">${t.points}</td>`],
    versus: [`<th class="vsm" ${tipText("Points won minus the points the model expected")}>vs model</th>`, versus],
    gd: [th("gd", "GD"), (t) => `<td class="${t.gd >= 0 ? "gd-pos" : "gd-neg"}">${signed(t.gd, 0)}</td>`],
    projected: [th("projected", "Projected pts"), (t) => `<td class="pj" ${strip(t)}<b class="b">${Math.round(t.xpts)}</b></td>`],
    total: [th("projected", "Proj"), (t) => `<td class="b">${Math.round(t.xpts)}</td>`],
    range: ['<th class="l">Range</th>', (t) => `<td class="l" ${strip(t)}</td>`],
    places: [`<th class="l"><span class="bulb-head" style="--b:${size}px">${head}</span></th>`, (t) => `<td class="l"><span class="bulbs" style="--b:${size}px">${bulbs(t)}</span></td>`],
    ...Object.fromEntries(zones.map(([k, l, tone, tip]) => [k, [th(k, l, "", tip),
      (t) => chanceCell(t[k], tone)]])),
  };
  // Phones lead with the forecast; the current table follows on the swipe.
  const keys = zones.map(([k]) => k);
  const shown = (phone ? ["points", "total", ...keys, "places", "range", "form", "played", "versus", "gd"]
    : ["form", "played", "points", "versus", "gd", "projected", "places", ...keys]).map((k) => cols[k]);
  const span = shown.length + 2;
  const rows = order.map((i) => {
    const t = data.teams[i], rank = i + 1;
    const cut = !by && cuts[rank] && rank < n ? `<tr class="cut ${cuts[rank][1]}"><td colspan="${span}"><span>${cuts[rank][0]}</span></td></tr>` : "";
    const subject = ucl ? askData({ kind: "cl_club", club_id: t.id, label: t.name, detail: "Champions League", href: "#champions-league",
      suggestions: [`What are ${t.name}'s title chances built on?`, "How likely are they to reach the last 16?", "What changed since last week?"] }) : "";
    return `<tr class="row" data-i="${i}" aria-expanded="false" tabindex="0" ${subject}><td class="rk l">${String(rank).padStart(2, "0")}</td><td class="club l">${clubName(t.id, t.name)}</td>${shown.map(([, cell]) => cell(t)).join("")}</tr>${cut}`;
  }).join("");
  const table = $("table");
  table.innerHTML = `<thead><tr><th class="rk l">#</th><th class="club l">Club</th>${shown.map(([h]) => h).join("")}</tr></thead><tbody>${rows}</tbody>`;
  const resort = (h) => {
    const key = h.dataset.sort;
    sort = by === key ? null : { key, slug: data.slug };
    renderTable(data, matches);
    table.querySelector(`[data-sort="${key}"]`)?.focus({ preventScroll: true });
  };
  redrawTable = () => { if (phone !== innerWidth < 700) renderTable(data, matches); };
  const toggle = (tr) => {
    const open = tr.getAttribute("aria-expanded") === "true";
    if (tr.nextElementSibling?.classList.contains("detail")) tr.nextElementSibling.remove();
    tr.setAttribute("aria-expanded", String(!open));
    if (open) return;
    const t = data.teams[+tr.dataset.i], row = document.createElement("tr");
    row.className = "detail";
    const profile = t.slug && slugMap.get(t.id) ? `<a class="more" href="#clubs/${t.slug}">Club profile →</a>` : "";
    row.innerHTML = `<td colspan="${span}">${spreadPanel(t, bad.from, profile)}</td>`;
    tr.after(row);
  };
  table.onclick = (e) => { if (e.target.closest("a")) return; const h = e.target.closest("th.sortable"); if (h) return resort(h); const tr = e.target.closest("tr.row"); if (tr) toggle(tr); };
  table.onkeydown = (e) => { if (!["Enter", " "].includes(e.key)) return; const h = e.target.closest("th.sortable"), tr = e.target.closest("tr.row"); if (h) { e.preventDefault(); resort(h); } else if (tr && e.target === tr) { e.preventDefault(); toggle(tr); } };
  $("table-legend").textContent = ucl ? "League phase · projected" : "Projected table";
  $("table-key").innerHTML = `<span><i class="k-range"></i>80% range</span><span><i class="k-proj"></i>Projected</span><span><i class="k-now"></i>Now</span><span><span class="k-bulbs">${[1, 5, 20, 50].map((p) => `<i style="background:${bulb(p, top)}"></i>`).join("")}</span>Chance of each place</span>`;
  const updated = utcDate(data.generated_at, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  const notes = (data.fixture_notes || []).map((f) => `${f.home} v ${f.away}${f.kickoff ? ` (${utcDate(f.kickoff)})` : ""} was reported ${f.reported_status.toLowerCase()} and ${f.used_status === "FINISHED" ? `is counted as ${f.score} (${f.reason.replace(/^override: /, "")})` : "is simulated as if it will be replayed"}.`);
  $("table-note").textContent = [`${data.n_sim.toLocaleString("en-GB")} simulations · Updated ${updated} UTC`, ...notes].join(" · ");
}

export function spreadPanel(t, dropFrom, extra = "") {
  const max = Math.max(...t.probs), mode = t.probs.indexOf(max) + 1, many = t.probs.length > 20;
  const bars = t.probs.map((p, j) => {
    const pos = j + 1;
    return `<div class="col" data-tip="${esc(`${ordinal(pos)}: <b>${pct(p)}</b>`)}">
      <div class="bar" style="height:${((p / max) * 100).toFixed(1)}%${pos >= dropFrom ? ";--c:var(--red)" : ""}">${pos === mode ? `<span class="v">${pct(p)}</span>` : ""}</div>
      <span class="x">${!many || [1, 8, 9, 24, 25, 36].includes(pos) ? pos : ""}</span></div>`;
  }).join("");
  return `<div class="det"><dl><dt>Projected</dt><dd>${t.xpts.toFixed(1)} pts</dd><dt>80% range</dt><dd>${t.p10}–${t.p90} pts</dd><dt>Most likely</dt><dd>${ordinal(mode)}</dd><dt>Average finish</dt><dd>${t.xpos.toFixed(1)}</dd></dl>
    <div class="segs${many ? " many" : ""}" role="img" aria-label="${esc(`${t.name}: chance of each finishing place`)}">${bars}</div>${extra}</div>`;
}

export function renderKnockouts(data, table = $("ko-table"), limit = 16) {
  const cols = [["round16", "Last 16"], ["quarterfinal", "Quarters"], ["semifinal", "Semis"], ["final", "Final"], ["title", "Winner"]];
  const teams = [...data.teams].sort((a, b) => b.title - a.title || b.stages.final - a.stages.final ||
    b.stages.semifinal - a.stages.semifinal || b.stages.quarterfinal - a.stages.quarterfinal ||
    b.stages.round16 - a.stages.round16 || b.r16 - a.r16).slice(0, limit);
  const cell = (p, k) => `<td class="p${p <= 0 ? " off" : k === "title" ? " lit" : ""}" ${tipText(`${cols.find(([key]) => key === k)[1]} · ${p.toFixed(1)}%`)}><i style="background:${bulb(p, 100)}"></i><span>${num(p)}</span></td>`;
  table.innerHTML = `<thead><tr><th class="rk l">#</th><th class="club l">Club</th>${cols.map(([, l]) => `<th>${l} %</th>`).join("")}</tr></thead>
    <tbody>${teams.map((t, i) => `<tr><td class="rk l">${String(i + 1).padStart(2, "0")}</td><td class="club l">${clubName(t.id, t.name)}</td>${cols.map(([k]) => cell(k in t.stages ? t.stages[k] : t[k], k)).join("")}</tr>`).join("")}</tbody>`;
}

export function renderBracket(data, el = $("bracket")) {
  const b = data.bracket, byName = new Map(data.teams.map((t) => [t.name, t.id]));
  const champion = data.teams.find((t) => t.name === b.champion), seeds = new Map((b.seeds || []).map((nm, i) => [nm, i + 1]));
  const key = (nm, id) => String(id ?? byName.get(nm) ?? nm), at = (r, s) => `style="grid-row:${r + 1} / span ${s}"`;
  const team = (nm, id) => clubName(id ?? byName.get(nm), nm, "inline", B_SHORT[nm]);
  const tieHtml = (tie, stage, pos) => {
    const side = (nm, id) => `<div class="tm ${nm === tie.winner ? "win" : ""}" data-t="${esc(key(nm, id))}"><span class="nm">${team(nm, id)}</span><em>${nm === tie.winner && !tie.observed ? pct(tie.advance) : ""}</em></div>`;
    const placed = (nm) => (stage === "playoffs" && seeds.get(nm) ? ` ${ordinal(seeds.get(nm))}` : "");
    const chance = (nm) => (tie.observed ? (nm === tie.winner ? "Through" : "Out") : pct(nm === tie.winner ? tie.advance : 100 - tie.advance));
    const tip = `<b>${STAGES.find(([k]) => k === stage)[1]}</b>${[[tie.team1, tie.team1_id], [tie.team2, tie.team2_id]].map(([nm, id]) =>
      `<span class="tip-row"><span>${clubName(id ?? byName.get(nm), nm, "inline")}${placed(nm)}</span><b>${chance(nm)}</b></span>`).join("")}`;
    const t1 = tie.team1_id ?? byName.get(tie.team1), t2 = tie.team2_id ?? byName.get(tie.team2);
    const subject = data.kind === "ucl" && t1 && t2 ? askData({ kind: "cl_tie", stage, team1_id: t1, team2_id: t2, crest: t1, label: `${tie.team1} v ${tie.team2}`, detail: STAGES.find(([k]) => k === stage)[1], href: "#champions-league",
      suggestions: [`Why are ${tie.winner} favourites here?`, "How close is this tie?", "How was this pairing chosen?"] }) : "";
    return `<div class="tie" data-w="${esc(key(tie.winner, tie.winner_id))}" ${pos} data-tip="${esc(tip)}" ${subject}>${side(tie.team1, tie.team1_id)}${side(tie.team2, tie.team2_id)}</div>`;
  };
  const directHtml = (nm, id, pos) => `<div class="tie direct" data-w="${esc(key(nm, id))}" ${pos} ${tipText("Top 8 skip the play-offs")}>
    <div class="tm win" data-t="${esc(key(nm, id))}"><span class="nm">${team(nm, id)}</span><em>${seeds.get(nm) ? ordinal(seeds.get(nm)) : ""}</em></div></div>`;
  const playoffs = b.stages.playoffs || [], half = (list, s) => (s === "l" ? list.slice(0, Math.ceil(list.length / 2)) : list.slice(Math.ceil(list.length / 2)));
  const col = (stage, label, s, depth) => {
    const r16 = half(b.stages.round16 || [], s);
    const items = stage === "playoffs" && r16.length
      ? r16.flatMap((tie, i) => [[tie.team1, tie.team1_id], [tie.team2, tie.team2_id]].map(([nm, id], k) => {
          const feeder = playoffs.find((p) => p.winner === nm), pos = at((2 * i + k) * 2, 2);
          return feeder ? tieHtml(feeder, stage, pos) : directHtml(nm, id, pos);
        }))
      : (() => { const list = half(b.stages[stage] || [], s), sp = 16 / Math.max(1, list.length); return list.map((tie, i) => tieHtml(tie, stage, at(i * sp, sp))); })();
    return `<div class="b-col ${s}" data-side="${s}" data-depth="${depth}"><h3>${label}</h3><div class="b-ties">${items.join("")}</div></div>`;
  };
  const koRounds = STAGES.filter(([s]) => s !== "final"), final = (b.stages.final || [])[0];
  const caption = final?.observed ? "Winner" : champion ? `${pct(champion.title)} to win it` : "";
  const champ = `<div class="champ" data-t="${esc(key(b.champion, b.champion_id ?? champion?.id))}"><div class="who-won">${clubName(b.champion_id ?? champion?.id, b.champion, "card")}</div><div class="sub">${caption}</div></div>`;
  el.innerHTML = `<svg class="b-lines" aria-hidden="true"></svg>${koRounds.map(([s, l], d) => col(s, l, "l", d)).join("")}<div class="b-col c" data-side="c" data-depth="${koRounds.length}"><h3>Final</h3><div class="b-ties">${champ}${final ? tieHtml(final, "final", 'style="grid-row:8 / span 2"') : ""}</div></div>${koRounds.map(([s, l], d) => col(s, l, "r", d)).reverse().join("")}`;
  const frame = el.closest("fieldset");
  frame.querySelector("legend").textContent = final?.observed ? "Knockout bracket" : "Projected bracket";
  frame.querySelector(".note").hidden = Boolean(final?.observed);
  linkBracket(el);
}

// Joins each winner to their next tie, and lights a whole path on hover.
export function linkBracket(el) {
  el.onpointerover = (e) => traceTeam(el, e.target.closest(".tm, .champ")?.dataset.t);
  el.onpointerleave = (e) => { if (e.pointerType === "mouse") traceTeam(el, null); };
  drawBracketLines(el);
  bracketObserver.disconnect();
  bracketObserver.observe(el);
}

function drawBracketLines(el) {
  const svg = el.querySelector(".b-lines");
  if (!svg) return;
  const box = el.getBoundingClientRect(), cols = [...el.querySelectorAll(".b-col")], paths = [];
  for (const col of cols) {
    const depth = Number(col.dataset.depth), side = col.dataset.side;
    if (!depth) continue;
    const feeders = cols.filter((c) => Number(c.dataset.depth) === depth - 1 && (side === "c" || c.dataset.side === side)).flatMap((c) => [...c.querySelectorAll(".tie")]);
    for (const slot of col.querySelectorAll(".tie .tm")) {
      const from = feeders.find((t) => t.dataset.w === slot.dataset.t);
      if (!from) continue;
      // An undecided tie has no winner's row to start from.
      const a = (from.querySelector(`.tm[data-t="${CSS.escape(slot.dataset.t)}"]`) || from).getBoundingClientRect();
      const r = from.getBoundingClientRect(), z = slot.getBoundingClientRect(), ltr = r.left < z.left;
      const x1 = (ltr ? r.right : r.left) - box.left, y1 = a.top + a.height / 2 - box.top;
      const x2 = (ltr ? z.left : z.right) - box.left, y2 = z.top + z.height / 2 - box.top, xm = Math.round((x1 + x2) / 2) + 0.5;
      paths.push(`<path${from.classList.contains("direct") ? ' class="bye"' : ""} data-t="${esc(slot.dataset.t)}" d="M${x1} ${Math.round(y1) + 0.5}H${xm}V${Math.round(y2) + 0.5}H${x2}"/>`);
    }
  }
  const champ = el.querySelector(".champ"), final = el.querySelector(".b-col.c .tie");
  if (champ && final) {
    const c = champ.getBoundingClientRect(), f = final.getBoundingClientRect();
    paths.push(`<path data-t="${esc(champ.dataset.t)}" d="M${Math.round(f.left + f.width / 2 - box.left) + 0.5} ${f.top - box.top}V${c.bottom - box.top}"/>`);
  }
  svg.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
  svg.innerHTML = paths.join("");
  if (el.dataset.trace) traceTeam(el, el.dataset.trace);
}
const bracketObserver = new ResizeObserver((es) => es.forEach((e) => drawBracketLines(e.target)));
function traceTeam(el, t) {
  if (t) el.dataset.trace = t; else delete el.dataset.trace;
  el.querySelectorAll(".on").forEach((n) => n.classList.remove("on"));
  if (t) el.querySelectorAll(`[data-t="${CSS.escape(t)}"]`).forEach((n) => { n.classList.add("on"); n.closest(".tie")?.classList.add("on"); });
}
/* ---------- Champions League rounds ---------- */
async function showRounds(table) {
  try {
    const [file] = await Promise.all([getJSON("matches/champions-league.json"), loadForm().catch(() => {})]);
    const byKey = new Map();
    for (const m of file.matches) {
      const ko = KNOCKOUTS.find(([s]) => s === m.stage), k = ko ? ko[0] : `md${m.md}`;
      if (!byKey.has(k)) byKey.set(k, ko ? { key: k, label: ko[1], short: ko[2], order: 100 + KNOCKOUTS.indexOf(ko), matches: [] } : { key: k, label: `Matchday ${m.md}`, short: `MD ${m.md}`, order: m.md, matches: [] });
      byKey.get(k).matches.push(m);
    }
    rounds = [...byKey.values()].sort((a, b) => a.order - b.order);
    rounds.forEach((r) => r.matches.sort((a, b) => a.kickoff.localeCompare(b.kickoff) || a.id - b.id));
  } catch (err) { $("rounds").innerHTML = `<p class="note">Fixtures could not be loaded (${esc(err.message)}).</p>`; return; }
  const names = new Map(rounds.flatMap((r) => r.matches.flatMap((m) => [[m.home_id, m.home], [m.away_id, m.away]])));
  rTeams = [...names].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
  const next = () => rounds.find((r) => r.matches.some((m) => !m.score && new Date(m.kickoff) > Date.now() - 2 * 864e5)) || rounds.at(-1);
  if (!rounds.some((r) => r.key === rChosen)) rChosen = next().key;
  if (!rTeams.some((t) => t.id === rTeam)) rTeam = (table.teams.find((t) => names.has(t.id)) || rTeams[0]).id;
  renderRounds(next().key);
}

function renderRounds(nextKey = rounds.find((r) => r.matches.some((m) => !m.score && new Date(m.kickoff) > Date.now() - 2 * 864e5))?.key) {
  const focus = document.activeElement;
  const control = $("round-nav").contains(focus) && (focus.dataset.mode ? `[data-mode="${focus.dataset.mode}"]` : focus.dataset.step ? `[data-step="${focus.dataset.step}"]:enabled` : "#round-pick");
  const list = rMode === "round" ? rounds.map((r) => [r.key, r.label + (r.key === nextKey ? " · next" : "")]) : rTeams.map((t) => [t.id, t.name]);
  const val = rMode === "round" ? rChosen : rTeam, idx = list.findIndex(([k]) => k === val), noun = rMode === "round" ? "round" : "team";
  $("round-nav").innerHTML = `<div class="seg" role="group" aria-label="Show fixtures">${chips([["round", "By round"], ["team", "By team"]], rMode, "mode")}</div>
    <div class="rnav"><button type="button" class="nav-step" data-step="-1" aria-label="Previous ${noun}"${idx > 0 ? "" : " disabled"}>‹</button>
    <span class="picker">${rMode === "team" ? clubCrest(rTeam) : ""}<span>${esc(list[idx]?.[1] || "")}</span><select id="round-pick" aria-label="Choose a ${noun}">${list.map(([k, l]) => `<option value="${k}"${k === val ? " selected" : ""}>${esc(l)}</option>`).join("")}</select></span>
    <button type="button" class="nav-step" data-step="1" aria-label="Next ${noun}"${idx < list.length - 1 ? "" : " disabled"}>›</button></div>`;
  if (control) ($("round-nav").querySelector(control) || $("round-pick")).focus({ preventScroll: true });
  const rec = (ms) => { const c = ms.map(verdict).filter(Boolean); return c.length ? `Called <b>${c.filter((v) => v.hit).length}</b> of ${c.length}` : ""; };
  const sum = (...parts) => (parts.some(Boolean) ? `<p class="rsum">${parts.filter(Boolean).join(" · ")}</p>` : "");
  if (rMode === "round") {
    const r = rounds.find((x) => x.key === rChosen), days = new Map();
    for (const m of r.matches) (days.get(dayKey(new Date(m.kickoff))) || days.set(dayKey(new Date(m.kickoff)), []).get(dayKey(new Date(m.kickoff)))).push(m);
    const dayLbl = (k) => {
      const near = { [-1]: "Yesterday", 0: "Today", 1: "Tomorrow" }[Math.round((parseDay(k) - parseDay(dayKey(new Date()))) / 864e5)];
      const dt = dateText(parseDay(k), { weekday: "long", day: "numeric", month: "long" });
      return near ? `${near} · ${dt}` : dt;
    };
    $("rounds").innerHTML = sum(rec(r.matches))
      + [...days].map(([k, ls]) => `<h3 class="dgroup">${esc(dayLbl(k))}</h3><div class="mlist">${ls.map((m) => matchRow(m, "champions-league")).join("")}</div>`).join("");
  } else {
    const games = rounds.flatMap((r) => r.matches.filter((m) => m.home_id === rTeam || m.away_id === rTeam).map((m) => [r, m]));
    $("rounds").innerHTML = `${sum(rec(games.map(([, m]) => m)), slugMap.has(rTeam) && `<a href="#clubs/${slugMap.get(rTeam)}">Club profile →</a>`)}
      <div class="mlist by-team">${games.map(([r, m]) => matchRow(m, "champions-league", (st) => `<b>${r.short}</b><br>${esc(shortDate(m.kickoff))}<br>${st}`)).join("")}</div>`;
  }
}
$("round-nav").addEventListener("click", (e) => {
  const seg = e.target.closest("button[data-mode]"), step = e.target.closest("button[data-step]");
  if (seg) rMode = seg.dataset.mode;
  else if (step && rMode === "round") rChosen = rounds[rounds.findIndex((r) => r.key === rChosen) + Number(step.dataset.step)].key;
  else if (step) rTeam = rTeams[rTeams.findIndex((t) => t.id === rTeam) + Number(step.dataset.step)].id;
  else return;
  renderRounds();
});
$("round-nav").addEventListener("change", (e) => { if (e.target.id === "round-pick") { if (rMode === "round") rChosen = e.target.value; else rTeam = Number(e.target.value); renderRounds(); } });
expandable($("rounds"), ".mrow", (row) => matchPanel(rounds.flatMap((r) => r.matches).find((x) => String(x.id) === row.dataset.id), slugMap, "champions-league"));

let opponents = [];
function showOpponents(data, matches, clubs) {
  const ratings = new Map(clubs.map(t => [t.id, t.rating]));
  const games = matches.filter(m => m.status === "FINISHED" && m.score && (data.kind !== "ucl" || m.stage === "LEAGUE_STAGE"));
  opponents = data.teams.filter(t => t.played).map(t => {
    const faced = games.filter(m => m.home_id === t.id || m.away_id === t.id)
      .map(m => ratings.get(m.home_id === t.id ? m.away_id : m.home_id));
    const rating = faced.length === t.played && faced.every(Number.isFinite)
      ? faced.reduce((sum, v) => sum + v, 0) / faced.length : null;
    return { id: t.id, name: t.name, x: rating, y: t.points, played: t.played, href: t.slug && slugMap.has(t.id) ? `#clubs/${t.slug}` : "" };
  });
  const frame = $("opponent-frame");
  frame.hidden = opponents.length < 2 || opponents.some(t => t.x == null);
  if (frame.hidden) return;
  if (data.kind === "ucl") $("bracket-frame").after(frame);
  else $("race-frame").before(frame);
  drawOpponents();
}

function drawOpponents() {
  const chart = $("opponent-chart"), W = chart.clientWidth;
  if (!W || $("opponent-frame").hidden) return;
  const mean = (k) => opponents.reduce((sum, t) => sum + t[k], 0) / opponents.length;
  const xs = opponents.map(t => t.x), wide = Math.max(...xs) - Math.min(...xs) > 10 ? 2 : 1, step = Math.max(2, Math.ceil(Math.max(...opponents.map(t => t.y)) / 6 / 5) * 5);
  chart.innerHTML = crestPlot({
    rows: opponents, W, H: W < 560 ? 400 : 480,
    x: { lo: Math.floor(Math.min(...xs) / wide) * wide, hi: Math.ceil(Math.max(...xs) / wide) * wide, step: wide, label: "Average opponent rating" },
    y: { lo: 0, hi: Math.ceil(Math.max(...opponents.map(t => t.y)) / step) * step, step, label: "Points" },
    refs: [{ x: mean("x"), label: "average" }, { y: mean("y"), label: "average" }],
    tip: (t) => `<b>${clubName(t.id, t.name, "inline")}</b><span class="tip-row"><span>Points</span><b>${t.y}</b></span><span class="tip-row"><span>Games</span><b>${t.played}</b></span><span class="tip-row"><span>Opponents, rated today</span><b>${t.x.toFixed(1)}</b></span>`,
    aria: "Points won against the average rating of the opponents faced; the table above lists the points",
  });
}
watchChart(drawOpponents);
watchChart(() => redrawTable(), null);

/* ---------- Title race chart & movers ---------- */
async function showRace(data) {
  const mine = tableToken, frame = $("race-frame"), season = data.season.split("/")[0];
  frame.hidden = true;
  raceState = null;
  let hist, weeks;
  try { [hist, weeks] = await Promise.all([getJSON(`history/${season}/${data.slug}.json`), getJSON(`history/${season}/clubs.json`).catch(() => null)]); }
  catch { return; }
  if (mine !== tableToken || !hist || hist.slug !== data.slug || hist.season !== data.season) return;
  if (!hist.dates || hist.dates.length < 2 || hist.dates.at(-1) > data.as_of.slice(0, 10)) return;
  const monday = baseWeek(weeks, data.generated_at)?.date;
  const bi = monday ? hist.dates.findLastIndex((d) => d < monday) : -1;
  const domestic = [["title", "Title"], ["ucl", `Top ${data.zones.find((z) => z.key === "ucl")?.to ?? 4}`], ["releg", "Relegation"]];
  const metrics = (data.kind === "ucl" ? UCL_METRICS : domestic).filter(([k]) => hist.metrics.includes(k));
  if (!metrics.length) return;
  const labels = new Map(metrics);
  const key = labels.has(raceChoice[data.kind]) ? raceChoice[data.kind] : labels.has("title") ? "title" : metrics[0][0];
  $("race-chips").innerHTML = chips(metrics, key, "metric");
  const past = new Map(hist.teams.map((h) => [h.id, h]));
  raceState = { data, hist, past, key, labels, base: bi < 0 ? null : { monday, i: bi } };
  // The latest point changes on refresh even when its date stays the same.
  const dates = hist.dates.slice(0, -1).reverse();
  $("race-compare").open = false;
  $("race-date").innerHTML = dates.map((d) => `<option value="${esc(d)}">${utcDate(d, { day: "numeric", month: "short", year: "numeric" })}</option>`).join("");
  $("race-date").value = dates.includes(hist.dates[bi]) ? hist.dates[bi] : dates[0];
  frame.hidden = false;
  $("race-card").innerHTML = cardChips("race", "race");
  offerCard("race", () => {
    const ucl = data.kind === "ucl";
    const kinds = ucl ? [["title", "Winner"], ["top8", "Top 8"], ["top24", "Top 24"]] : domestic;
    const races = kinds.map(([key, label]) => {
      const place = key !== "title" && key !== "releg";
      const rows = data.teams.map((t) => {
        const was = raceState.base ? past.get(t.id ?? t.slug)?.[key]?.[raceState.base.i] : null;
        return { id: t.id, name: t.name, now: nowOf(t, key), d: was == null ? null : nowOf(t, key) - Math.round(was) };
      }).filter((r) => (place ? r.now >= 3 && r.now <= 97 : r.now >= (key === "title" ? 1 : 3)))
        .sort((a, b) => (place ? Math.abs(a.now - 50) - Math.abs(b.now - 50) : b.now - a.now)).slice(0, 4).sort((a, b) => b.now - a.now);
      return { key, label, red: key === "releg", place, rows, empty: key === "releg" ? "Nobody in real danger." : key === "title" ? "Nobody is close." : "No close calls right now." };
    });
    return raceCard({ name: data.name, slug: data.slug, date: utcDate(data.generated_at, { day: "numeric", month: "long" }),
      runs: `${data.n_sim.toLocaleString("en-US")} simulated ${ucl ? "tournaments" : "seasons"}`,
      since: raceState.base ? `Monday ${utcDate(raceState.base.monday)}` : null, races });
  });
  drawRace();
}

function changesSince(i) {
  const { data, past, key } = raceState;
  const size = (d) => d == null ? -1 : Math.abs(d);
  return data.teams.map((t) => {
    const before = past.get(t.id ?? t.slug)?.[key]?.[i], now = liveOf(t, key);
    return { t, before, now, d: before == null ? null : Math.round(now) - Math.round(before) };
  }).sort((a, b) => size(b.d) - size(a.d) || b.now - a.now);
}

function raceClub(t) {
  const name = clubName(t.id, t.name);
  return slugMap.get(t.id) === t.slug ? `<a href="#clubs/${t.slug}">${name}</a>` : name;
}

function drawComparison() {
  if (!raceState || !$("race-compare").open) return;
  const { key, hist, labels } = raceState;
  const date = $("race-date").value;
  const rows = changesSince(hist.dates.indexOf(date)).map(({ t, before, now, d }) => {
    const change = d == null ? "–" : d === 0 ? "0" : moveBadge(d, {
      good: (d > 0) !== (key === "releg"), label: `${signed(d, 0)} percentage points`,
    });
    return `<tr><td class="club l">${raceClub(t)}</td><td>${before == null ? "–" : pct(before)}</td><td class="b">${pct(now)}</td><td>${change}</td></tr>`;
  });
  $("race-changes").setAttribute("aria-label", `${labels.get(key)} chances since ${date}, largest changes first`);
  $("race-changes").innerHTML = `<thead><tr><th class="club l">Club</th><th>${utcDate(date)}</th><th>Now</th><th>Change</th></tr></thead><tbody>${rows.join("")}</tbody>`;
}

function drawRace() {
  if (!raceState || $("race-frame").hidden || $("view-tables").hidden) return;
  const { data, hist, base, key, labels } = raceState;
  const label = labels.get(key);
  $("race-compare").querySelector("summary").textContent = `Compare all clubs · ${label}`;
  const mvEl = $("race-moves"), byId = new Map(data.teams.map((t) => [t.id ?? t.slug, t]));
  let moved = false;
  if (base) {
    const movers = changesSince(base.i).filter(({ d }) => Math.abs(d) >= MOVE).slice(0, 5);
    moved = movers.length > 0;
    const items = movers.map(({ t, before, now, d }) =>
      `<li>${raceClub(t)}<small>${pct(before)} → ${pct(now)}</small>${moveBadge(d, { good: (d > 0) !== (key === "releg") })}</li>`).join("");
    mvEl.innerHTML = `<section><h3>Movers since ${utcDate(base.monday, { weekday: "short", day: "numeric", month: "short" })}</h3><ol>${items}</ol></section>`;
  }
  mvEl.hidden = !moved;

  const rows = hist.teams.map((t) => {
    const vals = t[key] || [], live = byId.get(t.id);
    return { id: t.id, label: t.name, values: vals, now: live ? liveOf(live, key) : 0, peak: Math.max(0, ...vals.filter((v) => v != null)), ok: live && vals.some((v) => v != null) };
  }).filter((r) => r.ok && (WIDE.has(key) ? Math.max(r.peak, r.now) >= 3 : r.now >= 3 && r.now <= 97)).sort((a, b) => b.now - a.now).slice(0, 6);
  if (!rows.length) { $("race-chart").innerHTML = '<p class="note">Nobody has been in this race yet.</p>'; return; }
  const W = Math.round(Math.max(300, $("race-chart").clientWidth || 760)), phone = W < 480;
  $("race-chart").innerHTML = timeSeriesChart({
    dates: hist.dates, series: rows, W, H: Math.round(Math.min(340, Math.max(230, W * 0.45))),
    ...percentAxis(Math.max(...rows.map((r) => r.peak))), since: moved ? base.monday : "",
    ends: !phone, legend: phone, crest: true, formatEnd: pct,
    aria: `${label} chances since ${utcDate(hist.dates[0])}: ${rows.map((r) => `${r.label} ${pct(r.now)}`).join(", ")}. The table above lists the current values.`,
  });
}

$("race-compare").addEventListener("toggle", drawComparison);
$("race-date").addEventListener("change", drawComparison);
$("race-chips").addEventListener("click", (e) => {
  const button = e.target.closest("button[data-metric]");
  if (!button || !raceState) return;
  raceChoice[raceState.data.kind] = raceState.key = button.dataset.metric;
  for (const chip of $("race-chips").children) chip.setAttribute("aria-pressed", String(chip === button));
  drawRace();
  drawComparison();
});
watchChart(drawRace, () => { if (raceState && !$("view-tables").hidden) drawRace(); });
