# Numerical protection

Enforced by [`tests/test_numerical_regression.py`](../tests/test_numerical_regression.py) using checked-in synthetic fixtures in `tests/fixtures/numerical/` (creation seed `9173`; never fetched or regenerated during tests). Run:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m pytest -q tests/test_numerical_regression.py
```

## Frozen cases

Both cases run with `seed = 7`, `n_sim = 10,000`, actual production defaults (`defaults.py` + `calibrated_weights.json`, `goal_shape.json`, `goal_market_calibration*.json`), blocked network access, and injected provider inputs through the real public APIs (`run_prediction` and `run_forecast`):

- **`domestic.json`:** 8 clubs, 2 prior seasons + partially played round-robin, missing xG gaps, 8 quoted + 16 unquoted remaining fixtures (exercising both odds-blended and standalone goal/xG/Elo paths).
- **`ucl.json`:** 36 clubs in 3 connected leagues, 144-match league-phase schedule (4 rounds played, 8 opponents and 4H/4A each), 12 archived fitting quotes (no direct fixture odds), frozen coefficients.
- **`*_baseline.json`:** Reviewed raw probabilities, goal rates, position/stage distributions, expected points/positions, effective configuration, input hashes, dependency versions and generating revision.

## Absolute drift tolerances

Zero relative tolerance; failures name the exact club/fixture/metric and max delta.

| Quantity | Tolerance | Unit |
| --- | ---: | --- |
| Deterministic outcome or scoreline probability | `0.000001` | 0–1 |
| Expected goal rate | `0.00001` | Goals |
| Simulated position, event, or stage probability | `0.1` | Percentage points (0–100) |
| Simulated expected points / expected position | `0.01` | Points / places |

## Invariants and temporal rules

- **Conservation:** Finite normalized outcome triples and score grids matching blended 1X2; position rows/columns sum to 100%; `p10 <= p90`; UCL `r16 + playoff + out == 100%`, places conserve `8/16/12` and `16/8/4/2/1`, progression is nested (`title <= final <= sf <= qf <= round16 <= top24`, `r16 <= round16`).
- **Eligibility rules:** Domestic fits require `kickoff < reference`; UCL fits require `kickoff < as_of` and `available_at < as_of`; domestic odds require `observed_at <= as_of` and `< kickoff`; UCL fitting quotes require `< as_of` and `< kickoff`; domestic `--as-of` rewind counts completed games at `kickoff + 3h`; played-match refits use 00:00 UTC match day, with UCL xG masked unless `normalize(kickoff) + 1 day < origin`. Mutating ineligible future inputs must produce zero change.

## Updating a baseline

Never rewrite baselines to hide a bug. For an intentional, documented modeling or dependency change, regenerate in the canonical Python 3.12 pinned environment, review the diff, and rerun full `pytest` + contract checks:

```bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 .venv/bin/python - <<'PY'
import importlib.util, json, tempfile, pytest
from pathlib import Path
spec = importlib.util.spec_from_file_location("numerical", "tests/test_numerical_regression.py")
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
for name in ("domestic", "ucl"):
    with tempfile.TemporaryDirectory() as out, pytest.MonkeyPatch.context() as patch:
        actual = mod.run_case(name, Path(out), patch)
        (mod.FIXTURES / f"{name}_baseline.json").write_text(json.dumps({"provenance": mod.provenance(name), "payload": actual["payload"]}, separators=(",", ":")) + "\n")
PY
```
