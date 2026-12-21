import { $, esc, clubName, dayKey, when, pct1, setStatus, callScore } from "./core.js";
import { isFinalStage, isSemiStage, pairTwoLegs, winnerOf } from "./cups.js";
import { cupBoard, loadExtra, PENDING } from "./matches.js";

export const CUPS = [{ slug: "carabao-cup", label: "Carabao Cup" }];
export const SUPER_CUPS = [
  { slug: "supercopa-de-espana", label: "Supercopa de España" },
  { slug: "supercoppa-italiana", label: "Supercoppa Italiana" },
  { slug: "community-shield", label: "Community Shield" },
  { slug: "trophee-des-champions", label: "Trophée des Champions" },
  { slug: "german-supercup", label: "German Supercup" },
  { slug: "uefa-super-cup", label: "UEFA Super Cup" },
];

const matchLink = (m) => `#matches/${dayKey(new Date(m.kickoff))}?comp=${m.comp}`;
const missingShootout = "Shootout result unavailable";

function matchStatus(m) {
  if (m.score) return "";
  if (m.status === "IN_PLAY") return "In play";
  if (m.status === "TIMED" && Date.parse(m.kickoff) <= Date.now()) return "Result pending";
  return PENDING[m.status] || "";
}

function sides(m, values, highlight) {
  return ["home", "away"].map((side, i) =>
    `<span class="tm${highlight === m[side] ? " win" : ""}">${clubName(m[side + "_id"], m[side])}<em>${values[i] ?? ""}</em></span>`
  ).join("");
}

function game(m, title) {
  let label = matchStatus(m), values = [], highlight = null;
  if (m.score) {
    highlight = winnerOf([m])?.name;
    label = !highlight ? missingShootout : m.pens ? "Penalties" : m.ended === "AET" ? "After extra time" : "Full time";
    values = m.score.map((goals, i) => m.pens ? `${goals} (${m.pens[i]})` : goals);
  } else if (!label && m.ko) {
    const final = m.ko.finalMatch;
    label = final ? "90 min prediction" : "To advance";
    const [home, away] = final ? callScore(m) : [m.ko.homeP, m.ko.awayP];
    values = final ? [home, away] : [pct1(home), pct1(away)];
    if (home !== away) highlight = home > away ? m.home : m.away;
  }
  return `<a class="tie" href="${matchLink(m)}">
    <span class="cup-round">${title} <span>${label}</span></span>${sides(m, values, highlight)}
    <span class="cup-date">${when(m.kickoff)} <span aria-hidden="true">→</span></span></a>`;
}

function twoLegTie(legs, title, winner) {
  const [a, b] = legs;
  const next = legs.find((m) => !m.score);
  let label = next && matchStatus(next), values = [], highlight = winner?.name;
  if (!b) label ||= "One leg confirmed";
  else if (!next) {
    label = winner ? "Aggregate" : missingShootout;
    values = [a.score[0] + b.score[1], a.score[1] + b.score[0]];
  } else if (!label && next.ko) {
    label = "To advance";
    const p = next === a ? next.ko.homeP : next.ko.awayP;
    values = [pct1(p), pct1(1 - p)];
    if (p !== 0.5) highlight = p > 0.5 ? a.home : a.away;
  }
  const links = legs.map((m, i) => {
    const extra = m.pens ? ` · ${m.pens.join("–")} pens` : m.ended === "AET" ? " AET" : "";
    const result = m.score ? m.score.join("–") + extra : matchStatus(m) || when(m.kickoff);
    return `<a class="cup-date" href="${matchLink(m)}">${b ? `Leg ${i + 1} · ` : ""}At ${esc(m.home)}<span>${result} →</span></a>`;
  });
  return `<div class="tie"><span class="cup-round">${title} <span>${label}</span></span>
    ${sides(a, values, highlight)}${links.join("")}</div>`;
}

function finalSlots(winners) {
  const slots = [0, 1].map((i) => {
    const winner = winners[i];
    return `<span class="tm${winner ? " win" : ""}">${winner ? clubName(winner.id, winner.name) : `Winner of semi-final ${i + 1}`}</span>`;
  });
  return `<div class="tie direct"><span class="cup-round">Final</span>${slots.join("")}
    <span class="cup-date">Fixture to be confirmed</span></div>`;
}

function headline(comp, season, { final, status, trophy }) {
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
    caption = status || "Trophy chances unavailable";
  }
  return `<fieldset class="frame hero"><legend>${comp.label} · ${esc(season)}</legend>
    <div class="hero-in"><div class="who"><h1>${lead ? clubName(lead.id, lead.name, "hero") : comp.label}</h1>
      <p class="caption">${caption}</p></div>${number ? `<div class="numeral on">${number}</div>` : ""}
    </div></fieldset>`;
}

export async function showCup(comp) {
  const root = $("cup-view");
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
  const carabao = comp.slug === "carabao-cup";
  const semis = games.filter((m) => isSemiStage(m.stage));
  const final = games.find((m) => carabao ? isFinalStage(m.stage) : !isSemiStage(m.stage));
  const pairs = pairTwoLegs(semis, comp.slug);
  const ties = [...new Set(semis.map((m) => pairs.get(m.id) || [m]))];
  const winners = ties.map((legs) => carabao && legs.length < 2 ? null : winnerOf(legs));
  const unresolved = ties.some((legs, i) => !winners[i] && (!carabao || legs.length === 2) && legs.every((m) => m.score));
  const status = final ? matchStatus(final) || (final.score && missingShootout)
    : unresolved ? missingShootout : semis.map(matchStatus).find(Boolean);
  const trophy = extra.tournaments.find((t) => t.comp === comp.slug && Date.parse(t.nextKickoff) > Date.now());
  const draw = ties.map((legs, i) => {
    const title = `Semi-final ${i + 1}`;
    return carabao ? twoLegTie(legs, title, winners[i]) : game(legs[0], title);
  });
  const earlier = carabao ? games.filter((m) => !isSemiStage(m.stage) && m !== final).reverse() : [];
  root.innerHTML = `${headline(comp, extra.season, { final, status, trophy })}
    <div class="cup-layout">
      <fieldset class="frame"><legend>${semis.length || !final ? "Road to the final" : final.score ? "Result" : "Fixture"}</legend>
        <div class="cup-draw">${draw.length ? `<div class="cup-semis">${draw.join("")}</div>` : ""}
          ${final ? game(final, "Final") : draw.length ? finalSlots(winners) : '<p class="note">Semi-final draw to be confirmed.</p>'}</div>
        <p class="note">Select a game to open it in Matches. Updated ${when(extra.generated_at)}.</p>
      </fieldset>
      ${trophy ? `<fieldset class="frame"><legend>Trophy chances</legend>${cupBoard(trophy)}
        <p class="note">${final?.p ? `${pct1(final.p[1])} chance of a draw after 90 minutes. ` : ""}${esc(trophy.rules)}.</p></fieldset>` : ""}
    </div>
    ${earlier.length ? `<details class="cup-earlier"><summary>Earlier rounds · ${earlier.length} tracked fixtures</summary>
      <p class="note">Includes matches involving clubs we cover.</p><div class="cup-grid">
      ${earlier.map((m) => game(m, esc(m.stage || "Cup tie"))).join("")}</div></details>` : ""}`;
}
