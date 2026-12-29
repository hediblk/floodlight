const SIDES = { "1x2": ["home", "draw", "away"], ou25: ["over", "under"], ah: ["home", "away"] };
const LEAGUE_ORDER = { PL: "E0", PD: "SP1", BL1: "D1", SA: "I1", FL1: "F1" };
const PICKS = new Set(["model_favourite", "market_favourite", "edge", "disagreement"]);
const FIELDS = new Set(["p", "edge", "gap", "price", "line", "xg_diff", "xg_total", "elo_agrees", "rating_gap", "stakes"]);
const ONE_MARKET = { elo_agrees: "1x2", line: "ah" };
const OPS = new Set([">=", ">", "<=", "<", "==", "!=", "between"]);
const METHODS = new Set(["flat", "fraction", "probability", "edge", "kelly", "to_win"]);
const BOOKS = new Set(["avg", "max", "bet365", "pinnacle", "betfair", "betfair_exchange", "betvictor", "betway", "paddypower", "skybet", "betfred", "bwin", "williamhill", "ladbrokes", "interwetten", "1xbet", "betmgm"]);
const GOAL_BOOKS = new Set(["avg", "max", "bet365", "pinnacle", "betfair_exchange"]);
const BOOK_ALIASES = { average: "avg", best: "max" };
const LEAGUES = new Set(Object.keys(LEAGUE_ORDER));

const fail = (m) => { throw new Error(m); };
const finite = (v) => typeof v === "number" && Number.isFinite(v);
const date = (v) => { const d = new Date(v); return Number.isFinite(d.getTime()) ? d : null; };
const utcDay = (v) => { const d = date(v); return d ? d.toISOString().slice(0, 10) : null; };
const list = (v, clean) => (v == null ? [] : !Array.isArray(v) ? fail("Expected a list") : [...new Set(v.map(clean))]);
const idValue = (v) => { const n = Number(v); return !Number.isInteger(n) || n <= 0 ? fail("Invalid team ID") : n; };
const argmax = (vs) => { let b = 0; for (let i = 1; i < vs.length; i++) if (vs[i] > vs[b]) b = i; return b; };
const priceBand = (p) => (p < 1.5 ? "1-1.5" : p < 2 ? "1.5-2" : p < 3 ? "2-3" : p < 5 ? "3-5" : "5+");
const lineBand = (l) => Math.sign(l) * (Math.abs(l) < 0.75 ? 1 : Math.abs(l) < 1.5 ? 2 : 3);
const fieldFits = (field, market) => (ONE_MARKET[field] ?? market) === market;
const bookFits = (book, market) => market === "1x2" || GOAL_BOOKS.has(book);
const normName = (n) => String(n ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
const selectedTeam = (r, s) => (s === "home" ? r.home_id : s === "away" ? r.away_id : null);
const compareRows = (a, b) => date(a.kickoff).getTime() - date(b.kickoff).getTime() || String(LEAGUE_ORDER[a.comp]).localeCompare(String(LEAGUE_ORDER[b.comp])) || String(a.home_key || normName(a.home)).localeCompare(String(b.home_key || normName(b.home)));

function numbers(triple, label) {
  if (!Array.isArray(triple) || triple.length !== 3 || triple.some((x) => !finite(x) || x < 0 || x > 1)) fail(`Invalid ${label} probabilities`);
  const total = triple.reduce((a, b) => a + b, 0);
  if (!(total > 0) || Math.abs(total - 1) > 1e-3) fail(`Invalid ${label} probabilities`);
  return triple.map((x) => x / total);
}

function validateRow(src, i) {
  if (!src || typeof src !== "object" || !LEAGUES.has(src.comp) || !Number.isInteger(src.season) || !["replayed", "published"].includes(src.forecast)) fail(`Invalid fixture row ${i}`);
  const k = date(src.kickoff), a = date(src.at);
  if (!k || !a || a >= k || typeof src.home !== "string" || typeof src.away !== "string") fail(`Invalid fixture row ${i}`);
  const p = numbers(src.p, "forecast"), elo = src.elo == null ? null : numbers(src.elo, "Elo");
  if (!Array.isArray(src.score) || src.score.length !== 2 || src.score.some((x) => !Number.isInteger(x) || x < 0)) fail(`Invalid score row ${i}`);
  if ([src.home_id, src.away_id].some((id) => id != null && (!Number.isInteger(id) || id <= 0))) fail(`Invalid team ID row ${i}`);
  if (src.matchday != null && (!Number.isInteger(src.matchday) || src.matchday < 1)) fail(`Invalid matchday row ${i}`);
  if (src.prices != null && (typeof src.prices !== "object" || Array.isArray(src.prices))) fail(`Invalid prices row ${i}`);
  if (src.exp != null && (!Array.isArray(src.exp) || src.exp.length !== 2 || src.exp.some((x) => !finite(x) || x < 0))) fail(`Invalid expected-goals row ${i}`);
  if (src.xg != null && (!Array.isArray(src.xg) || src.xg.length !== 2 || src.xg.some((x) => !finite(x) || x < 0))) fail(`Invalid xG row ${i}`);
  if (src.rating_gap != null && !finite(src.rating_gap)) fail(`Invalid rating gap row ${i}`);
  if (src.stakes != null && typeof src.stakes !== "boolean") fail(`Invalid Stakes row ${i}`);
  return { ...src, score: src.score.slice(), p, elo, prices: src.prices || {} };
}

function decodeSeason(file) {
  if (!file || typeof file !== "object" || file.version !== 1 || !file.columns || typeof file.columns !== "object") fail("Invalid season file");
  const cols = file.columns, names = Object.keys(cols);
  if (!names.length || !Array.isArray(cols.comp)) fail("Season file has no column rows");
  const len = cols.comp.length, season = Number(file.season);
  if (!Number.isInteger(season)) fail("Invalid season year");
  if (names.some((n) => !Array.isArray(cols[n]) || cols[n].length !== len)) fail("Season columns must have equal lengths");
  const rows = [];
  for (let i = 0; i < len; i++) {
    rows.push(validateRow({
      id: cols.id?.[i] ?? null, comp: cols.comp[i], season, kickoff: cols.kickoff?.[i], home: cols.home?.[i], away: cols.away?.[i],
      home_id: cols.home_id?.[i] ?? null, away_id: cols.away_id?.[i] ?? null, home_key: cols.home_key?.[i] ?? null, away_key: cols.away_key?.[i] ?? null,
      matchday: cols.matchday?.[i] ?? null, forecast: cols.forecast?.[i], at: cols.at?.[i], score: cols.score?.[i] ?? null,
      xg: cols.xg?.[i] ?? null, p: cols.p?.[i], elo: cols.elo?.[i] ?? null, exp: cols.exp?.[i] ?? null,
      stakes: cols.stakes?.[i] ?? null, rating_gap: cols.rating_gap?.[i] ?? null, prices: cols.prices?.[i] ?? {}, columns: cols, index: i,
    }, i));
  }
  return rows;
}

function normalizeStrategy(input) {
  if (!input || typeof input !== "object" || Array.isArray(input)) fail("Strategy must be an object");
  if (input.v !== undefined && input.v !== 1) fail("Unsupported strategy version");
  const market = input.market ?? "1x2";
  if (!Object.hasOwn(SIDES, market)) fail("Unsupported market");
  const u = input.universe || {}, bookRaw = input.execution?.book ?? "bet365", book = BOOK_ALIASES[bookRaw] || bookRaw;
  if (!BOOKS.has(book) || !bookFits(book, market)) fail("Invalid price book");
  const timing = input.execution?.timing ?? "pre";
  if (!["pre", "close"].includes(timing)) fail("Invalid price timing");
  const pickRaw = input.rule?.pick ?? "model_favourite", pick = ({ model: "model_favourite", market: "market_favourite" })[pickRaw] || pickRaw;
  if (!PICKS.has(pick) && !SIDES[market].includes(pick)) fail("Invalid selection rule");
  const conds = input.rule?.conditions ?? [];
  if (!Array.isArray(conds)) fail("Conditions must be an array");
  const cleanConditions = conds.map((c) => {
    if (!c || !FIELDS.has(c.field) || !fieldFits(c.field, market) || !OPS.has(c.op)) fail("Unsupported condition field or operator");
    const v = c.value;
    if (c.op === "between") { if (!Array.isArray(v) || v.length !== 2 || v.some((x) => !finite(x)) || v[0] > v[1]) fail("Invalid between condition"); }
    else if (c.field === "elo_agrees" || c.field === "stakes") { if (typeof v !== "boolean") fail(`Invalid ${c.field} condition`); }
    else if (!finite(v)) fail("Condition value must be finite");
    return { field: c.field, op: c.op, value: Array.isArray(v) ? v.slice() : v };
  });
  const comps = list(u.comps, (x) => (LEAGUES.has(x) ? x : fail("Invalid competition")));
  const seasons = list(u.seasons, (x) => { const n = Number(x); return Number.isInteger(n) ? n : fail("Invalid season"); });
  const include = list(u.include, idValue), exclude = list(u.exclude, idValue), venue = u.venue ?? "any", teamSide = u.team_side ?? false;
  if (!["any", "home", "away"].includes(venue)) fail("Invalid venue");
  if (typeof teamSide !== "boolean") fail("Invalid team_side filter");
  const matchdays = u.matchdays ?? [];
  if (!Array.isArray(matchdays) || (matchdays.length && (matchdays.length !== 2 || matchdays.some((x) => !Number.isInteger(x) || x < 1 || x > 38) || matchdays[0] > matchdays[1]))) fail("Invalid matchday range");
  const months = list(u.months, (x) => (Number.isInteger(x) && x >= 1 && x <= 12 ? x : fail("Invalid month")));
  const weekdays = list(u.weekday !== undefined ? (u.weekday === "midweek" ? [1, 2, 3] : u.weekday) : (u.weekdays ?? []), (x) => (Number.isInteger(x) && x >= 0 && x <= 6 ? x : fail("Invalid weekday")));
  const forecast = u.forecast ?? "replayed";
  if (!["replayed", "published"].includes(forecast)) fail("Invalid forecast kind");
  const method = input.stake?.method ?? "flat";
  if (!METHODS.has(method)) fail("Invalid staking method");
  const unit = input.stake?.unit ?? 1, fraction = input.stake?.fraction ?? (method === "kelly" ? 0.25 : 0.01);
  const cap = input.stake?.cap ?? 0.03, dailyCap = input.stake?.daily_cap ?? 1, trust = input.stake?.trust ?? 1;
  const base = input.stake?.base ?? "start_of_day", bankroll = input.bankroll ?? 100;
  if (![unit, fraction, cap, dailyCap, trust, bankroll].every(finite) || unit <= 0 || fraction <= 0 || fraction > 1 || cap <= 0 || cap > 1 || dailyCap <= 0 || dailyCap > 1 || trust < 0 || trust > 1 || bankroll <= 0 || base !== "start_of_day") fail("Invalid staking or bankroll value");
  const bands = input.stake?.bands ?? null;
  if (method === "probability" && bands !== null && (!Array.isArray(bands) || bands.some((b) => !b || !finite(b.min) || !finite(b.max) || !finite(b.stake) || b.min < 0 || b.max > 1 || b.min > b.max || b.stake < 0))) fail("Invalid probability bands");
  const commission = input.execution?.commission ?? 0;
  if (!finite(commission) || commission < 0 || commission >= 1) fail("Invalid commission");
  if ((teamSide || venue !== "any") && !include.length) fail("Venue and team-side filters require an included team");
  if (teamSide && market === "ou25") fail("Over/under bets back no team");
  if (forecast === "published" && timing === "pre") fail("Published forecasts support closing prices only");
  if (forecast === "published" && market === "ah") fail("Published forecasts have no handicap chances");
  return {
    v: 1, market, rule: { pick, conditions: cleanConditions }, bankroll,
    universe: { comps, seasons, include, exclude, venue, team_side: teamSide, matchdays: matchdays.slice(), months, weekdays, forecast },
    stake: { method, unit, fraction, cap, daily_cap: dailyCap, trust, base, bands: bands ? bands.map((b) => ({ min: b.min, max: b.max, stake: b.stake })) : null },
    execution: { book, timing, commission: input.execution?.commission ?? (book === "betfair_exchange" ? 0.02 : 0) },
  };
}

const encodeStrategy = (s) => `#backtest/${encodeURIComponent(JSON.stringify(normalizeStrategy(s)))}`;
function decodeStrategy(hash) {
  const m = String(hash).match(/(?:^#?backtest\/)(.+)$/);
  if (!m) fail("Invalid backtest URL state");
  try { return normalizeStrategy(JSON.parse(decodeURIComponent(m[1]))); } catch (err) { fail(`Invalid backtest URL state: ${err.message}`); }
}

function universeMatch(row, u) {
  if (u.comps.length && !u.comps.includes(row.comp)) return false;
  if (u.seasons.length && !u.seasons.includes(row.season)) return false;
  if (row.forecast !== u.forecast) return false;
  const ids = [row.home_id, row.away_id].filter((x) => x != null).map(Number);
  if (u.include.length && !u.include.some((id) => ids.includes(id))) return false;
  if (u.exclude.some((id) => ids.includes(id))) return false;
  if (u.venue !== "any" && u.include.length && !u.include.some((id) => (u.venue === "home" ? row.home_id : row.away_id) === id)) return false;
  const k = date(row.kickoff); if (!k) return false;
  if (u.months.length && !u.months.includes(k.getUTCMonth() + 1)) return false;
  if (u.weekdays.length && !u.weekdays.includes((k.getUTCDay() + 6) % 7)) return false;
  if (u.matchdays.length && !(u.matchdays[0] === 1 && u.matchdays[1] === 38) && (!Number.isInteger(row.matchday) || row.matchday < u.matchdays[0] || row.matchday > u.matchdays[1])) return false;
  return true;
}

// What a bet is made from. `risk` is the share of the stake expected to be won or lost, not returned.
function offer(row, { market, execution: { book } }, timing) {
  if (market === "1x2") return { prices: row.prices?.[book]?.[timing], probs: numbers(row.p, "forecast"), risk: 1, line: null };
  const at = (name) => row.columns?.[name]?.[row.index];
  const [line, first, risk] = market === "ah" ? at(`ah_line_${timing}`) || [] : [null, at("o25"), 1];
  return { prices: at(`${market}_${book}_${timing}`), probs: [first, 1 - first], risk, line };
}

// 1 won, 0.5 half won, 0 stake returned, -0.5 half lost, -1 lost.
function settle([home, away], market, side, line) {
  if (market === "1x2") return Math.sign(away - home) + 1 === side ? 1 : -1;
  const lead = market === "ou25" ? home + away - 2.5 : home - away + line;
  return Math.max(-1, Math.min(1, 2 * (side ? 0 - lead : lead)));
}

function conditionValue(field, row, bet, prices, probs) {
  const towards = (gap) => (bet.selection === "home" ? gap : bet.selection === "away" ? -gap : Math.abs(gap));
  if (field === "p") return bet.probability;
  if (field === "edge" || field === "price" || field === "line") return bet[field];
  if (field === "gap") return probs[bet.side] - (1 / prices[bet.side]) / prices.reduce((s, p) => s + 1 / p, 0);
  if (field === "xg_diff") return !Array.isArray(row.exp) || row.exp.length !== 2 || row.exp.some((x) => !finite(x)) ? null : towards(row.exp[0] - row.exp[1]);
  if (field === "xg_total") return Array.isArray(row.exp) && row.exp.length === 2 && row.exp.every(finite) ? row.exp[0] + row.exp[1] : null;
  if (field === "elo_agrees") return row.elo == null ? null : argmax(row.elo) === bet.side;
  if (field === "rating_gap") return !finite(row.rating_gap) ? null : towards(row.rating_gap);
  if (field === "stakes") return typeof row.stakes === "boolean" ? row.stakes : null;
  return null;
}

function passes(val, { op, value: v }) {
  if (val == null) return false;
  return op === ">=" ? val >= v : op === ">" ? val > v : op === "<=" ? val <= v : op === "<" ? val < v : op === "==" ? val === v : op === "!=" ? val !== v : op === "between" ? val >= v[0] && val <= v[1] : false;
}

function bootstrapValue(seed, counter) {
  let state = (seed + Math.imul(counter, 0x6d2b79f5)) >>> 0;
  let bits = Math.imul(state ^ (state >>> 15), state | 1);
  bits ^= bits + Math.imul(bits ^ (bits >>> 7), bits | 61);
  bits ^= bits >>> 14;
  return (bits >>> 0) / 4294967296;
}
function percentile(s, q) {
  if (!s.length) return null;
  const pos = (s.length - 1) * q, lo = Math.floor(pos), f = pos - lo;
  return s[lo] * (1 - f) + s[Math.min(lo + 1, s.length - 1)] * f;
}

function summarize(bets, opts) {
  const staked = bets.reduce((s, b) => s + b.stake, 0), profit = bets.reduce((s, b) => s + b.profit, 0);
  const byDay = new Map();
  for (const b of bets) { const t = byDay.get(b.day) || [0, 0]; t[0] += b.stake; t[1] += b.profit; byDay.set(b.day, t); }
  const days = [...byDay.keys()].sort(), daily = days.map((d) => byDay.get(d));
  let roiLow = null, roiHigh = null;
  if (days.length > 1 && staked > 0) {
    const samples = [];
    for (let i = 0; i < opts.bootstrap; i++) {
      let ss = 0, sp = 0;
      for (let j = 0; j < days.length; j++) { const idx = Math.floor(bootstrapValue(opts.seed >>> 0, i * days.length + j + 1) * days.length); ss += daily[idx][0]; sp += daily[idx][1]; }
      samples.push(sp / ss);
    }
    samples.sort((a, b) => a - b);
    roiLow = percentile(samples, 0.025); roiHigh = percentile(samples, 0.975);
  }
  let drawdown = 0, longest = 0;
  for (const season of [...new Set(bets.map((b) => b.season))].sort((a, b) => a - b)) {
    const rs = bets.filter((b) => b.season === season), dm = new Map();
    for (const b of rs) dm.set(b.day, (dm.get(b.day) || 0) + b.profit);
    let bal = 0, high = 0, run = 0;
    for (const d of [...dm.keys()].sort()) { bal += dm.get(d); high = Math.max(high, bal); drawdown = Math.max(drawdown, high - bal); }
    for (const b of rs) { run = b.share > 0 ? 0 : run + (b.share < 0); longest = Math.max(longest, run); }
  }
  const clvBets = bets.filter((b) => finite(b.closing_price)), decided = bets.reduce((s, b) => s + Math.abs(b.share), 0);
  return {
    bets: bets.length, staked, profit, roi: staked ? profit / staked : null, roi_low: roiLow, roi_high: roiHigh, clusters: days.length,
    strike_rate: decided ? bets.reduce((s, b) => s + Math.max(b.share, 0), 0) / decided : null,
    implied_strike_rate: decided ? bets.reduce((s, b) => s + Math.abs(b.share) / b.price, 0) / decided : null,
    average_price: bets.length ? bets.reduce((s, b) => s + b.price, 0) / bets.length : null,
    mean_edge: bets.length ? bets.reduce((s, b) => s + b.edge, 0) / bets.length : null,
    clv_bets: clvBets.length, clv: clvBets.length ? clvBets.reduce((s, b) => s + b.price / b.closing_price - 1, 0) / clvBets.length : null,
    max_drawdown_units: drawdown, longest_losing_run: longest,
  };
}

function stakeBets(selected, strategy) {
  const s = strategy.stake, bankroll = strategy.bankroll;
  const sorted = selected.slice().sort((a, b) => a.season - b.season || a.bet_day.localeCompare(b.bet_day) || compareRows(a, b));
  if (!["fraction", "kelly"].includes(s.method)) {
    const unit = (b) => s.method === "flat" ? s.unit : s.method === "probability" ? (!s.bands ? (s.unit * b.probability) / 0.5 : (s.bands.find((x) => b.probability >= x.min && b.probability <= x.max)?.stake ?? 0)) : s.method === "edge" ? (s.unit * Math.max(0, b.edge)) / 0.05 : s.method === "to_win" ? s.unit / (b.effective_price - 1) : 0;
    return sorted.map((b) => ({ ...b, stake: unit(b) })).filter((b) => b.stake > 0);
  }
  const stakes = new Array(sorted.length).fill(0);
  let season = null, balance = bankroll, settledAt = null;
  for (let i = 0; i < sorted.length;) {
    const bd = sorted[i].bet_day, bs = sorted[i].season;
    let end = i + 1;
    while (end < sorted.length && sorted[end].bet_day === bd && sorted[end].season === bs) end++;
    if (bs !== season) { season = bs; balance = bankroll; settledAt = null; }
    if (settledAt && settledAt > new Date(`${bd}T00:00:00Z`)) fail("Overlapping unsettled betting batches need explicit reserved-cash settlement");
    const group = sorted.slice(i, end);
    const fracs = group.map((b) => (s.method === "fraction" ? Math.min(s.fraction, s.cap) : b.trusted_probability * b.effective_price - 1 > 0 ? Math.min(s.cap, (s.fraction * (b.trusted_probability * b.effective_price - 1)) / (b.effective_price - 1)) : 0));
    const scale = Math.min(1, s.daily_cap / Math.max(fracs.reduce((a, b) => a + b, 0), Number.EPSILON));
    const batch = fracs.map((v) => balance * v * scale);
    group.forEach((_, j) => { stakes[i + j] = batch[j]; });
    balance = Math.max(0, balance + group.reduce((sum, b, j) => sum + batch[j] * b.return, 0));
    settledAt = new Date(`${utcDay(Math.max(...group.map((b) => date(b.kickoff).getTime())))}T00:00:00Z`);
    settledAt.setUTCDate(settledAt.getUTCDate() + 1);
    i = end;
  }
  return sorted.map((b, i) => ({ ...b, stake: stakes[i] })).filter((b) => b.stake > 0).sort(compareRows);
}

function forecastPeriods(rows) {
  // The tuning window is fixed. A season filter must never turn an older
  // replay into the latest season, or move it into the calibration set.
  const calibration = { key: "calibration", first: 2015, last: 2025, forecast: "replayed" };
  const later = [...new Set(rows.map((r) => r.season))].filter((y) => y > calibration.last).sort((a, b) => a - b);
  if (!later.length) later.push(null); // Preserve empty current_* summaries for historical-only inputs.
  return [calibration, ...later.flatMap((year) => ["replayed", "published"].map((forecast) => ({
    key: `${year === later.at(-1) ? "current" : year}_${forecast}`, first: year, last: year, forecast,
  })))];
}

function bankrollHistory(bets, start) {
  const seasons = new Map();
  for (const b of bets) {
    if (!seasons.has(b.season)) seasons.set(b.season, new Map());
    const days = seasons.get(b.season);
    days.set(b.day, (days.get(b.day) ?? 0) + b.profit);
  }
  return [...seasons.keys()].sort((a, b) => a - b).flatMap((season) => {
    const days = seasons.get(season);
    let bankroll = start;
    return [{ season, day: null, bankroll }, ...[...days.keys()].sort().map((day) => {
      bankroll += days.get(day);
      return { season, day, bankroll };
    })];
  });
}

function runBacktest(filesOrRows, strategyInput, options = {}) {
  const strategy = normalizeStrategy(strategyInput), opts = { bootstrap: options.bootstrap ?? 2000, seed: options.seed ?? 7 };
  if (!Number.isInteger(opts.bootstrap) || opts.bootstrap < 1 || !Number.isInteger(opts.seed) || opts.seed < 0 || opts.seed >= 2 ** 32) fail("Invalid bootstrap options");
  const source = Array.isArray(filesOrRows) ? filesOrRows : [filesOrRows];
  const decoded = Array.isArray(filesOrRows) && (!filesOrRows.length || filesOrRows[0]?.comp);
  const rows = decoded ? filesOrRows.map(validateRow) : source.flatMap((v) => (Array.isArray(v) ? v.map(validateRow) : v?.columns ? decodeSeason(v) : fail("Expected season files or decoded rows")));
  const coverage = { input_rows: rows.length, universe_matches: 0, fully_priced_matches: 0, condition_exclusions: 0, selection_exclusions: 0, zero_stakes: 0, missing_price_voids: 0, bets: 0 };
  const periodDefs = options.periods === false ? [] : forecastPeriods(rows);
  const inPeriod = (p, r) => p.first != null && r.season >= p.first && r.season <= p.last && r.forecast === p.forecast;
  const periodMatches = Object.fromEntries(periodDefs.map(({ key }) => [key, 0])), selected = [], u = strategy.universe;
  const { market, rule: { pick }, execution: { timing } } = strategy, sides = SIDES[market];
  for (const row of rows) {
    if (!universeMatch(row, u)) continue;
    coverage.universe_matches++;
    const period = periodDefs.find((p) => inPeriod(p, row));
    if (period) periodMatches[period.key]++;
    const { prices, probs, risk, line } = offer(row, strategy, timing);
    if (!Array.isArray(prices) || prices.length !== sides.length || prices.some((x) => !finite(x) || x <= 1) || !probs.every(finite)) { coverage.missing_price_voids++; continue; }
    coverage.fully_priced_matches++;
    const mProbs = prices.map((p) => 1 / p), mTot = mProbs.reduce((a, b) => a + b, 0);
    const effPrices = prices.map((p) => 1 + (p - 1) * (1 - strategy.execution.commission)), edges = probs.map((p, i) => risk * (p * effPrices[i] - 1));
    // Handicap prices are close to even, so the favourite is the team giving goals.
    const model = argmax(probs), favourite = line ? (line < 0 ? 0 : 1) : argmax(mProbs);
    const side = pick === "model_favourite" ? model : pick === "market_favourite" ? favourite : pick === "disagreement" ? (model !== favourite ? model : null) : pick === "edge" ? argmax(edges) : sides.indexOf(pick);
    if (side == null || (u.team_side && !u.include.includes(Number(selectedTeam(row, sides[side]))))) { coverage.selection_exclusions++; continue; }
    // A closing price is comparable only at the same handicap.
    const close = timing === "pre" ? offer(row, strategy, "close") : null, closeP = close?.line === line ? close.prices?.[side] : null;
    const share = settle(row.score, market, side, line);
    const bet = {
      id: row.id, comp: row.comp, season: row.season, forecast: row.forecast, kickoff: row.kickoff, home: row.home, away: row.away,
      home_id: row.home_id, away_id: row.away_id, home_key: row.home_key, away_key: row.away_key, matchday: row.matchday, at: row.at,
      day: utcDay(row.kickoff), bet_day: timing === "pre" ? utcDay(row.at) : utcDay(row.kickoff),
      selection: sides[side], side, line: line && side ? -line : line, price: prices[side], closing_price: finite(closeP) && closeP > 1 ? closeP : null, probability: probs[side],
      trusted_probability: strategy.stake.trust * probs[side] + ((1 - strategy.stake.trust) * mProbs[side]) / mTot,
      edge: edges[side], effective_price: effPrices[side],
      share, return: share > 0 ? share * (effPrices[side] - 1) : share, profit: 0, stake: 0,
      score: row.score.slice(), xg: row.xg, exp: row.exp, rating_gap: row.rating_gap, stakes_tag: row.stakes,
    };
    if (!strategy.rule.conditions.every((c) => passes(conditionValue(c.field, row, bet, prices, probs), c))) { coverage.condition_exclusions++; continue; }
    selected.push(bet);
  }
  const stakedBets = stakeBets(selected, strategy);
  coverage.zero_stakes = selected.length - stakedBets.length; coverage.bets = stakedBets.length;
  for (const b of stakedBets) b.profit = b.stake * b.return;
  const bankroll = bankrollHistory(stakedBets, strategy.bankroll);
  let breakdowns = [];
  if (options.breakdowns !== false) {
    const groups = {}, add = (k, v, b) => { (groups[`${k}:${v}`] ||= { dimension: k, value: String(v), bets: [] }).bets.push(b); };
    for (const b of stakedBets) { add("season", b.season, b); add("competition", b.comp, b); if (b.home) add("team", b.home, b); if (b.away) add("team", b.away, b); add(...(b.line == null ? ["price_band", priceBand(b.price)] : ["line_band", lineBand(b.line)]), b); add("month", Number(b.day.slice(5, 7)), b); }
    breakdowns = Object.values(groups).map((g) => ({ dimension: g.dimension, value: g.value, ...summarize(g.bets, opts) }));
  }
  return {
    strategy, coverage, summary: summarize(stakedBets, opts), bets: stakedBets, bankroll, breakdowns,
    periods: Object.fromEntries(periodDefs.map(({ key, ...p }) => [key, {
      ...p, universe_matches: periodMatches[key], summary: summarize(stakedBets.filter((b) => inPeriod(p, b)), opts),
    }])),
  };
}

export { decodeSeason, normalizeStrategy, runBacktest, encodeStrategy, decodeStrategy, universeMatch, fieldFits, bookFits };
