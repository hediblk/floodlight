import { $, esc, forecastPages, getJSON, ago, bulb, chips, clock, dateText, dayKey, dayMs, num, parseDay, pct1, tipText, utcDate, when } from "./core.js";
import { SERIES, niceAxis, percentAxis, timeSeriesChart, watchChart } from "./charts.js";
import { linkBracket } from "./tables.js";
import { TENNIS } from "./features.js";

const root = $("view-tennis");
const tours = ["atp", "wta"];
let demo = false;
const title = (reach) => reach.at(-1);
const chance = (p) => p === 1 ? "100%" : pct1(p);
const path = (tab, event) => `#tennis/${tab}/${[event.tour, event.season, event.slug].map(encodeURIComponent).join("/")}`;
const frame = (label, content, cls = "") => `<fieldset class="frame ${cls}"><legend>${label}</legend>${content}</fieldset>`;
const note = (text) => `<p class="note">${text}</p>`;
const CREDIT = 'Results and draws: ESPN. Surfaces and formats: <a href="http://www.tennis-data.co.uk/">tennis-data.co.uk</a>. Ratings use <a href="https://github.com/JeffSackmann">Jeff Sackmann</a>\'s tennis data and are shared under <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</a>.';
const EVENT_FILE = /^events\/\d{4}\/(atp|wta)-[\w-]+\.json$/;
const RESULTS = ["completed", "retired", "walkover", "defaulted"];
const SURFACES = [["hard", "Hard"], ["clay", "Clay"], ["grass", "Grass"]];
const LEVELS = { grand_slam: "Grand Slam", finals: "Finals" };
// In playing order.
const ROUNDS = {
  Q1: "Qualifying round 1", Q2: "Qualifying round 2", Q3: "Final qualifying round", QR: "Qualifying", RR: "Round robin",
  R1: "Round 1", R2: "Round 2", R3: "Round 3", R4: "Round 4", R5: "Round 5", QF: "Quarter-finals", SF: "Semi-finals", F: "Final",
};
const playerPath = (id) => `#tennis/players/${id.split(":").map(encodeURIComponent).join("/")}`;
// The demo has no player pages.
const linked = (id, label) => demo ? label : `<a href="${playerPath(id)}">${label}</a>`;
const entrant = (event, id) => {
  const seed = event.seeds.get(id);
  return `${linked(id, esc(event.players[id].name))}${seed ? ` <small>${esc(seed)}</small>` : ""}`;
};
// Upcoming matches also show their time.
const matchDate = (m) => m.scheduled ? dateText(m.scheduled, { weekday: "short", day: "numeric", month: "short",
  ...(RESULTS.includes(m.status) ? {} : { hour: "2-digit", minute: "2-digit" }) }) : "Date to be decided";
const fullDay = (iso) => utcDate(iso, { day: "numeric", month: "short", year: "numeric" });
const unpublished = (file) => TENNIS === "live" && (file.mode !== "published" || file.sample);

// Players seen in tournaments: some have no rating, so no page of their own.
const names = new Map();

async function loadEvent(folder, info) {
  if (!EVENT_FILE.test(info.file)) throw Error("Invalid tennis path");
  const event = await getJSON(`${folder}/${info.file}`);
  if (event.schema_version !== 1 || event.id !== info.id || event.tour !== info.tour) throw Error("Mismatched tennis event");
  for (const [id, player] of Object.entries(event.players)) names.set(id, player.name);
  event.seeds = new Map(event.draw.flatMap((d) => d.players.map((id, i) => [id, d.seeds?.[i] || d.entries?.[i]])).filter(([id, seed]) => id && seed));
  return event;
}

function stamp(file, sample) {
  const label = demo ? "Historical replay" : sample ? "Sample data" : file.mode === "published" ? "" : "Rehearsal";
  return `<span class="tn-stamp" ${tipText(when(file.generated_at))}>${label ? `${label} · ${fullDay(file.generated_at)}` : `Updated ${ago(file.generated_at)}`}</span>`;
}

function defaultEvent(events) {
  const current = events.find((e) => e.status === "current");
  if (current) return current;
  const byDate = [...events].sort((a, b) => (a.start || "").localeCompare(b.start || ""));
  return byDate.find((e) => e.status === "upcoming") || byDate.at(-1);
}

function selector(index, event, tab) {
  const links = tours.map((tour) => {
    const events = index.tours[tour];
    if (!events.length) return "";
    const target = tour === event.tour ? event : defaultEvent(events);
    return `<a class="chip" href="${path(tab, target)}" aria-current="${tour === event.tour}">${tour.toUpperCase()}</a>`;
  });
  const names = index.tours[event.tour].map((e) => e.name);
  const options = index.tours[event.tour].map((e) =>
    `<option value="${path(tab, e)}" ${event.id === e.id ? "selected" : ""}>${esc(e.name)}${names.filter((n) => n === e.name).length > 1 ? ` · ${esc(e.season)}` : ""}</option>`);
  return `<div class="tn-controls">
    <nav class="seg" aria-label="Tour">${links.join("")}</nav>
    <label class="chip-select"><select id="tn-event" aria-label="Tournament">${options.join("")}</select></label>
    ${stamp(event, index.sample)}
  </div>`;
}

function dates({ start, end, season }) {
  if (!start) return esc(season);
  if (!end || start === end) return fullDay(start);
  return `${start.slice(0, 7) === end.slice(0, 7) ? `${Number(start.slice(8, 10))}–` : `${utcDate(start)} – `}${fullDay(end)}`;
}

function hero(event, rows) {
  const tour = event.tour.toUpperCase();
  const final = event.matches.find((m) => m.round === "F" && m.winner);
  const [leader, reach] = final ? [final.winner] : rows[0] || [];
  const level = event.level && (LEVELS[event.level] || `${tour} ${event.level}`);
  const about = [level, event.surface].filter(Boolean).map((text) => `${esc(text)} · `).join("") + `<span>${dates(event)}</span>`;
  let number = "", label, caption = about;
  if (final) {
    const own = final.players.indexOf(leader), other = final.players[1 - own];
    const sets = (final.score || []).map((set) => [set[own], set[1 - own]]);
    const won = [0, 1].map((side) => sets.filter((set) => set[side] > set[1 - side]).length);
    const how = final.status === "completed" ? "" : ` (${esc(final.status)})`;
    if (final.status === "completed" && won[0] > won[1]) [number, label] = [won.join("–"), `Won ${won.join("–")} in sets`];
    caption = `<b>Champion</b>${other ? `Beat <b>${linked(other, esc(event.players[other].name))}</b> <span>${sets.map((set) => set.map(esc).join("–")).join(" ")}</span>${how}<br>` : ""}${about}`;
  } else if (leader) {
    [number, label] = [`${chance(title(reach)).slice(0, -1)}<sup>%</sup>`, `${chance(title(reach))} title chance`];
    caption = `<b>Title favourite</b>${about}`;
  } else {
    caption += `<br>${event.surface && event.best_of && event.draw_size
      ? "Title odds appear once the draw is complete." : "No forecasts for this tournament."}`;
  }
  return frame(`<h1><span class="vh">ATP and WTA tennis forecasts · </span>${tour} · ${esc(event.name)}</h1>`,
    `<div class="hero-in">
      <div class="who"><h2>${leader ? linked(leader, esc(event.players[leader].name)) : esc(event.name)}</h2><p class="caption">${caption}</p></div>
      ${number ? `<div class="numeral on" role="img" aria-label="${esc(label)}">${number}</div>` : ""}
    </div>`, "hero tn-hero");
}

// Only the rounds still to be decided, and the players still in them.
function odds(event, rows) {
  const open = (p) => p > 0 && p < 1;
  const n = rows[0][1].length;
  const from = rows[0][1].findIndex((_, i) => rows.some(([, reach]) => open(reach[i])));
  if (from < 0) return "";
  const left = rows.filter(([, reach]) => reach.some(open));
  const headings = [...Array.from({ length: n - 4 }, (_, i) => `Round ${i + 2}`), "Quarters", "Semis", "Final", "Title"].slice(-n).slice(from);
  const drawn = new Set(event.draw.flatMap((slot) => slot.players));
  const players = left.map(([id, reach], i) => {
    const cells = reach.slice(from).map((p, j) =>
      `<td class="p${p ? "" : " off"}${j === headings.length - 1 ? " lit" : ""}"><i style="background:${bulb(p, 1)}"></i><span>${p === 1 ? "100" : num(100 * p)}</span></td>`);
    // Players still in qualifying hold a share of the open seats.
    return `<tr ${i >= 8 ? "hidden" : ""}><td class="rk l">${esc(event.seeds.get(id) || (drawn.has(id) ? "" : "Q"))}</td>
      <td class="l tn-name">${linked(id, esc(event.players[id].name))} <small>${esc(event.players[id].country || "")}</small></td>${cells.join("")}</tr>`;
  });
  const expand = left.length > 8 ? `<button type="button" class="more-btn" aria-controls="tn-board" aria-expanded="false" id="tn-more">Show all ${left.length} players</button>` : "";
  return frame("Title odds", `<div class="scroll"><table id="tn-board" class="board ko" aria-label="Chances of reaching each round and winning the title">
    <thead><tr><th class="rk l">Seed</th><th class="l">Player</th>${headings.map((h) => `<th>${h} %</th>`).join("")}</tr></thead>
    <tbody>${players.join("")}</tbody></table></div>${expand}`);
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
  race = () => {
    const box = $("tn-chart"), W = box.clientWidth, phone = W < 480;
    box.innerHTML = timeSeriesChart({
      dates, series, W, H: phone ? 210 : 288, colors: SERIES, daily: true,
      ...percentAxis(Math.max(...series.flatMap((s) => s.values))), ends: !phone, legend: phone, formatEnd: (p) => chance(p / 100),
      aria: `Daily title chances, ${utcDate(dates[0])} to ${utcDate(dates.at(-1))}`,
    });
  };
  return frame("Title race", '<div id="tn-chart" data-series></div>');
}

// In a draw, `from` holds who leaves the two ties before: a player, or the tie's own key while undecided.
function sides(event, m, from) {
  // The scoreboard may list the lower half of the draw first.
  const order = from && m.players.some((id, i) => id && id === from[1 - i]) ? [1, 0] : [0, 1];
  return order.map((i, place) => {
    const before = from?.[place], id = m.players[i] || (event.players[before] && before);
    const won = id && id === m.winner, p = m.p?.[i];
    const sets = (m.score || []).map((set) => `<span>${esc(set[i])}</span>`).join("");
    return `<div class="tm${won ? " win" : ""}${id ? "" : " tn-pending"}"${from ? ` data-t="${esc(id || before)}"` : ""}>
      <span class="nm">${id ? entrant(event, id) : "To be decided"}${won ? '<span class="vh"> (winner)</span>' : ""}</span>
      ${sets ? `<span class="tn-sets">${sets}</span>` : ""}
      ${p == null ? "" : `<em class="${p > 0.5 ? "fav" : ""}" ${tipText("Chance before the match")}><i style="background:${bulb(p, 1)}"></i>${pct1(p)}</em>`}</div>`;
  }).join("");
}

function bracket(event) {
  const matches = new Map(event.matches.map((m) => [m.id, m]));
  const cells = new Map(event.draw.map((d) => [`${d.round}:${d.slot}`, matches.get(d.match_id) || d]));
  // ESPN can leave out a row, so the draw's size sets the rounds.
  const n = Math.ceil(Math.log2(event.draw_size));
  const rounds = [...Array.from({ length: n - 3 }, (_, i) => `R${i + 1}`), "QF", "SF", "F"].slice(-n);
  // Up to 16 slots fit in one view. Bigger draws split into sections of 16, plus the last eight players.
  const parts = 2 ** Math.max(0, n - 4);
  // No first-round match means a bye for whoever didn't win the tie beside it.
  const leaves = (round, slot) => {
    const key = `${rounds[round]}:${slot}`, m = cells.get(key);
    if (m || round) return m?.winner || key;
    const beside = cells.get(`${rounds[0]}:${slot ^ 1}`)?.winner;
    return cells.get(`${rounds[1]}:${slot >> 1}`)?.players.find((id) => id && id !== beside);
  };
  const view = (part) => {
    const last = parts > 1 && part === parts;
    const [from, to, first] = last ? [n - 3, n, 4] : parts > 1 ? [0, 4, 8] : [0, n, 2 ** (n - 1)];
    const cols = rounds.slice(from, to).map((name, depth) => {
      const round = from + depth, ties = first / 2 ** depth, span = 2 ** (depth + 1);
      const boxes = Array.from({ length: ties }, (_, i) => {
        const slot = (last ? 0 : part * ties) + i, m = cells.get(`${name}:${slot}`), id = leaves(round, slot);
        const attrs = `data-w="${esc(id)}" style="grid-row:${i * span + 1} / span ${span}"`;
        if (m || round) return `<div class="tie" ${attrs}>${sides(event, m || { players: [null, null] }, [0, 1].map((side) => leaves(round - 1, 2 * slot + side)))}</div>`;
        return id && `<div class="tie direct" ${attrs}><div class="tm win" data-t="${esc(id)}"><span class="nm">${entrant(event, id)}</span><em>Bye</em></div></div>`;
      });
      return `<div class="b-col" data-side="l" data-depth="${depth}"><h3>${ROUNDS[name]}</h3><div class="b-ties">${boxes.join("")}</div></div>`;
    });
    return `<div class="bracket" id="tn-draw" style="--n:${cols.length};--rows:${2 * first}"><svg class="b-lines" aria-hidden="true"></svg>${cols.join("")}</div>`;
  };
  const settled = Array.from({ length: 8 }, (_, slot) => cells.get(`${rounds[n - 4]}:${slot}`)).every((m) => m?.winner);
  const current = parts > 1 && settled ? parts : 0;
  const options = [...Array.from({ length: parts }, (_, i) => [i, `Section ${i + 1}`]), [parts, "Last 8"]];
  const nav = parts > 1 ? `<div class="chips" id="tn-sections" role="group" aria-label="Part of the draw">${chips(options, current, "part")}</div>` : "";
  return { html: frame("Main draw", `${nav}<div class="scroll" id="tn-bracket" tabindex="0" role="region" aria-label="Main draw">${view(current)}</div>`), view };
}

// Walkovers, retirements and even chances get no verdict.
function called(m) {
  if (m.status !== "completed" || !m.winner || !m.p || m.p[0] === m.p[1]) return null;
  return m.players[m.p[0] > m.p[1] ? 0 : 1] === m.winner;
}

function card(event, m, lead) {
  const hit = called(m);
  const status = ["completed", "scheduled", "unknown"].includes(m.status) ? "" : m.status.replace("_", " ");
  return `<article class="tie"><header class="cup-round"><time>${lead.filter(Boolean).map(esc).join(" · ")}</time>
    ${hit == null ? `<span>${esc(status)}</span>` : `<span class="m-verdict ${hit ? "hit" : "miss"}">${hit ? "Called" : "Missed"}</span>`}</header>${sides(event, m)}</article>`;
}
const grid = (cards) => `<div class="tn-grid">${cards.join("")}</div>`;

// One frame per round, latest first.
function byRound(event, list, lead) {
  const sorted = [...list].sort((a, b) => (a.scheduled || "").localeCompare(b.scheduled || ""));
  return [...Object.keys(ROUNDS).reverse(), null].map((round) => {
    const cards = sorted.filter((m) => m.round === round).map((m) => card(event, m, lead(m)));
    return cards.length ? frame(ROUNDS[round] || "Matches", grid(cards)) : "";
  }).join("");
}

function matches(event, wanted) {
  const days = new Map();
  for (const match of event.matches) {
    const key = match.scheduled ? dayKey(new Date(match.scheduled)) : "tbd";
    if (!days.has(key)) days.set(key, []);
    days.get(key).push(match);
  }
  const keys = [...days.keys()].sort();
  if (!keys.length) return frame("Matches", note("No matches scheduled yet."));
  const today = dayKey(event.mode === "published" ? new Date() : new Date(event.generated_at));
  const selected = days.has(wanted) ? wanted : keys.find((d) => d >= today && d !== "tbd") || keys.at(-1);
  const strip = keys.map((key) => {
    const day = key !== "tbd" && parseDay(key);
    const label = day ? `<span class="wd">${key === today ? "Today" : dateText(day, { weekday: "short" })}</span><b class="dn">${day.getDate()}</b><span class="mo">${dateText(day, { month: "short" })}</span>` : "No date";
    return `<a class="day" href="${path("matches", event)}/${key}" aria-current="${key === selected ? "date" : "false"}">${label}</a>`;
  });
  const calls = days.get(selected).map(called).filter((hit) => hit != null);
  return `<nav class="tn-days" aria-label="Match day">${strip.join("")}</nav>
    <div class="day-head"><h1>${selected === "tbd" ? "Date to be decided" : dateText(parseDay(selected), { weekday: "long", day: "numeric", month: "long" })}</h1>
      ${calls.length ? `<p>Called <b>${calls.filter(Boolean).length} of ${calls.length}</b></p>` : ""}</div>
    ${byRound(event, days.get(selected), (m) => [m.scheduled && clock(m.scheduled), m.court])}`;
}

let sortKey = "overall", showAll = false;

const rated = (p, key) => key === "overall" || p[`n_${key}`] > 0;
const ranking = (players, key) => players.filter((p) => p.rank !== null && rated(p, key))
  .sort((a, b) => b[key] - a[key] || a.rank - b.rank);

const tourNav = (tour) => `<nav class="seg" aria-label="Tour">${tours.map((t) =>
  `<a class="chip" href="#tennis/players/${t}" aria-current="${t === tour}">${t.toUpperCase()}</a>`).join("")}</nav>`;

function playerList(index, board) {
  const [best] = ranking(board.players, "overall");
  const count = ranking(board.players, "overall").length;
  root.innerHTML = `<div class="tn-controls">${tourNav(board.tour)}
      ${stamp(board, index.sample)}</div>
    ${best ? frame(`${board.tour.toUpperCase()} · Player ratings`, `<div class="hero-in">
      <div class="who"><h1>${linked(best.id, esc(best.name))}</h1><p class="caption">Highest rated of ${count} players${best.country ? ` · ${esc(best.country)}` : ""}</p></div>
      <div class="numeral on" role="img" aria-label="Rating ${Math.round(best.overall)}">${Math.round(best.overall)}</div>
    </div>`, "hero tn-hero tn-rating") : ""}
    ${frame("Ratings", `<div class="scroll"><table class="board rank" id="tn-rank"></table></div>
      <button type="button" class="more-btn" id="tn-all"></button>
      ${note("Floodlight ratings, not the official rankings. Players need 20 rated matches, one of them in the past year.")}`)}
    <p class="note tn-credit">${CREDIT}</p>`;
  const paint = () => {
    const shown = ranking(board.players, sortKey);
    const sortable = ([key, label]) => `<th class="sortable${sortKey === key ? " sorted" : ""}" aria-sort="${sortKey === key ? "descending" : "none"}"><button type="button" data-sort="${key}">${label}</button></th>`;
    $("tn-rank").innerHTML = `<thead><tr><th class="rk l">#</th><th class="l">Player</th>${[["overall", "Overall"], ...SURFACES].map(sortable).join("")}</tr></thead>
      <tbody>${shown.slice(0, showAll ? shown.length : 50).map((p, i) => `<tr><td class="rk l">${String(i + 1).padStart(2, "0")}</td>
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
  race = () => {
    const box = $("tn-chart"), W = box.clientWidth;
    box.innerHTML = timeSeriesChart({
      dates, series: [{ id: player.id, label: "Rating", values }], W, H: W < 480 ? 200 : 260, colors: SERIES,
      ...niceAxis(Math.min(...values) - 20, Math.max(...values) + 20), fmt: Math.round, ends: false,
      aria: `Weekly overall rating, ${fullDay(dates[0])} to ${fullDay(dates.at(-1))}: ${Math.round(values[0])} to ${Math.round(values.at(-1))}`,
    });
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
  const row = ({ event, m }) => card(event, m, [ROUNDS[m.round]?.replace(/s$/, ""), matchDate(m)]);
  const startsAt = ({ m }) => m.scheduled || "";
  const next = own.filter(({ event, m }) => !RESULTS.includes(m.status) && m.status !== "cancelled"
    && (m.scheduled || event.end || "").slice(0, 10) >= yesterday).sort((a, b) => startsAt(a).localeCompare(startsAt(b)))[0];
  const results = own.filter(({ m }) => RESULTS.includes(m.status)).sort((a, b) => startsAt(b).localeCompare(startsAt(a))).slice(0, 8);
  const chart = player.history.length >= 2;
  root.innerHTML = `${back(board.tour)}
    ${frame(`${tour} · Rating`, `<div class="hero-in">
      <div class="who"><h1>${esc(player.name)}</h1><p class="caption">${place}${esc(player.country || "")}</p></div>
      <div class="numeral on" role="img" aria-label="Rating ${Math.round(player.overall)}">${Math.round(player.overall)}</div>
    </div>`, "hero tn-hero tn-rating")}
    <section class="tiles tn-tiles" aria-label="Surface ratings">${tiles.join("")}</section>
    ${chart ? frame("Overall rating by week", '<div id="tn-chart" class="race-chart"></div>') : ""}
    ${next ? frame(`Next match · ${esc(next.event.name)}`, grid([row(next)])) : ""}
    ${[...new Set(results.map((r) => r.event))].map((event) => frame(`${esc(event.name)} · ${esc(event.season)}`,
      grid(results.filter((r) => r.event === event).map(row)))).join("")}
    ${next || results.length ? "" : frame("Matches", note("No matches on Floodlight yet."))}
    <p class="note tn-credit">${CREDIT}</p>`;
  if (chart) { ratingChart(player); race(); }
}

const back = (tour) => `<p class="crumbs"><a href="#tennis/players/${tour}">← All players</a></p>`;

async function showPlayers(tour, number, url) {
  tour = tours.includes(tour) ? tour : tours[0];
  const [index, board] = await Promise.all([getJSON("tennis/index.json"), getJSON(`tennis/players-${tour}.json`)]);
  if (location.href !== url) return;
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
  const name = player?.name || names.get(`${tour}:${number}`);
  document.title = `${name || "Player"} · ${tour.toUpperCase()} · Floodlight`;
  if (!player) {
    root.innerHTML = `${back(tour)}${name ? `<div class="day-head"><h1>${esc(name)}</h1></div>` : ""}<p class="note" role="status">No rating for this player yet.</p>`;
    return;
  }
  const infos = player.events.map((id) => index.tours[tour].find((e) => e.id === id)).filter(Boolean);
  const events = await Promise.all(infos.map((info) => loadEvent("tennis", info)));
  if (location.href !== url) return;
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
      <div class="who"><h1>Tennis forecasts</h1><p class="caption">In a replay of 2020–25, the favourite won 64% of 38,142 matches</p></div>
      <div class="numeral" role="img" aria-label="64%">64<sup>%</sup></div>
    </div>`, "hero tn-hero")}
    ${frame("Three steps", `<ol class="steps">${steps.map(([title, text], i) => `<li><h2><span>0${i + 1}</span>${title}</h2><p>${text}</p></li>`).join("")}</ol>`)}
    ${frame("Reading the numbers", terms([
      ["Rating", "Everyone starts at 1500. A player rated 100 points higher, both overall and on the surface, wins about 61% of best-of-three matches and 66% of best-of-five."],
      ["Qualifiers", "Until qualifying ends, the open places in the draw are shared among the players still in it."],
      ["Win chances", "The percentage beside a name was set before the match and never changes during play. No percentage means no forecast."],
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

const centre = (el) => { el.parentElement.scrollLeft = el.offsetLeft + (el.offsetWidth - el.parentElement.clientWidth) / 2; };

export async function showTennis([section, tour, season, slug, day], options = {}) {
  demo = Boolean(options.demo);
  const url = location.href;
  if (demo && section === "players") [section, tour] = [];
  const tab = ["matches", "players", "model"].includes(section) ? section : "tournaments";
  for (const id of ["tournaments", "matches", "players", "model"]) $(`tn-${id}`).setAttribute("aria-current", String(id === tab));
  const landing = !demo && !section && forecastPages.tennis;
  document.title = landing?.title || "Floodlight · Tennis";
  const active = document.activeElement;
  const tourLink = active.matches(".tn-controls a");
  if (!landing || !root.querySelector(".tn-summary")) root.innerHTML = '<p class="note" role="status">Loading tennis…</p>';
  if (tab === "model") return showModel();
  if (tab === "players") {
    await showPlayers(tour, season, url);
    if (tourLink) root.querySelector(".tn-controls a[aria-current=true]")?.focus({ preventScroll: true });
    return;
  }
  const data = demo ? "tennis-demo" : "tennis";
  const index = await getJSON(`${data}/index.json`);
  if (location.href !== url) return;
  if (index.schema_version !== 1) throw Error("Unsupported tennis index");
  const events = tours.flatMap((t) => index.tours[t]);
  const item = events.find((e) => e.tour === tour && String(e.season) === season && encodeURIComponent(e.slug) === slug)
    || defaultEvent(events);
  if (!item) {
    root.innerHTML = '<p class="note" role="status">No tournaments yet.</p>';
    return;
  }
  const event = await loadEvent(data, item);
  if (location.href !== url) return;
  // A stale deployment or retained rehearsal event must not pass as a live forecast.
  if (!demo && TENNIS === "live" && [index, event].some((file) =>
    file.source !== "snapshot" || file.mode !== "published" || file.sample)) throw Error("Unpublished tennis data");
  const nameplate = demo ? `${event.name} ${event.season} replay` : event.name;
  if (!landing) document.title = `${nameplate} · ${event.tour.toUpperCase()} · Floodlight`;
  $("tn-tournaments").href = path("tournaments", event);
  $("tn-matches").href = path("matches", event);
  // The best title chance first, then whoever goes further.
  const rows = Object.entries(event.reach).sort(([, a], [, b]) => {
    for (let i = a.length - 1; i > 0; i--) if (a[i] !== b[i]) return b[i] - a[i];
    return b[0] - a[0];
  });
  const draw = tab === "tournaments" && event.draw.length ? bracket(event) : null;
  root.innerHTML = (demo ? note(`These forecasts were reconstructed for the ${esc(event.season)} replay, not published before the matches.`) : "")
    + selector(index, event, tab) + (tab === "matches" ? matches(event, day)
    : hero(event, rows) + (rows.length ? `<div class="tn-outlook">${odds(event, rows)}${raceChart(event, rows)}</div>` : "")
      + (draw?.html || byRound(event, event.matches, (m) => [matchDate(m), m.court])))
    + `<p class="note tn-credit">${CREDIT}</p>`;
  $("tn-event").onchange = (e) => { location.hash = e.target.value; };
  const more = $("tn-more");
  const closed = more?.textContent;
  if (more) more.onclick = () => {
    const open = more.getAttribute("aria-expanded") !== "true";
    more.setAttribute("aria-expanded", String(open));
    more.textContent = open ? "Show top 8" : closed;
    root.querySelectorAll("#tn-board tbody tr:nth-child(n+9)").forEach((el) => el.hidden = !open);
  };
  if (draw) linkBracket($("tn-draw"));
  const sections = $("tn-sections");
  if (sections) {
    centre(sections.querySelector("[aria-pressed=true]"));
    sections.onclick = (e) => {
      const button = e.target.closest("button");
      if (!button) return;
      sections.querySelector("[aria-pressed=true]").setAttribute("aria-pressed", "false");
      button.setAttribute("aria-pressed", "true");
      $("tn-bracket").innerHTML = draw.view(Number(button.dataset.part));
      $("tn-bracket").scrollLeft = 0;
      linkBracket($("tn-draw"));
    };
  }
  if ($("tn-chart")) race();
  const currentDay = root.querySelector(".day[aria-current=date]");
  if (currentDay) centre(currentDay);
  if (active.id === "tn-event") $("tn-event").focus({ preventScroll: true });
  if (active.matches(".day")) currentDay?.focus({ preventScroll: true });
  if (tourLink) root.querySelector(".tn-controls a[aria-current=true]").focus({ preventScroll: true });
}
