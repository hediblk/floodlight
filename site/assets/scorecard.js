import { COMPS, LEAGUES, $, dec, esc, getJSON, setStatus, shortDate, signed, share, chips, boardTable } from "./core.js";
import { SERIES, watchChart, yGrid, linePath } from "./charts.js";

const OUTCOMES = ["Home win", "Draw", "Away win"];
const SPLIT = [["won", "won"], ["level", "level"], ["lost", "lost"], ["unknown"]];
const KINDS = [["draw", "Draws"], ["upset", "Upsets"], ["missed_draw_call", "Missed draw calls"]];
const LINE = { model: SERIES[0], frequency: SERIES[1], elo: SERIES[2] };
const NAME = { model: "Floodlight", frequency: "Prior frequency", elo: "Elo", market: "Bookmakers" };
const base = (row, key) => (key === "market" ? row.market : row.baselines[key]);
const priced = (card) => card.all.market?.n >= 300;
const sum = (xs) => xs.reduce((a, b) => a + b, 0);
const kindN = (x, k) => sum(Object.values(x.kinds[k].xg));

let data, competition = "all", cohort = "combined", CW = 600;
const load = async () => (data ||= await getJSON("scorecard.json"));

const delta = (row, key = "frequency") => {
  const b = base(row, key);
  if (!b?.n) return "–";
  const d = b.model.log_loss - b.log_loss;
  return `<span class="${d < 0 ? "sc-better" : ""}" title="Model minus ${key === "elo" ? NAME.elo : NAME[key].toLowerCase()}, same ${b.n} fixtures">${d < 0 ? "▲ " : ""}${signed(d, 3, true)}</span>`;
};

const xgCalled = (row) => {
  const kinds = Object.values(row.misses.kinds);
  const won = sum(kinds.map((k) => k.xg.won)), clear = won + sum(kinds.map((k) => k.xg.lost));
  return share(won, clear);
};

export function missLine(row) {
  const x = row.misses, up = x.kinds.upset.xg, upsets = kindN(x, "upset"), withXg = upsets - up.unknown, mdc = kindN(x, "missed_draw_call");
  return `Misses: ${kindN(x, "draw")} draws, ${upsets} upsets${mdc ? `, ${mdc} missed draw calls` : ""}`
    + (withXg ? `; the favourite won on chances in ${up.won} of ${withXg} upsets${withXg < upsets ? " with xG" : ""}.` : ".");
}

export async function renderScorecardTable(lens = "score") {
  const frame = $("m-scorecard");
  try {
    const card = await load();
    const rows = COMPS.filter((c) => card.competitions[c.slug]?.n).map((c) => [c.label, card.competitions[c.slug]]);
    if (!card.all.n) { frame.hidden = true; return; }
    frame.hidden = false;
    const xg = lens === "xg" && card.all.misses;
    $("m-called-note").textContent = xg ? "Called on xG: the favourite out-xG'd its opponent by more than 0.5; level games and games without xG are left out." : "";
    const market = priced(card);
    const line = (name, row, total = false) => `<tr${total ? ' class="total"' : ""}><td class="club l">${esc(name)}</td><td>${row.n}</td>
      <td class="lit">${dec(row.model.log_loss, 3)}</td><td>${delta(row)}</td>${market ? `<td>${delta(row, "market")}</td>` : ""}
      <td>${xg ? xgCalled(row) : share(row.called, row.n)}</td></tr>`;
    $("m-published").textContent = `${card.all.n_published} published before kickoff, ${card.all.n - card.all.n_published} reconstructed.`;
    $("m-record-table").innerHTML = `<thead><tr><th class="club l">Competition</th><th>Played</th><th>Log loss</th><th>vs <a href="#model/benchmarks">historical rates</a></th>${market ? '<th>vs <a href="#model/benchmarks">bookmakers</a></th>' : ""}<th>${xg ? "Called on xG" : "Called"}</th></tr></thead>
      <tbody>${rows.map(([n, r]) => line(n, r)).join("")}${line("All", card.all, true)}</tbody>`;
    $("m-misses").hidden = !card.all.misses;
    if (card.all.misses) $("m-misses").innerHTML = `${esc(missLine(card.all))} <a href="#model/misses">How we miss →</a>`;
  } catch { frame.hidden = true; }
}

const scSvg = (label, body) => `<svg viewBox="0 0 ${CW} 280" role="img" aria-label="${esc(label)}">${body}</svg>`;
const scPad = { l: 55, r: 35, t: 25, b: 45 };

function reliability(row) {
  const x = (p) => 55 + p * (CW - 90), y = (p) => 235 - p * 210, ticks = [0, 0.2, 0.4, 0.6, 0.8, 1];
  const bins = row.calibration.filter((b) => b.n), max = Math.max(1, ...bins.map((b) => b.n));
  const body = yGrid({ W: CW, pad: scPad, y, ticks, fmt: (p) => `${Math.round(p * 100)}%`, cls: "sc-grid", tickCls: "", offset: 9 })
    + ticks.map((p) => `<line class="sc-grid" x1="${x(p)}" x2="${x(p)}" y1="25" y2="235"/><text x="${x(p)}" y="265" text-anchor="middle">${Math.round(p * 100)}%</text>`).join("")
    + `<path class="sc-diagonal" d="M${x(0)},${y(0)} L${x(1)},${y(1)}"/>`
    + bins.map((b) => `<circle class="sc-dot" cx="${x(b.probability)}" cy="${y(b.observed)}" r="${3 + 9 * Math.sqrt(b.n / max)}"><title>Forecast ${dec(100 * b.probability, 1)}%; observed ${dec(100 * b.observed, 1)}%; ${b.n} outcome probabilities</title></circle>`).join("");
  return `<h3>Calibration</h3>${scSvg("Reliability: forecast probability horizontally, observed frequency vertically", body)}
    <p class="note">Forecast chance against how often it happened; dots on the diagonal are well calibrated. Dot size = count.</p>
    <details><summary>Calibration counts</summary>${boardTable(["Bin", "Count", "Forecast", "Observed"], row.calibration.map((b) => [`${Math.round(b.lo * 100)}–${Math.round(b.hi * 100)}%`, b.n, b.n ? `${dec(100 * b.probability, 1)}%` : "–", b.n ? `${dec(100 * b.observed, 1)}%` : "–"]))}</details>`;
}

function rolling(row) {
  const series = row.weekly, keys = ["model", "frequency", "elo"].filter((k) => series.some((p) => p[k].n));
  const vals = series.flatMap((p) => keys.map((k) => p[k].log_loss).filter((v) => v != null));
  const low = Math.floor(Math.min(...vals) * 10) / 10 - 0.1, high = Math.ceil(Math.max(...vals) * 10) / 10 + 0.1;
  const x = (i) => 55 + (i / Math.max(1, series.length - 1)) * (CW - 90), y = (v) => 235 - ((v - low) / (high - low)) * 210;
  const ticks = Array.from({ length: 5 }, (_, i) => low + ((high - low) * i) / 4);
  const body = yGrid({ W: CW, pad: scPad, y, ticks, fmt: (v) => dec(v, 2), cls: "sc-grid", tickCls: "", offset: 9 })
    + keys.map((k) => `<path class="sc-path" data-s="${k}" style="stroke:${LINE[k]}" d="${linePath(series.map((_, i) => i), series.map((p) => (p[k].n ? p[k].log_loss : null)), x, y, false)[0]}"/>`).join("")
    + series.filter((_, i) => i === 0 || i === series.length - 1 || i % Math.ceil(series.length / 4) === 0)
      .map((p) => `<text x="${x(series.indexOf(p))}" y="265" text-anchor="middle">${esc(p.week.slice(5))}</text>`).join("");
  const key = `<div class="key">${keys.map((k) => `<span class="k-item" data-s="${k}"><i class="sw" style="background:${LINE[k]}"></i>${NAME[k]}</span>`).join("")}</div>`;
  return `<div data-series><h3>Cumulative log loss</h3>${key}${scSvg(`Cumulative mean log loss by Monday week: ${keys.map((k) => NAME[k]).join(", ")}`, body)}</div>
    <details><summary>Weekly scores and counts</summary>${boardTable(["Monday week", ...keys.map((k) => `${k === "frequency" ? "Prior frequency" : k} · n`)], series.map((p) => [p.week, ...keys.map((k) => `${dec(p[k].log_loss, 3)} · ${p[k].n}`)]))}</details>`;
}

function misses(row) {
  const x = row.misses;
  if (!x || !row.n) return "";
  const n = row.n, called = kindN(x, "called"), missed = n - called;
  const unknown = sum(Object.values(x.kinds).map((k) => k.xg.unknown));
  const coverage = unknown === n ? "None of these games has xG, so misses can't be split by chances." : `xG covers ${n - unknown} of ${n} games.`;
  const calls = x.confusion.map(sum);
  const board = `${boardTable(["Called ↓", ...OUTCOMES, "Calls"], x.confusion.map((r, i) =>
    `<tr><td class="l">${OUTCOMES[i]}</td>${r.map((v, j) => `<td class="${i === j && v ? "lit" : ""}">${calls[i] ? `${v} <small>${share(v, calls[i])}</small>` : "–"}</td>`).join("")}<td class="b">${calls[i]}</td></tr>`), { cls: "sc-confusion", leftFirst: true, raw: true })}`;
  const shownKinds = KINDS.filter(([k]) => k !== "missed_draw_call" || kindN(x, k));
  const split = `<div class="key"><span><i class="sc-k won"></i>Favourite won on chances</span><span><i class="sc-k level"></i>Level, within 0.5 xG</span><span><i class="sc-k lost"></i>Favourite lost on chances</span><span><i class="sc-k unknown"></i>No xG</span></div>
    ${shownKinds.map(([key, label]) => {
      const k = x.kinds[key].xg, total = kindN(x, key), shown = SPLIT.filter(([s]) => k[s]);
      return `<div class="sc-split-row"><span class="sc-split-lbl"><b>${total}</b> ${label}</span>
        <span class="sc-split-bar" aria-hidden="true">${shown.map(([s]) => `<i class="${s}" style="width:${((100 * k[s]) / Math.max(1, missed)).toFixed(1)}%"></i>`).join("")}</span>
        <span class="note">${[total - k.unknown ? `On chances: ${shown.filter(([s]) => s !== "unknown").map(([s, word]) => `${word} ${k[s]}`).join(" · ")}` : "", k.unknown ? `${k.unknown} without xG` : ""].filter(Boolean).join(" · ")}</span></div>`;
    }).join("")}
    <p class="note">${esc(coverage)}</p>`;
  const counts = boardTable(["Outcome", "Called", "Expected", "Actual", "Actual − expected"], OUTCOMES.map((o, i) => [o, calls[i], dec(x.outcomes.expected[i], 1), x.outcomes.actual[i], signed(x.outcomes.actual[i] - x.outcomes.expected[i], 1, true)]), { leftFirst: true });
  const g = x.goals;
  const goals = g.team_games
    ? `<p class="sc-line">Goals per team-game, over the ${g.team_games / 2} games with xG: <b>${dec(g.predicted, 2)}</b> expected before kickoff, <b>${dec(g.goals, 2)}</b> scored, <b>${dec(g.xg, 2)}</b> xG. Mean absolute error <b>${dec(g.mae_goals, 2)}</b> against goals and <b>${dec(g.mae_xg, 2)}</b> against xG.</p>`
    : `<p class="note">No games with xG here, so no goals line.</p>`;
  const scored = Object.entries(x.xg_scored).filter(([, s]) => s.n);
  const diagnostic = scored.length ? `<h4>Diagnostic · xG-scored log loss</h4>
    ${boardTable(["Forecast", "Games", "Log loss · result", "xG-scored"], scored.map(([k, s]) => [NAME[k], s.n, dec(s.real_log_loss, 3), dec(s.log_loss, 3)]), { leftFirst: true })}
    <p class="note">Scores the same forecasts against the xG-based chances instead of the result. A diagnostic only: it never tunes the model.</p>` : "";
  return `<h3>How we miss</h3>
    <p class="sc-line"><b>${called}</b> of ${n} calls came true (${share(called, n)}). Of the <b>${missed}</b> misses: ${shownKinds.map(([k, label]) => `<b>${kindN(x, k)}</b> ${label.toLowerCase()}`).join(", ").replace(/, ([^,]*)$/, " and $1")}.</p>
    <div class="sc-pair"><div><h4>Called against result</h4>${board}<h4>Expected against actual</h4>${counts}<p class="note">Expected = sum of each game's chance. Draws are often expected but rarely the single likeliest outcome, so rarely called.</p></div>
    <div><h4>The misses, by chances</h4>${split}<h4>Goals</h4>${goals}</div></div>${diagnostic}`;
}

function renderTrackRecord() {
  const entry = competition === "all" ? data.all : data.competitions[competition];
  const row = cohort === "combined" ? entry : entry[cohort];
  const cohorts = ["combined", "published", "reconstructed"];
  $("sc-cohorts").innerHTML = chips(cohorts.map((k) => [k, k[0].toUpperCase() + k.slice(1), k === "combined" ? entry.n : entry[k].n]), cohort, "cohort");
  $("sc-summary").innerHTML = boardTable(["Forecasts", "n", "Log loss", "Brier", "RPS", "Called", "Exact score", "Avg chance given"], cohorts.map((k) => {
    const r = k === "combined" ? entry : entry[k];
    return [k, r.n, dec(r.model.log_loss, 3), dec(r.model.brier, 3), dec(r.model.rps, 3), share(r.called, r.n), share(r.exact, r.n), r.n ? `${dec(r.avg_chance_given * 100, 1)}%` : "–"];
  }));
  CW = Math.round(Math.max(300, parseFloat(getComputedStyle($("sc-charts")).gridTemplateColumns) || 600));
  $("sc-charts").innerHTML = row.n ? `<div>${reliability(row)}</div><div>${rolling(row)}</div>` : `<p class="note">No ${cohort} forecasts have finished yet.</p>`;
  $("misses").innerHTML = misses(row);
  const sources = competition === "all" ? [...Object.entries(data.competitions), ["all", data.all]] : [[competition, entry]];
  const market = priced(data);
  const versus = (r, key) => {
    const b = base(r, key);
    return b?.n ? [dec(b.log_loss, 3), `${delta(r, key)}${b.n < r.n ? ` <small>on ${b.n}</small>` : ""}`] : ["–", "–"];
  };
  const prior = (b) => b?.p ? `${b.p.map((p) => `${Math.round(100 * p)}%`).join(" · ")} <small>${b.n} games</small>` : b ? `${b.seasons.length} of 5 seasons loaded` : "–";
  $("sc-baselines").innerHTML = boardTable(
    ["Competition", "Games", "Floodlight", "Prior frequency", "Gap", "Elo", "Gap", ...(market ? ["Bookmakers", "Gap"] : []), 'Prior shares <small>home · draw · away</small>'],
    sources.map(([slug, r]) => {
      const sel = cohort === "combined" ? r : r[cohort];
      const vals = [sel.n, dec(sel.model.log_loss, 3), ...versus(sel, "frequency"), ...versus(sel, "elo"), ...(market ? versus(sel, "market") : [])];
      return `<tr${slug === "all" ? ' class="total"' : ""}><td class="l">${slug === "all" ? "All" : esc(COMPS.find((c) => c.slug === slug).label)}</td>${vals.map((v) => `<td>${v}</td>`).join("")}<td class="l">${slug === "all" ? "" : prior(r.frequency_baseline)}</td></tr>`;
    }), { cls: "sc-vs", leftFirst: true, raw: true });
  $("sc-counts").textContent = "Lower is better for log loss, Brier and RPS.";
}

export async function showTrackRecord() {
  const frame = $("scorecard");
  try {
    await load();
    frame.hidden = !Object.keys(data.competitions).length;
    if (frame.hidden) return;
    $("sc-competition").innerHTML = `<option value="all">All competitions</option>${COMPS.filter((c) => data.competitions[c.slug]).map((c) => `<option value="${c.slug}">${esc(c.label)}</option>`).join("")}`;
    $("sc-competition").value = competition;
    renderTrackRecord();
  } catch { frame.hidden = true; }
}

export async function showModel(section) {
  document.title = "The model · Floodlight";
  try {
    const clubs = await getJSON("clubs.json");
    setStatus(clubs.generated_at);
    $("c-factors").innerHTML = LEAGUES.map((l) => `${esc(l.label)} <b>${dec(clubs.league_averages[l.slug])}</b>`).join(" · ");
    $("c-pool").textContent = `${clubs.scale.clubs} clubs in ${clubs.scale.leagues} European top flights`;
  } catch { $("c-factors").textContent = "unavailable right now"; }
  await showTrackRecord();
  if (section) $(section)?.scrollIntoView();
}

$("sc-competition").addEventListener("change", (e) => { competition = e.target.value; renderTrackRecord(); });
$("sc-cohorts").addEventListener("click", (e) => { const b = e.target.closest("[data-cohort]"); if (b) { cohort = b.dataset.cohort; renderTrackRecord(); } });
watchChart(() => { if (data && !$("scorecard").hidden && $("scorecard").offsetParent) renderTrackRecord(); }, null);

const forecastedResult = (m, lp) => m.status === "FINISHED" && Array.isArray(m.score) && m.score.length === 2
  && Array.isArray(m.p) && m.p.length === 3 && m.p.every(Number.isFinite) && (!lp || m.stage === "LEAGUE_STAGE");

export function pointsForClub(matches, clubId, leaguePhaseOnly = false) {
  const rows = matches.filter((m) => forecastedResult(m, leaguePhaseOnly) && (m.home_id === clubId || m.away_id === clubId))
    .sort((a, b) => a.kickoff.localeCompare(b.kickoff));
  let actual = 0, expected = 0;
  const games = rows.map((match) => {
    const isHome = match.home_id === clubId, [hg, ag] = match.score;
    const a = hg === ag ? 1 : (hg > ag) === isHome ? 3 : 0, e = match.p[1] + 3 * match.p[isHome ? 0 : 2];
    actual += a; expected += e;
    return { match, isHome, actual: a, expected: e, actualTotal: actual, expectedTotal: expected };
  });
  return { games, n: games.length, published: games.filter((g) => g.match.published === true).length, actual, expected, delta: actual - expected };
}

export function pointsByClub(matches, leaguePhaseOnly = false) {
  const ids = new Set(matches.flatMap((m) => [m.home_id, m.away_id]).filter((id) => id != null));
  return new Map([...ids].map((id) => [id, pointsForClub(matches, id, leaguePhaseOnly)]));
}

export function pointsComparison(club, matches, leaguePhaseOnly = false, frameWidth = 720) {
  const stats = pointsForClub(matches, club.id, leaguePhaseOnly);
  if (!stats.n) return '<p class="note">No finished games with forecasts yet. <b>0</b> published forecasts.</p>';
  const W = Math.round(Math.max(300, frameWidth || 720)), H = W < 480 ? 200 : 240, pad = { l: 36, r: 14, t: 12, b: 30 };
  const max = Math.max(1, Math.ceil(Math.max(...stats.games.map((g) => Math.max(g.actualTotal, g.expectedTotal)))));
  const x = (i) => pad.l + (i / stats.n) * (W - pad.l - pad.r), y = (v) => H - pad.b - (v / max) * (H - pad.t - pad.b);
  const pts = (k) => [{ [k]: 0 }, ...stats.games].map((g, i) => `${i ? "L" : "M"}${x(i)},${y(g[k] ?? 0)}`).join(" ");
  const grid = yGrid({ W, pad, y, ticks: [...new Set([0, Math.ceil(max / 2), max])], fmt: (v) => v });
  const rows = stats.games.map((g, i) => `<tr><td>${i + 1}</td><td>${shortDate(g.match.kickoff)}</td><td class="l">${esc(g.isHome ? g.match.away : g.match.home)}</td><td>${g.actual === 3 ? "Win" : g.actual === 1 ? "Draw" : "Loss"}</td><td>${g.actualTotal}</td><td>${dec(g.expectedTotal, 1)}</td><td class="l">${g.match.published === true ? "Published before kickoff" : "Reconstructed before match day"}</td></tr>`);
  return `<p class="lead">${esc(`${club.name} have ${stats.actual} point${stats.actual === 1 ? "" : "s"} from games the model expected to yield ${dec(stats.expected, 1)} (${signed(stats.delta, 1, true)}).`)}</p>
    <p class="note pm-source">${stats.published} of ${stats.n} published before kickoff, ${stats.n - stats.published} reconstructed.${leaguePhaseOnly ? " Champions League points cover the league phase." : ""}</p>
    <figure class="pm-chart" data-series>
      <div class="key"><span class="k-item" data-s="0"><i class="sw" style="background:var(--amber)"></i>Actual points</span><span class="k-item" data-s="1"><i class="sw" style="background:var(--series-2)"></i>Model-expected points</span></div>
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`${club.name}: cumulative actual and model-expected points across ${stats.n} finished games with forecasts`)}">
        ${grid}<path class="expected" data-s="1" d="${pts("expectedTotal")}"/><path class="actual" data-s="0" d="${pts("actualTotal")}"/>
        <text class="tick" x="${pad.l}" y="${H - 6}">Start</text><text class="tick" x="${W - pad.r}" y="${H - 6}" text-anchor="end">Game ${stats.n}</text></svg></figure>
    <details class="pm-list"><summary>Game-by-game points and forecast origin</summary>${boardTable(["Game", "Date", '<span class="l">Opponent</span>', "Result", "Actual pts", "Model pts", "Forecast"], rows, { raw: true })}</details>`;
}

function xgWindow(games) {
  const cov = games.filter((m) => Array.isArray(m.xg) && m.xg.length === 2 && m.xg.every(Number.isFinite));
  if (!cov.length) return { n: 0, total: games.length, for: null, against: null, difference: null };
  const f = sum(cov.map((m) => m.xg[m.isHome ? 0 : 1])) / cov.length, a = sum(cov.map((m) => m.xg[m.isHome ? 1 : 0])) / cov.length;
  return { n: cov.length, total: games.length, for: f, against: a, difference: f - a };
}

export function rollingXg(club, matches, frameWidth = 600) {
  const played = matches.filter((m) => m.status === "FINISHED" && Array.isArray(m.score)).sort((a, b) => a.kickoff.localeCompare(b.kickoff));
  const cells = [5, 10].map((size) => {
    const w = xgWindow(played.slice(-size));
    return `<tr><td class="l" aria-label="Last ${size}, xG coverage ${w.n} of ${w.total} games">Last ${size}${w.n < w.total ? ` <small>xG for ${w.n} of ${w.total}</small>` : ""}</td><td>${dec(w.for, 2)}</td><td>${dec(w.against, 2)}</td><td>${w.difference == null ? "–" : signed(w.difference, 1, true)}</td></tr>`;
  });
  const rolling = played.map((_, i) => {
    const s = xgWindow(played.slice(Math.max(0, i - 4), i + 1));
    return s.difference == null ? null : { game: i + 1, ...s };
  });
  const avail = rolling.filter(Boolean);
  let chart = "";
  if (avail.length) {
    const W = Math.round(Math.max(300, frameWidth || 600)), H = 112, pad = { l: 8, r: 8, t: 8, b: 22 };
    const range = Math.max(0.1, ...avail.map((v) => Math.abs(v.difference))) * 1.1;
    const x = (g) => pad.l + ((g - 1) / Math.max(1, rolling.length - 1)) * (W - pad.l - pad.r);
    const y = (v) => pad.t + ((range - v) / (range * 2)) * (H - pad.t - pad.b);
    const [d] = linePath(rolling.map((_, i) => i + 1), rolling.map((v) => v?.difference ?? null), x, y, false);
    const dots = avail.map((v) => `<circle cx="${x(v.game)}" cy="${y(v.difference)}" r="2.5"/>`).join("");
    chart = `<figure class="pm-spark"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`${club.name}: five-game rolling xG difference, ${avail.length} windows with xG`)}">
      <line class="zero" x1="${pad.l}" x2="${W - pad.r}" y1="${y(0)}" y2="${y(0)}"/><g class="line">${d ? `<path d="${d}"/>` : ""}${dots}</g>
      <text class="tick" x="${pad.l}" y="${H - 5}">Game 1</text>${rolling.length > 1 ? `<text class="tick" x="${W - pad.r}" y="${H - 5}" text-anchor="end">Game ${rolling.length}</text>` : ""}</svg><figcaption class="note">Five-game xG difference. Dashed line: zero.</figcaption></figure>`;
  }
  const detail = avail.length ? `<details class="pm-list"><summary>Five-game rolling xG values</summary>${boardTable(["After game", "Difference / game", "Coverage"], avail.map((v) => [v.game, signed(v.difference, 1, true), `${v.n} of ${v.total} games`]))}</details>` : "";
  return `<h3 class="sub">Rolling xG</h3>${boardTable(["Window", "xG for", "xG against", "Difference"], cells, { cls: "stats pm-xg-table", leftFirst: true, raw: true })}${avail.length ? "" : '<p class="note">No xG for these games yet.</p>'}${chart}${detail}`;
}
