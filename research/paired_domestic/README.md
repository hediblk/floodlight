# Does Elo help the domestic 1X2 forecast?

**Exploratory replay · frozen 31 December 2026.** On 204 paired fixtures, adding Elo increased average log loss by **0.002120** and Brier by **0.001587**. Lower is better. This small, selected sample supplies no basis for changing the model. Only five weeks contributed, and the current goal shape was saved after these matches.

| Same 204 outcomes | Log loss | Brier |
|---|---:|---:|
| Current no-odds blend | 0.976969 | 0.579639 |
| Its exact Dixon–Coles component | 0.974849 | 0.578051 |
| Blend minus component | **+0.002120** | **+0.001587** |
| Published receipts, descriptive only | 0.976395 | 0.579381 |

The published row uses the original four-decimal 1X2 triples as saved. They can include odds and used the model then in service. Compared with those receipts, today's standalone replay scored 0.000574 higher in log loss. This difference cannot isolate a change in model quality, goal shape or odds use.

## Coverage and paired differences

The last Git snapshot before the archive moved to R2 has 657 finished domestic fixtures in 2026/27. Of these, 360 had a published receipt. Model snapshots start on 5 November. Only **204 of 657 (31.1%)** satisfy the complete pairing rule. No later state was pulled.

| League | Finished | No receipt | No engine | Kickoff changed | Paired | Δ log loss | Δ Brier |
|---|---:|---:|---:|---:|---:|---:|---:|
| Premier League | 140 | 60 | 30 | 1 | 49 | +0.001855 | +0.001169 |
| La Liga | 152 | 78 | 31 | 0 | 43 | +0.004052 | +0.003648 |
| Bundesliga | 108 | 45 | 27 | 0 | 36 | +0.001502 | +0.000239 |
| Serie A | 140 | 60 | 40 | 0 | 40 | +0.000897 | +0.000667 |
| Ligue 1 | 117 | 54 | 27 | 0 | 36 | +0.002148 | +0.002068 |
| **All** | **657** | **297** | **155** | **1** | **204** | **+0.002120** | **+0.001587** |

Missing categories are exclusive. A reconstructed match-day forecast cannot stand in for a pre-kickoff receipt. PL fixture 560673 changed from 15:00 to 16:35 UTC on 5 December. Its original receipt survives, but the kickoff mismatch excludes it. All paired fixtures kicked off between 6 November and 9 December.

### What drives the average?

The bars show **total** signed log-loss differences within each week. Each block represents about 0.01 nats summed over matches. Positive values favour DC. The last four fixtures account for 26% of the total difference.

```text
Monday UTC    n       blend  │ DC              mean Δ
2026-11-02   48              │███████████████  +0.003225
2026-11-09    0              │                 —
2026-11-16   45              │█████            +0.001109
2026-11-23   48           ███│                 −0.000524
2026-11-30   59              │██████████████   +0.002374
2026-12-07    4              │███████████      +0.028212
```

The exploratory 95% percentile interval for mean Δ log loss is **[+0.000462, +0.004759]**. Each of 10,000 draws samples five populated Monday–Sunday UTC weeks with replacement, keeping all leagues and pairs in a week together. Divide the total difference by the number of matches in that draw. Seed 9173. This assumes independent weeks, ignores longer serial dependence and cannot correct for prior inspection or selection. Five uneven blocks, including a partial final week, are too few for a significance claim.

## What was frozen

- [Manifest](manifest.json) pins model revision `34b2538995363ddcf05e465322efb4653974fcd8`, settings hashes, archive index and outcomes at `649cf89eda8be2c7b66985f62c79e902e5d039b7` (10 December 2026, 19:31:40 UTC). Git object IDs bind input files to exact snapshots. The ledger records the pre-match revision for each pair. Commit times document archived versions, without proving provider publication times or website delivery.
- For every finished league fixture, join its final receipt by league and event ID to an engine with the exact generation time. Check season, ordered club IDs, kickoff, pre-match status, archived receipt and rounded Elo. Require the engine information cutoff (`as_of`) to equal the pre-match forecast origin. Require origin ≤ generation ≤ archive commit < kickoff. Reject contradictory rows. No future result or receipt probabilities enter either predictor.
- Reuse the same archived domestic attack, defence, home advantage, intercept, rho and Elo state. These strengths already include xG. No fitting or data refresh runs. The raw historical training inputs and all provider availability times cannot be independently reconstructed. Apply the frozen [goal shape](../../src/standing_prediction/goal_shape.json) once, with shrink 0.648966 and 35 trials. Sum the production DC grid through 10 goals per side for home/draw/away probabilities. Pass that exact triple and Elo to the production log pool with no quote. The normalized [weights](../../src/standing_prediction/calibrated_weights.json) are 0.844168 DC and 0.155832 Elo.
- Score one pair per event using negative natural log of the realized probability and summed three-class squared error against the one-hot result. Average over matches. The ledger includes every exclusion and each pair's raw vectors and signed differences. Published probabilities are compared separately and may sum to 1 ± 0.0001 due to rounding.

## What the older holdout tells us

The saved weights file's `chronological_holdout` trained on 2015/16–2023/24. On the 3,504 matches in 2024/25–2025/26, its standalone blend scored **0.984118** against legacy **0.992488** and its DC component **0.983930**. That blend used 0.826533 DC and 0.173467 Elo. The final weights reused both seasons. The 452-match early 2026/27 goal-shape sample had also been inspected. Neither provides a fresh test here.

The file's coverage entries list 760 fixtures each for England, Spain and Italy, and 612 each for Germany and France. All 3,504 have historical prices, with one unmatched German xG row. These are archived counts. The Git snapshot lacks the original per-match holdout predictions needed to verify paired Brier or uncertainty for those seasons. Aggregate fitted-with-odds loss 0.971004939 versus market 0.971004935 at odds weight 0.999999 is historical context only. Inferred Tuesday/Friday midnight origins cannot establish availability of afternoon quotes. This harness reads no prices and scores no market benchmark.

## Reproduce offline

Use a full checkout containing both pinned commits and Python 3.12 with the repository's locked dependencies already installed. Run from the repository root.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src
python research/paired_domestic/evaluate.py
python -m pytest -q -p no:cacheprovider research/paired_domestic
```

The CLI writes `out/paired_domestic/ledger.json` and `summary.json` and prints their SHA-256 digests. Tests include the frozen CLI, the production fixture path, an after-origin quote with a before-origin positive control, and rejection of a wrong fixture. No live provider access, site build or workflow is required.

## Registered next block

The manifest reserves the 12 UTC weeks from **4 January through 28 March 2027**, with one analysis after **1 April 2027, 00:00 UTC**. Include every actual kickoff in the five leagues, retaining missing outcomes and inputs in the denominator. Keep the scoring code, weights, goal shape, forecast rule, metrics and interval fixed. No interim selection, tuning, substitution or window extension.

Future execution requires separately authorized, timestamped pre-kickoff snapshots, receipts and a complete fixture/outcome inventory. Preserve the input hashes before analysis and verify upstream settings and absence of prior inspection. The Git reader covers the historical snapshot only. No collection or future run is scheduled. If the necessary evidence is missing, report the gaps and keep the result exploratory.
