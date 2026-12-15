# Tennis closing-price comparison

This step implements the comparison in [tennis plan, Task 8](tennis-plan-2026-12-10.md#8-market-scorecard-from-tennis-datacouk).
It reads the normalized singles results plus frozen published receipts and/or
walk-forward predictions. Prices are **evaluation only**, never a model feature.
There is no live odds service or paid poll.

## Source and rights

[tennis-data.co.uk](https://www.tennis-data.co.uk/alldata.php) is treated as
authorised for use and publication (plan decision U3, 10 December 2026), with
credit to the site. Floodlight is non-commercial (U2). The season files may
therefore be stored in the tennis state archive and the aggregate scorecard may
be published. Keep raw season files out of Git.

## Run

`--fetch YEAR` downloads both tours' season workbooks for that year from
tennis-data.co.uk (the links sit under a token path, read from `data.php` on each
run) and records the download completion time as the observation time. The
daily tennis refresh runs it for the current season. `--prices` still accepts a
local file with its download time.

Use a UTF-8 CSV with headers, or an XLSX workbook with the data on the active
sheet (optional `python -m pip install openpyxl`). Older XLS files need exporting
to CSV. Required columns: `Date` (UK day/month/year, ISO day or Excel date),
`Tournament`, `Winner`, `Loser`, `Comment`, plus `PSW/PSL` and/or `AvgW/AvgL`.
Use one snapshot per tour and season with the **actual file download time**.
For example, with local files instead of a download:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m tennis.market \
  --matches out/tennis/normalized.json \
  --prices atp "$ATP_OBSERVED_AT" "$ATP_FILE" \
  --prices wta "$WTA_OBSERVED_AT" "$WTA_FILE" \
  --published out/tennis/history/2027/tennis-forecasts/atp.json \
  --published out/tennis/history/2027/tennis-forecasts/wta.json \
  --replay out/tennis/replay.json --out out/tennis-market
```

Both forecast switches are optional. Omit them for a price-join audit before
a replay. The command takes the current input set each time; the archive is
not an implicit input. Repeat `--prices` for older seasons. Do not pass two
overlapping snapshots: every duplicate match is excluded rather than silently
picking the most favorable quote. Only rerun after updating source inputs;
nothing here dispatches the football refresh.

## Inclusion and identity

- Use completed matches only. Require the same tour, normalized tournament name,
  unordered pair of surnames and first initials, and tournament-local day ±1
  (UTC if no time zone). Remove accents and punctuation. Reject ambiguous
  candidates, duplicate price rows, winner disagreements, and snapshots
  observed before or at the match start. Never break a tie using who won.
- To handle sponsored tournament names or multi-part given names, pass
  `--aliases aliases.json` with reviewed name replacements keyed by event or
  player ID, e.g. `{"events":{"atp:154-2026":"Australian Open"},"players":{"atp:123":"Example J."}}`.
  Aliases change only comparison keys; they cannot force an ID match.
- Use both decimal Pinnacle prices when finite and greater than one; otherwise
  use both average prices. Never mix books across sides. Convert to implied
  probabilities by dividing each inverse price by their sum. Despite the
  closing-price label, no per-quote time is available. The file's observation
  timestamp is not a pre-match quote time.
- Published maps are keyed by match ID. Require `mode: "published"`, `players`,
  `event_id`, `generated_at`, `scheduled`, and `p: [p1,p2]`. Rehearsals, including
  all current rehearsal exports, do not count. A replay file supplies
  `predictions` with `id`, `player_ids`, `event_id`, `origin`, `scheduled_at`
  and `p`. Both must match the normalized event and player order, with origin
  strictly before both recorded and current start. No receipt is rewritten.

## Outputs

- `seasons/<tour>/`: unchanged local source files, keyed by SHA-256, with
  the observation timestamp from first import. A repeated identical snapshot
  does not advance the timestamp.
- `audit.json`: source hash, tour and observation time, each provider row's
  join outcome, source row ordinals, ambiguous candidate IDs and exclusions.
- `tennis_odds.json`: private rows in the plan's D1 column order by name
  (prices oriented to the normalized match). `market-p1.json`: private map
  from ID to the normalized first player's no-margin chance for evaluation.
- `tennis-scorecard.json`: aggregate model metrics for all accepted matches,
  separate published and replay sections with pooled, ATP and WTA results.
  The paired `comparison` is null in **both** sections until at least 300 unique
  published matches have eligible prices across the tours. Its model and
  market metrics use exactly the same subset; compare those, not the overall
  model value. Empty samples return null. Metrics are natural-log loss (floor
  1e-15), binary Brier and ten calibration bins for the lexicographically first
  player ID, independent of winner/loser ordering. No significance claims.

Only the aggregate file is for publication; the site has no tennis scorecard view
yet, so it stays in the tennis state until one exists. All paths default to
ignored `out/` storage. On failure, check the process exit status rather than
treating existing files as new. There is no new source of live predictions.

## Check

On 15 December 2026, `--fetch 2026` against the 2026 Australian Open joined 221 of
its 244 completed main-draw matches to a closing price. The rest are name
differences for the alias file; every unjoined row is listed in `audit.json`.
