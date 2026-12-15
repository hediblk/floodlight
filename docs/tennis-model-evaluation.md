# Tennis v1: historical singles replay

**This is an offline estimate, not a published result.** On the 38,142 completed
ATP and WTA matches we could score in 2020–25, the fitted blend beat overall
Elo by 0.00472 log loss (paired weekly SE 0.00097). The test includes 10,462
qualifying matches. No bookmaker comparison or 2026 score is claimed.

| 2020–25 | Matches | Log loss | Brier | Accuracy |
| --- | ---: | ---: | ---: | ---: |
| Completed | 38,142 | .62679 | .21906 | 64.10% |
| ATP | 18,587 | .62480 | .21796 | 64.65% |
| WTA | 19,555 | .62868 | .22010 | 63.58% |
| Retired, reported separately | 1,101 | .73668 | .26865 | 51.04% |

Use the first player as listed by the feed. Exact ties earn half a correct
prediction. The 10-bin reliability table, counts and splits by surface, tour,
level, format, round, qualifying and prior experience are in the generated
`report.json`. For example, the .70–.80 bin averaged .7446 predicted and
.7558 observed (3,714 matches). With at least 20 previous matches **each**,
log loss was .62417 (28,465); the rest scored .63448 (9,677).

| Paired baseline | Matches | Model | Baseline | Model minus baseline ± 1 SE |
| --- | ---: | ---: | ---: | ---: |
| Coin | 38,142 | .62679 | .69315 | −.06636 ± .00288 |
| Overall Elo | 38,142 | .62679 | .63151 | −.00472 ± .00097 |
| Surface Elo | 38,142 | .62679 | .64689 | −.02010 ± .00123 |
| Uncalibrated 50/50 blend | 38,142 | .62679 | .62930 | −.00251 ± .00047 |
| Log ranking ratio | 25,727 | .61668 | .63195 | −.01527 ± .00197 |

SE clusters paired loss differences by ISO week of the UTC origin. Ranking
uses positive, unique pre-event ranks only, with a 2012–19 slope per tour.
The table is **not** the [plan's](tennis-plan-2026-12-10.md) tennis-data.co.uk
price sample: different coverage, qualifying, less warm-up history, actual
ESPN match dates and no price filter. No private season files are bundled.
With a separately verified closing-price join, `--market market-p1.json`
reads a map of match ID to no-margin first-player probability **after**
generating all forecasts. No price is a model input.

## Frozen configuration

[tennis-v1-db8eada3a6ad](../src/tennis/tennis_calibration.json) has separate
overall and surface ratings, starting at 1500, with K = 250/(n+5)^0.4 for
the player's prior count on that axis. Average the two Elo logits; apply
a zero-intercept calibration by format (equivalent to a separate ATP
best-of-five interaction). Swap players and the probabilities complement.
Fit by maximum likelihood on completed 2012–19 matches only, after ATP
2010–11 warm-up: ATP best-of-three .775012 (16,306 matches), ATP best-of-five
1.127884 (3,924), WTA .817088 (18,871). Ratings update on completed and
retired matches only. The artifact records its ordered training-input digest;
changing the data, slopes or parameters changes the model ID. Load it with
`Calibration.load(path)`; a bare `Ratings()` is for uncalibrated baselines or
rehearsals only.

All replay predictions for a UTC day are made **before** that day's updates.
The scheduled day stands in for completion day; delayed matches can make
this approximation optimistic. This is not a live availability timestamp.
Live `Ratings.fit` requires an observed `final_seen_at` strictly before
the origin. Never pass historical scheduled dates as observation times.

Main-draw sensitivity (39,095 tuning, 27,680 test matches), each variant
recalibrated on tuning years only:

| Variant | 2012–19 | 2020–25 |
| --- | ---: | ---: |
| Plan default | .60872 | .61689 |
| K numerator 200 | .60862 | .61684 |
| K numerator 300 | .60940 | .61755 |
| No retirement updates | .60917 | .61744 |
| Start debuting qualifiers at 1400 | .60872 | .61644 |

Keep the planned K: the tuning difference was 0.00010. There were only six
identified completed qualifying matches in the fitting window; the test-period
gain for lower starts is not a reason to select it on the test set.
**No Challengers** were supplied or enabled. The ablation still needs a
validated historical player-ID crosswalk; do not infer a zero effect.
The 2026 holdout is still sealed. A later explicit `--holdout-2026` run needs
a complete compatible dataset and a frozen `--calibration`; it rejects
`--fit` and `--sensitivity`.

## Reproducing the subset

ESPN is the source of identities, scheduled times, statuses and results.
Event attributes, match formats and ranking baseline use Jeff Sackmann's
ATP and WTA data via [the pinned archive](https://github.com/Aneeshers/tennis-sackmann-archive/tree/83733587353df8a41f2fd4f516147d5aa83f5a8d).
The adapted calibration data and ratings using that source are
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).

Crosswalk by tour, season, start within 14 days and at least three common
unordered player-name pairs covering at least half of **both** draws.
These retrospective fixture joins recover static descriptors, not winners,
scores or model features about the draw. For ranking, require a single rank
per normalized name. Exclude ambiguous joins. Where the season's mirror row
and `tournaments.csv` (the current format) disagree on surface, the mirror
wins and the event is reported as `metadata_surface_differs`. Skip
short-set Next Gen Finals and matches with missing round and no main-draw
corroboration, rather than assign a possible qualifier a best-of-five format.

1,756 of 1,983 tour-events linked. Of the 227 omissions, 167 occurred in
2020–25 (5 ATP including the 2021 Australian Open, 162 WTA). The output's
`coverage.unmatched` lists all omitted IDs. The covered events still exclude
1,118 results without usable format, 155 invalid results, 37 missing times,
527 walkovers, 3 defaults, 348 scheduled and 1 cancelled row across all years.
Thus neither tour nor WTA 125 coverage is complete. The source is mutable:
keep local caches and compare fingerprints before comparing future runs.

Place the mirror's `{tour}/{tour}_matches_{year}.csv` files directly in
`.cache/model/mirror/` for ATP 2010–26 and WTA 2012–26. To populate a separate
local ESPN cache once, with the same client and rate limit as ingestion:

```sh
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
python - <<'PY'
from pathlib import Path
from tennis.espn import Client
client = Client(Path(".cache/model"))
for tour, first in (("atp", 2010), ("wta", 2012)):
    for year in range(first, 2027):
        client.scoreboard(tour, str(year))
PY
```

Then run offline. The saved artifact never changes on normal scoring:

```sh
python -m tennis.history --cache .cache/model --mirror .cache/model/mirror \
  --out out/tennis/history.json
python -m tennis.evaluation out/tennis/history.json \
  --calibration src/tennis/tennis_calibration.json --out out/tennis/replay
```

To explicitly reproduce the fit and sensitivity study, use a fresh output
file. The fit refuses to overwrite an existing artifact:

```sh
python -m tennis.evaluation out/tennis/history.json \
  --fit out/tennis/reproduction.json --out out/tennis/study --sensitivity
cmp src/tennis/tennis_calibration.json out/tennis/reproduction.json
```

## Rating history for live forecasts

Live forecasts need every 2026 result, but the mirror stops on 25 May 2026.
`--through 2026` keeps mirror-linked events as above and adds events that
**start after** 25 May 2026 using `src/tennis/tournaments.csv` for surface and
format (`format_source: "tournaments.csv"` on the event). Older events that the
mirror doesn't link stay out: their current surface may be wrong for that season.

```sh
python -m tennis.history --cache .cache/model --mirror .cache/model/mirror \
  --through 2026 --out out/tennis-history.json
```

Checked on 15 December 2026 with the full table: the evaluation sample and the
calibration are unchanged (refit gives `tennis-v1-db8eada3a6ad` again, completed
log loss .62679). The 2026 history adds 7,335 eligible matches: 3,833 linked to
the mirror and 3,502 after it ends. Before the table was filled, only the four
majors and five January events had a format after May, so the ratings would have
missed most of the second half of 2026. WTA 125 events after May (no verified
surface) and the Next Gen Finals remain out.

The 2026 holdout is still sealed. It can now be run once with
`python -m tennis.evaluation out/tennis-history.json --holdout-2026
--calibration src/tennis/tennis_calibration.json --out out/tennis/holdout-2026`;
record the result here when it is.
