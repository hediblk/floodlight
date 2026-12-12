# Goal-market calibration (8–10 December 2026)

Displayed `o25` and `btts` probabilities pass through a saved logistic recalibration `p' = 1 / (1 + exp(-(a + b · logit p)))`, and the displayed score grid is raked by minimum-KL iterative proportional fitting (`rake_goal_markets` in `src/standing_prediction/match_forecasts.py`, mirrored by `rake` in `site/assets/matchup-engine.js`) over the 12 `outcome × O2.5 × BTTS` cells so `top`, `call`, `p_score`, `exp`, `o25` and `btts` all come from one grid while keeping 1X2 exact. Season simulations and knockout tie math keep the unraked grid.

## Saved artifacts

Each artifact pins its `goal_shape_version`; `defaults.goal_map()` matches the model's grid automatically.

| Artifact | Grid | Version | O2.5 (`a`, `b`) | BTTS (`a`, `b`) |
| --- | --- | --- | --- | --- |
| [`goal_market_calibration.json`](../src/standing_prediction/goal_market_calibration.json) | Domestic shaped (`shape-74e119903fc0`) | `goals-b260399db266` | `+0.041`, `0.933` | `+0.064`, `0.857` |
| [`goal_market_calibration_poisson.json`](../src/standing_prediction/goal_market_calibration_poisson.json) | Champions League Poisson | `goals-d0975ac064e9` | `+0.062`, `0.761` | `+0.103`, `0.679` |

## Expanding-window evaluation (2017/18–2025/26, 16,111 matches)

On the original Poisson grid (replayed across E0, SP1, D1, I1, F1, 19,763 matches total):
- Over 2.5 log loss: `0.6773 → 0.6761` (`−0.0012`, SE `0.0004`, 8/9 seasons; closes ~19% of gap to market `0.6710`).
- BTTS log loss: `0.6869 → 0.6848` (`−0.0020`, SE `0.0005`, 8/9 seasons).
- Raked exact-score log loss: `2.9045 → 2.9026` (`−0.0019`, SE `0.0006`, 8/9 seasons; 1X2 unchanged; 2026/27 sample `−0.0056`, SE `0.0028`).

After introducing the [goal-model shape](goal-shape.md) on 10 December 2026, the refitted domestic map moves little on the expanding window (`O2.5 +0.0004`, `BTTS −0.0002`, exact score `−0.00005`, all within noise) and helped on 452 finished 2026/27 matches (`−0.0030`, SE `0.0015`), so both halves stay for now.

## Reproduce and limits

```bash
PYTHONDONTWRITEBYTECODE=1 football-calibrate-goals --cache-dir .cache --jobs 4
```

Implemented in `src/forecast_calibration/replay.py`. Published receipts in `site/data/history` remain immutable; reconstructed fixtures use the current map and grid. Limits: 2015/16–2025/26 overlaps global weight calibration; domestic maps are reused on What if and Champions League without separate European fitting.
