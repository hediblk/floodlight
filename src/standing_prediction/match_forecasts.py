"""Per-fixture forecasts: outcome chances, expected goals and the likeliest scores.

A forecast starts from the season simulation's scoreline law: the blended home/draw/away
probabilities, with the score drawn from the goal model's distribution within that
outcome. The displayed grid is then raked so over 2.5 and both-teams-score match their
saved recalibration; the season simulation keeps the unraked grid. Played matches are
forecast from a model fitted at 00:00 UTC on their match day, so each one only uses
results known before kickoff.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from standing_prediction.defaults import GOAL_CALIBRATION

TOP_SCORELINES = 4


def scoreline_distribution(matrix, p_outcome):
    """Rescale a home-by-away goal matrix so its home-win, draw and away-win mass equals `p_outcome`."""
    matrix = np.asarray(matrix, dtype=float)
    home, away = np.indices(matrix.shape)
    out = np.zeros_like(matrix)
    for mask, p in zip((home > away, home == away, home < away), p_outcome):
        mass = matrix[mask].sum()
        if mass <= 0 or not np.isfinite(mass):
            raise ValueError("The score model assigned no finite mass to an outcome.")
        out[mask] = matrix[mask] * (p / mass)
    return out / out.sum()


def calibrate_goal_market(p, coefficients):
    if not coefficients:
        return float(p)
    intercept, slope = coefficients
    p = min(max(float(p), 1e-9), 1 - 1e-9)
    return float(1 / (1 + math.exp(-(intercept + slope * math.log(p / (1 - p))))))


# Each score's cell: 4 · outcome (home win, draw, away win) + 2 · over 2.5 + both teams score.
def goal_cells(shape):
    home, away = np.indices(shape)
    return 4 * (np.sign(away - home) + 1) + 2 * (home + away >= 3) + ((home > 0) & (away > 0))


GOAL_CELL_GROUPS = ([c for c in range(12) if c & 2], [c for c in range(12) if not c & 2],
                    [c for c in range(12) if c & 1], [c for c in range(12) if not c & 1])
RAKE_SWEEPS, RAKE_TOLERANCE = 1000, 1e-12


# The smallest change to `dist` (minimum KL divergence) that keeps its home/draw/away masses and moves its
# over 2.5 and both-teams-score masses to their recalibrated values: iterative proportional fitting over the
# 12 cells, outcomes fitted last so they always hold. site/assets/matchup-engine.js `rake` mirrors it step for step.
def rake_goal_markets(dist, goal_calibration):
    dist = np.asarray(dist, dtype=float)
    cells = goal_cells(dist.shape)
    mass = np.bincount(cells.ravel(), weights=dist.ravel(), minlength=12).tolist()
    over_cells, under_cells, both_cells, not_both_cells = GOAL_CELL_GROUPS
    over = calibrate_goal_market(sum(mass[c] for c in over_cells), goal_calibration.get("over_2_5"))
    both = calibrate_goal_market(sum(mass[c] for c in both_cells), goal_calibration.get("btts"))
    steps = [(over_cells, over), (under_cells, 1 - over), (both_cells, both), (not_both_cells, 1 - both)]
    steps += [(group, sum(mass[c] for c in group)) for group in ([0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11])]
    q = list(mass)
    for _ in range(RAKE_SWEEPS):
        for group, target in steps:
            total = sum(q[c] for c in group)
            if total > 0:
                for c in group:
                    q[c] *= target / total
        if max(abs(sum(q[c] for c in over_cells) - over), abs(sum(q[c] for c in both_cells) - both)) <= RAKE_TOLERANCE:
            break
    factor = np.array([q[c] / mass[c] if mass[c] > 0 else 0.0 for c in range(12)])
    out = dist * factor[cells]
    return out / out.sum()


# The displayed score grid: the goal model matched to the blended outcomes, then raked to the recalibrated goal markets.
def forecast_grid(matrix, p_outcome, goal_calibration=GOAL_CALIBRATION):
    dist = scoreline_distribution(matrix, p_outcome)
    return rake_goal_markets(dist, goal_calibration) if goal_calibration else dist


def describe_match(matrix, p_outcome, *, score=None, top=TOP_SCORELINES, goal_calibration=GOAL_CALIBRATION):
    """Outcome chances, expected goals, likeliest scorelines and goal markets for one fixture.

    `pick_score` is the likeliest scoreline within the likeliest outcome, so the predicted
    score never contradicts the predicted result (the overall likeliest score is often a draw
    even when a win is the likelier outcome, because draws spread over fewer scorelines).
    With `score` (home, away goals), also the probability the model gave that exact score.
    Every field comes from one grid, raked so both-teams-score and over 2.5 match `goal_calibration`;
    None keeps the goal model's raw grid.
    """
    dist = forecast_grid(matrix, p_outcome, goal_calibration)
    goals = np.arange(dist.shape[0])
    best = np.argsort(-dist, axis=None, kind="stable")[:top]
    p_home, p_draw, p_away = (float(p) for p in p_outcome)
    home, away = np.indices(dist.shape)
    favourite = int(np.argmax(p_outcome))
    within = np.where((home > away, home == away, home < away)[favourite], dist, -1.0)
    ph, pa = np.unravel_index(int(np.argmax(within)), dist.shape)
    out = {
        "p_home": p_home, "p_draw": p_draw, "p_away": p_away,
        "exp_home_goals": float(dist.sum(axis=1) @ goals), "exp_away_goals": float(dist.sum(axis=0) @ goals),
        "btts": float(dist[1:, 1:].sum()), "over_2_5": float(dist[np.add.outer(goals, goals) >= 3].sum()),
        "scorelines": [[int(h), int(a), float(dist[h, a])] for h, a in zip(*np.unravel_index(best, dist.shape))],
        "pick_score": [int(ph), int(pa), float(dist[ph, pa])],
    }
    if score is not None:
        hg, ag = (int(value) for value in score)
        out["p_score"] = float(dist[hg, ag]) if hg < dist.shape[0] and ag < dist.shape[1] else 0.0
    return out


def match_days(fixtures):
    """Forecast origins for played fixtures: 00:00 UTC on each kickoff's day."""
    return pd.to_datetime(fixtures["utcDate"], utc=True).dt.floor("D")


def forecast_played(played, fit, forecast):
    """Forecast each played fixture from a model fitted at 00:00 UTC on its match day.

    `fit(origin)` returns a model fitted only on results before `origin`, or None when
    there is nothing to fit. `forecast(model, fixtures, origin)` returns one forecast per
    fixture, in order. Returns forecasts keyed by the fixtures' index labels.
    """
    out = {}
    if played.empty:
        return out
    for origin, group in played.groupby(match_days(played), sort=True):
        model = fit(origin)
        if model is not None:
            out.update(zip(group.index, forecast(model, group, origin)))
    return out


def match_records(fixtures, forecasts, columns):
    """JSON-ready rows for every fixture, each with its forecast fields (missing values become None)."""
    rows = []
    for index, row in fixtures.iterrows():
        record = {column: _plain(row.get(column)) for column in columns if column in fixtures.columns}
        record.update(forecasts.get(index, {}))
        rows.append(record)
    return rows


def write_match_forecasts(path, records, metadata):
    payload = {**metadata, "matches": records}
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, default=_plain) + "\n")


def _plain(value):
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.isoformat()
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return None if not math.isfinite(value) else float(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value
