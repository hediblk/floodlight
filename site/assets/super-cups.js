import { $, esc, clubName, dayKey, when, pct1, setStatus, callScore } from "./core.js";
import { isSemiStage, winnerOf } from "./cups.js";
import { cupBoard, loadExtra, PENDING } from "./matches.js";

export const SUPER_CUPS = [
  { slug: "supercopa-de-espana", label: "Supercopa de España" },
  { slug: "supercoppa-italiana", label: "Supercoppa Italiana" },
  { slug: "community-shield", label: "Community Shield" },
  { slug: "trophee-des-champions", label: "Trophée des Champions" },
  { slug: "german-supercup", label: "German Supercup" },
  { slug: "uefa-super-cup", label: "UEFA Super Cup" },
];

function matchStatus(m) {
  if (m.score) return winnerOf([m]) ? "" : "Shootout result unavailable";
  if (m.status === "IN_PLAY") return "In play";
  if (m.status === "TIMED" && Date.parse(m.kickoff) <= Date.now()) return "Result pending";
  return PENDING[m.status] || "";
}

function game(m, title) {
  let label = matchStatus(m), values = [], highlight = null;
  if (m.score) {
    label ||= m.pens ? "Penalties" : m.ended === "AET" ? "After extra time" : "Full time";
    values = m.score.map((goals, i) => m.pens ? `${goals} (${m.pens[i]})` : goals);
    highlight = winnerOf([m])?.name;
  } else if (!label && m.ko) {
    const final = m.ko.finalMatch;
    label = final ? "90 min prediction" : "To advance";
    const [home, away] = final ? callScore(m) : [m.ko.homeP, m.ko.awayP];
    values = final ? [home, away] : [pct1(home), pct1(away)];
    if (home !== away) highlight = home > away ? m.home : m.away;
  }
  const sides = ["home", "away"].map((side, i) => {
    return `<span class="tm${highlight === m[side] ? " win" : ""}">${clubName(m[side + "_id"], m[side])}<em>${values[i] ?? ""}</em></span>`;
  });
  return `<a class="tie" href="#matches/${dayKey(new Date(m.kickoff))}?comp=${m.comp}">
    <span class="cup-round">${title} <span>${label}</span></span>${sides.join("")}
    <span class="cup-date">${when(m.kickoff)} <span aria-hidden="true">→</span></span></a>`;
}

function finalSlots(semis) {
  const slots = [0, 1].map((i) => {
    const winner = semis[i] && winnerOf([semis[i]]);
    return `<span class="tm${winner ? " win" : ""}">${winner ? clubName(winner.id, winner.name) : `Winner of semi-final ${i + 1}`}</span>`;
  });
  return `<div class="tie direct"><span class="cup-round">Final</span>${slots.join("")}
    <span class="cup-date">Fixture to be confirmed</span></div>`;
}

function headline(comp, season, { final, semis, trophy }) {
  const winner = final && winnerOf([final]);
  const lead = winner || trophy?.contenders[0];
  let caption, number = "";
  if (winner) {
    const home = winner.name === final.home;
    const scores = final.pens || final.score;
    number = (home ? scores : scores.slice().reverse()).join("–");
    const how = final.pens ? " on penalties" : final.ended === "AET" ? " after extra time" : "";
    caption = `<b>Winner${how}</b> · vs ${esc(home ? final.away : final.home)}`;
  } else if (trophy) {
    number = `${Math.round(lead.trophy * 100)}<sup>%</sup>`;
    const path = lead.opp ? `vs ${esc(lead.opp)}` : lead.inFinal ? "In the final" : pct1(lead.final) + " to reach the final";
    caption = `<b>Trophy favourite</b> · ${path}`;
  } else {
    caption = (final ? matchStatus(final) : semis.map(matchStatus).find(Boolean)) || "Trophy chances unavailable";
  }
  return `<fieldset class="frame hero"><legend>${comp.label} · ${esc(season)}</legend>
    <div class="hero-in"><div class="who"><h1>${lead ? clubName(lead.id, lead.name, "hero") : comp.label}</h1>
      <p class="caption">${caption}</p></div>${number ? `<div class="numeral on">${number}</div>` : ""}
    </div></fieldset>`;
}

export async function showSuperCup(comp) {
  const root = $("super-cup");
  root.dataset.slug = comp.slug;
  document.title = `${comp.label} · Floodlight`;
  root.innerHTML = '<p class="note" role="status">Loading draw…</p>';
  const extra = await loadExtra();
  if (root.hidden || root.dataset.slug !== comp.slug) return;
  setStatus(extra.generated_at);
  const games = extra.matches.filter((m) => m.comp === comp.slug && m.status !== "CANCELLED");
  if (!games.length) {
    const message = extra.season ? `No confirmed ${comp.label} fixtures for this season.` : `The ${comp.label} schedule is unavailable.`;
    root.innerHTML = `<p class="note" role="status">${message}</p>`;
    return;
  }
  const semis = games.filter((m) => isSemiStage(m.stage));
  const final = games.find((m) => !isSemiStage(m.stage));
  const trophy = extra.tournaments.find((t) => t.comp === comp.slug && Date.parse(t.nextKickoff) > Date.now());
  const draw = semis.length ? `<div class="cup-semis">${semis.map((m, i) => game(m, "Semi-final " + (i + 1))).join("")}</div>` : "";
  root.innerHTML = `${headline(comp, extra.season, { final, semis, trophy })}
    <div class="cup-layout">
      <fieldset class="frame"><legend>${semis.length ? "Road to the final" : final.score ? "Result" : "Fixture"}</legend>
        <div class="cup-draw">${draw}${final ? game(final, "Final") : finalSlots(semis)}</div>
        <p class="note">Select a game to open it in Matches. Updated ${when(extra.generated_at)}.</p>
      </fieldset>
      ${trophy ? `<fieldset class="frame"><legend>Trophy chances</legend>${cupBoard(trophy)}
        <p class="note">${final?.p ? `${pct1(final.p[1])} chance of a draw after 90 minutes. ` : ""}${esc(trophy.rules)}.</p></fieldset>` : ""}
    </div>`;
}
