import { $, esc, getJSON, bulb, utcDate, when, pct1 } from "./core.js";
import { SERIES, timeSeriesChart, watchChart } from "./charts.js";
import { TENNIS } from "./features.js";

const root = $("view-tennis");
const tours = ["atp", "wta"];
const title = (reach) => reach.at(-1);
const chance = (p) => p === 1 ? "100%" : esc(pct1(p));
const name = (event, id) => esc(event.players[id]?.name || "To be decided");
const path = (tab, event) => `#tennis/${tab}/${[event.tour, event.season, event.slug].map(encodeURIComponent).join("/")}`;
const frame = (label, content, cls = "") => `<fieldset class="frame ${cls}"><legend>${label}</legend>${content}</fieldset>`;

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

function odds(event, rows) {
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
      <td class="l tn-name">${name(event, id)} <small>${esc(event.players[id]?.country || "")}</small></td>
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
    const round = [m.qualifying && "Qualifying", m.round].filter(Boolean).join(" · ");
    let verdict = "";
    if (m.status === "completed" && m.winner && m.p && m.p[0] !== m.p[1] && !m.retired) {
      const hit = m.players[m.p[0] > m.p[1] ? 0 : 1] === m.winner;
      verdict = `<b class="${hit ? "tn-hit" : "tn-miss"}">${hit ? "Called" : "Missed"}</b>`;
    }
    return `<article class="tn-match">
      <header><b>${esc(date)}</b> · ${esc(m.court || "Court TBD")}${round ? `<br>${esc(round)}` : ""}</header>
      ${pair(event, m)}<div>${esc(m.retired ? "Retirement" : m.status)} ${verdict}</div>
    </article>`;
  });
  return `<div class="day-head"><h1>${esc(event.name)}</h1></div>
    <nav class="tn-days" aria-label="Match day in UTC">${strip.join("")}</nav>
    ${frame("Matches · UTC", fixtures.join(""))}`;
}

export async function showTennis([section, tour, season, slug, day], { demo = false } = {}) {
  const hash = location.hash;
  const tab = section === "matches" ? "matches" : "tournaments";
  for (const id of ["tournaments", "matches"]) $(`tn-${id}`).setAttribute("aria-current", String(id === tab));
  document.title = "Floodlight · Tennis";
  const active = document.activeElement;
  const tourLink = active.matches(".tn-controls a");
  root.innerHTML = '<p class="note" role="status">Loading tennis…</p>';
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
  if (!/^events\/\d{4}\/(atp|wta)-[\w-]+\.json$/.test(item.file)) throw Error("Invalid tennis path");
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
    : hero(event, rows) + (rows.length ? `<div class="tn-outlook">${odds(event, rows)}${raceChart(event, rows)}</div>` : "") + (draw?.html || ""))
    + `<p class="note">Win chances are pre-match. A dash means no forecast. All times UTC. · <a class="more" href="${path(tab === "matches" ? "tournaments" : "matches", event)}">${tab === "matches" ? "See tournament" : "See matches"} ▸</a></p>`
    + `<p class="note tn-credit">Results and draws: ESPN. Ratings use <a href="https://github.com/JeffSackmann">Jeff Sackmann</a>'s tennis data and are shared under <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</a>. Closing-price comparison is not part of this view.</p>`;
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
