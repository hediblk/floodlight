# Backtest data and engine contract

Version 1 covers domestic 90-minute match result (`1x2`), over/under 2.5 goals (`ou25`) and Asian handicap (`ah`) bets (`ENABLE_BACKTEST=1`, [ADR 0004](adr/0004-backtest-deployment-switch.md)).

## Season files (`site/data/backtest/<season>.json`)

Envelope: `version: 1`, `season`, `generated_at`, `calibration_version`, `columns`, `coverage`, `provenance`, `parity`. Every key in `columns` is an equal-length array:

| Column | Meaning |
| --- | --- |
| `id`, `home_id`, `away_id`, `matchday` | football-data.org IDs / round or null (never inferred from CSV order). |
| `comp`, `kickoff`, `home`, `away`, `home_key`, `away_key` | `PL/PD/BL1/SA/FL1`, ISO UTC kickoff, display names and normalized keys. |
| `forecast`, `at` | `replayed` or `published`; forecast origin strictly `< kickoff`. |
| `score`, `xg` | 90-minute `[home, away]` goals and descriptive Understat xG or null (never a selection condition). |
| `p`, `elo`, `exp` | Standalone forecast H/D/A triple, Elo triple (or null), pre-match expected goals (or null). |
| `stakes`, `rating_gap` | Pre-match Stakes boolean and home-minus-away rating gap, or null. |
| `prices` | Book-keyed `{pre, close}` raw decimal H/D/A triples or null (`avg, max, bet365, pinnacle, betfair, betfair_exchange, betfred, betvictor, bwin, paddypower, skybet, williamhill, ladbrokes, interwetten, 1xbet, betmgm`). No fallback between books or timings. Published rows allow closing prices only. |
| `o25` | Model chance of three goals or more. |
| `ou25_<book>_<pre\|close>` | Raw decimal `[over, under]` 2.5 prices or null, for `avg, max, bet365, pinnacle, betfair_exchange`. |
| `ah_<book>_<pre\|close>` | Raw decimal `[home, away]` handicap prices or null, for the same books. Never without a line. |
| `ah_line_<pre\|close>` | `[line, chance, risk]` or null. `line` is the home side's handicap in quarter goals, negative when it gives goals. `chance` is the home side's expected share won divided by `risk`, the expected share of the stake won or lost rather than returned. |

The over/under and handicap columns are optional, and a season leaves out any with no odds. Handicap columns are null on published rows, because forecast receipts hold no winning margins. A quote is dropped when its prices imply less than 97% (90% for `max`) or more than 125% in total: one of them is a typing error in the source.

## Engine (`site/assets/backtest-engine.js`)

Exports `decodeSeason`, `normalizeStrategy`, `runBacktest(filesOrRows, strategy, {bootstrap: 2000, seed: 7})`, `encodeStrategy`, `decodeStrategy` with zero DOM or network access.

- **Market:** `market` is `1x2` (default), `ou25` or `ah`. The last two accept only the five books above. `ah` has no published forecasts, and `ou25` no `team_side`.
- **Settlement:** Each bet's `share` is 1 won, 0.5 half won, 0 stake returned, −0.5 half lost or −1 lost. At a handicap it is twice the margin after the handicap, capped at ±1. Edge is `risk × (chance × price − 1)`, with `risk` 1 outside handicaps.
- **Selection & conditions:** `execution.book` defaults to `bet365`, `timing` to `pre`. `rule.pick`: `model_favourite` (`model`), `market_favourite` (`market`), `edge`, `disagreement`, or a side: `home`, `draw`, `away` for `1x2`, `over`, `under` for `ou25`, `home`, `away` for `ah`. The market favourite is the shortest price, or the side giving goals at a handicap. Conditions combine with AND (`>=, >, <=, <, ==, !=, between`); unknowns fail conditions. `gap` is model minus proportionally de-margined book prob; `xg_diff` is selection minus opponent expected goals (abs diff for draw, over and under); `rating_gap` reverses for away (abs diff likewise). `line` is the selection's own handicap (`ah` only); `elo_agrees` is `1x2` only.
- **Universe:** Competitions, seasons, team include/exclude IDs, venue, `team_side`, matchday range (`[1,38]` = unrestricted), months, UTC weekdays (`midweek` = Tue–Thu), `forecast` (default `replayed`).
- **Staking:** `flat`, `fraction`, `probability`, `edge`, `kelly`, `to_win`. Defaults: `unit=1`, `fraction=0.25` (Kelly) / `0.01` (fixed), `cap=0.03`, `daily_cap=1`, `trust=1`, `bankroll=100` (reset per season for fraction/Kelly). Commission defaults to 2% on positive net returns for `betfair_exchange`, 0 elsewhere. Pre-closing batches share origin-date starting bankroll; closing batches share match-day starting bankroll; unsettled bets never finance new stakes. Kelly is exact for half and whole lines and stakes about 7% under the exact share on quarter lines.
- **Outputs & parity:** Returns `{strategy, coverage, summary, periods, bets, bankroll, breakdowns}` with separate replay and published-receipt summaries for every season after the fixed 2015/16–2025/26 calibration window. ROI 95% intervals resample UTC match dates via Mulberry32 (linear 2.5/97.5 percentiles). Strike rates weigh each bet by `|share|`, so returned stakes drop out, and a returned stake neither ends nor extends a losing run. CLV is unweighted mean `entry/close - 1` (null for closing runs), counting handicaps only where the line did not move. Breakdowns group handicaps by `line_band` instead of `price_band`: −3 to 3 for giving or getting 0.25–0.5, 0.75–1.25 and 1.5 or more goals. `check_site.py` verifies all 36 Python `parity` presets (3 markets × 6 selectors × flat & quarter-Kelly at average pre-closing prices) to `1e-8`.
- **Availability & URL:** `backtest/index.json` lists `{version: 1, seasons: [...]}`. URL state is `#backtest/<encodeURIComponent(JSON.stringify(normalizedStrategy))>`. Runs in `backtest-worker.js`; disabled builds hide the tab and load neither worker nor data.

## Season comparisons

Each period gives its first and last season start years (`first`, `last`), forecast source, match count before checking prices, and summary. The three stable keys are `calibration` (replays only), `current_replayed` and `current_published`. The current year is the latest season with rows after calibration, across the entire input before filtering. For earlier seasons after calibration the keys include the year, such as `2026_replayed` and `2026_published`. A missing year contributes no row. With only calibration data, both current summaries are empty with null years and the table omits them.

The table distinguishes an unselected source or season, an unavailable source, and an available period with no matches. Choosing an older season never relabels it as the latest one. Worker comparisons and the market reference skip unused period summaries with `periods: false`. Daily balances reset each season and combine all profits on a UTC match date before adding them to the prior balance.

Run `node --test tests/backtest-periods.mjs` with Node 22.7+ to check season rollover, source and date filters, and daily balances offline.
