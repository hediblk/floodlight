import { decodeSeason, normalizeStrategy, runBacktest, universeMatch } from "./backtest-engine.js";

const fixtureKey = (r) => [r.comp, r.kickoff, r.home_key ?? r.home, r.away_key ?? r.away].join("|");
const day = (t) => new Date(t).toISOString().slice(0, 10);
const overlap = (a, b) => { let both = 0; for (const k of a) if (b.has(k)) both++; return { both, only_a: a.size - both, only_b: b.size - both }; };

function population(rows, strategy, result) {
  const u = rows.filter((r) => universeMatch(r, strategy.universe)), ts = u.map((r) => Date.parse(r.kickoff));
  return {
    keys: new Set(u.map(fixtureKey)), bets: new Set(result.bets.map(fixtureKey)),
    comps: [...new Set(u.map((r) => r.comp))].sort(), seasons: [...new Set(u.map((r) => r.season))].sort((a, b) => a - b),
    first: ts.length ? day(ts.reduce((a, b) => Math.min(a, b))) : null, last: ts.length ? day(ts.reduce((a, b) => Math.max(a, b))) : null,
  };
}

self.onmessage = ({ data: { files, strategy, comparisons = [] } }) => {
  let rows;
  try { rows = files.flatMap(decodeSeason); } catch (err) { return self.postMessage({ error: err.message }); }
  const msg = {};
  if (strategy) {
    try {
      const result = runBacktest(rows, strategy);
      self.postMessage({ progress: "Calculating market-favourite reference…" });
      const { summary, bankroll } = runBacktest(rows, {
        ...strategy, rule: { pick: "market_favourite", conditions: [] },
        universe: { ...strategy.universe, team_side: false },
        stake: { method: "flat", unit: strategy.stake.unit },
      }, { breakdowns: false, periods: false });
      msg.reference = { summary, bankroll };
      msg.result = result;
    } catch (err) { msg.error = err.message; delete msg.reference; }
  }
  if (comparisons.length) {
    let name = "";
    try {
      const pops = [];
      msg.comparisons = comparisons.map(({ name: lbl, strategy: input }, i) => {
        name = lbl;
        self.postMessage({ progress: `Comparing saved strategy ${i + 1} of ${comparisons.length}…` });
        const norm = normalizeStrategy(input), result = runBacktest(rows, norm, { breakdowns: false, periods: false }), p = population(rows, norm, result);
        pops.push(p);
        return { name: lbl, strategy: norm, result, population: { comps: p.comps, seasons: p.seasons, first: p.first, last: p.last, fixtures: p.keys.size, bet_fixtures: p.bets.size } };
      });
      msg.overlap = { fixtures: overlap(pops[0].keys, pops[1].keys), bets: overlap(pops[0].bets, pops[1].bets) };
      for (const comparison of msg.comparisons) {
        const { summary, bankroll, coverage } = comparison.result;
        comparison.result = { summary, bankroll, coverage };
      }
    } catch (err) { delete msg.comparisons; msg.comparisonError = `${name}: ${err.message}`; }
  }
  self.postMessage(msg);
};
