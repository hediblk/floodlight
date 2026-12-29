import {
  COMPS, compBySlug, $, esc, getJSON, setStatus, clock, shortDate, dayKey, parseDay, shiftDay, verdict, pick, pct1, dec,
  expandable, bulb, outcome, callScore, clubName, clubCrest, num, pct, loadForm, formDots, streak, meetings, xgBy, askData,
  when as forecastTime, loadSlugs, loadScheduleRaw, chips, boardTable, tipText, dateText,
} from "./core.js";
import { enrichSchedule } from "./cups.js";
import { renderScorecardTable } from "./scorecard.js";
import { cardChips, offerCard, roundCard } from "./cards.js";
import { showScan } from "./scan.js";

export const PENDING = { POSTPONED: "Postponed", SUSPENDED: "Suspended", CANCELLED: "Cancelled" };
const STAKES = {
  league: [["title", "Title", "Title race"], ["ucl", "Top 4", "Top-four race"], ["releg", "Drop", "Relegation battle"]],
  ucl: [["title", "Winner", "Trophy race"], ["top8", "Top 8", "Top-eight race"], ["top24", "Top 24", "Top-24 race"]],
};
export const stakeKinds = (slug) => STAKES[slug === "champions-league" ? "ucl" : "league"];
export const BIG_STAKE = { title: 8, ucl: 15, releg: 15, top8: 30, top24: 30 };
export const stakeNow = (t, key) => (key === "top8" ? t.r16 : key === "top24" ? t.r16 + t.playoff : t[key]);

let data = null, comp = "all", lens = "score", day = null, slide = null, dragOffset = 0, matterShown = false;
let extraLoaded = null, extraMeta = {};
const SPARE = 8, SLIDE = { duration: 260, easing: "cubic-bezier(.2, .8, .2, 1)" }, still = matchMedia("(prefers-reduced-motion: reduce)");

export const compInfo = (slug) => compBySlug[slug] || extraMeta[slug] || { slug, label: slug, short: slug.slice(0, 4).toUpperCase() };

export function loadExtra() {
  return extraLoaded ||= Promise.all([loadScheduleRaw(), getJSON("matchups.json").catch(() => null), getJSON("clubs.json").catch(() => null)]).then(([raw, matchups, clubs]) => {
    const sched = raw && clubs?.season && raw.season === clubs.season ? raw : null;
    const out = enrichSchedule(sched, clubs?.clubs || [], matchups);
    extraMeta = Object.fromEntries(out.comps.map((c) => [c.slug, c]));
    return { ...out, season: clubs?.season, generated_at: sched?.generated_at };
  });
}

async function load() {
  if (data) return data;
  const [index, slugs, extra, ...files] = await Promise.all([
    getJSON("index.json"), loadSlugs(), loadExtra(), ...COMPS.map((c) => getJSON(`matches/${c.slug}.json`).catch(() => null)),
  ]);
  const byDay = new Map(), byKey = new Map(), comps = [];
  const add = (slug, m) => {
    const k = dayKey(new Date(m.kickoff));
    (byDay.get(k) || byDay.set(k, []).get(k)).push({ comp: slug, m });
    byKey.set(`${slug}:${m.id}`, m);
  };
  files.forEach((file, i) => {
    if (!file) return;
    const slug = COMPS[i].slug;
    comps.push({ slug, file });
    for (const m of file.matches) add(slug, m);
  });
  for (const m of extra.matches) add(m.comp, m);
  for (const list of byDay.values()) list.sort((a, b) => a.m.kickoff.localeCompare(b.m.kickoff));
  data = { byDay, byKey, comps, extraComps: extra.comps, extraRun: extra.generated_at, tournaments: extra.tournaments, slugs, latest: index.reduce((a, b) => (a.generated_at > b.generated_at ? a : b)), missing: COMPS.filter((_, i) => !files[i]).map((c) => c.label) };
  return data;
}

export async function showMatches(param) {
  document.title = "Matches · Floodlight";
  try { await load(); } catch (err) {
    if (!$("view-matches").hidden) setStatus(null);
    $("m-day").innerHTML = `<p class="note">Matches could not be loaded (${esc(err.message)}).</p>`;
    return;
  }
  await loadForm().catch(() => {});
  if ($("view-matches").hidden) return;
  const scan = /^scan(\?|$)/.test(param || "");
  $("view-matches").classList.toggle("scan", scan);
  $("m-mode-fx").setAttribute("aria-current", String(!scan));
  $("m-mode-scan").setAttribute("aria-current", String(scan));
  if (scan) { setStatus(data.latest.generated_at); document.title = "Scanner · Floodlight"; return showScan(data, param.slice(5)); }

  const [datePart, queryPart] = (param || "").split("?");
  const wanted = queryPart ? new URLSearchParams(queryPart).get("comp") : null;
  if (wanted && (wanted === "all" || compBySlug[wanted] || data.extraComps.some((c) => c.slug === wanted))) comp = wanted;
  const next = /^\d{4}-\d{2}-\d{2}$/.test(datePart) ? datePart : dayKey(new Date());
  slide = day && next !== day ? { days: Math.round((parseDay(next) - parseDay(day)) / 864e5), from: dragOffset } : null;
  dragOffset = 0; day = next;
  $("m-mode-fx").href = `#matches/${day}`;
  render();
  slide = null;
  if (!matterShown) { matterShown = true; await renderMatter(); }
}

const visible = (k) => (data.byDay.get(k) || []).filter((x) => comp === "all" || x.comp === comp);
function render() {
  const file = data.comps.find((c) => c.slug === comp)?.file;
  setStatus(comp === "all" ? data.latest.generated_at : compBySlug[comp] ? file?.generated_at : data.extraRun);
  renderDays(); renderChips(); renderDay(); renderCups(); renderScorecardTable(lens);
}

const cellWidth = (tr) => tr.offsetWidth / (2 * SPARE + 1);
const maxReach = (tr) => cellWidth(tr) * (SPARE - (Number(getComputedStyle(tr.parentElement).getPropertyValue("--n")) || 9) / 2);
const slideTrack = (tr, from) => { if (!still.matches && from) tr.animate([{ transform: `translateX(${from}px)` }, { transform: "none" }], SLIDE); };

function renderDays() {
  const today = dayKey(new Date()), cells = [];
  for (let i = -SPARE; i <= SPARE; i++) {
    const k = shiftDay(day, i), d = parseDay(k), n = visible(k).length;
    cells.push(`<a class="day${n ? "" : " empty"}" href="#matches/${k}" draggable="false"${k === day ? ' aria-current="date"' : ""}${Math.abs(i) > 4 ? ' tabindex="-1" aria-hidden="true"' : ""} aria-label="${esc(dateText(d, { weekday: "long", day: "numeric", month: "long" }))}, ${n} game${n === 1 ? "" : "s"}">
      <span class="wd">${k === today ? "Today" : dateText(d, { weekday: "short" })}</span><span class="dn">${d.getDate()}</span>
      <span class="mo">${dateText(d, { month: "short" })}</span><span class="ct">${n ? `${n} game${n > 1 ? "s" : ""}` : "–"}</span></a>`);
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
  const playing = [...COMPS, ...data.extraComps].map((c) => [c.slug, c.label, all.filter((x) => x.comp === c.slug).length]).filter(([slug, , n]) => n || slug === comp);
  $("m-chips").hidden = comp === "all" && playing.length < 2;
  $("m-chips").innerHTML = chips([["all", "All", all.length], ...playing], comp, "comp");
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
  const list = visible(day), title = dateText(parseDay(day), { weekday: "long", day: "numeric", month: "long" });
  const calls = list.map((x) => verdict(x.m)).filter(Boolean), hits = calls.filter((v) => v.hit).length;
  const xgSum = () => {
    const n = { hit: 0, miss: 0, level: 0, none: 0 };
    list.map((x) => xgVerdict(x.m)).filter(Boolean).forEach((k) => n[k]++);
    return [n.hit + n.miss ? `Favourite had the better chances in <b>${n.hit} of ${n.hit + n.miss}</b>` : "No clear xG winner", n.level && `${n.level} level`, n.none && `${n.none} without xG`].filter(Boolean).join(" · ");
  };
  const finished = list.filter((x) => x.m.score).length;
  const bare = (rows) => rows.every((x) => !x.m.p);
  const summary = !list.length ? `No ${comp === "all" ? "" : `${esc(compInfo(comp).label)} `}games`
    : [finished && finished < list.length && `<b>${finished} of ${list.length}</b> played`, calls.length ? (lens === "xg" ? xgSum() : `Called <b>${hits} of ${calls.length}</b>`) : bare(list) && "No forecasts"].filter(Boolean).join(" · ");
  const played = list.filter((x) => x.m.score && x.m.p);
  $("m-lens").hidden = !played.length;
  if (played.length) {
    const shown = [...COMPS, ...data.extraComps].filter((c) => played.some((x) => x.comp === c.slug));
    offerCard("round", () => roundCard(played.map((x) => x.m), { day: { key: day, label: title }, scope: shown.length > 1 ? "All competitions" : stageLabel(shown[0], played) }));
  }
  const nearby = () => {
    const keys = [...data.byDay.keys()].filter((k) => visible(k).length).sort();
    const link = (k, from, to) => (k ? `<a class="more" href="#matches/${k}">${from}${esc(dateText(parseDay(k), { weekday: "short", day: "numeric", month: "short" }))}${to}</a>` : "");
    return `<p class="jump">${link(keys.filter((k) => k < day).pop(), "← ", "")}${link(keys.find((k) => k > day), "", " →")}</p>`;
  };
  let html = `<div class="day-head"><h1>${esc(title)}</h1>${summary ? `<p>${summary}</p>` : ""}${list.length ? "" : nearby()}${played.length ? cardChips("round", "how we did") : ""}</div>`;
  const groups = [...COMPS, ...data.extraComps].map((c) => [c, list.filter((x) => x.comp === c.slug)]).filter(([, rows]) => rows.length);
  if (groups.length) {
    const lone = groups.length === 1;
    html += `<fieldset class="frame comp-day"><legend>${esc(lone ? stageLabel(...groups[0]) : "Fixtures")}</legend>${groups.map(([c, rows]) =>
      `${lone ? "" : `<h3 class="dgroup">${esc(stageLabel(c, rows))}${bare(rows) && !bare(list) ? "<small>No forecasts</small>" : ""}</h3>`}<div class="mlist${bare(rows) ? " bare" : ""}">${rows.map((x) => matchRow(x.m, x.comp, null, "", lens)).join("")}</div>`).join("")}</fieldset>`;
  }
  if (data.missing.length) html += `<p class="note">No fixture data yet for ${esc(data.missing.join(", "))}.</p>`;
  $("m-day").innerHTML = html;
  if (slide && !still.matches) $("m-day").animate([{ opacity: 0, transform: `translateX(${Math.sign(slide.days) * 28}px)` }, { opacity: 1, transform: "none" }], SLIDE);
}

export function cupBoard(t) {
  const top = t.contenders[0]?.trophy || 1;
  const rows = t.contenders.map((c) => {
    const club = `<a href="#clubs/${c.slug}">${clubName(c.id, c.name, "inline")}</a>`;
    const mid = t.format === "final" ? pct(c.reg90 * 100) : c.inFinal ? '<span class="cup-in">In final</span>' : pct(c.final * 100);
    return `<tr><td class="l">${club}</td><td>${mid}</td><td><span class="cup-p"><i style="background:${bulb(c.trophy, top)}"></i><b>${pct1(c.trophy)}</b></span></td></tr>`;
  });
  return boardTable(["Club", t.format === "final" ? "90 min" : "Final", "Trophy"], rows, { cls: "stats cup-board", leftFirst: true, raw: true });
}

function cupCard(t) {
  const jump = `#matches/${dayKey(new Date(t.nextKickoff))}?comp=${t.comp}`;
  const sub = `${t.format === "final" ? "Final" : "Semi-finals"} ${shortDate(t.nextKickoff)}`;
  return `<section class="cup-card"><div class="cup-head"><h3>${esc(t.label)}</h3><a class="more" href="${jump}">${esc(sub)} →</a></div>
    ${cupBoard(t)}</section>`;
}

function renderCups() {
  const frame = $("m-cups");
  if (!frame) return;
  const list = comp === "all" ? data.tournaments : data.tournaments.filter((t) => t.comp === comp);
  frame.hidden = !list.length;
  if (!list.length) return;
  $("m-cups-body").innerHTML = `<div class="cup-grid">${list.map(cupCard).join("")}</div>`;
}

export function stageLabel(c, rows) {
  const md = [...new Set(rows.map((x) => x.m.md).filter(Boolean))];
  const stages = [...new Set(rows.map((x) => x.m.stage).filter((s) => s && s !== "LEAGUE_STAGE"))];
  if (stages.length === 1) {
    const s = stages[0];
    return `${c.label} · ${/^[A-Z0-9_]+$/.test(s) ? s.replace(/_/g, " ").toLowerCase().replace(/^\w/, (ch) => ch.toUpperCase()) : s}`;
  }
  return md.length === 1 ? `${c.label} · Matchday ${md[0]}` : c.label;
}

export function probCells(m, labels = ["H", "D", "A"]) {
  if (!m.p) return '<span class="m-probs none">No forecast</span>';
  const top = Math.max(...m.p), actual = m.score ? outcome(m.score) : -1, names = [`${m.home} win`, "Draw", `${m.away} win`];
  return `<span class="m-probs">${m.p.map((p, i) => `<span class="pc${p === top ? " fav" : ""}${i === actual ? " act" : ""}" data-tip="${esc(`${esc(names[i])}: <b>${(p * 100).toFixed(1)}%</b>${i === actual ? " · happened" : ""}`)}"><i style="background:${bulb(p, top)}"></i><b>${labels[i]}</b>${pct1(p)}</span>`).join("")}</span>`;
}

function verdictBadge(m, l = "score") {
  const v = verdict(m);
  if (v && l === "xg") {
    const k = xgVerdict(m), [h, a] = m.xg || [];
    const tip = `xG ${dec(h, 2)}–${dec(a, 2)}: ${k === "level" ? "within 0.5, too close to call" : `the model's favourite ${k === "hit" ? "had" : "gave up"} the better chances`}`;
    return k === "none" ? '<span class="m-verdict wait">No xG</span>' : `<span class="m-verdict ${k}" ${tipText(tip)}>${{ hit: "Called", miss: "Missed", level: "Level" }[k]}</span>`;
  }
  if (v) return `<span class="m-verdict ${v.hit ? "hit" : "miss"}" ${tipText(`Pick ${callScore(m).slice(0, 2).join("–")}`)}>${v.exact ? "Exact" : v.hit ? "Called" : "Missed"}</span>`;
  if (m.score) return m.pens ? `<span class="m-verdict wait">Pens ${m.pens[0]}–${m.pens[1]}</span>` : m.ended === "AET" ? '<span class="m-verdict wait">AET</span>' : "";
  const reported = PENDING[m.reported || m.status];
  if (reported) return `<span class="m-verdict wait">${reported}</span>`;
  if (new Date(m.kickoff) < Date.now()) return '<span class="m-verdict wait">Pending</span>';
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

export function koLine(m, cls = "m-ko") {
  const ko = m.ko;
  if (!ko) return "";
  const lead = ko.homeP >= ko.awayP ? 0 : 1;
  const side = (name, p, win) => `${esc(name)} <b${win ? ' class="lit"' : ""}>${pct1(p)}</b>`;
  return `<span class="${cls}"><span class="ko-lbl">${ko.finalMatch ? "Trophy" : "To advance"}</span> ${side(m.home, ko.homeP, lead === 0)} · ${side(m.away, ko.awayP, lead === 1)}${ko.legs === 2 ? ` · ${esc(ko.shortRule)}` : ""}</span>`;
}

export function matchRow(m, slug, when = null, note = "", l = "score") {
  const status = m.score ? (m.ended === "PEN" ? "PEN" : m.ended === "AET" ? "AET" : "FT") : PENDING[m.reported || m.status] ? "–" : clock(m.kickoff), [hs, as] = m.score || ["", ""], win = m.score ? outcome(m.score) : -1;
  const [top] = stakeLines(m, slug), known = top?.values.filter((v) => v != null);
  const stake = top ? `<span class="m-stake" ${tipText(`${top.race}: ${top.team.name} ${num(Math.min(...known))}–${num(Math.max(...known))}%, by result`)}>${top.word}</span>` : "";
  const ask = compBySlug[slug] ? askData(matchSubject(m, slug, true)) : "";
  const sub = note || koLine(m, "m-ko");
  return `<div class="mrow" role="button" tabindex="0" aria-expanded="false" data-c="${slug}" data-id="${m.id}" ${ask}>
    <span class="m-when">${when ? when(status) : status}</span>
    <span class="m-home${win === 0 ? " won" : ""}">${clubName(m.home_id, m.home)}${formDots(m.home_id, m.kickoff)}</span>
    <span class="m-hs">${hs}</span><span class="m-sep">${m.score ? "–" : "v"}</span><span class="m-as">${as}</span>
    <span class="m-away${win === 2 ? " won" : ""}">${clubName(m.away_id, m.away)}${formDots(m.away_id, m.kickoff)}</span>
    <span class="m-foot">${stake}${probCells(m)}${verdictBadge(m, l)}</span>${sub}</div>`;
}

export function forecastBlocks(m, links = "", played = !!m.score) {
  const fav = pick(m.p), call = callScore(m), max = m.top[0][2], same = (s, h, a) => s?.[0] === h && s[1] === a;
  const listed = !m.score || m.top.some(([h, a]) => same(m.score, h, a));
  const scores = [...m.top, ...(listed ? [] : [[...m.score, m.p_score]])].map(([h, a, p]) => {
    const picked = same(call, h, a), tag = same(m.score, h, a) ? (picked ? "Exact" : "Result") : picked ? "Pick" : "";
    return `<li${tag ? ' class="call"' : ""}><span>${h}–${a}</span><i style="width:${Math.round(((p || 0) / max) * 100)}%"></i><b>${p == null ? `&lt;${Math.ceil(m.top.at(-1)[2] * 100)}%` : pct1(p)}</b><em>${tag}</em></li>`;
  }).join("");
  const why = outcome(m.top[0]) !== fav ? `<p class="note">We pick the likeliest score for the favoured outcome.</p>` : "";
  const basis = played ? (m.published ? "Published before kickoff" : "Reconstructed at 00:00 UTC on match day") : m.extra ? `90 minutes${m.neutral ? " · neutral ground" : ""}` : "";
  return `<div><h4>Likeliest scores</h4><ol class="scores tagged">${scores}</ol>${why}</div>
    <div><h4>Goals</h4><dl class="kv"><dt>Expected goals</dt><dd>${dec(m.exp[0])}–${dec(m.exp[1])}</dd>${m.xg ? `<dt>xG (${xgBy(m)})</dt><dd>${dec(m.xg[0], 2)}–${dec(m.xg[1], 2)}</dd>` : ""}<dt>Both teams score</dt><dd>${pct1(m.btts)}</dd><dt>Over 2.5 goals</dt><dd>${pct1(m.o25)}</dd></dl></div>
    ${basis || links ? `<div class="call">${basis ? `<p class="dim">${basis}</p>` : ""}${links ? `<p class="links">${links}</p>` : ""}</div>` : ""}`;
}

function koBlock(m) {
  const ko = m.ko;
  if (!ko) return m.koNote ? `<div class="ko-block"><p class="note">${esc(m.koNote)}</p></div>` : "";
  const ways = [[0, ko.legs === 2 ? "On aggregate" : "90 minutes", 100], ...(ko.extra ? [[1, "Extra time", 62]] : []), [2, "Penalties", ko.extra ? 34 : 40]];
  const side = (split, name, ink) => ways.map(([i, way, tone]) => ({ p: split[i], name, way, c: `color-mix(in srgb, var(${ink}) ${tone}%, var(--bulb-off))` }));
  const home = side(ko.splitHome, m.home, "--amber"), away = side(ko.splitAway, m.away, "--ink-2");
  const key = (list) => `<ul class="wi-key">${list.map((s) => `<li><em style="background:${s.c}"></em>${s.way} <b>${pct1(s.p)}</b></li>`).join("")}</ul>`;
  const rules = [ko.legs === 2 && ko.ruleText.split(" · ").slice(0, -1).join(" · "), ko.trophyNote].filter(Boolean);
  return `<div class="ko-block"><h4>${ko.finalMatch ? "Who wins the trophy" : "Who goes through"}</h4>
    <p class="ko-head"><span>${esc(m.home)} <b>${pct1(ko.homeP)}</b></span><span>${esc(m.away)} <b>${pct1(ko.awayP)}</b></span></p>
    <div class="wi-split">${[...home, ...away.slice().reverse()].map((s) => `<i style="width:${s.p * 100}%;background:${s.c}" ${tipText(`${s.name}, ${s.way.toLowerCase()}: ${(s.p * 100).toFixed(1)}%`)}></i>`).join("")}</div>
    <div class="ko-ends">${key(home)}${key(away)}</div>${rules.map((r) => `<p class="note">${esc(r)}</p>`).join("")}</div>`;
}

function whatIfHref(m, slugs) {
  if (!slugs?.has(m.home_id) || !slugs?.has(m.away_id)) return "";
  if (m.ko?.legs === 2 && m.ko.leg1Slugs) {
    return `#whatif/${m.ko.leg1Slugs[0]}/${m.ko.leg1Slugs[1]}/legs${m.ko.firstLeg ? `/${m.ko.firstLeg.join("-")}` : ""}`;
  }
  const mode = m.ko?.finalMatch && m.neutral && m.ko.extra ? "final" : m.neutral ? "neutral" : "single";
  return `#whatif/${slugs.get(m.home_id)}/${slugs.get(m.away_id)}/${mode}`;
}

export function matchPanel(m, slugs = null, league = null, omitId = null) {
  const panel = document.createElement("div");
  panel.className = "panel";
  const core = Boolean(league && compBySlug[league]);
  const clubLinks = slugs ? [[m.home_id, m.home], [m.away_id, m.away]].filter(([id]) => id !== omitId && slugs.has(id)).map(([id, name]) => `<a class="more" href="#clubs/${slugs.get(id)}">${clubName(id, name, "inline")} →</a>`).join("") : "";
  const wi = !core && m.p ? whatIfHref(m, slugs) : "";
  const whatIf = wi ? `<a class="more" href="${wi}">Open in What if →</a>` : "";
  const links = (core ? `<button type="button" class="ask-match-link more" data-ask-entry ${askData(matchSubject(m, league, true))}>Ask about this match →</button><a class="more" href="#match/${league}/${m.id}">Match page →</a>` : whatIf) + clubLinks;
  if (!m.p) {
    const info = [!core && league && compInfo(league).label, m.stage && m.stage !== "LEAGUE_STAGE" && m.stage, m.neutral && "Neutral ground", m.pens ? `Penalties ${m.pens[0]}–${m.pens[1]}` : m.ended === "AET" ? "After extra time" : ""].filter(Boolean).join(" · ");
    const reason = m.trophyNote || "No forecast for this fixture.";
    panel.innerHTML = `<p class="note">${info ? `${esc(info)} · ` : ""}${esc(reason)}</p>${links ? `<p class="links">${links}</p>` : ""}`;
    return panel;
  }
  // Fixture rows already show the form dots; the club page's rows don't.
  const form = (id, name) => { const d = omitId == null ? "" : formDots(id, m.kickoff), r = streak(id, m.kickoff); return d || r ? `<span class="pform">${clubName(id, name, "inline")}${d}${r ? `<small>${r}</small>` : ""}</span>` : ""; };
  const formRow = form(m.home_id, m.home) + form(m.away_id, m.away), past = meetings(m.home_id, m.away_id, m.kickoff);
  const h2h = past.length ? `<div class="pforms h2h"><h4>Head to head</h4>${past.map((x) => { const [hs, as] = x.h ? [x.gf, x.ga] : [x.ga, x.gf]; return `<span class="pform"><small>${shortDate(x.k)}</small>${esc(x.h ? m.home : m.away)} <b>${hs}–${as}</b> ${esc(x.h ? m.away : m.home)}</span>`; }).join("")}</div>` : "";
  panel.innerHTML = `${formRow ? `<div class="pforms"><h4>Form</h4>${formRow}</div>` : ""}${h2h}${koBlock(m)}${forecastBlocks(m, links)}`;
  if (core && !m.score) stakesTable(m, league).then((html) => { if (html) panel.querySelector("div.call").insertAdjacentHTML("afterbegin", `<h4>At stake</h4>${html}`); });
  return panel;
}

export async function stakesTable(m, league, past = null) {
  const lines = stakeLines(m, league).slice(0, 6);
  if (!lines.length) return "";
  const table = past ? null : await getJSON(`${league}.json`).catch(() => null);
  const now = new Map((table?.teams || []).map((t) => [t.id, t]));
  const base = (id, k) => (past ? past.before(id, k) : now.has(id) ? stakeNow(now.get(id), k) : null);
  const rows = lines.map(({ team, key, word, values }) => `<tr><td class="l">${clubName(team.id, team.name, "inline")} <small>${word}</small></td><td class="b">${base(team.id, key) == null ? "–" : pct(base(team.id, key))}</td>${values.map((v) => v == null ? `<td class="dim" ${tipText("Too few simulations")}>–</td>` : `<td>${pct(v)}</td>`).join("")}</tr>`);
  const win = (id, name) => `<span class="st-win" ${tipText(`${name} win`)}>${clubCrest(id, "inline", name)}<span class="vh">${esc(name)}</span>win</span>`;
  return boardTable(["", past ? "Before" : "Now", win(m.home_id, m.home), "Draw", win(m.away_id, m.away)], rows, { cls: "stakes-table", leftFirst: true, raw: true });
}

const openRow = (row) => matchPanel(data.byKey.get(`${row.dataset.c}:${row.dataset.id}`), data.slugs, row.dataset.c);
expandable($("m-day"), ".mrow", openRow);
expandable($("m-matter-list"), ".mrow", openRow);

async function renderMatter() {
  const now = Date.now(), wt = (l) => spread(l.values) / BIG_STAKE[l.key];
  const games = data.comps.flatMap(({ slug, file }) => file.matches
    .filter((m) => !m.score && !PENDING[m.reported || m.status] && new Date(m.kickoff) > now && new Date(m.kickoff) <= now + 7 * 864e5)
    .map((m) => ({ slug, m, line: stakeLines(m, slug).reduce((a, b) => (!a || wt(b) > wt(a) ? b : a), null) })).filter((x) => x.line))
    .sort((a, b) => wt(b.line) - wt(a.line) || a.m.kickoff.localeCompare(b.m.kickoff)).slice(0, 3);
  if (!games.length) return;
  const slugs = [...new Set(games.map((x) => x.slug))], tables = new Map(await Promise.all(slugs.map(async (s) => [s, await getJSON(`${s}.json`).catch(() => null)])));
  $("m-matter-list").innerHTML = games.map(({ slug, m, line: { team, key, word, values } }) => {
    const row = team.id != null ? tables.get(slug)?.teams.find((t) => t.id === team.id) : null;
    const from = row ? stakeNow(row, key) : values[pick(m.p)];
    const to = [0, 1, 2].filter((i) => values[i] != null).reduce((a, b) => (Math.abs(values[b] - from) > Math.abs(values[a] - from) ? b : a));
    const side = team.id != null ? [m.home_id, m.away_id].indexOf(team.id) : [m.home, m.away].indexOf(team.name);
    const res = side < 0 ? [`if ${m.home} win`, "with a draw", `if ${m.away} win`][to] : to === 1 ? "if they draw" : to === 2 * side ? "if they win" : "if they lose";
    return matchRow(m, slug, (st) => `${slugs.length > 1 ? `<b>${compBySlug[slug].short}</b><br>` : ""}${esc(dateText(m.kickoff, { weekday: "short", day: "numeric" }))}<br>${st}`,
      `<span class="m-swing">${key === "releg" ? "Relegation" : word}: ${esc(team.name)} <b>${pct(from)}</b> → <b>${pct(values[to])}</b> ${esc(res)}</span>`);
  }).join("");
  $("m-matter").hidden = false;
}

export function record(matches) {
  const played = matches.filter((m) => m.score && m.p), calls = played.map(verdict), n = played.length;
  return { n, hits: calls.filter((v) => v.hit).length, exact: calls.filter((v) => v.exact).length, home: played.filter((m) => outcome(m.score) === 0).length, given: n ? calls.reduce((s, v) => s + v.given, 0) / n : 0 };
}
