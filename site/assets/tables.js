// Tables view: the projected final table for one competition.
import { $, esc, ordinal, num, pct, bulb, getJSON, setStatus, clubName, loadForm, formDots, formPoints, askData, askTag } from "./core.js";
import { showRounds } from "./rounds.js";
import { showRace } from "./race.js";
import { pointsByClub } from "./model-performance.js";

const STAGES = [["playoffs", "Play-offs"], ["round16", "Round of 16"], ["quarterfinal", "Quarter-finals"], ["semifinal", "Semi-finals"], ["final", "Final"]];
let clubSlugs = new Set();
let current = null;
let sort = null; // { key, slug }: the table's column order, until the same header is pressed again
const sortValue = (t, key) => (key === "form" ? formPoints(t.id) : key === "projected" ? t.xpts : t[key]);

export async function showTables(slug) {
  current = slug;
  let data;
  let matches;
  try {
    [data, matches] = await Promise.all([
      getJSON(`${slug}.json`),
      getJSON(`matches/${slug}.json`).catch(() => null),
      loadClubSlugs(),
      loadForm().catch(() => {}),
    ]);
  } catch (err) {
    $("hero-in").innerHTML = `<div class="who"><h1>No signal</h1><p class="caption">This forecast could not be loaded (${esc(err.message)}).</p></div>`;
    $("status-text").textContent = "Offline";
    return;
  }
  if (current === slug) render(data, matches);
}

async function loadClubSlugs() {
  try {
    const clubs = await getJSON("clubs.json");
    clubSlugs = new Set(clubs.clubs.map((c) => c.slug));
  } catch { /* profiles are optional here */ }
}

function render(data, matches) {
  const ucl = data.kind === "ucl";
  document.title = `${data.name} forecast ${data.season} · Floodlight`;
  setStatus(data.generated_at, data.data_cutoff);
  renderHero(data);
  const hero = $("hero");
  hero.querySelector(".ask-tag")?.remove();
  delete hero.dataset.ask;
  renderRaces(data);
  showRace(data);
  renderTable(data, matches);
  $("rounds-frame").hidden = !ucl;
  $("ko-frame").hidden = !ucl;
  $("bracket-frame").hidden = !ucl;
  if (ucl) {
    const subject = {
      kind: "cl", label: "Champions League", detail: `${data.n_sim.toLocaleString("en-GB")} simulations`,
      href: "#champions-league", suggestions: ["Who are the favourites and why?",
        `Why does the bracket show ${data.bracket.champion} winning?`, "What changed since last week?"],
    };
    hero.dataset.ask = JSON.stringify(subject);
    $("bracket-frame").dataset.ask = JSON.stringify(subject);
    for (const frame of [hero, $("bracket-frame")]) {
      if (!frame.querySelector(".ask-tag")) frame.insertAdjacentHTML("beforeend", askTag);
    }
    showRounds(data);
    renderKnockouts(data);
    renderBracket(data);
  }
}

function renderHero(data) {
  const ucl = data.kind === "ucl";
  const byTitle = [...data.teams].sort((a, b) => b.title - a.title);
  // the rivals are listed in the race lines just below, so the caption keeps to one fact
  const [fav] = byTitle;
  const extra = ucl
    ? `Reaches the final in <b>${pct(fav.stages.final)}</b>`
    : `Projected <b>${Math.round(fav.xpts)}</b> pts (${fav.p10}–${fav.p90})`;
  $("hero-legend").textContent = `${data.name} · ${data.season} · ${ucl ? "Trophy" : "Title"}`;
  $("hero-in").innerHTML = `
    <div class="who">
      <h1>${clubName(fav.id, fav.name, "hero")}</h1>
      <p class="caption">${extra}</p>
    </div>
    <div class="numeral on" role="img" aria-label="${esc(`${fav.name}: ${pct(fav.title)} chance of ${ucl ? "winning it" : "the title"}`)}">${Math.round(fav.title)}<sup>%</sup></div>`;
}

function raceLine(title, rows, field, tone, emptyText) {
  const items = rows.length
    ? `<ol>${rows.map((t) => `<li><span class="nm">${clubName(t.id, t.name)}</span><span class="v">${pct(t[field])}</span></li>`).join("")}</ol>`
    : `<span class="empty">${emptyText}</span>`;
  return `<div class="race ${tone}"><h2>${title}</h2>${items}</div>`;
}

function renderRaces(data) {
  const t = data.teams;
  const pick = (f, lo, hi, n = 6) => t.filter((x) => x[f] >= lo && x[f] <= hi).sort((a, b) => b[f] - a[f]).slice(0, n);
  let lines;
  if (data.kind === "ucl") {
    const finalists = [...t].sort((a, b) => b.stages.final - a.stages.final).slice(0, 6).map((x) => ({ ...x, final: x.stages.final }));
    lines = [
      raceLine("Final", finalists, "final", "", ""),
      raceLine("Top 8", pick("r16", 15, 92), "r16", "", "No close calls right now."),
      raceLine("Out", pick("out", 10, 95), "out", "red", "Nobody in real danger."),
    ];
  } else {
    const top = data.zones.find((z) => z.key === "ucl").to;
    const rel = data.zones.find((z) => z.key === "releg");
    lines = [
      raceLine("Title", t.filter((x) => x.title >= 0.5).sort((a, b) => b.title - a.title).slice(0, 6), "title", "", ""),
      raceLine(`Top ${top}`, pick("ucl", 4, 97), "ucl", "", "The top places look settled."),
      raceLine("Relegation", t.filter((x) => x.releg >= 4).sort((a, b) => b.releg - a.releg).slice(0, 6), "releg", "red", "Nobody in real danger."),
    ];
  }
  $("races").innerHTML = lines.join("");
}

/* ---------- main board ---------- */
function renderTable(data, matches) {
  const ucl = data.kind === "ucl";
  const modelPoints = pointsByClub(matches?.matches || [], ucl);
  const n = data.teams.length;
  const size = ucl ? 9 : 13;
  const gaps = ucl ? new Set([9, 25]) : new Set();
  const top = Math.min(50, Math.max(...data.teams.flatMap((t) => t.probs)));
  const lo = Math.min(...data.teams.map((t) => Math.min(t.points, t.p10)));
  const hi = Math.max(...data.teams.map((t) => t.p90));
  const x = (v) => (((v - lo) / Math.max(1, hi - lo)) * 100).toFixed(1);
  const good = data.zones[0];
  const bad = data.zones[data.zones.length - 1];
  const cols = ucl
    ? [["r16", "Top 8 %", "lit"], ["playoff", "Play-off %", ""], ["out", "Out %", "warn"]]
    : [["title", "Title %", "lit"], ["ucl", `Top ${good.to} %`, "b"], ["europe", "Europe %", ""], ["releg", "Down %", "warn"]];

  const head = Array.from({ length: n }, (_, i) => {
    const pos = i + 1;
    const zone = pos <= good.to ? "z-good" : pos >= bad.from ? "z-bad" : "";
    const label = ucl ? ([1, 8, 9, 24, 25, 36].includes(pos) ? pos : "") : pos;
    return `<span class="${zone}${gaps.has(pos) ? " gap" : ""}">${label}</span>`;
  }).join("");

  const cuts = ucl
    ? { 8: ["▲ Round of 16 · ▼ Play-offs", ""], 24: ["▼ Eliminated", "bad"] }
    : { [good.to]: ["▲ Champions League", ""], [bad.from - 1]: ["▼ Relegation", "bad"] };
  const span = 9 + cols.length;

  const by = sort && sort.slug === data.slug ? sort.key : null;
  const order = data.teams.map((t, i) => i);
  if (by) order.sort((a, b) => sortValue(data.teams[b], by) - sortValue(data.teams[a], by) || a - b);
  const rows = order.map((i) => {
    const t = data.teams[i];
    const model = modelPoints.get(t.id);
    const modelDelta = model?.n ? model.delta : null;
    const modelLabel = model?.n
      ? `${model.n} finished games with a forecast; ${model.published} published before kickoff`
      : "No finished games with a forecast";
    const rank = i + 1;
    const bulbs = t.probs.map((p, j) =>
      `<i class="${gaps.has(j + 1) ? "gap" : ""}" style="background:${bulb(p, top, 1)}" data-tip="${esc(`${clubName(t.id, t.name, "inline")} ${ordinal(j + 1)}: <b>${p.toFixed(2)}%</b>`)}"></i>`).join("");
    const tip = `${clubName(t.id, t.name, "inline")}<br>Projected <b>${t.xpts.toFixed(1)}</b> pts · 80% range <b>${t.p10}–${t.p90}</b><br>Now <b>${t.points}</b> after ${t.played}`;
    const cells = cols.map(([k, , tone]) => {
      const v = t[k];
      const cls = v <= 0 ? "off" : tone === "warn" ? (v >= 10 ? "warn" : "") : tone === "lit" ? (v >= 1 ? "lit" : "") : tone;
      return `<td class="${cls}">${num(v)}</td>`;
    }).join("");
    const cut = !by && cuts[rank] && rank < n ? `<tr class="cut ${cuts[rank][1]}"><td colspan="${span}"><span>${cuts[rank][0]}</span></td></tr>` : "";
    const subject = ucl ? askData({ kind: "cl_club", club_id: t.id, label: t.name, detail: "Champions League",
      href: "#champions-league", suggestions: [`What are ${t.name}'s title chances built on?`,
        "How likely are they to reach the last 16?", "What changed since last week?"] }) : "";
    return `<tr class="row" data-i="${i}" aria-expanded="false" tabindex="0" ${subject}>
      <td class="rk l">${String(rank).padStart(2, "0")}</td>
      <td class="club l" title="${esc(t.full)}">${clubName(t.id, t.name)}</td>
      <td class="l">${formDots(t.id)}</td>
      <td>${t.played}</td><td class="b">${t.points}</td>
      <td class="vsm" title="${modelLabel}" aria-label="${modelLabel}${modelDelta == null ? "" : `; ${modelDelta >= 0 ? "plus" : "minus"} ${Math.abs(modelDelta).toFixed(1)} points versus the model`}">${modelDelta == null ? "–" : `${modelDelta < 0 ? "−" : "+"}${Math.abs(modelDelta).toFixed(1)}`}</td>
      <td class="${t.gd >= 0 ? "gd-pos" : "gd-neg"}">${t.gd > 0 ? "+" : ""}${t.gd}</td>
      <td data-tip="${esc(tip)}"><span class="rg"><span class="band" style="left:${x(t.p10)}%;width:${x(t.p90) - x(t.p10)}%"></span><span class="now" style="left:${x(t.points)}%"></span><span class="proj" style="left:${x(t.xpts)}%"></span></span>&nbsp; <b class="b">${Math.round(t.xpts)}</b></td>
      <td class="l"><span class="bulbs" style="--b:${size}px">${bulbs}</span></td>
      ${cells}
    </tr>${cut}`;
  }).join("");

  const th = (key, label, cls = "") => `<th class="sortable ${cls}${by === key ? " sorted" : ""}" data-sort="${key}" tabindex="0" aria-sort="${by === key ? "descending" : "none"}" title="Sort by ${esc(label)}">${label}</th>`;
  const table = $("table");
  table.innerHTML = `<thead><tr>
      <th class="rk l">#</th><th class="club l">Club</th>${th("form", "Form", "l")}<th>P</th>${th("points", "Pts")}<th class="vsm">vs model</th>${th("gd", "GD")}${th("projected", "Projected pts")}
      <th class="l"><span class="bulb-head" style="--b:${size}px">${head}</span></th>
      ${cols.map(([k, label]) => th(k, label)).join("")}
    </tr></thead><tbody>${rows}</tbody>`;
  const resort = (head) => { sort = by === head.dataset.sort ? null : { key: head.dataset.sort, slug: data.slug }; renderTable(data, matches); };
  table.onclick = (e) => {
    if (e.target.closest("a")) return;
    const head = e.target.closest("th.sortable");
    if (head) return resort(head);
    const tr = e.target.closest("tr.row");
    if (tr) toggleDetail(data, tr, span);
  };
  table.onkeydown = (e) => {
    const head = e.target.closest("th.sortable");
    if (head && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); return resort(head); }
    const tr = e.target.closest("tr.row");
    if (tr && e.target === tr && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); toggleDetail(data, tr, span); }
  };

  $("table-legend").textContent = ucl ? "League phase · projected" : "Projected table";
  const sample = [1, 5, 20, 50].map((p) => `<i style="background:${bulb(p, top)}"></i>`).join("");
  $("table-key").innerHTML = `
    <span><i class="k-range"></i>80% range</span>
    <span><i class="k-proj"></i>Projected</span>
    <span><i class="k-now"></i>Now</span>
    <span><span class="k-bulbs">${sample}</span>Chance of each place</span>
    <span>Tap a club for more</span>`;
  $("table-note").textContent = (ucl
    ? "1–8 go to the round of 16, 9–24 to the play-offs, 25–36 are out."
    : `Europe = places ${data.zones[1].from}–${data.zones[1].to}; cup winners can change the real spots.`
      + (n === 18 ? ` Down includes ${ordinal(bad.from)} (relegation play-off).` : "")
      + fixtureNotes(data))
    + " vs model = points won minus points the model expected.";
}

/* cancelled/awarded fixtures the model had to interpret, from the forecast metadata */
function fixtureNotes(data) {
  return (data.fixture_notes || []).map((f) => {
    const day = f.kickoff ? new Date(f.kickoff).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }) : "";
    const what = f.used_status === "FINISHED"
      ? `is counted as ${f.score} (${f.reason.replace(/^override: /, "")})`
      : "is simulated as if it will be replayed";
    return ` ${f.home} v ${f.away}${day ? ` (${day})` : ""} was reported ${f.reported_status.toLowerCase()} and ${what}.`;
  }).join("");
}

function toggleDetail(data, tr, span) {
  const open = tr.getAttribute("aria-expanded") === "true";
  const next = tr.nextElementSibling;
  if (next && next.classList.contains("detail")) next.remove();
  tr.setAttribute("aria-expanded", String(!open));
  if (open) return;
  const t = data.teams[+tr.dataset.i];
  const bad = data.zones[data.zones.length - 1];
  const row = document.createElement("tr");
  row.className = "detail";
  const profile = t.slug && clubSlugs.has(t.slug) ? `<a class="more" href="#clubs/${t.slug}">${clubName(t.id, t.name, "inline")} club profile →</a>` : "";
  row.innerHTML = `<td colspan="${span}">${spreadPanel(t, bad.from, profile)}</td>`;
  tr.after(row);
}

/* finishing-place spread for one club: key numbers and one bar per place */
export function spreadPanel(t, dropFrom, extra = "") {
  const max = Math.max(...t.probs);
  const mode = t.probs.indexOf(max) + 1;
  const many = t.probs.length > 20;
  const bars = t.probs.map((p, j) => {
    const pos = j + 1;
    const label = !many || [1, 8, 9, 24, 25, 36].includes(pos) ? pos : "";
    return `<div class="col" data-tip="${esc(`${clubName(t.id, t.name, "inline")} ${ordinal(pos)}: <b>${p.toFixed(2)}%</b>`)}">
      ${pos === mode ? `<span class="v">${Math.round(p)}</span>` : ""}
      <div class="bar" style="height:${((p / max) * 100).toFixed(1)}%${pos >= dropFrom ? ";--c:var(--red)" : ""}"></div>
      <span class="x">${label}</span></div>`;
  }).join("");
  return `<div class="det">
    <dl>
      <dt>Projected</dt><dd>${t.xpts.toFixed(1)} pts</dd>
      <dt>80% range</dt><dd>${t.p10}–${t.p90} pts</dd>
      <dt>Most likely</dt><dd>${ordinal(mode)} (${pct(max)})</dd>
      <dt>Average finish</dt><dd>${t.xpos.toFixed(1)}</dd>
    </dl>
    <div class="segs${many ? " many" : ""}" role="img" aria-label="${esc(`${t.name}: chance of each finishing place`)}">${bars}</div>
    ${extra}
  </div>`;
}

/* ---------- Champions League extras ---------- */
function renderKnockouts(data) {
  const cols = [["r16", "Top 8"], ["round16", "Last 16"], ["quarterfinal", "Quarters"], ["semifinal", "Semis"], ["final", "Final"], ["title", "Win"]];
  const teams = [...data.teams].sort((a, b) => b.title - a.title || b.stages.final - a.stages.final).slice(0, 16);
  const value = (t, k) => (k in t.stages ? t.stages[k] : t[k]);
  const cell = (p, k) => {
    if (p <= 0) return `<td class="p off">–</td>`;
    if (k === "title") return `<td class="p lit">${num(p)}</td>`;
    const t = Math.min(1, Math.pow(p / 100, 0.7));
    return `<td class="p" style="color:color-mix(in srgb, var(--amber-t) ${Math.round(t * 100)}%, var(--dim))">${num(p)}</td>`;
  };
  $("ko-table").innerHTML = `<thead><tr><th class="rk l">#</th><th class="club l">Club</th>${cols.map(([, l]) => `<th>${l} %</th>`).join("")}</tr></thead>
    <tbody>${teams.map((t, i) => `<tr><td class="rk l">${String(i + 1).padStart(2, "0")}</td><td class="club l">${clubName(t.id, t.name)}</td>
      ${cols.map(([k]) => cell(value(t, k), k)).join("")}</tr>`).join("")}</tbody>`;
}

/* The bracket is drawn in two halves that meet at the final in the middle: the first semi-finalist's path runs
   left to right, the second's right to left. Every column shares one grid of B_ROWS rows, so each tie sits level
   with the two things that feed it; lines are drawn on top. Each half's play-off column holds 8 slots: every last-16
   tie is fed by one club straight from the league table and one play-off tie. */
const B_ROWS = 16;
const B_SUBS = { playoffs: "9th–24th play off" };
// shorter names for the bracket's narrow columns only; tips and every other view keep the full name
const B_SHORT = { "Atlético Madrid": "Atlético", "Atletico Madrid": "Atletico", "Bayern München": "Bayern", "Bayern Munchen": "Bayern", "Man United": "Man Utd", "Sporting CP": "Sporting",
  "Club Brugge": "Brugge", "Slovan Bratislava": "Slovan", "Real Sociedad": "Sociedad", "Eintracht Frankfurt": "Frankfurt",
  "Newcastle United": "Newcastle", "Nottingham Forest": "Forest", "Crystal Palace": "Palace", "Borussia Dortmund": "Dortmund" };
const bName = (name) => B_SHORT[name] || name;

function renderBracket(data) {
  const b = data.bracket;
  const byName = new Map(data.teams.map((t) => [t.name, t.id]));
  const champion = data.teams.find((t) => t.name === b.champion);
  const seeds = new Map((b.seeds || []).map((name, i) => [name, i + 1]));
  const key = (name, id) => String(id ?? byName.get(name) ?? name);
  const at = (row, span) => `style="grid-row:${row + 1} / span ${span}"`;
  const tieHtml = (tie, stage, pos) => {
    const side = (name, id) => {
      const win = name === tie.winner;
      return `<div class="tm ${win ? "win" : ""}" data-t="${esc(key(name, id))}"><span class="nm">${clubName(id ?? byName.get(name), bName(name), "inline")}</span><em>${win ? Math.round(tie.advance) + "%" : ""}</em></div>`;
    };
    // league-phase places live in the tip, which keeps the play-off rows narrow enough for both halves to fit
    const placed = (name) => (stage === "playoffs" && seeds.get(name) ? ` (${ordinal(seeds.get(name))})` : "");
    const tip = `${esc(tie.team1)}${placed(tie.team1)} v ${esc(tie.team2)}${placed(tie.team2)}<br>${clubName(tie.winner_id ?? byName.get(tie.winner), tie.winner, "inline")} go through in <b>${tie.advance.toFixed(1)}%</b> of simulations of this tie`;
    const team1 = tie.team1_id ?? byName.get(tie.team1);
    const team2 = tie.team2_id ?? byName.get(tie.team2);
    const subject = team1 && team2 ? askData({ kind: "cl_tie", stage, team1_id: team1, team2_id: team2, crest: team1,
      label: `${tie.team1} v ${tie.team2}`, detail: STAGES.find(([key]) => key === stage)[1], href: "#champions-league",
      suggestions: [`Why are ${tie.winner} favourites here?`, "How close is this tie?", "How was this pairing chosen?"] }) : "";
    return `<div class="tie" data-w="${esc(key(tie.winner, tie.winner_id))}" ${pos} data-tip="${esc(tip)}" ${subject}>${side(tie.team1, tie.team1_id)}${side(tie.team2, tie.team2_id)}</div>`;
  };
  // A club already in the last 16 from the league phase: a card with no tie, joined by a dashed line.
  const directHtml = (name, id, pos) => {
    const seed = seeds.get(name);
    return `<div class="tie direct" data-w="${esc(key(name, id))}" ${pos} data-tip="${esc(`${clubName(id ?? byName.get(name), name, "inline")} ${seed ? `finish <b>${ordinal(seed)}</b> and` : "finish in the top eight and"} skip the play-offs`)}">
      <div class="tm win" data-t="${esc(key(name, id))}"><span class="nm">${clubName(id ?? byName.get(name), bName(name), "inline")}</span></div></div>`;
  };
  const playoffs = b.stages.playoffs || [];
  const half = (list, side) => (side === "l" ? list.slice(0, Math.ceil(list.length / 2)) : list.slice(Math.ceil(list.length / 2)));
  const column = (stage, label, side, depth) => {
    let items;
    const round16 = half(b.stages.round16 || [], side);
    if (stage === "playoffs" && round16.length) {
      // Line each feeder up with the slot it fills: two per last-16 tie, in the order that tie lists its clubs.
      items = round16.flatMap((tie, i) => [[tie.team1, tie.team1_id], [tie.team2, tie.team2_id]].map(([name, id], k) => {
        const pos = at((2 * i + k) * 2, 2);
        const feeder = playoffs.find((p) => p.winner === name);
        return feeder ? tieHtml(feeder, stage, pos) : directHtml(name, id, pos);
      }));
    } else {
      const list = half(b.stages[stage] || [], side);
      const span = B_ROWS / Math.max(1, list.length);
      items = list.map((tie, i) => tieHtml(tie, stage, at(i * span, span)));
    }
    return `<div class="b-col ${side}" data-side="${side}" data-depth="${depth}"><h3>${label}<small>${B_SUBS[stage] || "&nbsp;"}</small></h3><div class="b-ties">${items.join("")}</div></div>`;
  };
  const rounds = STAGES.filter(([stage]) => stage !== "final");
  const left = rounds.map(([stage, label], depth) => column(stage, label, "l", depth)).join("");
  const right = rounds.map(([stage, label], depth) => column(stage, label, "r", depth)).reverse().join("");
  const final = (b.stages.final || [])[0];
  const champ = `<div class="champ" data-t="${esc(key(b.champion, b.champion_id ?? champion?.id))}"><div class="who-won">${clubName(b.champion_id ?? champion?.id, b.champion, "card")}</div>
    ${champion ? `<div class="sub">${pct(champion.title)} to win it</div>` : ""}</div>`;
  const centre = `<div class="b-col c" data-side="c" data-depth="${rounds.length}"><h3>Final<small>&nbsp;</small></h3><div class="b-ties">
    ${champ}${final ? tieHtml(final, "final", 'style="grid-row:8 / span 2"') : ""}</div></div>`;
  const el = $("bracket");
  el.innerHTML = `<svg class="b-lines" aria-hidden="true"></svg>${left}${centre}${right}`;
  $("bracket-note").innerHTML = `One likely path: the favourite wins every tie (the number is its chance); dashed cards go straight through from the top eight. Pairings are illustrative until the draw; hover a club to trace its run.`;
  drawBracketLines(el);
  bracketObserver.disconnect();
  bracketObserver.observe(el);
}

/* an elbow from each tie's winner to the slot it fills in the next round, from either side; a short rule from the
   final up to the winner */
function drawBracketLines(el) {
  const svg = el.querySelector(".b-lines");
  if (!svg) return;
  const box = el.getBoundingClientRect();
  const cols = [...el.querySelectorAll(".b-col")];
  const paths = [];
  for (const col of cols) {
    const depth = Number(col.dataset.depth), side = col.dataset.side;
    if (!depth) continue;
    const feeders = cols.filter((c) => Number(c.dataset.depth) === depth - 1 && (side === "c" || c.dataset.side === side))
      .flatMap((c) => [...c.querySelectorAll(".tie")]);
    for (const slot of col.querySelectorAll(".tie .tm")) {
      const from = feeders.find((tie) => tie.dataset.w === slot.dataset.t);
      if (!from) continue;
      const a = from.querySelector(`.tm[data-t="${CSS.escape(slot.dataset.t)}"]`).getBoundingClientRect();
      const r = from.getBoundingClientRect(), z = slot.getBoundingClientRect();
      const ltr = r.left < z.left;
      const x1 = (ltr ? r.right : r.left) - box.left, y1 = a.top + a.height / 2 - box.top;
      const x2 = (ltr ? z.left : z.right) - box.left, y2 = z.top + z.height / 2 - box.top;
      const xm = Math.round((x1 + x2) / 2) + 0.5;
      paths.push(`<path${from.classList.contains("direct") ? ' class="bye"' : ""} data-t="${esc(slot.dataset.t)}" d="M${x1} ${Math.round(y1) + 0.5}H${xm}V${Math.round(y2) + 0.5}H${x2}"/>`);
    }
  }
  const champ = el.querySelector(".champ"), final = el.querySelector(".b-col.c .tie");
  if (champ && final) {
    const c = champ.getBoundingClientRect(), f = final.getBoundingClientRect();
    const x = Math.round(f.left + f.width / 2 - box.left) + 0.5;
    paths.push(`<path data-t="${esc(champ.dataset.t)}" d="M${x} ${f.top - box.top}V${c.bottom - box.top}"/>`);
  }
  svg.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
  svg.innerHTML = paths.join("");
  const on = el.dataset.trace;
  if (on) traceTeam(el, on);
}
const bracketObserver = new ResizeObserver((entries) => entries.forEach((e) => drawBracketLines(e.target)));

/* light one club's run: its rows, its ties and the lines between them */
function traceTeam(el, t) {
  if (t) el.dataset.trace = t; else delete el.dataset.trace;
  el.querySelectorAll(".on").forEach((n) => n.classList.remove("on"));
  if (!t) return;
  el.querySelectorAll(`[data-t="${CSS.escape(t)}"]`).forEach((n) => {
    n.classList.add("on");
    n.closest(".tie")?.classList.add("on");
  });
}
const bracketEl = $("bracket");
bracketEl.addEventListener("pointerover", (e) => traceTeam(bracketEl, e.target.closest(".tm, .champ")?.dataset.t));
bracketEl.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") traceTeam(bracketEl, null); });
