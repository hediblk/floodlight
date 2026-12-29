import { $, esc, chips, getJSON, setStatus, tipText, utcDate } from "./core.js";
import { SERIES, niceAxis, timeSeriesChart, watchChart } from "./charts.js";
import { decodeSeason, normalizeStrategy, encodeStrategy, decodeStrategy, fieldFits, bookFits } from "./backtest-engine.js";

const leagues = { PL: "Premier League", PD: "La Liga", BL1: "Bundesliga", SA: "Serie A", FL1: "Ligue 1" };
const slugs = { PL: "premier-league", PD: "la-liga", BL1: "bundesliga", SA: "serie-a", FL1: "ligue-1" };
const markets = { "1x2": "Match result", ou25: "Over/under 2.5", ah: "Asian handicap" };
const marketTips = { "1x2": "Home win, draw or away win", ou25: "Three goals or more, or two or fewer", ah: "Adds a handicap to one team’s score. A whole-goal line can return the stake. A quarter line puts half the stake on each line beside it." };
const picks = { model_favourite: "Model favourite", market_favourite: "Market favourite", edge: "Best edge", disagreement: "Model against market" };
const sides = { "1x2": { home: "Home win", draw: "Draw", away: "Away win" }, ou25: { over: "Over", under: "Under" }, ah: { home: "Home side", away: "Away side" } };
const methods = { flat: "Flat", fraction: "Share of bankroll", probability: "By model chance", edge: "By edge", kelly: "Kelly", to_win: "To win a set amount" };
const books = { bet365: "Bet365", betfair_exchange: "Betfair Exchange", pinnacle: "Pinnacle", betfair: "Betfair Sportsbook", betfred: "Betfred", betvictor: "BetVictor", bwin: "bwin", paddypower: "Paddy Power", skybet: "Sky Bet", williamhill: "William Hill", ladbrokes: "Ladbrokes", interwetten: "Interwetten", "1xbet": "1xBet", betmgm: "BetMGM", betway: "Betway" };
const benchmarks = { avg: "Market average", max: "Best price" };
const timings = { pre: "Pre-closing", close: "Closing" };
// Label, display scale and unit of each measure a condition can use.
const fields = { p: ["Model chance", 100, "%"], edge: ["Edge", 100, "%"], gap: ["Model minus market", 100, " pts"], price: ["Odds", 1, ""], line: ["Handicap", 1, " goals"], xg_diff: ["Predicted margin", 1, " goals"], xg_total: ["Predicted total", 1, " goals"], rating_gap: ["Rating gap", 1, " pts"], elo_agrees: ["Elo agrees", 1, ""], stakes: ["Something at stake", 1, ""] };
const YES_NO = ["elo_agrees", "stakes"];
const ops = { ">=": "≥", ">": ">", "<=": "≤", "<": "<", "==": "=", "!=": "≠", between: "between" };
const months = [8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7].map((m) => [m, utcDate(`2025-${String(m).padStart(2, "0")}-01`, { month: "short" })]);
const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, i) => [i, d]);
const priceBands = { "1-1.5": "Under 1.50", "1.5-2": "1.50–1.99", "2-3": "2.00–2.99", "3-5": "3.00–4.99", "5+": "5.00 and over" };
const lineBands = { "-3": "Gives 1.5 or more", "-2": "Gives 0.75–1.25", "-1": "Gives 0.25–0.5", 0: "Level", 1: "Gets 0.25–0.5", 2: "Gets 0.75–1.25", 3: "Gets 1.5 or more" };
const outcomes = { "-1": "Lost", "-0.5": "Half lost", 0: "Stake back", 0.5: "Half won", 1: "Won" };
const edge5 = { pick: "edge", conditions: [{ field: "edge", op: ">=", value: 0.05 }] };
const presets = [
  ["Model favourite", {}, "Backs the outcome the model rates most likely"],
  ["Market favourite", { rule: { pick: "market_favourite" } }, "Backs the shortest price, or the team giving goals at a handicap"],
  ["Edge 5%+", { rule: edge5 }, "Bets only when the model expects a return of 5% or more"],
  ["¼ Kelly, edge 5%+", { rule: edge5, stake: { method: "kelly" } }, "The same bets, with more staked on bigger edges"],
].map(([label, s, tip]) => [label, normalizeStrategy(s), tip]);
const SAVED_KEY = "floodlight.backtest.saved-strategies.v1";
const PAGE = 100;

const fmt = (x, d = 1) => (x == null ? "–" : Number(x).toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d }).replace("-", "−"));
const whole = (x) => fmt(x, 0);
const plus = (x, d = 1) => (x == null ? "–" : `${x > 0 ? "+" : ""}${fmt(x, d)}`);
const gain = (x) => (x == null ? "–" : `${plus(x * 100)}%`);
const share = (x) => (x == null ? "–" : `${fmt(x * 100)}%`);
const range = (s) => (s.roi_low == null ? "–" : `${plus(s.roi_low * 100)} to ${gain(s.roi_high)}`);
const tone = (x, text) => `<span class="${x > 0 ? "bt-won" : x < 0 ? "bt-lost" : ""}">${text}</span>`;
const tidy = (x) => +x.toFixed(6);
const percent = (x) => tidy(x * 100);
const seasonName = (y) => `${y}/${String(Number(y) + 1).slice(-2)}`;
const plural = (n, word, many = `${word}s`) => `${whole(n)} ${n === 1 ? word : many}`;
const bookName = (b) => books[b] || benchmarks[b];
const options = (map) => Object.entries(map).map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join("");
const select = (id, label, inner) => `<label><span>${label}</span><span class="chip-select"><select id="bt-${id}">${inner}</select></span></label>`;
const number = (id, label, min, max = "") => `<label><span>${label}</span><input id="bt-${id}" type="number" min="${min}" max="${max}" step="any" required></label>`;
const row = (label, html) => `<div class="bt-row"><span>${label}</span><div>${html}</div></div>`;
const focusTip = (text) => `tabindex="0" aria-description="${esc(text)}" ${tipText(text)}`;
const tipChips = (attr, list) => list.map(([v, label, tip]) => `<button class="chip" type="button" data-${attr}="${v}" aria-pressed="false" ${tipText(tip)}>${label}</button>`).join("");
const toggles = (id, label, entries = []) => row(label, `<div class="chips" id="bt-${id}" role="group" aria-label="${label}">${chips([["", "All"], ...entries], "", "v")}</div>`);
// The first `left` columns hold words, the rest numbers.
const table = (heads, rows, left = 1, cls = "") => `<div class="scroll"><table class="board${cls}">
  <thead><tr>${heads.map((h, i) => `<th scope="col"${i < left ? ' class="l"' : ""}>${h}</th>`).join("")}</tr></thead>
  <tbody>${rows.map((r) => `<tr>${r.map((v, i) => `<td${i < left ? ' class="l"' : ""}>${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const resampled = focusTip("From 2,000 resamples of the match days");
// Phones get the last column as a second line under the one before it.
const returnsTable = (label, list) => table([label, "Bets", "Profit", `ROI<small class="bt-phone" ${resampled}>95% interval</small>`, `<span ${resampled}>95% interval</span>`],
  list.map(([name, s]) => [name, whole(s.bets), s.bets ? `${plus(s.profit)}u` : "–", `${tone(s.roi, gain(s.roi))}<small class="bt-phone">${range(s)}</small>`, range(s)]), 1, " bt-returns");

let files = [], rows = [], manifest, loadPromise, worker, timer, generation = 0, current, output, page = 0, group = "competition";
const availableSeasons = { replayed: new Set(), published: new Set() };
let savedStrategies = [], evaluatedStrategies = new Set(), savedStorageIssue = "", matchLinks = new Set(), teams = new Map(), siteNames = new Map();

function shell() {
  const phone = matchMedia("(max-width: 699px)").matches;
  $("view-backtest").innerHTML = `<fieldset class="frame bt-strategy" disabled><legend>Strategy</legend>
    ${row("Market", `<div class="chips" id="bt-market" role="group" aria-label="Market">${tipChips("v", Object.entries(markets).map(([k, label]) => [k, label, marketTips[k]]))}</div>`)}
    ${row("Examples", `<div class="chips" id="bt-presets" role="group" aria-label="Example strategies">${tipChips("preset", presets.map(([label, , tip], i) => [i, label, tip]))}</div>`)}
    <details id="bt-editor"${phone ? "" : " open"}><summary id="bt-strategy-summary">Settings<span id="bt-described"></span></summary>
      <form id="bt-form">
        <div class="bt-controls">${select("pick", "Bet on", "")}${select("method", "Stake", options(methods))}${select("book", "Prices", "")}${select("timing", "Price taken", options(timings))}</div>
        <details id="bt-advanced"><summary>More settings<span id="bt-extras"></span></summary>
          ${toggles("comp", "Leagues", Object.entries(leagues))}${toggles("season", "Seasons")}${toggles("months", "Months", months)}${toggles("weekdays", "Days", weekdays)}
          ${row("Rounds", '<input id="bt-rounds" placeholder="All, or 10–38" aria-label="Rounds" inputmode="numeric"><span class="note" id="bt-rounds-note"></span>')}
          ${row("Only teams", `<div class="chips" id="bt-include"></div>${addTeam("include")}<span class="bt-team-rules"><span class="chip-select"><select id="bt-venue" aria-label="Venue">${options({ any: "Home or away", home: "At home", away: "Away" })}</select></span><button type="button" class="chip" id="bt-team-side" aria-pressed="false">Bet only on them</button></span>`)}
          ${row("Without teams", `<div class="chips" id="bt-exclude"></div>${addTeam("exclude")}`)}
          ${row("Conditions", '<div id="bt-conditions"></div><button id="bt-add-condition" class="chip" type="button">Add condition</button>')}
          ${row("Stakes", `<div class="bt-numbers">${number("unit", "Stake, units", 0.001)}${number("fraction", "Share, %", 0.01, 100)}${number("cap", "Most per bet, %", 0.01, 100)}${number("daily-cap", "Most per day, %", 0.01, 100)}${number("trust", "Trust in the model, %", 0, 100)}<label><span>Or by chance band</span><input id="bt-bands" placeholder="50–60: 1, 60–100: 2"></label>${number("bankroll", "Start of season, units", 0.001)}${number("commission", "Commission, %", 0, 99.99)}</div>`)}
          ${row("Forecasts", `<span class="chip-select"><select id="bt-forecast" aria-label="Forecasts">${options({ replayed: "Replayed", published: "Published" })}</select></span><span class="note" id="bt-forecast-note"></span>`)}
        </details>
      </form>
      <details id="bt-saved-tools"><summary>Saved strategies<span id="bt-saved-count"></span></summary>
        ${row("This one", '<input id="bt-save-name" maxlength="60" aria-label="Name"><button id="bt-save" class="chip" type="button">Save</button><span id="bt-saved-status" class="note" role="status" aria-live="polite"></span>')}
        ${row("Saved", '<span class="chip-select"><select id="bt-saved" aria-label="Saved strategy"></select></span><button id="bt-load-saved" class="chip" type="button">Load</button><button id="bt-delete-saved" class="chip" type="button">Delete</button>')}
        ${row("Compare", '<span class="chip-select"><select id="bt-compare-a" aria-label="First strategy"></select></span><span class="chip-select"><select id="bt-compare-b" aria-label="Second strategy"></select></span><button id="bt-compare" class="chip" type="button">Compare</button>')}
      </details>
      <div class="bt-actions"><button class="chip" id="bt-run" type="submit" form="bt-form">Run</button><button class="chip" id="bt-share" type="button">Copy link</button></div>
    </details>
    <p id="bt-status" class="note" role="status" aria-live="polite" data-state="loading"></p></fieldset>
    <div id="bt-comparison" hidden></div><div id="bt-results" hidden></div>`;
  $("bt-form").addEventListener("submit", (e) => { e.preventDefault(); schedule(true); });
  $("bt-form").addEventListener("input", (e) => { if (!e.target.closest("[data-add]")) schedule(); });
  $("bt-form").addEventListener("change", (e) => {
    if (e.target.dataset.add) addTeams(e.target);
    if (e.target.id === "bt-method") $("bt-fraction").value = e.target.value === "kelly" ? 25 : 1;
    if (e.target.id === "bt-book") $("bt-commission").value = e.target.value === "betfair_exchange" ? 2 : 0;
    syncControls(); schedule();
  });
  $("bt-form").addEventListener("click", (e) => {
    const chip = e.target.closest("[data-v], #bt-team-side"), set = chip?.parentElement;
    if (!chip) return;
    if (chip.classList.contains("s-x")) chip.remove();
    else if (chip.dataset.v === "") press(set.id, []);
    else { chip.setAttribute("aria-pressed", String(!isOn(chip))); if (chip.dataset.v) press(set.id, pressed(set.id)); }
    syncControls(); schedule();
  });
  $("bt-add-condition").onclick = () => { addCondition(); schedule(); };
  $("bt-save").onclick = saveCurrentStrategy;
  $("bt-load-saved").onclick = loadSavedStrategy;
  $("bt-delete-saved").onclick = deleteSavedStrategy;
  $("bt-compare").onclick = compareSavedStrategies;
  $("bt-share").onclick = () => {
    let link = location.href;
    try { link = new URL(encodeStrategy(read()), link).href; } catch {}
    navigator.clipboard.writeText(link).then(() => {
      $("bt-share").textContent = "Copied"; setTimeout(() => { $("bt-share").textContent = "Copy link"; }, 1500);
    }, () => {});
  };
  $("bt-presets").onclick = (e) => { const b = e.target.closest("[data-preset]"); if (b) { fill({ ...presets[b.dataset.preset][1], market: inMarket() }); schedule(); } };
  $("bt-market").onclick = (e) => { const b = e.target.closest("[data-v]"); if (b) changeMarket(b.dataset.v); };
  refreshSavedControls();
}

const isOn = (el) => el.getAttribute("aria-pressed") === "true";
const pressed = (id) => [...$(id).querySelectorAll('[data-v][aria-pressed="true"]')].map((b) => b.dataset.v).filter(Boolean);
function press(id, values) {
  const want = values.map(String), el = $(id);
  want.filter((v) => ![...el.children].some((b) => b.dataset.v === v)).forEach((v) => el.insertAdjacentHTML("beforeend", chips([[v, `${seasonName(v)} · no data`]], "", "v")));
  [...el.children].forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v ? want.includes(b.dataset.v) : !want.length)));
}

const inMarket = () => pressed("bt-market")[0];

const addTeam = (id) => `<span class="chip-select"><select data-add="bt-${id}" aria-label="Add a team"></select></span>`;
const teamChip = (id) => { const name = esc(teams.get(Number(id)) || `Team ${id}`); return `<button type="button" class="chip s-x" data-v="${id}" aria-pressed="true" aria-label="Remove ${name}">${name}</button>`; };
function addTeams(el) {
  if (el.value && !pressed(el.dataset.add).includes(el.value)) $(el.dataset.add).insertAdjacentHTML("beforeend", teamChip(el.value));
  el.value = "";
}

/* ---------- a strategy in words ---------- */
const spans = (ys) => ys.toSorted((a, b) => a - b).reduce((rs, y) => { const l = rs.at(-1); if (l && y === l[1] + 1) l[1] = y; else rs.push([y, y]); return rs; }, []).map(([a, b]) => (a === b ? seasonName(a) : `${seasonName(a)}–${seasonName(b)}`)).join(", ");
const conditionText = ({ field, op, value }) => {
  const [label, scale, unit] = fields[field], show = (v) => String(tidy(v * scale)).replace("-", "−");
  if (YES_NO.includes(field)) return `${label}: ${(op === "==") === value ? "yes" : "no"}`;
  return `${label} ${op === "between" ? `${show(value[0])}–${show(value[1])}` : `${ops[op]} ${show(value)}`}${unit}`;
};
const stakeText = ({ method, unit, fraction }) => ({ flat: `flat ${unit}u`, fraction: `${percent(fraction)}% of bankroll`, probability: "staked by chance", edge: "staked by edge", kelly: `${percent(fraction)}% Kelly`, to_win: `to win ${unit}u` })[method];
const basics = (s) => [s.market !== "1x2" && markets[s.market], picks[s.rule.pick] || sides[s.market][s.rule.pick], stakeText(s.stake), bookName(s.execution.book), timings[s.execution.timing].toLowerCase()].filter(Boolean).join("\u00a0· ");
function extras(s) {
  const u = s.universe, names = (ids) => ids.map((id) => teams.get(id) || `Team ${id}`).join(", "), pickFrom = (list, vs) => list.filter(([v]) => vs.includes(v)).map(([, l]) => l).join(", ");
  const base = normalizeStrategy({}), sizes = (x) => JSON.stringify([x.bankroll, x.stake.cap, x.stake.daily_cap, x.stake.trust, x.stake.bands]);
  return [
    u.comps.map((c) => leagues[c]).join(", "), spans(u.seasons), pickFrom(months, u.months), pickFrom(weekdays, u.weekdays),
    u.matchdays.length && `rounds ${u.matchdays.join("–")}`,
    u.include.length && `${names(u.include)}${u.venue === "any" ? "" : u.venue === "home" ? " at home" : " away"}${u.team_side ? ", backed only" : ""}`,
    u.exclude.length && `without ${names(u.exclude)}`,
    ...s.rule.conditions.map(conditionText),
    s.execution.commission && `${percent(s.execution.commission)}% commission`,
    sizes(s) !== sizes(base) && "own stake limits", u.forecast === "published" && "published forecasts",
  ].filter(Boolean).join(" · ");
}
const describe = (s) => [basics(s), extras(s)].filter(Boolean).join(" · ");

/* ---------- saved strategies ---------- */
const sameValue = (a, b) => a === b || (Boolean(a && b) && typeof a === "object" && typeof b === "object" && Array.isArray(a) === Array.isArray(b) && Object.keys(a).length === Object.keys(b).length && Object.keys(a).every((k) => Object.hasOwn(b, k) && sameValue(a[k], b[k])));
const selectedSaved = (id) => { const i = Number($(id).value); return Number.isInteger(i) ? savedStrategies[i] : null; };
const savedNote = (text) => { $("bt-saved-status").textContent = text; };

function readSavedStorage() {
  savedStorageIssue = "";
  try {
    const raw = localStorage.getItem(SAVED_KEY);
    if (!raw) savedStrategies = [];
    else {
      const stored = JSON.parse(raw);
      if (stored?.version !== 1 || !Array.isArray(stored.strategies)) throw new Error();
      const names = new Set(); let skipped = 0;
      savedStrategies = stored.strategies.flatMap((e) => {
        try {
          const name = typeof e?.name === "string" ? e.name.trim() : "";
          if (!name || name.length > 60 || names.has(name.toLocaleLowerCase())) throw new Error();
          const strategy = normalizeStrategy(e.strategy);
          if (!sameValue(strategy, e.strategy)) throw new Error();
          names.add(name.toLocaleLowerCase());
          return [{ name, strategy }];
        } catch { skipped++; return []; }
      });
      if (skipped) savedStorageIssue = `${skipped} damaged ${skipped === 1 ? "strategy" : "strategies"} skipped.`;
    }
  } catch { savedStrategies = []; savedStorageIssue = "Your saved strategies could not be read."; }
  refreshSavedControls();
}

function refreshSavedControls(selName = null) {
  if (!$("bt-saved")) return;
  const n = savedStrategies.length;
  ["bt-saved", "bt-compare-a", "bt-compare-b"].forEach((id) => {
    const el = $(id), prev = el.value; el.innerHTML = savedStrategies.map((e, i) => `<option value="${i}">${esc(e.name)}</option>`).join("");
    const want = selName == null ? prev : String(savedStrategies.findIndex((e) => e.name === selName));
    if (n) el.value = want !== "" && Number(want) >= 0 && Number(want) < n ? want : "0";
  });
  if (n > 1 && $("bt-compare-a").value === $("bt-compare-b").value) { $("bt-compare-a").value = "0"; $("bt-compare-b").value = "1"; }
  $("bt-saved").closest(".bt-row").hidden = !n;
  $("bt-compare").closest(".bt-row").hidden = n < 2;
  $("bt-saved-count").textContent = n || "";
  savedNote(savedStorageIssue || (n < 2 ? "Save two to compare them. They stay in this browser." : ""));
}

function persistSaved() {
  try { localStorage.setItem(SAVED_KEY, JSON.stringify({ version: 1, strategies: savedStrategies })); savedStorageIssue = ""; return true; }
  catch { savedStorageIssue = "This browser could not save it. Copy the link instead."; savedNote(savedStorageIssue); return false; }
}
function saveCurrentStrategy() {
  const name = $("bt-save-name").value.trim() || $("bt-save-name").placeholder;
  try {
    const strategy = normalizeStrategy(read()), i = savedStrategies.findIndex((e) => e.name.toLocaleLowerCase() === name.toLocaleLowerCase());
    if (i < 0) savedStrategies.push({ name, strategy }); else savedStrategies[i] = { name, strategy };
    if (persistSaved()) refreshSavedControls(name);
  } catch (err) { savedNote(err.message); }
}
function loadSavedStrategy() {
  const e = selectedSaved("bt-saved"); if (!e) return;
  try { fill(normalizeStrategy(e.strategy)); $("bt-save-name").value = e.name; schedule(true); }
  catch (err) { savedNote(`${e.name} could not be loaded: ${err.message}`); }
}
function deleteSavedStrategy() {
  const e = selectedSaved("bt-saved"); if (!e) return;
  savedStrategies = savedStrategies.filter((x) => x !== e);
  if (persistSaved()) refreshSavedControls();
}
function compareSavedStrategies() {
  const entries = [selectedSaved("bt-compare-a"), selectedSaved("bt-compare-b")];
  if (entries.some((e) => !e)) return;
  try {
    const cmps = entries.map(({ name, strategy }) => ({ name, strategy: normalizeStrategy(strategy) }));
    if (JSON.stringify(cmps[0].strategy) === JSON.stringify(cmps[1].strategy)) return savedNote("Those two are the same strategy.");
    const missing = cmps.flatMap(({ name, strategy }) => strategy.universe.seasons.filter((y) => !files.some((f) => f.season === y)).map((y) => `${name} needs ${seasonName(y)}, which has no data.`));
    if (missing.length) return savedNote(missing.join(" "));
    savedNote(""); schedule(true, cmps);
  } catch (err) { savedNote(err.message); }
}

/* ---------- the form ---------- */
function addCondition(c = { field: "edge", op: ">=", value: 0.05 }) {
  const el = Object.assign(document.createElement("div"), { className: "bt-condition" });
  el.innerHTML = `<span class="chip-select"><select class="bt-field" aria-label="Measure">${options(Object.fromEntries(Object.entries(fields).filter(([k]) => fieldFits(k, inMarket())).map(([k, [l, , unit, gap = ""]]) => [k, `${l}${unit && `, ${unit.trim()}`}${gap}`])))}</select></span>
    <span class="chip-select"><select class="bt-op" aria-label="Comparison">${options(ops)}</select></span>
    <input class="bt-value" aria-label="Value" required><span class="chip-select"><select class="bt-yes" aria-label="Value">${options({ true: "Yes", false: "No" })}</select></span>
    <button type="button" class="chip bt-remove" aria-label="Remove condition">Remove</button>`;
  const [field, op, value, yes] = [".bt-field", ".bt-op", ".bt-value", ".bt-yes"].map((s) => el.querySelector(s));
  field.value = c.field; op.value = c.op;
  if (YES_NO.includes(c.field)) { yes.value = String((c.op === "==") === c.value); op.value = "=="; }
  else value.value = [c.value].flat().map((v) => tidy(v * fields[c.field][1])).join("–");
  const sync = () => {
    const flag = YES_NO.includes(field.value);
    op.parentElement.hidden = value.hidden = value.disabled = flag; yes.parentElement.hidden = !flag;
    value.placeholder = op.value === "between" ? "40–60" : "";
  };
  field.onchange = () => { op.value = YES_NO.includes(field.value) ? "==" : op.value; sync(); };
  op.onchange = sync;
  el.querySelector(".bt-remove").onclick = () => { el.remove(); $("bt-add-condition").focus(); schedule(); };
  sync(); $("bt-conditions").append(el);
}

const fail = (text) => { throw new Error(text); };
const NUMBER = "[-−+]?\\d+(?:\\.\\d+)?";
const toNumber = (text) => Number(text.replace("−", "-"));
// "40", or "40–60" (a comma or "to" also works) for a pair.
function parseValue(text, pair) {
  const m = text.trim().match(new RegExp(pair ? `^(${NUMBER})\\s*(?:[–,-]|to)\\s*(${NUMBER})$` : `^(${NUMBER})$`));
  return m ? m.slice(1).map(toNumber) : fail(pair ? "Write a range like 40–60." : "Fill in the value of each condition.");
}
function parseBands(text) {
  return text.split(",").map((part) => {
    const m = part.trim().match(/^([\d.]+)\s*[–-]\s*([\d.]+)\s*:\s*([\d.]+)$/) || fail("Write bands like 50–60: 1, 60–100: 2.");
    return { min: m[1] / 100, max: m[2] / 100, stake: Number(m[3]) };
  });
}
function read() {
  if (!$("bt-form").checkValidity()) fail("Check the fields outlined in red.");
  const conditions = [...document.querySelectorAll(".bt-condition")].map((el) => {
    const field = el.querySelector(".bt-field").value, op = el.querySelector(".bt-op").value;
    if (YES_NO.includes(field)) return { field, op: "==", value: el.querySelector(".bt-yes").value === "true" };
    const values = parseValue(el.querySelector(".bt-value").value, op === "between").map((v) => v / fields[field][1]);
    if (field === "p" && values.some((v) => v < 0 || v > 1)) fail("A chance is between 0 and 100%.");
    if (field === "price" && values.some((v) => v <= 1)) fail("Odds are always above 1.");
    return { field, op, value: op === "between" ? values : values[0] };
  });
  const value = (id) => $(`bt-${id}`).value, part = (id) => value(id) / 100, ids = (id) => pressed(`bt-${id}`).map(Number);
  return normalizeStrategy({
    market: inMarket(),
    universe: { comps: pressed("bt-comp"), seasons: ids("season"), forecast: value("forecast"), include: ids("include"), exclude: ids("exclude"), venue: value("venue"), team_side: isOn($("bt-team-side")), matchdays: value("rounds").trim() ? parseValue(value("rounds"), true) : [], months: ids("months"), weekdays: ids("weekdays") },
    rule: { pick: value("pick"), conditions },
    stake: { method: value("method"), unit: +value("unit"), fraction: part("fraction"), cap: part("cap"), daily_cap: part("daily-cap"), trust: part("trust"), bands: value("bands").trim() ? parseBands(value("bands")) : null },
    execution: { book: value("book"), timing: value("timing"), commission: part("commission") }, bankroll: +value("bankroll"),
  });
}
function fill(s) {
  const u = s.universe, st = s.stake;
  press("bt-market", [s.market]);
  if (s.market !== "1x2") $("bt-market").closest(".bt-row").hidden = false; // The way back, if no season has odds for it.
  $("bt-pick").innerHTML = options({ ...picks, ...sides[s.market] });
  $("bt-book").innerHTML = `${options(Object.fromEntries(Object.entries(books).filter(([b]) => bookFits(b, s.market))))}<optgroup label="Benchmarks, not offers">${options(benchmarks)}</optgroup>`;
  Object.entries({
    pick: s.rule.pick, method: st.method, book: s.execution.book, timing: s.execution.timing, forecast: u.forecast, venue: u.venue, rounds: u.matchdays.join("–"),
    unit: st.unit, bankroll: s.bankroll, fraction: percent(st.fraction), cap: percent(st.cap), "daily-cap": percent(st.daily_cap), trust: percent(st.trust), commission: percent(s.execution.commission),
    bands: (st.bands || []).map((b) => `${percent(b.min)}–${percent(b.max)}: ${b.stake}`).join(", "),
  }).forEach(([k, v]) => { $(`bt-${k}`).value = v; });
  Object.entries({ comp: u.comps, season: u.seasons, months: u.months, weekdays: u.weekdays }).forEach(([k, vs]) => press(`bt-${k}`, vs));
  $("bt-include").innerHTML = u.include.map(teamChip).join(""); $("bt-exclude").innerHTML = u.exclude.map(teamChip).join("");
  $("bt-team-side").setAttribute("aria-pressed", String(u.team_side));
  $("bt-conditions").innerHTML = ""; s.rule.conditions.forEach(addCondition);
  syncControls();
}
// Keeps every setting that also exists in the new market.
function changeMarket(market) {
  let s;
  try { s = read(); } catch (err) { return status("invalid", err.message); }
  const { rule, execution, universe } = s;
  fill(normalizeStrategy({ ...s, market,
    rule: { pick: picks[rule.pick] || sides[market][rule.pick] ? rule.pick : "model_favourite", conditions: rule.conditions.filter((c) => fieldFits(c.field, market)) },
    execution: { ...execution, book: bookFits(execution.book, market) ? execution.book : "bet365" },
    universe: { ...universe, team_side: universe.team_side && market !== "ou25", forecast: market === "ah" ? "replayed" : universe.forecast },
  }));
  schedule();
}
function syncControls() {
  const published = $("bt-forecast").value === "published", m = $("bt-method").value, balance = ["kelly", "fraction"].includes(m);
  if (published) $("bt-timing").value = "close";
  $("bt-timing").querySelector('[value="pre"]').disabled = published;
  const handicap = inMarket() === "ah";
  $("bt-forecast").querySelector('[value="published"]').disabled = handicap;
  const receipts = spans([...availableSeasons.published]);
  $("bt-forecast-note").textContent = published
    ? (receipts ? `What this site published before kickoff in ${receipts}, at closing prices.` : "No published receipts available.")
    : `Today’s model, given only what was known before each match.${handicap ? " Published forecasts don’t cover handicaps." : ""}`;
  const team = pressed("bt-include").length > 0;
  document.querySelector(".bt-team-rules").hidden = !team;
  $("bt-team-side").hidden = inMarket() === "ou25";
  if (!team) { $("bt-venue").value = "any"; $("bt-team-side").setAttribute("aria-pressed", "false"); }
  // The stylesheet hides the fields a staking method doesn't use.
  $("bt-unit").disabled = balance; $("bt-trust").disabled = m !== "kelly"; $("bt-bands").disabled = m !== "probability";
  ["fraction", "cap", "daily-cap"].forEach((k) => { $(`bt-${k}`).disabled = !balance; });
  $("bt-unit").previousElementSibling.textContent = { probability: "Stake at a 50% chance, units", edge: "Stake at a 5% edge, units", to_win: "Profit to win, units" }[m] || "Stake, units";
  $("bt-fraction").previousElementSibling.textContent = m === "kelly" ? "Share of full Kelly, %" : "Share of bankroll, %";
}
const shown = () => !$("bt-results").hidden;
function status(st, msg) {
  const el = $("bt-status"), busy = st === "loading", done = ["results", "empty"].includes(st);
  if (!busy) $("bt-results").hidden = !done;
  el.dataset.state = st; el.textContent = msg; el.classList.toggle("vh", shown());
  $("bt-results").setAttribute("aria-busy", String(busy)); $("bt-run").textContent = busy ? "Running…" : "Run";
}
function schedule(explicit = false, cmps = []) {
  clearTimeout(timer); worker?.terminate(); generation++;
  $("bt-comparison").hidden = true;
  status("loading", "Running…");
  timer = setTimeout(() => run(explicit, cmps), explicit ? 0 : 300);
}
function run(explicit, comparisons = []) {
  if (!location.hash.startsWith("#backtest")) return; // The visitor has moved to another page.
  let strategy = null, issue = null;
  try { strategy = read(); } catch (err) { issue = ["invalid", err.message]; }
  if (strategy) {
    current = strategy;
    history.replaceState(null, "", encodeStrategy(strategy));
    const added = extras(strategy), key = JSON.stringify(strategy);
    $("bt-described").textContent = describe(strategy); $("bt-extras").textContent = added;
    $("bt-save-name").placeholder = describe(strategy).slice(0, 60);
    document.querySelectorAll("[data-preset]").forEach((b, i) => b.setAttribute("aria-pressed", String(JSON.stringify({ ...presets[i][1], market: strategy.market }) === key)));
    const absent = strategy.universe.seasons.filter((y) => !files.some((f) => f.season === y));
    if (!files.length) issue = ["unavailable", "No seasons have been published here yet. The link still works."];
    else if (absent.length) issue = ["unavailable", `No data for ${spans(absent)}.`];
  }
  if (issue && (!comparisons.length || !files.length)) return status(...issue);
  if (issue) strategy = null;
  const ticket = generation;
  const url = new URL("./backtest-worker.js", import.meta.url); url.search = new URL(import.meta.url).search;
  worker = new Worker(url, { type: "module" });
  worker.onmessage = ({ data }) => {
    if (ticket !== generation || data.progress) return;
    worker.terminate();
    [...(data.result ? [strategy] : []), ...(data.comparisons || []).map((e) => e.strategy)].forEach((item) => evaluatedStrategies.add(JSON.stringify(normalizeStrategy(item))));
    renderComparison(data);
    if (data.comparisonError) savedNote(`The comparison did not finish. ${data.comparisonError}`);
    if (explicit && matchMedia("(max-width: 699px)").matches) { $("bt-editor").open = false; $("bt-strategy-summary").focus(); }
    if (!data.result) return status(...(issue || ["invalid", data.error || "The calculation did not finish."]));
    output = data; page = 0;
    const s = data.result.summary;
    status(s.bets ? "results" : "empty", s.bets ? `${plural(s.bets, "bet")}, ${gain(s.roi)} return on stake.` : "No bets.");
    renderResults();
  };
  worker.onerror = () => { worker.terminate(); status("invalid", "The calculation did not finish. Try again."); };
  worker.postMessage({ files, strategy, comparisons });
}

async function load() {
  const res = await fetch("/data/backtest/index.json");
  if (!res.ok) throw new Error("The seasons could not be loaded.");
  manifest = await res.json();
  if (manifest.version !== 1 || !Array.isArray(manifest.seasons) || manifest.seasons.some((v) => !Number.isInteger(v))) throw new Error("The seasons could not be read.");
  files = await Promise.all([...new Set(manifest.seasons)].map(async (y) => {
    const r = await fetch(`/data/backtest/${y}.json`);
    if (!r.ok) throw new Error(`${seasonName(y)} could not be loaded.`);
    const f = await r.json(); if (f.season !== y) throw new Error(`${seasonName(y)} could not be read.`);
    return f;
  }));
  rows = files.flatMap(decodeSeason);
  const rounds = new Set();
  for (const years of Object.values(availableSeasons)) years.clear();
  for (const r of rows) {
    availableSeasons[r.forecast].add(r.season);
    if (r.matchday != null) rounds.add(r.season);
  }
  $("bt-rounds-note").textContent = rounds.size ? `Round numbers available in ${spans([...rounds])}` : "No round numbers available.";
  $("bt-market").closest(".bt-row").hidden = !files.some((f) => f.columns.o25);
  $("bt-season").insertAdjacentHTML("beforeend", chips(manifest.seasons.map((y) => [y, seasonName(y)]), "", "v"));
  // A match without a measure never passes a condition on it, so say where one is missing.
  ["rating_gap", "stakes"].forEach((k) => { const has = rows.filter((r) => r[k] != null); fields[k][3] = !has.length ? " · no data" : has.every((r) => r.forecast === "published") ? " · published only" : ""; });
  const clubs = await getJSON("clubs.json").then((c) => new Map(c.clubs.map((x) => [x.id, x.name])), () => new Map());
  rows.forEach((r) => [[r.home_id, r.home], [r.away_id, r.away]].forEach(([id, name]) => {
    if (clubs.has(id)) siteNames.set(name, clubs.get(id));
    if (id) teams.set(id, siteNames.get(name) || name);
  }));
  document.querySelectorAll("[data-add]").forEach((el) => { el.innerHTML = `<option value="">Add a team</option>${[...teams].sort((a, b) => a[1].localeCompare(b[1])).map(([id, name]) => `<option value="${id}">${esc(name)}</option>`).join("")}`; });
  if (files.length) await Promise.all(Object.entries(slugs).map(async ([code, slug]) => {
    try {
      const { matches } = await getJSON(`matches/${slug}.json`);
      matches.forEach((m) => { if (Number.isInteger(m.id) && m.id > 0) matchLinks.add(`${code}/${m.id}`); });
    } catch {}
  }));
}

export async function showBacktest() {
  document.title = "Backtest · Floodlight";
  getJSON("index.json").then((idx) => { if (location.hash.startsWith("#backtest")) setStatus(idx.map((r) => r.generated_at).sort().at(-1)); }).catch(() => {
    if (location.hash.startsWith("#backtest")) $("status-text").textContent = "Historical simulation";
  });
  if (!$("bt-form")) { shell(); fill(normalizeStrategy({})); }
  readSavedStorage();
  clearTimeout(timer); worker?.terminate(); generation++;
  const ticket = generation; $("bt-results").hidden = $("bt-comparison").hidden = true;
  status("loading", "Loading the seasons…");
  try {
    loadPromise ||= load().catch((err) => { loadPromise = null; throw err; }); await loadPromise;
    if (ticket !== generation) return;
    // Locked until now: nothing could run, and an early change would have discarded the link’s settings.
    document.querySelector(".bt-strategy").disabled = false;
    fill(location.hash === "#backtest" ? normalizeStrategy({}) : decodeStrategy(location.hash));
    run(false);
  } catch (err) { if (ticket === generation) status(location.hash.includes("/") ? "invalid" : "unavailable", err.message); }
}

/* ---------- results ---------- */
const bankrolls = new Map();
// One small chart a season, all on the same scale.
function renderBankrollCharts(chartEl, tableEl, { bankrolls: all, starts, names }) {
  const seasons = [...new Set(all.flatMap((b) => b.map((p) => p.season)))].sort().map((season) => {
    const paths = all.map((b) => b.filter((p) => p.season === season)), dates = [...new Set(paths.flat().map((p) => p.day).filter(Boolean))].sort();
    const maps = paths.map((p) => new Map(p.map((pt) => [pt.day, pt.bankroll])));
    let bals = [...starts];
    const steps = [null, ...dates].map((day) => { bals = bals.map((v, i) => maps[i].get(day) ?? v); return { day, bals }; });
    return { season, steps, bet: paths.map((p) => p.length > 0) };
  });
  const vals = seasons.flatMap((s) => s.steps.flatMap((x) => x.bals)), several = names.length > 1;
  const swatch = (i) => (several ? `<i class="sw" style="background:${SERIES[i]}"></i>` : "");
  const paint = () => {
    const width = chartEl.clientWidth || 720, cols = width >= 900 ? 4 : width >= 640 ? 3 : width >= 440 ? 2 : 1, W = Math.floor((width - (cols - 1) * 28) / cols);
    const axis = niceAxis(Math.min(...vals), Math.max(...vals), 3);
    chartEl.innerHTML = `<div data-series>${several ? `<ul class="race-legend">${names.map((n, i) => `<li data-s="${i}" tabindex="0">${swatch(i)}${esc(n)}</li>`).join("")}</ul>` : ""}
      <div class="bt-seasons" style="--cols:${cols}">${seasons.map(({ season, steps, bet }) => `<section><h3>${seasonName(season)}${names.map((n, i) => `<b data-s="${i}">${swatch(i)}${bet[i] ? `${plus(steps.at(-1).bals[i] - starts[i])}u` : "no bets"}</b>`).join("")}</h3>${timeSeriesChart({
        dates: [new Date(Date.parse(steps[1].day) - 864e5).toISOString().slice(0, 10), ...steps.slice(1).map((s) => s.day)],
        series: names.map((n, i) => ({ id: i, label: n, values: steps.map((s) => s.bals[i]) })), W, H: 150, ...axis, fmt: whole, tipValue: (v) => `${fmt(v)}u`,
        refs: new Set(starts).size === 1 ? [{ y: starts[0] }] : [], step: true, ends: false, colors: SERIES, aria: `${seasonName(season)} bankroll in units, ${names.join(" and ")}. The daily values are in the table below.`,
      })}</section>`).join("")}</div></div>`;
  };
  bankrolls.set(chartEl.id, paint);
  paint();
  tableEl.innerHTML = seasons.map(({ season, steps }) => `<h3>${seasonName(season)}</h3>${table(["Date", ...names.map(esc)], steps.map((s) => [s.day ? utcDate(s.day) : "Start", ...s.bals.map((v) => fmt(v))]))}`).join("");
}
watchChart(() => { if (!$("view-backtest").hidden) bankrolls.forEach((paint, id) => { if ($(id)?.clientWidth) paint(); }); }, null);

// How the matches in range turned into bets.
function funnel(c) {
  const { book, timing } = current.execution;
  const lost = [[c.selection_exclusions, "had no such pick"], [c.condition_exclusions, "missed a condition"], [c.zero_stakes, "came out at a zero stake"]].filter(([n]) => n).map(([n, text]) => `${whole(n)} ${text}`);
  return !c.universe_matches ? "No match fits these settings."
    : `${[`${whole(c.fully_priced_matches)} of ${plural(c.universe_matches, "match", "matches")} had ${timings[timing].toLowerCase()} odds${books[book] ? ` from ${books[book]}` : ""}`, ...lost].join(", ")}.`;
}

const groups = {
  competition: ["League", (v) => leagues[v], Object.keys(leagues)],
  price_band: ["Odds", (v) => priceBands[v], Object.keys(priceBands)],
  line_band: ["Handicap", (v) => lineBands[v]],
  season: ["Season", seasonName],
  month: ["Month", (v) => Object.fromEntries(months)[v], months.map(([m]) => String(m))],
  team: ["Team", (v) => team(v)],
};
function renderBreakdown(all = false) {
  const tabs = Object.entries(groups).filter(([k]) => output.result.breakdowns.some((g) => g.dimension === k));
  if (!tabs.some(([k]) => k === group)) group = "competition";
  const [label, name, order] = groups[group];
  const list = output.result.breakdowns.filter((g) => g.dimension === group)
    .sort((a, b) => (order ? order.indexOf(a.value) - order.indexOf(b.value) : group === "team" ? b.profit - a.profit : a.value - b.value));
  $("bt-breakdown").innerHTML = `<div class="chips" role="group" aria-label="Group by">${chips(tabs.map(([k, [l]]) => [k, l]), group, "group")}</div>
    ${returnsTable(label, list.slice(0, all ? undefined : 20).map((g) => [name(g.value), g]))}
    ${!all && list.length > 20 ? `<button type="button" class="more-btn" id="bt-all">Show all ${list.length} teams</button>` : ""}`;
  if ($("bt-all")) $("bt-all").onclick = () => renderBreakdown(true);
}

const team = (name) => esc(siteNames.get(name) || name);
const longDate = (iso) => utcDate(iso, { day: "numeric", month: "short", year: "numeric" });
function renderBets() {
  const { bets } = output.result, last = bets.length - page * PAGE, list = bets.slice(Math.max(0, last - PAGE), last).reverse();
  const balances = new Map(output.result.bankroll.map((p) => [p.day, p.bankroll]));
  $("bt-bets").innerHTML = table(["Date · UTC", "Match", "Bet", "Odds", "Chance", "Edge", "Stake", "Score", "Profit", "Day end"], list.map((b) => {
    const match = `${team(b.home)} v ${team(b.away)}`, linked = matchLinks.has(`${b.comp}/${b.id}`), side = { home: "Home", draw: "Draw", away: "Away", over: "Over 2.5", under: "Under 2.5" }[b.selection] + (b.line == null ? "" : ` ${b.line > 0 ? "+" : ""}${b.line}`.replace("-", "−")), odds = fmt(b.price, 2), score = b.score.join("–");
    const at = utcDate(b.at, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    return [`${longDate(b.day)}<small>Forecast ${at}</small>`, `${linked ? `<a href="#match/${slugs[b.comp]}/${b.id}">${match}</a>` : match}<small>${leagues[b.comp]}</small>`, side,
      odds, share(b.probability), gain(b.edge), `${fmt(b.stake, 2)}u`, score, tone(b.profit, `${outcomes[b.share]} ${plus(b.profit, 2)}u`), `${fmt(balances.get(b.day), 2)}u`];
  }), 3);
  $("bt-prev").disabled = page === 0; $("bt-next").disabled = last <= PAGE;
  $("bt-page").textContent = `${whole(page * PAGE + 1)}–${whole(page * PAGE + list.length)} of ${whole(bets.length)}`;
}

function renderData() {
  const count = (f, kind) => f.columns.forecast.filter((x) => x === kind).length || null, calibration = [...new Set(files.map((f) => f.calibration_version).filter(Boolean))].join(", ");
  return `<p class="note">Odds and results: football-data.co.uk. Replays start from each Tuesday and Friday, 00:00 UTC. The time each price was taken is approximate.</p>
    <details class="bt-more"><summary>Seasons and files</summary>${table(["Season", "Replayed", "Published", "First match", "Last match", "Built"], files.map((f) => {
      const days = f.columns.kickoff.toSorted();
      return [`<a href="/data/backtest/${f.season}.json">${seasonName(f.season)}</a>`, whole(count(f, "replayed") ?? null), whole(count(f, "published")), longDate(days[0]), longDate(days.at(-1)), longDate(f.generated_at)];
    }))}<p class="note">95% intervals resample UTC match days 2,000 times with fixed stakes and seed 7. Files include sources and hashes. Calibration ${esc(calibration)}.</p></details>`;
}

function renderResults() {
  const { result, reference } = output, s = result.summary, r = reference.summary, { calibration, current_published, current_replayed } = result.periods;
  if (!s.bets) {
    $("bt-results").innerHTML = `<fieldset class="frame hero"><legend>Result</legend><div class="who"><h1>No bets</h1><p class="caption">${funnel(result.coverage)}</p></div></fieldset>`;
    return;
  }
  const handicap = current.market === "ah", published = current.universe.forecast === "published", now = published ? current_published : current_replayed, same = current.rule.pick === "market_favourite" && !current.rule.conditions.length && !current.universe.team_side && current.stake.method === "flat";
  const periods = Object.values(result.periods).filter((p) => p.first != null).map((p) => {
    const years = p.first === p.last ? seasonName(p.first) : `${seasonName(p.first)}–${seasonName(p.last)}`;
    const label = `${years} · ${p.forecast === "published" ? "published receipts" : "replayed"}`;
    const includes = (y) => y >= p.first && y <= p.last;
    const seasons = current.universe.seasons;
    const sub = p.forecast !== current.universe.forecast || (seasons.length && !seasons.some(includes)) ? "Not selected"
      : ![...availableSeasons[p.forecast]].some(includes) ? "Unavailable"
      : p.universe_matches ? `${plural(p.universe_matches, "match", "matches")} · ${fmt(p.summary.staked, p.summary.staked % 1 ? 1 : 0)}u staked` : "No matching games";
    return [`${label}<small>${sub}</small>`, p.summary];
  });
  const tiles = [
    ["Profit", `${plus(s.profit)}u`, `${fmt(s.staked, s.staked % 1 ? 1 : 0)}u staked`],
    ["Won", share(s.strike_rate), `odds implied ${share(s.implied_strike_rate)}`, handicap && "Returned stakes are left out. Half wins and half losses count half."],
    ["Model expected", gain(s.mean_edge), "average edge per bet"],
    s.clv != null && ["Closing-line value", gain(s.clv), `over ${plural(s.clv_bets, "bet")}`, `How much better the odds taken were than the closing odds${handicap ? ", where the handicap stayed the same" : ""}`],
    ["Worst drawdown", `${fmt(s.max_drawdown_units)}u`, `${plural(s.longest_losing_run, "loss", "losses")} in a row`, "The biggest fall and the longest losing run within one season"],
    !same && ["Market favourite", gain(r.roi), `${current.stake.unit}u on all ${plural(r.bets, "match", "matches")}`],
  ].filter(Boolean);
  const latest = now.first != null && seasonName(now.first);
  const selected = latest && availableSeasons[now.forecast].has(now.first)
    && (!current.universe.seasons.length || current.universe.seasons.includes(now.first));
  const flag = selected && calibration.summary.roi > 0 && !(now.summary.roi > 0)
    ? `Edge found in-sample. The strategy made a profit in the tuning seasons. ${now.summary.bets ? `It made no profit in ${latest}.` : `It has no bets in ${latest}.`}` : "";
  const tried = evaluatedStrategies.size, lowest = Math.min(...result.bankroll.map((b) => b.bankroll));
  const caveats = [
    published ? "Published: what this site showed before kickoff." : "Replayed: today’s model, given only what was known before each match.",
    calibration.universe_matches && "Tuning flatters the older seasons.",
    handicap ? "At a handicap the model is overconfident: the line already allows for most of what it knows." : "The odds have been more accurate than the model.",
    selected && `${latest} is a fair test only of a strategy chosen before seeing it.`,
    `<span id="bt-session-count">${plural(tried, "strategy", "strategies")} tested this session.</span> Intervals exclude the effect of trying several strategies.`,
    { avg: "The market average can’t be bet.", max: "The best price is the highest of many bookmakers, so it may never have been on offer." }[current.execution.book],
    "Excludes bookmaker limits, slippage and tax. No betting advice.",
  ].filter(Boolean).join(" ");
  $("bt-results").innerHTML = `
    <fieldset class="frame hero bt-hero"><legend>Result</legend><div class="hero-in">
      <div class="who"><h1>Return on stake</h1><p class="caption">${plural(s.bets, "bet")} at average odds of ${fmt(s.average_price, 2)}<br>95% interval ${range(s)}</p></div>
      <div id="bt-roi" class="numeral ${s.roi < 0 ? "bt-lost" : "bt-won"}">${gain(s.roi)}</div></div></fieldset>
    <section class="tiles" id="bt-summary" aria-label="Summary">${tiles.map(([label, value, sub, tip]) => `<div class="tile"><h2${tip ? ` ${focusTip(tip)}` : ""}>${label}</h2><b>${value}</b><span>${sub}</span></div>`).join("")}</section>
    <fieldset class="frame"><legend>By period</legend>
      <div id="bt-period-table">${returnsTable("Forecasts", periods)}</div>
      <p id="bt-overfit"${flag ? "" : " hidden"}>${flag}</p><p class="note">${caveats}</p></fieldset>
    <fieldset class="frame"><legend>Bankroll by season · units</legend><div id="bt-chart"></div>
      <p class="note">Every season starts at ${fmt(current.bankroll, 0)}u.${lowest < 0 ? " Stakes don’t follow the balance, so it can fall below zero." : ""}</p>
      <details class="bt-more"><summary>Daily values</summary><div class="bt-daily" id="bt-chart-table"></div></details></fieldset>
    <fieldset class="frame"><legend>Breakdown</legend><div id="bt-breakdown"></div></fieldset>
    <fieldset class="frame"><legend>Bets · 90 minutes</legend><p class="note">${funnel(result.coverage)} Day end shows the settled balance.${handicap ? " Chance leaves out returned stakes." : ""}</p><div id="bt-bets"></div>
      <div class="bt-actions"><button id="bt-prev" class="chip" type="button">Newer</button><span id="bt-page"></span><button id="bt-next" class="chip" type="button">Older</button></div></fieldset>
    <fieldset class="frame"><legend>Data</legend>${renderData()}</fieldset>`;
  renderBankrollCharts($("bt-chart"), $("bt-chart-table"), same
    ? { bankrolls: [result.bankroll], starts: [current.bankroll], names: ["Strategy"] }
    : { bankrolls: [result.bankroll, reference.bankroll], starts: [current.bankroll, current.bankroll], names: ["Strategy", `Market favourite, ${current.stake.unit}u a bet`] });
  renderBreakdown(); renderBets();
  $("bt-breakdown").onclick = (e) => { const b = e.target.closest("[data-group]"); if (b) { group = b.dataset.group; renderBreakdown(); } };
  $("bt-prev").onclick = () => { page--; renderBets(); }; $("bt-next").onclick = () => { page++; renderBets(); };
}

function renderComparison(data) {
  const cmps = data.comparisons || [];
  $("bt-comparison").hidden = cmps.length !== 2;
  if (cmps.length !== 2) return;
  const bets = data.overlap.bets, any = cmps.some((e) => e.result.summary.bets);
  $("bt-comparison").innerHTML = `<fieldset class="frame"><legend>Comparison</legend>
    ${returnsTable("Strategy", cmps.map((e) => { const what = describe(e.strategy); return [`${esc(e.name)}${what.startsWith(e.name) ? "" : `<small>${esc(what)}</small>`}`, e.result.summary]; }))}
    <p class="note" id="bt-compare-overlap">${any ? `Both bet on ${plural(bets.both, "match", "matches")}; the first alone on ${whole(bets.only_a)}, the second alone on ${whole(bets.only_b)}. Each interval is for its own strategy, not for the gap between them.` : "Neither placed a bet."}</p>
    <details class="bt-more"><summary>Coverage</summary>${table(["Strategy", "Leagues", "Seasons", "Matches", "Priced", "Staked"], cmps.map(({name, result, population: p}) => [esc(name), p.comps.map((c) => leagues[c]).join(", "), spans(p.seasons), whole(p.fixtures), whole(result.coverage.fully_priced_matches), `${fmt(result.summary.staked)}u`]), 3)}<p class="note">${plural(data.overlap.fixtures.both, "match", "matches")} in common. Each line resets to its own starting balance.</p></details>
    ${any ? '<div id="bt-compare-chart"></div><details class="bt-more"><summary>Daily values</summary><div class="bt-daily" id="bt-compare-table"></div></details>' : ""}</fieldset>`;
  if (any) renderBankrollCharts($("bt-compare-chart"), $("bt-compare-table"), { bankrolls: cmps.map((e) => e.result.bankroll), starts: cmps.map((e) => e.strategy.bankroll), names: cmps.map((e) => e.name) });
}
