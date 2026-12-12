import json
from pathlib import Path

import numpy as np

LEAGUES = {
    "PD": {"slug": "la-liga", "name": "La Liga", "country": "Spain", "uk": "SP1", "understat": "La_liga", "espn": "esp.1", "odds": "soccer_spain_la_liga", "espn_scale": 1.117},
    "PL": {"slug": "premier-league", "name": "Premier League", "country": "England", "uk": "E0", "understat": "EPL", "espn": "eng.1", "odds": "soccer_epl", "espn_scale": 1.117},
    "BL1": {"slug": "bundesliga", "name": "Bundesliga", "country": "Germany", "uk": "D1", "understat": "Bundesliga", "espn": "ger.1", "odds": "soccer_germany_bundesliga", "espn_scale": 1.133},
    "SA": {"slug": "serie-a", "name": "Serie A", "country": "Italy", "uk": "I1", "understat": "Serie_A", "espn": "ita.1", "odds": "soccer_italy_serie_a", "espn_scale": 1.169},
    "FL1": {"slug": "ligue-1", "name": "Ligue 1", "country": "France", "uk": "F1", "understat": "Ligue_1", "espn": "fra.1", "odds": "soccer_france_ligue_one", "espn_scale": 1.078},
}


def _load_json(name):
    return json.loads(Path(__file__).with_name(name).read_text())


CALIBRATION = _load_json("calibrated_weights.json")
DEFAULT_WEIGHTS = CALIBRATION["weights"]
DEFAULT_XG_WEIGHT = CALIBRATION["xg_weight"]
DEFAULT_XG_SCALE = CALIBRATION["xg_scale"]
CALIBRATION_VERSION = CALIBRATION.get("version")
DEFAULT_FIT = CALIBRATION["fit_settings"]

if (set(DEFAULT_WEIGHTS) != {"main", "odds", "elo"}
        or any(not np.isfinite(w) or w < 0 for w in DEFAULT_WEIGHTS.values())
        or not np.isclose(sum(DEFAULT_WEIGHTS.values()), 1)
        or DEFAULT_WEIGHTS["main"] + DEFAULT_WEIGHTS["elo"] <= 0
        or not 0 <= DEFAULT_XG_WEIGHT <= 1
        or not np.isfinite(DEFAULT_XG_SCALE) or DEFAULT_XG_SCALE <= 0):
    raise ValueError("Invalid calibrated forecast defaults.")

GOAL_SHAPE_ARTIFACT = _load_json("goal_shape.json")
GOAL_SHAPE = {"shrink": float(GOAL_SHAPE_ARTIFACT["shrink"]), "trials": GOAL_SHAPE_ARTIFACT["trials"]}
POISSON = {"shrink": 1.0, "trials": None}
if not 0 < GOAL_SHAPE["shrink"] <= 1 or (GOAL_SHAPE["trials"] is not None and (
        not isinstance(GOAL_SHAPE["trials"], int) or GOAL_SHAPE["trials"] <= 10)):
    raise ValueError("Invalid goal-shape artifact.")


def _goal_map(name, shape_version):
    artifact = _load_json(name)
    coefficients = {market: (float(v["intercept"]), float(v["slope"])) for market, v in artifact.get("markets", {}).items()}
    if (set(coefficients) - {"over_2_5", "btts"}
            or any(not np.isfinite(a) or not np.isfinite(b) or b <= 0 for a, b in coefficients.values())):
        raise ValueError(f"Invalid goal-market calibration: {name}.")
    if artifact.get("dataset", {}).get("goal_shape_version") != shape_version:
        raise ValueError(f"{name} was fitted on another goal shape; refit it with football-calibrate-goals.")
    return artifact, coefficients


GOAL_CALIBRATION_ARTIFACT, GOAL_CALIBRATION = _goal_map("goal_market_calibration.json", GOAL_SHAPE_ARTIFACT.get("version"))
POISSON_GOAL_CALIBRATION_ARTIFACT, POISSON_GOAL_CALIBRATION = _goal_map("goal_market_calibration_poisson.json", None)


def goal_map(shape):
    shape = {"shrink": float(shape["shrink"]), "trials": shape["trials"]}
    if shape == GOAL_SHAPE:
        return GOAL_CALIBRATION_ARTIFACT, GOAL_CALIBRATION
    if shape == POISSON:
        return POISSON_GOAL_CALIBRATION_ARTIFACT, POISSON_GOAL_CALIBRATION
    raise ValueError(f"No goal-market map was fitted on the goal shape {shape}.")
