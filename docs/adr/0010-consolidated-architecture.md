---
status: accepted
date: 2026-12-12
supersedes: "ADR 0001's separate model packages, JSON Schema validation and intermediate out/site/ disk hop; ADR 0009's separate ask_agent_sessions table"
---

# Consolidate Python packages, pure-Python validation, in-process refresh and Ask D1 tables

## Decision

1. **One root Python package (`pyproject.toml`).** Move `champions_league` and `forecast_calibration` into `src/` beside `standing_prediction` under one `pyproject.toml`, keeping `packages/ask/` separate for its independent Render deploy. Drop `scikit-learn`, `matplotlib`, `jinja2`, `jsonschema`, `report.py`, `calibration.py` (`--calibrate`), `laliga_prediction.ipynb` and `ask-stub.js`. Trim `requirements-lock.txt` from 41 packages to 20.
2. **Zero-dependency Python contract validator.** Replace `schemas/site/data.schema.json` and the `jsonschema` dependency stack with a declarative validator in `scripts/validate_site_data.py`. The `data` job in `.github/workflows/checks.yml` runs on stock Python with no `pip install`.
3. **In-process site refresh.** `scripts/build_site_data.py --refresh` runs the six competition forecasts in-process and writes staged JSON directly, removing the `out/site/` intermediate CSV/HTML/JSON disk hop while preserving per-competition failure retention and original timestamps.
4. **Unified CI workflow.** Merge `data-check.yml`, `model.yml` and `site-check.yml` into `.github/workflows/checks.yml`.
5. **Single Ask conversation table in D1.** Merge `ask_agent_sessions` (`items`, `registry`) into `ask_conversations` in `packages/ask/sql/d1-schema.sql`, shipped with a one-time migration `migrations/0002_ask_merge_sessions.sql` alongside `migrations/0001_football.sql` to keep D1 clean for upcoming public querying.

## Consequences

- Installing the full forecasting and test environment is a single `pip install -c requirements-lock.txt -e '.[test]'`.
- Data contract checks stay strictly equivalent across all published file families with no schema-toolchain dependency.
- Live D1 deployments with existing `ask_agent_sessions` rows must apply `migrations/0002_ask_merge_sessions.sql` once before deploying the updated Ask service.
