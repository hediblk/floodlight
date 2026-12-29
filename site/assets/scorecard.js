import { COMPS, LEAGUES, $, dec, esc, forecastPages, getJSON, setStatus, shortDate, sidePair, signed, share, chips, boardTable, utcDate, tipText } from "./core.js";
import { SERIES, calibrationChart, lineChart, niceAxis, timeSeriesChart, watchChart } from "./charts.js";

const OUTCOMES = ["Home win", "Draw", "Away win"];
const SPLIT = [["won", "won"], ["level", "level"], ["lost", "lost"], ["unknown"]];
const KINDS = [["draw", "Draws"], ["upset", "Upsets"], ["missed_draw_call", "Missed draw calls"]];
const LINE = { model: SERIES[0], frequency: SERIES[1], elo: SERIES[2] };
const NAME = { model: "Floodlight", frequency: "Historical rates", elo: "Elo", market: "Bookmakers" };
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
  return `<span class="${d < 0 ? "sc-better" : ""}" ${tipText(`Floodlight minus ${NAME[key]}, over the same ${b.n} games`)}>${signed(d, 3, true)}</span>${b.n < row.n ? ` <small>on ${b.n}</small>` : ""}`;
};

const xgCalled = (row) => {
  const kinds = Object.values(row.misses.kinds);
  const won = sum(kinds.map((k) => k.xg.won)), clear = won + sum(kinds.map((k) => k.xg.lost));
  return share(won, clear);
};

export function missLine(row) {
  const x = row.misses, up = x.kinds.upset.xg, upsets = kindN(x, "upset"), withXg = upsets - up.unknown, mdc = kindN(x, "missed_draw_call");
  return `${kindN(x, "draw")} draws, ${upsets} upsets${mdc ? `, ${mdc} missed draw calls` : ""}`
    + (withXg ? ` · favourite led on xG in ${up.won} of ${withXg} upsets${withXg < upsets ? " with xG" : ""}.` : ".");
}

export async function renderScorecardTable(lens = "score") {
  const frame = $("m-scorecard");
  try {
    const card = await load();
    const rows = COMPS.filter((c) => card.competitions[c.slug]?.n).map((c) => [c.label, card.competitions[c.slug]]);
    if (!card.all.n) { frame.hidden = true; return; }
    frame.hidden = false;
    const xg = lens === "xg" && card.all.misses;
    $("m-called-note").textContent = xg ? "Called on xG requires a lead over 0.5. Excludes level and missing xG." : "";
    const market = priced(card);
    const line = (name, row, total = false) => `<tr${total ? ' class="total"' : ""}><td class="club l">${esc(name)}</td><td>${row.n}</td>
      <td class="lit">${dec(row.model.log_loss, 3)}</td><td>${delta(row)}</td>${market ? `<td>${delta(row, "market")}</td>` : ""}
      <td>${xg ? xgCalled(row) : share(row.called, row.n)}</td></tr>`;
    $("m-published").textContent = `${card.all.n_published} published · ${card.all.n - card.all.n_published} reconstructed`;
    $("m-record-table").innerHTML = `<thead><tr><th class="club l">Competition</th><th>Played</th><th>Log loss</th><th>vs <a href="#model/benchmarks">historical rates</a></th>${market ? '<th>vs <a href="#model/benchmarks">bookmakers</a></th>' : ""}<th>${xg ? "Called on xG" : "Called"}</th></tr></thead>
      <tbody>${rows.map(([n, r]) => line(n, r)).join("")}${line("All", card.all, true)}</tbody>`;
    $("m-misses").hidden = !card.all.misses;
    if (card.all.misses) $("m-misses").innerHTML = `${esc(missLine(card.all))} <a href="#model/misses">How we miss →</a>`;
  } catch { frame.hidden = true; }
}

function reliability(row) {
  return `<h3>Calibration</h3>${calibrationChart(row.calibration, CW, 280)}
    <p class="note">Dashed line · perfect calibration. Larger dots cover more forecasts.</p>
    <details><summary>Every bin</summary>${boardTable(["Chance", "Forecasts", "Average", "Happened"], row.calibration.map((b) => [`${Math.round(b.lo * 100)}–${Math.round(b.hi * 100)}%`, b.n, b.n ? `${dec(100 * b.probability, 1)}%` : "–", b.n ? `${dec(100 * b.observed, 1)}%` : "–"]), { leftFirst: true })}</details>`;
}

function rolling(row) {
  const weeks = row.weekly, keys = ["model", "frequency", "elo"].filter((k) => weeks.some((p) => p[k].n)), phone = CW < 480;
  const series = keys.map((k) => ({ id: k, label: NAME[k], values: weeks.map((p) => (p[k].n ? p[k].log_loss : null)) }));
  const vals = series.flatMap((s) => s.values).filter((v) => v != null);
  return `<div data-series><h3>Log loss so far</h3>${timeSeriesChart({
    dates: weeks.map((p) => p.week), series, W: CW, H: 280, ...niceAxis(Math.min(...vals), Math.max(...vals)), fmt: (v) => dec(v, 2), formatEnd: (v) => dec(v, 3),
    ends: !phone, legend: phone, colors: keys.map((k) => LINE[k]), aria: `Mean log loss since the start of the season, by week: ${keys.map((k) => NAME[k]).join(", ")}`,
  })}</div><p class="note">Lower is better.</p>
    <details><summary>Every week</summary>${boardTable(["Week of", ...keys.map((k) => `${NAME[k]} <small>games</small>`)], weeks.map((p) => [utcDate(p.week), ...keys.map((k) => `${dec(p[k].log_loss, 3)} <small>${p[k].n}</small>`)]), { leftFirst: true })}</details>`;
}

function misses(row) {
  const x = row.misses;
  if (!x || !row.n) return "";
  const n = row.n, called = kindN(x, "called"), missed = n - called;
  const unknown = sum(Object.values(x.kinds).map((k) => k.xg.unknown));
  const coverage = unknown === n ? "None of these games has xG, so misses can't be split by chances." : `xG covers ${n - unknown} of ${n} games.`;
  const calls = x.confusion.map(sum);
  const board = `${boardTable(["Called", ...OUTCOMES, "Calls"], x.confusion.map((r, i) =>
    `<tr><td class="l">${OUTCOMES[i]}</td>${r.map((v, j) => `<td class="${i === j && v ? "lit" : ""}">${calls[i] ? `${v} <small>${share(v, calls[i])}</small>` : "–"}</td>`).join("")}<td class="b">${calls[i]}</td></tr>`), { cls: "sc-confusion", leftFirst: true, raw: true })}`;
  const shownKinds = KINDS.filter(([k]) => k !== "missed_draw_call" || kindN(x, k));
  const split = `<div class="key"><span><i class="sc-k won"></i>Favourite won on chances</span><span><i class="sc-k level"></i>Level, within 0.5 xG</span><span><i class="sc-k lost"></i>Favourite lost on chances</span><span><i class="sc-k unknown"></i>No xG</span></div>
    ${shownKinds.map(([key, label]) => {
      const k = x.kinds[key].xg, total = kindN(x, key), shown = SPLIT.filter(([s]) => k[s]);
      return `<div class="sc-split-row"><span class="sc-split-lbl"><b>${total}</b> ${label}</span>
        <span class="sc-split-bar" aria-hidden="true">${shown.map(([s]) => `<i class="${s}" ${tipText(`${k[s]} of ${missed} misses · ${share(k[s], missed)}`)} style="width:${((100 * k[s]) / Math.max(1, missed)).toFixed(1)}%"></i>`).join("")}</span>
        <span class="note">${[total - k.unknown ? `${shown.filter(([s]) => s !== "unknown").map(([s, word]) => `${word} ${k[s]}`).join(" · ")}` : "", k.unknown ? `${k.unknown} without xG` : ""].filter(Boolean).join(" · ")}</span></div>`;
    }).join("")}
    <p class="note">${esc(coverage)}</p>`;
  const counts = boardTable(["Outcome", "Called", "Expected", "Actual", "Actual − expected"], OUTCOMES.map((o, i) => [o, calls[i], dec(x.outcomes.expected[i], 1), x.outcomes.actual[i], signed(x.outcomes.actual[i] - x.outcomes.expected[i], 1, true)]), { leftFirst: true });
  const g = x.goals;
  const goals = g.team_games
    ? boardTable(["Per team · " + g.team_games / 2 + " games with xG", "Average", "Mean absolute error"], [
      ["Forecast", dec(g.predicted, 2), "–"], ["Goals", dec(g.goals, 2), dec(g.mae_goals, 2)], ["xG", dec(g.xg, 2), dec(g.mae_xg, 2)],
    ], { leftFirst: true })
    : `<p class="note">No games with xG.</p>`;
  const scored = Object.entries(x.xg_scored).filter(([, s]) => s.n);
  const diagnostic = scored.length ? `<h4>Diagnostic · xG-scored log loss</h4>
    ${boardTable(["Forecast", "Games", "Log loss · result", "xG-scored"], scored.map(([k, s]) => [NAME[k], s.n, dec(s.real_log_loss, 3), dec(s.log_loss, 3)]), { leftFirst: true })}
    <p class="note">Uses chances from match xG. This score never tunes the model.</p>` : "";
  return `<h3>How we miss</h3>
    <p class="sc-line">Called <b>${called} of ${n}</b> (${share(called, n)}) · missed <b>${missed}</b></p>
    <div class="sc-pair"><div><h4>Called against result</h4>${board}<h4>Expected against actual</h4>${counts}<p class="note">Expected counts add up each game’s chances. Called counts only the likeliest outcome.</p></div>
    <div><h4>The misses, by chances</h4>${split}<h4>Goals</h4>${goals}</div></div>${diagnostic}`;
}

function renderTrackRecord() {
  const entry = competition === "all" ? data.all : data.competitions[competition];
  const row = cohort === "combined" ? entry : entry[cohort];
  const cohorts = ["combined", "published", "reconstructed"];
  $("sc-cohorts").innerHTML = chips(cohorts.map((k) => [k, k[0].toUpperCase() + k.slice(1), k === "combined" ? entry.n : entry[k].n]), cohort, "cohort");
  $("sc-summary").innerHTML = boardTable(["Forecasts", "Games", "Log loss", "Brier", "RPS", "Called", "Exact score", "Avg chance given"], cohorts.map((k) => {
    const r = k === "combined" ? entry : entry[k];
    return [k[0].toUpperCase() + k.slice(1), r.n, dec(r.model.log_loss, 3), dec(r.model.brier, 3), dec(r.model.rps, 3), share(r.called, r.n), share(r.exact, r.n), r.n ? `${dec(r.avg_chance_given * 100, 1)}%` : "–"];
  }), { leftFirst: true });
  CW = Math.round(Math.max(300, parseFloat(getComputedStyle($("sc-charts")).gridTemplateColumns) || 600));
  $("sc-charts").innerHTML = row.n ? `<div>${reliability(row)}</div><div>${rolling(row)}</div>` : `<p class="note">No ${cohort} forecasts have finished yet.</p>`;
  $("misses").innerHTML = misses(row);
  const sources = competition === "all" ? [...Object.entries(data.competitions), ["all", data.all]] : [[competition, entry]];
  const market = priced(data);
  const versus = (r, key) => {
    const b = base(r, key);
    return b?.n ? [dec(b.log_loss, 3), delta(r, key)] : ["–", "–"];
  };
  const prior = (b) => b?.p ? `${b.p.map((p) => `${Math.round(100 * p)}%`).join(" · ")} <small>${b.n} games</small>` : b ? `${b.seasons.length} of 5 seasons loaded` : "–";
  $("sc-baselines").innerHTML = boardTable(
    ["Competition", "Games", "Floodlight", "Historical rates", "Gap", "Elo", "Gap", ...(market ? ["Bookmakers", "Gap"] : []), 'Historical rates <small>home · draw · away</small>'],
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
  document.title = forecastPages.model?.title || "How Floodlight forecasts football matches and tables";
  $("model-legend").innerHTML = "<h1>How the model works</h1>";
  try {
    const clubs = await getJSON("clubs.json");
    if ($("view-model").hidden) return;
    setStatus(clubs.generated_at);
    $("c-factors").innerHTML = LEAGUES.map((l) => `${esc(l.label)} <b>${dec(clubs.league_averages[l.slug])}</b>`).join(" · ");
    $("c-pool").textContent = `${clubs.scale.clubs} clubs in ${clubs.scale.leagues} European top flights`;
  } catch {
    if (!$("view-model").hidden) setStatus(null);
    $("c-factors").textContent = "unavailable right now";
  }
  await showTrackRecord();
  if (section && !$("view-model").hidden) $(section)?.scrollIntoView();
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
  const W = Math.round(Math.max(300, frameWidth || 720)), phone = W < 480, runs = (k) => [0, ...stats.games.map((g) => g[k])];
  const chart = lineChart({
    xs: runs("actualTotal").map((_, i) => i), W, H: phone ? 200 : 240, ends: !phone, legend: phone, colors: SERIES,
    series: [{ id: "actual", label: "Points", values: runs("actualTotal") }, { id: "expected", label: "Expected", values: runs("expectedTotal") }],
    ...niceAxis(0, Math.max(stats.actual, stats.expected)), formatEnd: (v) => dec(v, Number.isInteger(v) ? 0 : 1),
    xTicks: [[0, "Start"], ...stats.games.map((_, i) => [i + 1, `Game ${i + 1}`]).filter(([n]) => n % 5 === 0)],
    tipHead: (i) => { const g = stats.games[i - 1]; return g ? `${g.isHome ? "v" : "at"} ${esc(g.isHome ? g.match.away : g.match.home)} ${sidePair(g.match.score, g.isHome).join("–")}` : "Start"; },
    aria: `${club.name}: points won and points expected across ${stats.n} finished games with forecasts`,
  });
  const rows = stats.games.map((g, i) => `<tr><td>${i + 1}</td><td>${shortDate(g.match.kickoff)}</td><td class="l">${esc(g.isHome ? g.match.away : g.match.home)}</td><td>${g.actual === 3 ? "Win" : g.actual === 1 ? "Draw" : "Loss"}</td><td>${g.actualTotal}</td><td>${dec(g.expectedTotal, 1)}</td><td class="l">${g.match.published === true ? "Published before kickoff" : "Reconstructed before match day"}</td></tr>`);
  return `<p class="lead">${esc(`${club.name} have ${stats.actual} point${stats.actual === 1 ? "" : "s"} from games the model expected to yield ${dec(stats.expected, 1)} (${signed(stats.delta, 1, true)}).`)}</p>
    <p class="note pm-source">${stats.published} of ${stats.n} published before kickoff, ${stats.n - stats.published} reconstructed.${leaguePhaseOnly ? " Champions League points cover the league phase." : ""}</p>
    <figure class="pm-chart" data-series>${chart}</figure>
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
    const seen = avail.map((v) => v.difference), diff = (v) => signed(v, 1, true);
    chart = `<figure class="pm-spark">${lineChart({
      xs: rolling.map((_, i) => i + 1), series: [{ id: club.id, label: "xG difference", values: rolling.map((v) => v?.difference ?? null) }],
      W: Math.round(Math.max(300, frameWidth || 600)), H: 160, ...niceAxis(Math.min(0, ...seen), Math.max(0, ...seen), 3), fmt: (v) => (v ? signed(v, Number.isInteger(v) ? 0 : 1) : "0"), tipValue: diff,
      refs: [{ y: 0 }], ends: false, colors: SERIES, xTicks: rolling.map((_, i) => [i + 1, `Game ${i + 1}`]).filter(([n]) => n === 1 || n % 5 === 0),
      tipHead: (i) => (i ? `Games ${Math.max(1, i - 3)}–${i + 1}` : "Game 1"), aria: `${club.name}: xG difference a game over the last five games, ${avail.length} windows with xG`,
    })}<figcaption class="note">xG difference a game, over the last five.</figcaption></figure>`;
  }
  const detail = avail.length ? `<details class="pm-list"><summary>Every five-game average</summary>${boardTable(["After game", "Difference / game", "Coverage"], avail.map((v) => [v.game, signed(v.difference, 1, true), `${v.n} of ${v.total} games`]))}</details>` : "";
  return `<div>${boardTable(["Per game", "xG for", "xG against", "Difference"], cells, { cls: "stats pm-xg-table", leftFirst: true, raw: true })}${avail.length ? "" : '<p class="note">No xG for these games yet.</p>'}${detail}</div>${chart}`;
}
