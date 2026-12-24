# Roadmap

Model changes are judged on match log loss across seasons, with top-three points bias, title metrics and market prices as checks ([PLAN.md](PLAN.md)). Architecture decisions live in [docs/adr/](docs/adr/) (most recently [ADR 0010](docs/adr/0010-consolidated-architecture.md)).

## Next

1. **Platform and tennis:** Finish moving refresh data to Cloudflare D1 ([platform plan](docs/platform-plan-2026-12-10.md); Ask stays on Render with D1 chats per [ADR 0009](docs/adr/0009-ask-chats-in-d1.md) and [ADR 0010](docs/adr/0010-consolidated-architecture.md)), then build ATP/WTA singles forecasting for the Australian Open draw ([tennis plan](docs/tennis-plan-2026-12-10.md)).
2. **Champions League replay.** The [MD6 recheck](PLAN.md#plan-e-recheck-2026-12-20) kept market weight 10 and shift ridge 5. Score MD7 and MD8 separately in January against weight 40 with ridge 2 and the current model with ESPN Europa and Conference League results. Keep these 36 matches separate from the 72 used to select candidates.
3. **Market scorecard:** Enable the Matches/Model market benchmark once at least 300 published domestic fixtures have eligible archived quotes (UCL uses archived prices in strength fitting, so it is not market-independent).
4. **Backtest:** `ENABLE_BACKTEST=1` enables the domestic 1X2 backtester ([ADR 0004](docs/adr/0004-backtest-deployment-switch.md), [backtest-data-contract.md](docs/backtest-data-contract.md)). Remaining future work: additional markets (O/U, handicap) and paper trading.
5. **Goal-shape follow-up:** Recheck `goal_shape.json` once 2026/27 completes, evaluate retiring the small residual goal-market map, and consider re-centring openness per competition for European matches ([goal-shape.md](docs/goal-shape.md)).

## Parked

- **Repository rename:** keep existing remote/links stable until needed.
- **Elo K / season regression & non-penalty xG:** ≤0.0005–0.0006 log-loss gain (within noise); revisit only on a full calibration rebuild.
- **Player/lineup forecast adjustments:** closed; EA/Understat lineup models added no held-out 1X2 gain. Squads stay display-only (an injuries feed could be added for display later).
- **Strength uncertainty in season sims & late-season stakes (R3):** tested and rejected (hurt champion log loss / ≤0.0001 gain).
- **Dynamic score-driven strengths, promoted-team 2nd-tier priors, market-disagreement board, title outrights:** open future ideas.
