import json
from pathlib import Path

import numpy as np

_path = Path(__file__).with_name("calibrated_weights.json")
CALIBRATION = json.loads(_path.read_text()) if _path.exists() else {}
DEFAULT_WEIGHTS = CALIBRATION.get("weights", {"main": 0.35, "odds": 0.55, "elo": 0.10})
DEFAULT_XG_WEIGHT = CALIBRATION.get("xg_weight", 0.0)
DEFAULT_XG_SCALE = CALIBRATION.get("xg_scale", 1.0)
CALIBRATION_VERSION = CALIBRATION.get("version")
DEFAULT_FIT = CALIBRATION.get("fit_settings", {"xi": 0.003, "lambda_reg": 0.1, "prior_seasons": 2})

if (set(DEFAULT_WEIGHTS) != {"main", "odds", "elo"}
        or any(not np.isfinite(w) or w < 0 for w in DEFAULT_WEIGHTS.values())
        or not np.isclose(sum(DEFAULT_WEIGHTS.values()), 1)
        or DEFAULT_WEIGHTS["main"] + DEFAULT_WEIGHTS["elo"] <= 0
        or not 0 <= DEFAULT_XG_WEIGHT <= 1
        or not np.isfinite(DEFAULT_XG_SCALE) or DEFAULT_XG_SCALE <= 0):
    raise ValueError("Invalid calibrated forecast defaults.")

# Goal-model shape: openness shrink and binomial goal counts; see docs/goal-shape.md. Absent, the grid is Poisson.
# Domestic models use it; the Champions League keeps the Poisson grid.
_shape_path = Path(__file__).with_name("goal_shape.json")
GOAL_SHAPE_ARTIFACT = json.loads(_shape_path.read_text()) if _shape_path.exists() else {}
GOAL_SHAPE = {"shrink": float(GOAL_SHAPE_ARTIFACT.get("shrink", 1.0)), "trials": GOAL_SHAPE_ARTIFACT.get("trials")}
POISSON = {"shrink": 1.0, "trials": None}
if not 0 < GOAL_SHAPE["shrink"] <= 1 or (GOAL_SHAPE["trials"] is not None and (
        not isinstance(GOAL_SHAPE["trials"], int) or GOAL_SHAPE["trials"] <= 10)):
    raise ValueError("Invalid goal-shape artifact.")


# Logistic recalibration of the displayed goal markets; see docs/goal-market-calibration.md. A map belongs to
# the grid it was fitted on: `shape_version` is that grid's goal-shape version (None for Poisson).
def _goal_map(name, shape_version):
    path = Path(__file__).with_name(name)
    artifact = json.loads(path.read_text()) if path.exists() else {}
    coefficients = {market: (float(values["intercept"]), float(values["slope"]))
                    for market, values in artifact.get("markets", {}).items()}
    if (set(coefficients) - {"over_2_5", "btts"}
            or any(not np.isfinite(a) or not np.isfinite(b) or b <= 0 for a, b in coefficients.values())):
        raise ValueError(f"Invalid goal-market calibration: {name}.")
    if artifact and artifact.get("dataset", {}).get("goal_shape_version") != shape_version:
        raise ValueError(f"{name} was fitted on another goal shape; refit it with football-calibrate-goals.")
    return artifact, coefficients


GOAL_CALIBRATION_ARTIFACT, GOAL_CALIBRATION = _goal_map("goal_market_calibration.json", GOAL_SHAPE_ARTIFACT.get("version"))
# Frozen: the map fitted on the Poisson grid (goals-d0975ac064e9), for the Champions League.
POISSON_GOAL_CALIBRATION_ARTIFACT, POISSON_GOAL_CALIBRATION = _goal_map("goal_market_calibration_poisson.json", None)


def goal_map(shape):
    """The goal-market map artifact and coefficients fitted on a grid with this shape."""
    shape = {"shrink": float(shape["shrink"]), "trials": shape["trials"]}
    if shape == GOAL_SHAPE:
        return GOAL_CALIBRATION_ARTIFACT, GOAL_CALIBRATION
    if shape == POISSON:
        return POISSON_GOAL_CALIBRATION_ARTIFACT, POISSON_GOAL_CALIBRATION
    raise ValueError(f"No goal-market map was fitted on the goal shape {shape}.")
