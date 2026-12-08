# Goal-market calibration (8 December 2026)

Over 2.5 goals and both teams to score (BTTS) now pass through a saved logistic recalibration. This follows the cheap check in [R4](research-backlog-2026-10-24.md#r4-goal-distribution-beyond-poisson): the published over 2.5 beat the league rate but trailed the market and was overconfident, and BTTS ran about two points low.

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

## What changes

- `describe_match` returns the recalibrated `btts` and `over_2_5`. Domestic match forecasts, the Champions League (which shares `describe_match`) and the site's `btts`/`o25` all take them.
- The What if engine applies the same map from `matchups.json`'s `goal_calibration`. Python reference cases now carry `over_2_5` and `btts`, and `scripts/check_site.py` compares the browser engine with them.
- The numerical baselines record the artifact's hash and coefficients; only `btts` and `over_2_5` moved.

Published receipts in `site/data/history` are immutable and keep their raw values. Finished fixtures without a receipt are reconstructed on every build and so take the new values.

## What does not change

The score grid, likeliest scores (`top`, `call`), `p_score`, expected goals, 1X2 and the season simulations keep the raw goal model. Over 2.5 and BTTS are therefore no longer the sums of the displayed score grid, and the What if clean-sheet figures stay raw. Making the grid itself consistent is the next step.

## Reproduce

From a real checkout (the Understat archive resolves relative to the package), with the replay inputs cached:

```bash
PYTHONDONTWRITEBYTECODE=1 football-calibrate-goals --cache-dir .cache --jobs 4
```

It writes the replayed raw forecasts to `out/goal-markets/replays.csv` (hashed in the artifact) and the artifact itself. Use `--no-offline` to download missing inputs.

## Limits

- The 2015/16–2025/26 seasons also chose the xG weight and scale, which shape the raw grid, so the expanding window is not a fully independent holdout.
- The map is fitted on the five domestic leagues; the Champions League and What if reuse it untested.
- The low draw rate (24.4% forecast against 26.1% observed in 2023/24–2025/26) is a 1X2 question and is not addressed here.
