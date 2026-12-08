# Raked draws in the season simulations (8 December 2026)

Tested and not adopted. Since the [consistent score grid](goal-market-calibration.md#a-consistent-score-grid-8-december-2026), the displayed match grid is raked to the recalibrated over 2.5 and both-teams-score markets, while the season simulations still draw scores from the raw grid. This study asked whether the simulations should draw from the raked grid too. On every measure set in advance the answer is no: domestic standings do not change measurably, and a two-leg knockout proxy gets slightly worse.

## Why the effect is small

Raking keeps each match's home/draw/away chances exactly, so it can only move goals, not points. In the domestic test the draws were coupled: scorelines were ordered by outcome and drawn with the same seed, so every simulation gave both arms the same results and the same points. Only tiebreakers that use goals differ (goal difference, goals scored and head-to-head goals). In the Champions League, goals matter more: the league phase ranks on goal difference, and knockouts are decided on aggregate goals.

## Fixed before scoring

- Adopt only if the main metric improves by more than 2 standard errors (SE). The main metric is position ranked probability score (RPS) for domestic standings and aggregate log loss for knockouts.
- A neutral result means no change.
- The draw rate and the goal distribution itself ([R4](research-backlog-2026-10-24.md#r4-goal-distribution-beyond-poisson)) are out of scope.

## Today's forecasts (stage 0)

The live forecasts, as of 8 December 2026, were rerun with 10,000 simulations and seed 7. Each one drew from the raw grid and then from the raked grid with the shipped map.

| League | Simulations with any place change | Largest change: title / top 4 / bottom 3 (points) | Largest jump from reordering the draws alone |
| --- | --- | --- | --- |
| Premier League | 31% | 0.06 / 0.10 / 0.09 | 0.73 |
| La Liga | 7% | 0 / 0.06 / 0.06 | 0.68 |
| Bundesliga | 25% | 0.03 / 0.10 / 0.14 | 0.44 |
| Serie A | 9% | 0.03 / 0.04 / 0.04 | 1.28 |
| Ligue 1 | 33% | 0.01 / 0.13 / 0.05 | 1.40 |

- **Points:** the same in both arms everywhere.
- **Expected positions:** moved by at most 0.006 places.
- **Last column:** shipping the change would also reorder the random draws. That one-off reordering alone moves published chances by up to 1.4 points, about ten times the raking effect.
- **Champions League:** raking moved stage chances by 0.11–0.33 points on average. Rerunning the raw grid with seed 8 moved them by 0.11–0.42. Its tournament draws are not coupled, so 10,000 simulations cannot separate the two.

## Domestic standings backtest (stage 1)

**Setup:**
- 2017/18–2025/26, all five leagues.
- Snapshots after rounds 5, 10, 20 and 30: 179 snapshots in 45 league-seasons.
- Each snapshot used the published no-odds blend refitted at its date, with coupled raw and raked draws (10,000 simulations, seed 7).
- Each season was raked with the goal-market map fitted on earlier seasons only, from the raked-grid replays.
- Standard errors are across league-seasons.

| 179 snapshots | Raw | Raked | Change (SE) | League-seasons better |
| --- | --- | --- | --- | --- |
| Position RPS | 0.067987 | 0.067984 | −0.000003 (0.000002) | 29 of 45 |
| Title Brier | 0.015117 | 0.015119 | +0.000002 (0.000003) | 21 of 45 |
| Top-4 Brier | 0.052113 | 0.052104 | −0.000010 (0.000005) | 27 of 45 |
| Bottom-3 Brier | 0.066450 | 0.066453 | +0.000003 (0.000007) | 22 of 45 |
| Expected-position error | 1.80794 | 1.80800 | +0.00006 (0.00004) | 21 of 45 |
| Final goal-difference error | 7.405 | 7.369 | −0.037 (0.007) | 32 of 45 |
| Final goals-for error | 5.099 | 5.070 | −0.029 (0.018) | 29 of 45 |
| Final goals-for bias | +0.08 | +0.53 | +0.45 (0.06) | — |

**Main metric:** position RPS improves by 1.9 SE, below the bar. Its size, 0.000003, is 0.005% of the score.

**Other metrics:**
- Title and relegation Brier scores move in the other direction.
- Across snapshots, the largest change in any club's chance was 0.28 points for the title and 0.25 for the top 4 or bottom 3.
- The effect shrinks as the season goes on. Simulations with any place change fall from 25% after round 5 to 9% after round 30.

**Final goals:**
- Raked draws forecast final goal difference slightly better.
- They also add about half a goal per club per season to goals scored, the same rise in expected goals seen in the match grid.

## Two-leg aggregate proxy (stage 2a)

This is a stand-in for knockout ties. It pairs each club's home and away league games against the same opponent, 8,005 pairs, and scores the three-way aggregate:
- first club ahead
- level (which would go to extra time)
- second club ahead

Both legs come from the same replayed grids and the same expanding-window maps.

| 8,005 pairs | Raw | Raked | Change (SE) | Seasons better |
| --- | --- | --- | --- | --- |
| Aggregate log loss | 0.87059 | 0.87072 | +0.00013 (0.00004) | 3 of 9 |
| Share level on aggregate | 14.77% | 14.75% | — | observed 15.75% |

Raked draws are about 3 SE worse. Over the two legs, raking spreads goal differences slightly and moves the share of level aggregates away from the observed rate. Knockouts fail the bar, so `MatchupCache`, `tie_probability` and the What if tie maths keep the raw grid.

## Past Champions League seasons (stage 2b)

The 2024/25 and 2025/26 tournaments were replayed at `evaluate.py`'s origins: matchdays 2, 4, 6 and 8, and before each knockout stage, 18 snapshots in all. Each snapshot fitted the strengths once (default `fit_strengths` settings, no market prices), then ran the tournament (10,000 simulations) in three arms:
- raw, seed 7
- raked, seed 7
- raw, seed 8, as the noise reference

Scores are against the final standings and the stages each club reached. These draws are not coupled, so a different seed moves them as much as raking does.

| 18 snapshots | Raw | Raked minus raw | Other seed minus raw | Mean size of change: raked / other seed |
| --- | --- | --- | --- | --- |
| League-phase position RPS | 0.02798 | +0.00001 | −0.00002 | 0.00005 / 0.00007 |
| Reach play-offs Brier | 0.06730 | −0.00011 | −0.00008 | 0.00021 / 0.00018 |
| Reach last 16 Brier | 0.07629 | +0.00005 | −0.00002 | 0.00021 / 0.00041 |
| Reach quarter-finals Brier | 0.06570 | +0.00008 | +0.00022 | 0.00032 / 0.00042 |
| Reach semi-finals Brier | 0.04747 | −0.00004 | −0.00016 | 0.00027 / 0.00046 |
| Reach final Brier | 0.03455 | +0.00005 | +0.00001 | 0.00023 / 0.00024 |
| Winner Brier | 0.02507 | +0.00002 | +0.00005 | 0.00016 / 0.00019 |

Every raked change is within the noise of a second seed, and the changes do not point one way. Two seasons describe the effect but cannot test it. They are consistent with the proxy: no gain worth the change.

## Decision

Keep the raw grid in every simulation:
- domestic `simulate_season_scores`
- the Champions League tournament
- What if ties

The displayed match grid stays raked, so the two still differ by design. The match panel's over 2.5, BTTS and likeliest scores come from the raked grid, and the standings and tournament chances come from the raw goal model.

## Reproduce

The research scripts are kept on the `codex/season-sim-raked-grid` branch, not on main. That branch also contains `packages/forecast-calibration/src/forecast_calibration/season_grid.py` and `season_grid_live.py`.

- **Stages 1 and 2a:** `season_grid.py` needs the raked-grid replays in `out/goal-grid/` (`football-evaluate-goal-grid`) and cached replay inputs.
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -m forecast_calibration.season_grid --cache-dir .cache --jobs 4
  ```
- **Stages 0 and 2b:** `season_grid_live.py` needs `FOOTBALL_DATA_API_KEY` and the network.
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -m forecast_calibration.season_grid_live --env .env
  ```
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python -m forecast_calibration.season_grid_live --env .env --cl-history 2024 2025
  ```

## Limits

- The 2017/18–2025/26 seasons also chose the model's weights and the goal-market map's form, so the backtest is not a fully independent holdout.
- The two-leg proxy uses league games, not real knockout ties. Real ties are between closer opponents, and teams play to the first-leg result.
- Two Champions League seasons describe the effect; they cannot test it.
- A goal model with a different shape could change totals and draws together. It remains open as R4.
