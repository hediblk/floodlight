import { $, esc, getJSON, setStatus, boardTable } from "./core.js";
import { decodeSeason, normalizeStrategy, encodeStrategy, decodeStrategy } from "./backtest-engine.js";

const leagues = { PL: "Premier League", PD: "La Liga", BL1: "Bundesliga", SA: "Serie A", FL1: "Ligue 1" };
const slugs = { PL: "premier-league", PD: "la-liga", BL1: "bundesliga", SA: "serie-a", FL1: "ligue-1" };
const picks = { model_favourite: "Model favourite", market_favourite: "Market favourite", edge: "Best edge", disagreement: "Model / market disagreement", home: "Home win", draw: "Draw", away: "Away win" };
const methods = { flat: "Flat stake", fraction: "Fixed bankroll fraction", probability: "By model probability", edge: "By edge", kelly: "Kelly", to_win: "To win" };
const books = { bet365: "Bet365", avg: "Market average · benchmark", max: "Market maximum · optimistic benchmark", betfair_exchange: "Betfair exchange", pinnacle: "Pinnacle", betfair: "Betfair sportsbook", betfred: "Betfred", betvictor: "BetVictor", bwin: "bwin", paddypower: "Paddy Power", skybet: "Sky Bet", williamhill: "William Hill", ladbrokes: "Ladbrokes", interwetten: "Interwetten", "1xbet": "1xBet", betmgm: "BetMGM", betway: "Betway" };
const fields = { p: ["Model probability (%)", 100], edge: ["Expected return (%)", 100], gap: ["Model − market (probability points)", 100], price: ["Price (decimal odds)", 1], xg_diff: ["Expected goals · side minus opponent", 1], xg_total: ["Expected goals · total", 1], rating_gap: ["Strength rating gap (points)", 1], elo_agrees: ["Elo agrees", 1], stakes: ["Stakes tag", 1] };
const SAVED_KEY = "floodlight.backtest.saved-strategies.v1";

const fmt = (x, d = 1) => (x == null ? "Unavailable" : Number(x).toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (x) => (x == null ? "Unavailable" : `${fmt(x * 100)}%`);
const units = (x) => `${fmt(x)} u`;
const seasonName = (y) => `${y}/${String(Number(y) + 1).slice(-2)}`;
const opts = (map) => Object.entries(map).map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join("");
const sel = (id, l, map, multi = false) => `<label>${l}<select id="bt-${id}" ${multi ? 'multiple size="3"' : ""}>${opts(map)}</select></label>`;
const numIn = (id, l, v, min = 0, max = "", step = "any") => `<label>${l}<input id="bt-${id}" type="number" value="${v}" min="${min}" ${max !== "" ? `max="${max}"` : ""} step="${step}" required></label>`;
const btTable = (headers, rows, cls = "bt-table") => boardTable(headers, rows, { cls, wrap: false });
const interval = (s) => (s.roi_low == null ? "Unavailable · fewer than two match dates" : `${pct(s.roi_low)} to ${pct(s.roi_high)}`);
const metric = (l, v) => `<div><dt>${l}</dt><dd>${v}</dd></div>`;

let files = [], rows = [], manifest, loadPromise, worker, timer, generation = 0, current, output, page = 0;
let savedStrategies = [], evaluatedStrategies = new Set(), savedStorageIssue = "", matchLinks = new Set();

function shell() {
  $("view-backtest").innerHTML = `<fieldset class="frame bt-strategy"><legend>Backtest · Strategy</legend>
    <p class="note">The model does not beat the market in these historical baseline strategies. Presets are examples, not winning strategies.</p>
    <details id="bt-editor" open><summary id="bt-strategy-summary">Configure a strategy</summary><form id="bt-form">
      <div class="chips bt-presets" role="group" aria-label="Example strategies">${[["model", "Model favourite"], ["market", "Market favourite"], ["value", "Edge ≥5%"], ["kelly", "¼ Kelly · edge ≥5%"]].map(([id, t]) => `<button class="chip" type="button" data-preset="${id}">${t}</button>`).join("")}</div>
      <div class="bt-controls">${sel("pick", "Selection · 90-minute 1X2", picks)}${sel("method", "Staking method", methods)}${sel("book", "Bookmaker / price source", books)}${sel("timing", "Price timing", { pre: "Pre-closing", close: "Closing" })}</div>
      <p id="bt-timing-note" class="note">Published forecasts require closing execution. No price or timing is substituted when missing.</p>
      <details id="bt-advanced"><summary>Universe, conditions & stake settings</summary>
        <h2>Universe</h2><p class="note">No selection means all available. Use Ctrl / ⌘ to select several leagues or seasons.</p>
        <div class="bt-controls">${sel("comp", "Leagues", leagues, true)}${sel("season", "Seasons", {}, true)}${sel("forecast", "Forecast provenance", { replayed: "Replayed · standalone", published: "Published before kickoff" })}${sel("include", "Include teams · known IDs only", {}, true)}${sel("exclude", "Exclude teams · known IDs only", {}, true)}${sel("venue", "Included team's venue", { any: "Any venue", home: "Home", away: "Away" })}
          <label class="bt-check"><input id="bt-team-side" type="checkbox">Bet only on an included team</label>
          <label>Rounds · inclusive, blank = all<input id="bt-rounds" placeholder="e.g. 10, 38" inputmode="numeric"></label>
          <label>Months · 1–12, blank = all<input id="bt-months" placeholder="e.g. 4, 5" inputmode="numeric"></label>
          <label>UTC weekdays · Mon 0 to Sun 6<input id="bt-weekdays" placeholder="e.g. 1, 2, 3" inputmode="numeric"></label></div>
        <h2>Conditions · all must hold</h2><p class="note">Unknown evidence fails a condition. Expected goals are pre-match estimates; observed xG never selects a bet. For draws, side differences use the absolute home–away gap.</p>
        <div id="bt-conditions"></div><button id="bt-add-condition" class="chip" type="button">Add condition</button>
        <h2>Stake settings</h2><div class="bt-controls">${numIn("unit", "Base stake / target profit (units)", 1, 0.001)}${numIn("bankroll", "Starting bankroll per season (units)", 100, 0.001)}${numIn("fraction", "Bankroll fraction / Kelly multiplier (0–1)", 0.01, 0.0001, 1)}${numIn("cap", "Per-bet bankroll cap (0–1)", 0.03, 0.0001, 1)}${numIn("daily-cap", "Batch exposure cap (0–1)", 1, 0.0001, 1)}${numIn("trust", "Kelly model trust (0–1)", 1, 0, 1)}${numIn("commission", "Commission on net winnings (%)", 0, 0, 99.99)}</div>
        <label id="bt-bands-label">Optional probability bands · probability fractions and units (JSON)<textarea id="bt-bands" rows="2" placeholder='[{"min":0.5,"max":1,"stake":1}]'></textarea></label>
        <p id="bt-stake-note" class="note"></p></details>
      <div class="bt-actions"><button class="chip" id="bt-run" type="submit">Run backtest</button><button class="chip" id="bt-reset" type="button">Reset strategy</button><a id="bt-share" class="chip" href="#backtest">Strategy link</a></div>
    </form></details>
    <section class="bt-saved-tools" aria-labelledby="bt-saved-heading"><h2 id="bt-saved-heading">Saved strategies</h2>
      <p class="note">Saved in this browser. URL strategy links continue to work independently.</p>
      <div class="bt-controls bt-saved-controls"><label>Name current strategy<input id="bt-save-name" maxlength="60" value="My strategy"></label><button id="bt-save" class="chip" type="button">Save current</button><label>Load or delete<select id="bt-saved"></select></label><button id="bt-load-saved" class="chip" type="button">Load saved</button><button id="bt-delete-saved" class="chip" type="button">Delete saved</button></div>
      <p id="bt-saved-status" class="note" role="status" aria-live="polite"></p>
      <h2>Compare two saved strategies</h2>
      <div class="bt-controls bt-compare-controls"><label>Strategy A<select id="bt-compare-a"></select></label><label>Strategy B<select id="bt-compare-b"></select></label><button id="bt-compare" class="chip" type="button">Compare strategies</button></div>
      <p class="note">Save two configurations, then compare them on the same season-reset bankroll chart with their own intervals and coverage. Editing the strategy clears the comparison.</p></section>
    <p id="bt-session-count" class="note" aria-live="polite">Distinct strategies evaluated this session: 0.</p>
    <p id="bt-status" class="note" role="status" aria-live="polite" data-state="loading">Loading available seasons…</p></fieldset>
    <div id="bt-results" hidden></div><div id="bt-comparison" hidden></div>`;
  $("bt-form").addEventListener("submit", (e) => { e.preventDefault(); schedule(true); });
  $("bt-form").addEventListener("input", () => schedule());
  $("bt-form").addEventListener("change", (e) => {
    if (e.target.id === "bt-method") $("bt-fraction").value = e.target.value === "kelly" ? 0.25 : 0.01;
    if (e.target.id === "bt-book") $("bt-commission").value = e.target.value === "betfair_exchange" ? 2 : 0;
    syncControls(); schedule();
  });
  $("bt-add-condition").onclick = () => { addCondition(); schedule(); };
  $("bt-reset").onclick = () => { fill(normalizeStrategy({})); schedule(); };
  $("bt-save").onclick = saveCurrentStrategy;
  $("bt-load-saved").onclick = loadSavedStrategy;
  $("bt-delete-saved").onclick = deleteSavedStrategy;
  $("bt-compare").onclick = compareSavedStrategies;
  document.querySelectorAll("[data-preset]").forEach((b) => {
    b.onclick = () => {
      const k = b.dataset.preset;
      fill(normalizeStrategy({ rule: { pick: k === "market" ? "market_favourite" : ["value", "kelly"].includes(k) ? "edge" : "model_favourite", conditions: ["value", "kelly"].includes(k) ? [{ field: "edge", op: ">=", value: 0.05 }] : [] }, stake: { method: k === "kelly" ? "kelly" : "flat" } }));
      schedule();
    };
  });
  refreshSavedControls();
}

const sameValue = (a, b) => a === b || (Boolean(a && b) && typeof a === "object" && typeof b === "object" && Array.isArray(a) === Array.isArray(b) && Object.keys(a).length === Object.keys(b).length && Object.keys(a).every((k) => Object.hasOwn(b, k) && sameValue(a[k], b[k])));
const savedCount = () => `${savedStrategies.length} saved ${savedStrategies.length === 1 ? "strategy" : "strategies"}.`;
const selectedSaved = (id) => { const i = Number($(id).value); return Number.isInteger(i) ? savedStrategies[i] : null; };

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
      if (skipped) savedStorageIssue = `${skipped} malformed saved ${skipped === 1 ? "strategy was" : "strategies were"} skipped.`;
    }
  } catch { savedStrategies = []; savedStorageIssue = "Saved strategies could not be read. URL sharing and backtests still work."; }
  refreshSavedControls();
}

function refreshSavedControls(selName = null) {
  if (!$("bt-saved")) return;
  const entries = savedStrategies.map((e, i) => `<option value="${i}">${esc(e.name)}</option>`).join("") || '<option value="">No saved strategies</option>';
  ["bt-saved", "bt-compare-a", "bt-compare-b"].forEach((id) => {
    const el = $(id), prev = el.value; el.innerHTML = entries;
    const want = selName == null ? prev : String(savedStrategies.findIndex((e) => e.name === selName));
    if (savedStrategies.length) el.value = Number(want) >= 0 && Number(want) < savedStrategies.length ? want : "0";
  });
  if (savedStrategies.length > 1 && $("bt-compare-a").value === $("bt-compare-b").value) { $("bt-compare-a").value = "0"; $("bt-compare-b").value = "1"; }
  $("bt-load-saved").disabled = $("bt-delete-saved").disabled = !savedStrategies.length;
  $("bt-compare").disabled = savedStrategies.length < 2;
  $("bt-saved-status").textContent = savedStorageIssue || savedCount();
}

function persistSaved() {
  try { localStorage.setItem(SAVED_KEY, JSON.stringify({ version: 1, strategies: savedStrategies })); savedStorageIssue = ""; return true; }
  catch { savedStorageIssue = "This browser could not save strategies. URL sharing and backtests still work."; $("bt-saved-status").textContent = savedStorageIssue; return false; }
}
function saveCurrentStrategy() {
  const name = $("bt-save-name").value.trim();
  if (!name || name.length > 60) { $("bt-saved-status").textContent = "Enter a name of 1–60 characters."; return; }
  try {
    const strategy = normalizeStrategy(read()), i = savedStrategies.findIndex((e) => e.name.toLocaleLowerCase() === name.toLocaleLowerCase());
    if (i < 0) savedStrategies.push({ name, strategy }); else savedStrategies[i] = { name, strategy };
    if (persistSaved()) { refreshSavedControls(name); $("bt-saved-status").textContent = `${name} saved. ${savedCount()}`; }
  } catch (err) { $("bt-saved-status").textContent = err.message; }
}
function loadSavedStrategy() {
  const e = selectedSaved("bt-saved"); if (!e) return;
  try { fill(normalizeStrategy(e.strategy)); $("bt-save-name").value = e.name; $("bt-saved-status").textContent = `${e.name} loaded into the editor.`; schedule(true); }
  catch (err) { $("bt-saved-status").textContent = `Saved strategy is invalid: ${err.message}`; }
}
function deleteSavedStrategy() {
  const e = selectedSaved("bt-saved"); if (!e) return;
  savedStrategies = savedStrategies.filter((x) => x !== e);
  if (persistSaved()) { refreshSavedControls(); $("bt-saved-status").textContent = `${e.name} deleted. ${savedCount()}`; }
}
function compareSavedStrategies() {
  const entries = [selectedSaved("bt-compare-a"), selectedSaved("bt-compare-b")];
  if (entries.some((e) => !e)) { $("bt-saved-status").textContent = "Save two strategies before comparing."; return; }
  try {
    const cmps = entries.map(({ name, strategy }) => ({ name, strategy: normalizeStrategy(strategy) }));
    if (JSON.stringify(cmps[0].strategy) === JSON.stringify(cmps[1].strategy)) { $("bt-saved-status").textContent = "Choose two different strategy configurations to compare."; return; }
    const missing = cmps.flatMap(({ name, strategy }) => strategy.universe.seasons.filter((y) => !files.some((f) => f.season === y)).map((y) => `${name}: ${seasonName(y)} is unavailable`));
    if (missing.length) { $("bt-saved-status").textContent = `${missing.join("; ")}.`; return; }
    $("bt-saved-status").textContent = `Comparing ${cmps[0].name} with ${cmps[1].name}.`;
    schedule(true, cmps);
  } catch (err) { $("bt-saved-status").textContent = `Saved strategy is invalid: ${err.message}`; }
}

function addCondition(c = { field: "edge", op: ">=", value: 0.05 }) {
  const row = Object.assign(document.createElement("div"), { className: "bt-condition" });
  row.innerHTML = `<label>Measure<select class="bt-field">${opts(Object.fromEntries(Object.entries(fields).map(([k, v]) => [k, v[0]])))}</select></label>
    <label>Operator<select class="bt-op">${opts({ ">=": "≥", ">": ">", "<=": "≤", "<": "<", "==": "=", "!=": "≠", between: "Between (inclusive)" })}</select></label>
    <label>Value<input class="bt-value" required></label><button type="button" class="chip bt-remove" aria-label="Remove condition">Remove</button>`;
  const fEl = row.querySelector(".bt-field"), opEl = row.querySelector(".bt-op"), vEl = row.querySelector(".bt-value");
  fEl.value = c.field; opEl.value = c.op;
  const disp = (v) => (typeof v === "boolean" ? String(v) : v * fields[c.field][1]);
  vEl.value = Array.isArray(c.value) ? c.value.map(disp).join(", ") : disp(c.value);
  const hints = () => {
    const bool = ["stakes", "elo_agrees"].includes(fEl.value);
    [...opEl.options].forEach((o) => { o.disabled = bool && !["==", "!="].includes(o.value); });
    if (bool && !["==", "!="].includes(opEl.value)) opEl.value = "==";
    vEl.placeholder = bool ? "true or false" : opEl.value === "between" ? "e.g. 40, 60" : "Number in the labelled unit";
  };
  fEl.onchange = () => { if (["stakes", "elo_agrees"].includes(fEl.value)) vEl.value = "true"; hints(); };
  opEl.onchange = hints;
  row.querySelector(".bt-remove").onclick = () => { row.remove(); $("bt-add-condition").focus(); schedule(); };
  hints(); $("bt-conditions").append(row);
}

const selVals = (id, num = false) => [...$(id).selectedOptions].map((o) => (num ? Number(o.value) : o.value));
function parseList(id) {
  const v = $(id).value.trim(); if (!v) return [];
  const vs = v.split(",").map((x) => (x.trim() === "" ? NaN : Number(x)));
  if (vs.some((x) => !Number.isFinite(x))) throw new Error("Use comma-separated numbers for rounds, months and weekdays.");
  return vs;
}
function read() {
  if (!$("bt-form").checkValidity()) throw new Error("Complete the highlighted numeric fields within their labelled limits.");
  const conditions = [...document.querySelectorAll(".bt-condition")].map((r) => {
    const field = r.querySelector(".bt-field").value, op = r.querySelector(".bt-op").value, raw = r.querySelector(".bt-value").value.trim();
    let value;
    if (["stakes", "elo_agrees"].includes(field)) { if (!["true", "false"].includes(raw)) throw new Error("Stakes and Elo conditions need true or false."); value = raw === "true"; }
    else {
      const p = (v) => (v.trim() === "" ? NaN : Number(v) / fields[field][1]);
      value = op === "between" ? raw.split(",").map(p) : p(raw);
      const vs = Array.isArray(value) ? value : [value];
      if (field === "p" && vs.some((v) => v < 0 || v > 1)) throw new Error("Model probability must be between 0% and 100%.");
      if (field === "price" && vs.some((v) => v <= 1)) throw new Error("Decimal prices must be greater than 1.");
    }
    return { field, op, value };
  });
  return normalizeStrategy({
    universe: { comps: selVals("bt-comp"), seasons: selVals("bt-season", true), forecast: $("bt-forecast").value, include: selVals("bt-include", true), exclude: selVals("bt-exclude", true), venue: $("bt-venue").value, team_side: $("bt-team-side").checked, matchdays: parseList("bt-rounds"), months: parseList("bt-months"), weekdays: parseList("bt-weekdays") },
    rule: { pick: $("bt-pick").value, conditions },
    stake: { method: $("bt-method").value, unit: +$("bt-unit").value, fraction: +$("bt-fraction").value, cap: +$("bt-cap").value, daily_cap: +$("bt-daily-cap").value, trust: +$("bt-trust").value, bands: $("bt-bands").value.trim() ? JSON.parse($("bt-bands").value) : null },
    execution: { book: $("bt-book").value, timing: $("bt-timing").value, commission: +$("bt-commission").value / 100 }, bankroll: +$("bt-bankroll").value,
  });
}
function fill(s) {
  Object.entries({ pick: s.rule.pick, method: s.stake.method, book: s.execution.book, timing: s.execution.timing, forecast: s.universe.forecast, venue: s.universe.venue, rounds: s.universe.matchdays.join(", "), months: s.universe.months.join(", "), weekdays: s.universe.weekdays.join(", "), unit: s.stake.unit, bankroll: s.bankroll, fraction: s.stake.fraction, cap: s.stake.cap, "daily-cap": s.stake.daily_cap, trust: s.stake.trust, commission: s.execution.commission * 100, bands: s.stake.bands ? JSON.stringify(s.stake.bands) : "" }).forEach(([k, v]) => { $(`bt-${k}`).value = v; });
  for (const [k, vs] of Object.entries({ comp: s.universe.comps, season: s.universe.seasons, include: s.universe.include, exclude: s.universe.exclude })) {
    const el = $(`bt-${k}`);
    vs.forEach((v) => { if (![...el.options].some((o) => o.value === String(v))) el.add(new Option(`${v} · unavailable in loaded data`, v)); });
    [...el.options].forEach((o) => { o.selected = vs.map(String).includes(o.value); });
  }
  $("bt-team-side").checked = s.universe.team_side;
  $("bt-conditions").innerHTML = ""; s.rule.conditions.forEach(addCondition);
  syncControls();
}
function syncControls() {
  const pub = $("bt-forecast").value === "published", pre = $("bt-timing").value === "pre";
  $("bt-timing").querySelector('[value="pre"]').disabled = pub; $("bt-forecast").querySelector('[value="published"]').disabled = pre;
  $("bt-timing-note").textContent = pre ? "Published forecasts require closing execution: choose Closing first. Missing prices never fall back to another book or timing." : "Closing execution supports replayed or published forecasts. No later price exists for closing-line value.";
  const inc = selVals("bt-include").length > 0;
  $("bt-venue").disabled = $("bt-team-side").disabled = !inc;
  if (!inc) { $("bt-venue").value = "any"; $("bt-team-side").checked = false; }
  const m = $("bt-method").value, rel = ["kelly", "fraction"].includes(m);
  ["fraction", "cap", "daily-cap"].forEach((k) => { $(`bt-${k}`).disabled = !rel; });
  $("bt-trust").disabled = m !== "kelly"; $("bt-bands-label").hidden = m !== "probability";
  $("bt-stake-note").textContent = rel ? "Bankroll resets each season. Pre-closing bets share their forecast-date starting balance; closing bets use their UTC match-day balance. Caps scale the whole batch. Kelly trust blends model and market only for sizing." : "Unit-return reference: no finite-bankroll constraint. Probability = base × p / 0.5; edge = base × positive edge / 0.05; to win = target / net decimal profit. Probability alone cannot establish value.";
}
const status = (st, msg) => { $("bt-status").dataset.state = st; $("bt-status").textContent = msg; $("bt-results").setAttribute("aria-busy", String(st === "loading")); };
function schedule(explicit = false, cmps = []) {
  clearTimeout(timer); worker?.terminate(); generation++;
  $("bt-results").hidden = $("bt-comparison").hidden = true;
  status("loading", "Updating strategy…");
  timer = setTimeout(() => run(explicit, cmps), explicit ? 0 : 300);
}
function run(explicit, comparisons = []) {
  let strategy = null, issue = null;
  try { strategy = read(); } catch (err) { issue = ["invalid", err.message]; }
  if (strategy) {
    current = strategy;
    const hash = encodeStrategy(strategy); history.replaceState(null, "", hash); $("bt-share").href = hash;
    $("bt-strategy-summary").textContent = `${picks[strategy.rule.pick]} · ${methods[strategy.stake.method]} · ${books[strategy.execution.book]} · ${strategy.execution.timing === "pre" ? "pre-closing" : "closing"}`;
    if (!files.length) issue = ["unavailable", "No backtest seasons are available in this deployment. Your strategy link can still be shared."];
    else if (strategy.universe.seasons.some((y) => !files.some((f) => f.season === y))) issue = ["unavailable", "A season in this strategy is unavailable. Choose only loaded seasons; no partial result is substituted."];
  }
  if (issue && (!comparisons.length || !files.length)) return status(...issue);
  if (issue) strategy = null;
  const ticket = generation;
  status("loading", strategy ? "Calculating strategy and 2,000 match-date bootstrap samples…" : "Calculating the saved-strategy comparison…");
  const url = new URL("./backtest-worker.js", import.meta.url); url.search = new URL(import.meta.url).search;
  worker = new Worker(url, { type: "module" });
  worker.onmessage = ({ data }) => {
    if (ticket !== generation) return;
    if (data.progress) return status("loading", data.progress);
    worker.terminate();
    const compared = data.comparisons || [];
    [...(data.result ? [strategy] : []), ...compared.map((e) => e.strategy)].forEach((item) => evaluatedStrategies.add(JSON.stringify(normalizeStrategy(item))));
    $("bt-session-count").textContent = `Distinct strategies evaluated this session: ${evaluatedStrategies.size}.`;
    renderComparison(data);
    if (data.comparisonError) $("bt-saved-status").textContent = `Comparison could not finish. ${data.comparisonError}`;
    const cmpTxt = compared.length ? ` Compared ${compared.map((e) => e.name).join(" and ")}.` : data.comparisonError ? ` Comparison could not finish: ${data.comparisonError}` : "";
    if (!data.result) { const [st, msg] = issue || ["invalid", data.error || "The calculation could not finish."]; return status(st, `${msg}${compared.length ? " The editor strategy has no result; the saved-strategy comparison below ran on its own." : ""}${cmpTxt}`); }
    output = data; page = 0; renderResults();
    status(data.result.summary.bets ? "results" : "empty", data.result.summary.bets ? `Complete · ${data.result.summary.bets.toLocaleString()} bets.${cmpTxt} Strategy link reflects the editor settings.` : `No bets match this strategy. Review the universe, conditions and price coverage below.${cmpTxt}`);
    if (explicit && matchMedia("(max-width: 699px)").matches) { $("bt-editor").open = false; $("bt-strategy-summary").focus(); }
  };
  worker.onerror = () => { worker.terminate(); status("invalid", "The calculation could not finish. Reset the strategy and try again."); };
  worker.postMessage({ files, strategy, comparisons });
}

async function load() {
  const res = await fetch("data/backtest/index.json");
  if (!res.ok) throw new Error("Season availability could not be loaded. No results are shown.");
  manifest = await res.json();
  if (manifest.version !== 1 || !Array.isArray(manifest.seasons) || manifest.seasons.some((v) => !Number.isInteger(v))) throw new Error("Invalid season availability. No results are shown.");
  files = await Promise.all([...new Set(manifest.seasons)].map(async (y) => {
    const r = await fetch(`data/backtest/${y}.json`);
    if (!r.ok) throw new Error(`Season ${seasonName(y)} could not be loaded. No partial results are shown.`);
    const f = await r.json(); if (f.season !== y) throw new Error("Season file does not match its date.");
    decodeSeason(f); return f;
  }));
  rows = files.flatMap(decodeSeason);
  $("bt-season").innerHTML = opts(Object.fromEntries(manifest.seasons.map((y) => [y, seasonName(y)])));
  const teams = new Map(); rows.forEach((r) => { if (r.home_id) teams.set(r.home_id, r.home); if (r.away_id) teams.set(r.away_id, r.away); });
  $("bt-include").innerHTML = $("bt-exclude").innerHTML = [...teams].sort((a, b) => a[1].localeCompare(b[1])).map(([id, nm]) => `<option value="${id}">${esc(nm)}</option>`).join("");
  if (files.length) await Promise.all(Object.entries(slugs).map(async ([code, slug]) => {
    try { const r = await fetch(`data/matches/${slug}.json`); if (r.ok) (await r.json()).matches.forEach((m) => { if (Number.isInteger(m.id) && m.id > 0) matchLinks.add(`${code}/${m.id}`); }); } catch {}
  }));
}

export async function showBacktest() {
  document.title = "Backtest · Floodlight";
  getJSON("index.json").then((idx) => { if (location.hash.startsWith("#backtest")) setStatus(idx.map((r) => r.generated_at).sort().at(-1)); }).catch(() => { $("status-text").textContent = "Historical simulation"; });
  if (!$("bt-form")) { shell(); fill(normalizeStrategy({})); }
  readSavedStorage();
  clearTimeout(timer); worker?.terminate(); generation++;
  const ticket = generation; $("bt-results").hidden = $("bt-comparison").hidden = true;
  status("loading", "Loading available seasons…");
  try {
    loadPromise ||= load(); await loadPromise;
    if (ticket !== generation) return;
    fill(location.hash === "#backtest" ? normalizeStrategy({}) : decodeStrategy(location.hash)); run(false);
  } catch (err) { if (ticket === generation) status(location.hash.includes("/") ? "invalid" : "unavailable", err.message); }
}

function renderBankrollCharts(chartEl, tableEl, { bankrolls, starts, headers, sub, keyHtml = "", startVal = null, classes, stepped = false, aria, empty, noBets = null }) {
  const seasons = [...new Set(bankrolls.flatMap((b) => b.map((p) => p.season)))].sort();
  let html = "", text = "";
  for (const season of seasons) {
    const paths = bankrolls.map((b) => b.filter((p) => p.season === season)), dates = [...new Set(paths.flat().map((p) => p.day).filter(Boolean))].sort();
    const maps = paths.map((p) => new Map(p.map((pt) => [pt.day, pt.bankroll])));
    let bals = [...starts];
    const steps = [null, ...dates].map((day) => { bals = bals.map((v, i) => maps[i].get(day) ?? v); return { day, bals }; });
    const vals = [0, ...(startVal != null ? [startVal] : []), ...steps.flatMap((s) => s.bals)];
    const low = Math.min(...vals), high = Math.max(...vals), span = high - low || 1;
    const start = Date.parse(dates[0]) - 864e5, end = Date.parse(dates.at(-1));
    const x = (d) => 52 + (((d ? Date.parse(d) : start) - start) / (end - start || 1)) * 622, y = (v) => 160 - ((v - low) / span) * 135;
    const pathD = (i) => stepped
      ? steps.map((s, j) => (j ? `H${x(s.day).toFixed(2)}V${y(s.bals[i]).toFixed(2)}` : `M${x(null).toFixed(2)},${y(s.bals[i]).toFixed(2)}`)).join("")
      : paths[i].map((p, j) => `${j ? "L" : "M"}${x(p.day).toFixed(2)},${y(p.bankroll).toFixed(2)}`).join(" ");
    html += `<div class="bt-season-chart"${keyHtml ? " data-series" : ""}><h2>${seasonName(season)} <span>${sub}</span></h2>${keyHtml}<svg viewBox="0 0 700 195" role="img" aria-label="${esc(aria(seasonName(season)))}">
      ${[low, (low + high) / 2, high].map((v) => `<line x1="52" x2="674" y1="${y(v)}" y2="${y(v)}" class="bt-grid"/><text x="46" y="${y(v) + 4}" text-anchor="end">${fmt(v, 0)}</text>`).join("")}
      ${startVal != null ? `<line x1="52" x2="674" y1="${y(startVal)}" y2="${y(startVal)}" class="bt-start"/>` : ""}
      ${paths.map((p, i) => (p.length ? `<path d="${pathD(i)}" class="bt-line ${classes[i]}"${keyHtml ? ` data-s="${i}"` : ""}/>` : "")).join("")}
      <text x="52" y="185">Start</text><text x="674" y="185" text-anchor="end">${esc(dates.at(-1) || "")}</text></svg></div>`;
    text += `<h2>${seasonName(season)}</h2>${btTable(headers, steps.map((s) => [s.day || "Season reset", ...s.bals.map((v, i) => (noBets && !paths[i].length ? noBets : fmt(v)))]))}`;
  }
  chartEl.innerHTML = html || `<p class="note">${empty}</p>`;
  tableEl.innerHTML = text || '<p class="note">No daily values.</p>';
}

function renderResults() {
  const { result, reference } = output, s = result.summary, u = current.universe;
  const chosenFiles = files.filter((f) => !u.seasons.length || u.seasons.includes(f.season));
  $("bt-results").innerHTML = `
    <fieldset class="frame hero bt-hero"><legend>Result · historical simulation</legend><div class="hero-in">
      <div class="who"><h1>Return on stake</h1><p class="caption">${s.bets.toLocaleString()} bets · ${units(s.staked)} staked<br>95% interval: ${interval(s)}</p><p class="caption">${u.forecast === "published" ? "Published before kickoff · standalone forecasts" : "Replayed standalone forecasts"}</p></div>
      <div id="bt-roi" class="numeral ${s.roi < 0 ? "bt-negative" : ""}">${s.roi == null ? "—" : pct(s.roi)}</div></div>
      <p class="note">Calibration used 2015/16–2025/26. 2026/27 was unseen by calibration, but these results are available to strategy exploration and are not an untouched strategy holdout. Replayed forecasts and published receipts are separate. Historical simulation, not betting advice.</p></fieldset>
    <fieldset class="frame"><legend>Calibration and 2026/27 results</legend><p class="note">Calibration seasons use replayed forecasts. Current-season replay and published receipts stay separate; a missing result is shown explicitly.</p><div id="bt-period-table"></div><p id="bt-overfit" class="note"></p></fieldset>
    <fieldset class="frame"><legend>Bankroll · units</legend><p class="note">Solid amber: strategy. Dashed ink: market favourite, flat ${units(current.stake.unit)} per bet, same universe and prices, no conditions or bet-on-team restriction. Each season starts at ${units(current.bankroll)}; seasons are never joined.</p>
      <div id="bt-chart"></div><p class="note">${["kelly", "fraction"].includes(current.stake.method) ? "Strategy sizes from a finite bankroll." : "Strategy is a unit-return reference and can fall below zero; it has no finite-bankroll constraint."} Reference ROI ${pct(reference.summary.roi)} · ${reference.summary.bets.toLocaleString()} bets · ${units(reference.summary.staked)} staked · 95% interval ${interval(reference.summary)}.</p>
      <details class="bt-details"><summary>Daily bankroll values · text equivalent</summary><div id="bt-chart-table"></div></details></fieldset>
    <fieldset class="frame"><legend>Summary</legend><dl id="bt-summary" class="bt-metrics">${metric("Bets", fmt(s.bets, 0))}${metric("Staked", units(s.staked))}${metric("Profit", units(s.profit))}${metric("ROI · 95% interval", `${pct(s.roi)}<small>${interval(s)}</small>`)}${metric("Won / implied by prices", `${pct(s.strike_rate)} / ${pct(s.implied_strike_rate)}`)}${metric("Average decimal price", fmt(s.average_price, 2))}${metric("Mean expected return", pct(s.mean_edge))}${metric("Maximum season drawdown", units(s.max_drawdown_units))}${metric("Longest losing run", `${s.longest_losing_run} bets`)}${metric("Closing-line value", `${pct(s.clv)}<small>${s.clv_bets} of ${s.bets} bets with a close</small>`)}</dl>
      <p class="note">95% intervals use 2,000 resamples of UTC match dates, seed 7, conditional on realized stakes. They do not account for searching strategies or re-size Kelly under reordered outcomes. Drawdowns and losing runs reset per season.</p></fieldset>
    <fieldset class="frame"><legend>Breakdowns</legend><label class="bt-breakdown-label">Group bets by<select id="bt-breakdown">${opts({ season: "Season", competition: "League", price_band: "Decimal price band", team: "Team", month: "UTC month" })}</select></label><div id="bt-breakdown-table"></div><p class="note">Original portfolio stakes, not independently resized. Each fixture belongs to both teams in the team view.</p></fieldset>
    <fieldset class="frame"><legend>Bet log</legend><p class="note">90-minute results. Links appear only for known fixtures available on this site. Balance is the season’s settled day-end balance, not an intra-day sizing balance.</p><div id="bt-bets" class="bt-log-scroll" tabindex="0" role="region" aria-label="Scrollable bet log"></div><div class="bt-actions"><button id="bt-prev" class="chip" type="button">Previous 100</button><span id="bt-page"></span><button id="bt-next" class="chip" type="button">Next 100</button></div></fieldset>
    <fieldset class="frame"><legend>Coverage & provenance</legend><div id="bt-coverage"></div></fieldset>`;
  $("bt-results").hidden = false;
  const periods = result.periods, srcName = u.forecast === "published" ? "published receipts" : "replayed forecasts";
  const defs = [
    ["calibration", "2015/16–2025/26 · replayed", chosenFiles.some((f) => f.season >= 2015 && f.season <= 2025), "replayed", !u.seasons.length || u.seasons.some((y) => y >= 2015 && y <= 2025)],
    ["current_replayed", "2026/27 · replayed", chosenFiles.some((f) => f.season === 2026), "replayed", !u.seasons.length || u.seasons.includes(2026)],
    ["current_published", "2026/27 · published receipts", chosenFiles.some((f) => f.season === 2026), "published", !u.seasons.length || u.seasons.includes(2026)],
  ];
  $("bt-period-table").innerHTML = btTable(["Forecast source / period · coverage", "Bets / staked", "ROI · 95% interval"], defs.map(([k, lbl, hasF, kind, selS]) => {
    const p = periods[k], ps = p.summary;
    const av = u.forecast !== kind ? `Not selected; this strategy uses ${srcName}.` : !selS ? "Season range not selected in this strategy." : !hasF ? "Season data is not available." : !p.universe_matches ? (k === "current_published" ? "No published receipts match this universe; replayed rows are separate." : "No matches match the selected leagues and filters.") : !ps.bets ? `${p.universe_matches.toLocaleString()} matches in the universe; no bets passed the rule and price checks.` : `${p.universe_matches.toLocaleString()} matches in the selected universe.`;
    return [`${lbl}<small>${esc(av)}</small>`, `${fmt(ps.bets, 0)} bets<small>${units(ps.staked)} staked</small>`, `${pct(ps.roi)}<small>95% interval: ${interval(ps)}</small>`];
  }));
  const cal = periods.calibration.summary, cur = u.forecast === "published" ? periods.current_published.summary : periods.current_replayed.summary;
  $("bt-overfit").textContent = cal.roi > 0 && cur.bets && cur.roi <= 0 ? `Edge found in-sample: calibration-season ROI is positive, while 2026/27 ${u.forecast} ROI is not. The current season was unseen by calibration, but strategy choices can use these results.`
    : cal.roi > 0 && !cur.bets ? "Edge found in-sample: calibration-season ROI is positive, and no matching 2026/27 bet result is available for comparison." : "No positive calibration-season result to flag for this strategy.";
  renderBankrollCharts($("bt-chart"), $("bt-chart-table"), {
    bankrolls: [result.bankroll, reference.bankroll], starts: [current.bankroll, current.bankroll], headers: ["UTC date", "Strategy (u)", "Market favourite (u)"],
    sub: `Reset to ${units(current.bankroll)}`, startVal: current.bankroll, classes: ["", "bt-reference"],
    keyHtml: '<p class="key"><span class="k-item" data-s="0"><i class="sw" style="background:var(--amber)"></i>Strategy</span><span class="k-item" data-s="1"><i class="sw" style="background:var(--series-2)"></i>Market favourite, flat stake</span></p>',
    aria: (sn) => `${sn} bankroll in units: the strategy and the market favourite. Daily values follow in the table.`, empty: "No settled bets to plot.",
  });
  const renderBreakdown = () => {
    const dim = $("bt-breakdown").value, gs = result.breakdowns.filter((g) => g.dimension === dim);
    $("bt-breakdown-table").innerHTML = btTable(["Group", "Bets / staked", "ROI / 95% interval", "Profit"], gs.map((g) => [esc(dim === "season" ? seasonName(g.value) : leagues[g.value] || g.value), `${g.bets}<small>${units(g.staked)}</small>`, `${pct(g.roi)}<small>${interval(g)}</small>`, units(g.profit)])) + (!gs.length ? '<p class="note">No bets in this group.</p>' : "");
  };
  const renderBets = () => {
    const bets = result.bets, sl = bets.slice(page * 100, (page + 1) * 100), bals = new Map(result.bankroll.map((p) => [`${p.season}/${p.day}`, p.bankroll]));
    $("bt-bets").innerHTML = btTable(["UTC date", "Match / forecast origin", "Selection", "Price", "Model", "Edge", "Stake", "Result / profit", "Day-end balance"], sl.map((b) => {
      const nm = `${esc(b.home)} – ${esc(b.away)}`, link = Number.isInteger(b.id) && b.id > 0 && matchLinks.has(`${b.comp}/${b.id}`) ? `<a href="#match/${slugs[b.comp]}/${b.id}">${nm}</a>` : nm;
      return [b.day, `${link}<small>${esc(b.at)} · ${esc(b.comp)}</small>`, esc(b.selection), fmt(b.price, 2), pct(b.probability), pct(b.edge), units(b.stake), `<span class="bt-outcome ${b.won ? "bt-won" : "bt-lost"}">${b.won ? "Won" : "Lost"}</span> ${b.score.join("–")}<small>${units(b.profit)}</small>`, units(bals.get(`${b.season}/${b.day}`))];
    }), "bt-log");
    $("bt-prev").disabled = page === 0; $("bt-next").disabled = (page + 1) * 100 >= bets.length;
    $("bt-page").textContent = bets.length ? `${page * 100 + 1}–${Math.min((page + 1) * 100, bets.length)} of ${bets.length}` : "No bets";
  };
  renderBreakdown(); renderBets(); renderCoverage(chosenFiles);
  $("bt-breakdown").onchange = renderBreakdown; $("bt-prev").onclick = () => { page--; renderBets(); }; $("bt-next").onclick = () => { page++; renderBets(); };
}

function renderComparison(data) {
  const cmps = data.comparisons || [];
  if (cmps.length !== 2) { $("bt-comparison").hidden = true; return; }
  $("bt-comparison").hidden = false;
  const lbl = ({ name, strategy: s }) => `${name} · ${s.universe.forecast}, ${picks[s.rule.pick]}, ${methods[s.stake.method]}, ${books[s.execution.book]} ${s.execution.timing === "pre" ? "pre-closing" : "closing"}`;
  const runs = (ys) => ys.reduce((rs, y) => { const l = rs.at(-1); if (l && y === l[1] + 1) l[1] = y; else rs.push([y, y]); return rs; }, []).map(([a, b]) => (a === b ? seasonName(a) : `${seasonName(a)}–${seasonName(b)}`)).join(", ");
  const uFilt = (u) => [u.include.length && `${u.include.length} included ${u.include.length === 1 ? "team" : "teams"}${u.venue !== "any" ? ` at ${u.venue}` : ""}${u.team_side ? ", bets on them only" : ""}`, u.exclude.length && `${u.exclude.length} excluded ${u.exclude.length === 1 ? "team" : "teams"}`, u.matchdays.length && `rounds ${u.matchdays.join("–")}`, u.months.length && `months ${u.months.join(", ")}`, u.weekdays.length && `UTC weekdays ${u.weekdays.join(", ")}`].filter(Boolean).join("; ") || "no team or calendar filters";
  $("bt-comparison").innerHTML = `<fieldset class="frame"><legend>Strategy comparison</legend>
    <p class="note">Amber solid: ${esc(lbl(cmps[0]))}. Ink dashed: ${esc(lbl(cmps[1]))}. Each path resets to its own starting bankroll for every season.</p>
    <div id="bt-compare-summary"></div><p id="bt-compare-overlap" class="note"></p><div id="bt-compare-chart"></div>
    <details class="bt-details"><summary>Daily bankroll values · text equivalent</summary><div id="bt-compare-table"></div></details>
    <p class="note">Each 95% interval is separate: 2,000 draws resampling that strategy’s own settled UTC match dates, with shared seed 7. They are not a paired interval and give no interval for the ROI difference. Coverage remains strategy-specific; the chart does not combine seasons. Each line holds its balance on days without its own bets, steps on the UTC match date it settles, and both end on the season’s last date in either strategy, as in the table.</p></fieldset>`;
  $("bt-compare-summary").innerHTML = btTable(["Saved strategy · fixture population · coverage", "Bets / staked · ROI · 95% interval"], cmps.map((e) => {
    const r = e.result, s = r.summary, c = r.coverage, p = e.population, u = e.strategy.universe;
    const pop = p.fixtures ? `${p.comps.map((x) => leagues[x]).join(", ")} · ${runs(p.seasons)} · ${u.forecast} forecasts · kickoffs ${p.first} to ${p.last} · ${uFilt(u)} · ${fmt(p.fixtures, 0)} fixtures, ${fmt(p.bet_fixtures, 0)} with a bet.` : `No fixtures match this universe (${uFilt(u)}).`;
    const cov = `${fmt(c.input_rows, 0)} input rows; ${fmt(c.universe_matches, 0)} in universe; ${fmt(c.fully_priced_matches, 0)} priced; ${fmt(c.missing_price_voids, 0)} missing-price voids; ${fmt(c.selection_exclusions, 0)} selection exclusions; ${fmt(c.condition_exclusions, 0)} condition exclusions; ${fmt(c.zero_stakes, 0)} zero stakes.`;
    return [`${esc(e.name)}<small>${esc(`${picks[e.strategy.rule.pick]} · ${methods[e.strategy.stake.method]} · ${e.strategy.execution.book} ${e.strategy.execution.timing} · ${u.forecast}`)}</small><small>${esc(pop)}</small><small>${esc(cov)}</small>`, `${fmt(s.bets, 0)} bets; ${units(s.staked)} staked<small>ROI ${pct(s.roi)} · 95% interval: ${interval(s)}</small>`];
  }));
  const [a, b] = cmps.map((e) => e.name), f = data.overlap.fixtures, bs = data.overlap.bets;
  $("bt-compare-overlap").textContent = `Fixtures matched by league, kickoff and teams. Eligible (in universe): ${fmt(f.both, 0)} in both, ${fmt(f.only_a, 0)} only in ${a}, ${fmt(f.only_b, 0)} only in ${b}. Wagered: ${fmt(bs.both, 0)} bet by both, ${fmt(bs.only_a, 0)} only by ${a}, ${fmt(bs.only_b, 0)} only by ${b}. Each strategy’s ROI is based on its own bets.`;
  renderBankrollCharts($("bt-compare-chart"), $("bt-compare-table"), {
    bankrolls: cmps.map((c) => c.result.bankroll), starts: cmps.map((c) => c.strategy.bankroll),
    headers: ["UTC date", `${esc(a)} (u)`, `${esc(b)} (u)`], sub: "Each strategy resets to its own bankroll",
    classes: ["bt-comparison-a", "bt-comparison-b"], stepped: true, noBets: "No bets",
    aria: (sn) => `${sn} bankroll comparison: ${a} in solid amber and ${b} in dashed ink, held flat on days without bets. Daily values follow in the table.`,
    empty: "Neither saved strategy has settled bets to plot.",
  });
}

function renderCoverage(chosenFiles) {
  const c = output.result.coverage, selRows = rows.filter((r) => chosenFiles.some((f) => f.season === r.season) && (!current.universe.comps.length || current.universe.comps.includes(r.comp)) && r.forecast === current.universe.forecast);
  const miss = (f) => selRows.filter((r) => r[f] == null).length;
  $("bt-coverage").innerHTML = `<dl class="bt-metrics">${Object.entries(c).map(([k, v]) => metric(esc(k.replaceAll("_", " ")), fmt(v, 0))).join("")}</dl>
    <p class="note">Before team/calendar filters and conditions: ${selRows.length} rows in the selected seasons, leagues and forecast kind. Unknown rounds ${miss("matchday")}; ratings ${miss("rating_gap")}; Stakes ${miss("stakes")}; fixture IDs ${miss("id")}. Unknowns are never inferred. Missing prices void a candidate; zero-stake selections are counted separately.</p>
    <p class="note">${["avg", "max"].includes(current.execution.book) ? "Aggregate benchmark: not an executable single-book offer; maximum prices are optimistic and may not have been simultaneously obtainable. " : ""}No account limits, slippage, rejected bets or taxes are modelled. CLV = entry / close − 1; missing closing quotes remain unavailable.</p>
    ${chosenFiles.map((file) => {
      const p = file.provenance || {}, dates = file.columns.kickoff.filter(Boolean).sort();
      return `<details class="bt-details"><summary>${seasonName(file.season)} · ${esc(p.forecast_label || "Calibration status not supplied")} · source dates</summary>
        <p class="note">File generated: ${esc(file.generated_at || "Unknown")}. Covered kickoffs: ${esc(dates[0] || "Unknown")} to ${esc(dates.at(-1) || "Unknown")}. Calibration: ${esc(file.calibration_version || "Unknown")}.</p>
        <p class="note">${esc(p.timing || "Quote observation dates not supplied.")} These are cached source dates, not a claim of current coverage.</p>
        <p class="note">Results cutoffs: ${esc(Object.entries(p.results_cutoff_by_comp || {}).map(([k, d]) => `${k}: ${d}`).join(" · ") || "Not supplied")}. Receipt exclusions: ${esc(p.receipt_exclusions ?? "Unknown")}.</p>
        <p class="note">Historical quotes: football-data.co.uk. Individual quote timestamps are approximate. Archived source hashes identify the exact inputs.</p>
        <details><summary>Source hashes and recorded coverage</summary><pre class="bt-provenance">${esc(JSON.stringify({ coverage: file.coverage, provenance: p }, null, 2))}</pre></details></details>`;
    }).join("")}`;
}
