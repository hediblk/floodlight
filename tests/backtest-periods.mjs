import assert from "node:assert/strict";
import test from "node:test";
import { runBacktest } from "../site/assets/backtest-engine.js";

function match(season, overrides = {}) {
  return {
    season, comp: "PL", home: "North", away: "South", forecast: "replayed",
    at: `${season}-08-01T00:00:00Z`, kickoff: `${season}-08-02T15:00:00Z`,
    p: [0.5, 0.25, 0.25], score: [1, 0], prices: { bet365: { close: [2, 3, 4] } },
    ...overrides,
  };
}

const closing = { execution: { timing: "close" } };
const rows = [
  match(2028, { score: [0, 1] }),
  match(2026, { forecast: "published", p: [0.25, 0.25, 0.5] }),
  match(2025), match(2026),
  match(2028, { forecast: "published", score: [0, 1], p: [0.25, 0.25, 0.5] }),
  match(2028, { forecast: "published", home: "East", away: "West", prices: {} }),
];

test("historical files alone leave both current periods empty", () => {
  const { periods } = runBacktest([match(2015), match(2025)], closing);
  assert.deepEqual(Object.keys(periods), ["calibration", "current_replayed", "current_published"]);
  assert.equal(periods.calibration.summary.bets, 2);
  for (const p of [periods.current_replayed, periods.current_published]) {
    assert.deepEqual([p.first, p.last, p.universe_matches, p.summary.bets], [null, null, 0, 0]);
  }
});

test("the latest loaded season rolls forward without filling gaps or expanding calibration", () => {
  const { periods } = runBacktest(rows, closing);
  assert.deepEqual(Object.entries(periods).map(([key, p]) =>
    [key, p.first, p.last, p.forecast, p.universe_matches, p.summary.bets, p.summary.profit]), [
    ["calibration", 2015, 2025, "replayed", 1, 1, 1],
    ["2026_replayed", 2026, 2026, "replayed", 1, 1, 1],
    ["2026_published", 2026, 2026, "published", 0, 0, 0],
    ["current_replayed", 2028, 2028, "replayed", 1, 1, -1],
    ["current_published", 2028, 2028, "published", 0, 0, 0],
  ]);
});

test("published receipts count unpriced matches and stay separate from replays", () => {
  const { periods, summary } = runBacktest(rows, { ...closing, universe: { forecast: "published" } });
  assert.equal(summary.bets, 2);
  assert.equal(periods["2026_published"].summary.profit, -1);
  assert.equal(periods.current_published.universe_matches, 2);
  assert.equal(periods.current_published.summary.bets, 1);
  assert.equal(periods.current_published.summary.profit, 3);
  assert.equal(periods.current_replayed.universe_matches, 0);
});

test("selecting an older season keeps the latest season in place", () => {
  const { periods, summary } = runBacktest(rows, { ...closing, universe: { seasons: [2026] } });
  assert.deepEqual(periods["2026_replayed"].summary, summary);
  assert.equal(summary.bets, 1);
  assert.equal(periods.current_replayed.first, 2028);
  assert.equal(periods.current_replayed.universe_matches, 0);
});

test("daily balances combine simultaneous bets, compound, and reset each season", () => {
  const matches = [
    match(2028, { score: [0, 1] }),
    match(2026, { kickoff: "2026-08-03T19:00:00Z", score: [0, 1] }),
    match(2026), match(2026, { home: "East", away: "West" }),
  ];
  const strategy = { ...closing, bankroll: 64, stake: { method: "fraction", fraction: 0.125, cap: 0.125 } };
  const result = runBacktest(matches, strategy);
  assert.deepEqual(result.bankroll, [
    { season: 2026, day: null, bankroll: 64 },
    { season: 2026, day: "2026-08-02", bankroll: 80 },
    { season: 2026, day: "2026-08-03", bankroll: 70 },
    { season: 2028, day: null, bankroll: 64 },
    { season: 2028, day: "2028-08-02", bankroll: 56 },
  ]);
  const comparison = runBacktest(matches, strategy, { breakdowns: false, periods: false });
  assert.deepEqual(comparison, { ...result, breakdowns: [], periods: {} });
});
