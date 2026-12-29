# Roadmap

Model changes are judged on match log loss across seasons, with top-three points bias, title metrics and market prices as checks ([PLAN.md](PLAN.md)). Architecture decisions live in [docs/adr/](docs/adr/) (most recently [ADR 0011](docs/adr/0011-tennis-sources-and-switch.md)).

## Next

1. **Tennis:** Live since 16 December 2026 ([tennis plan](docs/tennis-plan-2026-12-10.md), [ADR 0011](docs/adr/0011-tennis-sources-and-switch.md)). Watch the refresh through Auckland qualifying (from 2 January) and the Australian Open draw (14 January). Still open: a site view for the [price comparison](docs/tennis-market.md) once 300 published matches have prices, the one-time 2026 holdout, replays beyond the majors and the Challengers ablation.
2. **Champions League replay.** The [MD6 recheck](PLAN.md#plan-e-recheck-2026-12-20) kept market weight 10 and shift ridge 5. Score MD7 and MD8 separately in January against weight 40 with ridge 2 and the current model with ESPN Europa and Conference League results. Keep these 36 matches separate from the 72 used to select candidates.
3. **Backtest:** Live since 24 December 2026 ([ADR 0004](docs/adr/0004-backtest-deployment-switch.md), [backtest-data-contract.md](docs/backtest-data-contract.md)). The period table follows the latest season in the data and keeps earlier years separate from the fixed 2015/16–2025/26 calibration window. Over/under 2.5 and Asian handicap bets use the same replays. Over 2015/16–2025/26 the market beat the model at both, with log loss of 0.6710 against 0.6758 for over/under and 0.6907 against 0.7031 at the handicap. Future work: paper trading.
4. **Goal-shape follow-up:** Recheck `goal_shape.json` once 2026/27 completes, evaluate retiring the small residual goal-market map, and consider re-centring openness per competition for European matches ([goal-shape.md](docs/goal-shape.md)).

## Parked

- **Repository rename:** keep existing remote/links stable until needed.
- **Elo K / season regression & non-penalty xG:** ≤0.0005–0.0006 log-loss gain (within noise); revisit only on a full calibration rebuild.
- **Player/lineup forecast adjustments:** closed; EA/Understat lineup models added no held-out 1X2 gain. Squads stay display-only (an injuries feed could be added for display later).
- **Strength uncertainty in season sims & late-season stakes (R3):** tested and rejected (hurt champion log loss / ≤0.0001 gain).
- **Dynamic score-driven strengths, promoted-team 2nd-tier priors, market-disagreement board, title outrights:** open future ideas.
