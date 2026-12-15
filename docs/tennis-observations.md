# Tennis observation ledger

Historical ESPN data does not reveal when Floodlight first saw a result. Do not
stamp old replays to make them look live: replay evaluation uses the explicit
previous-UTC-day approximation instead. The [tennis refresh](tennis-refresh.md)
runs it on every scheduled run and stores the ledger in tennis state; it never
writes to published tennis or football paths. The steps below are the same by hand.

For a live rehearsal, acquire a fresh raw snapshot first (use `--max-age 0`
on the ingest command). Record the actual UTC time when source acquisition
completes. Run both steps below; repeat with the next fresh capture and the same
private state directory:

```sh
# CAPTURED_AT is the actual time the fresh capture completed, with Z suffix.
PYTHONPATH=src python -m tennis.observations \
  --capture out/tennis-normalized-capture.json --captured-at "$CAPTURED_AT"
# FORECAST_ORIGIN is the actual subsequent UTC forecast time, later than CAPTURED_AT.
ENABLE_TENNIS=1 PYTHONPATH=src python scripts/build_tennis_data.py \
  --data out/tennis-observations/normalized.json --as-of "$FORECAST_ORIGIN" \
  --out out/rehearsal/tennis
```

The ledger writes `ledger.json` (canonical) and `normalized.json` (the
exporter's input) under `out/tennis-observations`. A separate private directory
with the same final path component can be supplied using `--state-dir`. Use
`--export` to regenerate normalized JSON from the saved ledger after an export
failure. No network access, tokens, production writes or provider fetches
are performed by the ledger itself.

Rules:

- Captures must be monotonic. The ingestion CLI's blank observation fields must
  be untouched. The ledger stamps a result only at capture time, never at the
  scheduled time or guessed finishing time. `started_seen_at` requires positive
  in-play, suspended, completed or retired evidence. A walkover may be announced
  before the scheduled time and never implies a start.
- A partial capture retains previously observed matches and identities, including
  events no longer in the source window. It does not mark absent data refreshed.
  A touched event's old draw is dropped if that capture supplies no draw.
- Before any positive start/result observation, a reschedule or a new player
  pair is allowed for the same match identity. Afterwards a changed schedule,
  changed pair, result correction or return to a pre-start state fails the
  entire capture without replacing the usable ledger. Review source corrections
  separately rather than changing first-observed evidence. Score/tiebreak changes
  on terminal rows are also corrections. A prior observation is not a guarantee
  that the provider won't later correct its result.
- Forecast origins must follow their evidence. Use a separate private ledger for
  each rehearsal scenario and a disjoint historical ratings preload if desired.
  Recording an observation is not publishing a forecast receipt; the exporter
  requires a previous forecast and observed play/result evidence.
