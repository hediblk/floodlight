# What does Elo add to the domestic no-odds forecast?

This development experiment uses the native fixture IDs in the checked-in Understat archive. It runs without Git history, provider calls, an odds feed, published site data or the calibration feature cache. Only historical team strengths are estimated in memory. Saved weights, goal shape, live forecasts and workflows are untouched.

## Reproduce

Start at the repository root in Python 3.12 with `requirements-lock.txt` installed.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 PYTHONPATH=src
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m pytest -q -p no:cacheprovider research/origin_study
python research/origin_study/replay.py --jobs 3
python research/origin_study/analyze.py
```

The [protocol](protocol.json) pins the base commit, model code, calibration files and data. Each aggregate digest hashes sorted lines of the form `relative/path SHA256-of-bytes\n` for the Python and JSON files in `src/standing_prediction` or the 65 compressed archive files. Use the frozen checkout if current files have drifted. The replay writes only to ignored `out/origin_study/`:

- `development.jsonl` and `stress.jsonl` carry one H/D/A pair per Understat ID, common origin and result, component vectors, sample sizes and latest eligible timestamps. The input fingerprint hashes chronologically ordered signed little-endian int64 result IDs, a pipe byte and the eligible xG IDs. Equal kickoffs sort by ID.
- `run.json` records versions, code, protocol and ledger hashes. The analyzer checks these hashes for the replay, protocol and input ledgers and reconciles the entire denominator to source fixtures before scoring.
- `summary.json` gives coverage by league and season, both absolute scores, paired differences, classwise reliability and calibration bias, weekly contributions and block intervals. Each diagnostic alternative occupies the `blend` slot in its own comparison against the unchanged DC.

## Design

The comparator is the exact home/draw/away vector from the same xG-adjusted Dixon–Coles score matrix passed into the production log pool. With no prices, the saved weights renormalize to 84.4168% DC and 15.5832% Elo. No match is filtered by price, target xG or the chosen probabilities. A test checks parity against `fixture_forecasts` using identical inputs.

Use 2014/15 for initial history. For each league and provider kickoff date, use 00:00 UTC on the previous day. Include only that season and up to two prior seasons by filename. Results and xG have separate assumed clocks of kickoff plus 24 and 48 hours, strictly before origin. Stress delays xG to seven days. Unavailable xG is masked without dropping an eligible result. Settlement occurs after prediction, checking ID, league, season, ordered teams, kickoff, origin and complete one-to-one coverage. Ambiguous rows or failed estimates abort the run.

The static archive has neither historical release times nor revision histories. Provider dates can be suspect, especially around midnight. July 2020 matches retain their source seasons but the production Elo code applies its July regression. The separate partial 2026/27 native slice is an archive diagnostic only. It includes an ordered-team conflict at ID 31948 (PSG–Rennes vs Rennes–PSG in the football-data.org archive). Never combine it with the main result or substitute provider IDs. There is no price or cross-provider join in this experiment.

Log loss uses natural logs, Brier sums all three squared errors, and the primary contrast is the average of fixture-level blend minus DC scores. Lower is better. Calibration bins are left-closed tenths; ECE averages the three frequency-weighted absolute class errors. Bias is mean forecast minus observed frequency. Resample paired contributions in contiguous two-week circular blocks across all leagues, including empty weeks between first and last kickoff, then divide by the replicate fixture count. The 95% percentile ranges condition on these fixed predictions. Weeks begin Monday UTC. See 1- and 3-week sensitivities. Group breakdowns are descriptive.

## Interpretation and future test

The 19,763 games from 2015/16 through 2025/26 were already used to choose the weights and goal shape. Early 2026/27 was inspected too. This replay changes source, timing and weighting from the historical calibration. Its conditional uncertainty cannot undo selection, resolve retrospective corrections or identify the effect on published forecasts.

| Development sample | Pairs | Blend log loss | DC log loss | Δ log loss (95% block interval) | Δ Brier |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full seasons | 19,763 | 0.979478 | 0.979976 | −0.000499 [−0.000953, −0.000047] | −0.000318 |
| Last two complete seasons | 3,504 | 0.983799 | 0.983616 | +0.000184 [−0.000945, +0.001293] | +0.000084 |

The blend's small average advantage reverses in the last two seasons. The legacy-like comparator removes xG and uses the historical 35:10 DC/Elo ratio on the common shaped grid. Its gap combines multiple changes. Two fixed alternatives on full development seasons only test a smaller Elo contribution and an arithmetic pool. No parameters are selected here. The conservative sensitivity omits entire league-seasons with recorded xG join mismatches plus the two following seasons whose training windows could include them.

Keep the live model unchanged. The prospective test registered in `protocol.json` starts 5 July 2027 and ends before 3 July 2028 UTC. It requires independently preserved, point-in-time inputs and a complete population ledger. Score once after 10 July 2028 UTC only if isolation can be verified. This CLI reads frozen development files only. It neither collects future data nor schedules a run.
