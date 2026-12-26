import { $, esc, getJSON, clock, clubName, dateText, expandable, signed, outcome, num, pct, setStatus, shortDate, tipText } from "./core.js";
import { watchChart } from "./charts.js";
import { chanceCell, renderBracket, renderKnockouts } from "./tables.js";

export const EUROPE = [
  { slug: "europa-league", label: "Europa League", path: "uefaeuropaleague" },
  { slug: "conference-league", label: "Conference League", path: "uefaconferenceleague" },
];

const cuts = { 8: "▲ Round of 16 · ▼ Play-offs", 24: "▼ Eliminated" };
const kickoff = (iso) => dateText(iso, { weekday: "short", day: "numeric", month: "short" });
let redraw = () => {};
watchChart(() => redraw(), null);

function fixtures(team, matches, byId) {
  const id = team.uefa_id;
  return matches.filter((m) => m.home === id || m.away === id).sort((a, b) => a.md - b.md).map((m) => {
    const home = m.home === id, opponent = byId.get(home ? m.away : m.home);
    const score = home ? m.score : m.score?.slice().reverse();
    const r = score ? outcome(score) : "x", at = home ? "v" : "at";
    const tip = score ? `${["Win", "Draw", "Loss"][r]} ${score.join("–")} ${at} ${opponent.name} · ${shortDate(m.kickoff)}`
      : `${at} ${opponent.name} · ${kickoff(m.kickoff)}, ${clock(m.kickoff)}`;
    return { dot: `<i class="r${r}" ${tipText(tip[0].toUpperCase() + tip.slice(1))}></i>`, at, opponent, score, kickoff: m.kickoff };
  });
}

function detail(games, slug, columns) {
  const row = document.createElement("tr");
  row.className = "panel detail";
  row.innerHTML = `<td colspan="${columns}"><div class="eu-detail">
    <ol>${games.map((m) => `<li><span class="fdots">${m.dot}</span><time datetime="${esc(m.kickoff)}">${kickoff(m.kickoff)}</time>
      <span>${m.at}</span><b>${clubName(m.opponent.club_id, m.opponent.name, "inline")}</b>
      <strong>${m.score ? m.score.join("–") : clock(m.kickoff)}</strong></li>`).join("")}</ol>
    ${slug ? `<a class="more" href="#clubs/${esc(slug)}">Club profile →</a>` : ""}
  </div></td>`;
  return row;
}

export async function showEurope(comp) {
  const root = $("europe");
  root.dataset.slug = comp.slug;
  document.title = `${comp.label} standings · Floodlight`;
  root.innerHTML = '<p class="note" role="status">Loading standings…</p>';
  const [data, clubs] = await Promise.all([
    getJSON(`standings/${comp.slug}.json`).catch(() => null), getJSON("clubs.json").catch(() => null),
  ]);
  if (root.hidden || root.dataset.slug !== comp.slug) return;
  setStatus(data?.generated_at || clubs?.generated_at);
  if (!data || (clubs && clubs.season !== data.season)) {
    root.innerHTML = `<p class="note" role="status">${comp.label} standings are unavailable for this season. See <a href="https://www.uefa.com/${comp.path}/standings/">UEFA standings</a>.</p>`;
    return;
  }
  const byId = new Map(data.teams.map((t) => [t.uefa_id, t]));
  const games = data.teams.map((t) => fixtures(t, data.matches, byId));
  const played = data.matches.filter((m) => m.score).length, final = played === data.matches.length;
  const forecast = data.forecast;
  const predictions = new Map(forecast?.teams.map((t) => [t.uefa_id, t]));
  const teams = data.teams.map((t) => ({ ...t, id: t.club_id, ...predictions.get(t.uefa_id) }));
  const leader = forecast ? teams.reduce((best, t) => t.title > best.title ? t : best) : teams[0];
  const decided = forecast?.bracket.stages.final[0].observed && forecast.bracket.stages.final[0];
  const caption = decided ? `Beat <b>${esc(decided.team1 === decided.winner ? decided.team2 : decided.team1)}</b> in the final`
    : forecast ? `<b>${pct(leader.stages.final)}</b> to reach the final`
    : played ? `<b>${final ? "Finished first" : "First place"}</b> · ${leader.won}W ${leader.drawn}D ${leader.lost}L · ${signed(leader.gf - leader.ga, 0)}&nbsp;GD` : "League phase fixtures";
  const number = forecast ? `${num(leader.title)}<sup>%</sup>` : `${leader.points}<sup>PTS</sup>`;
  const unrated = teams.some((t) => t.domestic_games === 0);
  root.innerHTML = `<fieldset class="frame hero">
    <legend>${comp.label} · ${esc(data.season)} · ${forecast ? "Winner" : "League phase"}</legend>
    <div class="hero-in">
      <div class="who"><h1>${played || forecast ? clubName(leader.club_id, leader.name, "hero") : comp.label}</h1>
        <p class="caption">${caption}</p>
      </div>
      ${(played || forecast) && !decided ? `<div class="numeral on">${number}</div>` : ""}
    </div></fieldset>
    <fieldset class="frame"><legend>League phase · ${final ? "final table" : `${played} of ${data.matches.length} played`}</legend>
      <div class="scroll"><table class="board" id="eu-table" aria-label="${comp.label} league phase"></table></div>
      <p class="note">${unrated ? "† Forecast without domestic results. " : ""}Results from <a href="https://www.uefa.com/${comp.path}/standings/">UEFA</a>.</p>
    </fieldset>
    ${forecast ? `<fieldset class="frame"><legend></legend>
      <p class="note top-note">One possible path: the likelier side wins each tie. Pairings are illustrative until the draw.</p>
      <div class="scroll"><div class="bracket" id="eu-bracket"></div></div></fieldset>
      <fieldset class="frame"><legend>Road to the final</legend><div class="scroll"><table class="board ko" id="eu-ko"></table></div></fieldset>` : ""}`;
  const cols = {
    results: ["Results", (t, i) => `<td class="l"><span class="fdots">${games[i].map((g) => g.dot).join("")}</span></td>`, "l"],
    ...Object.fromEntries([["P", "played"], ["W", "won"], ["D", "drawn"], ["L", "lost"], ["GF", "gf"], ["GA", "ga"]].map(([l, k]) => [k, [l, (t) => `<td>${t[k]}</td>`]])),
    gd: ["GD", (t) => `<td>${signed(t.gf - t.ga, 0)}</td>`],
    points: ["Pts", (t) => `<td class="b">${t.points}</td>`],
    xpts: ["Projected pts", (t) => `<td class="b" data-tip="Projected <b>${t.xpts.toFixed(1)}</b>">${Math.round(t.xpts)}</td>`],
    r16: ["Top 8 %", (t) => chanceCell(t.r16, "lit")], playoff: ["Play-off %", (t) => chanceCell(t.playoff)], out: ["Out %", (t) => chanceCell(t.out, "warn")],
  };
  const now = ["results", "played", "won", "drawn", "lost", "gf", "ga", "gd", "points"], next = forecast ? ["xpts", "r16", "playoff", "out"] : [];
  let phone;
  const draw = () => {
    if (!$("eu-table") || phone === (phone = innerWidth < 700)) return;
    // Phones lead with the forecast; the current table follows on the swipe.
    const shown = (phone ? ["points", ...next, ...now.slice(0, -1)] : [...now, ...next]).map((k) => cols[k]);
    const rows = teams.map((t, i) => {
      const cut = cuts[t.rank] ? `<tr class="cut${t.rank === 24 ? " bad" : ""}"><td colspan="${shown.length + 2}"><span>${cuts[t.rank]}</span></td></tr>` : "";
      return `<tr class="row" tabindex="0" aria-expanded="false" data-index="${i}"><td class="rk l">${String(t.rank).padStart(2, "0")}</td>
        <td class="club l"><span class="eu-club">${clubName(t.club_id, t.name)}<small><span>${esc(t.country)}</span>${t.domestic_games === 0 ? " †" : ""}</small></span></td>
        ${shown.map(([, cell]) => cell(t, i)).join("")}</tr>${cut}`;
    }).join("");
    $("eu-table").innerHTML = `<thead><tr><th scope="col" class="rk l">#</th><th scope="col" class="club l">Club</th>${shown.map(([h, , cls = ""]) => `<th scope="col" class="${cls}">${h}</th>`).join("")}</tr></thead><tbody>${rows}</tbody>`;
  };
  draw();
  redraw = draw;
  if (forecast) {
    const projection = { teams, bracket: forecast.bracket };
    renderBracket(projection, $("eu-bracket"));
    renderKnockouts(projection, $("eu-ko"), teams.length);
  }
  expandable($("eu-table"), "tr.row", (row) => {
    const i = row.dataset.index, team = data.teams[i];
    const slug = team.club_id == null ? null : clubs?.clubs.find((c) => c.id === team.club_id)?.slug;
    return detail(games[i], slug, row.cells.length);
  });
}
