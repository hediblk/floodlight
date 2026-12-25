import { $, esc, chips, clock, clubName, dateText, dayKey, utcDate, getJSON, num, pct1, setStatus, shortDate, callScore } from "./core.js";
import { isFinalStage, isSemiStage, pairTwoLegs, tieRule, winnerOf } from "./cups.js";
import { cupBoard, loadExtra, PENDING } from "./matches.js";

export const CUPS = [
  { slug: "fa-cup", label: "FA Cup" },
  { slug: "carabao-cup", label: "Carabao Cup" },
  { slug: "copa-del-rey", label: "Copa del Rey" },
  { slug: "dfb-pokal", label: "DFB-Pokal" },
  { slug: "coppa-italia", label: "Coppa Italia" },
  { slug: "coupe-de-france", label: "Coupe de France" },
];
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
const day = { weekday: "short", day: "numeric", month: "short" };
const kickoff = (m) => m.provisional ? `${utcDate(m.kickoff, day)} · provisional` : dateText(m.kickoff, day) + (m.score ? "" : `, ${clock(m.kickoff)}`);
const dates = (games) => {
  const [a, b] = [games[0], games.at(-1)].map((m) => new Date(m.kickoff));
  return dayKey(a) === dayKey(b) ? shortDate(a) : a.getMonth() === b.getMonth() ? `${a.getDate()}–${shortDate(b)}` : `${shortDate(a)} – ${shortDate(b)}`;
};

function fixture(m, cls, content) {
  return m.extra ? `<a class="${cls}" href="${matchLink(m)}">${content}</a>` : `<div class="${cls}">${content}</div>`;
}

function matchStatus(m) {
  if (m.score) return "";
  if (m.status === "IN_PLAY") return "In play";
  if (m.status === "TIMED" && Date.parse(m.kickoff) <= Date.now()) return "Result pending";
  return PENDING[m.status] || "";
}

function sides(m, values, highlight, routes = []) {
  return ["home", "away"].map((side, i) =>
    `<span class="tm${highlight === m[side] ? " win" : ""}">${clubName(m[side + "_id"], m[side])}<em>${values[i] ?? ""}</em>${routes[i] ? `<small>${routes[i]}</small>` : ""}</span>`
  ).join("");
}

const head = (title, date, label) => `<span class="cup-round">${title ? `<b>${title}</b>` : ""}<time>${date}</time><span>${label}</span></span>`;
const link = (m, text) => `${text}${m.extra ? " →" : ""}`;

function game(m, title = "", routes) {
  let label = matchStatus(m), values = [], highlight = null;
  if (m.score) {
    highlight = winnerOf([m])?.name;
    label = !highlight ? missingShootout : m.pens ? "Penalties" : m.ended === "AET" ? "After extra time" : "";
    values = m.score.map((goals, i) => m.pens ? `${goals} (${m.pens[i]})` : goals);
  } else if (!label && m.ko) {
    const final = m.ko.finalMatch;
    label = final ? "Pick, 90 min" : "To advance";
    const [home, away] = final ? callScore(m) : [m.ko.homeP, m.ko.awayP];
    values = final ? [home, away] : [pct1(home), pct1(away)];
    if (home !== away) highlight = home > away ? m.home : m.away;
  }
  return fixture(m, "tie", head(title, link(m, kickoff(m)), label) + sides(m, values, highlight, routes));
}

function twoLegTie(legs, title, winner) {
  const [a, b] = legs;
  const next = legs.find((m) => !m.score);
  let label = next && matchStatus(next), values = [], highlight = winner?.name;
  if (!b) label ||= "One leg confirmed";
  else if (!next) {
    label = winner ? "Aggregate" : missingShootout;
    values = [a.score[0] + b.score[1], a.score[1] + b.score[0]];
  } else if (!label && next.ko && legs.every((m) => m.extra)) {
    label = "To advance";
    const p = next === a ? next.ko.homeP : next.ko.awayP;
    values = [pct1(p), pct1(1 - p)];
    if (p !== 0.5) highlight = p > 0.5 ? a.home : a.away;
  }
  const links = legs.map((m) => {
    const extra = m.pens ? ` (${m.pens.join("–")} pens)` : m.ended === "AET" ? " aet" : "";
    return fixture(m, "cup-date", `At ${esc(m.home)}<span>${link(m, m.score ? m.score.join("–") + extra : matchStatus(m) || kickoff(m))}</span>`);
  });
  return `<div class="tie">${head(title, "", label)}${sides(a, values, highlight)}${links.join("")}</div>`;
}

function finalSlots(winners, ties) {
  const slots = [0, 1].map((i) => {
    const winner = winners[i], tie = ties[i]?.[0];
    return `<span class="tm${winner ? " win" : ""}">${winner ? clubName(winner.id, winner.name) : tie ? `${esc(tie.home)} or ${esc(tie.away)}` : "To be decided"}</span>`;
  });
  return `<div class="tie direct">${head("Final", "Date to be confirmed", "")}${slots.join("")}</div>`;
}

function headline(comp, season, { final, status, trophy, name, games }) {
  const winner = final && winnerOf([final]);
  const lead = winner || trophy?.contenders[0];
  let caption, number = "";
  if (winner) {
    const home = winner.name === final.home, own = (score) => (home ? score : score.slice().reverse()).join("–");
    number = own(final.score);
    const how = final.pens ? ` ${own(final.pens)} on penalties` : final.ended === "AET" ? " after extra time" : "";
    const date = kickoff(final);
    caption = `Beat <b>${esc(home ? final.away : final.home)}</b>${how} · ${final.extra ? `<a href="${matchLink(final)}">${date} →</a>` : date}`;
  } else if (trophy) {
    number = `${num(lead.trophy * 100)}<sup>%</sup>`;
    caption = lead.opp ? `In the final against <b>${esc(lead.opp)}</b>` : lead.inFinal ? "In the final" : `<b>${pct1(lead.final)}</b> to reach the final`;
  } else if (status || final || !games.length) {
    caption = status || `<b>${name}</b>${games.length ? ` · ${dates(games)}` : ""}`;
  } else {
    const left = games.filter((m) => !m.score).length, n = left || games.length;
    number = `${n}<sup>${n === 1 ? "TIE" : "TIES"}</sup>`;
    caption = `${left ? "Still to play" : "Played"} in the <b>${esc(name)}</b>`;
  }
  return `<fieldset class="frame hero"><legend>${comp.label} · ${esc(season)}${lead ? " · Winner" : ""}</legend>
    <div class="hero-in"><div class="who"><h1>${lead ? clubName(lead.id, lead.name, "hero") : comp.label}</h1>
      <p class="caption">${caption}</p></div>${number ? `<div class="numeral on">${number}</div>` : ""}
    </div></fieldset>`;
}

function roundDraw(round, previous) {
  // Follow known winners only. The order of fixtures cannot predict the next draw.
  const through = new Map();
  for (const m of previous?.games || []) {
    const winner = winnerOf([m]);
    if (!winner) continue;
    const home = winner.name === m.home, own = (score) => (home ? score : score.slice().reverse()).join("–");
    through.set(winner.id ?? winner.name, `beat ${esc(home ? m.away : m.home)} ${own(m.score)}${m.pens ? ` (${own(m.pens)} pens)` : m.ended === "AET" ? " aet" : ""}`);
  }
  const ties = round.games.map((m) => game(m, "", [through.get(m.home_id ?? m.home), through.get(m.away_id ?? m.away)]));
  return `<fieldset class="frame"><legend>${esc(round.name)} · ${dates(round.games)}</legend>
    <div class="cup-grid">${ties.join("")}</div></fieldset>`;
}

function finals(comp, semis, final, tournaments) {
  const twoLegs = tieRule(comp.slug, "Semifinals", semis)?.legs === 2;
  const confirmed = final && ![final.home, final.away].includes("To be confirmed");
  const tracked = confirmed ? final.extra : semis.length === (twoLegs ? 4 : 2) && semis.every((m) => m.extra);
  const trophy = tracked ? tournaments.find((t) => t.comp === comp.slug && t.format === (confirmed ? "final" : "semis")
    && Date.parse(t.nextKickoff) > Date.now()) : null;
  const pairs = pairTwoLegs(semis, comp.slug);
  const ties = [...new Set(semis.map((m) => pairs.get(m.id) || [m]))];
  const winners = ties.map((legs) => twoLegs && legs.length < 2 ? null : winnerOf(legs));
  const unresolved = ties.some((legs, i) => !winners[i] && (!twoLegs || legs.length === 2) && legs.every((m) => m.score));
  const status = confirmed ? matchStatus(final) || (final.score && missingShootout)
    : unresolved ? missingShootout : semis.map(matchStatus).find(Boolean);
  const draw = ties.map((legs, i) => {
    return twoLegs ? twoLegTie(legs, "Semi-final", winners[i]) : game(legs[0], "Semi-final");
  });
  // A one-off final that is over says it all in the hero.
  const html = !semis.length && winnerOf([final]) ? "" : `<div class="cup-layout">
    <fieldset class="frame"><legend>${semis.length ? "Road to the final" : "Final"}</legend>
      <div class="cup-draw">${draw.length ? `<div class="cup-feeders">${draw.join("")}</div>` : ""}
        ${final ? game(final, semis.length ? "Final" : "") : finalSlots(winners, ties)}</div>
    </fieldset>
    ${trophy ? `<fieldset class="frame"><legend>Chances</legend>${cupBoard(trophy)}
      <p class="note">${final?.p ? `Level after 90 minutes: ${pct1(final.p[1])}. ` : ""}${esc(trophy.rules)}.</p></fieldset>` : ""}
  </div>`;
  return { name: semis.length ? "Semi-finals & final" : "Final", html, status, final, trophy, games: confirmed ? [final] : semis };
}

function cupGames(slug, draw, extra) {
  const byId = new Map(draw?.matches.map((m) => [m.id, m]));
  const newerDraw = Date.parse(draw?.generated_at) > Date.parse(extra.generated_at);
  for (const m of extra.matches) {
    if (m.comp !== slug) continue;
    const tie = byId.get(m.id);
    if (!tie) {
      byId.set(m.id, m);
      continue;
    }
    const same = tie.kickoff === m.kickoff && tie.home === m.home && tie.away === m.away
      && tie.status === m.status && Boolean(tie.neutral) === Boolean(m.neutral);
    // Keep completed results and shootouts even when the other feed is still catching up.
    if (tie.score && !m.score) continue;
    if (tie.pens && !m.pens && String(tie.score) === String(m.score)) continue;
    if (newerDraw && (!m.score || tie.score)) {
      if (!same || String(tie.score) !== String(m.score)) continue;
      if (tie.ended && (tie.ended !== m.ended || String(tie.pens) !== String(m.pens))) continue;
    }
    byId.set(m.id, { ...m, stage: m.stage || tie.stage, provisional: !m.score && same && tie.provisional });
  }
  return [...byId.values()].filter((m) => m.status !== "CANCELLED").sort((a, b) => a.kickoff.localeCompare(b.kickoff));
}

export async function showCup(comp) {
  const root = $("cup-view");
  root.dataset.slug = comp.slug;
  document.title = `${comp.label} · Floodlight`;
  root.innerHTML = '<p class="note" role="status">Loading draw…</p>';
  const domestic = CUPS.includes(comp);
  const [extra, file] = await Promise.all([
    loadExtra(), domestic ? getJSON(`cups/${comp.slug}.json`).catch(() => null) : null,
  ]);
  if (root.hidden || root.dataset.slug !== comp.slug) return;
  const draw = file && file.season === extra.season ? file : null;
  const updated = draw?.generated_at || extra.generated_at;
  setStatus(updated);
  const games = cupGames(comp.slug, draw, extra);
  if (!games.length) {
    const message = updated ? `No confirmed ${comp.label} fixtures for this season.` : `The ${comp.label} schedule is unavailable.`;
    root.innerHTML = `<p class="note" role="status">${message}</p>`;
    return;
  }
  const semis = games.filter((m) => isSemiStage(m.stage));
  const final = games.find((m) => domestic ? isFinalStage(m.stage) : !isSemiStage(m.stage));
  const last = semis.length || final ? finals(comp, semis, final, extra.tournaments) : null;
  const stages = new Map();
  for (const m of games) {
    if (isSemiStage(m.stage) || m === final) continue;
    const name = (m.stage || "Cup ties").replace("Quarterfinals", "Quarter-finals");
    if (!stages.has(name)) stages.set(name, { name, games: [] });
    stages.get(name).games.push(m);
  }
  const rounds = [...stages.values()];
  const ongoing = rounds.findIndex((r) => r.games.some((m) => !m.score));
  if (last) rounds.push(last);
  const current = ongoing < 0 ? rounds.length - 1 : ongoing;
  const options = rounds.map((r, i) => [i, r.name]);
  const note = domestic && !draw ? "Only fixtures involving tracked clubs are available." : "";
  root.innerHTML = `${headline(comp, extra.season, rounds[current])}
    ${rounds.length > 1 ? `<div class="chips" id="cup-rounds" role="group" aria-label="Round">${chips(options, current, "round")}</div>` : ""}
    <div id="cup-bracket" aria-live="polite"></div>
    ${note ? `<p class="note">${note}</p>` : ""}`;
  function select(i) {
    const round = rounds[i];
    $("cup-bracket").innerHTML = round.html ?? roundDraw(round, rounds[i - 1]);
  }
  select(current);
  const nav = $("cup-rounds");
  if (nav) {
    const active = nav.querySelector('[aria-pressed="true"]');
    nav.scrollLeft = active.offsetLeft + (active.offsetWidth - nav.clientWidth) / 2;
    nav.onclick = (event) => {
      const button = event.target.closest("button");
      if (!button) return;
      nav.querySelector('[aria-pressed="true"]').setAttribute("aria-pressed", "false");
      button.setAttribute("aria-pressed", "true");
      select(+button.dataset.round);
    };
  }
}
