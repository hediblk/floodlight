import { COMPS, compBySlug, $, esc, dec, getJSON, shortDate, clubName, share, utcDate, chips } from "./core.js";
import { pitchLines } from "./match.js";

const LINES = [["GK", "Goalkeepers"], ["DEF", "Defenders"], ["MID", "Midfielders"], ["ATT", "Attackers"], ["", "Position not listed"]];
const LINE_OF = { GK: "GK", CB: "DEF", LB: "DEF", RB: "DEF", LWB: "DEF", RWB: "DEF", CDM: "MID", CM: "MID", CAM: "MID", LM: "MID", RM: "MID", LW: "ATT", RW: "ATT", CF: "ATT", ST: "ATT" };
const PROVIDER_LINE = { Goalkeeper: "GK", Defence: "DEF", Midfield: "MID", Offence: "ATT" };
const STATS = ["pace", "shooting", "passing", "dribbling", "defending", "physical"];
const FACES = {
  out: [["PAC", "Pace"], ["SHO", "Shooting"], ["PAS", "Passing"], ["DRI", "Dribbling"], ["DEF", "Defending"], ["PHY", "Physical"]],
  GK: [["DIV", "Diving"], ["HAN", "Handling"], ["KIC", "Kicking"], ["REF", "Reflexes"], ["SPD", "Speed"], ["POS", "Positioning"]],
};
const SPOTS = {
  GK: [[[6, 34]]], LB: [[[24, 9]]], RB: [[[24, 59]]], CB: [[[19, 34]], [[19, 25], [19, 43]]],
  CDM: [[[38, 34]], [[38, 25], [38, 43]]], CM: [[[52, 34]], [[54, 18], [54, 50]]], CAM: [[[68, 34]]],
  LM: [[[60, 9]]], RM: [[[60, 59]]], LW: [[[80, 11]]], RW: [[[80, 57]]], ST: [[[90, 34]], [[88, 25], [88, 43]]],
};
const PARTICLES = new Set(["de", "da", "di", "do", "dos", "del", "der", "van", "von", "ter", "ten", "la", "le", "el", "al", "ben", "bin"]);
let token = 0, state = null;

const edition = (e) => String(e).replace(/^fc\s*(\d+)$/i, "FC $1");
const canUse = (u) => Boolean(u && u.covered > 0 && u.most_used_xi?.slots?.length);
const rated = (p) => p && ["matched", "observed"].includes(p.status) && p.ea;
const observedLabel = (p) => (p.status === "observed" ? '<small class="sq-seen">seen in match sheets, not in the listed squad</small>' : "");
const minutesSource = (s) => (s === "champions-league" ? "Champions League minutes are UEFA's and include stoppage time, so a share can pass 100%." : "League minutes are Understat's, without stoppage time.");
const lineOf = (p) => (rated(p) && p.ea.positions?.length ? LINE_OF[p.ea.positions[0]] || "" : PROVIDER_LINE[p.provider_position] || "");

function surname(name) {
  const words = String(name).trim().split(/\s+/);
  let i = words.length - 1;
  while (i > 1 && PARTICLES.has(words[i - 1].toLowerCase())) i--;
  return words.slice(i).join(" ");
}

export async function showSquad(club, season) {
  const mine = ++token, box = $("p-squad");
  box.innerHTML = '<fieldset class="frame"><legend>Squad</legend><p class="note sq-wait">Loading the squad…</p></fieldset>';
  let squad = null, failed = "";
  try { squad = await getJSON(`squads/${season}/${club.slug}.json`); } catch (err) { failed = err.message; }
  if (mine !== token) return;
  if (!squad) { box.innerHTML = `<fieldset class="frame sq-none"><legend>Squad</legend><p class="note">${!failed || failed === "HTTP 404" ? "Squad data isn't available for this club yet." : `Squad data could not be loaded (${esc(failed)}).`}</p></fieldset>`; return; }
  if (!squad.players.length) { box.innerHTML = `<fieldset class="frame sq-none"><legend>Squad</legend><p class="note">${esc(squad.roster.source)} listed no players for this club on ${esc(shortDate(squad.roster.observed_at))}.</p></fieldset>`; return; }
  const comps = COMPS.map((c) => c.slug).filter((s) => squad.usage?.[s]);
  const clubs = comps.length ? await getJSON("clubs.json").catch(() => ({ clubs: [] })) : { clubs: [] };
  if (mine !== token) return;
  state = { squad, comps, comp: comps[0] || null, mode: canUse(squad.usage?.[comps[0]]) ? "used" : "ideal", byId: new Map(squad.players.map((p) => [p.id, p])), opponents: new Map(clubs.clubs.map((c) => [c.id, c.name])) };
  render();
}

function render(focus) {
  const { squad, comp } = state, u = comp ? squad.usage[comp] : null;
  const inXi = new Set(squad.ideal_xi.slots.map((s) => s.player).filter((id) => id != null));
  $("p-squad").innerHTML = xiFrame(u) + squadTable(squad, inXi, u) + (u ? history(u, inXi) : "");
  if (focus) $("p-squad").querySelector(focus)?.focus();
}

document.addEventListener("click", (e) => {
  const c = e.target.closest("#p-squad [data-sq-comp], #p-squad [data-sq-mode]");
  if (!c || !state) return;
  if (c.dataset.sqComp) { state.comp = c.dataset.sqComp; if (!canUse(state.squad.usage[state.comp])) state.mode = "ideal"; render(`[data-sq-comp="${state.comp}"]`); }
  else { state.mode = c.dataset.sqMode; render(`[data-sq-mode="${state.mode}"]`); }
});

function xiFrame(u) {
  const { squad, byId } = state, used = state.mode === "used", xi = used ? u.most_used_xi : squad.ideal_xi;
  const compLabel = u ? compBySlug[state.comp].label : "", r = squad.ratings;
  const count = {}, seen = {};
  xi.slots.forEach((s) => { count[s.role] = (count[s.role] || 0) + 1; });
  const slots = xi.slots.map((s) => {
    const i = seen[s.role] = (seen[s.role] ?? -1) + 1, line = SPOTS[s.role] || [[[52, 34]]], sp = line[Math.min(count[s.role], line.length) - 1];
    const [along, across] = sp[i] || [sp[0][0], sp[0][1] + 8 * i];
    return { ...s, x: across, y: 105 - along };
  });
  const filled = (p) => (used ? Boolean(p) : rated(p)), ovr = (p) => p.ea?.overall ?? "–", mins = (id) => u?.players?.[id];
  const missingRoles = xi.slots.filter((s) => !filled(byId.get(s.player))).map((s) => s.role), unrated = squad.coverage.players - squad.coverage.matched;
  const names = slots.map((s) => (filled(byId.get(s.player)) ? surname(byId.get(s.player).name) : ""));
  const dots = slots.map((s, i) => {
    const p = byId.get(s.player);
    if (!filled(p)) return `<g class="sq-dot empty"><circle cx="${s.x}" cy="${s.y}" r="3.6"/><text class="sq-ovr" x="${s.x}" y="${s.y + 1}">–</text><text class="sq-name" x="${s.x}" y="${s.y + 7.6}">${s.role} unfilled</text></g>`;
    const full = p.name, twin = names.filter((n) => n === names[i]).length > 1 && full !== names[i];
    const lbl = twin ? `${full[0]}. ${names[i]}` : names[i], fill = Math.max(0, Math.min(1, mins(p.id)?.share ?? 0)) * 100;
    const mark = u ? `<circle class="sq-track" cx="${s.x}" cy="${s.y}" r="3.6"/>${fill ? `<circle class="sq-fill" cx="${s.x}" cy="${s.y}" r="3.6" pathLength="100" stroke-dasharray="${dec(fill)} 100" transform="rotate(-90 ${s.x} ${s.y})"/>` : ""}` : `<circle cx="${s.x}" cy="${s.y}" r="3.6"/>`;
    return `<g class="sq-dot${u ? " used" : ""}"><title>${esc(`${s.role} · ${p.name} · EA overall ${ovr(p)}${u ? ` · ${share(mins(p.id)?.share)} of ${compLabel} minutes` : ""}`)}</title>${mark}<text class="sq-ovr" x="${s.x}" y="${s.y + 1.05}">${ovr(p)}</text><text class="sq-name" x="${s.x}" y="${s.y + 7.6}">${esc(lbl.length > 11 ? `${lbl.slice(0, 10)}…` : lbl)}</text></g>`;
  }).join("");
  const list = slots.map((s) => {
    const p = byId.get(s.player), ms = u ? `<span class="sq-share">${filled(p) ? `${share(mins(p.id)?.share)}<span class="vh"> of ${esc(compLabel)} minutes</span>` : ""}</span>` : "";
    const cls = [filled(p) ? "" : "empty", u ? "used" : ""].filter(Boolean).join(" ");
    return `<li${cls ? ` class="${cls}"` : ""}><span class="sq-role">${s.role}</span>${filled(p) ? `<span class="sq-who">${esc(p.name)}${observedLabel(p)}</span>${ms}<b><span class="vh">EA overall </span>${ovr(p)}</b>` : `<span class="sq-who">Unfilled: no ${used ? "listed player played" : "rated player listed"} here</span>${ms}<b aria-hidden="true">–</b>`}</li>`;
  }).join("");
  const ctl = u ? `<div class="sq-ctl"><div class="chips" role="group" aria-label="Competition">${state.comps.map((slug) => { const c = state.squad.usage[slug]; return `<button type="button" class="chip" data-sq-comp="${slug}" aria-pressed="${slug === state.comp}">${esc(compBySlug[slug].label)} <span>${c.covered}/${c.games}<span class="vh"> games covered</span></span></button>`; }).join("")}</div><div class="chips" role="group" aria-label="XI">${chips([["ideal", "Ideal"], ...(canUse(u) ? [["used", "Most used"]] : [])], state.mode, "sq-mode")}</div></div>` : "";
  const why = [];
  if (used) {
    if (missingRoles.length) why.push(`No player with ${compLabel} minutes fills ${missingRoles.join(", ")}.`);
    const ratedXi = xi.slots.map((s) => byId.get(s.player)).filter((p) => rated(p) && p.ea.overall != null);
    const mean = ratedXi.length === 11 ? ratedXi.reduce((t, p) => t + p.ea.overall, 0) / 11 : null;
    return `<fieldset class="frame sq-xi"><legend>Most used XI · ${esc(compLabel)}</legend>${ctl}<p class="mp-key sq-sum"><span>Formation <b>${esc(xi.formation)}</b></span>${mean == null ? "" : `<span>Mean EA overall <b>${dec(mean)}</b></span>`}<span>Covered <b>${u.covered}/${u.games}</b> games</span></p>
      <div class="sq-xi-in"><div class="mp-pitch sq-pitch"><svg viewBox="-3 -3 74 111" role="img" aria-label="${esc(`${squad.name}'s most used ${compLabel} XI in a ${xi.formation}, attacking upwards; each ring fills with the player's share of minutes. The same eleven are listed with their roles.`)}"><g class="pitch" transform="matrix(0 -1 1 0 0 105)">${pitchLines(68)}</g>${dots}</svg></div><ol class="sq-list" aria-label="Most used XI, goalkeeper to attack">${list}</ol></div>
      <p class="note">Most ${esc(compLabel)} minutes in each ${esc(xi.formation)} role, from ${u.covered} of ${u.games} games with a full match sheet; rings fill with the share of minutes. ${why.join(" ")} ${minutesSource(state.comp)} Dot number: EA overall (${esc(edition(r.edition))}).</p></fieldset>`;
  }
  if (xi.status === "provisional") why.push(unrated > 0 ? `Provisional: ${unrated} squad ${unrated === 1 ? "player has" : "players have"} no EA rating, so a stronger XI could exist.` : "Provisional: the squad's ratings don't settle every role.");
  else if (xi.status === "insufficient_coverage") why.push("Too few squad players are rated to pick a full XI.");
  if (missingRoles.length) why.push(`No rated player fills ${missingRoles.join(", ")}.`);
  if (u) why.push(`Each ring fills with the player's share of ${compLabel} minutes.`);
  return `<fieldset class="frame sq-xi"><legend>Ideal XI · EA ratings</legend>${ctl}<p class="mp-key sq-sum"><span>Formation <b>${esc(xi.formation)}</b></span>${xi.mean_overall == null ? "" : `<span>Mean EA overall <b>${dec(xi.mean_overall)}</b></span>`}<span>Rated <b>${squad.coverage.matched}/${squad.coverage.players}</b> of the squad</span>${u ? `<span>Covered <b>${u.covered}/${u.games}</b> games</span>` : ""}${xi.status === "complete" ? "" : `<span class="sq-plate">${xi.status === "provisional" ? "Provisional" : "Too few rated players"}</span>`}</p>
    <div class="sq-xi-in"><div class="mp-pitch sq-pitch"><svg viewBox="-3 -3 74 111" role="img" aria-label="${esc(`${squad.name}'s best EA-rated XI in a ${xi.formation}, attacking upwards.${u ? ` Each ring fills with the player's share of ${compLabel} minutes.` : ""} The same eleven are listed with their roles.`)}"><g class="pitch" transform="matrix(0 -1 1 0 0 105)">${pitchLines(68)}</g>${dots}</svg></div><ol class="sq-list" aria-label="Ideal XI, goalkeeper to attack">${list}</ol></div>
    <p class="note">Best EA-rated XI from listed positions, everyone available. ${why.join(" ")} Ratings: ${esc(r.source)}, ${esc(edition(r.edition))}, ${esc(utcDate(r.snapshot_date.slice(0, 10), { day: "numeric", month: "short", year: "numeric" }))}. EA overall rates players, not the club's strength.</p></fieldset>`;
}

function squadTable(squad, inXi, u) {
  const obs = squad.roster.observed_at, at = new Date(obs);
  const ageOn = (dob) => { if (!dob) return null; const [y, m, d] = dob.split("-").map(Number); return at.getUTCFullYear() - y - (at.getUTCMonth() + 1 < m || (at.getUTCMonth() + 1 === m && at.getUTCDate() < d) ? 1 : 0); };
  const extra = !u ? [] : [["ST", "Starts"], ["SUB", "Substitute appearances"], ["MIN", "Minutes"], ["MIN%", "Share of available minutes"], ...(state.comp === "champions-league" ? [] : [["xG90", "Shot xG per 90 minutes"], ["xA90", "Expected assists per 90 minutes"]])];
  const uCells = (p) => {
    if (!extra.length) return "";
    const m = u?.players?.[p.id];
    if (!m) return "<td>–</td>".repeat(extra.length);
    const p90 = (v) => (v == null || m.minutes < 90 ? "–" : dec((v / m.minutes) * 90, 2));
    return [m.starts, m.sub, m.minutes, share(m.share), ...(extra.length > 4 ? [p90(m.xg), p90(m.xa)] : [])].map((v, i) => `<td${i ? "" : ' class="sq-u0"'}>${v ?? "–"}</td>`).join("");
  };
  const cols = `<colgroup><col class="sq-c-name"><col class="sq-c-ovr"><col class="sq-c-age"><col class="sq-c-pos">${extra.map(([a]) => `<col class="sq-c-u${a === "MIN" || a === "MIN%" ? " w" : ""}">`).join("")}${STATS.map(() => "<col>").join("")}</colgroup>`;
  const tables = LINES.map(([key, label]) => [key, label, squad.players.filter((p) => lineOf(p) === key).sort((a, b) => (rated(b) ? b.ea.overall : -1) - (rated(a) ? a.ea.overall : -1) || a.name.localeCompare(b.name))]).filter(([, , rs]) => rs.length).map(([key, label, rows]) => {
    const faces = FACES[key === "GK" ? "GK" : "out"];
    const body = rows.map((p) => {
      const xi = inXi.has(p.id) ? '<span class="sq-mark" title="In the ideal XI" aria-hidden="true">XI</span><span class="vh">Ideal XI: </span>' : '<span class="sq-mark none" aria-hidden="true"></span>';
      const head = `<th scope="row" class="l sq-player" title="${esc(p.name)}">${xi}<span class="sq-nm">${esc(p.name)}</span>${observedLabel(p)}</th>`, age = ageOn(p.dob) ?? "–";
      if (!rated(p)) return `<tr class="unrated">${head}<td>–</td><td>${age}</td><td class="l">–</td>${uCells(p)}<td class="l sq-nr" colspan="6">not rated${p.status === "ambiguous" ? " · EA match unclear" : ""}</td></tr>`;
      return `<tr>${head}<td class="sq-ovr-c">${p.ea.overall}</td><td>${age}</td><td class="l sq-pos" title="${esc(p.ea.positions.join(" "))}">${esc(p.ea.positions.join(" "))}</td>${uCells(p)}${STATS.map((k) => { const v = p.ea[k]; return `<td${v == null ? "" : v >= 80 ? ' class="b"' : v < 60 ? ' class="off"' : ""}>${v ?? "–"}</td>`; }).join("")}</tr>`;
    }).join("");
    return `<h3 class="dgroup">${label} <span>${rows.length}</span></h3><table class="board sq-table${u ? " used" : ""}">${cols}<thead><tr><th scope="col" class="l sq-player">Player</th><th scope="col"><abbr title="EA overall">OVR</abbr></th><th scope="col">Age</th><th scope="col" class="l">EA pos</th>${extra.map(([a, t], i) => `<th scope="col"${i ? "" : ' class="sq-u0"'}><abbr title="${t}">${a}</abbr></th>`).join("")}${faces.map(([a, t]) => `<th scope="col"><abbr title="${t}">${a}</abbr></th>`).join("")}</tr></thead><tbody>${body}</tbody></table>`;
  }).join("");
  const unrated = squad.coverage.players - squad.coverage.matched, seen = squad.players.filter((p) => p.status === "observed").length;
  return `<fieldset class="frame sq-squad"><legend>Squad · EA ratings${u ? ` and ${esc(compBySlug[state.comp].label)} minutes` : ""}</legend><div class="scroll sq-scroll">${tables}</div>
    <p class="note">${squad.coverage.players} players listed by ${esc(squad.roster.source)} on ${esc(shortDate(obs))}, by EA position and overall. ${unrated ? `${unrated} not rated (no confident EA match). ` : ""}${seen ? `${seen} more seen in two or more match sheets; membership unknown, and they count toward playing time, not the ideal XI. ` : ""}${esc(squad.ratings.source)} ${esc(edition(squad.ratings.edition))} ratings; 80+ bold, under 60 dim.</p>
    ${u ? `<p class="note">From ${u.covered} of ${u.games} ${esc(compBySlug[state.comp].label)} games with a full match sheet; MIN% = minutes ÷ (90 × ${u.covered}); a dash is unknown, not zero. ${minutesSource(state.comp)} ${extra.length > 4 ? "xG90 and xA90 from Understat, 90+ minutes. " : "No xG per 90 for UEFA games. "}Competitions are never added together.</p>` : ""}</fieldset>`;
}

function history(u, inXi) {
  const { byId, opponents } = state, compLabel = compBySlug[state.comp].label;
  let prev = null;
  const rows = [...(u.games_list || [])].sort((a, b) => a.kickoff.localeCompare(b.kickoff)).map((g) => {
    const st = g.starters || [];
    let rot = "–";
    if (st.length === 11) { if (prev) { const ch = st.filter((id) => !prev.includes(id)).length; rot = ch ? `${ch} change${ch === 1 ? "" : "s"}` : "Unchanged"; } prev = st; }
    else if (g.status === "partial") rot = "Starters not all identified";
    const who = opponents.get(g.opponent_id), heat = state.comp === "champions-league" && g.status !== "missing";
    const link = `<a class="sq-go" href="#match/${state.comp}/${g.fixture_id}" aria-label="${esc(`Match page${heat ? " and heatmap" : ""}${who ? ` against ${who}` : ""}`)}">${heat ? "Heatmap " : ""}→</a>`;
    const date = `<td class="l sq-h-date">${esc(shortDate(g.kickoff))}</td><td class="l sq-h-opp">${who ? clubName(g.opponent_id, who, "inline") : "Unknown opponent"}</td>`;
    if (g.status === "missing") return `<tr class="missing">${date}<td class="l sq-nr" colspan="3">No match sheet for this game</td><td class="sq-h-go">${link}</td></tr>`;
    const known = st.map((id) => byId.get(id)), ord = (p) => LINES.findIndex(([k]) => k === (p ? lineOf(p) : ""));
    const strip = known.map((p, i) => ({ p, id: st[i] })).sort((a, b) => ord(a.p) - ord(b.p)).map(({ p, id }) => `<i class="${p ? (inXi.has(id) ? "on" : "") : "unk"}" title="${esc(p ? p.name : "Not in the current squad")}"></i>`).join("") + '<i class="unk"></i>'.repeat(Math.max(0, 11 - st.length));
    const spoken = `Starters: ${known.map((p) => (p ? p.name : "a player not in the current squad")).join(", ")}${st.length < 11 ? `; ${11 - st.length} not identified` : ""}.`;
    return `<tr>${date}<td class="l"><span class="sq-strip" aria-hidden="true">${strip}</span><span class="vh">${esc(spoken)}</span></td><td>${g.ideal_started ?? "–"}/11</td><td class="sq-h-rot">${rot}</td><td class="sq-h-go">${link}</td></tr>`;
  }).reverse().join("");
  return `<fieldset class="frame sq-hist"><legend>XI history · ${esc(compLabel)}</legend><div class="scroll"><table class="board sq-htable"><thead><tr><th scope="col" class="l">Date</th><th scope="col" class="l">Opponent</th><th scope="col" class="l">Starters</th><th scope="col"><abbr title="Ideal-XI players starting">Ideal</abbr></th><th scope="col">Rotation</th><th scope="col"><span class="vh">Match page</span></th></tr></thead><tbody>${rows || `<tr><td class="l sq-nr" colspan="6">No ${esc(compLabel)} games played yet.</td></tr>`}</tbody></table></div>
    <p class="note">Newest first. Bulbs: starters from goalkeeper to attack; lit = ideal XI, dashed = not identified. Rotation = starters changed since the last fully identified XI.${state.comp === "champions-league" ? " Heatmap links open the activity map." : ""}</p></fieldset>`;
}
