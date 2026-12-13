import {
  COMPS, compBySlug, $, esc, getJSON, setStatus, clock, shortDate, dayKey, parseDay, shiftDay, verdict, pick, pct1, dec,
  expandable, bulb, outcome, callScore, clubName, num, pct, loadForm, formDots, streak, meetings, xgBy, askData,
  when as forecastTime, loadSlugs, chips, utcDate, boardTable,
} from "./core.js";
import { renderScorecardTable } from "./scorecard.js";
import { cardChips, offerCard, roundCard } from "./cards.js";
import { showScan, scanCount } from "./scan.js";

const OUTCOMES = ["Home win", "Draw", "Away win"];
export const PENDING = { POSTPONED: "Postponed", SUSPENDED: "Suspended", CANCELLED: "Cancelled" };
const STAKES = {
  league: [["title", "Title", "Title race"], ["ucl", "Top 4", "Top-four race"], ["releg", "Drop", "Relegation battle"]],
  ucl: [["title", "Winner", "Trophy race"], ["top8", "Top 8", "Top-eight race"], ["top24", "Top 24", "Top-24 race"]],
};
export const stakeKinds = (slug) => STAKES[slug === "champions-league" ? "ucl" : "league"];
export const BIG_STAKE = { title: 8, ucl: 15, releg: 15, top8: 30, top24: 30 };
export const stakeNow = (t, key) => (key === "top8" ? t.r16 : key === "top24" ? t.r16 + t.playoff : t[key]);

let data = null, comp = "all", lens = "score", day = null, slide = null, dragOffset = 0, matterShown = false;
const SPARE = 8, SLIDE = { duration: 260, easing: "cubic-bezier(.2, .8, .2, 1)" }, still = matchMedia("(prefers-reduced-motion: reduce)");

async function load() {
  if (data) return data;
  const [index, slugs, ...files] = await Promise.all([getJSON("index.json"), loadSlugs(), ...COMPS.map((c) => getJSON(`matches/${c.slug}.json`).catch(() => null))]);
  const byDay = new Map(), comps = [];
  files.forEach((file, i) => {
    if (!file) return;
    const slug = COMPS[i].slug;
    comps.push({ slug, file });
    for (const m of file.matches) {
      const k = dayKey(new Date(m.kickoff));
      (byDay.get(k) || byDay.set(k, []).get(k)).push({ comp: slug, m });
    }
  });
  for (const list of byDay.values()) list.sort((a, b) => a.m.kickoff.localeCompare(b.m.kickoff));
  data = { byDay, comps, slugs, latest: index.reduce((a, b) => (a.generated_at > b.generated_at ? a : b)), missing: COMPS.filter((_, i) => !files[i]).map((c) => c.label) };
  return data;
}

export async function showMatches(param) {
  document.title = "Matches · Floodlight";
  try { await load(); } catch (err) { $("m-day").innerHTML = `<p class="note">Matches could not be loaded (${esc(err.message)}).</p>`; return; }
  await loadForm().catch(() => {});
  setStatus(data.latest.generated_at);
  const scan = /^scan(\?|$)/.test(param || "");
  $("view-matches").classList.toggle("scan", scan);
  $("m-mode-fx").setAttribute("aria-current", String(!scan));
  $("m-mode-scan").setAttribute("aria-current", String(scan));
  if (scan) { document.title = "Scanner · Floodlight"; return showScan(data, param.slice(5)); }
  $("m-scan-n").textContent = scanCount(data);
  const next = /^\d{4}-\d{2}-\d{2}$/.test(param || "") ? param : dayKey(new Date());
  slide = day && next !== day ? { days: Math.round((parseDay(next) - parseDay(day)) / 864e5), from: dragOffset } : null;
  dragOffset = 0; day = next;
  $("m-mode-fx").href = `#matches/${day}`;
  render();
  slide = null;
  if (!matterShown) { matterShown = true; await renderMatter(); }
}

const visible = (k) => (data.byDay.get(k) || []).filter((x) => comp === "all" || x.comp === comp);
function render() { renderDays(); renderChips(); renderDay(); renderScorecardTable(lens); }

const cellWidth = (tr) => tr.offsetWidth / (2 * SPARE + 1);
const maxReach = (tr) => cellWidth(tr) * (SPARE - (Number(getComputedStyle(tr.parentElement).getPropertyValue("--n")) || 9) / 2);
const slideTrack = (tr, from) => { if (!still.matches && from) tr.animate([{ transform: `translateX(${from}px)` }, { transform: "none" }], SLIDE); };

function renderDays() {
  const today = dayKey(new Date()), cells = [];
  for (let i = -SPARE; i <= SPARE; i++) {
    const k = shiftDay(day, i), d = parseDay(k), n = visible(k).length;
    cells.push(`<a class="day${n ? "" : " empty"}" href="#matches/${k}" draggable="false"${k === day ? ' aria-current="date"' : ""}${Math.abs(i) > 4 ? ' tabindex="-1" aria-hidden="true"' : ""} aria-label="${esc(d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" }))}, ${n} matches">
      <span class="wd">${k === today ? "Today" : d.toLocaleDateString("en-GB", { weekday: "short" })}</span><span class="dn">${d.getDate()}</span>
      <span class="mo">${d.toLocaleDateString("en-GB", { month: "short" })}</span><span class="ct">${n ? `${n} game${n > 1 ? "s" : ""}` : "–"}</span></a>`);
  }
  $("days").innerHTML = `<a class="step" href="#matches/${shiftDay(day, -1)}" aria-label="Previous day">‹</a><div class="day-row"><div class="day-track" style="--total:${2 * SPARE + 1}">${cells.join("")}</div></div><a class="step" href="#matches/${shiftDay(day, 1)}" aria-label="Next day">›</a>`;
  if (slide) {
    const tr = $("days").querySelector(".day-track"), w = cellWidth(tr), reach = maxReach(tr) / w;
    slideTrack(tr, Math.max(-reach, Math.min(reach, slide.days)) * w + slide.from);
  }
}

let drag = null, dragged = false;
$("days").addEventListener("pointerdown", (e) => {
  const row = e.target.closest(".day-row");
  if (row && e.button === 0) drag = { id: e.pointerId, x: e.clientX, y: e.clientY, dx: 0, live: false, row, track: row.firstElementChild };
});
$("days").addEventListener("pointermove", (e) => {
  if (!drag || e.pointerId !== drag.id) return;
  const dx = e.clientX - drag.x;
  if (!drag.live) {
    if (Math.abs(dx) < 6) return;
    if (Math.abs(e.clientY - drag.y) > Math.abs(dx)) { drag = null; return; }
    drag.live = true; drag.row.setPointerCapture(e.pointerId); drag.row.classList.add("dragging");
    drag.track.getAnimations().forEach((a) => a.cancel());
  }
  const max = maxReach(drag.track);
  drag.dx = Math.max(-max, Math.min(max, dx));
  drag.track.style.transform = `translateX(${drag.dx}px)`;
});
function endDrag(e) {
  if (!drag || e.pointerId !== drag.id) return;
  const { live, dx, row, track } = drag; drag = null;
  if (!live) return;
  row.classList.remove("dragging");
  dragged = true; setTimeout(() => { dragged = false; });
  const shift = e.type === "pointercancel" ? 0 : -Math.sign(dx) * Math.round(Math.abs(dx) / cellWidth(track) + 0.2);
  track.style.transform = "";
  if (!shift) return slideTrack(track, dx);
  dragOffset = dx; location.hash = `#matches/${shiftDay(day, shift)}`;
}
$("days").addEventListener("pointerup", endDrag);
$("days").addEventListener("pointercancel", endDrag);
$("days").addEventListener("click", (e) => { if (dragged) { e.preventDefault(); e.stopPropagation(); } }, true);
$("days").addEventListener("dragstart", (e) => e.preventDefault());

function renderChips() {
  const all = data.byDay.get(day) || [];
  $("m-chips").innerHTML = chips([{ slug: "all", label: "All" }, ...COMPS].map((c) => [c.slug, c.label, c.slug === "all" ? all.length : all.filter((x) => x.comp === c.slug).length]), comp, "comp");
}
$("m-chips").addEventListener("click", (e) => { const b = e.target.closest("button[data-comp]"); if (b) { comp = b.dataset.comp; render(); } });
$("m-lens").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-lens]");
  if (!b || b.dataset.lens === lens) return;
  lens = b.dataset.lens;
  $("m-lens").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  render();
});

const xgVerdict = (m) => (!m.score || !m.p ? null : { won: "hit", lost: "miss", level: "level" }[m.miss?.xg] || "none");

function renderDay() {
  const list = visible(day), title = parseDay(day).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  const calls = list.map((x) => verdict(x.m)).filter(Boolean), hits = calls.filter((v) => v.hit).length;
  const xgSum = () => {
    const n = { hit: 0, miss: 0, level: 0, none: 0 };
    list.map((x) => xgVerdict(x.m)).filter(Boolean).forEach((k) => n[k]++);
    return [n.hit + n.miss ? `favourite had the better chances in <b>${n.hit} of ${n.hit + n.miss}</b>` : "no clear xG winner", n.level && `${n.level} level`, n.none && `${n.none} without xG`].filter(Boolean).join(" · ");
  };
  const summary = list.length ? `${list.length} match${list.length > 1 ? "es" : ""}${calls.length ? ` · ${calls.length} played · ${lens === "xg" ? xgSum() : `model called <b>${hits} of ${calls.length}</b>`}` : ""}` : "No matches in the competitions we cover.";
  const played = list.filter((x) => x.m.score && x.m.p);
  if (played.length) {
    const shown = comp === "all" ? COMPS.filter((c) => played.some((x) => x.comp === c.slug)) : [compBySlug[comp]];
    offerCard("round", () => roundCard(played.map((x) => x.m), { day: { key: day, label: title }, scope: shown.length > 1 ? "All competitions" : stageLabel(shown[0], played) }));
  }
  const nearby = () => {
    const keys = [...data.byDay.keys()].filter((k) => visible(k).length).sort();
    const link = (k, t) => k && `<a href="#matches/${k}">${t} ${esc(parseDay(k).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }))}</a>`;
    return `<p class="jump">${[link(keys.filter((k) => k < day).pop(), "← Previous:"), link(keys.find((k) => k > day), "Next:")].filter(Boolean).join(" · ")}</p>`;
  };
  let html = `<div class="day-head"><h1>${esc(title)}</h1><p>${summary}</p>${list.length ? "" : nearby()}${played.length ? cardChips("round", "how we did") : ""}</div>`;
  const groups = COMPS.map((c) => [c, list.filter((x) => x.comp === c.slug)]).filter(([, rows]) => rows.length);
  if (groups.length) {
    const lone = groups.length === 1;
    html += `<fieldset class="frame comp-day"><legend>${esc(lone ? stageLabel(...groups[0]) : "Fixtures")}</legend>${groups.map(([c, rows]) =>
      `${lone ? "" : `<h3 class="dgroup">${esc(stageLabel(c, rows))}</h3>`}<div class="mlist">${rows.map((x) => matchRow(x.m, x.comp, null, "", lens)).join("")}</div>`).join("")}</fieldset>`;
  }
  if (data.missing.length) html += `<p class="note">No fixture data yet for ${esc(data.missing.join(", "))}.</p>`;
  $("m-day").innerHTML = html;
  if (slide && !still.matches) $("m-day").animate([{ opacity: 0, transform: `translateX(${Math.sign(slide.days) * 28}px)` }, { opacity: 1, transform: "none" }], SLIDE);
}

export function stageLabel(c, rows) {
  const md = [...new Set(rows.map((x) => x.m.md).filter(Boolean))], stage = rows[0].m.stage;
  if (stage && stage !== "LEAGUE_STAGE") return `${c.label} · ${stage.replace(/_/g, " ").toLowerCase().replace(/^\w/, (s) => s.toUpperCase())}`;
  return md.length === 1 ? `${c.label} · Matchday ${md[0]}` : c.label;
}

export function probCells(m, labels = ["H", "D", "A"]) {
  if (!m.p) return '<span class="m-probs none">No forecast</span>';
  const top = Math.max(...m.p), actual = m.score ? outcome(m.score) : -1;
  return `<span class="m-probs">${m.p.map((p, i) => `<span class="pc${p === top ? " fav" : ""}${i === actual ? " act" : ""}" data-tip="${esc(`${OUTCOMES[i]}: <b>${(p * 100).toFixed(1)}%</b>${i === actual ? " · happened" : ""}`)}"><i style="background:${bulb(p, top)}"></i><b>${labels[i]}</b>${Math.round(p * 100)}</span>`).join("")}</span>`;
}

function verdictBadge(m, l = "score") {
  const v = verdict(m);
  if (v && l === "xg") {
    const k = xgVerdict(m), [h, a] = m.xg || [];
    const tip = k === "none" ? "No xG for this game" : `xG ${dec(h, 2)}–${dec(a, 2)}: ${k === "level" ? "within 0.5, too close to call" : `the model's favourite ${k === "hit" ? "had" : "gave up"} the better chances`}`;
    return k === "none" ? `<span class="m-verdict wait" title="${tip}">No xG</span>` : `<span class="m-verdict ${k}" title="${esc(tip)}">${{ hit: "Called", miss: "Missed", level: "Level" }[k]}</span>`;
  }
  if (v) return `<span class="m-verdict ${v.hit ? "hit" : "miss"}">${v.hit ? "Called" : "Missed"}${v.exact ? "<em>Exact</em>" : ""}</span>`;
  const reported = PENDING[m.reported || m.status];
  if (reported) return `<span class="m-verdict wait">${reported}</span>`;
  if (new Date(m.kickoff) < Date.now()) return '<span class="m-verdict wait">Result pending</span>';
  if (!m.p) return "";
  const [h, a] = callScore(m);
  return `<span class="m-verdict pick">Pick <b>${h}–${a}</b></span>`;
}

export const spread = (vs) => Math.max(...vs.filter((v) => v != null)) - Math.min(...vs.filter((v) => v != null));
export function stakeLines(m, slug) {
  return (m.stakes?.teams || []).flatMap((t) => stakeKinds(slug).filter(([k]) => t[k]).map(([key, word, race]) => ({ team: t, key, word, race, values: t[key] })))
    .filter((l) => spread(l.values) >= BIG_STAKE[l.key]).sort((a, b) => spread(b.values) - spread(a.values));
}

export function matchSubject(m, competition, fromList = false) {
  const score = m.score?.join("–"), favorite = m.p && (m.p[0] >= m.p[2] ? m.home : m.away);
  const detail = (m.p ? `Pre-match forecast · ${m.score && !m.published ? "reconstructed" : `${m.score ? "published " : ""}${forecastTime(m.at)}`}` : "No pre-match forecast") + (score ? ` · result ${score}` : "");
  const first = !favorite ? "What data is available for this match?" : !score && Math.max(...m.p) <= 0.4 ? "Why is this so close?" : `Why ${score ? "did" : "do"} we favour ${favorite}?`;
  const winner = score && (m.score[0] > m.score[1] ? m.home : m.score[0] < m.score[1] ? m.away : null);
  return {
    kind: "match", competition, fixture_id: m.id, label: `${m.home} v ${m.away}`, crest: m.home_id,
    href: fromList ? `#matches/${dayKey(new Date(m.kickoff))}` : `#match/${competition}/${m.id}`, detail,
    suggestions: score ? [first, `How likely was the ${score} that happened?`, winner ? `Did ${winner} deserve it on chances?` : "Who had the better chances?"]
      : [first, "How did Elo see it?", "What's the likeliest score?"],
  };
}

export function matchRow(m, slug, when = null, note = "", l = "score") {
  const status = m.score ? "FT" : PENDING[m.reported || m.status] ? "–" : clock(m.kickoff), [hs, as] = m.score || ["", ""], win = m.score ? outcome(m.score) : -1;
  const [top] = stakeLines(m, slug), known = top?.values.filter((v) => v != null);
  const stake = top ? `<span class="m-stake" title="${esc(`${top.race}: ${top.team.name} ${num(Math.min(...known))}–${num(Math.max(...known))}%`)}">Stakes</span>` : "";
  return `<div class="mrow" role="button" tabindex="0" aria-expanded="false" data-c="${slug}" data-id="${m.id}" ${askData(matchSubject(m, slug, true))}>
    <span class="m-when">${when ? when(status) : status}</span>
    <span class="m-home${win === 0 ? " won" : ""}">${clubName(m.home_id, m.home)}${formDots(m.home_id, m.kickoff)}</span>
    <span class="m-hs">${hs}</span><span class="m-sep">${m.score ? "–" : "v"}</span><span class="m-as">${as}</span>
    <span class="m-away${win === 2 ? " won" : ""}">${clubName(m.away_id, m.away)}${formDots(m.away_id, m.kickoff)}</span>
    <span class="m-foot">${stake}${probCells(m)}<span class="m-exp">${m.exp ? `${dec(m.exp[0])}–${dec(m.exp[1])}` : ""}</span>${verdictBadge(m, l)}</span>${note}</div>`;
}

export function forecastBlocks(m, links = "") {
  const v = verdict(m), fav = pick(m.p), [ch, ca] = callScore(m), max = m.top[0][2];
  const scores = m.top.map(([h, a, p]) => `<li class="${m.score && m.score[0] === h && m.score[1] === a ? "hit" : ""}${h === ch && a === ca ? " call" : ""}${outcome([h, a]) === fav ? "" : " off"}"><span>${h}–${a}</span><i style="width:${((p / max) * 100).toFixed(0)}%"></i><b>${pct1(p)}</b></li>`).join("");
  const spreadNote = outcome(m.top[0]) !== fav ? `<p class="note">${m.top[0][0]}–${m.top[0][1]} is the likeliest score, but ${fav === 2 ? "an" : "a"} ${OUTCOMES[fav].toLowerCase()} is likelier overall.</p>` : "";
  let call;
  if (v) {
    const res = OUTCOMES[v.actual].toLowerCase().replace("draw", "the draw");
    call = (v.hit ? `<p>Called it: the model picked ${fav === 2 ? "an" : "a"} ${OUTCOMES[fav].toLowerCase()} (<b>${pct1(m.p[fav])}</b>), ${ch}–${ca}.`
      : `<p>Missed it: the model picked ${fav === 2 ? "an" : "a"} ${OUTCOMES[fav].toLowerCase()} (<b>${pct1(m.p[fav])}</b>), ${ch}–${ca}; ${res} had <b>${pct1(v.given)}</b>.`)
      + (v.exact ? " Exact score, too.</p>" : m.p_score != null ? ` The actual ${m.score[0]}–${m.score[1]} had <b>${pct1(m.p_score)}</b>.</p>` : ` The actual ${m.score[0]}–${m.score[1]} was not among the saved likeliest scores.</p>`)
      + `<p class="dim">${m.published ? `Published before kickoff (run of ${new Date(m.at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC, ${utcDate(m.at)}).` : "Reconstructed: as of 00:00 UTC on match day."}</p>`;
  } else call = `<p>Pick: <b>${OUTCOMES[fav].toLowerCase()}, ${ch}–${ca}</b> (${pct1(m.p[fav])} for the result).</p><p class="dim">Model run of ${forecastTime(m.at)}.</p>`;
  return `<div><h4>Likeliest scores</h4><ol class="scores">${scores}</ol>${spreadNote}</div>
    <div><h4>Goals</h4><dl class="kv"><dt>Expected goals</dt><dd>${dec(m.exp[0])}–${dec(m.exp[1])}</dd>${m.xg ? `<dt>xG (${xgBy(m)})</dt><dd>${dec(m.xg[0], 2)}–${dec(m.xg[1], 2)}</dd>` : ""}<dt>Both teams score</dt><dd>${pct1(m.btts)}</dd><dt>Over 2.5 goals</dt><dd>${pct1(m.o25)}</dd></dl></div>
    <div class="call"><h4>The call</h4>${call}${links ? `<p class="links">${links}</p>` : ""}</div>`;
}

export function matchPanel(m, slugs = null, league = null) {
  const panel = document.createElement("div");
  panel.className = "panel";
  const clubLinks = slugs ? [[m.home_id, m.home], [m.away_id, m.away]].filter(([id]) => slugs.has(id)).map(([id, name]) => `<a class="more" href="#clubs/${slugs.get(id)}">${clubName(id, name, "inline")} →</a>`).join("") : "";
  const links = (league ? `<button type="button" class="ask-match-link more" data-ask-entry ${askData(matchSubject(m, league, true))}>Ask about this match →</button><a class="more" href="#match/${league}/${m.id}">Match page →</a>` : "") + clubLinks;
  if (!m.p) { panel.innerHTML = `<p class="note">No forecast for this fixture.</p>${links ? `<p class="links">${links}</p>` : ""}`; return panel; }
  const form = (id, name) => { const d = formDots(id, m.kickoff), r = streak(id, m.kickoff); return d ? `<span class="pform">${clubName(id, name, "inline")}${d}${r ? `<small>${r}</small>` : ""}</span>` : ""; };
  const formRow = form(m.home_id, m.home) + form(m.away_id, m.away), past = meetings(m.home_id, m.away_id, m.kickoff);
  const h2h = past.length ? `<div class="pforms h2h"><h4>Head to head</h4>${past.map((x) => { const [hs, as] = x.h ? [x.gf, x.ga] : [x.ga, x.gf]; return `<span class="pform"><small>${shortDate(x.k)}</small>${esc(x.h ? m.home : m.away)} <b>${hs}–${as}</b> ${esc(x.h ? m.away : m.home)}</span>`; }).join("")}</div>` : "";
  panel.innerHTML = `${formRow ? `<div class="pforms"><h4>Form</h4>${formRow}</div>` : ""}${h2h}${forecastBlocks(m, links)}`;
  if (league) stakesTable(m, league).then((html) => { if (!html) return; const b = document.createElement("div"); b.className = "stakes"; b.innerHTML = `<h4>What's at stake</h4>${html}`; panel.append(b); });
  return panel;
}

export async function stakesTable(m, league, past = null) {
  const lines = stakeLines(m, league).slice(0, 6);
  if (!lines.length) return "";
  const table = past ? null : await getJSON(`${league}.json`).catch(() => null);
  const now = new Map((table?.teams || []).map((t) => [t.id, t])), lit = past ? outcome(m.score) : pick(m.p);
  const base = (id, k) => (past ? past.before(id, k) : now.has(id) ? stakeNow(now.get(id), k) : null);
  const rows = lines.map(({ team, key, word, values }) => `<tr><td class="l">${clubName(team.id, team.name, "inline")} <small>${word}</small></td><td class="b">${base(team.id, key) == null ? "–" : pct(base(team.id, key))}</td>${values.map((v, i) => v == null ? '<td class="dim" title="Too few simulations">–</td>' : `<td${i === lit ? ' class="lit"' : ""}>${pct(v)}</td>`).join("")}</tr>`);
  return `${boardTable(["", past ? "Before" : "Now", `If ${esc(m.home)} win`, "Draw", `If ${esc(m.away)} win`], rows, { cls: "stakes-table", leftFirst: true, raw: true })}
    <p class="note">Chances once this result is in. Shown only for swings of ${BIG_STAKE.title}+ points for the ${league === "champions-league" ? "trophy" : "title"}, ${league === "champions-league" ? `${BIG_STAKE.top8}+ for the top 8 or top 24` : `${BIG_STAKE.ucl}+ for the top four or relegation`}.${past ? ` Saved before kickoff (${esc(past.day)}); what happened is lit.` : ""}</p>`;
}

const openRow = (row) => matchPanel(data.comps.find((c) => c.slug === row.dataset.c).file.matches.find((m) => String(m.id) === row.dataset.id), data.slugs, row.dataset.c);
expandable($("m-day"), ".mrow", openRow);
expandable($("m-matter-list"), ".mrow", openRow);

async function renderMatter() {
  const now = Date.now(), wt = (l) => spread(l.values) / BIG_STAKE[l.key];
  const games = data.comps.flatMap(({ slug, file }) => file.matches
    .filter((m) => !m.score && !PENDING[m.reported || m.status] && new Date(m.kickoff) > now && new Date(m.kickoff) <= now + 7 * 864e5)
    .map((m) => ({ slug, m, line: stakeLines(m, slug).reduce((a, b) => (!a || wt(b) > wt(a) ? b : a), null) })).filter((x) => x.line))
    .sort((a, b) => wt(b.line) - wt(a.line) || a.m.kickoff.localeCompare(b.m.kickoff)).slice(0, 3);
  if (!games.length) return;
  const tables = new Map(await Promise.all([...new Set(games.map((x) => x.slug))].map(async (s) => [s, await getJSON(`${s}.json`).catch(() => null)])));
  $("m-matter-list").innerHTML = games.map(({ slug, m, line: { team, key, word, values } }) => {
    const row = team.id != null ? tables.get(slug)?.teams.find((t) => t.id === team.id) : null;
    const from = row ? stakeNow(row, key) : values[pick(m.p)];
    const to = [0, 1, 2].filter((i) => values[i] != null).reduce((a, b) => (Math.abs(values[b] - from) > Math.abs(values[a] - from) ? b : a));
    const side = team.id != null ? [m.home_id, m.away_id].indexOf(team.id) : [m.home, m.away].indexOf(team.name);
    const res = side < 0 ? [`if ${m.home} win`, "with a draw", `if ${m.away} win`][to] : to === 1 ? "if they draw" : to === 2 * side ? "if they win" : "if they lose";
    return matchRow(m, slug, (st) => `<b>${compBySlug[slug].short}</b><br>${esc(new Date(m.kickoff).toLocaleDateString("en-GB", { weekday: "short", day: "numeric" }))}<br>${st}`,
      `<span class="m-swing">${esc(`${word}: ${team.name} ${pct(from)} → ${pct(values[to])} ${res}.`)}</span>`);
  }).join("");
  $("m-matter").hidden = false;
}

export function record(matches) {
  const played = matches.filter((m) => m.score && m.p), calls = played.map(verdict), n = played.length;
  return { n, hits: calls.filter((v) => v.hit).length, exact: calls.filter((v) => v.exact).length, home: played.filter((m) => outcome(m.score) === 0).length, given: n ? calls.reduce((s, v) => s + v.given, 0) / n : 0 };
}
