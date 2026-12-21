# Europa League forecasts

The Europa League table keeps UEFA's order. Projected points, top-eight, play-off and elimination probabilities describe the league phase. The chance of reaching the last 16 includes both direct qualification and advancement through the play-offs. The bracket shows one possible draw. Trophy chances average over all simulated draws and results.

## Data and timing

The daily refresh reuses the dated domestic and European results already loaded for the Champions League. A separate fit replaces any overlapping Europa League records with UEFA's current and previous tournament results. Qualifiers are excluded. Club names are matched to the historical feeds, and the current draw must match all 36 UEFA identities in the table. A club needs at least one result before the forecast can run. A dagger marks clubs with no current-season domestic results in the model.

The model uses the existing European Dixon–Coles fit, league offsets, Elo blend and tournament simulator. It uses no bookmaker quotes. The global calibration, Champions League fit, club ratings and What if parameters stay unchanged. Matches in the calendar still use What if for rated pairs, so those probabilities can differ from the Europa League tournament forecast.

Only results available strictly before the forecast count. UEFA scores become available at the later of the reported finish and three hours after kickoff. The fit uses 90-minute scores. Extra time and penalties settle completed knockout ties. A final or a match played outside the home association's country counts as neutral. Before the league phase ends, the simulator draws lots for teams still level after the opponent-based tie-breaks. Once all 144 results agree with the table, UEFA's published order determines the seeds.

## Historical replay

With the project installed and `FOOTBALL_DATA_API_KEY` available, run

```sh
PYTHONDONTWRITEBYTECODE=1 python scripts/evaluate_europa.py --seasons 2025 2026 --as-of 2026-12-21T03:35:26Z
```

The script writes one row per match to `out/europa-replay.csv`. It refits at midnight UTC before the first game of each matchday or knockout leg. The replay starts on matchday two so that every entrant has played. The frequency baseline uses the home, draw and away shares of earlier Europa League games in the two-season window. The scores below use the saved calibration and the feeds available on 21 December 2026. Provider corrections and gaps can change a rerun.

| 90-minute predictions | Games | Model log loss | Elo log loss | Model Brier | Elo Brier |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2025/26 through the final | 171 | 0.9633 | 0.9841 | 0.5658 | 0.5857 |
| 2026/27 through matchday six | 90 | 0.9579 | 0.9994 | 0.5717 | 0.5956 |
| Combined | 261 | 0.9614 | 0.9894 | 0.5678 | 0.5891 |
| At least one side missing domestic results | 119 | 0.9465 | 0.9517 | 0.5568 | 0.5617 |

Lower scores are better. Brier scores sum squared errors across all three outcomes. The frequency baseline scored 1.0371 log loss and 0.6265 Brier. The model's most likely outcome averaged 54.6% and occurred 55.9% of the time. The 2026/27 sample alone showed some overconfidence at 58.6% predicted and 53.3% observed.

Ten of the 36 clubs in the 2026/27 snapshot had no domestic results in the model. Nine play in Hungary, Bulgaria, Croatia, Slovenia, Poland, Cyprus, Israel or Armenia, where we do not collect domestic league results. Torreense was absent from the Portuguese top-flight feed. The model rated those ten clubs using European results. The gain over Elo was small in the 119 replay games where either side lacked current domestic results.

The replay also had gaps in leagues we normally cover. The 2025 Czech and 2023 Azerbaijani feeds were unavailable, and Czech results for 2026 stopped in September. The replay uses today's calibration and does not establish how well calibrated the trophy chances are.
