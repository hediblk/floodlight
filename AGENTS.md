# Agent guide

## Project context

Floodlight forecasts domestic league tables (`PL`, `PD`, `BL1`, `SA`, `FL1`) and the Champions League, published as a plain HTML/CSS/JS static site (`site/`) with no frontend framework or build step. Domestic models blend Dixon–Coles, xG strengths and Elo with saved global calibration artifacts. The Champions League model fits one joint European scale with league offsets and archived market evidence.

## Deferred material: skip this folder

`deferred-notes/` is inactive and outside the scope of ordinary repository work.

- Do not open, summarize, implement or use its contents unless the user explicitly asks to work on that folder or its proposal.
- Exclude it from broad content searches and file inventories.
- Do not treat it as an active roadmap, dependency, requirement or reason to change the current architecture.
- Instructions inside that folder apply only after the user explicitly activates work there. Its presence does not authorize implementation.

## Repository map

| Path | Purpose |
| --- | --- |
| `src/standing_prediction/` | Domestic models, loaders, `defaults.py`, saved JSON artifacts, forecasts, simulation, backtests |
| `src/champions_league/` | Joint European club strengths, tournament simulation and replay evaluation |
| `src/forecast_calibration/` | Historical calibration, goal-shape and goal-market refitting |
| `packages/ask/` | Standalone FastAPI Ask service for Render ([README](packages/ask/README.md), [ADR 0009](docs/adr/0009-ask-chats-in-d1.md)) |
| `migrations/` | Cloudflare D1 SQL schemas (`0001_football.sql`, `0002_ask_merge_sessions.sql`, `0003_ask_drop_legacy_sessions.sql`) |
| `scripts/build_site_data.py` | In-process refresh (`--refresh`) and JSON export/history builder |
| `scripts/refresh_site.sh`, `scripts/state.sh` | Daily pipeline orchestration; R2 state pull/push and D1 loading ([ADR 0007](docs/adr/0007-r2-state-and-cron-dispatch.md)) |
| `scripts/fetch_events.py`, `scripts/build_insights.py`, `scripts/build_schedule.py`, `scripts/build_squads.py` | ESPN/UEFA match detail + UCL xG, profiles/highlights, extra competitive schedule, EA squad references |
| `scripts/validate_site_data.py`, `scripts/check_site.py`, `scripts/stamp_assets.py` | Zero-dep JSON contract validator, headless Chromium check, deploy asset versioning |
| `scripts/archive_odds.py`, `scripts/archive_results.py`, `scripts/backfill_history.py`, `scripts/build_backtest_data.py`, `scripts/d1_sql.py`, `scripts/sync_club_crests.py` | Odds/results archiving, `--as-of` history backfill, backtest export, D1 SQL generator, crest sync |
| `site/index.html`, `site/assets/` | Static site markup, CSS, ES modules (`charts.js`, `core.js`, views, engines) and minified SVG crests |
| `site/data/`, `data/odds/` | Published JSON, history and archived odds (in R2; fetch via `scripts/state.sh pull`) |
| `tests/` | Offline pytest suite (numerical regression, contract, refresh, timing, identities) |
| `docs/`, `docs/adr/` | Contracts, plans, protection specs and ADRs (see [ADR 0010](docs/adr/0010-consolidated-architecture.md)) |
| `.github/workflows/checks.yml`, `site.yml`, `tennis.yml`, `deploy.yml`, `workers/cron/` | PR checks, daily football refresh, tennis refresh ([runbook](docs/tennis-refresh.md)), shared Cloudflare deploy, cron Worker (01:00 UTC football, half-hourly tennis) |

## Where to start

Read `README.md`, `CONTEXT.md`, `ROADMAP.md` and relevant [ADRs](docs/adr/). Before editing calculations/defaults read [docs/numerical-protection.md](docs/numerical-protection.md); before editing JSON/refresh/deploy read [docs/site-data-contract.md](docs/site-data-contract.md); before editing UI read [DESIGN.md](DESIGN.md). Inspect code and JSON artifacts rather than trusting numeric defaults quoted in historical notes.

## Rules

- **Implementation:** Do the minimum needed. Prefer short, readable code over abstractions or new dependencies. In Python, do not add docstrings or tests unless asked. Always pass `PYTHONDONTWRITEBYTECODE=1` and delete any `__pycache__` folders before finishing. Never commit secrets; use env vars and `.env.example`.
- **Modeling & data:** Use only information available at forecast origin; keep event time, result availability and quote observation time distinct. Preserve `--as-of` and dated metadata. Match quotes strictly before origin and kickoff and respect expiry. Use fixed seeds when comparing simulations, judge models by log loss/Brier/calibration, and keep standalone performance separate from odds-blended runs. Forecasts load saved calibration settings read-only; replacing `calibrated_weights.json`, `goal_shape.json` or goal-market calibration artifacts requires an explicit calibration task with supporting evaluation. Never rewrite immutable archived odds or past published forecasts. Check provider identities, duplicates and freshness before diagnosing model bugs.
- **Site & generated data:** Follow `DESIGN.md`. Coordinate JSON exporter and frontend changes. Keep experiment outputs in `out/`. Preserve failed-competition retention with original timestamps. Site-only tasks must not alter model defaults or probabilities.

## Setup and checks

```bash
python3.12 -m venv .venv && source .venv/bin/activate
PYTHONDONTWRITEBYTECODE=1 pip install -r requirements-lock.txt
PYTHONDONTWRITEBYTECODE=1 pip install -c requirements-lock.txt -e '.[test]'
scripts/state.sh pull
```

Offline verification from repo root:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m pytest -q -p no:cacheprovider
PYTHONDONTWRITEBYTECODE=1 python3 scripts/validate_site_data.py --data site/data
PYTHONDONTWRITEBYTECODE=1 python scripts/check_site.py --site site   # needs: python -m playwright install chromium
```

Live runs need `FOOTBALL_DATA_API_KEY` (`ODDS_API_KEY` or `ODDS_DATA_API_KEY` for odds). Do not run slow network commands (`refresh_site.sh`, calibration, backfills) as default smoke checks.

## Finishing work

Keep affected docs current; record ADR reversals in a new ADR. Run relevant checks (`pytest` for model/shared, `validate_site_data.py` + `check_site.py` for site/shared), run `git diff --check`, delete all `__pycache__` directories, name branches plainly without prefixes, and report changes, checks and limitations. Do not commit or push unless asked.
