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

Results-only offsets gave the Premier League a wide lead over La Liga/Bundesliga/Serie A. Adding archived pre-origin UCL 1X2 quotes to the joint fit (weight `10` per quote, same `xi` decay) with a per-league current shift (ridge `5`) cut leave-one-out market KL on 18 MD2 fixtures `0.0301 → 0.0167` and narrowed the Premier League lead by ~40%. Domestic quotes, weaker club ridge (4–8) and a third season of history were tested and rejected.

### Plan E recheck (2026-12-20)

**Keep weight 10, shift ridge 5 and UCL prices only.** The current model beat the no-market fit on all four matchdays. None of the 19 alternatives improved 90-minute log loss by two paired standard errors without worsening the held-out price comparison. Weight 40 and ridge 2 gave the lowest log loss, but MD5 accounted for 63% of the gain. Reserve MD7 and MD8 for a separate check.

For each of MD3 through MD6 in 2026/27, we refit one second before the first kickoff and scored all 18 fixtures with the production Dixon–Coles/Elo blend. Only results available by then and quotes observed before both the forecast and kickoff entered the fit. The table shows selected variants from weights 5, 10, 20 and 40 crossed with shift ridges 2, 5 and 10, plus league spread and Europa/Conference League experiments. Changes and standard errors pair the same 72 matches against the current model. Lower scores are better.

| Fit | Log loss | Change | Paired SE | Brier | Price KL |
| --- | ---: | ---: | ---: | ---: | ---: |
| No market | 0.98598 | +0.05546 | 0.01901 | 0.57021 | 0.02194 |
| Current, 10/5 | 0.93053 | 0 | | 0.53941 | 0.01621 |
| 20/10 | 0.92805 | −0.00248 | 0.00201 | 0.53864 | 0.01600 |
| 40/2 | 0.92389 | −0.00664 | 0.00442 | 0.53723 | 0.01767 |
| Current + league spread, ridge 4 | 0.92808 | −0.00245 | 0.00194 | 0.53822 | 0.01676 |
| Current + league spread, ridge 16 | 0.92973 | −0.00080 | 0.00057 | 0.53902 | 0.01630 |
| Current + EL/ECL prices, weight 5 | 0.93032 | −0.00021 | 0.00250 | 0.53935 | 0.01451 |
| Current + EL/ECL prices, weight 10 | 0.92995 | −0.00057 | 0.00301 | 0.53916 | 0.01455 |
| Current + ESPN EL/ECL results | 0.92727 | −0.00326 | 0.00310 | 0.53742 | 0.01630 |
| Current + EL/ECL results and prices, weight 10 | 0.92812 | −0.00240 | 0.00388 | 0.53763 | 0.01589 |

Price KL measures divergence from the last pre-kickoff market probabilities. We withheld each priced round's UCL quotes in turn and refit at that round's origin, using MD2, MD4, MD5 and MD6. A separate retrospective check used data available at 00:00 UTC on 10 December and withheld each round's results and quotes together. It also favoured 10/5 over 40/2 on prices, 0.01061 versus 0.01102.

The archive lacks MD3 prices. On the 54 matches in MD4 through MD6, log loss was 1.00118 without prices, 0.96719 using earlier rounds' prices, and 0.94522 with all eligible UCL prices. The market scored 0.91849 at our forecast times and 0.91635 at the last quote before kickoff. The market and model share inputs.

**League levels on 20 December.** Offsets use the Premier League as zero. Ratings average the current top-flight clubs in each league from the 2,000-simulation run with seed 7. The current snapshot includes 18 early MD7 prices. The replay ends at MD6.

| League | Offset without prices | Current offset | Rating without prices | Current rating |
| --- | ---: | ---: | ---: | ---: |
| Premier League | 0 | 0 | 76.7 | 78.2 |
| La Liga | −0.250 | −0.217 | 62.1 | 65.8 |
| Serie A | −0.255 | −0.277 | 62.2 | 62.9 |
| Bundesliga | −0.307 | −0.283 | 59.5 | 62.8 |
| Ligue 1 | −0.284 | −0.335 | 61.2 | 60.4 |

Serie A clubs took 31 points against 25.8 expected in 16 matches. On the 12 with prices, the model expected 17.7 points and the market 18.1. That small gap gives little reason for a league-specific correction.

The pinned Czech source lacked 2025/26 and stopped in September for 2026/27. Excluding Slavia Prague's four fixtures left the decision unchanged. The EL/ECL experiment counted the rescheduled Rennes vs Olympiacos fixture once and kept the European club effect at zero for teams with only domestic results.

## Subsequent experiments

- **ESPN EL/ECL history (Task A, 2026-10-17):** `--european-history both` improved 2025/26 EL/ECL log loss (`-0.00606`) but nudged UCL log loss up `+0.00056` (SE `0.00352`). The MD6 recheck above retained openfootball as the default.
- **Late-season stakes (R3, 2026-10-24):** Dead-rubber shift gained only `0.00010` (SE `0.00031`) held out; not adopted.
- **Goal-market calibration & raking (R4, 2026-12-08):** Pooled logistic recalibration of O2.5 and BTTS (`goal_market_calibration.json`) plus minimum-KL IPF raking of the displayed score grid keeping 1X2 exact improved expanding-window exact-score log loss by `0.0019` (SE `0.0006`); see [docs/goal-market-calibration.md](docs/goal-market-calibration.md).
- **Goal-model shape (R4, 2026-12-10):** Domestic openness shrink (`0.649`) + binomial goals (`35` trials) in `goal_shape.json` improved domestic exact-score log loss by `0.0025` (SE `0.0005`, 9/9 seasons) and refit the domestic goal map (`goals-b260399db266`). UCL scored worse (`+0.0247`) and stays on Poisson with frozen `goals-d0975ac064e9`; see [docs/goal-shape.md](docs/goal-shape.md).

## Shared limitations

- Global calibration and goal-shape screening share 2015/16–2025/26 domestic data, so replays over those seasons are not independent holdouts.
- Historical quote collection and xG publication times are approximated.
- Forecasts exclude strength uncertainty, transfers, injuries, fair-play tie-breakers and deciding playoffs.
