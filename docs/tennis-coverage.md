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
- The bundled metadata (`src/tennis/tournaments.csv`) has 186 rows; see
  [Tournament metadata](#tournament-metadata). Missing metadata is counted and
  absent fields stay null. No cross-provider player joins, athlete-detail
  enrichment, or Challenger history are shipped here.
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

## Tournament metadata

`src/tennis/tournaments.csv` describes every ESPN singles event of 2025 and 2026
except the Next Gen Finals (short sets, not modelled): 117 tour-level events and
69 WTA 125 events. Keys are ESPN tournament IDs, which stay the same across seasons.

| Rows | Level | Surface, best of | Draw size | Time zone |
| ---: | --- | --- | --- | --- |
| 117 | `grand_slam`, `1000`, `500`, `250`, `finals` | tennis-data.co.uk 2026 (2025 if the event wasn't played in 2026) | Distinct main-draw entrants on ESPN; 8 for the Finals | Host city in tennis-data.co.uk |
| 69 | `125` | **Blank**: neither tennis-data.co.uk nor the mirror lists WTA 125 events | Distinct main-draw entrants on ESPN | Host city from the event name; blank for 4 unclear ones |

How the rows were joined, on 15 December 2026: each ESPN event was matched to the
tennis-data.co.uk tournament that started within 14 days and shared the most
main-draw player pairs (surname and first initial). The best match needed at least
3 pairs and a third of the event's pairs, and twice as many as the next candidate.
All 117 tour-level events passed; the weakest joins were Houston (10 of 27 pairs)
and Rio (14 of 31); both are clay events, as joined.

Limits:

- A row holds the **current** format. Events that changed surface or level (for
  example Stuttgart's men's event, clay until 2014) are wrong for older seasons.
  Rating history (`tennis.history`) therefore takes surfaces and formats from the
  season-specific mirror whenever it covers the event, and uses this file only
  after the mirror ends (25 May 2026).
- WTA 125 matches have no surface, so ratings skip them and the site shows them
  without forecasts. Fill a surface only from a checked source.
- Events new in 2027 have no row. They are reported as
  `missing_tournament_metadata`; add a row before their draw.

## Is the Auckland draw usable?

A parsed bracket is not necessarily a field of players. Inspect a **single fresh
capture** rather than the cumulative ledger or a retained site file. The first
command fetches ESPN and writes local files; the second reads only that capture
and the bundled tournament configuration. No credentials or live jobs are needed.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src
python -m tennis.ingest --dates 20270101-20270119 --tournament 925 --draws \
  --max-age 0 --output out/asb-2027.json && \
python scripts/check_tennis_draw.py out/asb-2027.json \
  --event wta:925-2027 --event atp:925-2027
```

Use one `--event` to check only the active tour. The check exits 0 when all
requested knockout fields are structurally `resolved`, 1 if any are unresolved
or absent, 2 on invalid input. It runs the exporter's draw logic with neutral
ratings, **not** a publish decision, validation of live forecast times or a test
of model quality. Inspect reported issues and validate the actual export too.

- `no_pairs`: not even a two-player matchup. On 15 Dec 2026 both 2027 ASB
  brackets parsed and both scoreboards had 31 rows, but neither had a single
  named pair. The shared calendar began Jan 4; check the order of play for
  qualifying instead of relying on that date.
- `no_bracket` or `incomplete_draw`: keep checking individual match coverage.
  Don't count all the empty rows as byes. Check `check_metadata` against
  the current format before changing the table.
- `provisional`: open first-round seats can be mixed using qualifiers still
  alive. Compare successive captures: as the feed places winners,
  `r1_unknown_seats` should fall and `qualifying_winners_placed` should rise.
  A place in the draw is not guaranteed by a qualifying result alone.
- Replay with 2026 in the dates, file and IDs for a resolved example:
  WTA 32 entrants (6 qualifying winners placed), ATP 28 (4 qualifying
  winners placed and 4 byes). Each uses a 32-seat bracket.
