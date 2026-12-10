# Floodlight: football forecasts

**[Open Floodlight →](https://floodlightstats.com/)**

Floodlight is a website with forecasts for the Premier League, La Liga, Bundesliga, Serie A, Ligue 1 and the Champions League, refreshed every night at 01:00 UTC.

- **Home:** the week across all six competitions: the biggest upset, each race's leader, results the chances disagreed with, late goals, the games that matter next, the power ranking and strength map, the Champions League run-in and the forecasts' record. It opens the site.
- **Tables:** each club's chance of finishing in every place, with title, top-four and relegation odds and a chart of how they have moved this season. The Champions League page covers the league phase and the knockout bracket.
- **Matches:** each day's fixtures with home, draw and away probabilities and likeliest scores, what's at stake in each game (title, top four and relegation; in the Champions League, the top eight, the top 24 and the trophy), and whether the model called past results.
- **Clubs:** a strength ranking of every club in the five leagues and the Champions League on one European scale, with weekly movement and a profile per club.
- **What if:** pick any two clubs, as in a game's team-select screen, and get the model's forecast for a single game at either ground or on neutral ground, a two-leg tie (optionally after a first-leg score) or a final, with likeliest scores, a score grid and who goes through. Sliders nudge each club's attack and defence, home advantage and the shootout; any change marks the result as modified.
- **Backtest:** optionally configure and compare named historical 1X2 strategies, with calibration and current-season reporting, bankroll paths, uncertainty and coverage; enabled by the deployment switch below.
- **Model:** how the forecasts and ratings are made.

This repository holds both the site (`site/`, see [Website](#website)) and the model behind it (`src/standing_prediction` and `packages/`). The rest of this README describes the model.

The [project opportunities research](docs/project-opportunities-2026-10-19.md) explores additional features, model experiments, data sources and UI ideas, separately from the implementation roadmap.

## The model

![La Liga final-position probability heatmap](docs/laliga-forecast.png)

*La Liga 2026/27, generated October 11, 2026: 73 completed fixtures, 10,000 simulations, calibrated weights, no odds.*

The model estimates every team's final league-position probabilities. It rates each team from past results, forecasts every remaining match, then plays out the rest of the season thousands of times and counts where each team finishes.

The code lives in `src/standing_prediction`; the CLI, notebook and website all call the same pipeline.

## How it works

```mermaid
flowchart LR
    subgraph Inputs
        FD[football-data.org<br/>standings, results, fixtures]
        HIST[football-data.co.uk<br/>2 prior seasons]
        US[Understat archive + ESPN<br/>match xG]
        ODDS[The Odds API<br/>optional 1X2 odds]
    end

    subgraph Model
        DC[Dixon–Coles goal model]
        XG[xG strengths]
        ELO[Elo ratings]
        BLEND[Log-space blend]
        SIM[Monte Carlo season simulation]
    end

    subgraph Outputs
        POS[Position probabilities]
        SUM[Season summary]
        MATCH[Match forecasts]
        RAT[Club ratings]
    end

    FD --> DC
    HIST --> DC
    FD --> ELO
    HIST --> ELO
    US --> XG
    XG --> DC
    DC --> BLEND
    ELO --> BLEND
    ODDS --> BLEND
    BLEND --> SIM
    DC --> SIM
    SIM --> POS
    SIM --> SUM
    BLEND --> MATCH
    DC --> RAT
```

1. **Rate teams.** A Dixon–Coles model fits each team's attack and defence from goals, weighting recent matches more (daily decay `xi = 0.003`) and correcting for low scores. Attack and defence are then blended with the same ratings fitted to xG. An Elo model rates teams from results alone.
2. **Forecast matches.** Each model gives home/draw/away probabilities. They are combined as a weighted geometric mean (a blend in log space) with fixed weights.
3. **Simulate.** For every remaining fixture, draw a result from the blended probabilities and a scoreline from the goal model within that result. Update points and goals, rank with the league's tie-breakers (La Liga uses head-to-head), repeat 10,000 times.

## Components

```mermaid
classDiagram
    class DixonColesModel {
        intercept
        home_advantage
        attack per team
        defense per team
        rho
        expected_goals(home, away)
        score_matrix(home, away)
        match_outcome_probs(home, away)
    }
    class XgStrengths {
        attack per team
        defense per team
    }
    class EloModel {
        ratings per team
        k_factor = 30
        home_advantage = 55
        predict_probs(home, away)
    }
    class Odds {
        p_home
        p_draw
        p_away
    }
    class blend_probabilities {
        weights
        p_home, p_draw, p_away
    }
    class FixtureSimulationSpec {
        home, away
        p_home_win, p_draw, p_away_win
        score_probs_by_outcome
    }
    class simulate_season_scores {
        n_sim
        seed
        tie-break rules
    }
    class Forecast {
        probabilities
        summary
        standings
        metadata
    }

    XgStrengths --> DixonColesModel : blended into
    DixonColesModel --> blend_probabilities : 1X2
    EloModel --> blend_probabilities : 1X2
    Odds --> blend_probabilities : 1X2 (optional)
    blend_probabilities --> FixtureSimulationSpec : outcome probs
    DixonColesModel --> FixtureSimulationSpec : scorelines
    FixtureSimulationSpec --> simulate_season_scores : one per fixture
    simulate_season_scores --> Forecast
```

| Component | File | Role |
| --- | --- | --- |
| Dixon–Coles | `dixon_coles.py` | Expected goals and scoreline probabilities per fixture |
| xG strengths | `xg.py` | Attack/defence fitted to match xG: Understat (live or [archived](data/xg/README.md)), ESPN where Understat has none |
| Elo | `elo.py` | Result-based ratings, regressed toward average each season |
| Odds | `odds.py` | De-margined bookmaker probabilities, only if quoted before the forecast time |
| Blend | `ensemble.py` | Weighted geometric mean of the available models |
| Simulation | `simulate.py` | Plays out the season and applies league tie-breakers |
| Pipeline | `predict_positions.py` | Fetches data, fits models, writes outputs |

## Weights

```mermaid
flowchart LR
    DCG[Goal strengths] -->|"1 − w = 0.25"| DCS[Team strengths]
    XGS[xG strengths × 1.3] -->|"w = 0.75"| DCS
    DCS --> DC[Dixon–Coles 1X2]
    DC -->|"0.844"| B[Blended 1X2]
    ELO[Elo 1X2] -->|"0.156"| B
    ODDS[Odds 1X2] -.->|"≈ 1.0 when quoted"| B
```

| Weight | Value | Meaning |
| --- | --- | --- |
| `xg_weight` | 0.75 | Share of each team's strength taken from xG |
| `xg_scale` | 1.3 | Stretches xG strengths; xG understates the gap between strong and weak teams |
| `main` / `elo` (no odds) | 0.844 / 0.156 | Blend of Dixon–Coles and Elo |
| `odds` | ≈ 1.0 | When odds exist, the market dominates the blend |
| `xi` | 0.003 | Daily time decay (a match a year old counts about one third) |
| `lambda_reg` | 2 | Ridge penalty on team strengths |

Weights are renormalized over the models available for a fixture, so without odds the blend is 84% Dixon–Coles and 16% Elo. The website runs without odds.

They come from one global fit across the top five leagues, 2015/16–2025/26, stored in `src/standing_prediction/calibrated_weights.json` (version `global-4c0170be18f1`). Forecasts never refit them. To rebuild them, see the [forecast-calibration package](packages/forecast-calibration/README.md).

The goal model's score grid has a saved shape, `src/standing_prediction/goal_shape.json` (version `shape-74e119903fc0`): each match's goal level is pulled toward an average pairing and each side's goals are binomial rather than Poisson, which fixes the Poisson grid's heavy tails (exact-score log loss −0.0025 out of sample against the previous published grid). Domestic forecasts, simulations, club ratings and the league What if engines use it; the Champions League keeps the Poisson grid, where the shape scored worse. See the [goal-model shape](docs/goal-shape.md).

Over 2.5 goals and both teams to score then pass through a separate saved logistic recalibration, `src/standing_prediction/goal_market_calibration.json` (version `goals-b260399db266`, refitted on the new grid), and the displayed score grid is raked, with the smallest change that keeps the 1X2, to match both markets, so the likeliest scores, predicted score, expected goals and What if grid come from one grid. The season simulations keep the unraked grid. See the [goal-market calibration](docs/goal-market-calibration.md).

## Outputs

```mermaid
flowchart LR
    RUN[football-predict --competition PD] --> HTML[pd_position_probs.html<br/>heatmap]
    RUN --> PROBS[pd_position_probs.csv<br/>P team finishes in each place]
    RUN --> SUMM[pd_summary.csv<br/>expected points/position,<br/>title, top 4, bottom 3]
    RUN --> MF[pd_match_forecasts.json<br/>1X2, xG, likeliest scores]
    RUN --> CR[pd_club_ratings.csv]
    RUN --> META[pd_metadata.json<br/>cutoff, weights, seed]
```

Files go to `out/`, and each run is archived under `out/snapshots/<competition>/<season>/<timestamp>/`. Played matches are forecast from data before their match day, so the model's record never sees the result it is judged on.

## Run

Requires Python 3.11+ and a free [football-data.org](https://www.football-data.org/) API key.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env   # set FOOTBALL_DATA_API_KEY; ODDS_API_KEY is optional
football-predict --competition PD
```

Competitions: `PL`, `PD`, `BL1`, `SA`, `FL1`. Common flags: `--n-sim`, `--seed`, `--season`, `--no-use-odds`, `--out-dir`; `--help` lists the rest. `--as-of 2026-09-15T05:30:00Z` reruns the forecast as it would have been made then: results count from kickoff plus three hours, later ones go back to scheduled, and the table is rebuilt from the rest with the league's tie-breaks (point deductions in today's table are carried back, since the feed does not date them).

From Python:

```python
from dotenv import load_dotenv
from standing_prediction.predict_positions import run_prediction

load_dotenv()
forecast = run_prediction(competition="PD", n_sim=10000, use_odds=False)
forecast.probabilities
```

Other commands:

- `football-backtest --competition PD --seasons 2022 2023 2024`: score past forecasts.
- `pytest` (after `pip install -e '.[test]'`).
- Notebook: `pip install -e '.[notebook]'`, then open `notebooks/laliga_prediction.ipynb`.

For the pinned CI environment, use Python 3.12 and install both model packages:

```bash
python -m pip install -r requirements-lock.txt
python -m pip install -c requirements-lock.txt -e '.[test]' -e packages/champions-league
scripts/state.sh pull  # downloads the stored data from R2; run before tests, validation or the local site
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m pytest -q
python scripts/validate_site_data.py --data site/data
python -m playwright install chromium
python scripts/check_site.py --site site
```

Model/shared changes run the offline test suite; site/shared changes validate published data and load every view in headless Chromium (`scripts/check_site.py`, [ADR 0002](docs/adr/0002-site-browser-checks.md)). Daily refresh stages fresh and retained files together before validation, and deployment pulls the stored archive, validates, versions the asset URLs of (`scripts/stamp_assets.py`) and browser-checks the exact build deployed to Cloudflare. Numerical baseline updates are deliberate; see [numerical protection](docs/numerical-protection.md) and the [data contract](docs/site-data-contract.md).

## Champions League

![Champions League league-phase position probabilities](docs/champions-league-forecast.png)

A separate package forecasts the 36-team league phase and the knockout bracket. It fits one model across domestic and European results, with country offsets to compare leagues; offsets with little European evidence shrink toward a typical league level, and archived bookmaker prices for Champions League games set each league's current level. See the [Champions League README](packages/champions-league/README.md).

```bash
pip install -e . -e packages/champions-league
football-ucl --season 2026 --n-sim 10000
```

## Website

The [Instagram templates](social/README.md) render weekly rankings, weekend previews and Champions League matchdays from saved forecasts. The [editorial plan](social/EDITORIAL.md) covers the posting schedule, formats and tools.

**Ask** opens a chat beside the forecast for invited accounts. To try a sample answer, serve `site/` and open [Ask about Liverpool v Arsenal](http://localhost:8000/?ask=1&askStub=1#match/premier-league/560631). The [Ask UI plan](docs/ask-panel-ui.md) covers local checks. See the [service README](packages/ask/README.md) and [ADR 0005](docs/adr/0005-ask-service.md) for hosted setup. The browser uses only the public settings in [ask-config.js](site/assets/ask-config.js).

Backtest is disabled by default. Set the GitHub Actions repository variable `ENABLE_BACKTEST` to `1` and redeploy to enable its tab, saved strategy links and daily current-season export. Unset it or use `0` and redeploy to disable the feature. Deployment writes `site/assets/features.js` before versioning assets; local previews can set that module's `BACKTEST_ENABLED` to `true`. Historical-price publication is authorized; there is no separate publication flag. Build initial season files with `python scripts/build_backtest_data.py --offline --dest site/data/backtest`; the exporter also updates the availability manifest. See [ADR 0004](docs/adr/0004-backtest-deployment-switch.md).

`site/` is [Floodlight](https://floodlightstats.com/), a static page with the tabs described at the top. The [site workflow](.github/workflows/site.yml) reruns all six forecasts daily at 01:00 UTC, stores the refreshed data in the R2 archive (not git) and redeploys the site to Cloudflare. A Cloudflare Worker starts the refresh at 01:00 UTC; GitHub's schedule at 01:17 UTC is a fallback, paused while the Worker is tried alone. See [ADR 0006](docs/adr/0006-cloudflare-hosting.md) for hosting and deployment triggers and [ADR 0007](docs/adr/0007-r2-state-and-cron-dispatch.md) for the R2 store and cron dispatch. It also archives daily bookmaker odds, including the Europa and Conference League, to [data/odds](data/odds/README.md); the Champions League model reads the archived Champions League prices, and the rest are kept for model-versus-market comparisons and later tests. Finished Europa and Conference League results from ESPN are appended to [data/results](data/results/README.md), starting in 2025/26; `football-ucl --european-history both` adds them to the joint history. See the [replay and integration decision](docs/el-ecl-history-evaluation.md).

Each refresh also keeps dated snapshots in `site/data/history/<season>/`, for charts and the weekly club ranking. `<competition>.json` holds every club's title, top-four and relegation chances (Champions League: stage chances), with one point per day that brings new results; a refresh without new results updates the latest point. `clubs.json` freezes every rated club's overall, attack and defence ratings once a week, at the Monday refresh (or Tuesday's if Monday's failed), after the weekend round and the previous week's Champions League games. The Clubs tab ranks clubs on the live ratings and uses the previous Monday's freeze only for the movement arrows. `scripts/backfill_history.py` fills earlier days by rerunning the forecasts with `--as-of` at 05:30 UTC on each past day; it resumes where it stopped and keeps points the refresh added later.

Fresh exports also save the published pre-kickoff match forecasts in `history/<season>/forecasts/<competition>.json`. Each receipt can update until kickoff, then freezes. Finished games use these saved numbers where available and label other forecasts as reconstructed; receipts are never backfilled or updated by a failed competition refresh.

Before exports, `scripts/fetch_ucl_xg.py` adds ESPN's team xG to finished Champions League fixtures (Understat has no UCL), cached in `.cache/espn/ucl-xg`; the match rows mark it with `xg_source`. After exports, `scripts/fetch_match_events.py` fetches ESPN box scores and timelines for all six competitions and UEFA match statistics for the Champions League, into the shared `site/data/match/<season>/<competition>/<fixture id>.json`. Understat shots and player rows stay in the files already published; since Understat went offline nothing fetches new ones. The next refresh fills the current season once, at one request per second, and retries missing data through seven days after kickoff. Published sources are never refetched; raw payloads stay in `.cache/`. Score or xG mismatches produce warnings and omit that source. After mode uses these data for Chances, Match stats and goal/card markers; Before mode keeps the pre-match forecast. The [data contract](docs/site-data-contract.md) describes the fields and the retrospective independent-shot probabilities; these data never change forecasts. To check ingestion locally, copy `site/data` into an `out/` directory and pass `--src out/site --data out/<candidate>`; `--provider espn` limits ingestion to ESPN.

`scripts/build_club_profiles.py` then writes `site/data/profiles.json`, the "How they play" frame on each league club's page: strengths, weaknesses and style tags from the last 38 league games' Understat shots and ESPN match stats, compared within the league, plus run-in difficulty, form and game state. Last season's shots come from the committed [shot archive](data/shots/README.md). The [data contract](docs/site-data-contract.md#club-profiles) defines each measure; profiles never change forecasts.

`scripts/build_highlights.py` then writes `site/data/highlights.json` for the home page: top scorers, points won and lost after the 85th minute, the games those late goals decided and the latest Champions League running leaders, all from the match timelines. See the [data contract](docs/site-data-contract.md#home-highlights).

Club ratings come from the Champions League model, which puts every club on one European scale. A rating is the share of points a club would take off an average European top-flight side on a neutral pitch; the average is taken over every club with domestic results in the past year (about 330 clubs in 17 leagues). Leagues compare through European cup matches between clubs from different countries, with each league's current level set by archived Champions League prices, so no outside league ratings are needed. `football-ucl` writes the ratings to `cl_club_ratings.csv`. The Clubs tab ranks every club in the five leagues plus the Champions League clubs from elsewhere; their pages follow their Champions League season.

Refresh by hand and preview:

```bash
scripts/state.sh pull
scripts/refresh_site.sh
python3 -m http.server -d site 8000
```

## Data quirks

- **Unavailable xG:** Understat has been offline since 2 November 2026, so its xG comes only from the committed [archive](data/xg/README.md) (through 12 October 2026) and nothing calls Understat for it; ESPN team xG fills finished league games from 2026/27 that still lack xG, marked `xg_source: "espn"`. ESPN reports 0.0 for both sides when it has no xG for a match; that pair counts as missing, is not cached and is fetched again on later refreshes. `refresh_site.sh` warns when finished games more than two days before the latest result still have no xG. Site exports also retain previously published xG (except a 0/0 pair) for unchanged finished fixtures when fresh xG is missing; new games stay without xG until the source recovers.
- **Cancelled** fixtures are simulated as if they will be replayed; `--strict-fixtures` makes them an error.
- **Awarded** results count as played. Official decisions without a score go in `fixture_overrides.csv`.
- **Lagging** results, where the table already counts a match still listed as unplayed, take their score from ESPN.

`fixture_overrides.csv` columns: `competition,season,home_team,away_team,status,home_goals,away_goals,note`, with `status` either `FINISHED` (with the score) or `SCHEDULED`, using football-data.org team names.

Every adjustment is logged and listed in the forecast metadata.

## Squad ratings pilot

A local [ideal-XI pilot](docs/squad-matching.md) matches current squads to EA ratings, freezes position-constrained XIs, and compares their starters, substitute appearances and minutes with collected match data. The checked squad export covers all five leagues and Champions League clubs under `site/data/squads/<season>/`, with archived rosters and EA vintages; the refresh retains previous squads if that optional step fails. It also writes review reports under `out/squads/` and does not change forecasts. The club **Squad** subtab shows these references with playing time and XI history. The lineup-based forecasting experiments ([player impact](docs/player-impact-xg-plus-minus.md), [expected XI](docs/expected-xi-forecast-adjustment.md)) found no match-forecast gain, so forecasts stay team-level.

## Limits

- Probabilities assume the fitted team strengths are right; they ignore rating uncertainty, transfers and injuries.
- Weights are calibrated on match forecasts, not on final standings.
- Fair-play tie-breakers and deciding playoffs are not simulated.
- "Top four" and "bottom three" are positions, not qualification or relegation.

See [ROADMAP.md](ROADMAP.md) for what is next, [PLAN.md](PLAN.md) for model design history, and [CONTEXT.md](CONTEXT.md) for terminology. Architectural decisions live in [docs/adr/](docs/adr/), including the accepted [site/model boundary](docs/adr/0001-site-model-boundary.md).
