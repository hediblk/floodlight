# Published site data contract

Enforced by the zero-dependency Python validator [`scripts/validate_site_data.py`](../scripts/validate_site_data.py) and [`tests/test_site_contract.py`](../tests/test_site_contract.py) ([ADR 0001](adr/0001-site-model-boundary.md), [ADR 0002](adr/0002-site-browser-checks.md), [ADR 0010](adr/0010-consolidated-architecture.md)). Run:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 scripts/validate_site_data.py --data site/data [--site site]
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q tests/test_site_contract.py tests/test_refresh_site.py
```

## File families

| Path | Required shape and meaning |
| --- | --- |
| `index.json` | Nonempty competition array (six distinct slugs) with `slug, code, name, country, season, generated_at` matching each competition file. |
| `standings/<slug>.json` | Optional league-phase table for `europa-league` or `conference-league`. Each file has `slug, season, generated_at`, 36 `teams` in UEFA rank order with totals, `uefa_id` and nullable Floodlight `club_id`, plus `matches` with matchday `md`, UTC `kickoff`, UEFA team IDs `home, away` and completed `score` in home/away order. Each club plays once per matchday, eight times in Europa and six in Conference. Scores must agree with each club's record and goals. UEFA supplies the points and tie-break order. These files sit outside the forecast index and scorecard. |
| `<competition>.json` | Common metadata (`slug, kind, code, name, country, season, generated_at, as_of, data_cutoff, n_sim, played_fixtures, remaining_fixtures`); domestic (`kind: league`) has `zones` and `teams`; `champions-league.json` (`kind: ucl`) has 36 clubs with `key, probs, r16, playoff, out, stages, bracket`. |
| `matches/<comp>.json` | `slug, generated_at, rule, matches`; fixtures carry `id, kickoff, status, md, home, away, home_id, away_id` plus optional scores, forecasts (`p, exp, top, call, btts, o25, at, elo, p_score, published`), `xg`, `xg_source`, `miss`, `xg_p`, `stakes`. Present UCL file must be nonempty. |
| `notes/<comp>.json` | Optional: `generated_at, as_of, first_season, seasons, fixtures` (`pre, post, meetings`; ≤4 notes/side, ≤6 H2H meetings). Built offline from cached history with `available_at < kickoff`. |
| `scorecard.json` | `generated_at, competitions, all`; combined, `published` and `reconstructed` records with `n, n_published, model, baselines (frequency, elo), called, exact, avg_chance_given, calibration` (10 bins), `weekly`, `market`, `misses` (`confusion`, `outcomes`, `kinds`, `goals`, `xg_scored`). |
| `clubs.json` | `generated_at, season, scale, league_averages, featured, clubs` (+ optional `window`); ranked clubs on 0–100 European points-share scale (`rating, attack, defense, home, away, league_rating, gf, ga`, ranks). Non-top-5 UCL clubs have null `league`/`league_rank` and `country`/`country_code`. |
| `crests.json` | Decimal-string club ID map (`name, source, path`, optional PNG dims); paths must exist under `site/`. |
| `profiles.json` | Optional (`scripts/build_insights.py`): `generated_at, season, window, form, leagues, clubs`; 38-game shrunk domestic metrics `[value, rank, level, games]`, form, game state and run-in. Descriptive only. |
| `highlights.json` | Optional (`scripts/build_insights.py`): `generated_at, season, late_from (85), scorers, late_points, late_games` from reconciled timelines. Descriptive only. |
| `matchups.json` | Optional What-if parameters: `generated_at, goal_calibration, engines` (`europe` required + optional league blocks with `intercept, home_advantage, rho, elo, weights, clubs, reference`, optional `goal_shape`, `goal_calibration`). Browser engine must reproduce `reference` to `1e-9`. |
| `schedule.json` | Optional (`scripts/build_schedule.py`): `generated_at, season, competitions` (`slug, label, short`), `matches` (`id, comp, kickoff, status, home, away, home_id, away_id`, optional `score, stage, neutral, ended, pens`). Confirmed current-season competitive fixtures/results outside the six core competitions for domestic clubs; no saved forecasts (upcoming rated-vs-rated games get 90-minute browser predictions from `matchups.json` matching What-if's engine choice when `generated_at < kickoff`, plus browser knockout progression and trophy chances for rated cup ties and fully forecastable cup draws via `cups.js`; retained prior-season files are ignored by the UI and exempt from current-season club ID cross-checks). |
| `history/<season>/<comp>.json` | `slug, season, metrics, dates, cutoff, teams`; strictly increasing dates, equal-length metric series (`title, ucl, releg` domestic; `top8, top24, last16, qf, sf, final, title` UCL). |
| `history/<season>/clubs.json` | Weekly Monday snapshots (`season, fields, weeks` with `date, cutoff` and ID-keyed `[rating, attack, defense]`). |
| `history/<season>/ratings/<YYYY-MM>.json` | Append-only monthly rating runs (`as_of, cutoff, leagues` + ID-keyed tuples); strictly increasing `as_of` within the UTC month. |
| `history/<season>/forecasts/<comp>.json` | Immutable pre-kickoff receipts keyed by fixture ID (`kickoff, generated_at, p, exp, top, call, btts, o25`, optional `elo, stakes`). `generated_at < kickoff`. Never backfilled. |
| `match/<season>/<comp>/<id>.json` | Optional per-match detail (`< 60,000` UTF-8 bytes) merged across `sources.{understat,espn,uefa}`: `id, competition, kickoff, sources` + optional `shots, players, retro, box, events, physical, heat` (21×14 = 294 ints), `positions` (≤11 starters). Post-match provenance only. |
| `squads/<season>/<slug>.json` | Optional (`scripts/build_squads.py`): frozen EA baseline (`baseline_id, ratings, roster, coverage, players, ideal_xi`) + retrospective `usage` (per-competition `games, covered, fully_mapped, players, most_used_xi, games_list`; never pooled across competitions). |
| `backtest/index.json`, `backtest/<season>.json` | Optional v1 columnar domestic 1X2 backtest files; see [backtest-data-contract.md](backtest-data-contract.md). |

## Units, semantics and missing values

- **Scales:** Table `probs`, domestic zone chances, UCL `r16/playoff/out/stages`, bracket `advance` and stakes metrics are percentages `0–100`. Match `p`, `top/call` probs, `btts`, `o25`, `p_score`, `xg_p` and `retro` are `0–1`. Club ratings are `0–100` expected points share (not title chances).
- **Ordering:** `p`, `xg_p`, `retro`, stakes `n` and stakes metrics are `[home, draw, away]`. `score`, `xg`, `exp` and `box` stats are `[home, away]`. `top`/`call` are `[hg, ag, prob]` (`top` descending). From 2026-12-08, `top`, `call`, `p_score`, `exp` come from the score grid raked to recalibrated `btts`/`o25` ([goal-market-calibration.md](goal-market-calibration.md)); earlier receipts keep raw values.
- **xG provenance:** `xg_source: "espn"` marks ESPN team xG (UCL via `scripts/fetch_events.py`; newer 2026/27 domestic games via `load_season_xg`); absent means Understat archive. Missing fresh xG retains prior valid published `xg`/`xg_source` for unchanged finished fixtures.
- **Forecasts & receipts:** `p` requires companion `exp, top, btts, o25, at`. Finished fixtures require integer `score`. `published: true` means frozen pre-kickoff receipt (`at < kickoff`); absent means reconstructed at 00:00 UTC on match day. Nulls (`id`, `md`, `data_cutoff`, `xg`, stakes entries, `usage` unknowns) must stay `null`, never `0`.
- **Timestamps:** Timezone-qualified ISO UTC; calendar dates as `YYYY-MM-DD`. `generated_at` (build/run time), `as_of` (forecast origin) and `data_cutoff` (latest included result) are distinct.

## Consistency checks and rounding budgets

`scripts/validate_site_data.py` enforces types, ranges, date/URI formats, tuple lengths, unique IDs/slugs, index/crest/squad cross-references, `sum(p) == 1` within `0.0002`, `at < kickoff` / `generated_at < kickoff`, and `<60 KB` match files. The remaining bullets below document exporter and model invariants (checked by model/exporter tests where noted):

- **Tables:** `len(probs) == len(teams)`; row/column sums = 100% within `N × 0.005` (+ upstream rounding); domestic `title == probs[0]`, zones match position slices (`(m+1) × 0.005`); `exp_pos` matches weighted `probs` (`0.005 × sum(1..N)/100 + 0.005`); `p10 <= p90`.
- **UCL:** `r16 + playoff + out == 100%`; sums conserve `8 / 16 / 12` (league phase) and `16 / 8 / 4 / 2 / 1` (R16 → title); nested `title <= final <= sf <= qf <= round16 <= top24` and `r16 <= round16`; valid bracket participants and champion.
- **Matches & Scorecard:** `sum(p) == 1` within `0.0002`; `sum(xg_p) == 1` within `1e-9`; scorecard confusion matrix sums to `n`, diagonal to `called`, bin counts to `3n`, `kinds` to `n`; `xg_scored` uses two independent Poissons on observed xG (diagnostic only, never tunes the model).
- **Match detail:** ESPN possession sums to `100 ± 0.2`, `shots_on_target <= shots`, events match clock and score; UEFA heat grids have 294 nonnegative ints with player cells ≤ team cells and unique starter IDs/numbers; Understat `retro` sums to 1.
- **Squads:** `coverage.matched <= coverage.players`; unique listed/observed IDs and EA identities; `observed` rows require ≥2 games in one competition and never enter `ideal_xi` or `coverage`; `share = minutes / (90 × covered)` (UEFA stoppage time may exceed 1); usage reconciles against cached match sheets when hashes match.

## Refresh pipeline and compatibility

1. `scripts/refresh_site.sh` runs `scripts/build_site_data.py --refresh` (in-process forecasts + history/receipts/ratings/notes), `scripts/fetch_events.py` (ESPN/UEFA detail + UCL xG), `scripts/build_insights.py` (`profiles.json` + `highlights.json`), `scripts/build_schedule.py` (`schedule.json` extra competitive calendar), optional `scripts/build_squads.py` (using commit-pinned EA CSV verified by `data/players/ea.sha256` and immutable rosters under `data/players/rosters/`) and optional `scripts/build_backtest_data.py` when `ENABLE_BACKTEST=1`.
2. `scripts/build_europe.py` refreshes the two UEFA tables independently during the same run. A failed competition keeps its previous JSON and timestamp. The browser links to UEFA if a table is missing or belongs to an earlier season. If all six forecasts fail, the refresh fails.
3. The complete staged dataset (fresh + retained) must pass `scripts/validate_site_data.py` before `scripts/state.sh push` (R2), `scripts/state.sh d1` (non-blocking), `scripts/stamp_assets.py`, `scripts/check_site.py` and Cloudflare deploy.
4. Additive fields are backwards-compatible. Removing/renaming fields, changing units/tuple order or tightening nullability requires updating validator, exporter, consumers, tests and retained data together.

## Tennis (opt-in, schema 1)

Run `ENABLE_TENNIS=1 PYTHONPATH=src python scripts/rehearse_tennis.py` in a fresh checkout for an offline example, then
`python scripts/validate_tennis_data.py --data out/rehearsal/tennis`. Every file carries `mode`: `rehearsal` (offline runs and the `preview` site) or `published` (`--mode published`, only once `ENABLE_TENNIS` is `live`). Only `published` receipts enter the market scorecard.
The validator reuses the football validator's zero-dependency primitives, without adding a tennis dependency to the football pipeline.

To export a normalized, complete snapshot of an event from the ingestion CLI:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src ENABLE_TENNIS=1 python scripts/build_tennis_data.py \
    --data out/ao2026.json --as-of 2026-02-03T00:00:00Z --replay --out out/ao/tennis
python scripts/validate_tennis_data.py --data out/ao/tennis
```

| Path relative to the tennis root | Meaning |
| --- | --- |
| `index.json` | UTC `generated_at`, `source` (snapshot/replay), `history_cutoff`, and `tours.atp` and `tours.wta` arrays of event summaries. Each summary includes an event-relative `file`, tour, season, dates, local status and its **own** original `generated_at`. |
| `events/<season>/<tour>-<espn_id>.json` | One tournament including qualifying. `players` keyed by tour-scoped ID; `matches` carry two IDs in score/probability order, set scores, `winner`, `scheduled`, `status`, `at` and `p`; the last two are null together when unknown. `draw` is main-draw slots in bracket order with zero-based slots, seeds and entry codes; a **pending** row (an open qualifier seat, a later round) has `null` players and may have no `match_id` or scoreboard match yet. `reach[id]` is a 0–1 array of probabilities of winning each round through the title. Before qualifying ends, `reach` also lists every live qualifier (see Qualifier seats), so it can have more players than `draw_size`; each round's chances still add up to the number of players left. `history` stores the first available reach snapshot each UTC day. |
| `players-<tour>.json` | Model, tour, `licence` (`name`, `url`, `credit`: the ratings use the Sackmann mirror, so they are CC BY-NC-SA 4.0), ranked players (among supplied rated history), overall and surface Elo, match counts and latest date. The first refresh each UTC week records an overall snapshot for the top 300. |
| `history/<season>/tennis-forecasts/<tour>.json` | Snapshot rehearsals only. Match ID → `{mode, schema_version, event_id, players, scheduled, generated_at, p, model}`. `mode` is the mode of the event file the forecast was shown in, not the mode when the receipt froze. |

- **Availability:** supply only matches, bracket information and players observable at the origin. This is not a time machine for a completed feed. For snapshots, a terminal result requires `final_seen_at < as_of`. Use the cumulative observation ledger (`--data out/tennis-observations/normalized.json`), not an unstamped scrape. Its capture time must precede the origin and cannot predate the last refresh. Stale ledger entries cannot mint new forecasts. Keep input cumulative per active tournament; omitted events retain their previous results in ratings. A completed archive without observation times needs `--replay`, which permits earlier UTC days only and cannot create receipts. Keep replay and snapshot trees separate. Optional `--history` is disjoint, normalized rating history ending before the snapshot's first UTC match day and the origin; its latest eligible match date cannot regress. The same eligibility filter as the walk-forward evaluation excludes invalid results and prints counts. Use `--calibration src/tennis/tennis_calibration.json` with a post-2019 origin, after reviewing the artifact and its training cutoff. Without one, forecasts are explicitly raw Elo.
- **Receipts:** new match forecasts require a scheduled, unstarted two-player match, surface and format. On observing play in progress, suspended play, completion or retirement, copy the last eligible pre-start forecast from the preceding snapshot, only for matching participants in the same order. Never create one from a first-seen result or rewrite an archived one. `generated_at < scheduled`. Matches first seen as walkovers/defaults get no receipt. A delayed start can move; the scheduled time alone never freezes a receipt. Omit incomplete future player pairs until both identities are known.
- **Qualifier seats:** qualifiers are drawn into the open seats after qualifying, so every open seat takes the same mix of the players still alive in qualifying. A player's weight is their chance to come through: the rating chance in a listed match, then the average chance against the live field for each round still to play (rounds: Q1–Q3 at Slams, Q1 and Q3 elsewhere; counted from the Q1 field before Q2 is listed). The chances are scaled so that exactly the open seats fill, and a player who has already won the last round counts in full. Seats are mixed independently, so two adjacent open seats can hold the same qualifier at once; that pairing is scored as even. Lucky losers count as ordinary entrants once named. If the qualifying field doesn't divide into the open seats, draw chances stay hidden. Checked on the 2026 Australian Open with the 16 qualifier seats left open: 128 players per tour, every round adds up.
- **Fallback:** a missing or inconsistent bracket hides draw chances rather than treating an unknown as a bye. For a provider that omits bye rows, identify a bye only if the number of missing first-round matches equals the known bye count and the other feeder's verified winner uniquely identifies the round-two entrant. Incomplete tournament snapshots retain the original file and timestamp. A new invalid event is skipped. Failure of every attempted tournament or of the combined checks leaves previous state in place. Supply one writer per output directory, outside `site/data`; staging, previous state and receipts are tennis-only. The exporter never writes to `site/data/tennis`: only the deploy copies a validated tree there.

### Refresh and deploy

[`tennis.yml`](../.github/workflows/tennis.yml) refreshes tennis when the cron Worker finds a tournament due, and only while the repository variable `ENABLE_TENNIS` is `preview` or `live`. It stages in `out/tennis`, stores its own archive (`scripts/state.sh push tennis`), and deploys through the shared [`deploy.yml`](../.github/workflows/deploy.yml), which copies the validated tree to `site/data/tennis` under the `site-deploy` lock. Football's archive never contains `site/data/tennis`. With `-f rehearse=true` it runs only the offline example and the cadence check. Runbook: [tennis refresh](tennis-refresh.md).
