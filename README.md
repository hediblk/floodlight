# Floodlight

**[floodlightstats.com](https://floodlightstats.com/)** — daily football forecasts for the Premier League, La Liga, Bundesliga, Serie A, Ligue 1, the Champions League and the Europa League, refreshed at 01:00 UTC, plus ATP and WTA singles tennis.

- **Home:** weekly recap, biggest upset, race leaders, games that matter, power ranking, strength map, Champions League run-in and track record.
- **Tables:** projected standings, points vs average opponent strength, position probabilities, title/top-four/relegation races, season-long charts and the Champions League bracket. Under **The race so far**, choose a race and open **Compare all clubs** to see how each club’s chances have changed since an earlier forecast. **Others** includes the Europa League forecast and bracket, Conference League standings and fixtures, and brackets for six domestic cups, five domestic super cups and the UEFA Super Cup.
- **Matches:** daily fixtures, 1X2 probabilities, likeliest scores, stakes and match pages with shots, stats, timelines and UEFA activity maps.
- **Clubs:** European strength ranking with weekly movement, club profiles, playing styles and EA-rated Squad views.
- **What if:** in-browser matchup simulator for single games, neutral venues, two-leg ties and finals with strength sliders.
- **Backtest:** historical betting strategy evaluator for match results, over/under 2.5 goals and Asian handicaps, switched by `ENABLE_BACKTEST` ([ADR 0004](docs/adr/0004-backtest-deployment-switch.md)).
- **Model & Ask:** methodology, scorecard and an invite-only chat panel ([Ask README](packages/ask/README.md)).
- **Tennis:** ATP and WTA title odds and round chances from the draw, match chances, player ratings by surface and its own Model page ([ADR 0011](docs/adr/0011-tennis-sources-and-switch.md), [runbook](docs/tennis-refresh.md)).

## Model

```mermaid
flowchart LR
    subgraph Sources["Data sources"]
        FD["football-data.org: current results & fixtures"]
        UK["football-data.co.uk: 2 prior seasons"]
        XGSRC["Understat archive + ESPN: match xG"]
        ODDS["The Odds API: optional 1X2 odds"]
    end

    subgraph Pipeline["Game prediction pipeline"]
        DC["Dixon-Coles goal model"]
        XG["xG strengths"]
        ELO["Elo ratings"]
        BLEND["Log-space 1X2 blend"]
        SIM["Season simulation (10,000 runs)"]
    end

    subgraph Outputs["Outputs"]
        MF["Match forecasts (1X2, xG, scores)"]
        TAB["Final table & race chances"]
    end

    FD --> DC
    UK --> DC
    FD --> ELO
    UK --> ELO
    XGSRC --> XG
    XG --> DC
    DC --> BLEND
    ELO --> BLEND
    ODDS -.-> BLEND
    BLEND --> MF
    DC --> MF
    BLEND --> SIM
    DC --> SIM
    SIM --> TAB
```

Domestic leagues blend a time-decayed Dixon–Coles goal model (`xi = 0.003`, ridge `lambda_reg = 2`), xG attack/defence strengths (`xg_weight = 0.75`, `xg_scale = 1.3`) and Elo (`k = 30`, `home_advantage = 55`) in log space (`84.42%` Dixon–Coles / `15.58%` Elo without odds; bookmaker odds dominate when enabled). Remaining fixtures are simulated 10,000 times with league tie-breakers (including La Liga head-to-head).

Saved artifacts in `src/standing_prediction/` (loaded read-only; never refit during forecasts):
- `calibrated_weights.json` (`global-4c0170be18f1`): pooled 2015/16–2025/26 global weights.
- `goal_shape.json` (`shape-74e119903fc0`): domestic openness shrink (`0.649`) and binomial goals (`35` trials); see [goal-shape.md](docs/goal-shape.md).
- `goal_market_calibration.json` (`goals-b260399db266`) and `goal_market_calibration_poisson.json` (`goals-d0975ac064e9`): logistic O2.5/BTTS recalibration; displayed score grids are raked to match while simulations keep the unraked grid; see [goal-market-calibration.md](docs/goal-market-calibration.md).

The Champions League model (`src/champions_league/`) fits one joint Dixon–Coles + Elo stream across domestic and European results with shrunk country offsets, club European effects and archived UCL market prices (`data/odds/`), keeps the Poisson grid, exports cross-league club ratings on a 0–100 expected-points-share scale, and simulates the 36-club league phase and knockout bracket.

The [Europa League forecast](docs/europa-league.md) uses the same simulator and a separate fit with UEFA results and no market quotes.

Under **Tables → Others**, follow the FA Cup, Carabao Cup, Copa del Rey, DFB-Pokal, Coppa Italia and Coupe de France round by round. The draws include clubs outside Floodlight's ratings. For rated matchups, the cup pages reuse the What if engine with each competition's rules. Trophy chances appear when the model can forecast the remaining draw.

## Setup and commands

Requires Python 3.11+ (pinned CI uses 3.12) and a [football-data.org](https://www.football-data.org/) API key (`FOOTBALL_DATA_API_KEY`; `ODDS_API_KEY` is optional).

```bash
python3.12 -m venv .venv && source .venv/bin/activate
PYTHONDONTWRITEBYTECODE=1 pip install -r requirements-lock.txt
PYTHONDONTWRITEBYTECODE=1 pip install -c requirements-lock.txt -e '.[test]'
PYTHONDONTWRITEBYTECODE=1 python -m playwright install --only-shell chromium  # browser checks
scripts/state.sh pull        # fetch site/data and data/ from R2
```

CLI entry points (all in root `pyproject.toml`):
- `football-predict --competition PD [--no-use-odds] [--as-of 2026-09-15T05:30:00Z] [--n-sim 10000] [--out-dir out/review]` (`PL`, `PD`, `BL1`, `SA`, `FL1`).
- `football-backtest --competition PD --seasons 2022 2023 2024`
- `football-ucl --season 2026 --n-sim 10000 [--evaluate]`
- `football-calibrate`, `football-fit-goal-shape`, `football-calibrate-goals` (explicit refits in `src/forecast_calibration/`).

Offline verification:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m pytest -q -p no:cacheprovider
PYTHONDONTWRITEBYTECODE=1 python3 scripts/validate_site_data.py --data site/data
PYTHONDONTWRITEBYTECODE=1 python scripts/check_site.py --site site
```

The offline browser check runs desktop and 375 × 844 phone viewports in parallel in Chromium with web fonts blocked. It waits for the expected content and outstanding requests. On the phone it taps rows, filters, tennis navigation and download buttons. It checks for horizontal page overflow before and after opening rows or switching match views.

[CI](.github/workflows/checks.yml) runs the model tests and tennis rehearsal offline. A separate job installs [Ask](packages/ask/README.md) and runs its authentication and storage tests so missing optional dependencies cannot silently skip them. On pull requests, data validation and browser checks share one download of the published R2 snapshot. On pushes to `main`, the data job downloads and validates it. A new commit to a pull request cancels its previous checks. The [setup actions](.github/actions/) cache the model environment, Playwright with Chromium headless shell, and Wrangler separately.

## Site and daily refresh

`site/` is plain HTML, CSS and ES modules. Local development needs no build step. On deployment, [build_forecast_pages.py](scripts/build_forecast_pages.py) adds the title favourites to the homepage and writes the six core competition tables, the club rankings at `/clubs/` and the methodology at `/model/`. A live tennis snapshot adds a tournament summary at `/tennis/`. These pages work without JavaScript. The interactive tables use the same data. Both `/premier-league/` and bookmarks such as `/#premier-league` open the Premier League table. Each competition's sitemap date comes from its own forecast.

The update time on a competition page belongs to that competition, including when a failed refresh keeps its previous forecast. Home lists earlier forecasts under **Who wins it**. A slow fixture file from another league only delays the form dots. If the interactive table fails to load, the page keeps a matching static table available and offers a retry.

To check the published URLs locally, run these commands after pulling the data. Both scripts modify the copy in place.

```bash
preview=$(mktemp -d)
cp -R site/. "$preview/"
PYTHONDONTWRITEBYTECODE=1 python scripts/stamp_assets.py "$preview"
PYTHONDONTWRITEBYTECODE=1 python scripts/build_forecast_pages.py "$preview"
PYTHONDONTWRITEBYTECODE=1 python scripts/check_site.py --site "$preview"
```

To redeploy the latest stored forecasts after a feature flag change, run `gh workflow run site.yml --ref main -f deploy_only=true`. A site push to `main` takes the same path. Both skip provider calls and simulations.

At 01:00 UTC the [cron Worker](workers/cron/) starts the [site workflow](.github/workflows/site.yml) with a full refresh ([ADR 0007](docs/adr/0007-r2-state-and-cron-dispatch.md)).

1. Pull R2 state with `scripts/state.sh pull` and archive daily odds with `scripts/archive_odds.py`.
2. Run `scripts/refresh_site.sh` alongside `scripts/archive_results.py` for the Europa and Conference League results. Failed competitions retain their published JSON and timestamps. The [refresh pipeline](docs/site-data-contract.md#refresh-pipeline-and-compatibility) validates the combined dataset before publishing it.
3. Store the data with `scripts/state.sh push`, then update the D1 query tables with `scripts/state.sh d1`. If forecasts fail, validate the retained files and store the archived observations. A failed D1 load leaves the deploy free to proceed.
4. Run the shared [deploy workflow](.github/workflows/deploy.yml) to pull the latest state, validate it, stamp assets, generate forecast pages and the sitemap, check every view in Chromium and deploy to [Cloudflare](docs/adr/0006-cloudflare-hosting.md).

Football refreshes queue separately from deploys. Both sports share the `site-deploy` lock and read their latest stored data after acquiring it. [Tennis](docs/tennis-refresh.md) uses its own R2 archive (`scripts/state.sh pull tennis`) when `ENABLE_TENNIS` is `preview` or `live`.

Local preview: `scripts/state.sh pull && python3 -m http.server -d site 8000`. To refresh just the Europa and Conference League tables locally after pulling state, run `PYTHONDONTWRITEBYTECODE=1 python scripts/build_europe.py`. Add `--forecast` to build the Europa forecast for the first time. Subsequent runs refresh it automatically and require the football-data.org key.

## Data quirks and limits

- **xG:** Understat went offline on 2 November 2026; league xG uses the committed [archive](data/xg/README.md) through 12 October 2026 plus ESPN team xG (`xg_source: "espn"`) for newer 2026/27 games. Unchanged finished fixtures retain previously published xG if fresh xG is absent.
- **Fixtures:** Cancelled games simulate as future fixtures (`--strict-fixtures` fails instead). Awarded decisions use `fixture_overrides.csv` (`competition,season,home_team,away_team,status,home_goals,away_goals,note`). Lagging football-data.org scores fall back to ESPN.
- **Limits:** Simulations condition on fitted point-estimate strengths (no rating uncertainty, transfers or injuries), skip fair-play and playoff tie-breakers, and report position bands ("top four", "bottom three") rather than official qualification rules.

See [ROADMAP.md](ROADMAP.md), [PLAN.md](PLAN.md), [CONTEXT.md](CONTEXT.md), [DESIGN.md](DESIGN.md), [docs/site-data-contract.md](docs/site-data-contract.md), [docs/numerical-protection.md](docs/numerical-protection.md) and [docs/adr/](docs/adr/).
