# Floodlight

**[floodlightstats.com](https://floodlightstats.com/)** — daily football forecasts for the Premier League, La Liga, Bundesliga, Serie A, Ligue 1, the Champions League and the Europa League, refreshed at 01:00 UTC.

- **Home:** weekly recap, biggest upset, race leaders, games that matter, power ranking, strength map, Champions League run-in and track record.
- **Tables:** projected standings, points vs average opponent strength, position probabilities, title/top-four/relegation races, season-long charts and the Champions League bracket. **Others** includes the Europa League forecast and bracket, Conference League standings and fixtures, and brackets for six domestic cups, five domestic super cups and the UEFA Super Cup.
- **Matches:** daily fixtures, 1X2 probabilities, likeliest scores, stakes and match pages with shots, stats, timelines and UEFA activity maps.
- **Clubs:** European strength ranking with weekly movement, club profiles, playing styles and EA-rated Squad views.
- **What if:** in-browser matchup simulator for single games, neutral venues, two-leg ties and finals with strength sliders.
- **Backtest:** optional historical 1X2 strategy evaluator gated by `ENABLE_BACKTEST=1` ([ADR 0004](docs/adr/0004-backtest-deployment-switch.md)).
- **Model & Ask:** methodology, scorecard and an invite-only chat panel ([Ask README](packages/ask/README.md)).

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
PYTHONDONTWRITEBYTECODE=1 python scripts/check_site.py --site site   # after: python -m playwright install chromium
```

The offline browser check runs in Chromium on desktop and in a 375 × 844 phone viewport with web fonts blocked. On the phone it taps rows, filters, tennis navigation and download buttons. It checks for horizontal page overflow before and after opening rows or switching match views.

## Site and daily refresh

`site/` is plain HTML, CSS and ES modules with no build step. The daily [site workflow](.github/workflows/site.yml) (dispatched at 01:00 UTC by `workers/cron/`, [ADR 0007](docs/adr/0007-r2-state-and-cron-dispatch.md)) runs:

1. `scripts/state.sh pull` to fetch R2 state (`site/data/` and `data/`).
2. `scripts/archive_odds.py` and `scripts/archive_results.py` (daily odds + ESPN EL/ECL results).
3. `scripts/refresh_site.sh`, which runs `scripts/build_site_data.py --refresh` (in-process forecasts, history, receipts, ratings, notes and UEFA tables via `scripts/build_europe.py`), `scripts/fetch_events.py` (ESPN + UEFA match detail and UCL xG), `scripts/build_insights.py` (`profiles.json` + `highlights.json`), `scripts/build_schedule.py` (club calendars and domestic cup draws), optional `scripts/build_squads.py` and optional `scripts/build_backtest_data.py` when `ENABLE_BACKTEST=1`. Failed competitions retain prior published JSON and timestamps.
4. `scripts/validate_site_data.py`, `scripts/state.sh push` (R2), `scripts/state.sh d1` (D1 query tables), `scripts/stamp_assets.py`, `scripts/check_site.py` and Cloudflare deployment ([ADR 0006](docs/adr/0006-cloudflare-hosting.md)).

The last step's checks and deployment live in the shared [deploy workflow](.github/workflows/deploy.yml), which the [tennis refresh](docs/tennis-refresh.md) also uses. Tennis is off unless the repository variable `ENABLE_TENNIS` is `preview` or `live`, and its data has its own R2 archive (`scripts/state.sh pull tennis`).

Local preview: `scripts/state.sh pull && python3 -m http.server -d site 8000`. To refresh just the Europa and Conference League tables locally after pulling state, run `PYTHONDONTWRITEBYTECODE=1 python scripts/build_europe.py`. Add `--forecast` to build the Europa forecast for the first time. Subsequent runs refresh it automatically and require the football-data.org key.

## Data quirks and limits

- **xG:** Understat went offline on 2 November 2026; league xG uses the committed [archive](data/xg/README.md) through 12 October 2026 plus ESPN team xG (`xg_source: "espn"`) for newer 2026/27 games. Unchanged finished fixtures retain previously published xG if fresh xG is absent.
- **Fixtures:** Cancelled games simulate as future fixtures (`--strict-fixtures` fails instead). Awarded decisions use `fixture_overrides.csv` (`competition,season,home_team,away_team,status,home_goals,away_goals,note`). Lagging football-data.org scores fall back to ESPN.
- **Limits:** Simulations condition on fitted point-estimate strengths (no rating uncertainty, transfers or injuries), skip fair-play and playoff tie-breakers, and report position bands ("top four", "bottom three") rather than official qualification rules.

See [ROADMAP.md](ROADMAP.md), [PLAN.md](PLAN.md), [CONTEXT.md](CONTEXT.md), [DESIGN.md](DESIGN.md), [docs/site-data-contract.md](docs/site-data-contract.md), [docs/numerical-protection.md](docs/numerical-protection.md) and [docs/adr/](docs/adr/).
