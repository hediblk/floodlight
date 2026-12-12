---
status: accepted
date: 2026-12-12
supersedes: "ADR 0001's separate model packages, JSON Schema validation and intermediate out/site/ disk hop; ADR 0009's separate ask_agent_sessions table"
---

# Consolidate Python packages, pure-Python validation, in-process refresh and Ask D1 tables

## Decision

1. **One root Python package (`pyproject.toml`).** Move `champions_league` and `forecast_calibration` into `src/` beside `standing_prediction` under one `pyproject.toml`, keeping `packages/ask/` separate for its independent Render deploy. Drop `scikit-learn`, `matplotlib`, `jinja2`, `jsonschema`, `report.py`, `calibration.py` (`--calibrate`), `laliga_prediction.ipynb` and `ask-stub.js` (merging `ask-config.js`, `ask-client.js` and `ask-chart.js` into `ask.js` and `charts.js`). Trim `requirements-lock.txt` from 41 packages to 20.
2. **Zero-dependency Python contract validator.** Replace `schemas/site/data.schema.json` and the `jsonschema` dependency stack with a declarative validator in `scripts/validate_site_data.py`. The `data` job in `.github/workflows/checks.yml` runs on stock Python with no `pip install`.
3. **In-process site refresh.** `scripts/build_site_data.py --refresh` runs the six competition forecasts in-process and writes staged JSON directly, removing the `out/site/` intermediate CSV/HTML/JSON disk hop while preserving per-competition failure retention and original timestamps.
4. **Unified CI workflow.** Merge `data-check.yml`, `model.yml` and `site-check.yml` into `.github/workflows/checks.yml`.
5. **Single Ask conversation table in D1.** Merge `ask_agent_sessions` (`items`, `registry`) into `ask_conversations` in `packages/ask/src/floodlight_ask/d1-schema.sql`, shipped with a two-stage migration (`migrations/0002_ask_merge_sessions.sql` additive backfill before deploy, `migrations/0003_ask_drop_legacy_sessions.sql` guarded resync and table drop after deploy) alongside `migrations/0001_football.sql`.

## Consequences

- Installing the full forecasting and test environment is a single `pip install -c requirements-lock.txt -e '.[test]'`.
- Data contract checks stay strictly equivalent across all published file families with no schema-toolchain dependency.
- Live D1 deployments with existing `ask_agent_sessions` rows apply `migrations/0002_ask_merge_sessions.sql` once before deploying Ask on Render (availability holds during cutover, and rollback stays safe until `0003` runs), then take a Time Travel bookmark and run `migrations/0003_ask_drop_legacy_sessions.sql` ~2 minutes after Render is live and verified.
- Cloudflare D1 has no per-table permissions: `floodlight` D1 is ready for owner-only querying, while opening public or LLM-driven SQL queries requires moving Ask's private `ask_*` tables into a separate D1 database or enforcing a strict `football_` read-only allowlist with a separate read-only token.
