// Clubs view: a strength ranking for the five leagues and the Champions League, and a profile for every club.
import {
  LEAGUES, compBySlug, $, esc, getJSON, setStatus, REFRESH_UTC, ordinal, pct, pct1, dec, verdict, sideProbs, sidePair,
  outcome, expandable, bulb, shortDate, clock, callScore, clubName, loadForm, formDots, streak, xgBy, askData,
} from "./core.js";
import { matchPanel, record, BIG_STAKE, stakeNow } from "./matches.js";
import { spreadPanel } from "./tables.js";
import { pointsComparison, rollingXg } from "./model-performance.js";
import { clubColors } from "./colors.js";
import { showSquad } from "./squad.js";

const RESULT = ["W", "D", "L"];
const RESULT_WORD = ["Win", "Draw", "Loss"];
const RATING_METRICS = [["rating", "Overall"], ["attack", "Attack"], ["defense", "Defence"]];
let clubs = null;
let leagueFilter = "all";
let sortKey = "rating";
let showAll = false;
let profile = null; // matches shown on the open profile, by id
let ratingState = null;
let ratingMetric = "rating";
let compareAnchor = null; // the compare select's viewport offset, kept while a comparison redraws the profile

export async function showClubs(slug, compareSlug = "", squad = false) {
  try {
    clubs = await getJSON("clubs.json");
  } catch (err) {
    $("clubs-index").hidden = false;
    $("club-profile").hidden = true;
    $("c-hero").innerHTML = `<div class="who"><h1>No signal</h1><p class="caption">Club ratings could not be loaded (${esc(err.message)}).</p></div>`;
    return;
  }
  setStatus(clubs.generated_at);
  const club = slug && clubs.clubs.find((c) => c.slug === slug);
  const comparison = club && compareSlug && clubs.clubs.find((c) => c.slug === compareSlug && c.id !== club.id);
  $("clubs-index").hidden = Boolean(club);
  $("club-profile").hidden = !club;
  if (club) await showProfile(club, comparison || null, squad);
  else await showIndex();
}

const leagueName = (slug) => compBySlug[slug].label;
/* Champions League clubs from outside the five leagues have no league here, only their country */
const clubLeague = (c) => (c.league ? leagueName(c.league) : c.country);
const clubShort = (c) => (c.league ? compBySlug[c.league].short : c.country_code);
/* the ranking's filter: every club, one league, or the Champions League field */
const inFilter = (c) => leagueFilter === "all" || c.league === leagueFilter || (leagueFilter === "champions-league" && c.ucl);
/* a category rank: #1 lit, top ten warm, the rest dim */
export const rankTag = (rank, tag = "small", cls = "") => `<${tag} class="crk${rank === 1 ? " first" : rank <= 10 ? " top10" : ""}${cls}">#${rank}</${tag}>`;
/* ---------- weekly ranks ---------- */
const KEYS = ["rating", "attack", "defense"];
const weekDay = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const fullDay = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
/* one frozen Monday's values for the given clubs, with ranks (descending; ties share the better rank) */
function weekRanks(week, ids) {
  const out = {};
  for (const id of ids) {
    const v = week?.clubs[id];
    if (v) out[id] = Object.fromEntries(KEYS.map((k, i) => [k, { v: v[i] }]));
  }
  for (const k of KEYS) {
    const vals = Object.values(out).map((o) => o[k].v);
    for (const o of Object.values(out)) o[k].rank = 1 + vals.filter((x) => x > o[k].v).length;
  }
  return out;
}
/* places climbed (positive) or lost, as arrow + number with a spoken label; "new" for a club without a previous week */
function move(delta, since) {
  if (delta == null) return "";
  if (delta === "new") return `<span class="mv new" aria-label="new this week" title="new this week">new</span>`;
  const label = delta === 0 ? `unchanged since ${since}` : `${delta > 0 ? "up" : "down"} ${Math.abs(delta)} ${Math.abs(delta) === 1 ? "place" : "places"} since ${since}`;
  const body = delta > 0 ? `▲<b>${delta}</b>` : delta < 0 ? `▼<b>${-delta}</b>` : "–";
  return `<span class="mv ${delta > 0 ? "up" : delta < 0 ? "down" : "flat"}" aria-label="${label}" title="${label}">${body}</span>`;
}
/* the Monday (UTC) of the week holding `iso`, as YYYY-MM-DD */
const mondayOf = (iso) => {
  const d = new Date(iso);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
};
/* the last Monday frozen before the week holding `iso`: the baseline for weekly movement here and in the race movers */
export const baseWeek = (history, iso) => (history?.weeks || []).filter((w) => w.date < mondayOf(iso)).at(-1);
/* The ranking shows the live clubs.json values and ranks, the same numbers as the hero, the profiles and the scatter.
   Arrows compare each live rank with the last Monday frozen before this week, so a Monday refresh still shows the
   week's movement. With no earlier Monday there are no arrows; a club missing from it is "new". */
function weeklyView(history) {
  const base = baseWeek(history, clubs.generated_at);
  const prev = weekRanks(base, clubs.clubs.map((c) => c.id));
  const byId = {};
  for (const c of clubs.clubs) {
    byId[c.id] = Object.fromEntries(KEYS.map((k) => {
      const rank = c[`${k}_rank`];
      const before = prev[c.id]?.[k];
      return [k, { v: c[k], rank, d: !base ? null : before ? before.rank - rank : "new" }];
    }));
  }
  return { byId, since: base ? base.date : null };
}
let view = null;

/* ---------- index ---------- */
async function showIndex() {
  document.title = "Clubs · Floodlight";
  const history = await getJSON(`history/${clubs.season.split("/")[0]}/clubs.json`).catch(() => null);
  view = weeklyView(history);
  const list = clubs.clubs;
  const [best] = list;
  $("c-legend").textContent = `Club strength · ${clubs.season}`;
  $("c-hero").innerHTML = `
    <div class="who">
      <h1><a href="#clubs/${best.slug}">${clubName(best.id, best.name, "hero")}</a></h1>
      <p class="caption">Strongest of <b>${list.length}</b> clubs: it would take <b>${Math.round(best.rating)}%</b> of the points off an average European top-flight side</p>
    </div>
    <div class="numeral on" role="img" aria-label="${esc(`${best.name}: rating ${dec(best.rating)}`)}">${Math.round(best.rating)}<sup>%</sup></div>`;

  renderRanking();
  renderScatter();
}

function rankingSubject(club, metric, label, { rank, d }, baseline, since) {
  const movement = typeof d === "number" && d !== 0;
  const direction = d > 0 ? "up" : "down";
  const change = movement ? ` · ${d > 0 ? "▲" : "▼"}${Math.abs(d)}` : "";
  return {
    kind: "ranking", club_id: club.id, metric, baseline, label: `${club.name} · ${label}`,
    detail: `Power ranking${since ? ` · since Monday ${since}` : ""}${change}`,
    href: "#clubs", placeholder: `Ask about ${club.name}'s ${label.toLowerCase()}…`,
    suggestions: movement ? [`Why did ${club.name} move ${direction} on ${label.toLowerCase()}?`,
      d > 0 ? "Who did they pass?" : "Who passed them?", "Which games are in this change?"]
      : [`Why is ${club.name} ${ordinal(rank)} on ${label.toLowerCase()}?`,
        "Who's just above them?", "Which games are in this week?"],
  };
}

function renderRanking() {
  const chips = [{ slug: "all", label: "All leagues" }, ...LEAGUES, compBySlug["champions-league"]];
  $("c-chips").innerHTML = chips.map((l) => `<button type="button" class="chip" data-league="${l.slug}" aria-pressed="${leagueFilter === l.slug}">${esc(l.label)}</button>`).join("");
  const w = (c) => view.byId[c.id];
  const shown = clubs.clubs.filter(inFilter)
    .sort((a, b) => w(b)[sortKey].v - w(a)[sortKey].v || w(a)[sortKey].rank - w(b)[sortKey].rank || a.rating_rank - b.rating_rank);
  const limit = showAll || leagueFilter !== "all" ? shown.length : 25;
  const sortable = (key, label) => `<th aria-sort="${sortKey === key ? "descending" : "none"}"><button type="button" data-sort="${key}">${label}${sortKey === key ? " ▾" : ""}</button></th>`;
  const since = view.since && weekDay(view.since);
  /* a strength cell: the value in bold, then its rank and movement, with a hairline meter underneath */
  const strength = (club, key, label, m) => `<td class="ad" ${askData(rankingSubject(club, key, label, m, view.since, since))}><b>${dec(m.v)}</b>${key !== "rating" ? ` ${rankTag(m.rank)}${move(m.d, since)}` : ""}<i style="--w:${m.v}%"></i></td>`;
  $("c-rank").innerHTML = `<thead><tr><th class="rk l">#</th><th class="mvc" title="Rating places gained or lost since Monday${since ? ` ${since}` : ""}" aria-label="Rating places gained or lost since Monday${since ? ` ${since}` : ""}">±</th><th class="club l">Club</th><th class="l">League</th>
      ${sortable("rating", "Rating")}${sortable("attack", "Attack")}${sortable("defense", "Defence")}
      <th class="sec">Scores</th><th class="sec">Concedes</th></tr></thead>
    <tbody>${shown.slice(0, limit).map((c, i) => {
      const m = w(c);
      return `<tr class="${clubs.featured.includes(c.id) ? "featured" : ""}">
        <td class="rk l">${String(i + 1).padStart(2, "0")}</td>
        <td class="mvc">${move(m.rating.d, since)}</td>
        <td class="club l"><a href="#clubs/${c.slug}">${clubName(c.id, c.name)}</a></td>
        <td class="l lg">${esc(clubShort(c))}</td>
        ${strength(c, "rating", "Rating", m.rating)}${strength(c, "attack", "Attack", m.attack)}${strength(c, "defense", "Defence", m.defense)}
        <td class="sec">${dec(c.gf, 2)}</td><td class="sec">${dec(c.ga, 2)}</td></tr>`;
    }).join("")}</tbody>`;
  $("c-more").hidden = limit >= shown.length;
  $("c-more").textContent = `Show all ${shown.length} clubs`;
  $("c-rank-legend").textContent = "Power ranking";
  renderRankKey(since);
  renderMoves(shown);
}

/* what the table stands on: the results behind the ratings, the Monday the arrows count from, and the Monday refresh
   after which they count from a newer one */
function renderRankKey(since) {
  const w = clubs.window;
  const reset = new Date(`${mondayOf(clubs.generated_at)}T00:00:00Z`);
  reset.setUTCDate(reset.getUTCDate() + 7);
  reset.setUTCHours(REFRESH_UTC.hour, REFRESH_UTC.minute);
  $("c-rank-key").innerHTML = [
    w && `Results <b>${fullDay(w.from)} – ${fullDay(w.to)}</b>`,
    since && `Moves since <b>Mon ${since}</b>`,
    `Next weekly reset <b>Mon ${weekDay(reset.toISOString())}, ${reset.toISOString().slice(11, 16)} UTC</b>`,
  ].filter(Boolean).join(" · ");
}

/* the three biggest risers and fallers by rank change, per measure, among the clubs on show */
function renderMoves(shown) {
  $("c-moves-frame").hidden = !view.since;
  if (!view.since) return;
  const since = weekDay(view.since);
  $("c-moves-legend").textContent = `Risers and fallers since Monday ${since}`;
  const list = (k, sign) => shown.filter((c) => typeof view.byId[c.id][k].d === "number" && view.byId[c.id][k].d * sign > 0)
    .sort((a, b) => (view.byId[b.id][k].d - view.byId[a.id][k].d) * sign || view.byId[a.id][k].rank - view.byId[b.id][k].rank)
    .slice(0, 3).map((c) => {
      const m = view.byId[c.id][k];
      return `<li><a href="#clubs/${c.slug}">${clubName(c.id, c.name)}</a>${move(m.d, since)}<small>#${m.rank}</small></li>`;
    }).join("") || `<li class="empty">None</li>`;
  $("c-moves").innerHTML = [["rating", "Overall"], ["attack", "Attack"], ["defense", "Defence"]].map(([k, label]) => `
    <section><h3>${label}</h3>
      <h4>Risers</h4><ol>${list(k, 1)}</ol>
      <h4>Fallers</h4><ol>${list(k, -1)}</ol></section>`).join("");
}

$("c-chips").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-league]");
  if (!b) return;
  leagueFilter = b.dataset.league;
  renderRanking();
  renderScatter();
});
$("c-rank").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-sort]");
  if (!b) return;
  sortKey = b.dataset.sort;
  renderRanking();
});
$("c-more").addEventListener("click", () => {
  showAll = true;
  renderRanking();
});

/* attack against defence: one dot per club, the featured (or filtered) clubs lit and named where they fit */
function renderScatter() {
  const all = clubs.clubs;
  const lit = new Set(leagueFilter === "all" ? clubs.featured : all.filter(inFilter).map((c) => c.id));
  // Drawn at the container's width so text stays legible on phones.
  const W = Math.round(Math.max(300, $("c-scatter").clientWidth || 640));
  const H = Math.round(Math.min(520, Math.max(300, W * 0.66))), pad = { l: 40, r: 12, t: 16, b: 40 };
  const xs = all.map((c) => c.attack), ys = all.map((c) => c.defense);
  const lo = Math.floor(Math.min(...xs, ...ys) / 10) * 10, hi = Math.ceil(Math.max(...xs, ...ys) / 10) * 10;
  const x = (v) => pad.l + ((v - lo) / (hi - lo)) * (W - pad.l - pad.r);
  const y = (v) => H - pad.b - ((v - lo) / (hi - lo)) * (H - pad.t - pad.b);
  const five = all.filter((c) => c.league);
  const mean = (k) => five.reduce((sum, c) => sum + c[k], 0) / five.length;
  const ticks = [];
  for (let v = lo; v <= hi; v += 10) {
    ticks.push(`<line class="grid" x1="${x(v)}" x2="${x(v)}" y1="${pad.t}" y2="${H - pad.b}"/><text class="tick" x="${x(v)}" y="${H - pad.b + 16}" text-anchor="middle">${v}</text>`);
    ticks.push(`<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/><text class="tick" x="${pad.l - 8}" y="${y(v) + 4}" text-anchor="end">${v}</text>`);
  }
  const mx = x(mean("attack")), my = y(mean("defense"));

  // Greedy labels: brightest clubs first, each tries right, left, above, below and is skipped if it would collide.
  const taken = [];
  const free = (b) => b.x1 >= pad.l && b.x2 <= W - pad.r && b.y1 >= pad.t && b.y2 <= H - pad.b
    && !taken.some((t) => b.x1 < t.x2 && b.x2 > t.x1 && b.y1 < t.y2 && b.y2 > t.y1);
  const corners = [["Strong at both ends", W - pad.r - 4, pad.t + 14, "end"], ["Defence first", pad.l + 6, pad.t + 14, "start"],
    ["Attack first", W - pad.r - 4, H - pad.b - 8, "end"], ["Weak at both ends", pad.l + 6, H - pad.b - 8, "start"]];
  for (const [text, cx, cy, anchor] of corners) {
    const w = text.length * 7.4;
    taken.push({ x1: anchor === "end" ? cx - w : cx, x2: anchor === "end" ? cx : cx + w, y1: cy - 11, y2: cy + 3 });
  }
  const litClubs = all.filter((c) => lit.has(c.id)).sort((a, b) => b.rating - a.rating);
  for (const c of litClubs) taken.push({ x1: x(c.attack) - 6, x2: x(c.attack) + 6, y1: y(c.defense) - 6, y2: y(c.defense) + 6 });
  const labels = [];
  for (const c of litClubs.slice(0, 16)) {
    const w = c.name.length * 6.4 + 2, cx = x(c.attack), cy = y(c.defense);
    const above = { y1: cy - 22, y2: cy - 8 }, below = { y1: cy + 8, y2: cy + 22 };
    const spots = [
      [cx + 9, cy + 4, "start", { x1: cx + 8, x2: cx + 9 + w, y1: cy - 8, y2: cy + 5 }],
      [cx - 9, cy + 4, "end", { x1: cx - 9 - w, x2: cx - 8, y1: cy - 8, y2: cy + 5 }],
      [cx, cy - 11, "middle", { x1: cx - w / 2, x2: cx + w / 2, ...above }],
      [cx, cy + 20, "middle", { x1: cx - w / 2, x2: cx + w / 2, ...below }],
      [cx + 4, cy - 11, "end", { x1: cx + 4 - w, x2: cx + 4, ...above }],
      [cx + 4, cy + 20, "end", { x1: cx + 4 - w, x2: cx + 4, ...below }],
      [cx - 4, cy - 11, "start", { x1: cx - 4, x2: cx - 4 + w, ...above }],
      [cx - 4, cy + 20, "start", { x1: cx - 4, x2: cx - 4 + w, ...below }],
    ];
    const spot = spots.find(([, , , box]) => free(box));
    if (!spot) continue;
    taken.push(spot[3]);
    labels.push(`<text class="lbl" x="${spot[0]}" y="${spot[1]}" text-anchor="${spot[2]}">${esc(c.name)}</text>`);
  }
  const order = [...all].sort((a, b) => lit.has(a.id) - lit.has(b.id));
  const dots = order.map((c) => {
    const on = lit.has(c.id);
    const tip = `${clubName(c.id, c.name, "inline")} · ${esc(clubLeague(c))}<br>Attack <b>${dec(c.attack)}</b> · Defence <b>${dec(c.defense)}</b> · Rating <b>${dec(c.rating)}</b>`;
    return `<a href="#clubs/${c.slug}" class="pt${on ? " on" : ""}" data-tip="${esc(tip)}" tabindex="-1">
      <circle class="hit" cx="${x(c.attack)}" cy="${y(c.defense)}" r="12"/><circle class="dot" cx="${x(c.attack)}" cy="${y(c.defense)}" r="${on ? 5 : 3.5}"/></a>`;
  }).join("");
  $("c-scatter").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Attack rating against defence rating for every club; the ranking table lists the same values">
    ${ticks.join("")}
    <line class="avg" x1="${mx}" x2="${mx}" y1="${pad.t}" y2="${H - pad.b}"/><line class="avg" x1="${pad.l}" x2="${W - pad.r}" y1="${my}" y2="${my}"/>
    <line class="diag" x1="${x(lo)}" y1="${y(lo)}" x2="${x(hi)}" y2="${y(hi)}"/>
    ${corners.map(([text, cx, cy, anchor]) => `<text class="quad" x="${cx}" y="${cy}" text-anchor="${anchor}">${text}</text>`).join("")}
    <text class="axis" x="${W - pad.r}" y="${H - 6}" text-anchor="end">Attack rating →</text>
    <text class="axis" x="12" y="${pad.t}" transform="rotate(-90 12 ${pad.t})" text-anchor="end">Defence rating →</text>
    ${dots}${labels.join("")}</svg>`;
  $("c-scatter-note").textContent = (leagueFilter === "all"
    ? "The twelve big clubs are lit. "
    : `${leagueName(leagueFilter)} clubs are lit. `)
    + "Lines mark the five-league average.";
}

/* ---------- profile ---------- */
async function showProfile(club, comparison, squad) {
  document.title = `${club.name}${squad ? " squad" : ""} · Floodlight`;
  // A club from outside the five leagues has no league table here: its page follows its Champions League season.
  const domestic = Boolean(club.league);
  const comp = compBySlug[club.league || "champions-league"];
  const [table, leagueMatches, ucl, uclMatches, weekly, profiles] = (await Promise.all([
    domestic ? getJSON(`${club.league}.json`) : null,
    domestic ? getJSON(`matches/${club.league}.json`).catch(() => null) : null,
    club.ucl ? getJSON("champions-league.json").catch((err) => { if (domestic) return null; throw err; }) : null,
    club.ucl ? getJSON("matches/champions-league.json").catch(() => null) : null,
    getJSON(`history/${clubs.season.split("/")[0]}/clubs.json`).catch(() => null),
    domestic ? getJSON("profiles.json").catch(() => null) : null,
    loadForm().catch(() => {}),
  ])).slice(0, 6);
  const uclTeam = ucl ? ucl.teams.find((t) => t.id === club.id) : null;
  const team = domestic ? table.teams.find((t) => t.id === club.id) : uclTeam;
  const mine = (file, slug) => (file ? file.matches : [])
    .filter((m) => m.home_id === club.id || m.away_id === club.id)
    .map((m) => ({ ...m, comp: slug, isHome: m.home_id === club.id }));
  const league = domestic ? mine(leagueMatches, club.league) : [];
  const europe = mine(uclMatches, "champions-league");
  const main = domestic ? league : europe;
  const all = [...league, ...europe].sort((a, b) => a.kickoff.localeCompare(b.kickoff));
  profile = new Map(all.map((m) => [`${m.comp}:${m.id}`, m]));

  // Hero: rating as the lit number, the season in the caption.
  const where = domestic ? `${ordinal(team.position)} in ${esc(comp.label)}` : `${esc(club.country)} · ${ordinal(team.position)} in the Champions League league phase`;
  $("p-legend").textContent = `${comp.label} · ${(table || ucl).season} · Strength`;
  $("p-hero").innerHTML = `
    <div class="who">
      <h1>${clubName(club.id, club.name, "hero")}</h1>
      <p class="caption">${where} · <b>${team.points}</b> pts from ${team.played}${formDots(club.id) ? ` ${formDots(club.id)}` : ""}${streak(club.id) ? ` · <b>${streak(club.id)}</b>` : ""}
        · strength <b>#${club.rating_rank}</b> of ${clubs.clubs.length}</p>
    </div>
    <div class="numeral on" role="img" aria-label="${esc(`${club.name}: rating ${dec(club.rating)}`)}">${Math.round(club.rating)}<sup>%</sup></div>`;
  renderViews(club, comparison, squad);
  if (squad) return showSquad(club, clubs.season.split("/")[0]);

  // Outlook tiles.
  const zones = Object.fromEntries((table || ucl).zones.map((z) => [z.key, z]));
  const tiles = [["Projected points", Math.round(team.xpts), `80% range ${team.p10}–${team.p90}`]];
  if (domestic) {
    tiles.push(["Title", pct(team.title), ""], [`Top ${zones.ucl.to}`, pct(team.ucl), ""]);
    if (team.releg >= 1) tiles.push(["Relegation", pct(team.releg), ""]);
    if (uclTeam) tiles.push(["Wins the UCL", pct(uclTeam.title), `Top 8 ${pct(uclTeam.r16)} · final ${pct(uclTeam.stages.final)}`]);
  } else {
    tiles.push(["Top 8", pct(team.r16), ""], ["Top 24", pct(stakeNow(team, "top24")), ""],
      ["Wins the UCL", pct(team.title), `reaches the final ${pct(team.stages.final)}`]);
  }
  $("p-tiles").innerHTML = tiles.map(([label, value, sub]) => `<div class="tile"><h2>${label}</h2><b>${value}</b>${sub ? `<span>${sub}</span>` : ""}</div>`).join("");

  renderSeason(club, main, domestic ? "League" : "Champions League", domestic ? europe : [], uclTeam);
  renderGoals(main, domestic ? "League games" : "Champions League games", club.name);
  renderProfile(club, profiles?.season === clubs.season ? profiles : null);
  renderNext(all);
  renderStakes(club, [
    domestic && leagueMatches && { label: comp.label, team, file: leagueMatches, keys: [leagueMetric(team)].filter(Boolean), words: STAKE_WORDS.league },
    uclTeam && uclMatches && { label: "Champions League", team: uclTeam, file: uclMatches, keys: ["top8", "top24", "title"], words: STAKE_WORDS.ucl },
  ].filter(Boolean));
  renderResults(club, league, europe);
  renderStrength(club, comparison, weekly);
  $("p-finish").innerHTML = spreadPanel(team, (domestic ? zones.releg : zones.out).from);
  if (compareAnchor != null) {
    window.scrollBy(0, $("p-compare").getBoundingClientRect().top - compareAnchor);
    compareAnchor = null;
  }
}

/* Overview / Squad: links, so each view has its own address and back/forward steps between them */
function renderViews(club, comparison, squad) {
  const focused = document.activeElement?.dataset?.clubView;
  const views = [["overview", "Overview", `#clubs/${club.slug}${comparison ? `/vs/${comparison.slug}` : ""}`], ["squad", "Squad", `#clubs/${club.slug}/squad`]];
  $("p-views").innerHTML = views.map(([key, label, href]) =>
    `<a class="chip" data-club-view="${key}" href="${href}"${(key === "squad") === squad ? ' aria-current="page"' : ""}>${label}</a>`).join("");
  if (focused) $("p-views").querySelector(`[data-club-view="${focused}"]`).focus();
  $("p-overview").hidden = squad;
  $("p-squad").hidden = !squad;
}

/* points, goals and xG from the club's side of a played match */
const sideResult = (m) => { const o = outcome(m.score); return m.isHome ? o : 2 - o; };

/* `main` is the competition the page follows (its league, or the Champions League), `europe` any games besides */
function renderSeason(club, main, label, europe, uclTeam) {
  const split = (rows) => {
    const s = { p: 0, w: 0, d: 0, l: 0, gf: 0, ga: 0, xg: 0, xga: 0, xgn: 0, pts: 0 };
    for (const m of rows.filter((r) => r.score)) {
      const [gf, ga] = sidePair(m.score, m.isHome);
      const r = sideResult(m);
      s.p++; s.gf += gf; s.ga += ga; s[["w", "d", "l"][r]]++; s.pts += [3, 1, 0][r];
      if (m.xg) { const [x, xa] = sidePair(m.xg, m.isHome); s.xg += x; s.xga += xa; s.xgn++; }
    }
    return s;
  };
  const line = (name, s) => `<tr><td class="l">${name}</td><td>${s.p}</td><td>${s.w}</td><td>${s.d}</td><td>${s.l}</td>
    <td class="b">${s.gf}</td><td>${s.ga}</td><td>${s.xgn ? dec(s.xg) : "–"}</td><td>${s.xgn ? dec(s.xga) : "–"}</td><td class="b">${s.pts}</td></tr>`;
  const rows = [["Home", split(main.filter((m) => m.isHome))], ["Away", split(main.filter((m) => !m.isHome))], [label, split(main)]];
  if (europe.some((m) => m.score)) rows.push(["Champions League", split(europe)]);
  const form = [...main, ...europe].filter((m) => m.score).sort((a, b) => b.kickoff.localeCompare(a.kickoff)).slice(0, 6).reverse();
  const lamps = form.map((m) => {
    const r = sideResult(m);
    const [gf, ga] = sidePair(m.score, m.isHome);
    const tip = `${RESULT_WORD[r]} ${gf}–${ga} ${m.isHome ? "v" : "at"} ${clubName(m.isHome ? m.away_id : m.home_id, m.isHome ? m.away : m.home, "inline")} · ${shortDate(m.kickoff)}`;
    return `<span class="form r${r}" data-tip="${esc(tip)}" tabindex="0">${RESULT[r]}</span>`;
  }).join("");
  $("p-season").innerHTML = `<div class="scroll"><table class="board stats"><thead><tr><th class="l"></th><th>P</th><th>W</th><th>D</th><th>L</th><th>GF</th><th>GA</th><th>xG</th><th>xGA</th><th>Pts</th></tr></thead>
    <tbody>${rows.map(([name, s]) => line(name, s)).join("")}</tbody></table></div>
    <p class="formline"><span class="lbl">Form</span>${lamps || "No games yet"}<span class="lbl">oldest → latest</span></p>
    <p class="formline"><span class="lbl">Home</span>${formDots(club.id, undefined, 5, true) || "–"}<span class="lbl">Away</span>${formDots(club.id, undefined, 5, false) || "–"}<span class="lbl">last five of each</span></p>
    ${uclTeam ? `<p class="note">Champions League league phase: ${ordinal(uclTeam.position)} on ${uclTeam.points} pts after ${uclTeam.played}.</p>` : ""}`;
}

/* goals and xG per game in the competition the page follows, against what the model expects in the games left */
function renderGoals(league, label, clubName) {
  const per = (rows, f, i, home) => (rows.length ? rows.reduce((t, m) => t + sidePair(m[f], home)[i], 0) / rows.length : null);
  const line = (label, home, i) => {
    const played = league.filter((m) => m.score && m.isHome === home);
    const ahead = league.filter((m) => !m.score && m.exp && m.isHome === home);
    const cells = [per(played, "score", i, home), per(played.filter((m) => m.xg), "xg", i, home), per(ahead, "exp", i, home)];
    return `<tr><td class="l">${label}</td>${cells.map((v, k) => `<td${k === 2 ? ' class="lit"' : ""}>${v == null ? "–" : dec(v, 2)}</td>`).join("")}</tr>`;
  };
  const left = league.filter((m) => !m.score).length;
  $("p-goals").innerHTML = `<div class="scroll"><table class="board stats">
    <thead><tr><th class="l">Per game</th><th>Goals</th><th>xG</th><th>Model, next ${left}</th></tr></thead>
    <tbody>${line("Scored at home", true, 0)}${line("Scored away", false, 0)}${line("Conceded at home", true, 1)}${line("Conceded away", false, 1)}</tbody></table></div>
    <p class="note">${label}; xG from ${[...new Set(league.filter((m) => m.xg).map(xgBy))].join(" and ") || "Understat"}. The last column is the model's expectation for the games left.</p>
    ${rollingXg({ name: clubName }, league, $("p-goals").clientWidth)}`;
}

/* ---------- how they play ---------- */
const xgRate = (v) => `${dec(v, 2)} xG`;
const signed = (v, d = 2) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(d)}`;
/* key: [name, what is measured, value format]; per game unless the format says otherwise */
const TRAITS = {
  chances: ["Creating chances", "non-penalty xG", xgRate],
  chances_against: ["Stopping chances", "non-penalty xG conceded", xgRate],
  finishing: ["Finishing", "non-penalty goals minus their xG", (v) => signed(v)],
  saving: ["Keeping shots out", "non-penalty goals conceded minus their xG", (v) => signed(v)],
  set_pieces: ["Attacking set pieces", "xG from corners and free kicks", xgRate],
  set_pieces_against: ["Defending set pieces", "set-piece xG conceded", xgRate],
  headers: ["Headed chances", "xG from headers", xgRate],
  headers_against: ["Defending headers", "headed xG conceded", xgRate],
  long_shots: ["Long-shot chances", "xG from outside the box", xgRate],
  crosses: ["Chances from crosses", "open-play xG straight after a cross", xgRate],
  crosses_against: ["Defending crosses", "open-play xG conceded after a cross", xgRate],
  through_balls: ["Chances from through balls", "open-play xG straight after a through ball", xgRate],
  through_balls_against: ["Defending through balls", "open-play xG conceded after a through ball", xgRate],
  dribbles: ["Chances from dribbles", "open-play xG straight after a take-on", xgRate],
  dribbles_against: ["Defending against dribblers", "open-play xG conceded after a take-on", xgRate],
  cards: ["Avoiding cards", "yellow and red cards", (v) => dec(v, 1)],
  offsides: ["Avoiding offside", "times caught offside", (v) => dec(v, 1)],
};
/* key: [tag when high, tag when low (none: no tag), what is measured, value format] */
const STYLES = {
  possession: ["Keep the ball", "Play without the ball", "possession", (v) => `${dec(v, 1)}%`],
  fouls: ["Aggressive", "Non-aggressive", "fouls a game", (v) => dec(v, 1)],
  offside_trap: ["Play the offside trap", null, "opponents caught offside a game", (v) => dec(v, 1)],
  long_shot_share: ["Shoot from distance", "Work the ball into the box", "share of shots from outside the box", (v) => `${Math.round(v * 100)}%`],
  cross_share: ["Attack with crosses", "Attack through the middle", "share of open-play shots straight after a cross", (v) => `${Math.round(v * 100)}%`],
};
const LEVELS = { 2: "Very strong", 1: "Strong", "-1": "Weak", "-2": "Very weak" };

function renderProfile(club, profiles) {
  const p = profiles?.clubs[club.id];
  $("p-profile-frame").hidden = !p;
  if (!p) return;
  const league = profiles.leagues[p.league];
  const members = clubs.clubs.filter((c) => c.league === p.league).length;
  const trait = ([key, [value, rank, level]]) => `<li><span class="pf-name">${TRAITS[key][0]}<small>${TRAITS[key][2](value)} a game · ${ordinal(rank)} of ${members}</small></span>
    <span class="pf-lv l${level}">${LEVELS[level]}</span></li>`;
  const traits = Object.entries(p.metrics).filter(([key, m]) => TRAITS[key] && m[2]);
  const order = (sign) => traits.filter(([, m]) => m[2] * sign > 0).sort((a, b) => (b[1][2] - a[1][2]) * sign || a[1][1] - b[1][1]);
  const list = (rows, empty) => rows.length ? `<ul class="pf-traits">${rows.map(trait).join("")}</ul>` : `<p class="note">${empty}</p>`;
  const tags = Object.entries(p.metrics).filter(([key, m]) => STYLES[key] && STYLES[key][m[2] > 0 ? 0 : 1] && m[2])
    .map(([key, [value, , level]]) => `<li data-tip="${esc(`${STYLES[key][2]}: <b>${STYLES[key][3](value)}</b> · league average ${STYLES[key][3](league[key])}`)}" tabindex="0">${STYLES[key][level > 0 ? 0 : 1]}</li>`);
  const box = p.metrics.possession?.[3] || 0;
  const r = p.run_in, s = p.state, f = p.form;
  const share = (v) => `${Math.round(v * 100)}%`;
  const context = [
    r.left != null && ["Run-in", `<b>${ordinal(r.rank)}</b>-hardest of ${members}: opponents left rate <b>${dec(r.left)}</b> on average (${dec(r.played)} so far), ${r.games} game${r.games === 1 ? "" : "s"} to go.`],
    ["Form", `Last ${f.games[0]}: <b>${signed(f.xgd[0])}</b> non-penalty xG difference, <b>${dec(f.ppg[0], 2)}</b> pts a game (all ${f.games[1]}: ${signed(f.xgd[1])}, ${dec(f.ppg[1], 2)}).`],
    ["Game state", `Ahead <b>${share(s.minutes[0])}</b> of minutes, level ${share(s.minutes[1])}, behind ${share(s.minutes[2])}. Won ${s.led[1]} of ${s.led[0]} when leading; unbeaten in ${s.trailed[1]} of ${s.trailed[0]} when trailing.`],
    ["After 75'", `Late goals won <b>${s.late[0]}</b> pt${s.late[0] === 1 ? "" : "s"} and lost <b>${s.late[1]}</b>.`],
  ].filter(Boolean);
  const every = Object.entries(p.metrics).map(([key, [value, rank, level, games]]) => {
    const [name, what, fmt] = TRAITS[key] ? [TRAITS[key][0], `${TRAITS[key][1]} a game`, TRAITS[key][2]] : [STYLES[key][0], STYLES[key][2], STYLES[key][3]];
    return `<tr><td class="l">${name}<small>${what}</small></td><td class="b">${fmt(value)}</td><td>${fmt(league[key])}</td><td>${ordinal(rank)}</td><td>${level ? (TRAITS[key] ? LEVELS[level] : STYLES[key][level > 0 ? 0 : 1] || "–") : "–"}</td><td>${games}</td></tr>`;
  }).join("");
  const day = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const span = `${day(p.from)} – ${day(p.to)}`;
  $("p-profile").innerHTML = `<p class="lead">Last <b>${p.games}</b> ${esc(leagueName(p.league))} game${p.games === 1 ? "" : "s"} · ${span}</p>
    <div class="pair">
      <section><h3 class="dgroup">Strengths</h3>${list(order(1), "Nothing stands out yet.")}</section>
      <section><h3 class="dgroup">Weaknesses</h3>${list(order(-1), "Nothing stands out yet.")}</section>
    </div>
    <h3 class="dgroup">Style</h3>${tags.length ? `<ul class="pf-style">${tags.join("")}</ul>` : `<p class="note">Close to the league average in every style measure.</p>`}
    <dl class="pf-context">${context.map(([term, text]) => `<dt>${term}</dt><dd>${text}</dd>`).join("")}</dl>
    <details class="pf-every"><summary>Every measure</summary><div class="scroll"><table class="board stats pf-table">
      <thead><tr><th class="l">Measure</th><th>Club</th><th>League</th><th>Rank</th><th>Label</th><th>Games</th></tr></thead>
      <tbody>${every}</tbody></table></div></details>
    <p class="note">Understat shots and ESPN match stats${box < p.games ? ` (ESPN covers ${box} of these games)` : ""}. Rates are pulled toward the league average, so short runs rarely earn a label; Strong is 0.8 and Very strong 1.5 standard deviations from it. Not adjusted for opponents, and none of it feeds the forecasts.</p>`;
}

function clubRow(m) {
  const opp = m.isHome ? m.away : m.home;
  const p = sideProbs(m, m.isHome);
  const top = Math.max(...(p || [0]));
  const r = m.score ? sideResult(m) : -1;
  const cells = p ? `<span class="m-probs">${p.map((q, i) => `<span class="pc${q === top ? " fav" : ""}${i === r ? " act" : ""}"
      data-tip="${esc(`${RESULT_WORD[i]}: <b>${(q * 100).toFixed(1)}%</b>`)}"><i style="background:${bulb(q, top)}"></i><b>${RESULT[i]}</b>${Math.round(q * 100)}</span>`).join("")}</span>` : "";
  const score = m.score ? (() => { const [gf, ga] = sidePair(m.score, m.isHome); return `<span class="res r${r}">${RESULT[r]}</span> ${gf}–${ga}`; })()
    : (m.p ? (() => { const [f, a] = sidePair(callScore(m), m.isHome); return `<span class="xp">${f}–${a}</span>`; })() : "");
  const v = verdict(m);
  const badge = v ? `<span class="m-verdict ${v.hit ? "hit" : "miss"}">${v.hit ? "Called" : "Missed"}${v.exact ? "<em>Exact</em>" : ""}</span>`
    : `<span class="m-verdict pick">${new Date(m.kickoff) < Date.now() ? "Result pending" : clock(m.kickoff)}</span>`;
  const when = new Date(m.kickoff).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
  const rival = clubs.clubs.find((c) => c.id === (m.isHome ? m.away_id : m.home_id));
  const tough = !m.score && rival ? ` <i class="diff${rival.rating_rank <= 10 ? " hard" : rival.rating_rank > clubs.clubs.length - 30 ? " easy" : ""}" data-tip="${esc(`Strength ${dec(rival.rating)} · #${rival.rating_rank} of ${clubs.clubs.length}`)}">#${rival.rating_rank}</i>` : "";
  return `<div class="crow" role="button" tabindex="0" aria-expanded="false" data-key="${m.comp}:${m.id}">
    <span class="c-when">${when}</span><span class="c-comp">${esc(compBySlug[m.comp].short)}</span>
    <span class="c-opp"><small>${m.isHome ? "v" : "at"}</small> ${clubName(m.isHome ? m.away_id : m.home_id, opp)}${tough}</span>
    <span class="c-score">${score}</span>${cells}${badge}${matchLink(m)}</div>`;
}

/* a dim arrow at a game row's right end, straight to its match page; the rest of the row still expands */
const matchLink = (m) => `<a class="c-go" href="#match/${m.comp}/${m.id}" aria-label="${esc(`Match page: ${m.home} v ${m.away}`)}">→</a>`;

function renderNext(all) {
  const ahead = all.filter((m) => !m.score).slice(0, 6);
  $("p-next").innerHTML = ahead.length
    ? `<div class="clist">${ahead.map(clubRow).join("")}</div><p class="note">W/D/L from this club's side; the pick is the likeliest score of the likeliest result.</p>`
    : `<p class="note">No fixtures left.</p>`;
}

/* the league chance this club cares about most; the next round's games that move it most are listed (rivals' games included) */
function leagueMetric(team) {
  if (team.title >= 2) return "title";
  if (team.ucl >= 3 && team.ucl <= 97) return "ucl";
  if (team.releg >= 2) return "releg";
  return null;
}
const STAKE_WORDS = {
  league: { title: "title chance", ucl: "top-four chance", releg: "relegation chance" },
  ucl: { title: "chance of winning the Champions League", top8: "top-eight chance", top24: "top-24 chance" },
};

/* `groups`: per competition, the club's table row, its fixtures file and the chances to try in order (the
   Champions League takes the first one a game moves enough: one league-phase game rarely moves the trophy) */
function renderStakes(club, groups) {
  const range = (values) => Math.max(...values.filter((v) => v != null)) - Math.min(...values.filter((v) => v != null));
  const rowsFor = (file, key) => file.matches
    .map((m) => ({ m: { ...m, comp: file.slug }, values: ((m.stakes ? m.stakes.teams : []).find((t) => t.id === club.id) || {})[key] }))
    .filter((x) => x.values && x.values.filter((v) => v != null).length > 1 && range(x.values) >= BIG_STAKE[key])
    .sort((a, b) => range(b.values) - range(a.values)).slice(0, 5);
  const blocks = groups.flatMap((g) => {
    const key = g.keys.find((k) => rowsFor(g.file, k).length);
    return key ? [{ ...g, key, rows: rowsFor(g.file, key) }] : [];
  });
  $("p-stakes-frame").hidden = !blocks.length;
  if (!blocks.length) return;
  const line = ({ m, values }) => {
    const labels = [`${m.home} win`, "Draw", `${m.away} win`];
    const lit = m.p.indexOf(Math.max(...m.p));
    const own = m.home_id === club.id || m.away_id === club.id;
    return `<div class="srow${own ? " own" : ""}"><span class="s-fix">${clubName(m.home_id, m.home, "inline")} <small>v</small> ${clubName(m.away_id, m.away, "inline")}
      <small>${shortDate(m.kickoff)}${own ? " · own game" : ""}</small></span>
      <span class="s-res">${values.map((v, i) => `<span${i === lit ? ' class="lit"' : ""}${v == null ? ' title="Too few simulations"' : ""}>${esc(labels[i])} <b>${v == null ? "–" : pct(v)}</b></span>`).join("")}</span>${matchLink(m)}</div>`;
  };
  $("p-stakes").innerHTML = blocks.map((b) => `${blocks.length > 1 ? `<h3 class="dgroup">${esc(b.label)}</h3>` : ""}<div class="slist">${b.rows.map(line).join("")}</div>
    <p class="note">${esc(club.name)}'s ${b.words[b.key]}: <b>${pct(stakeNow(b.team, b.key))}</b> now, and after each result. Games that move it ${BIG_STAKE[b.key]} points or more.</p>`).join("");
}

function renderResults(club, league, europe) {
  const groups = [
    club.league && { slug: club.league, label: compBySlug[club.league].label, matches: league },
    club.ucl && { slug: "champions-league", label: "Champions League", matches: europe, leaguePhaseOnly: true },
  ].filter(Boolean);
  let selected = groups.find((g) => g.slug === club.league)?.slug || groups[0].slug;
  const paint = () => {
    const group = groups.find((g) => g.slug === selected);
    const played = group.matches.filter((m) => m.status === "FINISHED" && m.score).reverse();
    const r = record(played);
    const avg = r.n ? pct1(r.given) : "–";
    const chips = groups.length > 1 ? `<div class="chips" role="group" aria-label="Results by competition">
      ${groups.map((g) => `<button type="button" class="chip" data-pcomp="${g.slug}" aria-pressed="${g.slug === selected}">${esc(g.label)}</button>`).join("")}</div>` : "";
    $("p-results").innerHTML = `${chips}${pointsComparison(club, group.matches, group.leaguePhaseOnly, $("p-results").clientWidth)}${played.length ? `
      <p class="lead">Called <b>${r.hits} of ${r.n}</b> results · <b>${r.exact}</b> exact score${r.exact === 1 ? "" : "s"} · gave the actual result <b>${avg}</b> on average.</p>
      ${callStrip([...played].reverse())}
      <div class="clist">${played.map(clubRow).join("")}</div>
      <p class="note">Tap a game for its likeliest scores.</p>` : `<p class="note">No games played yet.</p>`}`;
  };
  $("p-results").onclick = (e) => {
    const button = e.target.closest("button[data-pcomp]");
    if (!button) return;
    selected = button.dataset.pcomp;
    paint();
  };
  paint();
}

/* one bar per game, oldest first: its height is the chance the model gave what happened, lit green when it was the
   pick; each bar links to its match page */
function callStrip(games) {
  const rows = games.filter((m) => m.p);
  if (rows.length < 2) return "";
  const bars = rows.map((m) => {
    const v = verdict(m);
    const r = sideResult(m);
    const [gf, ga] = sidePair(m.score, m.isHome);
    const opp = m.isHome ? m.away : m.home;
    const tip = `${RESULT_WORD[r]} ${gf}–${ga} ${m.isHome ? "v" : "at"} ${clubName(m.isHome ? m.away_id : m.home_id, opp, "inline")} · ${shortDate(m.kickoff)}<br>`
      + `${v.hit ? "Called" : "Missed"}: the model gave it <b>${pct1(v.given)}</b>`;
    const label = `${RESULT_WORD[r]} ${gf}–${ga} ${m.isHome ? "v" : "at"} ${opp}, ${shortDate(m.kickoff)}: ${v.hit ? "called" : "missed"}, the model gave it ${pct1(v.given)}. Match page`;
    return `<a class="cs ${v.hit ? "hit" : "miss"}" href="#match/${m.comp}/${m.id}" data-tip="${esc(tip)}" aria-label="${esc(label)}"><i style="height:${Math.round(v.given * 100)}%"></i><b>${RESULT[r]}</b></a>`;
  }).join("");
  return `<div class="callstrip" role="group" aria-label="Chance the model gave each actual result">
    <span class="cs-axis"><em>100%</em><em>50%</em><em>0</em></span><div class="cs-bars">${bars}</div></div>
    <p class="key"><span><i class="k-lamp hit"></i>Called</span><span><i class="k-lamp miss"></i>Missed</span><span>Height: chance given to the result</span></p>`;
}

const dateMs = (iso) => Date.parse(`${iso}T00:00:00Z`);
const signedRating = (value) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(1)}`;

/* Shared by the club profile and the match page's two-sides frame. `rated` is ordered amber, then dashed. */
export function renderRatingComparisonChart(history, rated, metric, width = 640, liveDate = "") {
  const weeks = history?.weeks || [];
  const field = history?.fields?.indexOf(metric) ?? -1;
  if (!weeks.length || field < 0) return `<p class="note">Weekly rating history is not available.</p>`;

  const W = Math.round(Math.max(300, width || 640));
  const phone = W < 480, H = phone ? 220 : 270;
  const pad = { l: 36, r: phone ? 114 : 160, t: 14, b: 30 };
  const times = weeks.map((week) => dateMs(week.date));
  let liveTime = dateMs(liveDate || weeks.at(-1).date);
  if (!Number.isFinite(liveTime) || liveTime <= times.at(-1)) liveTime = times.at(-1) + 60 * 60 * 1000;
  times.push(liveTime);
  const first = times[0], last = times.at(-1);
  const x = (time) => pad.l + ((time - first) / (last - first || 1)) * (W - pad.l - pad.r);
  // The axis spans the plotted values with a margin, in steps of ten, so weekly moves stay visible.
  const plotted = rated.flatMap((club) => [club[metric], ...weeks.map((week) => week.clubs[String(club.id)]?.[field])]).filter(Number.isFinite);
  const lo = Math.max(0, Math.floor((Math.min(...plotted) - 3) / 10) * 10);
  const hi = Math.min(100, Math.max(lo + 20, Math.ceil((Math.max(...plotted) + 3) / 10) * 10));
  const step = hi - lo > 40 ? 20 : hi - lo > 20 ? 10 : 5;
  const y = (value) => H - pad.b - ((value - lo) / (hi - lo)) * (H - pad.t - pad.b);
  const lines = rated.map((club) => {
    const values = weeks.map((week) => {
      const tuple = week.clubs[String(club.id)];
      return Array.isArray(tuple) ? tuple[field] : null;
    });
    values.push(club[metric]);
    return { club, values };
  });

  const grid = Array.from({ length: Math.floor((hi - lo) / step) + 1 }, (_, i) => lo + i * step).map((value) =>
    `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(value)}" y2="${y(value)}"/><text class="tick" x="${pad.l - 7}" y="${y(value) + 3}" text-anchor="end">${value}</text>`).join("");
  const every = Math.max(1, Math.ceil((weeks.length - 1) / (phone ? 3 : 6)));
  const ticks = weeks.map((week, i) => ({ x: x(times[i]), i, label: weekDay(week.date) }))
    .filter(({ i }) => i % every === 0)
    .filter(({ x: at }) => times.length < 3 || x(liveTime) - at > (phone ? 30 : 42))
    .map(({ x: at, i, label }) => `<line class="week-tick" x1="${at}" x2="${at}" y1="${H - pad.b}" y2="${H - pad.b + 4}"/><text class="tick" x="${at}" y="${H - 8}" text-anchor="${i === 0 ? "start" : "middle"}">${esc(label)}</text>`).join("");
  const colors = clubColors(rated.map((club) => club.id));
  const linesSvg = lines.map(({ club, values }, index) => {
    const cls = index ? "comparison" : "primary";
    let path = "", open = false;
    const points = values.map((value, i) => {
      if (!Number.isFinite(value)) { open = false; return ""; }
      path += `${open ? "L" : "M"}${x(times[i]).toFixed(1)} ${y(value).toFixed(1)} `;
      open = true;
      return `<circle class="point ${cls}${i === values.length - 1 ? " live" : ""}" cx="${x(times[i]).toFixed(1)}" cy="${y(value).toFixed(1)}" r="${i === values.length - 1 ? 3.5 : 1.8}"/>`;
    }).join("");
    return `<g class="rating-series ${cls}" data-s="${index}" style="--c:${colors[index]}"><path d="${path}"/>${points}</g>`;
  }).join("");

  const ends = lines.map(({ club, values }, i) => ({ club, i, value: values.at(-1), y: y(values.at(-1)) }));
  if (ends.length === 2 && Math.abs(ends[0].y - ends[1].y) < 15) {
    const upper = Math.max(pad.t + 8, Math.min(H - pad.b - 21, (ends[0].y + ends[1].y) / 2 - 8));
    ends[0].y = upper;
    ends[1].y = upper + 16;
  }
  const endLabels = ends.map(({ club, i, value, y: labelY }) => {
    const actualY = y(value), short = club.name.length > (phone ? 8 : 13) ? `${club.name.slice(0, phone ? 7 : 12)}…` : club.name;
    return `<g class="end-lbl" data-s="${i}"><line class="end-leader" x1="${x(liveTime) + 2}" y1="${actualY}" x2="${x(liveTime) + 7}" y2="${labelY}"/><circle cx="${x(liveTime) + 13}" cy="${labelY}" r="3.5" fill="${colors[i]}"/><text class="end ${i ? "comparison" : "primary"}" x="${x(liveTime) + 20}" y="${labelY + 4}">${esc(short)} ${dec(value)}</text></g>`;
  }).join("");
  const names = lines.map(({ club }) => `${club.name} ${dec(club[metric])}`).join("; ");
  const metricLabel = RATING_METRICS.find(([key]) => key === metric)?.[1] || "Rating";
  const aria = `${metricLabel} rating history by week. Live ratings: ${names}. Weekly values are available in the table below.`;
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(aria)}">
    ${grid}${ticks}<line class="week-tick" x1="${x(liveTime)}" x2="${x(liveTime)}" y1="${H - pad.b}" y2="${H - pad.b + 4}"/><text class="tick" x="${x(liveTime)}" y="${H - 8}" text-anchor="end">Live</text>${linesSvg}${endLabels}</svg>`;
}

function ratingChange(club, metric, history, baseline) {
  if (!baseline) return "";
  const field = history?.fields?.indexOf(metric) ?? -1;
  const tuple = baseline.clubs[String(club.id)];
  const before = field >= 0 && Array.isArray(tuple) ? tuple[field] : null;
  const since = weekDay(baseline.date);
  if (!Number.isFinite(before)) return `<span class="mv new" aria-label="new since ${since}" title="new since ${since}">new</span>`;
  const delta = Number((club[metric] - before).toFixed(1));
  const direction = delta > 0 ? "up" : delta < 0 ? "down" : "flat";
  const arrow = delta > 0 ? "▲" : delta < 0 ? "▼" : "–";
  const label = delta === 0 ? `unchanged since ${since}` : `${direction} ${Math.abs(delta).toFixed(1)} rating points since ${since}`;
  return `<span class="mv ${direction}" aria-label="${label}" title="${label}">${arrow}<b>${signedRating(delta)}</b> since ${since}</span>`;
}

function compareOptions(club) {
  const options = (items) => items.sort((a, b) => b.rating - a.rating || a.name.localeCompare(b.name))
    .map((c) => `<option value="${esc(c.slug)}">${esc(c.name)}</option>`).join("");
  const leagues = LEAGUES.map(({ slug, label }) => {
    const items = clubs.clubs.filter((c) => c.league === slug && c.id !== club.id);
    return items.length ? `<optgroup label="${esc(label)}">${options(items)}</optgroup>` : "";
  }).join("");
  const european = clubs.clubs.filter((c) => !c.league && c.id !== club.id);
  return `<label class="rating-compare">Compare with <select id="p-compare" aria-label="Compare with">
    <option value="">None</option>${leagues}${european.length ? `<optgroup label="Champions League">${options(european)}</optgroup>` : ""}
  </select></label>`;
}

function historyCaption(history, rated, metric) {
  const label = RATING_METRICS.find(([key]) => key === metric)?.[1] || "Rating";
  const changes = rated.map((club) => {
    const first = (history?.weeks || []).map((week) => ({ week, value: week.clubs[String(club.id)]?.[history.fields.indexOf(metric)] }))
      .find((point) => Number.isFinite(point.value));
    if (!first) return `${club.name}: no earlier weekly rating`;
    const change = Number((club[metric] - first.value).toFixed(1));
    return `${club.name} ${signedRating(change)} since ${weekDay(first.week.date)}`;
  });
  return `${label}: ${changes.join("; ")}. The last point is live.`;
}

function historyTable(history, rated, metric, liveDate) {
  if (!history?.weeks?.length) return `<p class="note">Weekly rating history is not available.</p>`;
  const rows = history.weeks.map((week) => `<tr><th scope="row">${esc(weekDay(week.date))}</th>${rated.map((club) => {
    const value = week.clubs[String(club.id)]?.[history.fields.indexOf(metric)];
    return `<td>${dec(value)}</td>`;
  }).join("")}</tr>`).join("");
  return `<div class="scroll"><table class="board rating-values" aria-label="Weekly ${esc(metric)} rating history">
    <thead><tr><th scope="col">Week</th>${rated.map((club) => `<th scope="col">${esc(club.name)}</th>`).join("")}</tr></thead>
    <tbody>${rows}<tr><th scope="row">Live · ${esc(weekDay(liveDate))}</th>${rated.map((club) => `<td>${dec(club[metric])}</td>`).join("")}</tr></tbody>
  </table></div>`;
}

function drawRatingHistory() {
  if (!ratingState) return;
  const { history, club, comparison, liveDate } = ratingState;
  const rated = comparison ? [club, comparison] : [club];
  const chart = $("p-rating-chart");
  chart.innerHTML = renderRatingComparisonChart(history, rated, ratingMetric, chart.clientWidth, liveDate);
  $("p-rating-caption").textContent = historyCaption(history, rated, ratingMetric);
  $("p-rating-table").innerHTML = historyTable(history, rated, ratingMetric, liveDate);
}

function recolorComparison() {
  if (!ratingState?.comparison) return;
  const [, color] = clubColors([ratingState.club.id, ratingState.comparison.id]);
  $("p-strength").querySelectorAll(".rating-compare-value .sw").forEach((swatch) => { swatch.style.backgroundColor = color; });
  $("p-strength").querySelectorAll(".rating-compare-tick").forEach((tick) => { tick.style.borderColor = color; });
}

function renderRatingHistory(club, comparison, history) {
  const metrics = RATING_METRICS.map(([key, label]) => `<button type="button" class="chip" data-rating-metric="${key}" aria-pressed="${ratingMetric === key}">${label}</button>`).join("");
  return `${compareOptions(club)}
    <div class="chips rating-metrics" role="group" aria-label="Rating history measure">${metrics}</div>
    <figure class="rating-history"><div class="rating-chart" id="p-rating-chart" data-series></div><figcaption class="note" id="p-rating-caption"></figcaption></figure>
    <details class="rating-history-values"><summary>Weekly values</summary><div id="p-rating-table"></div></details>`;
}

function renderStrength(club, comparison, history) {
  const n = clubs.clubs.length;
  const avg = clubs.clubs.reduce((s, c) => s + c.rating, 0) / n;
  const baseline = baseWeek(history, clubs.generated_at);
  const members = clubs.clubs.filter((c) => c.league === club.league).length;
  const field = clubs.clubs.filter((c) => c.ucl);
  const place = club.league ? `#${club.league_rank} of ${members} in ${esc(leagueName(club.league))}`
    : `#${field.indexOf(club) + 1} of the ${field.length} Champions League clubs`;
  const home = club.league ? `an average ${esc(leagueName(club.league))} side` : `an average side in ${esc(club.country)}'s top flight`;
  const meter = (label, metric, value, rank, note) => `<div class="gauge">
      <h3>${label}</h3><b>${dec(value)}</b><span class="rank">${rankTag(rank, "span")} of ${n}${ratingChange(club, metric, history, baseline)}</span>
      <span class="meter big" role="img" aria-label="${esc(`${label} ${dec(value)}; average ${dec(avg)}${comparison ? `; ${comparison.name} ${dec(comparison[metric])}` : ""}`)}">
        <i style="width:${value}%"></i><em style="left:${avg}%" title="Average club"></em>${comparison ? `<span class="rating-compare-tick" style="left:${comparison[metric]}%;border-color:${clubColors([club.id, comparison.id])[1]}" title="${esc(`${comparison.name}: ${dec(comparison[metric])}`)}"></span>` : ""}</span>
      ${comparison ? `<span class="rating-compare-value"><i class="sw" style="background:${clubColors([club.id, comparison.id])[1]}"></i> ${esc(comparison.name)} <b>${dec(comparison[metric])}</b></span>` : ""}
      <span class="note">${note}</span></div>`;
  $("p-strength").innerHTML = `<div class="gauges">
      ${meter("Overall", "rating", club.rating, club.rating_rank, place)}
      ${meter("Attack", "attack", club.attack, club.attack_rank, `${dec(club.gf, 2)} goals a game v an average side`)}
      ${meter("Defence", "defense", club.defense, club.defense_rank, `${dec(club.ga, 2)} conceded a game`)}
    </div>
    <p class="note">Home <b>${dec(club.home)}</b> · away <b>${dec(club.away)}</b> · <b>${dec(club.league_rating)}</b> against ${home}. Tick: average club${comparison ? `; coloured: ${esc(comparison.name)}` : ""}.</p>
    ${renderRatingHistory(club, comparison, history)}`;
  ratingState = { club, comparison, history, liveDate: clubs.generated_at.slice(0, 10) };
  $("p-compare").value = comparison?.slug || "";
  drawRatingHistory();
}

expandable($("p-next"), ".crow", (row) => panelFor(row));
expandable($("p-results"), ".crow", (row) => panelFor(row));
$("p-strength").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-rating-metric]");
  if (!button) return;
  ratingMetric = button.dataset.ratingMetric;
  $("p-strength").querySelectorAll("[data-rating-metric]").forEach((chip) => chip.setAttribute("aria-pressed", String(chip === button)));
  drawRatingHistory();
});
$("p-strength").addEventListener("change", (event) => {
  const select = event.target.closest("#p-compare");
  if (!select || !ratingState) return;
  compareAnchor = select.getBoundingClientRect().top;
  location.hash = select.value ? `clubs/${ratingState.club.slug}/vs/${select.value}` : `clubs/${ratingState.club.slug}`;
});
// Links lead to the other club's profile; the open club's own link is dropped.
const panelFor = (row) => {
  const m = profile.get(row.dataset.key);
  const others = new Map(clubs.clubs.filter((c) => c.id !== (m.isHome ? m.home_id : m.away_id)).map((c) => [c.id, c.slug]));
  return matchPanel(m, others, m.comp);
};

// Charts are drawn at their frame's width; redraw them when that width changes.
let resizing, drawnWidth = innerWidth;
window.addEventListener("resize", () => {
  clearTimeout(resizing);
  resizing = setTimeout(() => {
    if (innerWidth === drawnWidth || !clubs || $("view-clubs").hidden) return;
    drawnWidth = innerWidth;
    if (!$("clubs-index").hidden) renderScatter();
    else drawRatingHistory();
  }, 150);
});

window.addEventListener("floodlight-theme-change", () => {
  if (!clubs || $("view-clubs").hidden) return;
  if (!$('clubs-index').hidden) renderScatter();
  else {
    recolorComparison();
    drawRatingHistory();
  }
});
