import { $, esc, getJSON, bulb, dayMs, utcDate, when, pct1 } from "./core.js";
import { SERIES, timeSeriesChart, watchChart } from "./charts.js";
import { TENNIS } from "./features.js";

const root = $("view-tennis");
const tours = ["atp", "wta"];
const title = (reach) => reach.at(-1);
const chance = (p) => p === 1 ? "100%" : esc(pct1(p));
const name = (event, id) => esc(event.players[id]?.name || "To be decided");
const path = (tab, event) => `#tennis/${tab}/${[event.tour, event.season, event.slug].map(encodeURIComponent).join("/")}`;
const frame = (label, content, cls = "") => `<fieldset class="frame ${cls}"><legend>${label}</legend>${content}</fieldset>`;
const note = (text) => `<p class="note">${text}</p>`;
const CREDIT = 'Results and draws: ESPN. Surfaces and formats: <a href="http://www.tennis-data.co.uk/">tennis-data.co.uk</a>. Ratings use <a href="https://github.com/JeffSackmann">Jeff Sackmann</a>\'s tennis data and are shared under <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</a>.';
const EVENT_FILE = /^events\/\d{4}\/(atp|wta)-[\w-]+\.json$/;
const RESULTS = ["completed", "retired", "walkover", "defaulted"];
const SURFACES = [["hard", "Hard"], ["clay", "Clay"], ["grass", "Grass"]];
const playerPath = (id) => `#tennis/players/${id.split(":").map(encodeURIComponent).join("/")}`;
const linked = (id, label) => `<a href="${playerPath(id)}">${label}</a>`;
const fullDay = (iso) => utcDate(iso, { day: "numeric", month: "short", year: "numeric" });
const unpublished = (file) => TENNIS === "live" && (file.mode !== "published" || file.sample);

function defaultEvent(events) {
  const current = events.find((e) => e.status === "current");
  if (current) return current;
  const byDate = [...events].sort((a, b) => (a.start || "").localeCompare(b.start || ""));
  return byDate.find((e) => e.status === "upcoming") || byDate.at(-1);
}

function selector(index, event, tab, demo) {
  const links = tours.map((tour) => {
    const events = index.tours[tour];
    if (!events.length) return "";
    const target = tour === event.tour ? event : defaultEvent(events);
    return `<a class="chip" href="${path(tab, target)}" aria-current="${tour === event.tour}">${tour.toUpperCase()}</a>`;
  });
  const options = index.tours[event.tour].map((e) =>
    `<option value="${path(tab, e)}" ${event.id === e.id ? "selected" : ""}>${esc(e.name)} · ${esc(e.season)}</option>`);
  const label = demo ? "Historical replay" : index.sample ? "Sample data" : event.source === "replay" ? "Replay" : event.mode === "published" ? "Published" : "Rehearsal";
  return `<div class="tn-controls">
    <nav class="seg" aria-label="Tour">${links.join("")}</nav>
    <label class="chip-select"><select id="tn-event" aria-label="Tournament">${options.join("")}</select></label>
    <span class="tn-stamp">${label} · ${when(event.generated_at)}</span>
  </div>`;
}

function hero(event, rows) {
  const [leader, reach] = rows[0] || [];
  const p = reach && title(reach);
  const heading = leader ? name(event, leader) : esc(event.name);
  const stage = event.matches.some((m) => m.round === "F" && m.winner === leader) ? "Champion" : "Title favourite";
  const dates = event.start ? `${utcDate(event.start)}${event.end ? ` – ${utcDate(event.end)}` : ""} ` : "";
  const details = [event.level?.replaceAll("_", " "), event.surface].filter(Boolean).map(esc);
  const caption = [...details, `<span>${dates}${esc(event.season)}</span>`].join(" · ");
  const pending = event.surface && event.best_of && event.draw_size
    ? "Title odds pending a complete draw." : "Title odds unavailable for this tournament.";
  const message = leader ? `<b>${stage}</b>${caption}` : `${caption}<br>${pending}`;
  return frame(`${event.tour.toUpperCase()} · ${leader ? esc(event.name) : "Tournament"}`,
    `<div class="hero-in">
      <div class="who"><h1>${heading}</h1><p class="caption">${message}</p></div>
      ${leader ? `<div class="numeral on" role="img" aria-label="${chance(p)} title chance">${chance(p).slice(0, -1)}<sup>%</sup></div>` : ""}
    </div>`, "hero tn-hero");
}

function odds(event, rows, demo) {
  const n = rows[0][1].length;
  const seeds = new Map();
  const drawn = new Set();
  for (const slot of event.draw) slot.players.forEach((id, i) => {
    const seed = slot.seeds?.[i] || slot.entries?.[i];
    if (id) drawn.add(id);
    if (seed) seeds.set(id, seed);
  });
  // Players still in qualifying hold a share of the open seats.
  for (const [id] of rows) if (!drawn.has(id)) seeds.set(id, "Q");
  const headings = ["R128", "R64", "R32", "R16", "QF", "SF", "Final", "Title"].slice(-n);
  const players = rows.map(([id, probabilities], i) => {
    const cells = probabilities.map((p, j) =>
      `<td class="${j === n - 1 ? "lit" : "tn-round"}">${chance(p)}<i style="--w:${100 * p}%"></i></td>`);
    return `<tr ${i >= 8 ? "hidden" : ""}>
      <td class="rk">${esc(seeds.get(id) || "–")}</td>
      <td class="l tn-name">${demo ? name(event, id) : linked(id, name(event, id))} <small>${esc(event.players[id]?.country || "")}</small></td>
      ${cells.join("")}</tr>`;
  });
  const expand = rows.length > 8 ? `<button type="button" class="more-btn" aria-controls="tn-board" aria-expanded="false" id="tn-more">All ${rows.length} players</button>` : "";
  return frame("Title odds", `<div class="scroll"><table id="tn-board" class="board" aria-label="Chances of reaching each round and winning the title">
    <thead><tr><th class="rk">Seed</th><th class="l">Player</th>${headings.map((h) => `<th class="${h === "Title" ? "" : "tn-round"}">${h}</th>`).join("")}</tr></thead>
    <tbody>${players.join("")}</tbody></table></div>${expand}`, "tn-odds");
}

let race;
watchChart(() => { if ($("tn-chart")?.clientWidth) race(); });

function raceChart(event, rows) {
  const dates = event.history.map((day) => day.at);
  const series = rows.slice(0, 3).map(([id]) => {
    const values = event.history.map((day) => day.reach[id] ? title(day.reach[id]) * 100 : null);
    return { id, label: event.players[id].name, values, now: values.at(-1) };
  }).filter((s) => s.now != null);
  if (dates.length < 2 || !series.length) return "";
  const top = Math.max(20, Math.ceil(Math.max(...series.flatMap((s) => s.values)) / 20) * 20);
  race = () => {
    const box = $("tn-chart"), W = box.clientWidth;
    const chart = timeSeriesChart({
      dates, series, W, H: W > 400 ? 288 : 210, pad: { t: 12, r: 24, b: 28, l: 40 }, colors: SERIES,
      legend: true, crosshair: true, daily: true, top, ticks: [0, top / 4, top / 2, top * .75, top],
      tipRow: (s, p) => `${esc(s.label)} ${Math.round(p)}%`, formatEnd: (p) => `${Math.round(p)}%`,
      aria: `Daily title chances, ${utcDate(dates[0])} to ${utcDate(dates.at(-1))}`,
    });
    box.innerHTML = chart.html;
    chart.bind(box);
  };
  return frame("Title race", '<div id="tn-chart" class="race-chart" data-series></div>');
}

function pair(event, match) {
  return `<div class="tie">${match.players.map((id, i) => {
    const won = id && id === match.winner;
    const p = match.p?.[i];
    const dot = p == null ? "var(--bulb-off)" : bulb(p, 1);
    const sets = (match.score || []).map((set) => `<span>${esc(set[i])}</span>`).join("");
    return `<div class="tm${won ? " win" : ""}">
      <i class="tn-bulb" style="background:${dot}"></i>
      <span class="nm${id ? "" : " tn-pending"}">${name(event, id)}${won ? '<span class="vh"> (winner)</span>' : ""}</span>
      <span class="tn-sets">${sets}</span>
      <em>${p == null ? "–" : chance(p)}</em></div>`;
  }).join("")}</div>`;
}

function bracket(event) {
  if (!event.draw.length) return null;
  const matches = new Map(event.matches.map((m) => [m.id, m]));
  const order = ["R1", "R2", "R3", "R4", "R5", "QF", "SF", "F"];
  const rounds = [...new Set(event.draw.map((slot) => slot.round))].sort((a, b) => order.indexOf(a) - order.indexOf(b));
  // Count bracket slots, including byes: e.g. 48 entrants use 64 slots.
  const drawSize = 2 ** Math.ceil(Math.log2(event.draw_size || 16));
  const sections = Math.max(1, drawSize / 16);
  const controls = Array.from({ length: sections }, (_, i) => `Section ${i + 1}`);
  if (sections > 1) controls.push(`Last ${sections}`);
  const view = (part) => rounds.map((round, i) => {
    // Eight R1 pairings per section. Once each section has a winner,
    // the remaining rounds form a single, separate closing bracket.
    const size = 8 / 2 ** i;
    const final = i >= 4 && sections > 1;
    if (final !== (part === sections)) return "";
    const slots = event.draw.filter((d) => d.round === round && (final || Math.floor(d.slot / size) === part)).sort((a, b) => a.slot - b.slot);
    if (!slots.length) return "";
    const cells = slots.map((s) => pair(event, matches.get(s.match_id) || s));
    return `<section class="b-col"><h3>${esc(round)}</h3><div class="tn-pairs">${cells.join("")}</div></section>`;
  }).join("") || '<p class="note">Pairings not available yet.</p>';
  const buttons = sections > 1 ? `<div class="chips" id="tn-sections">${controls.map((text, i) =>
    `<button type="button" class="chip" aria-pressed="${!i}" aria-controls="tn-draw">${text}</button>`).join("")}</div>` : "";
  return { html: frame("Main draw", `${buttons}<div id="tn-draw" tabindex="0" role="region" aria-label="Draw by round">${view(0)}</div>`), view };
}

function matchRow(event, m, lead) {
  const round = [m.qualifying && "Qualifying", m.round].filter(Boolean).join(" · ");
  let verdict = "";
  if (m.status === "completed" && m.winner && m.p && m.p[0] !== m.p[1] && !m.retired) {
    const hit = m.players[m.p[0] > m.p[1] ? 0 : 1] === m.winner;
    verdict = `<b class="${hit ? "tn-hit" : "tn-miss"}">${hit ? "Called" : "Missed"}</b>`;
  }
  return `<article class="tn-match">
    <header>${lead}${round ? `<br>${esc(round)}` : ""}</header>
    ${pair(event, m)}<div>${esc(m.retired ? "Retirement" : m.status.replace("_", " "))} ${verdict}</div>
  </article>`;
}

function matches(event, wanted) {
  const days = new Map();
  for (const match of event.matches) {
    const key = match.scheduled?.slice(0, 10) || "tbd";
    if (!days.has(key)) days.set(key, []);
    days.get(key).push(match);
  }
  const dates = [...days.keys()].sort();
  if (!dates.length) return frame("Matches", '<p class="note">No matches scheduled yet.</p>');
  const today = event.generated_at.slice(0, 10);
  const selected = days.has(wanted) ? wanted : dates.find((d) => d >= today && d !== "tbd") || dates.at(-1);
  const strip = dates.map((key) => {
    const label = key === "tbd" ? "TBD" : `<span class="wd">${utcDate(key, { weekday: "short" })}</span><b class="dn">${esc(key.slice(8))}</b><span class="mo">${utcDate(key, { month: "short" })}</span>`;
    return `<a class="day" href="${path("matches", event)}/${encodeURIComponent(key)}" aria-current="${key === selected ? "date" : "false"}">${label}</a>`;
  });
  const fixtures = days.get(selected).sort((a, b) => (a.scheduled || "").localeCompare(b.scheduled || "")).map((m) => {
    const date = m.scheduled ? `${m.scheduled.slice(11, 16)} UTC` : "Time TBD";
    return matchRow(event, m, `<b>${esc(date)}</b> · ${esc(m.court || "Court TBD")}`);
  });
  return `<div class="day-head"><h1>${esc(event.name)}</h1></div>
    <nav class="tn-days" aria-label="Match day in UTC">${strip.join("")}</nav>
    ${frame("Matches · UTC", fixtures.join(""))}`;
}

let sortKey = "overall", showAll = false;

const rated = (p, key) => key === "overall" || p[`n_${key}`] > 0;
const ranking = (players, key) => players.filter((p) => p.rank !== null && rated(p, key))
  .sort((a, b) => b[key] - a[key] || a.rank - b.rank);
const stamp = (index, file) => index.sample ? "Sample data" : file.mode === "published" ? "Published" : "Rehearsal";

const tourNav = (tour) => `<nav class="seg" aria-label="Tour">${tours.map((t) =>
  `<a class="chip" href="#tennis/players/${t}" aria-current="${t === tour}">${t.toUpperCase()}</a>`).join("")}</nav>`;

function playerList(index, board) {
  const [best] = ranking(board.players, "overall");
  const count = ranking(board.players, "overall").length;
  root.innerHTML = `<div class="tn-controls">${tourNav(board.tour)}
      <span class="tn-stamp">${stamp(index, board)} · ${when(board.generated_at)}</span></div>
    ${best ? frame(`${board.tour.toUpperCase()} · Players`, `<div class="hero-in">
      <div class="who"><h1>${linked(best.id, esc(best.name))}</h1><p class="caption">Highest rated of ${count} players${best.country ? ` · ${esc(best.country)}` : ""}</p></div>
      <div class="numeral on" role="img" aria-label="Rating ${Math.round(best.overall)}">${Math.round(best.overall)}</div>
    </div>`, "hero tn-hero tn-rating") : ""}
    ${frame("Ratings", `<div class="scroll"><table class="board rank" id="tn-rank"></table></div>
      <button type="button" class="more-btn" id="tn-all"></button>
      ${note("Floodlight ratings, not the official rankings. Players need 20 rated matches, one of them in the past year.")}`)}
    <p class="note tn-credit">${CREDIT}</p>`;
  const paint = () => {
    const shown = ranking(board.players, sortKey);
    const sortable = ([key, label]) => `<th aria-sort="${sortKey === key ? "descending" : "none"}"><button type="button" data-sort="${key}">${label}${sortKey === key ? " ▾" : ""}</button></th>`;
    $("tn-rank").innerHTML = `<thead><tr><th class="rk l">#</th><th class="l">Player</th>${[["overall", "Overall"], ...SURFACES].map(sortable).join("")}</tr></thead>
      <tbody>${shown.slice(0, showAll ? shown.length : 50).map((p, i) => `<tr><td class="rk l">${i + 1}</td>
        <td class="l tn-name">${linked(p.id, esc(p.name))} <small>${esc(p.country || "")}</small></td>
        ${["overall", "hard", "clay", "grass"].map((key) => `<td>${rated(p, key) ? Math.round(p[key]) : "–"}</td>`).join("")}</tr>`).join("")}</tbody>`;
    $("tn-all").hidden = showAll || shown.length <= 50;
    $("tn-all").textContent = `Show all ${shown.length} players`;
  };
  $("tn-rank").onclick = (e) => {
    const button = e.target.closest("button[data-sort]");
    if (!button) return;
    sortKey = button.dataset.sort;
    paint();
    $("tn-rank").querySelector(`[data-sort="${sortKey}"]`).focus();
  };
  $("tn-all").onclick = () => { showAll = true; paint(); };
  paint();
}

function ratingChart(player) {
  const dates = player.history.map((point) => point.week);
  const values = player.history.map((point) => point.overall);
  const low = Math.min(...values), high = Math.max(...values);
  const step = Math.ceil((high - low + 140) / 200) * 50;
  const bottom = Math.floor(((low + high) / 2 - 2 * step) / 50) * 50;
  const ticks = [0, 1, 2, 3, 4].map((i) => bottom + i * step);
  race = () => {
    const box = $("tn-chart"), W = box.clientWidth;
    const chart = timeSeriesChart({
      dates, series: [{ id: player.id, label: player.name, values }], W, H: W > 400 ? 260 : 200,
      pad: { t: 12, r: 24, b: 28, l: 40 }, colors: SERIES, crosshair: true, daily: true,
      bottom, top: ticks.at(-1), ticks, unit: "", tipRow: (s, v) => `Rating ${Math.round(v)}`,
      aria: `Weekly overall rating, ${fullDay(dates[0])} to ${fullDay(dates.at(-1))}: ${Math.round(values[0])} to ${Math.round(values.at(-1))}`,
    });
    box.innerHTML = chart.html;
    chart.bind(box);
  };
}

function playerPage(board, player, events) {
  const tour = board.tour.toUpperCase();
  const count = ranking(board.players, "overall").length;
  const stale = player.last_match && dayMs(player.last_match) < dayMs(board.generated_at) - 364 * 864e5;
  const place = player.rank !== null ? `<b>#${player.rank} of ${count}</b>`
    : `<b>Not ranked: ${stale ? `last match ${fullDay(player.last_match)}` : `${player.n} rated match${player.n === 1 ? "" : "es"}`}</b>`;
  const tiles = SURFACES.map(([key, label]) => {
    const played = player[`n_${key}`] || 0;
    const position = player.rank !== null && played
      ? `#${ranking(board.players, key).findIndex((p) => p.id === player.id) + 1} · ` : "";
    return `<div class="tile"><h2>${label}</h2><b>${played ? Math.round(player[key]) : "–"}</b>
      <span>${played ? `${position}${played} match${played === 1 ? "" : "es"}` : "No rated matches"}</span></div>`;
  });
  const own = events.flatMap((event) => event.matches.filter((m) => m.players.includes(player.id)).map((m) => ({ event, m })));
  // A match that began late yesterday (UTC) can still be on.
  const yesterday = new Date(dayMs(board.generated_at) - 864e5).toISOString().slice(0, 10);
  const row = ({ event, m }, time) => matchRow(event, m,
    `<b>${m.scheduled ? fullDay(m.scheduled) : "Date TBD"}${time && m.scheduled ? `, ${esc(m.scheduled.slice(11, 16))} UTC` : ""}</b> · ${esc(event.name)}`);
  const startsAt = ({ m }) => m.scheduled || "";
  const next = own.filter(({ event, m }) => !RESULTS.includes(m.status) && m.status !== "cancelled"
    && (m.scheduled || event.end || "").slice(0, 10) >= yesterday).sort((a, b) => startsAt(a).localeCompare(startsAt(b)))[0];
  const results = own.filter(({ m }) => RESULTS.includes(m.status)).sort((a, b) => startsAt(b).localeCompare(startsAt(a))).slice(0, 8);
  const chart = player.history.length >= 2;
  root.innerHTML = `${back(board.tour)}
    ${frame(`${tour} · Player`, `<div class="hero-in">
      <div class="who"><h1>${esc(player.name)}</h1><p class="caption">${place}${[tour, player.country].filter(Boolean).map(esc).join(" · ")}</p></div>
      <div class="numeral on" role="img" aria-label="Rating ${Math.round(player.overall)}">${Math.round(player.overall)}</div>
    </div>`, "hero tn-hero tn-rating")}
    <section class="tiles tn-tiles" aria-label="Surface ratings">${tiles.join("")}</section>
    ${chart ? frame("Overall rating by week", '<div id="tn-chart" class="race-chart"></div>') : ""}
    ${next ? frame("Next match", row(next, true)) : ""}
    ${results.length ? frame("Recent results", results.map((r) => row(r)).join("")) : ""}
    ${next || results.length ? note("Win chances are pre-match. A dash means no forecast.") : frame("Matches", note("No matches on Floodlight yet."))}
    <p class="note tn-credit">${CREDIT}</p>`;
  if (chart) { ratingChart(player); race(); }
}

const back = (tour) => `<p class="crumbs"><a href="#tennis/players/${tour}">← All players</a></p>`;

async function showPlayers(tour, number, hash) {
  tour = tours.includes(tour) ? tour : tours[0];
  const [index, board] = await Promise.all([getJSON("tennis/index.json"), getJSON(`tennis/players-${tour}.json`)]);
  if (location.hash !== hash) return;
  if (index.schema_version !== 1 || board.schema_version !== 1 || board.tour !== tour) throw Error("Mismatched tennis players");
  if (unpublished(index) || unpublished(board) || (TENNIS === "live" && index.source !== "snapshot")) throw Error("Unpublished tennis data");
  // Files saved before players had events also rank retired players.
  if (board.players.some((p) => !p.events)) {
    root.innerHTML = `<div class="tn-controls">${tourNav(tour)}</div>${note("Player ratings appear after the next tennis refresh.")}`;
    return;
  }
  if (!number) {
    document.title = `Players · ${tour.toUpperCase()} · Floodlight`;
    return playerList(index, board);
  }
  const player = board.players.find((p) => p.id === `${tour}:${number}`);
  document.title = `${player?.name || "Player"} · ${tour.toUpperCase()} · Floodlight`;
  if (!player) {
    root.innerHTML = `${back(tour)}<p class="note" role="status">No rating for this player yet.</p>`;
    return;
  }
  const infos = player.events.map((id) => index.tours[tour].find((e) => e.id === id)).filter(Boolean);
  const events = await Promise.all(infos.map(async (info) => {
    if (!EVENT_FILE.test(info.file)) throw Error("Invalid tennis path");
    const event = await getJSON(`tennis/${info.file}`);
    if (event.schema_version !== 1 || event.id !== info.id || event.tour !== tour) throw Error("Mismatched tennis event");
    return event;
  }));
  if (location.hash !== hash) return;
  // A retained rehearsal event must not show as a live forecast.
  playerPage(board, player, events.filter((event) => !unpublished(event) && (TENNIS !== "live" || event.source === "snapshot")));
}

function showModel() {
  document.title = "The model · Tennis · Floodlight";
  const terms = (rows) => `<dl>${rows.map(([term, text]) => `<dt>${term}</dt><dd>${text}</dd>`).join("")}</dl>`;
  const steps = [
    ["Rate the players", "Every player has an Elo rating overall and one for each surface. Beating a stronger player moves it more, and a newcomer's rating moves fastest."],
    ["Price every match", "The overall and surface ratings count equally. Men's best-of-five has its own setting, because a longer match favours the better player."],
    ["Work through the draw", "Each player's chance of reaching every round is calculated from the draw, not simulated."],
  ];
  root.innerHTML = `${frame("The model", `<div class="hero-in">
      <div class="who"><h1>How the tennis forecasts are made</h1><p class="caption">Rate every player from results, adjust for the surface, then work through the draw. In a replay of 2020–25, the favourite won 64% of 38,142 matches.</p></div>
      <div class="numeral" role="img" aria-label="64%">64<sup>%</sup></div>
    </div>`, "hero tn-hero")}
    ${frame("Three steps", `<ol class="steps">${steps.map(([title, text], i) => `<li><h2><span>0${i + 1}</span>${title}</h2><p>${text}</p></li>`).join("")}</ol>`)}
    ${frame("Reading the numbers", terms([
      ["Rating", "Everyone starts at 1500. A player rated 100 points higher, both overall and on the surface, wins about 61% of best-of-three matches and 66% of best-of-five."],
      ["Qualifiers", "Until qualifying ends, the open places in the draw are shared among the players still in it."],
      ["Published", "A forecast counts as published only if the site showed it before the match started."],
    ]), "method")}
    ${frame("How good it is", terms([
      ["Replay", "Settings were fitted on 2012–19 and tested on completed matches from 2020–25. Log loss was 0.627, against 0.632 for overall Elo alone and 0.693 for a coin toss. Lower is better."],
      ["Bookmakers", "They are clearly better. On main-tour matches from 2015 to 2025, the same kind of rating trailed closing prices by about 0.037 log loss for men and 0.031 for women. Floodlight's tennis forecasts never use odds."],
    ]), "method")}
    ${frame("Limits", terms([
      ["Form and fitness", "Injuries, form and fatigue count only once they show in results."],
      ["Lower tours", "Challenger events aren't rated, so players who mostly play them are harder to place."],
      ["Missing details", "Matches at tournaments without a confirmed surface or format get no forecast."],
    ]), "method")}
    <p class="note tn-credit">${CREDIT} Closing prices: tennis-data.co.uk.</p>`;
}

export async function showTennis([section, tour, season, slug, day], { demo = false } = {}) {
  const hash = location.hash;
  if (demo && section === "players") [section, tour] = [];
  const tab = ["matches", "players", "model"].includes(section) ? section : "tournaments";
  for (const id of ["tournaments", "matches", "players", "model"]) $(`tn-${id}`).setAttribute("aria-current", String(id === tab));
  document.title = "Floodlight · Tennis";
  const active = document.activeElement;
  const tourLink = active.matches(".tn-controls a");
  root.innerHTML = '<p class="note" role="status">Loading tennis…</p>';
  if (tab === "model") return showModel();
  if (tab === "players") {
    await showPlayers(tour, season, hash);
    if (tourLink) root.querySelector(".tn-controls a[aria-current=true]")?.focus({ preventScroll: true });
    return;
  }
  const data = demo ? "tennis-demo" : "tennis";
  const index = await getJSON(`${data}/index.json`);
  if (location.hash !== hash) return;
  if (index.schema_version !== 1) throw Error("Unsupported tennis index");
  const events = tours.flatMap((t) => index.tours[t]);
  const item = events.find((e) => e.tour === tour && String(e.season) === season && encodeURIComponent(e.slug) === slug)
    || defaultEvent(events);
  if (!item) {
    root.innerHTML = '<p class="note" role="status">No tournaments in this rehearsal.</p>';
    return;
  }
  if (!EVENT_FILE.test(item.file)) throw Error("Invalid tennis path");
  const event = await getJSON(`${data}/${item.file}`);
  if (location.hash !== hash) return;
  if (event.schema_version !== 1 || event.id !== item.id || event.tour !== item.tour || !tours.includes(event.tour)) throw Error("Mismatched tennis event");
  // A stale deployment or retained rehearsal event must not pass as a live forecast.
  if (!demo && TENNIS === "live" && [index, event].some((file) =>
    file.source !== "snapshot" || file.mode !== "published" || file.sample)) throw Error("Unpublished tennis data");
  const nameplate = demo ? `${event.name} ${event.season} replay` : event.name;
  document.title = `${nameplate} · ${event.tour.toUpperCase()} · Floodlight`;
  $("tn-tournaments").href = path("tournaments", event);
  $("tn-matches").href = path("matches", event);
  const rows = Object.entries(event.reach).sort((a, b) => title(b[1]) - title(a[1]));
  const draw = tab === "tournaments" && bracket(event);
  root.innerHTML = (demo ? `<p class="note tn-credit">These forecasts were reconstructed for the ${esc(event.season)} replay, not published before the matches.</p>` : '')
    + selector(index, event, tab, demo) + (tab === "matches" ? matches(event, day)
    : hero(event, rows) + (rows.length ? `<div class="tn-outlook">${odds(event, rows, demo)}${raceChart(event, rows)}</div>` : "") + (draw?.html || ""))
    + `<p class="note">Win chances are pre-match. A dash means no forecast. All times UTC. · <a class="more" href="${path(tab === "matches" ? "tournaments" : "matches", event)}">${tab === "matches" ? "See tournament" : "See matches"} ▸</a></p>`
    + `<p class="note tn-credit">${CREDIT} Closing-price comparison is not part of this view.</p>`;
  $("tn-event").onchange = (e) => { location.hash = e.target.value; };
  const more = $("tn-more");
  if (more) more.onclick = () => {
    const open = more.getAttribute("aria-expanded") !== "true";
    more.setAttribute("aria-expanded", String(open));
    more.textContent = open ? "Top 8" : `All ${rows.length} players`;
    root.querySelectorAll("#tn-board tbody tr:nth-child(n+9)").forEach((el) => el.hidden = !open);
  };
  const sections = root.querySelectorAll("#tn-sections button");
  sections.forEach((el, i) => el.onclick = () => {
    sections.forEach((b) => b.setAttribute("aria-pressed", String(b === el)));
    $("tn-draw").innerHTML = draw.view(i);
    $("tn-draw").scrollLeft = 0;
  });
  if ($("tn-chart")) race();
  const currentDay = root.querySelector(".day[aria-current=date]");
  currentDay?.scrollIntoView({ block: "nearest", inline: "center" });
  if (active.id === "tn-event") $("tn-event").focus({ preventScroll: true });
  if (active.matches(".day")) currentDay?.focus({ preventScroll: true });
  if (tourLink) root.querySelector(".tn-controls a[aria-current=true]").focus({ preventScroll: true });
}
