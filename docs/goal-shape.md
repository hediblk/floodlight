# Goal-model shape (10 December 2026)

Domestic score grids apply two saved parameters from [`goal_shape.json`](../src/standing_prediction/goal_shape.json) (`shape-74e119903fc0`: `shrink = 0.649`, `trials = 35`) to fix the Poisson grid's heavy tails across match forecasts, season simulations, domestic club ratings and league What-if engines. The Champions League keeps the Poisson grid (`{shrink: 1, trials: null}`) with its frozen map [`goal_market_calibration_poisson.json`](../src/standing_prediction/goal_market_calibration_poisson.json) (`goals-d0975ac064e9`).

## Formulation

1. **Openness shrink (`DixonColesModel.expected_goals`):** Openness is half the summed attack and defence of both clubs; both log rates drop by `(1 - s) × openness`, preserving the side gap and league mean (league offsets cancel).
2. **Binomial goals (`score_matrix_from_rates`):** Each side's goals follow `Binomial(n, rate / n)` with variance `rate × (1 - rate / n)`. Dixon–Coles low-score factors use `P(1) / P(0)` so margins stay exact. Strengths, `rho` and extra time keep Poisson likelihood/rates.

## Domestic expanding-window evaluation (2017/18–2025/26, 16,111 matches)

| Metric | Published Poisson | New grid | Change (SE) | Seasons better |
| --- | ---: | ---: | ---: | --- |
| Exact score | 2.9026 | 2.9001 | −0.0025 (0.0005) | 9 of 9 |
| 1X2 | 0.9813 | 0.9812 | −0.0001 (0.0001) | 5 of 9 |
| Over 2.5 (no map) | 0.6761 | 0.6759 | −0.0002 (0.0003) | 7 of 9 |
| BTTS (no map) | 0.6848 | 0.6850 | +0.0002 (0.0003) | 4 of 9 |
| Total-goals RPS | 0.04498 | 0.04491 | −0.00008 (0.00002) | 7 of 9 |

On the 8,005 home/away two-leg proxy pairs, aggregate log loss improved `0.87059 → 0.87029` (`−0.00030`, SE `0.00018`). Because BTTS without the map stayed slightly behind the mapped value, the goal-market map was refitted on the new grid ([goal-market-calibration.md](goal-market-calibration.md)).

## Champions League kept on Poisson (306 replay matches, 2024/25–2025/26)

Shrinking openness toward a domestic average cut open cross-league pairings by ~0.15 goals/match and worsened every metric: exact score `+0.0247` (SE `0.0068`, 2/16 origins better), 1X2 `+0.0026` (SE `0.0011`), Over 2.5 `+0.0108`, BTTS `+0.0029`. Re-centring openness per competition is left for future study.

## Reproduce and limits

```bash
PYTHONDONTWRITEBYTECODE=1 football-fit-goal-shape --cache-dir .cache --jobs 4
PYTHONDONTWRITEBYTECODE=1 football-calibrate-goals --cache-dir .cache --jobs 4
```

Limits: 2015/16–2025/26 overlaps global weight calibration and screening (6 candidates); early 2026/27 (452 high-scoring matches) ran `+0.0064` (SE `0.0046`) and should be rechecked after season end; retiring the small residual goal-market map on the shaped grid remains a follow-up.
