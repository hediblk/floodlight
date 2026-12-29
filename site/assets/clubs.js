import {
  LEAGUES, compBySlug, $, esc, forecastPages, getJSON, setStatus, ordinal, pct, pct1, dec, verdict, sideProbs, sidePair,
  outcome, expandable, bulb, shortDate, dayKey, clock, callScore, clubName, loadForm, formDots, streak, askData,
  baseWeek, utcDate, signed, share, moveBadge, chips, boardTable, dateText, tipText,
} from "./core.js";
import { clubColors, niceAxis, strengthMap, timeSeriesChart, watchChart } from "./charts.js";
import { matchPanel, record, BIG_STAKE, stakeNow, PENDING, loadExtra, compInfo, koLine } from "./matches.js";
import { spreadPanel } from "./tables.js";
import { pointsComparison, rollingXg } from "./scorecard.js";
import { showSquad } from "./squad.js";

const RESULT = ["W", "D", "L"], RESULT_WORD = ["Win", "Draw", "Loss"], KEYS = ["rating", "attack", "defense"];
const RATING_METRICS = [["rating", "Rating"], ["attack", "Attack"], ["defense", "Defence"]];
const LEVELS = { 2: "Very strong", 1: "Strong", "-1": "Weak", "-2": "Very weak" };
const xgRate = (v) => `${dec(v, 2)} xG`;
const TRAITS = {
  chances: ["Creating chances", "non-penalty xG", xgRate], chances_against: ["Stopping chances", "non-penalty xG conceded", xgRate],
  finishing: ["Finishing", "non-penalty goals minus their xG", (v) => signed(v, 2)], saving: ["Keeping shots out", "non-penalty goals conceded minus their xG", (v) => signed(v, 2)],
  set_pieces: ["Attacking set pieces", "xG from corners and free kicks", xgRate], set_pieces_against: ["Defending set pieces", "set-piece xG conceded", xgRate],
  headers: ["Headed chances", "xG from headers", xgRate], headers_against: ["Defending headers", "headed xG conceded", xgRate],
  long_shots: ["Long-shot chances", "xG from outside the box", xgRate], crosses: ["Chances from crosses", "open-play xG straight after a cross", xgRate],
  crosses_against: ["Defending crosses", "open-play xG conceded after a cross", xgRate], through_balls: ["Chances from through balls", "open-play xG straight after a through ball", xgRate],
  through_balls_against: ["Defending through balls", "open-play xG conceded after a through ball", xgRate], dribbles: ["Chances from dribbles", "open-play xG straight after a take-on", xgRate],
  dribbles_against: ["Defending against dribblers", "open-play xG conceded after a take-on", xgRate], cards: ["Avoiding cards", "yellow and red cards", (v) => dec(v, 1)],
  offsides: ["Avoiding offside", "times caught offside", (v) => dec(v, 1)],
};
const STYLES = {
  possession: ["Keep the ball", "Play without the ball", "possession", (v) => `${dec(v, 1)}%`],
  fouls: ["Aggressive", "Non-aggressive", "fouls a game", (v) => dec(v, 1)],
  offside_trap: ["Play the offside trap", null, "opponents caught offside a game", (v) => dec(v, 1)],
  long_shot_share: ["Shoot from distance", "Work the ball into the box", "share of shots from outside the box", (v) => share(v)],
  cross_share: ["Attack with crosses", "Attack through the middle", "share of open-play shots straight after a cross", (v) => share(v)],
};
const STAKE_WORDS = {
  league: { title: "title chance", ucl: "top-four chance", releg: "relegation chance" },
  ucl: { title: "chance of winning the Champions League", top8: "top-eight chance", top24: "top-24 chance" },
};

let clubs = null, leagueFilter = "all", sortKey = "rating", showAll = false, profile = null, ratingState = null, ratingMetric = "rating", compareAnchor = null, view = null;

export const rankTag = (rank, tag = "small") => `<${tag} class="crk${rank === 1 ? " first" : ""}">#${rank}</${tag}>`;
const leagueName = (slug) => compBySlug[slug].label;
const clubLeague = (c) => (c.league ? leagueName(c.league) : c.country);
const clubShort = (c) => (c.league ? compBySlug[c.league].short : c.country_code);
const inFilter = (c) => leagueFilter === "all" || c.league === leagueFilter || (leagueFilter === "champions-league" && c.ucl);
const fullDay = (iso) => utcDate(iso, { day: "numeric", month: "short", year: "numeric" });
const sideResult = (m) => { const o = outcome(m.score); return m.isHome ? o : 2 - o; };
const matchLink = (m) => `<a class="c-go" href="#match/${m.comp}/${m.id}" aria-label="${esc(`Match page: ${m.home} v ${m.away}`)}">→</a>`;
const move = (d, since) => moveBadge(d, { label: d === "new" ? "new this week" : d === 0 ? `unchanged since ${since}` : `${d > 0 ? "up" : "down"} ${Math.abs(d)} ${Math.abs(d) === 1 ? "place" : "places"} since ${since}` });

export async function showClubs(slug, compareSlug = "", squad = false) {
  try { clubs = await getJSON("clubs.json"); }
  catch (err) {
    if (!$("view-clubs").hidden) setStatus(null);
    $("clubs-index").hidden = false; $("club-profile").hidden = true;
    $("c-hero").innerHTML = `<div class="who"><h1>No signal</h1><p class="caption">Club ratings could not be loaded (${esc(err.message)}).</p></div>`;
    return;
  }
  if ($("view-clubs").hidden) return;
  setStatus(clubs.generated_at);
  const club = slug && clubs.clubs.find((c) => c.slug === slug);
  const comparison = club && compareSlug && clubs.clubs.find((c) => c.slug === compareSlug && c.id !== club.id);
  $("clubs-index").hidden = Boolean(club);
  $("club-profile").hidden = !club;
  if (club) await showProfile(club, comparison || null, squad);
  else await showIndex();
}

function weeklyView(history) {
  const base = baseWeek(history, clubs.generated_at), prev = {};
  for (const c of clubs.clubs) { const v = base?.clubs[c.id]; if (v) prev[c.id] = Object.fromEntries(KEYS.map((k, i) => [k, { v: v[i] }])); }
  for (const k of KEYS) {
    const vals = Object.values(prev).map((o) => o[k].v);
    for (const o of Object.values(prev)) o[k].rank = 1 + vals.filter((x) => x > o[k].v).length;
  }
  const byId = Object.fromEntries(clubs.clubs.map((c) => [c.id, Object.fromEntries(KEYS.map((k) => {
    const rank = c[`${k}_rank`], before = prev[c.id]?.[k];
    return [k, { v: c[k], rank, d: !base ? null : before ? before.rank - rank : "new" }];
  }))]));
  return { byId, since: base ? base.date : null };
}

async function showIndex() {
  document.title = forecastPages.clubs?.title || "European football club power rankings | Floodlight";
  view = weeklyView(await getJSON(`history/${clubs.season.split("/")[0]}/clubs.json`).catch(() => null));
  const [best] = clubs.clubs;
  $("c-legend").textContent = `Club ratings · ${clubs.season}`;
  $("c-hero").innerHTML = `<div class="who"><h1><span class="vh">European club ratings led by </span><a href="#clubs/${best.slug}">${clubName(best.id, best.name, "hero")}</a></h1>
    <p class="caption">Highest rated of <b>${clubs.clubs.length}</b> clubs<br>Would take <b>${Math.round(best.rating)}%</b> of the points off an average top-flight side</p></div>
    <div class="numeral on" role="img" aria-label="${esc(`${best.name}: rating ${dec(best.rating)}`)}">${Math.round(best.rating)}</div>`;
  renderRanking();
  renderScatter();
}

function renderRanking() {
  $("c-chips").innerHTML = chips([{ slug: "all", label: "All leagues" }, ...LEAGUES, compBySlug["champions-league"]].map((l) => [l.slug, l.label]), leagueFilter, "league");
  const w = (c) => view.byId[c.id], since = view.since && utcDate(view.since);
  const shown = clubs.clubs.filter(inFilter).sort((a, b) => w(b)[sortKey].v - w(a)[sortKey].v || w(a)[sortKey].rank - w(b)[sortKey].rank || a.rating_rank - b.rating_rank);
  const limit = showAll || leagueFilter !== "all" ? shown.length : 25, mixed = !LEAGUES.some((l) => l.slug === leagueFilter);
  const sortable = (k, l) => `<th class="sortable${sortKey === k ? " sorted" : ""}" aria-sort="${sortKey === k ? "descending" : "none"}"><button type="button" data-sort="${k}">${l}</button></th>`;
  const subject = (c, k, l, { rank, d }) => {
    const moved = typeof d === "number" && d !== 0, dir = d > 0 ? "up" : "down";
    return askData({
      kind: "ranking", club_id: c.id, metric: k, baseline: view.since, label: `${c.name} · ${l}`,
      detail: `Power ranking${since ? ` · since Monday ${since}` : ""}${moved ? ` · ${d > 0 ? "▲" : "▼"}${Math.abs(d)}` : ""}`,
      href: "#clubs", placeholder: `Ask about ${c.name}'s ${l.toLowerCase()}…`,
      suggestions: moved ? [`Why did ${c.name} move ${dir} on ${l.toLowerCase()}?`, d > 0 ? "Who did they pass?" : "Who passed them?", "Which games are in this change?"]
        : [`Why is ${c.name} ${ordinal(rank)} on ${l.toLowerCase()}?`, "Who's just above them?", "Which games are in this week?"],
    });
  };
  // The sorted measure owns the # and ± columns; the other two carry their own rank.
  const cell = (c, k, l, m) => `<td class="ad" ${subject(c, k, l, m)}><div>${k !== sortKey ? `${rankTag(m.rank)}<span class="mvs">${m.d ? move(m.d, since) : ""}</span>` : ""}<span><b>${dec(m.v)}</b><i style="--w:${m.v}%"></i></span></div></td>`;
  $("c-rank").innerHTML = `<thead><tr><th class="rk l">#</th><th class="mvc" ${tipText(`Places gained or lost${since ? ` since Monday ${since}` : ""}`)}><span aria-hidden="true">±</span><span class="vh">Places gained or lost</span></th><th class="club l">Club</th>${mixed ? '<th class="l lg">League</th>' : ""}${sortable("rating", "Rating")}${sortable("attack", "Attack")}${sortable("defense", "Defence")}<th class="sec" ${tipText("Goals a game against an average side")}>Scores</th><th class="sec" ${tipText("Goals conceded a game against an average side")}>Concedes</th></tr></thead>
    <tbody>${shown.slice(0, limit).map((c) => {
      const m = w(c);
      return `<tr><td class="rk l">${String(m[sortKey].rank).padStart(2, "0")}</td><td class="mvc">${move(m[sortKey].d, since)}</td>
        <td class="club l"><a href="#clubs/${c.slug}">${clubName(c.id, c.name)}</a></td>${mixed ? `<td class="l lg">${esc(clubShort(c))}</td>` : ""}
        ${cell(c, "rating", "Rating", m.rating)}${cell(c, "attack", "Attack", m.attack)}${cell(c, "defense", "Defence", m.defense)}
        <td class="sec">${dec(c.gf, 2)}</td><td class="sec">${dec(c.ga, 2)}</td></tr>`;
    }).join("")}</tbody>`;
  $("c-more").hidden = limit >= shown.length;
  $("c-more").textContent = `Show all ${shown.length} clubs`;
  $("c-rank-legend").textContent = `Power ranking${since ? ` · change since ${since}` : ""}`;
  $("c-moves-frame").hidden = !view.since;
  if (view.since) {
    $("c-moves-legend").textContent = `Risers and fallers since ${since}`;
    const list = (k, sign, none) => shown.filter((c) => typeof w(c)[k].d === "number" && w(c)[k].d * sign > 0)
      .sort((a, b) => (w(b)[k].d - w(a)[k].d) * sign || w(a)[k].rank - w(b)[k].rank).slice(0, 3)
      .map((c) => `<li><a href="#clubs/${c.slug}">${clubName(c.id, c.name)}</a>${move(w(c)[k].d, since)}<small>#${w(c)[k].rank}</small></li>`).join("") || `<li class="empty">${none}</li>`;
    $("c-moves").innerHTML = RATING_METRICS.map(([k, l]) => `<section><h3>${l}</h3><ol>${list(k, 1, "No risers")}</ol><ol>${list(k, -1, "No fallers")}</ol></section>`).join("");
  }
}

$("c-chips").addEventListener("click", (e) => { const b = e.target.closest("button[data-league]"); if (b) { leagueFilter = b.dataset.league; renderRanking(); renderScatter(); } });
$("c-rank").addEventListener("click", (e) => {
  const b = e.target.closest("th.sortable")?.querySelector("button");
  if (b) { sortKey = b.dataset.sort; renderRanking(); $("c-rank").querySelector(`[data-sort="${sortKey}"]`).focus({ preventScroll: true }); }
});
$("c-more").addEventListener("click", () => { showAll = true; renderRanking(); });

function renderScatter() {
  const all = clubs.clubs, W = $("c-scatter").clientWidth || 640;
  const lit = new Set(leagueFilter === "all" ? clubs.featured : all.filter(inFilter).map((c) => c.id));
  $("c-scatter").innerHTML = strengthMap(all, lit, W, Math.round(Math.min(560, Math.max(360, W * 0.66))), all.filter((c) => c.league));
}

async function showProfile(club, comparison, squad) {
  document.title = `${club.name}${squad ? " squad" : ""} · Floodlight`;
  const domestic = Boolean(club.league), comp = compBySlug[club.league || "champions-league"];
  const [table, leagueMatches, ucl, uclMatches, weekly, profiles, extraData] = await Promise.all([
    domestic ? getJSON(`${club.league}.json`) : null,
    domestic ? getJSON(`matches/${club.league}.json`).catch(() => null) : null,
    club.ucl ? getJSON("champions-league.json").catch((err) => { if (domestic) return null; throw err; }) : null,
    club.ucl ? getJSON("matches/champions-league.json").catch(() => null) : null,
    getJSON(`history/${clubs.season.split("/")[0]}/clubs.json`).catch(() => null),
    domestic ? getJSON("profiles.json").catch(() => null) : null,
    loadExtra(),
    loadForm().catch(() => {}),
  ]);
  const uclTeam = ucl?.teams.find((t) => t.id === club.id) || null, team = domestic ? table.teams.find((t) => t.id === club.id) : uclTeam;
  const mine = (file, slug) => (file?.matches || []).filter((m) => m.home_id === club.id || m.away_id === club.id).map((m) => ({ ...m, comp: slug, isHome: m.home_id === club.id }));
  const league = domestic ? mine(leagueMatches, club.league) : [], europe = mine(uclMatches, "champions-league"), main = domestic ? league : europe;
  const extra = extraData.matches.filter((m) => m.home_id === club.id || m.away_id === club.id).map((m) => ({ ...m, isHome: m.home_id === club.id }));
  const all = [...league, ...europe, ...extra].sort((a, b) => a.kickoff.localeCompare(b.kickoff));
  profile = new Map(all.map((m) => [`${m.comp}:${m.id}`, m]));

  $("p-legend").textContent = `${comp.label} · ${(table || ucl).season} · Rating`;
  $("p-hero").innerHTML = `<div class="who"><h1>${clubName(club.id, club.name, "hero")}</h1>
    <p class="caption">${domestic ? `${ordinal(team.position)} in ${esc(comp.label)}` : `${esc(club.country)} · ${ordinal(team.position)} in the Champions League phase`} · <b>${team.points}</b> pts from ${team.played}<br>${streak(club.id) ? `<b>${streak(club.id)}</b> · ` : ""}Rated <b>#${club.rating_rank}</b> of ${clubs.clubs.length}</p></div>
    <div class="numeral on" role="img" aria-label="${esc(`${club.name}: rating ${dec(club.rating)}`)}">${Math.round(club.rating)}</div>`;
  const focused = document.activeElement?.dataset?.clubView;
  $("p-views").innerHTML = [["overview", "Overview", `#clubs/${club.slug}${comparison ? `/vs/${comparison.slug}` : ""}`], ["squad", "Squad", `#clubs/${club.slug}/squad`]]
    .map(([k, l, href]) => `<a class="chip" data-club-view="${k}" href="${href}"${(k === "squad") === squad ? ' aria-current="page"' : ""}>${l}</a>`).join("");
  if (focused) $("p-views").querySelector(`[data-club-view="${focused}"]`)?.focus();
  $("p-overview").hidden = squad; $("p-squad").hidden = !squad;
  if (squad) return showSquad(club, clubs.season.split("/")[0]);

  const zones = Object.fromEntries((table || ucl).zones.map((z) => [z.key, z]));
  const cupTiles = (extraData.tournamentsByClub?.get(club.id) || []).map(({ tournament: t, contender: c }) => {
    const sub = t.format === "final" ? `v ${esc(c.opp)} · ${shortDate(t.nextKickoff)}` : `${c.inFinal ? "In the final" : `Final ${pct(c.final * 100)}`} · ${t.contenders.length} clubs`;
    return [esc(t.label), pct(c.trophy * 100), `${sub} · <a href="#matches/${dayKey(new Date(t.nextKickoff))}?comp=${t.comp}">Cup chances →</a>`];
  });
  const tiles = [["Projected points", Math.round(team.xpts), `80% range ${team.p10}–${team.p90}`],
    ...(domestic ? [["Title", pct(team.title), ""], [`Top ${zones.ucl.to}`, pct(team.ucl), ""], ...(team.releg >= 1 ? [["Relegation", pct(team.releg), ""]] : []), ...(uclTeam ? [["Champions League winner", pct(uclTeam.title), `Top 8 ${pct(uclTeam.r16)} · final ${pct(uclTeam.stages.final)}`]] : [])]
      : [["Top 8", pct(team.r16), ""], ["Top 24", pct(stakeNow(team, "top24")), ""], ["Champions League winner", pct(team.title), `Final ${pct(team.stages.final)}`]]),
    ...cupTiles];
  $("p-tiles").innerHTML = tiles.map(([l, v, s]) => `<div class="tile"><h2>${l}</h2><b>${v}</b>${s ? `<span>${s}</span>` : ""}</div>`).join("");

  renderSeason(club, main, domestic ? "League" : "Champions League", domestic ? europe : [], all);
  renderGoals(main, domestic ? "Per league game" : "Per Champions League game", club.name);
  renderProfile(club, profiles?.season === clubs.season ? profiles : null);
  renderNext(all);
  renderStakes(club, [
    domestic && leagueMatches && { label: comp.label, team, file: leagueMatches, keys: [team.title >= 2 ? "title" : team.ucl >= 3 && team.ucl <= 97 ? "ucl" : team.releg >= 2 ? "releg" : null].filter(Boolean), words: STAKE_WORDS.league },
    uclTeam && uclMatches && { label: "Champions League", team: uclTeam, file: uclMatches, keys: ["top8", "top24", "title"], words: STAKE_WORDS.ucl },
  ].filter(Boolean));
  renderResults(club, league, europe, extra, extraData.comps);
  renderStrength(club, comparison, weekly);
  $("p-finish").innerHTML = spreadPanel(team, (domestic ? zones.releg : zones.out).from);
  if (compareAnchor != null) { scrollBy(0, $("p-compare").getBoundingClientRect().top - compareAnchor); compareAnchor = null; }
}

function renderSeason(club, main, label, europe, all) {
  const split = (rows) => {
    const s = { p: 0, w: 0, d: 0, l: 0, gf: 0, ga: 0, xg: 0, xga: 0, xgn: 0, pts: 0 };
    for (const m of rows.filter((r) => r.score)) {
      const [gf, ga] = sidePair(m.score, m.isHome), r = sideResult(m);
      s.p++; s.gf += gf; s.ga += ga; s[["w", "d", "l"][r]]++; s.pts += [3, 1, 0][r];
      if (m.xg) { const [x, xa] = sidePair(m.xg, m.isHome); s.xg += x; s.xga += xa; s.xgn++; }
    }
    return s;
  };
  const rows = [["Home", split(main.filter((m) => m.isHome))], ["Away", split(main.filter((m) => !m.isHome))], [label, split(main)], ...(europe.some((m) => m.score) ? [["Champions League", split(europe)]] : [])];
  const form = all.filter((m) => m.score).slice(-6).map((m) => {
    const r = sideResult(m), [gf, ga] = sidePair(m.score, m.isHome);
    const pen = m.pens ? ` (${sidePair(m.pens, m.isHome).join("–")} pen)` : m.ended === "AET" ? " (AET)" : "";
    const vs = m.neutral || m.isHome ? "v" : "at";
    return `<span class="form r${r}" data-tip="${esc(`${RESULT_WORD[r]} ${gf}–${ga}${pen} ${vs} ${clubName(m.isHome ? m.away_id : m.home_id, m.isHome ? m.away : m.home, "inline")} · ${shortDate(m.kickoff)}`)}" tabindex="0">${RESULT[r]}</span>`;
  }).join("");
  $("p-season").innerHTML = `${boardTable(["", "P", "W", "D", "L", "GF", "GA", "xG", "xGA", "Pts"], rows.map(([nm, s]) =>
    `<tr><td class="l">${nm}</td><td>${s.p}</td><td>${s.w}</td><td>${s.d}</td><td>${s.l}</td><td class="b">${s.gf}</td><td>${s.ga}</td><td>${s.xgn ? dec(s.xg) : "–"}</td><td>${s.xgn ? dec(s.xga) : "–"}</td><td class="b">${s.pts}</td></tr>`), { cls: "stats", leftFirst: true, raw: true })}
    <p class="formline"><span class="lbl">Form</span>${form || "No games yet"}<span class="lbl">oldest → latest</span></p>
    <p class="formline"><span class="lbl">Home</span>${formDots(club.id, undefined, 5, true) || "–"}<span class="lbl">Away</span>${formDots(club.id, undefined, 5, false) || "–"}</p>`;
}

function renderGoals(league, label, name) {
  const per = (rows, f, i, home) => (rows.length ? rows.reduce((t, m) => t + sidePair(m[f], home)[i], 0) / rows.length : null);
  const line = (lbl, home, i) => {
    const played = league.filter((m) => m.score && m.isHome === home), ahead = league.filter((m) => !m.score && m.exp && m.isHome === home);
    return `<tr><td class="l">${lbl}</td>${[per(played, "score", i, home), per(played.filter((m) => m.xg), "xg", i, home), per(ahead, "exp", i, home)].map((v, k) => `<td${k === 2 ? ' class="lit"' : ""}>${v == null ? "–" : dec(v, 2)}</td>`).join("")}</tr>`;
  };
  $("p-goals").innerHTML = `${boardTable([label, "Goals", "xG", `Model, next ${league.filter((m) => !m.score).length}`],
    [line("Scored at home", true, 0), line("Scored away", false, 0), line("Conceded at home", true, 1), line("Conceded away", false, 1)], { cls: "stats", leftFirst: true, raw: true })}`;
  const width = $("p-xg").clientWidth, wide = width >= 720;
  $("p-xg").className = wide ? "wide" : "";
  $("p-xg").innerHTML = rollingXg({ name }, league, wide ? width * 0.6 : width);
}

function renderProfile(club, profiles) {
  const p = profiles?.clubs[club.id];
  $("p-profile-frame").hidden = !p;
  if (!p) return;
  const league = profiles.leagues[p.league], members = clubs.clubs.filter((c) => c.league === p.league).length;
  const traits = Object.entries(p.metrics).filter(([k, m]) => TRAITS[k] && m[2]);
  const list = (sign) => {
    const rows = traits.filter(([, m]) => m[2] * sign > 0).sort((a, b) => (b[1][2] - a[1][2]) * sign || a[1][1] - b[1][1]);
    return rows.length ? `<ul class="pf-traits">${rows.map(([k, [v, rk, lv]]) => `<li><span class="pf-name">${TRAITS[k][0]}<small>${TRAITS[k][2](v)} a game · ${ordinal(rk)} of ${members}</small></span><span class="pf-lv l${lv}">${LEVELS[lv]}</span></li>`).join("")}</ul>` : '<p class="note">Nothing stands out yet.</p>';
  };
  const tags = Object.entries(p.metrics).filter(([k, m]) => STYLES[k]?.[m[2] > 0 ? 0 : 1] && m[2])
    .map(([k, [v, , lv]]) => `<li data-tip="${esc(`${STYLES[k][2]}: <b>${STYLES[k][3](v)}</b> · league average ${STYLES[k][3](league[k])}`)}" tabindex="0">${STYLES[k][lv > 0 ? 0 : 1]}</li>`);
  const r = p.run_in, s = p.state, f = p.form;
  const context = [
    r.left != null && ["Run-in", `<b>${ordinal(r.rank)}</b> hardest of ${members}. Remaining ${r.games} opponents average <b>${dec(r.left)}</b> vs ${dec(r.played)} so far.`],
    ["Form", `Last ${f.games[0]} · <b>${signed(f.xgd[0], 2)}</b> non-penalty xG difference, <b>${dec(f.ppg[0], 2)}</b> pts a game (all ${f.games[1]}: ${signed(f.xgd[1], 2)}, ${dec(f.ppg[1], 2)}).`],
    ["Game state", `Ahead <b>${share(s.minutes[0])}</b> of minutes, level ${share(s.minutes[1])}, behind ${share(s.minutes[2])}. Won ${s.led[1]} of ${s.led[0]} when leading. Unbeaten in ${s.trailed[1]} of ${s.trailed[0]} when trailing.`],
    ["After 75'", `Late goals won <b>${s.late[0]}</b> pt${s.late[0] === 1 ? "" : "s"} and lost <b>${s.late[1]}</b>.`],
  ].filter(Boolean);
  const every = Object.entries(p.metrics).map(([k, [v, rk, lv, g]]) => {
    const [nm, what, fmt] = TRAITS[k] ? [TRAITS[k][0], `${TRAITS[k][1]} a game`, TRAITS[k][2]] : [STYLES[k][0], STYLES[k][2], STYLES[k][3]];
    return `<tr><td class="l">${nm}<small>${what}</small></td><td class="b">${fmt(v)}</td><td>${fmt(league[k])}</td><td>${ordinal(rk)}</td><td>${lv ? (TRAITS[k] ? LEVELS[lv] : STYLES[k][lv > 0 ? 0 : 1] || "–") : "–"}</td><td>${g}</td></tr>`;
  });
  $("p-profile").innerHTML = `<p class="lead">Last <b>${p.games}</b> ${esc(leagueName(p.league))} game${p.games === 1 ? "" : "s"} · ${fullDay(p.from)} – ${fullDay(p.to)}</p>
    <div class="pair"><section><h3 class="dgroup">Strengths</h3>${list(1)}</section><section><h3 class="dgroup">Weaknesses</h3>${list(-1)}</section></div>
    <h3 class="dgroup">Style</h3>${tags.length ? `<ul class="pf-style">${tags.join("")}</ul>` : '<p class="note">Close to the league average in every style measure.</p>'}
    <dl class="pf-context">${context.map(([t, tx]) => `<dt>${t}</dt><dd>${tx}</dd>`).join("")}</dl>
    <details class="pf-every"><summary>Every measure</summary>${boardTable(["Measure", "Club", "League", "Rank", "Label", "Games"], every, { cls: "stats pf-table", leftFirst: true, raw: true })}</details>`;
}

function renderNext(all) {
  const upcoming = all.filter((m) => !m.score);
  let expanded = false;
  const paint = () => {
    if (!upcoming.length) { $("p-next").innerHTML = '<p class="note">No fixtures left.</p>'; return; }
    const shown = expanded ? upcoming : upcoming.slice(0, 6);
    const btn = upcoming.length > 6 ? `<button type="button" class="more-btn" id="p-next-more">${expanded ? "Show next 6" : `Show all ${upcoming.length} fixtures`}</button>` : "";
    $("p-next").innerHTML = `<div class="clist">${shown.map(clubRow).join("")}</div>${btn}${shown.some((m) => m.p && (m.ko || m.extra)) ? '<p class="note">Cup ties show 90-minute chances.</p>' : ""}`;
  };
  $("p-next").onclick = (e) => { if (e.target.closest("#p-next-more")) { expanded = !expanded; paint(); } };
  paint();
}

function clubRow(m) {
  const opp = m.isHome ? m.away : m.home, oppId = m.isHome ? m.away_id : m.home_id, p = sideProbs(m, m.isHome), top = Math.max(...(p || [0])), r = m.score ? sideResult(m) : -1;
  const cells = p ? `<span class="m-probs">${p.map((q, i) => `<span class="pc${q === top ? " fav" : ""}${i === r ? " act" : ""}" data-tip="${esc(`${RESULT_WORD[i]}: <b>${(q * 100).toFixed(1)}%</b>`)}"><i style="background:${bulb(q, top)}"></i><b>${RESULT[i]}</b>${pct1(q)}</span>`).join("")}</span>` : '<span class="m-probs none">No forecast</span>';
  const sc = m.score ? `<span class="res r${r}">${RESULT[r]}</span> ${sidePair(m.score, m.isHome).join("–")}` : m.p ? `<span class="xp">${sidePair(callScore(m), m.isHome).join("–")}</span>` : "";
  const v = verdict(m), pending = PENDING[m.reported || m.status];
  const badge = v ? `<span class="m-verdict ${v.hit ? "hit" : "miss"}">${v.exact ? "Exact" : v.hit ? "Called" : "Missed"}</span>`
    : m.score ? `<span class="m-verdict wait">${m.pens ? `Pens ${sidePair(m.pens, m.isHome).join("–")}` : m.ended === "AET" ? "AET" : "FT"}</span>`
    : "";
  const rival = oppId != null ? clubs.clubs.find((c) => c.id === oppId) : null;
  const tough = !m.score && rival ? ` <i class="diff${rival.rating_rank <= 10 ? " hard" : rival.rating_rank > clubs.clubs.length - 30 ? " easy" : ""}" data-tip="${esc(`Strength ${dec(rival.rating)} · #${rival.rating_rank} of ${clubs.clubs.length}`)}">#${rival.rating_rank}</i>` : "";
  const comp = compInfo(m.comp), vs = m.neutral ? '<small data-tip="Neutral ground">N</small>' : `<small>${m.isHome ? "v" : "at"}</small>`;
  const link = compBySlug[m.comp] ? matchLink(m) : '<span class="c-go" aria-hidden="true"></span>';
  return `<div class="crow" role="button" tabindex="0" aria-expanded="false" data-key="${m.comp}:${m.id}"><span class="c-when">${dateText(m.kickoff, { weekday: "short", day: "numeric", month: "short" })}${m.score ? "" : ` <span>${pending || (new Date(m.kickoff) < Date.now() ? "Result pending" : clock(m.kickoff))}</span>`}</span>
    <span class="c-comp" ${tipText(comp.label)}>${esc(comp.short)}</span><span class="c-opp">${vs} ${clubName(oppId, opp)}${tough}</span><span class="c-score">${sc}</span>${cells}${badge}${link}${koLine(m, "c-ko")}</div>`;
}

function renderStakes(club, groups) {
  const rng = (vs) => Math.max(...vs.filter((v) => v != null)) - Math.min(...vs.filter((v) => v != null));
  const now = Date.now();
  const rowsFor = (file, k) => file.matches
    .filter((m) => !m.score && !PENDING[m.reported || m.status] && new Date(m.kickoff) > now)
    .map((m) => ({ m: { ...m, comp: file.slug }, values: ((m.stakes?.teams || []).find((t) => t.id === club.id) || {})[k] }))
    .filter((x) => x.values && x.values.filter((v) => v != null).length > 1 && rng(x.values) >= BIG_STAKE[k]).sort((a, b) => rng(b.values) - rng(a.values)).slice(0, 5);
  const blocks = groups.flatMap((g) => { const k = g.keys.find((x) => rowsFor(g.file, x).length); return k ? [{ ...g, key: k, rows: rowsFor(g.file, k) }] : []; });
  $("p-stakes-frame").hidden = !blocks.length;
  if (!blocks.length) return;
  $("p-stakes").innerHTML = blocks.map((b) => `<h3 class="dgroup">${esc(b.label)} · ${b.words[b.key]} after each result · ${pct(stakeNow(b.team, b.key))} now</h3><div class="slist">${b.rows.map(({ m, values }) => {
    const labels = [`${m.home} win`, "Draw", `${m.away} win`], lit = m.p.indexOf(Math.max(...m.p)), own = m.home_id === club.id || m.away_id === club.id;
    return `<div class="srow${own ? " own" : ""}"><span class="s-fix">${clubName(m.home_id, m.home, "inline")} <small>v</small> ${clubName(m.away_id, m.away, "inline")}<small>${shortDate(m.kickoff)}</small></span>
      <span class="s-res">${values.map((v, i) => `<span${i === lit ? ' class="lit"' : ""}${v == null ? ' data-tip="Too few simulations"' : ""}>${esc(labels[i])} <b>${v == null ? "–" : pct(v)}</b></span>`).join("")}</span>${matchLink(m)}</div>`;
  }).join("")}</div>`).join("");
}

function renderResults(club, league, europe, extra, extraComps) {
  const extraGroups = extraComps.map((c) => ({ slug: c.slug, label: c.label, matches: extra.filter((m) => m.comp === c.slug), core: false }))
    .filter((g) => g.matches.some((m) => m.status === "FINISHED" && m.score));
  const groups = [club.league && { slug: club.league, label: compBySlug[club.league].label, matches: league, core: true },
    club.ucl && { slug: "champions-league", label: "Champions League", matches: europe, leaguePhaseOnly: true, core: true },
    ...extraGroups].filter(Boolean);
  let sel = groups.find((g) => g.slug === club.league)?.slug || groups[0].slug;
  const paint = () => {
    const g = groups.find((x) => x.slug === sel), played = g.matches.filter((m) => m.status === "FINISHED" && m.score).reverse(), r = record(played);
    $("p-results-legend").textContent = g.core ? "Results against the model" : "Results";
    const bar = g.core ? [...played].reverse().filter((m) => m.p) : [];
    const strip = bar.length < 2 ? "" : `<div class="callstrip" role="group" aria-label="Chance the model gave each actual result"><span class="cs-axis"><em>100%</em><em>50%</em><em>0</em></span><div class="cs-bars">${bar.map((m) => {
      const v = verdict(m), sr = sideResult(m), [gf, ga] = sidePair(m.score, m.isHome), opp = m.isHome ? m.away : m.home;
      const tip = `${RESULT_WORD[sr]} ${gf}–${ga} ${m.isHome ? "v" : "at"} ${clubName(m.isHome ? m.away_id : m.home_id, opp, "inline")} · ${shortDate(m.kickoff)}<br>${v.hit ? "Called" : "Missed"}: the model gave it <b>${pct1(v.given)}</b>`;
      return `<a class="cs ${v.hit ? "hit" : "miss"}" href="#match/${m.comp}/${m.id}" data-tip="${esc(tip)}" aria-label="${esc(`${RESULT_WORD[sr]} ${gf}–${ga} ${m.isHome ? "v" : "at"} ${opp}, ${shortDate(m.kickoff)}: ${v.hit ? "called" : "missed"}, the model gave it ${pct1(v.given)}. Match page`)}"><i style="height:${Math.round(v.given * 100)}%"></i><b>${RESULT[sr]}</b></a>`;
    }).join("")}</div></div><p class="key"><span><i class="k-lamp hit"></i>Called</span><span><i class="k-lamp miss"></i>Missed</span><span>Bar height · chance of the result</span></p>`;
    const lead = g.core
      ? `<p class="lead">Called <b>${r.hits} of ${r.n}</b> · <b>${r.exact}</b> exact · average chance of the result <b>${r.n ? pct1(r.given) : "–"}</b></p>`
      : `<p class="lead"><b>${played.length}</b> ${played.length === 1 ? "result" : "results"} · no saved pre-match forecast.</p>`;
    $("p-results").innerHTML = `${groups.length > 1 ? `<div class="chips" role="group" aria-label="Results by competition">${chips(groups.map((x) => [x.slug, x.label]), sel, "pcomp")}</div>` : ""}
      ${g.core ? pointsComparison(club, g.matches, g.leaguePhaseOnly, $("p-results").clientWidth) : ""}
      ${played.length ? `${lead}${strip}<div class="clist">${played.map(clubRow).join("")}</div>` : '<p class="note">No games played yet.</p>'}`;
  };
  $("p-results").onclick = (e) => { const b = e.target.closest("button[data-pcomp]"); if (b) { sel = b.dataset.pcomp; paint(); } };
  paint();
}

function ratingChart(history, rated, metric, width, liveDate) {
  const weeks = history?.weeks || [], field = history?.fields?.indexOf(metric) ?? -1;
  if (!weeks.length || field < 0) return '<p class="note">Weekly rating history is not available.</p>';
  const dates = [...weeks.map((w) => w.date), ...(liveDate > weeks.at(-1).date ? [liveDate] : [])];
  const series = rated.map((c) => {
    const values = weeks.map((w) => w.clubs[String(c.id)]?.[field] ?? null);
    return { id: c.id, label: c.name, values: dates.length > weeks.length ? [...values, c[metric]] : [...values.slice(0, -1), c[metric]], now: c[metric] };
  });
  const plotted = series.flatMap((s) => s.values).filter(Number.isFinite), phone = width < 480;
  return timeSeriesChart({
    dates, series, W: width, H: phone ? 210 : 260, ...niceAxis(Math.max(0, Math.min(...plotted) - 2), Math.min(100, Math.max(...plotted) + 2)),
    fmt: (v) => v, formatEnd: dec, ends: !phone && rated.length > 1, legend: phone && rated.length > 1, crest: rated.length > 1,
    aria: `${RATING_METRICS.find(([k]) => k === metric)[1]} by week. Now: ${rated.map((c) => `${c.name} ${dec(c[metric])}`).join("; ")}. The table below lists every week.`,
  });
}

function drawRatingHistory() {
  if (!ratingState) return;
  const { history, club, comparison, liveDate } = ratingState, rated = comparison ? [club, comparison] : [club], field = history?.fields?.indexOf(ratingMetric) ?? -1;
  $("p-rating-chart").innerHTML = ratingChart(history, rated, ratingMetric, $("p-rating-chart").clientWidth || 640, liveDate);
  $("p-rating-caption").textContent = `${rated.map((c) => {
    const first = (history?.weeks || []).map((w) => ({ w, v: w.clubs[String(c.id)]?.[field] })).find((p) => Number.isFinite(p.v));
    return first ? `${c.name} ${signed(Number((c[ratingMetric] - first.v).toFixed(1)), 1)} since ${utcDate(first.w.date)}` : `${c.name} · no earlier weekly rating`;
  }).join(" · ")}`;
  $("p-rating-table").innerHTML = !history?.weeks?.length ? '<p class="note">Weekly rating history is not available.</p>'
    : `<div class="scroll"><table class="board rating-values" aria-label="Weekly ${esc(ratingMetric)} rating history"><thead><tr><th scope="col">Week</th>${rated.map((c) => `<th scope="col">${esc(c.name)}</th>`).join("")}</tr></thead>
      <tbody>${history.weeks.map((w) => `<tr><th scope="row">${esc(utcDate(w.date))}</th>${rated.map((c) => `<td>${dec(w.clubs[String(c.id)]?.[field])}</td>`).join("")}</tr>`).join("")}
      <tr><th scope="row">Live · ${esc(utcDate(liveDate))}</th>${rated.map((c) => `<td>${dec(c[ratingMetric])}</td>`).join("")}</tr></tbody></table></div>`;
}

function renderStrength(club, comparison, history) {
  const n = clubs.clubs.length, avg = (k) => clubs.clubs.reduce((s, c) => s + c[k], 0) / n, baseline = baseWeek(history, clubs.generated_at);
  const members = clubs.clubs.filter((c) => c.league === club.league).length, field = clubs.clubs.filter((c) => c.ucl);
  const place = club.league ? `#${club.league_rank} of ${members} in ${esc(leagueName(club.league))}` : `#${field.indexOf(club) + 1} of the ${field.length} Champions League clubs`;
  const cmpColor = comparison ? clubColors([club.id, comparison.id])[1] : "";
  const rChg = (metric) => {
    if (!baseline) return "";
    const f = history?.fields?.indexOf(metric) ?? -1, before = f >= 0 ? baseline.clubs[String(club.id)]?.[f] : null, since = utcDate(baseline.date);
    if (!Number.isFinite(before)) return moveBadge("new", { label: `new since ${since}` });
    const d = Number((club[metric] - before).toFixed(1));
    return moveBadge(d, { digits: 1, label: d ? `${d > 0 ? "up" : "down"} ${Math.abs(d).toFixed(1)} since ${since}` : `unchanged since ${since}` });
  };
  const meter = (lbl, m, v, rk, note) => `<div class="gauge"><h3>${lbl}</h3><b>${dec(v)}</b><span class="rank">${rankTag(rk, "span")} of ${n}${rChg(m)}</span>
    <span class="meter big" role="img" aria-label="${esc(`${lbl} ${dec(v)}; average ${dec(avg(m))}${comparison ? `; ${comparison.name} ${dec(comparison[m])}` : ""}`)}"><i style="width:${v}%"></i><em style="left:${avg(m)}%" data-tip="Average ${dec(avg(m))}"></em>${comparison ? `<span class="rating-compare-tick" style="left:${comparison[m]}%;border-color:${cmpColor}" ${tipText(`${comparison.name} ${dec(comparison[m])}`)}></span>` : ""}</span>
    ${comparison ? `<span class="rating-compare-value"><i class="sw" style="background:${cmpColor}"></i> ${esc(comparison.name)} <b>${dec(comparison[m])}</b></span>` : ""}<span class="note">${note}</span></div>`;
  const opts = (xs) => xs.sort((a, b) => b.rating - a.rating || a.name.localeCompare(b.name)).map((c) => `<option value="${esc(c.slug)}">${esc(c.name)}</option>`).join("");
  const euro = clubs.clubs.filter((c) => !c.league && c.id !== club.id);
  const cmpSelect = `<label class="rating-compare">Compare with <select id="p-compare" aria-label="Compare with"><option value="">None</option>${LEAGUES.map(({ slug, label }) => { const xs = clubs.clubs.filter((c) => c.league === slug && c.id !== club.id); return xs.length ? `<optgroup label="${esc(label)}">${opts(xs)}</optgroup>` : ""; }).join("")}${euro.length ? `<optgroup label="Champions League">${opts(euro)}</optgroup>` : ""}</select></label>`;
  $("p-strength").closest("fieldset").querySelector("legend").textContent = `Strength${baseline ? ` · change since ${utcDate(baseline.date)}` : ""}`;
  $("p-strength").innerHTML = `<div class="gauges">${meter("Rating", "rating", club.rating, club.rating_rank, place)}${meter("Attack", "attack", club.attack, club.attack_rank, `${dec(club.gf, 2)} goals a game v an average side`)}${meter("Defence", "defense", club.defense, club.defense_rank, `${dec(club.ga, 2)} conceded a game`)}</div>
    <p class="note">Home <b>${dec(club.home)}</b> · away <b>${dec(club.away)}</b> · Ticks mark the average club</p>
    ${cmpSelect}<div class="chips rating-metrics" role="group" aria-label="Rating history measure">${chips(RATING_METRICS, ratingMetric, "rating-metric")}</div>
    <figure class="rating-history"><div class="rating-chart" id="p-rating-chart" data-series></div><figcaption class="note" id="p-rating-caption"></figcaption></figure>
    <details class="rating-history-values"><summary>Weekly values</summary><div id="p-rating-table"></div></details>`;
  ratingState = { club, comparison, history, liveDate: clubs.generated_at.slice(0, 10) };
  $("p-compare").value = comparison?.slug || "";
  drawRatingHistory();
}

const panelFor = (row) => { const m = profile.get(row.dataset.key); return matchPanel(m, new Map(clubs.clubs.map((c) => [c.id, c.slug])), m.comp, m.isHome ? m.home_id : m.away_id); };
expandable($("p-next"), ".crow", panelFor);
expandable($("p-results"), ".crow", panelFor);
$("p-strength").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-rating-metric]");
  if (!b) return;
  ratingMetric = b.dataset.ratingMetric;
  $("p-strength").querySelectorAll("[data-rating-metric]").forEach((c) => c.setAttribute("aria-pressed", String(c === b)));
  drawRatingHistory();
});
$("p-strength").addEventListener("change", (e) => {
  const s = e.target.closest("#p-compare");
  if (!s || !ratingState) return;
  compareAnchor = s.getBoundingClientRect().top;
  location.hash = s.value ? `clubs/${ratingState.club.slug}/vs/${s.value}` : `clubs/${ratingState.club.slug}`;
});
watchChart(() => {
  if (!clubs || $("view-clubs").hidden) return;
  if (!$("clubs-index").hidden) renderScatter(); else drawRatingHistory();
}, () => {
  if (!clubs || $("view-clubs").hidden) return;
  if (!$("clubs-index").hidden) renderScatter();
  else {
    if (ratingState?.comparison) {
      const [, color] = clubColors([ratingState.club.id, ratingState.comparison.id]);
      $("p-strength").querySelectorAll(".rating-compare-value .sw").forEach((s) => { s.style.backgroundColor = color; });
      $("p-strength").querySelectorAll(".rating-compare-tick").forEach((t) => { t.style.borderColor = color; });
    }
    drawRatingHistory();
  }
});
