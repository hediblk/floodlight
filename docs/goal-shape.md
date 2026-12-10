# Goal-model shape (10 December 2026)

The goal model's own score grid now has the right spread. Two parameters change how fitted strengths become a score grid: an **openness shrink** on the goal rates and **binomial goal counts** in place of Poisson. The domestic models use them everywhere: match forecasts, season simulations, club ratings and the league What if engines. The Champions League [keeps the Poisson grid](#champions-league-kept-on-the-poisson-grid-10-december-2026), because the shape scored worse there. This is [R4](research-backlog-2026-10-24.md#r4-goal-distribution-beyond-poisson) done at the source, after the display-only [goal-market map and raking](goal-market-calibration.md).

## Why

Over 19,763 replayed domestic matches (2015/16–2025/26), the Poisson grid had the right mean (2.776 goals a match against 2.782 observed) but both tails too heavy: 7.6% goalless against 6.7%, and 2.9% with 7+ goals against 2.4%. There were two causes:

1. **Predicted totals spread too much across matches.** Regressing observed total goals on predicted totals gave a slope of 0.74. Games predicted at 2.15 goals produced 2.35, and games predicted at 3.53 produced 3.35. This is the same overconfidence the over 2.5 map corrected (slope 0.76).
2. **Within a match, goals vary less than Poisson.** Residual variance over model variance was 0.95, and 0.90 in the highest-scoring fifth of games.

## The model

- **Openness shrink.** A match's openness is half the summed attack and defence of both clubs: its log goal level relative to an average pairing. Both log rates drop by (1 − s) × openness. The gap between the two sides is unchanged, and so is the average level. A club's league offset adds to its attack and subtracts from its defence, so offsets cancel out of openness. `DixonColesModel.expected_goals` applies it, and `club_ratings` does the same for points shares and goals per game.
- **Binomial goals.** Each side's goals are binomial with n trials and the rate as its mean, so the variance is rate × (1 − rate / n). That is closest to Poisson in low-scoring games and furthest in high-scoring ones, as observed. The Dixon–Coles correction uses each side's P(1)/P(0) in place of its rate. For Poisson that is the rate itself, and for any count distribution it keeps both margins. ρ is still the one fitted with the strengths. `score_matrix_from_rates` builds the grid.
- **Unchanged.** Strengths and ρ are still fitted by Poisson likelihood, which gets the means right whatever the dispersion. The Champions League market terms also still match archived 1X2 prices on the Poisson grid; see Limits. Extra time keeps Poisson goals at a third of the (shrunk) rates: binomial needs whole trials, and at extra-time rates of about 0.4 its variance would be within 3% of Poisson.

[`goal_shape.json`](../src/standing_prediction/goal_shape.json), version `shape-74e119903fc0`, holds s = 0.649 and n = 35. Without the file, the model is the earlier Poisson model exactly. Forecasts load it and never refit it. The goal-market map records the shape version it was fitted on, and the defaults refuse to load a map fitted on another shape. Forecast metadata records `goal_shape_version` beside `weight_calibration_version`. `calibrated_weights.json` is unchanged.

## Fixed before scoring

- Data: the calibration replays of E0, SP1, D1, I1 and F1, 2015/16–2025/26, with no bookmaker odds. Each match is forecast from the preceding Tuesday or Friday 00:00 UTC with the saved weights, xG weight and xG scale.
- Expanding window: each test season, 2017/18–2025/26, uses parameters fitted on earlier seasons only, by exact-score likelihood of the published grid (the goal model's grid rescaled to the blended 1X2). The blend responds: the Dixon–Coles 1X2 is pooled with Elo at the saved no-odds weights.
- Bar: exact-score log loss beats today's published grid (Poisson, map and raking) by more than 2 standard errors across league-seasons. 1X2 log loss is no more than 1 SE worse. The two-leg aggregate proxy is no worse than today's knockout grid.
- If over 2.5 and BTTS without the map are at least as good as today's mapped values, retire the map and raking. Otherwise refit the map on the new grid and keep the raking.
- 2026/27 is description only.

## Screening

Exact-score log loss change against today's published grid on the 16,111 test matches, expanding window (SE across 45 league-seasons). Every candidate also refitted a global shift of ρ.

| Candidate | Change (SE) | Seasons better |
| --- | --- | --- |
| Poisson, ρ shift only | +0.0020 (0.0006) | 1 of 9 |
| Openness shrink only | −0.0013 (0.0005) | 8 of 9 |
| Binomial only, n = 30 | +0.0009 (0.0007) | 2 of 9 |
| COM-Poisson only (ν constant, or log-linear in the rate) | +0.0010 (0.0006) | 2 of 9 |
| Shrink and COM-Poisson | −0.0025 (0.0006) | 9 of 9 |
| Shrink and binomial, n chosen on training seasons | −0.0024 (0.0005) | 9 of 9 |

Either shape alone loses to the published grid, which already corrects totals through the map. Together they beat it. COM-Poisson matched binomial, and a log-linear ν fitted a slope of about 0. Binomial was kept because it has a closed form, which the What if engine mirrors directly, without root-finding. Fixing the ρ shift at 0 was no worse than fitting it (−0.00005, SE 0.00004), so the shipped model keeps the fitted ρ. Modelling the correlation between the two sides' goals was skipped: the residual covariance was 0.009.

## Result

`football-fit-goal-shape` refits s and n each test season (n from 20, 25, 30, 35, 40, 50 and 60). The shrink stayed between 0.65 and 0.74 and n fell from 60 to 35–40 as the training window grew.

| 16,111 test matches | Published today | New grid | Change (SE) | Seasons better |
| --- | --- | --- | --- | --- |
| Exact score | 2.9026 | 2.9001 | −0.0025 (0.0005) | 9 of 9 |
| 1X2 | 0.9813 | 0.9812 | −0.0001 (0.0001) | 5 of 9 |
| Over 2.5, no map | 0.6761 | 0.6759 | −0.0002 (0.0003) | 7 of 9 |
| BTTS, no map | 0.6848 | 0.6850 | +0.0002 (0.0003) | 4 of 9 |
| Total-goals RPS | 0.04498 | 0.04491 | −0.00008 (0.00002) | 7 of 9 |

All three bars pass. BTTS without the map is slightly worse than today's mapped value, so the map was [refitted on the new grid](goal-market-calibration.md#refit-on-the-new-goal-grid-10-december-2026) and raking stays. With the refitted map, also fitted on earlier seasons only, exact score is −0.0026 (SE 0.0005), over 2.5 +0.0001 (SE 0.0003) and BTTS −0.0002 (SE 0.0002).

"Published today" above refits the Poisson map on earlier seasons for each test season. The live site used one map fitted on all of 2015/16–2025/26, which flatters it on these matches. Against that frozen map, the expanding-window new grid with its refitted map still clears the bar: exact score −0.0022 (SE 0.0005, 9 of 9 seasons), 1X2 −0.0001 (SE 0.0001), over 2.5 +0.0003 (SE 0.0004), BTTS −0.0001 (SE 0.0002). Without a map, over 2.5 is +0.0001 and BTTS +0.0003 against the frozen map, so the map rule gives the same answer. The shipped shape and map, both fitted on all seasons, score exact −0.0028 (SE 0.0005) against it.

| Test matches | Observed | Poisson | Published today | New grid | New grid, mapped |
| --- | --- | --- | --- | --- | --- |
| Goals per match | 2.789 | 2.802 | 2.846 | 2.785 | 2.832 |
| Goalless | 6.6% | 7.4% | 7.1% | 7.0% | 6.8% |
| 7+ goals | 2.5% | 3.0% | 3.1% | 2.5% | 2.6% |
| Home side scoreless | 22.8% | 24.3% | 23.4% | 23.7% | 23.0% |
| Draws | 25.2% | 24.4% | 24.4% | 24.5% | 24.5% |
| Slope of observed on predicted totals | 1 | 0.73 | 0.83 | 0.91 | 0.92 |

**Knockouts.** The two-leg proxy pairs each club's home and away league games against the same opponent (8,005 pairs) and scores the three-way aggregate. Knockouts draw from the unraked grid.

| 8,005 pairs | Poisson | Published (raked) | New grid |
| --- | --- | --- | --- |
| Aggregate log loss | 0.87059 | 0.87072 | 0.87029 |
| Change against Poisson (SE) | — | +0.00013 (0.00004) | −0.00030 (0.00018) |
| Share level on aggregate (observed 15.75%) | 14.77% | 14.75% | 14.85% |

The new grid is better, by 1.7 SE.

**2026/27 (description only).** On the 452 finished domestic matches in the cached replay inputs (to 31 October), scored with the shipped shape and map, the new grid is worse: exact score +0.0064 (SE 0.0046), 1X2 +0.0001 (SE 0.0005), over 2.5 +0.0010 (SE 0.0029) and BTTS +0.0007 (SE 0.0008). The season is unusually open: 3.07 goals a match against 2.84 forecast, and 6.0% of games with 7+ goals against 2.6%; football-data.co.uk has the same scores. The slope of observed on predicted totals is 1.17 there: this season's totals have spread more than the model allows, the opposite of the history it was fitted on.

## Champions League: kept on the Poisson grid (10 December 2026)

The shape was fitted on the five domestic leagues. On Champions League matches it scored worse, so from 10 December 2026 the joint European model keeps the Poisson grid with no shrink, and its displayed grid is raked to the frozen map fitted on that grid (`goals-d0975ac064e9`). Domestic forecasts keep the shape.

**Data.** The Champions League replay of 2024/25 and 2025/26 (`football-ucl --evaluate`): 306 matches after 16 of its 18 origins, with no bookmaker prices. Strengths come from the Poisson likelihood, so both grids use the same fits and only the grid differs. The Poisson arm reproduces the committed joint log loss (0.90862). Standard errors are clustered by origin.

| 306 matches | Poisson | Shaped | Change (SE) | Origins better |
| --- | --- | --- | --- | --- |
| Exact score | 3.2183 | 3.2430 | +0.0247 (0.0068) | 2 of 16 |
| Exact score, each grid with its own map | 3.2177 | 3.2407 | +0.0230 (0.0071) | 4 of 16 |
| 1X2 | 0.9086 | 0.9113 | +0.0026 (0.0011) | 4 of 16 |
| Over 2.5, no map | 0.6260 | 0.6368 | +0.0108 (0.0046) | 5 of 16 |
| Over 2.5, own map | 0.6298 | 0.6361 | +0.0063 (0.0031) | 4 of 16 |
| BTTS, no map | 0.6785 | 0.6814 | +0.0029 (0.0023) | 6 of 16 |
| BTTS, own map | 0.6785 | 0.6811 | +0.0026 (0.0013) | 5 of 16 |
| Total-goals RPS, no map | 0.05371 | 0.05453 | +0.00082 (0.00032) | 5 of 16 |

| 306 matches | Observed | Poisson | Shaped |
| --- | --- | --- | --- |
| Goals per match | 3.35 | 3.20 | 3.05 |
| Goalless | 4.9% | 5.2% | 5.4% |
| 7+ goals | 6.9% | 5.3% | 3.8% |
| Draws | 15.4% | 21.5% | 22.1% |
| Slope of observed on predicted totals | 1 | 0.78 | 0.85 |

**Why it fails there.** Within a domestic league, openness averages about zero, so the shrink keeps a league's goal level. Champions League pairings are more open than an average domestic pairing, because strong attacks meet weak defences across leagues. Shrinking their openness toward zero cut the forecast level by about 0.15 goals a match and the 7+ goal share by about a third, while these matches scored more than either grid expected. The tighter spread (slope 0.85 against 0.78) did not make up for the lower level.

**Elsewhere.** On 260 Europa League and Conference League matches between clubs with domestic history, scored after the same origins, the shape helped: exact score −0.0112 (SE 0.0041, 11 of 15 origins), 1X2 +0.0009 (SE 0.0009), and goals per match 2.81 against 2.80 observed (Poisson 2.89). Those matches are not published. On 90 league-phase matches of 2026/27 (description only, each matchday forecast after the previous one, no prices) the Champions League pointed the same way as the replay: exact score +0.012 (SE 0.015), 1X2 +0.0025 (SE 0.0025), and 3.67 goals a match observed against 3.50 (Poisson) and 3.31 (shaped).

**What uses which grid.** The Champions League tournament, its match forecasts, ties and extra time, the cross-league club ratings and power ranking (`cl_club_ratings.csv`, from the joint model) and the What if `europe` engine use the Poisson grid. Domestic forecasts, simulations, domestic club ratings and the league What if engines use the shape. The grid is part of each fitted model (`DixonColesModel.shrink` and `trials`), and `goal_map` in `defaults.py` returns the map fitted on a model's grid, so a map is never applied to another grid. The Champions League fit still matches archived 1X2 prices on the Poisson grid, which is now also the grid it publishes from.

**Later study.** Re-centring openness on each competition's own average pairing, instead of on a domestic one, would address the cause directly. It is a new model change and needs its own evaluation.

## What changes

- Every domestic probability moves a little. In the frozen regression cases, 1X2 chances moved by at most 0.013, expected goals by 0.21 and domestic finishing positions by 1.0 point, including the reordering of simulation draws. Champions League stage chances moved by up to 1.3 points until the Champions League went back to the Poisson grid; its frozen regression case now matches the one before the shape to within 1e-15.
- Domestic title and relegation chances barely move: the season simulations draw points from the blended 1X2, and only the Dixon–Coles share of the blend responds.
- Domestic club ratings (points share against an average club) and their goals per game take the shrink. The cross-league ratings from the joint model do not.
- Each What if engine block in `matchups.json` carries the `goal_shape` and `goal_calibration` its reference cases were made with. A retained block from an older file has no `goal_shape`, so it stays Poisson, and the exporter gives it the file-level map it shipped with, so it still matches its reference cases.
- Published receipts and history keep the values they were published with. Finished fixtures without a receipt are reconstructed with the new model on every build.

## Reproduce

From a real checkout (the Understat archive resolves relative to the package), with the replay inputs cached:

```bash
PYTHONDONTWRITEBYTECODE=1 football-fit-goal-shape --cache-dir .cache --jobs 4
PYTHONDONTWRITEBYTECODE=1 football-calibrate-goals --cache-dir .cache --jobs 4
```

The first writes the replays to `out/goal-shape/replays.csv` (hashed in the artifact) and `goal_shape.json` with its evaluation; `--reuse` refits the saved replays and `--out` writes the artifact elsewhere. The replays hold unshrunk Poisson rates, so they do not depend on the shape in use. The evaluation also scores the published grid against the raw Poisson grid (`published_vs_raw`), which was the [raked-grid evaluation](goal-market-calibration.md#a-consistent-score-grid-8-december-2026). The second then refits the goal-market map on the new grid.

## Limits

- The 2015/16–2025/26 seasons also chose the xG weight and scale, and the shape itself (shrink plus binomial, and the trials grid) was picked by screening on the same 2017/18–2025/26 test matches, so the expanding window is not a fully independent holdout. The margin, over 4 SE, is large next to a choice among six candidates.
- The shape is fitted on the five domestic leagues. The league What if engines reuse it untested, apart from the domestic two-leg proxy. It scored worse on the Champions League, which keeps the Poisson grid; the Champions League replay seasons are retrospective and overlap the domestic seasons that set the global weights.
- The Dixon–Coles factors are clipped at zero. At extreme rates with a strongly negative ρ a clipped cell shifts a margin by up to about 0.00005; the margins are exact otherwise.
- 2026/27 so far points the other way. Recheck when the season is complete.
- The refitted map barely moves the new grid (over 2.5 +0.0004, BTTS −0.0002, both within noise), below the bar that adopted it. Retiring the map and raking is a candidate follow-up.
- The draw rate stays low (24.5% against 25.2%); that is a 1X2 question.
