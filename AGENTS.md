# Agent guide

## Project context

Floodlight is a Python forecasting project and a static website for European football. It forecasts matches and final league positions for the Premier League, La Liga, Bundesliga, Serie A and Ligue 1, plus Champions League progression and the winner.

The domestic model blends a Dixon–Coles goal model, xG strengths and Elo, with optional bookmaker probabilities. The Champions League package fits clubs across domestic and European results, including league offsets and archived market evidence. Both use saved global calibration settings. Forecasts include dated inputs and metadata so their provenance can be checked.

The site is plain HTML, CSS and JavaScript. Model outputs reach the site through `scripts/build_site_data.py`. There is no frontend application framework or JavaScript build step.

## Deferred material: skip this folder

`deferred-notes/` is inactive and outside the scope of ordinary repository work.

- Do not open, summarize, implement or use its contents unless the user explicitly asks to work on that folder or its proposal.
- Exclude it from broad content searches and file inventories. For example: `rg -g '!deferred-notes/**' ...` and `rg --files -g '!deferred-notes/**'`.
- Do not treat it as an active roadmap, dependency, requirement or reason to change the current architecture.
- Instructions inside that folder apply only after the user explicitly activates work there. Its presence does not authorize implementation.

## Repository map

| Path | Purpose |
| --- | --- |
| `src/standing_prediction/` | Domestic models, data loading, forecasts, season simulation, backtests and shared football utilities |
| `src/standing_prediction/defaults.py` | Loads and validates the saved model defaults |
| `src/standing_prediction/calibrated_weights.json` | Versioned global calibration artifact |
| `packages/forecast-calibration/` | Explicit historical dataset construction and calibration runs |
| `packages/champions-league/` | Connected club strengths, European data, tournament simulation and evaluation |
| `scripts/build_site_data.py` | Converts forecast outputs into the site's JSON files and updates history |
| `scripts/refresh_site.sh` | Refreshes all published competitions and rebuilds site data |
| `scripts/state.sh` | Pulls and pushes the R2 state archive and loads the D1 query tables ([ADR 0007](docs/adr/0007-r2-state-and-cron-dispatch.md)) |
| `scripts/archive_odds.py` | Appends dated bookmaker quotes to the odds archive |
| `scripts/backfill_history.py` | Replays past forecast origins to fill site history |
| `scripts/check_site.py`, `scripts/stamp_assets.py` | Headless browser check of every site view; asset URL versioning at deploy |
| `site/index.html`, `site/assets/` | Website markup, styles, behavior and assets |
| `site/data/` | Published forecast JSON and historical site snapshots; kept in R2, fetched with `scripts/state.sh pull` |
| `data/odds/` | Dated bookmaker observations; kept in R2, fetched with `scripts/state.sh pull`; see its README |
| `tests/` | Existing pytest suite for model behavior, timing, identities and exports |
| `docs/` | Forecast examples, evaluation reports, protection specifications and architectural decisions |
| `.github/workflows/site.yml` | Daily refresh, which stores data to R2, and Cloudflare deployment; started at 01:00 UTC by the cron Worker ([ADR 0006](docs/adr/0006-cloudflare-hosting.md), [ADR 0007](docs/adr/0007-r2-state-and-cron-dispatch.md)) |
| `workers/cron/` | Cloudflare Worker that dispatches the daily `site.yml` refresh at 01:00 UTC |

## Where to start

- Before starting each task, read `README.md`, `CONTEXT.md`, the relevant sections of `ROADMAP.md`, and the relevant [ADRs](docs/adr/). Follow accepted architectural decisions.
- Read `PLAN.md` for model design history and experiments; its older settings may have been superseded.
- Read [numerical protection](docs/numerical-protection.md) before changing calculations, defaults or regression tests.
- Read the [site data contract](docs/site-data-contract.md) before changing exported JSON, refresh or deployment.
- Read `DESIGN.md` before changing the site's appearance or interaction patterns.
- Read the relevant package README before working inside `packages/`.
- Inspect the actual implementation and saved calibration artifact before relying on numeric defaults quoted in historical notes.

## Implementation rules

- Do the minimum needed for the user's request. Prefer short, clean, readable code and the existing structure.
- Do not introduce general frameworks, dependencies or unrelated refactors for a small change.
- When writing Python, do not add docstrings or tests unless the user explicitly asks for them. Existing tests can still be run.
- Prevent Python bytecode creation where possible with `PYTHONDONTWRITEBYTECODE=1`. Systematically delete any `__pycache__` folders created by your commands before finishing.
- Keep unrelated user changes intact. Stage only files that belong to the task.
- Keep API keys and credentials out of code, logs, generated exports and commits. Use environment variables and `.env.example` for documented configuration.

## Modeling and data rules

- A forecast may use only information available at its forecast origin. Keep event time, result availability and quote observation time distinct.
- Never let a result, later xG, future quote or updated identity join leak into an earlier forecast. If historical availability is approximated, record the approximation.
- Preserve the existing `--as-of` behavior and dated forecast metadata when changing the pipeline.
- Match bookmaker quotes to the correct fixture and require observation before both the forecast origin and kickoff. Preserve quote expiry rules.
- Use fixed seeds when comparing simulations. Compare equivalent fixtures and horizons, and report data coverage and exclusions.
- Judge match probabilities primarily through log loss, Brier scores and calibration. Winner-pick accuracy alone is insufficient. Use the relevant standings or stage metrics for simulation changes.
- Keep standalone model performance distinguishable from forecasts that use bookmaker information.
- Forecasts load saved calibration settings; they must not silently recalibrate. Replacing `calibrated_weights.json` requires an explicit calibration task and supporting evaluation.
- Check provider identities, duplicates, statuses and source freshness before interpreting unexpected model behavior as a modeling problem.
- Preserve immutable historical observations. Do not rewrite archived odds or past published forecasts to make today's outputs look consistent.

## Site and generated data

- Follow `DESIGN.md`: the existing dark scoreboard style, typography, colors and compact presentation are intentional.
- The site's JSON files are its interface to the models. Coordinate changes to exporters and consumers; avoid accidental schema changes.
- Keep generated output in `out/` for experiments. Update committed examples, published data or history only when the task calls for it.
- A failed competition refresh retains its previous published data. Preserve that behavior and its original timestamps; never label retained data as freshly generated.
- A site-only task should not change model defaults or forecast probabilities.

## Setup and commands

The package supports Python 3.11 or newer; the pinned development and CI environment uses Python 3.12. Use the existing environment when available. For a new pinned environment:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
PYTHONDONTWRITEBYTECODE=1 pip install -r requirements-lock.txt
PYTHONDONTWRITEBYTECODE=1 pip install -c requirements-lock.txt -e '.[test]' -e packages/champions-league -e packages/forecast-calibration
```

Pull the stored data first. The suite and validation read `site/data` and `data/`, which are not in git:

```bash
scripts/state.sh pull
```

Run the existing offline suite from the repository root:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m pytest -q -p no:cacheprovider
PYTHONDONTWRITEBYTECODE=1 python scripts/validate_site_data.py --data site/data
PYTHONDONTWRITEBYTECODE=1 python scripts/check_site.py --site site  # after: python -m playwright install chromium
```

For documentation-only changes, check the diff, links and command accuracy; rerunning numerical models is unnecessary.

Useful commands when the task requires their outputs:

```bash
PYTHONDONTWRITEBYTECODE=1 football-predict --competition PD --no-use-odds --out-dir out/review
PYTHONDONTWRITEBYTECODE=1 football-backtest --competition PD --seasons 2022 2023 2024
PYTHONDONTWRITEBYTECODE=1 football-ucl --n-sim 2000 --out-dir out/review-cl
PYTHONDONTWRITEBYTECODE=1 python3 -m http.server -d site 8000
```

Live forecasts need `FOOTBALL_DATA_API_KEY`; odds collection needs `ODDS_API_KEY` or the supported fallback `ODDS_DATA_API_KEY`. Calibration, backfills, evaluation runs and `scripts/refresh_site.sh` may be slow, use network quotas and write many files. Run them when relevant to the task, not as a default smoke check.

Model/shared changes run the offline pytest suite; site/shared changes validate published data and run the browser check. Refresh and deployment validate the complete dataset and publish the exact checked revision. Check the actual CI results before claiming verification.

## Finishing work

- Keep relevant documentation current with each change. When changing an accepted architectural decision, record the replacement and its reasoning in a superseding ADR.
- Run the relevant existing checks and explain material limitations. Do not claim a historical replay is an independent holdout if its seasons influenced parameter selection.
- Check `git diff --check`, inspect the final diff, and remove any generated `__pycache__` folders.
- When committing, use the user's requested message if supplied; otherwise use a short conventional message. Name new branches plainly, without any prefix (no `codex/` or similar).
- Report what changed, how it was checked and anything still unresolved. Do not publish or push merely because a local commit was requested.
