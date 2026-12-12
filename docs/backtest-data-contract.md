# Backtest data and engine contract

Version 1 covers domestic 90-minute 1X2 bets (`ENABLE_BACKTEST=1`, [ADR 0004](adr/0004-backtest-deployment-switch.md)).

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

## Engine (`site/assets/backtest-engine.js`)

Exports `decodeSeason`, `normalizeStrategy`, `runBacktest(filesOrRows, strategy, {bootstrap: 2000, seed: 7})`, `encodeStrategy`, `decodeStrategy` with zero DOM or network access.

- **Selection & conditions:** `execution.book` defaults to `bet365`, `timing` to `pre`. `rule.pick`: `model_favourite` (`model`), `market_favourite` (`market`), `edge`, `disagreement`, `home`, `draw`, `away`. Conditions combine with AND (`>=, >, <=, <, ==, !=, between`); unknowns fail conditions. `gap` is model minus proportionally de-margined book prob; `xg_diff` is selection minus opponent expected goals (abs diff for draw); `rating_gap` reverses for away (abs diff for draw).
- **Universe:** Competitions, seasons, team include/exclude IDs, venue, `team_side`, matchday range (`[1,38]` = unrestricted), months, UTC weekdays (`midweek` = Tue–Thu), `forecast` (default `replayed`).
- **Staking:** `flat`, `fraction`, `probability`, `edge`, `kelly`, `to_win`. Defaults: `unit=1`, `fraction=0.25` (Kelly) / `0.01` (fixed), `cap=0.03`, `daily_cap=1`, `trust=1`, `bankroll=100` (reset per season for fraction/Kelly). Commission defaults to 2% on positive net returns for `betfair_exchange`, 0 elsewhere. Pre-closing batches share origin-date starting bankroll; closing batches share match-day starting bankroll; unsettled bets never finance new stakes.
- **Outputs & parity:** Returns `{strategy, coverage, summary, periods, bets, bankroll, breakdowns}` with separate period summaries for calibration seasons (`2015/16–2025/26`), `2026/27` replays and `2026/27` published receipts. ROI 95% intervals resample UTC match dates via Mulberry32 (linear 2.5/97.5 percentiles). CLV is unweighted mean `entry/close - 1` (null for closing runs). `check_site.py` verifies all 12 Python `parity` presets (6 selectors × flat & quarter-Kelly at average pre-closing prices) to `1e-8`.
- **Availability & URL:** `backtest/index.json` lists `{version: 1, seasons: [...]}`. URL state is `#backtest/<encodeURIComponent(JSON.stringify(normalizedStrategy))>`. Runs in `backtest-worker.js`; disabled builds hide the tab and load neither worker nor data.
