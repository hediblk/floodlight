# Model design and experiment record

Historical log of modeling choices and evaluations across `standing_prediction`, `champions_league` and `forecast_calibration`. Current defaults always live in `src/standing_prediction/*.json`.

## Core pipeline

- **Domestic (`src/standing_prediction/`):** Time-decayed Dixon–Coles (`xi = 0.003`, 2 prior seasons, neutral strength for unseen teams) blended with quasi-Poisson xG attack/defence strengths, log-space pooled with Elo (`k = 30`, `home_advantage = 55`, season regression) and optional timestamped 1X2 odds. Remaining fixtures simulate 10,000 times with league tie-breakers (including La Liga head-to-head). Supports `--as-of` rewind (kickoff + 3h result availability).
- **xG and H2H ablation (2026-10-09):** Over 2020/21–2025/26 (24 snapshots per league), xG improved La Liga log loss `0.9917 → 0.9859` (RPS `0.0750 → 0.0701`) and Premier League `0.9866 → 0.9820` (RPS `0.0727 → 0.0710`). Predictive H2H monotonically worsened tuning log loss and was removed (commit `00700c2`). Understat went offline on 2026-11-02; domestic xG now uses the committed Understat archive (`data/xg/`) plus ESPN team xG scaled to Understat's level for newer 2026/27 games.

## Plan A: global weight calibration (2026-10-10)

Pooled weekly rolling dataset across E0, SP1, D1, I1, F1 for 2015/16–2025/26 (19,763 fixtures; 2014/15 warm-up) plus six external robustness leagues (18,490 fixtures without xG). Pre-closing football-data.co.uk quotes use Tuesday/Friday 00:00 UTC collection anchors; results and xG enter next UTC day. Equal league-season weighting fits nonnegative log-linear pool weights over masked-odds and quoted rows (`market` capped at `1 - 1e-6`). Initial artifact `global-8c8185b60bc9` selected `xg_weight = 0.75`, `81.74%` main / `18.26%` Elo without odds, improving held-out 2024/25–2025/26 no-odds log loss `0.99472 → 0.98679`.

## Plan B: Champions League joint model (2026-10-10)

`src/champions_league/` fits one time-decayed Dixon–Coles + Elo model over domestic leagues (top five + Portugal, Netherlands, Belgium, Turkey, Greece, Austria, Norway, Czech, Slovakia, Ukraine, Azerbaijan) and 90-minute European results (regular time only; neutral finals/relocations flagged), with identifiable league offsets. Simulates the 36-club league phase (UEFA Article 18 tie-breakers, random fallback before coefficients on discipline ties) and permitted knockout bracket (inherited second-leg home priority from 2025/26, 1/3-rate Poisson extra time, 50/50 shootouts). Runs without direct fixture odds by default.

## Plan C: top-team compression and xG scale (2026-10-12)

Unscaled xG strengths had ~22% less spread than goal strengths, leaving top-three clubs 1.65 points below actual totals in season backtests. Scaling xG strengths before blending plus raising ridge to `2` fixed the bias (`1.65 → 0.54` points) and improved both domestic and UCL replays. `football-calibrate --lambda-reg 2` produced current artifact **`global-4c0170be18f1`**: `xg_weight = 0.75`, `xg_scale = 1.3`, `lambda_reg = 2`, `84.42%` main / `15.58%` Elo without odds (held-out 2024/25–2025/26 no-odds log loss `0.98412`; all 6 external leagues improved; UCL replay `0.94975 → 0.93951`).

## Plan D: league-offset prior and European club scale (2026-10-13)

Shrinking sparse league offsets toward the Premier League overstated small leagues. Switching to a fitted shared prior mean (offset ridge `1`) plus shrunk club European effects (club ridge `16`) cut 2024/25–2025/26 UCL replay log loss `0.93951 → 0.90862` (position RPS `0.0913 → 0.0837`) and market KL on 18 MD2 prices `0.089 → 0.030`. Unified club ratings (`cl_club_ratings.csv`) report expected points share against the ~330-club European average.

## Plan E: market-informed league levels (2026-10-13)

Results-only offsets gave the Premier League a wide lead over La Liga/Bundesliga/Serie A. Adding archived pre-origin UCL 1X2 quotes to the joint fit (weight `10` per quote, same `xi` decay) with a per-league current shift (ridge `5`) cut leave-one-out market KL on 18 MD2 fixtures `0.0301 → 0.0167` and narrowed the Premier League lead by ~40%. Domestic quotes, weaker club ridge (4–8) and a third season of history were tested and rejected. Needs MD6 recheck with results.

## Subsequent experiments

- **ESPN EL/ECL history (Task A, 2026-10-17):** `--european-history both` improved 2025/26 EL/ECL log loss (`-0.00606`) but nudged UCL log loss up `+0.00056` (SE `0.00352`); openfootball remains default pending MD6 recheck.
- **Late-season stakes (R3, 2026-10-24):** Dead-rubber shift gained only `0.00010` (SE `0.00031`) held out; not adopted.
- **Goal-market calibration & raking (R4, 2026-12-08):** Pooled logistic recalibration of O2.5 and BTTS (`goal_market_calibration.json`) plus minimum-KL IPF raking of the displayed score grid keeping 1X2 exact improved expanding-window exact-score log loss by `0.0019` (SE `0.0006`); see [docs/goal-market-calibration.md](docs/goal-market-calibration.md).
- **Goal-model shape (R4, 2026-12-10):** Domestic openness shrink (`0.649`) + binomial goals (`35` trials) in `goal_shape.json` improved domestic exact-score log loss by `0.0025` (SE `0.0005`, 9/9 seasons) and refit the domestic goal map (`goals-b260399db266`). UCL scored worse (`+0.0247`) and stays on Poisson with frozen `goals-d0975ac064e9`; see [docs/goal-shape.md](docs/goal-shape.md).

## Shared limitations

- Global calibration and goal-shape screening share 2015/16–2025/26 domestic data, so replays over those seasons are not independent holdouts.
- Historical quote collection and xG publication times are approximated.
- Forecasts exclude strength uncertainty, transfers, injuries, fair-play tie-breakers and deciding playoffs.
