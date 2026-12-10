# Tennis plan, 10 December 2026

This plan adds ATP and WTA singles forecasts to Floodlight: match chances, tournament odds from the draw, and player ratings. It is Task 4 of the [platform plan](platform-plan-2026-12-10.md#task-4-tennis). It covers sources, the model, evaluation, launch scope, the data shape and nine tasks, each sized for one agent session and one PR, in the style of the [feature plan](feature-plan-2026-10-14.md) and the [backtest plan](backtest-plan-2026-10-24.md).

Nothing here changes football forecasts, `calibrated_weights.json` or the football data contract. Every source and number below was checked on 10 December 2026. The measurement scripts were throwaway; Task 2 reproduces the numbers in the repository.

## Verdict

**Feasible for the Australian Open, with a free stack, but the first model will be clearly worse than the market.**

1. **Jeff Sackmann's `tennis_atp` and `tennis_wta` repositories are gone.** Both return 404 on GitHub, its API and the raw file URLs. Wayback captures show them live on 14 March 2026 and gone by 22 June 2026, and no reason has been published. Only `tennis_MatchChartingProject` remains. A third-party mirror ([Aneeshers/tennis-sackmann-archive](https://github.com/Aneeshers/tennis-sackmann-archive)) stops at 25 May 2026 and carries the same non-commercial licence. Sackmann's data can't be the base of a live product any more.
2. **ESPN is enough to launch on.** Its unofficial JSON has ATP tour-level singles back to at least 2010 and WTA back to at least 2012, WTA 125 events, qualifying from 2023, scheduled UTC times, courts, set and tiebreak scores, and separate retired and walkover statuses. It has no Challengers, no surface, no serve statistics and no bracket positions. ESPN's web bracket page does carry draw positions (checked on the 2026 Australian Open: 32 of 32 second-round pairs reproduced).
3. **Surface-blended Elo is the right first model, and the gap to the market is large.** On 51,000 tour-level matches from 2015 to 2025, a 50/50 blend of overall and surface Elo has a log loss of 0.618 (ATP) and 0.624 (WTA), against Pinnacle's 0.579 and 0.590. After a walk-forward calibration, the gap is about 0.037 (ATP) and 0.031 (WTA). Football's gap is 0.013. Elo adds nothing once Pinnacle's price is known.
4. **Lower-level results matter more than model shape.** In a ten-season ATP replay, adding qualifying matches cut tour-level log loss by 0.006, and adding Challengers cut a further 0.009. Most of Elo's overconfidence came from players with few tour matches. No free, legally usable Challenger source exists today; paid ones start at $40 a month.
5. **Evaluation odds exist, with conditions.** tennis-data.co.uk has closing-time prices for nearly every tour-level match since 2001 (ATP) and 2007 (WTA), but its terms limit use to private individuals. Pinnacle's prices are missing there since February 2026; the market average is a near-identical yardstick (0.001 log loss behind Pinnacle over 2015–2025). The Odds API, which the project already uses, covers 53 tennis tournaments (Slams, 1000s, 500s, Finals, some WTA 250s) and allows commercial display.

**Recommendation.** Launch publicly with the Australian Open draw on **Thursday 14 January 2027**, ATP and WTA singles, main draws and qualifying, tour level plus WTA 125. Rehearse behind a deployment switch from the first tour week (4 January). Use ESPN for results, schedules and draws, The Odds API for live prices, and tennis-data.co.uk offline only for evaluation. Leave Challengers, doubles and team events out at launch.

**What blocks monetisation.** Anything built on Sackmann's data (CC BY-NC-SA) or on tennis-data.co.uk (private use only). ESPN publishes no terms for its API; Floodlight already relies on it for football, and that risk is the same here. The official ATP and WTA sites forbid automated retrieval. The plan keeps the first two out of the published product.

## Sources

| Source | Coverage | History | Latency | Cost | Licence and terms | Use |
| --- | --- | --- | --- | --- | --- | --- |
| ESPN site API (`site.api.espn.com/apis/site/v2/sports/tennis/{atp,wta}/scoreboard`) | ATP and WTA tour level, Slams, Finals, Olympics, WTA 125; qualifying from 2023; no Challengers, ITF, United Cup or Davis Cup | ATP since at least 2010 (2,690 singles matches that year), WTA since at least 2012; `?dates=YYYY` returns a whole season (10–20 MB) | Draws appear a few days before play; today's feed holds live and finished matches; the 2026 ATP Finals final was complete on first fetch | Free | No published API terms; unofficial, same posture as football | **Primary**: results, schedule, courts, status, retirements, players |
| ESPN core API (`sports.core.api.espn.com/v2/sports/tennis/leagues/{atp,wta}/...`) | Event and competition records, athletes | Same | Same | Free | As above | Player birth date, hand, height |
| ESPN web bracket page (`espn.com/tennis/<event>/bracket/...`) | Draw positions (`bracketLocation`, `roundId`), seeds, scores | Checked on 2026 | Verify in the first tour week that it appears with the draw | Free | HTML page with embedded JSON; no published terms | **Draw positions**, one fetch per tournament per refresh |
| Sackmann `tennis_atp`, `tennis_wta` | Tour, qualifying, Challengers, Futures, serve stats, rankings | Was 1968 onward | Gone since mid-2026 | Free | CC BY-NC-SA 4.0 | No |
| Mirror `Aneeshers/tennis-sackmann-archive` | As above, to 25 May 2026 | Frozen | None | Free | CC BY-NC-SA 4.0 | Offline research only |
| Match Charting Project | 8,014 men's and 4,425 women's charted matches, shot by shot | Updated 9 December 2026 | Crowdsourced | Free | CC BY-NC-SA 4.0 | No |
| [tennis-data.co.uk](https://www.tennis-data.co.uk/alldata.php) | Tour-level results with Bet365, Pinnacle (to January 2026), market average and maximum, Betfair exchange (from 2025); surface, series, best-of, retirements | ATP 2000 (odds from 2001), WTA 2007 | Updated to 22 November 2026; "most recent [odds] before play starts" | Free | "Intended for private individuals only, NOT commercial or data training products using automated bots/scrapers/AI"; the owner keeps copyright; download links carry a token path | **Offline evaluation only** until the owner gives publication permission |
| [The Odds API](https://the-odds-api.com/) | 26 ATP and 27 WTA keys: Slams, 1000s, 500s, Finals, some WTA 250s; no ATP 250s, no Challengers, no outrights; `eu` includes Pinnacle | Paid plans only for history (from 2020) | Live, with observation time | 1 credit per tournament per poll; 500 free a month (117 used by 10 December); $30 a month for 20,000 | Display, storage and commercial use allowed; no reselling as a raw feed | **Live price archive** for the market comparison |
| ATP and WTA official sites | Everything, including Challengers | Full | Live | Free to view | ATP bans "systematic retrieval of data ... including ... scores, statistics" and gambling uses; WTA bans automated access and harvesting | No |
| api-tennis.com | ATP, WTA, Challenger, ITF, qualifying draws, live odds | Not stated | Live | $40 a month after a 14-day trial | Licence for public display not stated | Candidate for Challengers (decision U4) |
| Goalserve | ATP, WTA, Challenger, ITF | Not confirmed | Live | $150 a month or $1,200 a year | Not stated | No |
| Sportradar, Enetpulse | Everything | Full | Live | Enterprise quotes | B2B contracts | No |
| Sofascore, Flashscore, OddsPortal | Everything | Full | Live | Free to view | Scraping forbidden or restricted | No |

**What non-commercial means here.** CC BY-NC-SA allows use "not primarily intended for or directed towards commercial advantage or monetary compensation". A free site with no ads, no paid tier, no affiliate betting links and no data sales is non-commercial. Ads, subscriptions, a paid Ask, sponsorship or affiliate links would make it commercial. ShareAlike also binds adaptations: ratings computed from the data and published would arguably be adapted material, so they would have to carry the same licence. With the repositories gone and the mirror frozen, the question matters only for offline research, which is what this plan limits it to.

**Calendar.** United Cup runs 1–10 January (ESPN doesn't cover it). Brisbane, Hong Kong and Auckland start the week of 4 January, Adelaide and Hobart the week of 11 January. Australian Open qualifying starts 10 or 11 January (sources differ), the draw ceremony is Thursday 14 January, the main draw starts Sunday 17 January, and the finals are 30 and 31 January.

## Model

### Published evidence

- **Kovalchik (2016)**, "Searching for the GOAT of tennis win prediction" (JQAS 12(3)), compared eleven pre-match models on 2014 ATP matches. Elo variants were the best of the models that use results only; the bookmaker consensus beat all of them. It also documents FiveThirtyEight's K-factor, `K = 250 / (n + 5)^0.4` for a player's `n` previous matches.
- **Surface blends.** Tennis Abstract's Elo averages overall and surface ratings 50/50, an empirical choice rather than a derived one.
- **Weighted Elo** (Angelini, Candila and De Angelis, EJOR 2022) scales each update by the scoreline and reports better forecasts than standard Elo on more than 60,000 matches. I couldn't check its tables.
- **Serve and return point models** (Barnett and Clarke 2005, Klaassen and Magnus 2003, Newton and Keller 2005) turn serve-point probabilities into game, set and match chances, and handle best-of-3 against best-of-5 by construction. Ingram (2019, JQAS) reports a point-based hierarchical model at 0.592 log loss on 2014 ATP matches (an unverified secondary figure). These models need serve statistics, which only Sackmann's files had.
- **Machine learning** doesn't beat the bookmakers on tennis in the studies found (Wilkens 2021, J. Sports Analytics, from secondary summaries). Positive returns reported in theses and papers (Sipko 2015, Angelini 2022) are in-sample or small.

### Measured here

Elo was replayed over every tour-level match in tennis-data.co.uk (ATP from 2000, WTA from 2007; walkovers skipped), with `K = 250/(n+5)^0.4`, separate hard, clay and grass ratings, and 1,500 for a new player. Scores are on completed matches with Pinnacle prices, 2015–2025.

| Model | ATP log loss | WTA log loss | ATP accuracy | WTA accuracy |
| --- | --- | --- | --- | --- |
| Overall Elo | 0.6235 | 0.6265 | 65.1% | 65.0% |
| Surface Elo only | 0.6321 | 0.6394 | 64.8% | 63.7% |
| 50/50 rating blend | **0.6182** | **0.6242** | 65.6% | 65.0% |
| Bet365, de-margined | 0.5806 | 0.5908 | 67.5% | 66.2% |
| Market average, de-margined | 0.5800 | 0.5905 | 68.8% | 67.7% |
| Pinnacle, de-margined | 0.5791 | 0.5897 | 68.6% | 67.6% |
| Matches | 26,394 | 24,586 | | |

- **The blend wins.** It beats overall Elo by 0.0053 (standard error 0.0009) on the ATP and 0.0023 (0.0009) on the WTA, and surface-only Elo by about 0.014 on both. Fitted as two free logits, the weights come out near equal (ATP 0.42 overall, 0.36 surface).
- **Elo is overconfident.** Matches it gave 75% went the favourite's way 70% of the time; at 85%, 78%. A temperature fitted on 2012–2019 (logit times 0.84 ATP, 0.82 WTA) cuts 2020–2025 log loss from 0.6290 to 0.6234 (ATP) and from 0.6206 to 0.6176 (WTA). Pinnacle scores 0.5848 and 0.5850 on the same matches.
- **Best of five needs its own slope.** On 5,210 men's best-of-five matches, the textbook conversion (solve for the set probability, then play five sets) made log loss worse by 0.0060 (0.0017), because raw Elo is already overconfident. A fitted extra slope works: logit times 0.77 in best of three and 1.10 in best of five. Pinnacle scores 0.491 on those matches, so the market sees the longer format clearly.
- **The gap is steady.** By test year it runs from +0.032 to +0.048 on the ATP and +0.027 to +0.033 on the WTA. In 2026, without Pinnacle, the uncalibrated Elo blend scores 0.629 (ATP) and 0.611 (WTA) against the market average's 0.594 and 0.573.
- **Elo adds nothing to the market.** A logistic fit on both logits gives Pinnacle a weight of 1.12 and Elo −0.05.
- **Lower levels help most.** Using the Sackmann mirror for an ATP-only ablation (Elo blend, temperature fitted on 2012–2019, 14,422 completed tour-level matches in 2020–2025):

| Ratings trained on | Log loss | Fitted temperature |
| --- | --- | --- |
| Tour level only | 0.6197 | 0.855 |
| Plus qualifying | 0.6138 | 0.916 |
| Plus qualifying and Challengers | 0.6045 | 0.976 |

With Challengers, Elo is almost calibrated as it stands. ESPN gives qualifying from 2023, so the launch model sits between the first two rows.

- **Retirements** are 3.0% of priced matches. Including them raises both model and market log loss by about 0.005.

### First model

1. **Ratings.** Elo per tour with `K = 250/(n+5)^0.4`, one overall and one surface rating per player (hard, clay, grass; carpet and indoor counted as hard), averaged 50/50 for the match probability. Train on main-draw and qualifying matches. Update on completed and retired matches; skip walkovers. Task 2 tests a lower starting rating for qualifiers and the retirement rule.
2. **Match probability.** `logit p = a_tour × logit(p_elo) + b × [best of 5] × logit(p_elo)`, with `a` and `b` fitted once on 2012–2019 and saved in a versioned artifact, `tennis_calibration.json`, in the style of `calibrated_weights.json`. Forecasts load it and never refit silently.
3. **Tournament odds.** A knockout draw has an exact solution, so no Monte Carlo is needed. The chance that player `i` wins round `r` is the chance `i` won round `r − 1`, times the sum, over each possible opponent `j` from the facing half of that section, of `j`'s chance of reaching round `r` times `p(i beats j)`. A 128-player draw takes milliseconds and has no sampling noise. Ratings are frozen at the forecast origin, so later rounds use the same ratings as earlier ones.
4. **Unknown slots.** An open qualifier or lucky-loser slot takes the chance-weighted mix of the players still alive in its qualifying section. Once filled, it takes that player. A bye is a walkover. A withdrawal after the draw takes the replacement from the feed.
5. **Round robin.** The ATP and WTA Finals' groups are 4-player round robins with tie-breaks on sets and games. They need a small simulation (fixed seed) rather than the bracket recursion. This can follow launch, since the Finals are in November.

**Not in the first model:** weighted Elo, point models (no serve statistics), Glicko, form or fatigue terms, and market blending. Weighted Elo is the cheapest follow-up because ESPN has every set score.

## Evaluation

The protocol follows AGENTS.md: walk-forward, no leakage, log loss first, market as the yardstick.

- **Origins.** A replayed match forecast is made at 00:00 UTC on its scheduled date, from results completed before that date. ESPN's scheduled times come from the order of play, so a player's same-day earlier match (after rain) is never an input. A live forecast's origin is the refresh time, and only results whose final status that refresh has observed are used.
- **Result availability.** Replays treat a result as available at the end of its match date. That is an approximation, recorded in each report.
- **Seasons.** Tune K, the starting rating, the blend and the temperature on 2012–2019. Test on 2020–2025. Keep 2026 sealed until the model is frozen, then report it once. 2020 has about half a season.
- **Metrics.** Match log loss first, then Brier and a ten-bin calibration table, then accuracy. Split by tour, surface, level, round, best of 3 or 5, and established players (20 or more prior matches each) against newcomers. Completed matches are the headline; retirements are reported separately; walkovers are excluded.
- **Baselines.** A coin flip (0.6931), a logistic on log ranking difference fitted on the tuning years, overall Elo, surface Elo, and the de-margined market: Pinnacle where present, the market average otherwise. Standard errors come from paired differences, clustered by tournament week.
- **Prices.** tennis-data.co.uk odds are the latest before play, so they serve as closing prices, but they carry no timestamp. They are a yardstick only and never an input. Live comparisons use The Odds API archive, with each quote observed before both the forecast origin and the scheduled start.
- **Tournaments.** For each draw from 2023 to 2026, forecast at the draw (before round 1) and at the start of each day. Score the winner's log loss over the whole field, and Brier summed over reach-round events, against a seed-only baseline and overall Elo. Show calibration of title chances in bins. There is no market yardstick for winners, because neither The Odds API nor tennis-data.co.uk has outrights; say so, as the football roadmap does for titles.
- **Joins.** tennis-data.co.uk names ("Djokovic N.") are joined to ESPN players ("Novak Djokovic") by surname, first initial, tournament and date window. Report unmatched rows and never drop them silently.
- **Live receipts.** The last forecast published before ESPN first shows a match in progress is frozen as its receipt and never edited. The tennis scorecard reports published receipts and replays separately, as football does, and adds a market comparison once 300 matches have eligible archived quotes.

## Scope and launch

| Part | Launch | Later |
| --- | --- | --- |
| ATP and WTA singles, tour level (250 and up), Slams | Yes | |
| WTA 125 | Ratings and pages; ESPN covers them | |
| Qualifying | Ratings, and match forecasts where ESPN lists the matches; main-draw qualifier slots are mixed as above | |
| ATP and WTA Finals | Match forecasts | Group tables and title odds (round robin) |
| Challengers, ITF | No; no usable source | Decision U4 |
| Doubles, mixed | No | |
| United Cup, Davis Cup, Billie Jean King Cup, Laver Cup | No; ESPN lacks them and they are team events | |
| Live in-match win probability | No | Parked, as for football |

**Launch date.** The first tour week (4 January) arrives with the holidays in between, the platform's Task 2 not yet built, and no rehearsal. The Australian Open gives ten more days, a draw ceremony that suits a launch, and the year's first big audience. Launch publicly on **Thursday 14 January**, when the draw is made, with forecasts live for every main-draw match from Sunday 17 January. Run the same pipeline behind `ENABLE_TENNIS` from 4 January on Brisbane, Hong Kong, Auckland, Adelaide and Hobart and on Australian Open qualifying. That week tests the bracket fetch, cadence, receipts and failure handling on real draws.

## Data shape

### Published files

Per tournament, not per match, under `site/data/tennis/`:

| Path | Contents |
| --- | --- |
| `index.json` | `generated_at` and per tour the current, upcoming and recent tournaments: `id, slug, name, level, surface, start, end, status, file, generated_at` |
| `events/<season>/<tour>-<slug>.json` | One file per tournament: metadata (`id, tour, name, level, surface, best_of, draw_size, start, end`); `draw` (rounds, slots, seeds, entry codes Q, WC, LL, PR); `matches` (`id, round, slot, scheduled, court, status, players, score, winner, retired`); current match chances with origin; `reach`, each player's chance of winning each round; `history`, the title and reach chances at each daily origin; qualifying in the same file |
| `players-<tour>.json` | Every rated player: ESPN id, name, three-letter country code, rank, overall and surface ratings, matches played, last match date; weekly rating history for the top 300 |
| `history/<season>/tennis-forecasts/<tour>.json` | Receipts keyed by match id: `scheduled, generated_at, p`, copied at published precision, append-only |
| `tennis-scorecard.json` | Log loss, Brier and calibration by tour, published and replayed, and the market comparison when eligible |

ESPN's ATP and WTA tour calendars hold about 61 and 97 events a season, so the tennis data adds about 160 files a season plus five shared files. The site has 1,056 files today. Ten seasons of tennis stay far below the 20,000-file free cap, and Workers Paid raises it to 100,000. A season's largest file, a Slam with qualifying (about 240 matches), should stay under 200 KB.

Each family gets a schema mapping, validator checks and a row in the [site data contract](site-data-contract.md), as football's do. A failed tournament refresh keeps its previous file and `generated_at`.

### State and tables

Raw ESPN payloads are cached under `.cache/` and never committed. Normalised state (matches by tour and year, the tournament metadata, players, receipts and the odds archive) goes in the store that platform Task 2 lands, as files pulled before a run and pushed after it. The queryable `tennis_` tables in D1, added by migration:

```sql
CREATE TABLE tennis_players (
  player_id TEXT PRIMARY KEY, tour TEXT NOT NULL, name TEXT NOT NULL,
  country TEXT, hand TEXT, born TEXT, height_cm REAL, updated_at TEXT NOT NULL);
CREATE TABLE tennis_events (
  event_id TEXT PRIMARY KEY, tour TEXT NOT NULL, season INTEGER NOT NULL, name TEXT NOT NULL,
  level TEXT NOT NULL, surface TEXT NOT NULL, best_of INTEGER NOT NULL, draw_size INTEGER,
  start_date TEXT NOT NULL, end_date TEXT, tz TEXT);
CREATE TABLE tennis_matches (
  match_id TEXT PRIMARY KEY, event_id TEXT NOT NULL, round TEXT NOT NULL, slot INTEGER,
  scheduled_at TEXT, court TEXT, p1 TEXT, p2 TEXT, status TEXT NOT NULL, winner TEXT,
  score TEXT, retired INTEGER NOT NULL DEFAULT 0, final_seen_at TEXT);
CREATE TABLE tennis_ratings (
  player_id TEXT NOT NULL, as_of TEXT NOT NULL, overall REAL NOT NULL, hard REAL,
  clay REAL, grass REAL, n INTEGER NOT NULL, PRIMARY KEY (player_id, as_of));
CREATE TABLE tennis_receipts (
  match_id TEXT PRIMARY KEY, generated_at TEXT NOT NULL, p1_win REAL NOT NULL, model TEXT NOT NULL);
CREATE TABLE tennis_odds (
  match_id TEXT NOT NULL, book TEXT NOT NULL, observed_at TEXT NOT NULL,
  price1 REAL NOT NULL, price2 REAL NOT NULL, PRIMARY KEY (match_id, book, observed_at));
CREATE TABLE tennis_runs (
  run_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL,
  events TEXT);
```

`tennis_ratings` keeps one row per player per Monday plus the latest, not one per match, to stay small. `tennis_events.tz` lets the cron Worker find local play hours.

### Refresh and cron

- **Workflow.** `tennis.yml`, its own `tennis-refresh` concurrency group, dispatched by the `floodlight-cron` Worker. A run fetches the scoreboards and brackets of active events (a few requests), updates ratings from new finals, recomputes draws, writes the changed tournament files, validates the full dataset, runs the browser check, pushes state and deploys. Target: under five minutes.
- **Deploys.** Football and tennis deploy the same Worker. Each deploy must carry both sports' latest files, so both pull the full published state before deploying and share one `site-deploy` concurrency group, while their refreshes stay separate.
- **Cadence.** One cron trigger every 30 minutes. The Worker reads the tennis calendar and dispatches when:
  - a Slam or 1000 is in play: every hour from 08:00 to 24:00 local time;
  - another tour event is in play: every 3 hours in the same window;
  - otherwise: once a day at 06:00 UTC.

  For Melbourne (UTC+11), that is 21:00 to 13:00 UTC, about 17 runs a day for two weeks.
- **Actions minutes** are free for a public repository; 17 five-minute runs a day is about 85 minutes.
- **Prices.** During Slam and 1000 weeks, The Odds API is polled twice a day per active key (one credit each). The Australian Open needs about 60 credits, a full season about 800. That plus football's ~350 a month exceeds the free 500 in big months (decision U5).

### Site

DESIGN.md's scoreboard rules apply unchanged: amber as the single lit accent, red for elimination and misses, green for calls, mono numbers, legend-cut frames, ruled boards, bulbs for chances, no new hues and no new motion.

- **Navigation.** A Football · Tennis switch beside the logo (decision U6). Tennis has its own section tabs: Tournaments, Matches, Players and Model, under `#tennis/...` routes.
- **Tournament page.** The hero is the favourite's title chance at poster scale, with surface, level and dates as dim captions. A ruled "Title odds" board lists player, seed, country code, rating, and reach-round chances as hairline meters. The draw view reuses the Champions League bracket's ruled cells, split into eighths for 128-player draws, with a section strip to move between them. Each match shows two bulbs whose brightness is the chance and a ruled box on the winner. Below that, a race chart of title chances by day uses solid amber, `--series-2` and `--series-3` lines for the top three, with end labels.
- **Matches.** The football day strip and fixture rows, with two bulbs instead of three. Rows show the court, the scheduled time in UTC, and Called or Missed lamps after the result.
- **Player page.** Overall and surface ratings, rank, a weekly rating line, recent results as a call strip, and the next match.
- **No flags.** Country flags would add hues. Use three-letter country codes as text, the way Champions League clubs from outside the five leagues already show theirs.
- **Phones.** The bracket scrolls inside its frame at 375 px, and the board collapses its meters to the title column.

**Later, not tasks here.** Ask reads the same tennis files once tennis tools are added. Social cards can reuse the download-card frames for "Title odds" and "Day's calls".

## Rules for every task

Read `AGENTS.md`, `DESIGN.md`, the [site data contract](site-data-contract.md), ADRs 0001, 0002 and 0006, the [platform plan](platform-plan-2026-12-10.md) and the feature plan's [rules for every task](feature-plan-2026-10-14.md#rules-for-every-task). In addition:

- **New package.** Tennis code lives in `packages/tennis/` with its own README and CLI (`tennis-forecast`). It shares nothing with `standing_prediction` beyond small utilities, and never changes football outputs.
- **Product sources.** ESPN and The Odds API only. tennis-data.co.uk and the Sackmann mirror stay in offline evaluation and research. Nothing derived from them row by row is published until decisions U2 and U3 say otherwise.
- **No leakage.** The origin, result-availability and quote rules in [Evaluation](#evaluation) apply to replays and live runs alike.
- **Request volume.** At most one request per second to ESPN. Fetch a finished match's detail once. Cache raw payloads under `.cache/`.
- **Calibration.** `tennis_calibration.json` changes only in an explicit calibration task with its evaluation report.

## Overview

| Task | Wave | Depends on | Size | Suggested agent | Target | Status |
| --- | --- | --- | --- | --- | --- | --- |
| 1. ESPN ingestion, history and tournament metadata | A | none | L | Codex | 15 Dec | Pending |
| 2. Elo ratings and walk-forward evaluation | A | 1 for ESPN data; can start on the replay above | L | Claude | 18 Dec | Pending |
| 3. Draw engine and tournament forecasts | B | 1, 2 (rating interface) | M | Codex | 22 Dec | Pending |
| 4. Exporter, contract and receipts | B | 2, 3 | M | Claude | 23 Dec | Pending |
| 5. Tennis views: tournaments and matches | B | this plan's data shape, then 4 | L | Codex | 30 Dec | Pending |
| 6. Refresh workflow and cron cadence | C | platform Task 2, 4 | M | Claude | 2 Jan | Pending |
| 7. Player pages | C | 4, 5 | M | Codex | 12 Jan | Pending |
| 8. Tennis odds archive and market scorecard | C | 6, U5 | S | Claude | archive from 4 Jan | Pending |
| 9. Model page, ADR and docs | C | 2, 3 | S | Claude | 12 Jan | Pending |

**Critical path:** 1 → 2 → 3 → 4 → 6 → rehearsal from 4 January → launch on 14 January. Task 5 runs beside 2–4 against a fixture in this plan's shape. Platform Task 2 must merge by 28 December. If it slips, tennis temporarily commits its state to git as football does today, and only the cron Worker piece is pulled forward, since GitHub's `schedule` runs 6–10 hours late and can't drive hourly refreshes. Splitting Task 2 so the cron Worker lands first removes that risk.

Tasks 7, 8 and 9 can land in the launch week or just after without moving the launch.

## Tasks

### 1. ESPN ingestion, history and tournament metadata

`packages/tennis/` with an ESPN client (scoreboards by date and season, core athlete records, the web bracket page), normalised to one match table per tour and season. Backfill ATP 2010–2026 and WTA 2012–2026.

- **Tournament metadata.** `packages/tennis/tournaments.csv`, keyed by ESPN tournament id (stable across seasons, e.g. 154 for the Australian Open): level, surface, best of, draw size and time zone. Hand-maintained from public facts, about 200 rows. Cross-check surfaces offline against tennis-data.co.uk and list mismatches.
- **Identity.** ESPN athlete ids; birth date, hand and height from the core API, fetched once per player.
- **Statuses.** Final, retired, walkover and defaulted are distinct; suspended matches are not results.
- **Brackets.** Parse `bracketLocation` and `roundId` from the bracket page. Check that round-one pairs reproduce round two for every 2025–2026 draw and report any that don't.
- **Coverage report.** `docs/tennis-coverage.md`: matches per tour, season and level against tennis-data.co.uk's counts, qualifying coverage by year, and unmatched events.

### 2. Elo ratings and walk-forward evaluation

The rating engine and the calibration artifact.

- Ratings as in [First model](#first-model). Test the starting rating for qualifiers, retirement handling and the K constant on 2012–2019. Report each choice's held-out effect on 2020–2025.
- Fit the temperature and best-of-5 slope on 2012–2019, save `tennis_calibration.json` with a version id, and add frozen numerical baselines in the style of [numerical protection](numerical-protection.md).
- Score against tennis-data.co.uk prices offline, with the join report. Then score 2026 once.
- Report: `docs/tennis-model-evaluation.md`, with this plan's tables reproduced from ESPN data and the difference from the tennis-data.co.uk replay explained.

### 3. Draw engine and tournament forecasts

The exact round-reach recursion, qualifier and lucky-loser mixing, byes, withdrawals and retirements mid-draw. Daily origins. Tournament replays for 2023–2026 draws with the metrics in [Evaluation](#evaluation). Round-robin groups for the Finals are out of scope here. Output: reach tables per player and round, checked to sum to one per round.

### 4. Exporter, contract and receipts

`scripts/build_tennis_data.py` writes the files in [Published files](#published-files). It adds the schema mappings, validator checks and contract rows; receipts frozen at the last refresh before a match starts and never rewritten; and in-file daily history. A failed tournament keeps its previous file and timestamp. `ENABLE_TENNIS` switches the export and the views, as `ENABLE_BACKTEST` does ([ADR 0004](adr/0004-backtest-deployment-switch.md)).

### 5. Tennis views: tournaments and matches

The sport switch, the tournament page (hero, title-odds board, bracket by section, race chart) and the Matches day view, as in [Site](#site). Routes go in `routes()` in `scripts/check_site.py`, with a synthetic fixture so browser checks run before real data exists. Update `DESIGN.md` for the two-bulb match row, the sectioned bracket and the sport switch. The site title and copy stop saying "football" where they mean the site.

### 6. Refresh workflow and cron cadence

`tennis.yml` with its concurrency group, the shared `site-deploy` group for both sports, pull and push through platform Task 2's script, and the event-aware dispatch rule in `floodlight-cron`. A failed ESPN fetch keeps the previous data. Record trigger-to-start delays and run times during the rehearsal week in this plan.

### 7. Player pages

`#tennis/players` (ranking by rating per tour, with surface toggles) and `#tennis/players/<id>` as in [Site](#site). Weekly rating history from `players-<tour>.json`.

### 8. Tennis odds archive and market scorecard

Extend `scripts/archive_odds.py` (or a tennis sibling) to poll active tennis keys, `h2h`, region `eu`, keeping raw prices, bookmaker and observation time. Match quotes to ESPN matches by player names and start time; list unmatched quotes. `tennis-scorecard.json` adds the market comparison once 300 completed matches have eligible quotes.

### 9. Model page, ADR and docs

A Tennis section on the Model page: how ratings, surfaces, best of five and draws work, and the measured gap to the market, stated plainly. An ADR records the sources, the licence boundary and the deployment switch. Update `README.md`, `CONTEXT.md` (player rating, draw, reach chance, receipt), the data README and this plan's statuses.

## Decisions for the user

| | Decision | Options | Recommendation |
| --- | --- | --- | --- |
| U1 | Launch date | First tour week (4 January); Australian Open draw (14 January) | Australian Open draw, with a hidden rehearsal from 4 January |
| U2 | Commercial posture | Stay non-commercial; keep the option to monetise | Keep the option open: publish only from ESPN and The Odds API, keep Sackmann and tennis-data.co.uk offline, and budget for a licensed feed before any revenue |
| U3 | tennis-data.co.uk | Use offline only; ask the owner for publication permission, as was done for football-data.co.uk | Ask now. Until then, the site's market comparison uses only the Odds API archive. |
| U4 | Challengers | Leave out; trial api-tennis.com ($40 a month) after the Australian Open | Leave out at launch. Run the 14-day trial in February, measure the log-loss gain on our own replay (0.009 to 0.015 expected) and get its display licence in writing before paying. |
| U5 | Odds API credits | Stay on the free 500 and poll tennis once a day; $30 a month for 20,000 | $30 a month from January. Football already uses about 350 credits a month. |
| U6 | Navigation | Football · Tennis switch beside the logo; one Tennis tab among the football tabs | The switch. Tennis has its own tabs, and the football tabs don't mean anything for tennis. |
| U7 | WTA 125 and qualifying on the site | Ratings only; ratings and pages | Ratings and pages. ESPN gives them free, and qualifying matches are what the first days of a Slam are made of. |
| U8 | ESPN's bracket page | Use it; do without draws until a paid source | Use it: one fetch per active tournament per refresh, cached. If it changes shape, tournament odds hide and match forecasts carry on. |
