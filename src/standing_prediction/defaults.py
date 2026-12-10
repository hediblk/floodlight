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

# Logistic recalibration of the displayed goal markets; see docs/goal-market-calibration.md.
_goals_path = Path(__file__).with_name("goal_market_calibration.json")
GOAL_CALIBRATION_ARTIFACT = json.loads(_goals_path.read_text()) if _goals_path.exists() else {}
GOAL_CALIBRATION = {market: (float(values["intercept"]), float(values["slope"]))
                    for market, values in GOAL_CALIBRATION_ARTIFACT.get("markets", {}).items()}
if (set(GOAL_CALIBRATION) - {"over_2_5", "btts"}
        or any(not np.isfinite(a) or not np.isfinite(b) or b <= 0 for a, b in GOAL_CALIBRATION.values())):
    raise ValueError("Invalid goal-market calibration.")

# Goal-model shape: openness shrink and binomial goal counts; see docs/goal-shape.md. Absent, the grid is Poisson.
_shape_path = Path(__file__).with_name("goal_shape.json")
GOAL_SHAPE_ARTIFACT = json.loads(_shape_path.read_text()) if _shape_path.exists() else {}
GOAL_SHAPE = {"shrink": float(GOAL_SHAPE_ARTIFACT.get("shrink", 1.0)), "trials": GOAL_SHAPE_ARTIFACT.get("trials")}
if not 0 < GOAL_SHAPE["shrink"] <= 1 or (GOAL_SHAPE["trials"] is not None and (
        not isinstance(GOAL_SHAPE["trials"], int) or GOAL_SHAPE["trials"] <= 10)):
    raise ValueError("Invalid goal-shape artifact.")
# The goal-market map belongs to the grid it was fitted on.
if GOAL_CALIBRATION_ARTIFACT and GOAL_CALIBRATION_ARTIFACT.get("dataset", {}).get("goal_shape_version") != GOAL_SHAPE_ARTIFACT.get("version"):
    raise ValueError("The goal-market map was fitted on another goal shape; refit it with football-calibrate-goals.")
