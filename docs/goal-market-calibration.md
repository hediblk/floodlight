# Goal-market calibration (8 December 2026)

Over 2.5 goals and both teams to score (BTTS) now pass through a saved logistic recalibration, and the displayed score grid is [raked to match them](#a-consistent-score-grid-8-december-2026). This follows the cheap check in [R4](research-backlog-2026-10-24.md#r4-goal-distribution-beyond-poisson): the published over 2.5 beat the league rate but trailed the market and was overconfident, and BTTS ran about two points low.

**Update (10 December 2026).** The goal model now has its own [shape](goal-shape.md) (an openness shrink and binomial goal counts), and the map was [refitted on the new grid](#refit-on-the-new-goal-grid-10-december-2026). The tables below describe the original map on the Poisson grid. The Champions League [keeps the Poisson grid](goal-shape.md#champions-league-kept-on-the-poisson-grid-10-december-2026), so that original map is kept, frozen, for it in [`goal_market_calibration_poisson.json`](../src/standing_prediction/goal_market_calibration_poisson.json), a byte-for-byte copy of `goals-d0975ac064e9` from commit `267789b`.

## The map

For each market, `p' = 1 / (1 + exp(-(a + b · logit p)))`, where `p` is the share of the score grid after its outcomes are matched to the blended 1X2 forecast (`describe_match`). The coefficients live in [`goal_market_calibration.json`](../src/standing_prediction/goal_market_calibration.json), version `goals-d0975ac064e9`:

| Market | Intercept `a` | Slope `b` |
| --- | --- | --- |
| Over 2.5 | +0.062 | 0.761 |
| BTTS | +0.103 | 0.679 |

A slope below 1 pulls both markets toward the middle; the positive intercepts lift them. Forecasts load the artifact and never refit it. `calibrated_weights.json` is unchanged.

## Data

`football-calibrate-goals` (in `packages/forecast-calibration`) replays the published no-odds forecast for every match of E0, SP1, D1, I1 and F1, 2015/16–2025/26: 55 league-seasons and 19,763 matches. Each match is forecast from the preceding Tuesday or Friday 00:00 UTC with the saved weights, xG weight and xG scale, the same origins and inputs as the weight calibration. Only results before the origin enter a fit.

## Evaluation

Fixed before scoring: an expanding window where each test season, 2017/18–2025/26, is recalibrated with coefficients fitted only on earlier seasons. Adopt only if the gain beats 0.0005 log loss and two standard errors clustered by league-season, and points the same way on the 2026/27 published forecasts.

| 16,111 test matches | Observed | Raw mean | New mean | Raw log loss | New log loss | Change (SE) | Seasons better |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Over 2.5 | 0.529 | 0.523 | 0.539 | 0.6773 | 0.6761 | −0.0012 (0.0004) | 8 of 9 |
| BTTS | 0.538 | 0.519 | 0.537 | 0.6869 | 0.6848 | −0.0020 (0.0005) | 8 of 9 |

The logistic slope of outcomes on forecasts moves from 0.76 to 0.97 for over 2.5 and from 0.66 to 0.91 for BTTS (1 is calibrated). 2017/18 is the only season that gets slightly worse in both markets; it is also the season with the shortest training window.

**Against the market.** On the 16,109 test matches with football-data.co.uk pre-closing over/under averages (proportional de-margin), the market's log loss is 0.6710. The raw forecast trails it by 0.0063; the recalibration closes about 19% of that gap. The rest is information the score grid does not carry.

**Per-league intercepts** (common slope) did no better than one pooled map: −0.0011 for over 2.5 and −0.0018 for BTTS. The pooled map is kept.

**2026/27 holdout.** On 656 finished domestic matches of the current season, scored with the full-history coefficients: over 2.5 −0.0015 (SE 0.0023), BTTS −0.0024 (SE 0.0023). Both point the same way and are within noise. This season scores more than the model expects (observed over 2.5 rate 0.576), which the map only partly absorbs.

## What the recalibration changed

- `describe_match` returns the recalibrated `btts` and `over_2_5`. Domestic match forecasts, the Champions League (which shares `describe_match`) and the site's `btts`/`o25` all take them.
- The What if engine applies the same map from `matchups.json`'s `goal_calibration`. Python reference cases now carry `over_2_5` and `btts`, and `scripts/check_site.py` compares the browser engine with them.
- The numerical baselines record the artifact's hash and coefficients; only `btts` and `over_2_5` moved.

Published receipts in `site/data/history` are immutable and keep their raw values. Finished fixtures without a receipt are reconstructed on every build and so take the new values.

## A consistent score grid (8 December 2026)

After the recalibration, over 2.5 and BTTS were no longer sums of the score grid behind the likeliest scores (`top`), the predicted score (`call`), `p_score`, expected goals and the What if grid. The displayed grid is now raked to them, so every displayed figure comes from one grid again.

**Method.** `rake_goal_markets` (`src/standing_prediction/match_forecasts.py`) finds the smallest change to the grid, in KL divergence, that keeps its home/draw/away masses and moves its over 2.5 and BTTS masses to the recalibrated values. The scores fall into 12 cells: outcome × over 2.5 × both teams score (three of them, such as a home win with under 2.5 and both scoring, are empty). Iterative proportional fitting rescales the cells, fitting the outcomes last so 1X2 always holds exactly; every score in a cell is scaled by the same factor. It stops once both markets match to 1e-12, usually within 10–40 sweeps. Nothing new is fitted: the raking only uses the artifact above. `site/assets/matchup-engine.js` `rake` mirrors it step for step.

**Evaluation.** Fixed before scoring: ship only if exact-score log loss on the same 2017/18–2025/26 replays is no worse than the raw grid's. Each test season is raked with the map fitted on earlier seasons only, as in the expanding window above. All 16,111 test scores lie inside the 0–10 grid.

| 16,111 test matches | Raw log loss | Raked log loss | Change (SE) | Seasons better |
| --- | --- | --- | --- | --- |
| Exact score | 2.9045 | 2.9026 | −0.0019 (0.0006) | 8 of 9 |
| 1X2 | 0.9813 | 0.9813 | 0 | — |
| Over 2.5 | 0.6773 | 0.6761 | −0.0012 (0.0004) | 8 of 9 |
| BTTS | 0.6869 | 0.6848 | −0.0020 (0.0005) | 8 of 9 |

1X2 is unchanged by construction, and over 2.5 and BTTS reproduce the recalibration table above. With the shipped full-history map, which is in sample for these seasons, exact score improves by 0.0023 (SE 0.0007). On 452 finished 2026/27 domestic matches in the cached replay inputs, scored with the full-history map, exact score improves by 0.0056 (SE 0.0028).

| Score | Observed | Raw | Raked |
| --- | --- | --- | --- |
| 0–0 | 0.066 | 0.074 | 0.071 |
| 1–0 | 0.092 | 0.089 | 0.085 |
| 0–1 | 0.072 | 0.074 | 0.070 |
| 1–1 | 0.120 | 0.113 | 0.113 |
| 2–1 | 0.088 | 0.079 | 0.083 |
| 2–2 | 0.055 | 0.046 | 0.049 |

Mean forecast share of each score on the test matches: raking moves mass from goalless and one-nil games to scores where both teams score. 1–0 was already slightly low and falls further.

**Expected goals rise slightly.** Over all 19,763 replayed matches, the raw grid's expected goals (2.776 a match) match the observed 2.782; the raked grid's are 2.814. Raking fixes the share of 0-goal and 3–4-goal games, but scaling the whole over-2.5 cell also lifts 7+ goals, which the raw grid already overstated (0.029 against 0.024 observed). On the test seasons the expanding-window grid gives 2.846 against 2.789 observed (raw 2.802).

**The predicted score.** `call` (`pick_score`) changes on 13% of the test matches; its exact-hit rate moves from 11.41% to 11.43%, and the overall likeliest score's from 12.69% to 12.94%.

## Where the raked grid is used

- `describe_match` reads `top`, `call`, `p_score`, expected goals, `btts` and `o25` from the raked grid, for domestic and Champions League match forecasts, and so for the site's match panels and Ask, which reads the site JSON. `goal_calibration=None` keeps the raw grid; `scoreline_distribution` itself is unchanged.
- What if: the likeliest scores, score grid, expected goals, goal markets, clean sheets and the single-game Play it read the raked grid. Python reference cases gain `raked_1_1`, `exp_goals` and `clean_sheets`, which `check_site.py` compares with the browser engine to 1e-9; `score_1_1` still checks the raw grid.
- The backtest page's replayed forecasts (`scripts/build_backtest_data.py`) take the raked expected goals when they are next rebuilt.
- The site's reconstructed "Exact" scorecard counts (`call` equal to the score, `scorecard.py`) can shift, because `call` comes from the raked grid. Published receipts in `site/data/history` are immutable and keep the grid they were published with.
- The numerical baselines: only expected goals moved (`btts` and `over_2_5` by less than 1e-12).

## What does not change

1X2 does not change. The season simulations still draw scores from the unraked grid: domestic `simulate_season_scores` and the Champions League tournament. So do the What if tie maths (aggregate goal difference, extra time and penalties) and its Play it for ties and finals. Drawing the simulations from the raked grid was tested and not adopted. Since 10 December 2026 the unraked grid itself has the [new goal shape](goal-shape.md). The miss report (removed; commit `4d9444c`) used the raw grid.

## Refit on the new goal grid (10 December 2026)

The map was fitted on the Poisson grid, so applying it to the [new goal shape](goal-shape.md) would correct the totals twice. Over 2.5 without a map beat today's mapped value on the new grid, but BTTS did not (+0.0002, SE 0.0003), so by the rule fixed for the goal-shape study the map was refitted on the new grid and raking stays. `football-calibrate-goals` refitted it on the same 19,763 replays, now built with the new shape: version `goals-b260399db266`.

| Market | Intercept `a` | Slope `b` |
| --- | --- | --- |
| Over 2.5 | +0.041 | 0.933 |
| BTTS | +0.064 | 0.857 |

The new grid is already close to calibrated (raw logistic slopes 0.93 and 0.84, against 0.76 and 0.66 for the Poisson grid), so the map moves little. On the expanding window it changes over 2.5 log loss by +0.0004 (SE 0.0003) and BTTS by −0.0002 (SE 0.0002), short of the 0.0005 and 2 SE that adopted the original map. Raking the new grid to it leaves exact-score log loss unchanged (−0.00005, SE 0.0004). Retiring it was evaluated on 10 December 2026: keeping both halves, keeping only BTTS and retiring both were within noise of each other on the expanding window, BTTS only was the worst on exact score, and on 452 finished 2026/27 matches the shipped map helped (exact score −0.0030, SE 0.0015), so both halves stay.

Each map records the grid it was fitted on (`goal_shape_version`, absent for Poisson), and the defaults refuse a map whose grid does not match. `goal_map` returns the map for a model's grid: domestic forecasts use `goals-b260399db266`, and the Champions League, its What if engine and its reference cases use `goals-d0975ac064e9`.

## Reproduce

From a real checkout (the Understat archive resolves relative to the package), with the replay inputs cached:

```bash
PYTHONDONTWRITEBYTECODE=1 football-calibrate-goals --cache-dir .cache --jobs 4
```

It writes the replayed raw forecasts to `out/goal-markets/replays.csv` (hashed in the artifact) and the artifact itself. Use `--no-offline` to download missing inputs.

The raked-grid evaluation is now the `published_vs_raw` comparison in `football-fit-goal-shape` (see [Reproduce](goal-shape.md#reproduce)): its raw and published arms are the Poisson grid before and after raking, each test season raked with the map fitted on earlier seasons only. That reproduces the exact score, 1X2, over 2.5 and BTTS rows of the raked-grid table above. The score shares, the predicted-score hit rates and the shipped-map figure came from `football-evaluate-goal-grid`, retired after the new goal shape; run it at commit `267789b` to reproduce them on the Poisson grid.

## Limits

- The 2015/16–2025/26 seasons also chose the xG weight and scale, which shape the raw grid, so the expanding window is not a fully independent holdout.
- The map is fitted on the five domestic leagues; the Champions League and What if reuse it untested.
- Raking is a minimal correction, not a new goal distribution: it lifts expected goals by about 0.04 a match and the 7+ goal tail with them. A goal model with a different shape ([R4](research-backlog-2026-10-24.md#r4-goal-distribution-beyond-poisson)) remains open.
- The low draw rate (24.4% forecast against 26.1% observed in 2023/24–2025/26) is a 1X2 question and is not addressed here.
