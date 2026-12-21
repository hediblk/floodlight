import {
  $, esc, ordinal, num, pct, bulb, getJSON, setStatus, clubName, clubCrest, loadForm, formDots, formPoints,
  askData, askTag, dayKey, parseDay, shortDate, verdict, expandable, baseWeek, dayMs, utcDate, moveBadge, chips, signed,
} from "./core.js";
import { opponentChart, timeSeriesChart, watchChart } from "./charts.js";
import { matchRow, matchPanel, stakeNow } from "./matches.js";
import { pointsByClub } from "./scorecard.js";
import { cardChips, offerCard, raceCard } from "./cards.js";

const STAGES = [["playoffs", "Play-offs"], ["round16", "Round of 16"], ["quarterfinal", "Quarter-finals"], ["semifinal", "Semi-finals"], ["final", "Final"]];
const KNOCKOUTS = [["PLAYOFFS", "Knockout play-offs", "PO"], ["LAST_16", "Round of 16", "R16"], ["QUARTER_FINALS", "Quarter-finals", "QF"], ["SEMI_FINALS", "Semi-finals", "SF"], ["FINAL", "Final", "F"]];
const B_SHORT = { "Atlético Madrid": "Atlético", "Atletico Madrid": "Atletico", "Bayern München": "Bayern", "Bayern Munchen": "Bayern", "Man United": "Man Utd", "Sporting CP": "Sporting", "Club Brugge": "Brugge", "Slovan Bratislava": "Slovan", "Real Sociedad": "Sociedad", "Eintracht Frankfurt": "Frankfurt", "Newcastle United": "Newcastle", "Nottingham Forest": "Forest", "Crystal Palace": "Palace", "Borussia Dortmund": "Dortmund" };
const UCL_METRICS = [["top8", "Top 8"], ["top24", "Top 24"], ["last16", "Last 16"], ["qf", "Quarter-finals"], ["sf", "Semi-finals"], ["final", "Final"], ["title", "Winner"]];
const RACE_STAGES = { last16: "round16", qf: "quarterfinal", sf: "semifinal", final: "final" };
const WIDE = new Set(["title", "final", "sf"]);
const MOVE = 3;

let slugMap = new Map(), current = null, sort = null;
let rounds = [], rTeams = [], rMode = "round", rChosen = null, rTeam = null;
const raceChoice = {};
let raceToken = 0, raceState = null;

const sortValue = (t, key) => (key === "form" ? formPoints(t.id) : key === "projected" ? t.xpts : t[key]);
const nowOf = (t, key) => Math.round(RACE_STAGES[key] ? t.stages[RACE_STAGES[key]] : stakeNow(t, key));

export async function showTables(slug) {
  current = slug;
  let data, matches, clubs;
  try {
    [data, matches, clubs] = await Promise.all([
      getJSON(`${slug}.json`),
      getJSON(`matches/${slug}.json`).catch(() => null),
      getJSON("clubs.json").then(c => c.clubs, () => []),
      loadForm().catch(() => {}),
    ]);
  } catch (err) {
    if (current !== slug || $("view-tables").hidden) return;
    $("hero-in").innerHTML = `<div class="who"><h1>No signal</h1><p class="caption">This forecast could not be loaded (${esc(err.message)}).</p></div>`;
    $("status-text").textContent = "Offline";
    return;
  }
  if (current === slug && !$("view-tables").hidden) render(data, matches, clubs);
}

function render(data, matches, clubs) {
  slugMap = new Map(clubs.map(t => [t.id, t.slug]));
  const ucl = data.kind === "ucl";
  document.title = `${data.name} forecast ${data.season} · Floodlight`;
  setStatus(data.generated_at, data.data_cutoff);
  const [fav] = [...data.teams].sort((a, b) => b.title - a.title);
  $("hero-legend").textContent = `${data.name} · ${data.season} · ${ucl ? "Trophy" : "Title"}`;
  $("hero-in").innerHTML = `<div class="who"><h1>${clubName(fav.id, fav.name, "hero")}</h1>
    <p class="caption">${ucl ? `Reaches the final in <b>${pct(fav.stages.final)}</b>` : `Projected <b>${Math.round(fav.xpts)}</b> pts (${fav.p10}–${fav.p90})`}</p></div>
    <div class="numeral on" role="img" aria-label="${esc(`${fav.name}: ${pct(fav.title)} chance of ${ucl ? "winning it" : "the title"}`)}">${Math.round(fav.title)}<sup>%</sup></div>`;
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
  const ucl = data.kind === "ucl", modelPoints = pointsByClub(matches?.matches || [], ucl);
  const n = data.teams.length, size = ucl ? 9 : 13, gaps = ucl ? new Set([9, 25]) : new Set();
  const top = Math.min(50, Math.max(...data.teams.flatMap((t) => t.probs)));
  const lo = Math.min(...data.teams.map((t) => Math.min(t.points, t.p10))), hi = Math.max(...data.teams.map((t) => t.p90));
  const x = (v) => (((v - lo) / Math.max(1, hi - lo)) * 100).toFixed(1);
  const good = data.zones[0], bad = data.zones.at(-1);
  const cols = ucl ? [["r16", "Top 8 %", "lit"], ["playoff", "Play-off %", ""], ["out", "Out %", "warn"]]
    : [["title", "Title %", "lit"], ["ucl", `Top ${good.to} %`, "b"], ["europe", "Europe %", ""], ["releg", "Down %", "warn"]];
  const head = Array.from({ length: n }, (_, i) => {
    const pos = i + 1;
    return `<span class="${pos <= good.to ? "z-good" : pos >= bad.from ? "z-bad" : ""}${gaps.has(pos) ? " gap" : ""}">${!ucl || [1, 8, 9, 24, 25, 36].includes(pos) ? pos : ""}</span>`;
  }).join("");
  const cuts = ucl ? { 8: ["▲ Round of 16 · ▼ Play-offs", ""], 24: ["▼ Eliminated", "bad"] }
    : { [good.to]: ["▲ Champions League", ""], [bad.from - 1]: ["▼ Relegation", "bad"] };
  const span = 9 + cols.length, by = sort?.slug === data.slug ? sort.key : null;
  const order = data.teams.map((_, i) => i);
  if (by) order.sort((a, b) => sortValue(data.teams[b], by) - sortValue(data.teams[a], by) || a - b);
  const rows = order.map((i) => {
    const t = data.teams[i], rank = i + 1, model = modelPoints.get(t.id);
    const md = model?.n ? model.delta : null;
    const ml = model?.n ? `${model.n} finished games with a forecast; ${model.published} published before kickoff` : "No finished games with a forecast";
    const bulbs = t.probs.map((p, j) => `<i class="${gaps.has(j + 1) ? "gap" : ""}" style="background:${bulb(p, top, 1)}" data-tip="${esc(`${clubName(t.id, t.name, "inline")} ${ordinal(j + 1)}: <b>${p.toFixed(2)}%</b>`)}"></i>`).join("");
    const tip = `${clubName(t.id, t.name, "inline")}<br>Projected <b>${t.xpts.toFixed(1)}</b> pts · 80% range <b>${t.p10}–${t.p90}</b><br>Now <b>${t.points}</b> after ${t.played}`;
    const cells = cols.map(([k, , tone]) => `<td class="${t[k] <= 0 ? "off" : tone === "warn" ? (t[k] >= 10 ? "warn" : "") : tone === "lit" ? (t[k] >= 1 ? "lit" : "") : tone}">${num(t[k])}</td>`).join("");
    const cut = !by && cuts[rank] && rank < n ? `<tr class="cut ${cuts[rank][1]}"><td colspan="${span}"><span>${cuts[rank][0]}</span></td></tr>` : "";
    const subject = ucl ? askData({ kind: "cl_club", club_id: t.id, label: t.name, detail: "Champions League", href: "#champions-league",
      suggestions: [`What are ${t.name}'s title chances built on?`, "How likely are they to reach the last 16?", "What changed since last week?"] }) : "";
    return `<tr class="row" data-i="${i}" aria-expanded="false" tabindex="0" ${subject}>
      <td class="rk l">${String(rank).padStart(2, "0")}</td><td class="club l" title="${esc(t.full)}">${clubName(t.id, t.name)}</td>
      <td class="l">${formDots(t.id)}</td><td>${t.played}</td><td class="b">${t.points}</td>
      <td class="vsm" title="${ml}" aria-label="${ml}${md == null ? "" : `; ${md >= 0 ? "plus" : "minus"} ${Math.abs(md).toFixed(1)} points versus the model`}">${md == null ? "–" : signed(md, 1, true)}</td>
      <td class="${t.gd >= 0 ? "gd-pos" : "gd-neg"}">${t.gd > 0 ? "+" : ""}${t.gd}</td>
      <td data-tip="${esc(tip)}"><span class="rg"><span class="band" style="left:${x(t.p10)}%;width:${x(t.p90) - x(t.p10)}%"></span><span class="now" style="left:${x(t.points)}%"></span><span class="proj" style="left:${x(t.xpts)}%"></span></span>&nbsp; <b class="b">${Math.round(t.xpts)}</b></td>
      <td class="l"><span class="bulbs" style="--b:${size}px">${bulbs}</span></td>${cells}</tr>${cut}`;
  }).join("");
  const th = (k, l, cls = "") => `<th class="sortable ${cls}${by === k ? " sorted" : ""}" data-sort="${k}" tabindex="0" aria-sort="${by === k ? "descending" : "none"}" title="Sort by ${esc(l)}">${l}</th>`;
  const table = $("table");
  table.innerHTML = `<thead><tr><th class="rk l">#</th><th class="club l">Club</th>${th("form", "Form", "l")}<th>P</th>${th("points", "Pts")}<th class="vsm">vs model</th>${th("gd", "GD")}${th("projected", "Projected pts")}<th class="l"><span class="bulb-head" style="--b:${size}px">${head}</span></th>${cols.map(([k, l]) => th(k, l)).join("")}</tr></thead><tbody>${rows}</tbody>`;
  const resort = (h) => { sort = by === h.dataset.sort ? null : { key: h.dataset.sort, slug: data.slug }; renderTable(data, matches); };
  const toggle = (tr) => {
    const open = tr.getAttribute("aria-expanded") === "true";
    if (tr.nextElementSibling?.classList.contains("detail")) tr.nextElementSibling.remove();
    tr.setAttribute("aria-expanded", String(!open));
    if (open) return;
    const t = data.teams[+tr.dataset.i], row = document.createElement("tr");
    row.className = "detail";
    const profile = t.slug && slugMap.get(t.id) ? `<a class="more" href="#clubs/${t.slug}">${clubName(t.id, t.name, "inline")} club profile →</a>` : "";
    row.innerHTML = `<td colspan="${span}">${spreadPanel(t, bad.from, profile)}</td>`;
    tr.after(row);
  };
  table.onclick = (e) => { if (e.target.closest("a")) return; const h = e.target.closest("th.sortable"); if (h) return resort(h); const tr = e.target.closest("tr.row"); if (tr) toggle(tr); };
  table.onkeydown = (e) => { if (!["Enter", " "].includes(e.key)) return; const h = e.target.closest("th.sortable"), tr = e.target.closest("tr.row"); if (h) { e.preventDefault(); resort(h); } else if (tr && e.target === tr) { e.preventDefault(); toggle(tr); } };
  $("table-legend").textContent = ucl ? "League phase · projected" : "Projected table";
  $("table-key").innerHTML = `<span><i class="k-range"></i>80% range</span><span><i class="k-proj"></i>Projected</span><span><i class="k-now"></i>Now</span><span><span class="k-bulbs">${[1, 5, 20, 50].map((p) => `<i style="background:${bulb(p, top)}"></i>`).join("")}</span>Chance of each place</span><span>Tap a club for more</span>`;
  const notes = (data.fixture_notes || []).map((f) => ` ${f.home} v ${f.away}${f.kickoff ? ` (${utcDate(f.kickoff)})` : ""} was reported ${f.reported_status.toLowerCase()} and ${f.used_status === "FINISHED" ? `is counted as ${f.score} (${f.reason.replace(/^override: /, "")})` : "is simulated as if it will be replayed"}.`).join("");
  $("table-note").textContent = (ucl ? "1–8 go to the round of 16, 9–24 to the play-offs, 25–36 are out."
    : `Europe = places ${data.zones[1].from}–${data.zones[1].to}; cup winners can change the real spots.${n === 18 ? ` Down includes ${ordinal(bad.from)} (relegation play-off).` : ""}${notes}`)
    + " vs model = points won minus points the model expected.";
}

export function spreadPanel(t, dropFrom, extra = "") {
  const max = Math.max(...t.probs), mode = t.probs.indexOf(max) + 1, many = t.probs.length > 20;
  const bars = t.probs.map((p, j) => {
    const pos = j + 1;
    return `<div class="col" data-tip="${esc(`${clubName(t.id, t.name, "inline")} ${ordinal(pos)}: <b>${p.toFixed(2)}%</b>`)}">${pos === mode ? `<span class="v">${Math.round(p)}</span>` : ""}
      <div class="bar" style="height:${((p / max) * 100).toFixed(1)}%${pos >= dropFrom ? ";--c:var(--red)" : ""}"></div>
      <span class="x">${!many || [1, 8, 9, 24, 25, 36].includes(pos) ? pos : ""}</span></div>`;
  }).join("");
  return `<div class="det"><dl><dt>Projected</dt><dd>${t.xpts.toFixed(1)} pts</dd><dt>80% range</dt><dd>${t.p10}–${t.p90} pts</dd><dt>Most likely</dt><dd>${ordinal(mode)} (${pct(max)})</dd><dt>Average finish</dt><dd>${t.xpos.toFixed(1)}</dd></dl>
    <div class="segs${many ? " many" : ""}" role="img" aria-label="${esc(`${t.name}: chance of each finishing place`)}">${bars}</div>${extra}</div>`;
}

export function renderKnockouts(data, table = $("ko-table"), limit = 16) {
  const cols = [["r16", "Top 8"], ["round16", "Last 16"], ["quarterfinal", "Quarters"], ["semifinal", "Semis"], ["final", "Final"], ["title", "Win"]];
  const teams = [...data.teams].sort((a, b) => b.title - a.title || b.stages.final - a.stages.final ||
    b.stages.semifinal - a.stages.semifinal || b.stages.quarterfinal - a.stages.quarterfinal ||
    b.stages.round16 - a.stages.round16 || b.r16 - a.r16).slice(0, limit);
  const cell = (p, k) => p <= 0 ? '<td class="p off">–</td>' : k === "title" ? `<td class="p lit">${num(p)}</td>`
    : `<td class="p" style="color:color-mix(in srgb, var(--amber-t) ${Math.round(Math.min(1, Math.pow(p / 100, 0.7)) * 100)}%, var(--dim))">${num(p)}</td>`;
  table.innerHTML = `<thead><tr><th class="rk l">#</th><th class="club l">Club</th>${cols.map(([, l]) => `<th>${l} %</th>`).join("")}</tr></thead>
    <tbody>${teams.map((t, i) => `<tr><td class="rk l">${String(i + 1).padStart(2, "0")}</td><td class="club l">${clubName(t.id, t.name)}</td>${cols.map(([k]) => cell(k in t.stages ? t.stages[k] : t[k], k)).join("")}</tr>`).join("")}</tbody>`;
}

export function renderBracket(data, el = $("bracket")) {
  const b = data.bracket, byName = new Map(data.teams.map((t) => [t.name, t.id]));
  const champion = data.teams.find((t) => t.name === b.champion), seeds = new Map((b.seeds || []).map((nm, i) => [nm, i + 1]));
  const key = (nm, id) => String(id ?? byName.get(nm) ?? nm), at = (r, s) => `style="grid-row:${r + 1} / span ${s}"`;
  const tieHtml = (tie, stage, pos) => {
    const side = (nm, id) => `<div class="tm ${nm === tie.winner ? "win" : ""}" data-t="${esc(key(nm, id))}"><span class="nm">${clubName(id ?? byName.get(nm), B_SHORT[nm] || nm, "inline")}</span><em>${nm === tie.winner ? `${Math.round(tie.advance)}%` : ""}</em></div>`;
    const placed = (nm) => (stage === "playoffs" && seeds.get(nm) ? ` (${ordinal(seeds.get(nm))})` : "");
    const result = tie.observed ? "won this tie" : `win <b>${tie.advance.toFixed(1)}%</b> of simulations of this tie`;
    const tip = `${esc(tie.team1)}${placed(tie.team1)} v ${esc(tie.team2)}${placed(tie.team2)}<br>${clubName(tie.winner_id ?? byName.get(tie.winner), tie.winner, "inline")} ${result}`;
    const t1 = tie.team1_id ?? byName.get(tie.team1), t2 = tie.team2_id ?? byName.get(tie.team2);
    const subject = data.kind === "ucl" && t1 && t2 ? askData({ kind: "cl_tie", stage, team1_id: t1, team2_id: t2, crest: t1, label: `${tie.team1} v ${tie.team2}`, detail: STAGES.find(([k]) => k === stage)[1], href: "#champions-league",
      suggestions: [`Why are ${tie.winner} favourites here?`, "How close is this tie?", "How was this pairing chosen?"] }) : "";
    return `<div class="tie" data-w="${esc(key(tie.winner, tie.winner_id))}" ${pos} data-tip="${esc(tip)}" ${subject}>${side(tie.team1, tie.team1_id)}${side(tie.team2, tie.team2_id)}</div>`;
  };
  const directHtml = (nm, id, pos) => `<div class="tie direct" data-w="${esc(key(nm, id))}" ${pos} data-tip="${esc(`${clubName(id ?? byName.get(nm), nm, "inline")} ${seeds.get(nm) ? `finish <b>${ordinal(seeds.get(nm))}</b> and` : "finish in the top eight and"} skip the play-offs`)}">
    <div class="tm win" data-t="${esc(key(nm, id))}"><span class="nm">${clubName(id ?? byName.get(nm), B_SHORT[nm] || nm, "inline")}</span></div></div>`;
  const playoffs = b.stages.playoffs || [], half = (list, s) => (s === "l" ? list.slice(0, Math.ceil(list.length / 2)) : list.slice(Math.ceil(list.length / 2)));
  const col = (stage, label, s, depth) => {
    const r16 = half(b.stages.round16 || [], s);
    const items = stage === "playoffs" && r16.length
      ? r16.flatMap((tie, i) => [[tie.team1, tie.team1_id], [tie.team2, tie.team2_id]].map(([nm, id], k) => {
          const feeder = playoffs.find((p) => p.winner === nm), pos = at((2 * i + k) * 2, 2);
          return feeder ? tieHtml(feeder, stage, pos) : directHtml(nm, id, pos);
        }))
      : (() => { const list = half(b.stages[stage] || [], s), sp = 16 / Math.max(1, list.length); return list.map((tie, i) => tieHtml(tie, stage, at(i * sp, sp))); })();
    return `<div class="b-col ${s}" data-side="${s}" data-depth="${depth}"><h3>${label}<small>${stage === "playoffs" ? "9th–24th play off" : "&nbsp;"}</small></h3><div class="b-ties">${items.join("")}</div></div>`;
  };
  const koRounds = STAGES.filter(([s]) => s !== "final"), final = (b.stages.final || [])[0];
  const caption = final?.observed ? "Winner" : champion ? `${pct(champion.title)} to win it` : "";
  const champ = `<div class="champ" data-t="${esc(key(b.champion, b.champion_id ?? champion?.id))}"><div class="who-won">${clubName(b.champion_id ?? champion?.id, b.champion, "card")}</div><div class="sub">${caption}</div></div>`;
  el.innerHTML = `<svg class="b-lines" aria-hidden="true"></svg>${koRounds.map(([s, l], d) => col(s, l, "l", d)).join("")}<div class="b-col c" data-side="c" data-depth="${koRounds.length}"><h3>Final<small>&nbsp;</small></h3><div class="b-ties">${champ}${final ? tieHtml(final, "final", 'style="grid-row:8 / span 2"') : ""}</div></div>${koRounds.map(([s, l], d) => col(s, l, "r", d)).reverse().join("")}`;
  const frame = el.closest("fieldset");
  frame.querySelector("legend").textContent = final?.observed ? "Knockout bracket" : "Projected bracket";
  frame.querySelector(".note").textContent = (final?.observed ? "Completed bracket." :
    "One possible path. Favourites win the remaining ties. Pairings are illustrative until the draw.") +
    " Dashed cards show the top eight. Hover over a club to trace its run.";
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
      const a = from.querySelector(`.tm[data-t="${CSS.escape(slot.dataset.t)}"]`).getBoundingClientRect();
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
    const file = await getJSON("matches/champions-league.json");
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
  const list = rMode === "round" ? rounds.map((r) => [r.key, r.label + (r.key === nextKey ? " · next" : "")]) : rTeams.map((t) => [t.id, t.name]);
  const val = rMode === "round" ? rChosen : rTeam, idx = list.findIndex(([k]) => k === val), noun = rMode === "round" ? "round" : "team";
  $("round-nav").innerHTML = `<div class="seg" role="group" aria-label="Show fixtures">${chips([["round", "By round"], ["team", "By team"]], rMode, "mode")}</div>
    <div class="rnav"><button type="button" class="nav-step" data-step="-1" aria-label="Previous ${noun}"${idx > 0 ? "" : " disabled"}>‹</button>
    <span class="picker">${rMode === "team" ? clubCrest(rTeam) : ""}<select id="round-pick" aria-label="Choose a ${noun}">${list.map(([k, l]) => `<option value="${k}"${k === val ? " selected" : ""}>${esc(l)}</option>`).join("")}</select></span>
    <button type="button" class="nav-step" data-step="1" aria-label="Next ${noun}"${idx < list.length - 1 ? "" : " disabled"}>›</button></div>`;
  const sel = $("round-pick"), probe = document.createElement("span");
  probe.className = "probe"; probe.textContent = sel.options[sel.selectedIndex].text; sel.after(probe);
  sel.style.width = `${probe.offsetWidth + 44}px`; probe.remove();
  const rec = (ms) => { const c = ms.map(verdict).filter(Boolean); return c.length ? ` · ${c.length} played · model called <b>${c.filter((v) => v.hit).length} of ${c.length}</b>` : ""; };
  if (rMode === "round") {
    const r = rounds.find((x) => x.key === rChosen), days = new Map();
    for (const m of r.matches) (days.get(dayKey(new Date(m.kickoff))) || days.set(dayKey(new Date(m.kickoff)), []).get(dayKey(new Date(m.kickoff)))).push(m);
    const [a, b] = [new Date(r.matches[0].kickoff), new Date(r.matches.at(-1).kickoff)];
    const span = dayKey(a) === dayKey(b) ? shortDate(a) : a.getMonth() === b.getMonth() ? `${a.getDate()}–${shortDate(b)}` : `${shortDate(a)} – ${shortDate(b)}`;
    const dayLbl = (k) => {
      const near = { [-1]: "Yesterday", 0: "Today", 1: "Tomorrow" }[Math.round((parseDay(k) - parseDay(dayKey(new Date()))) / 864e5)];
      const dt = parseDay(k).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
      return near ? `${near} · ${dt}` : dt;
    };
    $("rounds").innerHTML = `<p class="rsum">${r.matches.length} matches · ${esc(span)}${rec(r.matches)}</p>`
      + [...days].map(([k, ls]) => `<h3 class="dgroup">${esc(dayLbl(k))}</h3><div class="mlist">${ls.map((m) => matchRow(m, "champions-league")).join("")}</div>`).join("")
      + (rounds.at(-1).order < 100 ? '<p class="note">Knockout rounds join the list once they are drawn.</p>' : "");
  } else {
    const games = rounds.flatMap((r) => r.matches.filter((m) => m.home_id === rTeam || m.away_id === rTeam).map((m) => [r, m]));
    const prof = slugMap.has(rTeam) ? ` · <a href="#clubs/${slugMap.get(rTeam)}">club profile →</a>` : "";
    $("rounds").innerHTML = `<p class="rsum">${games.length} matches${rec(games.map(([, m]) => m))}${prof}</p>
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
    return { id: t.id, name: t.name, points: t.points, played: t.played, rating };
  });
  const frame = $("opponent-frame");
  frame.hidden = opponents.length < 2 || opponents.some(t => t.rating == null);
  if (frame.hidden) return;
  $("opponent-note").textContent = `${data.kind === "ucl" ? "League phase only. " : ""}Each game counts once, using current Floodlight ratings (0–100). Dashed lines show the averages across clubs.`;
  if (data.kind === "ucl") $("bracket-frame").after(frame);
  else $("race-frame").before(frame);
  drawOpponents();
}

function drawOpponents() {
  const chart = $("opponent-chart"), w = chart.clientWidth;
  if (!w || $("opponent-frame").hidden) return;
  chart.innerHTML = opponentChart(opponents, w);
  selectOpponent(chart.querySelector("button"));
}

function selectOpponent(button) {
  $("opponent-chart").querySelector(".on")?.classList.remove("on");
  button.classList.add("on");
  $("opponent-detail").textContent = button.getAttribute("aria-label");
}

for (const event of ["focusin", "click", "pointerover"]) {
  $("opponent-chart").addEventListener(event, e => {
    const button = e.target.closest("button");
    if (button) selectOpponent(button);
  });
}
watchChart(drawOpponents);

/* ---------- Title race chart & movers ---------- */
async function showRace(data) {
  const mine = ++raceToken, frame = $("race-frame"), season = data.season.split("/")[0];
  let hist, weeks;
  try { [hist, weeks] = await Promise.all([getJSON(`history/${season}/${data.slug}.json`), getJSON(`history/${season}/clubs.json`).catch(() => null)]); }
  catch { if (mine === raceToken) { frame.hidden = true; raceState = null; } return; }
  if (mine !== raceToken) return;
  if (!hist.dates || hist.dates.length < 2) { frame.hidden = true; raceState = null; return; }
  const monday = baseWeek(weeks, data.generated_at)?.date;
  const bi = monday ? hist.dates.findLastIndex((d) => d < monday) : -1;
  raceState = { data, hist, base: bi < 0 ? null : { monday, i: bi } };
  frame.hidden = false;
  $("race-card").innerHTML = cardChips("race", "race");
  offerCard("race", () => {
    const ucl = data.kind === "ucl", top = ucl ? 0 : data.zones.find((z) => z.key === "ucl")?.to ?? 4;
    const kinds = ucl ? [["title", "Winner"], ["top8", "Top 8"], ["top24", "Top 24"]] : [["title", "Title"], ["ucl", `Top ${top}`], ["releg", "Relegation"]];
    const past = new Map(hist.teams.map((h) => [h.id, h]));
    const races = kinds.map(([key, label]) => {
      const place = key !== "title" && key !== "releg";
      const rows = data.teams.map((t) => {
        const was = raceState.base ? past.get(t.id)?.[key]?.[raceState.base.i] : null;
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

function drawRace() {
  if (!raceState || $("race-frame").hidden || $("view-tables").hidden) return;
  const { data, hist, base } = raceState;
  const metrics = (data.kind === "ucl" ? UCL_METRICS : [["title", "Title"], ["ucl", `Top ${data.zones.find((z) => z.key === "ucl")?.to ?? 4}`], ["releg", "Relegation"]]).filter(([k]) => hist.metrics.includes(k));
  if (!metrics.length) { $("race-frame").hidden = true; return; }
  const key = metrics.some(([k]) => k === raceChoice[data.kind]) ? raceChoice[data.kind] : "title";
  const label = metrics.find(([k]) => k === key)[1];
  $("race-chips").innerHTML = chips(metrics, key, "metric");

  const mvEl = $("race-moves");
  mvEl.hidden = !base;
  if (base) {
    const since = `Monday ${utcDate(base.monday)}`, byId = new Map(data.teams.map((t) => [t.id ?? t.slug, t]));
    const movers = hist.teams.flatMap((h) => {
      const t = byId.get(h.id), was = h[key]?.[base.i];
      if (!t || was == null) return [];
      const before = Math.round(was), now = nowOf(t, key);
      return Math.abs(now - before) >= MOVE ? [{ t, before, now, d: now - before }] : [];
    }).sort((a, b) => Math.abs(b.d) - Math.abs(a.d) || b.now - a.now).slice(0, 5);
    const scale = Math.max(10, ...movers.map((r) => Math.abs(r.d)));
    const items = movers.map(({ t, before, now, d }) => {
      const good = (d > 0) !== (key === "releg");
      return `<li>${t.slug ? `<a href="#clubs/${t.slug}">${clubName(t.id, t.name)}</a>` : clubName(t.id, t.name)}<small>${pct(before)} → ${pct(now)}</small>
        <span class="dv ${d > 0 ? "gain" : "loss"} ${good ? "good" : "bad"}" style="--w:${(Math.abs(d) / scale) * 50}%" aria-hidden="true"><i></i></span>
        ${moveBadge(d, { good, plus: true, label: `${d > 0 ? "up" : "down"} ${Math.abs(d)} points since ${since}` })}</li>`;
    }).join("") || `<li class="empty">No change of ${MOVE} points or more since ${since}.</li>`;
    mvEl.innerHTML = `<section><h3>Movers since ${since}</h3><ol>${items}</ol></section>`;
  }

  const rows = hist.teams.map((t) => {
    const vals = t[key] || [], now = vals.findLast((v) => v != null);
    return { id: t.id, label: t.name, values: vals, now: now ?? 0, peak: Math.max(0, ...vals.filter((v) => v != null)), ok: now != null };
  }).filter((r) => r.ok && (WIDE.has(key) ? Math.max(r.peak, r.now) >= 3 : r.now >= 3 && r.now <= 97)).sort((a, b) => b.now - a.now).slice(0, 6);
  const first = utcDate(hist.dates[0]), baseMs = base ? dayMs(base.monday) : NaN;
  const baseOn = baseMs > dayMs(hist.dates[0]) && baseMs <= dayMs(hist.dates.at(-1));
  $("race-note").textContent = `Daily since ${first}.${baseOn ? ` Dotted line: Monday ${utcDate(base.monday)}.` : ""}`;
  if (!rows.length) { $("race-chart").innerHTML = '<p class="note">Nobody has been in this race yet.</p>'; return; }
  const W = Math.round(Math.max(300, $("race-chart").clientWidth || 760)), phone = W < 480;
  const chart = timeSeriesChart({
    dates: hist.dates, series: rows, W, H: Math.round(Math.min(360, Math.max(240, W * 0.5))),
    pad: { l: 36, r: phone ? 12 : 150, t: 12, b: 26 }, firstLabel: first, baseMs, endLabels: !phone, legend: phone,
    crosshair: true, showCrest: true, tickMarks: true, formatEnd: pct,
    tipRow: (s, v) => `${clubName(s.id, s.label, "inline")} <b>${pct(v)}</b>`,
    aria: `${label} chances since ${first}: ${rows.map((r) => `${r.label} ${pct(r.now)}`).join(", ")}. The table above lists the current values.`,
  });
  $("race-chart").innerHTML = chart.html;
  chart.bind($("race-chart"));
}

$("race-chips").addEventListener("click", (e) => { const b = e.target.closest("button[data-metric]"); if (b && raceState) { raceChoice[raceState.data.kind] = b.dataset.metric; drawRace(); } });
watchChart(drawRace, () => { if (raceState && !$("view-tables").hidden) drawRace(); });
