import { $, esc, getJSON, clubName, expandable, signed, outcome, setStatus, utcDate, when } from "./core.js";

export const EUROPE = [
  { slug: "europa-league", label: "Europa League", path: "uefaeuropaleague" },
  { slug: "conference-league", label: "Conference League", path: "uefaconferenceleague" },
];

const headers = ["#", "Club", "Pts", "P", "GD", "W", "D", "L", "GF", "GA", "Matchdays"];
const cuts = { 8: "▲ Round of 16 · ▼ Play-offs", 24: "▼ Eliminated" };

function fixtures(team, matches, names) {
  const id = team.uefa_id;
  return matches.filter((m) => m.home === id || m.away === id).sort((a, b) => a.md - b.md).map((m) => {
    const home = m.home === id, opponent = names.get(home ? m.away : m.home);
    const score = home ? m.score : m.score?.slice().reverse();
    const result = score ? outcome(score) : null;
    const title = `Matchday ${m.md} · ${opponent} (${home ? "H" : "A"}) · ${score ? score.join("–") : when(m.kickoff)}`;
    const badge = `<span class="res${score ? ` r${result}` : ""}" title="${esc(title)}">${score ? "WDL"[result] : "·"}</span>`;
    return { badge, opponent, home, score, kickoff: m.kickoff };
  });
}

function detail(team, games, slug) {
  const row = document.createElement("tr");
  row.className = "panel detail";
  row.innerHTML = `<td colspan="${headers.length}"><div class="eu-detail">
    <h3 class="sub">${esc(team.name)} · League phase</h3>
    <ol>${games.map((m) => `<li>${m.badge}<time datetime="${esc(m.kickoff)}">${utcDate(m.kickoff)}</time>
      <span>${m.home ? "H" : "A"}</span><b>${esc(m.opponent)}</b>
      <strong>${m.score ? m.score.join("–") : new Date(m.kickoff).toISOString().slice(11, 16)}</strong></li>`).join("")}</ol>
    <p class="note">Scores show ${esc(team.name)} first. H = home, A = away. Times in UTC.</p>
    ${slug ? `<a class="more" href="#clubs/${esc(slug)}">${esc(team.name)} club profile →</a>` : ""}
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
  setStatus(clubs?.generated_at || data?.generated_at);
  const source = `<a href="https://www.uefa.com/${comp.path}/standings/">UEFA standings</a>`;
  if (!data || (clubs && clubs.season !== data.season)) {
    root.innerHTML = `<p class="note" role="status">${comp.label} standings are unavailable for this season. See ${source}.</p>`;
    return;
  }
  const names = new Map(data.teams.map((t) => [t.uefa_id, t.name]));
  const games = data.teams.map((t) => fixtures(t, data.matches, names));
  const played = data.matches.filter((m) => m.score).length, final = played === data.matches.length;
  const leader = data.teams[0];
  const rows = data.teams.map((t, i) => {
    const cut = cuts[t.rank] ? `<tr class="cut${t.rank === 24 ? " bad" : ""}"><td colspan="${headers.length}"><span>${cuts[t.rank]}</span></td></tr>` : "";
    return `<tr class="row" tabindex="0" aria-expanded="false" data-index="${i}">
      <td class="rk l">${String(t.rank).padStart(2, "0")}</td>
      <td class="club l"><span class="eu-country">${esc(t.country)} </span>${esc(t.name)}</td>
      <td class="lit">${t.points}</td><td>${t.played}</td><td class="b">${signed(t.gf - t.ga, 0)}</td>
      <td>${t.won}</td><td>${t.drawn}</td><td>${t.lost}</td><td>${t.gf}</td><td>${t.ga}</td>
      <td>${games[i].map((g) => g.badge).join("")}</td></tr>${cut}`;
  }).join("");
  root.innerHTML = `<fieldset class="frame hero">
    <legend>${comp.label} · ${esc(data.season)} · League phase</legend>
    <div class="hero-in">
      <div class="who"><h1>${played ? clubName(leader.club_id, leader.name, "hero") : comp.label}</h1>
        <p class="caption">${played ? `<b>${final ? "Finished first" : "First place"}</b> · ${leader.won}W ${leader.drawn}D ${leader.lost}L · ${signed(leader.gf - leader.ga, 0)}&nbsp;GD` : "League phase fixtures"}</p>
      </div>
      ${played ? `<div class="numeral on">${leader.points}<sup>PTS</sup></div>` : ""}
    </div></fieldset>
    <fieldset class="frame"><legend>${final ? "Final standings" : "Current standings"} · ${played} of ${data.matches.length} played</legend>
      <p class="note top-note">${source} · Updated ${when(data.generated_at)}</p>
      <div class="key"><span>1–8 Round of 16</span><span>9–24 Play-offs</span><span>25–36 Out</span><span>Tap a club for fixtures</span></div>
      <div class="scroll"><table class="board" aria-label="${comp.label} league phase">
        <thead><tr>${headers.map((h, i) => `<th scope="col" class="${i === 0 ? "rk l" : i === 1 ? "club l" : ""}">${h}</th>`).join("")}</tr></thead>
        <tbody>${rows}</tbody></table></div>
      <p class="note">Matchdays run left to right. Dots mark unplayed games.</p>
    </fieldset>`;
  expandable(root.querySelector("tbody"), "tr.row", (row) => {
    const i = row.dataset.index, team = data.teams[i];
    const slug = team.club_id == null ? null : clubs?.clubs.find((c) => c.id === team.club_id)?.slug;
    return detail(team, games[i], slug);
  });
}
