# Tennis draw replay: 2023–25 majors

The calibrated match model **didn't beat overall Elo on title log loss**
in this small replay. These are historical estimates, not live forecasts.

| Origin | Forecast | Winner log loss | Sum of reach Brier scores |
| --- | --- | ---: | ---: |
| Opening (24 draws) | [Calibrated blend](tennis-model-evaluation.md) | 2.074 | 63.515 |
| | Overall Elo | 2.023 | 63.460 |
| | Seeds | 3.737 | 76.947 |
| Subsequent days (284 origins) | Calibrated blend | 1.493 | 13.426 |
| | Overall Elo | 1.463 | 13.503 |
| | Seeds | 2.148 | 16.512 |

**Decision: title odds use the calibrated blend.** The gaps above are noise.
Replayed again on 15 December 2026 (same numbers), the blend's paired title loss
minus overall Elo's is +0.051 ± 0.124 (1 SE) over the 24 openings and
+0.029 ± 0.023 over the 284 later origins, which share draws and so overstate
the sample. On the sum of reach Brier scores the blend is ahead at later origins
(−0.078 ± 0.060). The match-level evidence is far larger: −0.0047 ± 0.0010 log
loss on 38,142 matches. As for football, model choices are judged on match log
loss and titles serve as a check. Revisit if the 2026 holdout draws (16 majors)
point the same way.

The opening estimate uses the as-played first-round roster at 00:00 UTC
on the first main-draw day. This is **not** a draw-ceremony reconstruction:
replacement and qualifying information may have changed in between. No later
results enter that forecast. At each later midnight, freeze ratings again,
condition the tree on outcomes from prior UTC days, and propagate all remaining
pairings exactly. Results are assumed available at the end of the scheduled
UTC day. Exclude the 2024 men's French Open and 2025 men's US Open from
subsequent-day scoring because ESPN lacks a date for a walkover in each.

The seed baseline gives the better seed 60%, treating unseeded entries as
tied below all seeds. Winner loss is minus log probability of the actual
champion. Sum squared errors over player × round-win indicators, including
settled rounds; those add zero. Daily observations are correlated and closer
to the final, so compare methods at the same origins. The output includes
ten-bin title calibration: in the opening 10–20% bin, 34 entrants averaged
14.1% forecast and 29.4% observed. Counts are too small for strong claims.
There is no outright-price benchmark here.

## Reproduction

Use the [offline match-history instructions](tennis-model-evaluation.md)
first. Cache the 24 ESPN brackets once, then replay without network access:

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src
python - <<'PY'
from pathlib import Path
from tennis.espn import Client
client = Client(Path(".cache/model"))
for year in range(2023, 2026):
    for event in ("154", "172", "188", "189"):
        for tour in ("atp", "wta"):
            client.bracket(tour, event, year)
PY
python -m tennis.tournament_replay out/tennis/history.json \
  --cache .cache/model --calibration src/tennis/tennis_calibration.json \
  --out out/tennis/tournaments.json
```

The default covers majors, not the whole calendar. `--all-events` also
attempts other cached events and reports omissions. Historical replay requires
a complete, named first round; it does not infer missing bye seats from later
rounds. The 2026 holdout was not opened.

## Engine contract

`forecast_draw(slots, chance, winners)` takes a power-of-two sequence in
draw order. Each seat is a player ID, an **explicit** bye (`None`), or a
normalized distribution over distinct candidates in a qualifying or lucky-loser
section. A player cannot appear in multiple sections. Replace withdrawn entrants
in the origin's roster, never by editing archived forecasts. Enter resolved
results, including retirements and walkovers, by one-based round and zero-based
match slot. The chance callback must return a fixed probability for the first
player at this origin. Each output vector runs from winning round one through
winning the title. Each section carries one unit of mass: in a 128-seat draw
the round totals are 64, 32, 16, 8, 4, 2, 1.
