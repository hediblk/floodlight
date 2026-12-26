---
status: accepted
date: 2026-12-24
---

# Run tennis from ESPN, keep its ratings under Sackmann's licence and gate it with one switch

Tennis went live on 16 December 2026. The [plan](../tennis-plan-2026-12-10.md) settled its sources and scope on 10 December (decisions U1–U8). This record keeps the parts later work must not undo by accident.

## Decision

1. **Sources.** ESPN's unofficial JSON and bracket pages supply schedules, draws and results. Rating history is ESPN plus a pinned mirror of Jeff Sackmann's data, which ends in May 2026 and only adds surfaces, formats and rankings. tennis-data.co.uk supplies the surface and format of the 117 tour-level events in `tournaments.csv`. Its closing prices are for evaluation and never enter a forecast. Challenger events aren't rated.
2. **Licence.** Ratings built with Sackmann's data are published under CC BY-NC-SA 4.0. Every players file carries the licence, and every tennis page credits Sackmann, ESPN and tennis-data.co.uk. Floodlight stays non-commercial, which that licence requires. Price workbooks stay out of the public archive and the scheduled refresh.
3. **Switch.** The repository variable `ENABLE_TENNIS` is unset (off), `preview` (only with `?tennis=1`) or `live`. The deploy writes it to `features.js`, and the committed file stays off. The live site refuses files that aren't marked `published`.
4. **Separation.** Tennis has its own package (`src/tennis/`), refresh and R2 archive. It shares football's deploy, but a missing or invalid tennis archive never blocks football.

## Consequences

- An ESPN format change stops new tennis data. The site keeps the last valid files with their original timestamps.
- Any commercial use first needs ratings rebuilt without Sackmann's data, and either tennis-data.co.uk's permission or another source for surfaces and formats.
- Players who mostly play Challengers are harder to place until a licensed source is added (decision U4).
