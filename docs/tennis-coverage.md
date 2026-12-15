# Tennis ingestion coverage

This stage adds a singles-only, deterministic ESPN adapter. It writes a local
normalized snapshot for the model and draw stages; it does not refresh, serve or
publish tennis or modify the football workflow.

## Reproduce the 2026 Australian Open

Run the command once online to fill the cache, and then with `--offline` to
replay the same inputs. Use `--max-age 0` only to deliberately re-fetch.
The source client pauses at least one second between request starts.

```sh
PYTHONPATH=src python -m tennis.ingest \
  --dates 20260110-20260202 --tournament 154 --draws \
  --output out/tennis/ao2026.json --coverage out/tennis/ao2026-coverage.json
python scripts/verify_tennis_ao_replay.py out/tennis/ao2026.json
```

| Tour | Main draw | Qualifying | Final / retired / walkover | Main-draw progression |
| --- | ---: | ---: | --- | --- |
| ATP | 127 | 112 | 229 / 9 / 1 | 32/32 second-round pairs, 63/63 downstream pairs |
| WTA | 127 | 112 | 232 / 6 / 1 | 32/32 second-round pairs, 63/63 downstream pairs |

All 254 main-draw matches matched their ESPN scoreboard match ID, competitors
and round. Scoreboards are separate from the [men's](https://www.espn.com/tennis/bracket/_/year/2026/tournamentId/154/type/1)
and [women's](https://www.espn.com/tennis/bracket/_/year/2026/tournamentId/154/type/2)
bracket pages. Pair validation uses each earlier match's observed winner, including
walkovers. An absent draw or inconsistent progression does not invalidate the
scoreboard's match observations. Cached pages and downloaded historical data are
not committed.

## Snapshot and backfill

- `events`, `players`, and `matches` use tour-scoped string IDs; an event
  combines its ESPN series ID and season. Dates on event rows are provider
  calendar bounds, expressed in the configured local time zone when available;
  they are not the first or last actual completed match.
- `matches` keep scores and tiebreaks in `player_ids` order. A match may have
  unknown participants/time. Only terminal result statuses may have a winner.
  Historical `final_seen_at` is null: a fetched archive does not prove when a
  live refresh first observed the result. The surface and main-draw match format
  are explicit metadata. ESPN reports five regulation periods even on the
  women's 2026 final, so that field is not used.
- `draws` is keyed by event ID. Match slots are zero-based within each round;
  slot-side player order comes from the bracket. Round labels follow the
  provider (`R1` and `R2` can precede `QF` in a smaller draw). `Q3` is the
  provider's final qualifying round when listed as “Qualifying Final”, including
  tournaments with only two qualifying rounds. Missing positions stay null.
- Repeat `--dates YYYY` and restrict to `--tour atp` or `--tour wta` to
  backfill seasons from the same source. Do not fetch every historical bracket
  by default: include `--draws` only for the tournaments you want to replay.
  Overlaps are deduplicated by source ID and reported (including whether the
  records differ); a non-final observation cannot replace a recorded final.
- The bundled metadata covers the four majors and selected January rehearsal
  series. Review other tournaments and year-specific changes before using the
  rest for surface replay; provide a verified CSV using `--metadata`. Missing
  metadata is counted and absent fields stay null. No cross-provider player
  joins, athlete-detail enrichment, or Challenger history are shipped here.
- ESPN's JSON and embedded page data are unofficial interfaces. Treat a schema
  change or event/tour redirect as no usable draw, not a new bracket. Ready-to-
  replay snapshot acquisition is not permission to redistribute raw provider
  content or to claim a commercial licence.

A first annual backfill check read **2,690 ATP singles matches across 65 ESPN
events in 2010**. The coverage report surfaced 61 events without bundled
metadata and 23 matches without recognized round labels. Counts describe the
source, not proof of complete tour or qualifying coverage.

### Earlier January rehearsal events

The 2026 Brisbane and Auckland pages instead use a legacy HTML bracket:
`data-draw-order`, displayed round labels and linked ESPN athlete IDs, with no
match IDs. Join a legacy matchup only when the round and unordered athlete pair
identify exactly one scoreboard match. Missing first-round slots (including
byes) are left absent. `draw.seat_count` reports the knockout seat count implied
by known event metadata; it may exceed `event.draw_size` (actual entrants).
The cached rehearsal replay matched all 136 main-draw rows and 56 downstream
pairs for the four ATP/WTA draws, with zero issues.
