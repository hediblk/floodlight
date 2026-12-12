from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from standing_prediction.defaults import GOAL_CALIBRATION, goal_map
from standing_prediction.dixon_coles import blend_probabilities, outcome_probs_from_matrix
from standing_prediction.odds import match_odds

TOP_SCORELINES = 4
PLAYED_FORECAST_RULE = "Played matches are forecast from models fitted at 00:00 UTC on match day, using only earlier results."
GOAL_CELL_GROUPS = ([c for c in range(12) if c & 2], [c for c in range(12) if not c & 2],
                    [c for c in range(12) if c & 1], [c for c in range(12) if not c & 1])
RAKE_SWEEPS, RAKE_TOLERANCE = 1000, 1e-12


def scoreline_distribution(matrix, p_outcome):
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


def goal_cells(shape):
    home, away = np.indices(shape)
    return 4 * (np.sign(away - home) + 1) + 2 * (home + away >= 3) + ((home > 0) & (away > 0))


def rake_goal_markets(dist, goal_calibration):
    dist = np.asarray(dist, dtype=float)
    cells = goal_cells(dist.shape)
    mass = np.bincount(cells.ravel(), weights=dist.ravel(), minlength=12).tolist()
    over_cells, under_cells, both_cells, not_both_cells = GOAL_CELL_GROUPS
    over = calibrate_goal_market(sum(mass[c] for c in over_cells), goal_calibration.get("over_2_5"))
    both = calibrate_goal_market(sum(mass[c] for c in both_cells), goal_calibration.get("btts"))
    steps = [(over_cells, over), (under_cells, 1 - over), (both_cells, both), (not_both_cells, 1 - both)]
    steps += [(g, sum(mass[c] for c in g)) for g in ([0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11])]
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


def forecast_grid(matrix, p_outcome, goal_calibration=GOAL_CALIBRATION):
    dist = scoreline_distribution(matrix, p_outcome)
    return rake_goal_markets(dist, goal_calibration) if goal_calibration else dist


def describe_match(matrix, p_outcome, *, score=None, top=TOP_SCORELINES, goal_calibration=GOAL_CALIBRATION):
    dist = forecast_grid(matrix, p_outcome, goal_calibration)
    goals = np.arange(dist.shape[0])
    best = np.argsort(-dist, axis=None, kind="stable")[:top]
    p_home, p_draw, p_away = (float(p) for p in p_outcome)
    home, away = np.indices(dist.shape)
    within = np.where((home > away, home == away, home < away)[int(np.argmax(p_outcome))], dist, -1.0)
    ph, pa = np.unravel_index(int(np.argmax(within)), dist.shape)
    out = {
        "p_home": p_home, "p_draw": p_draw, "p_away": p_away,
        "exp_home_goals": float(dist.sum(axis=1) @ goals), "exp_away_goals": float(dist.sum(axis=0) @ goals),
        "btts": float(dist[1:, 1:].sum()), "over_2_5": float(dist[np.add.outer(goals, goals) >= 3].sum()),
        "scorelines": [[int(h), int(a), float(dist[h, a])] for h, a in zip(*np.unravel_index(best, dist.shape))],
        "pick_score": [int(ph), int(pa), float(dist[ph, pa])],
    }
    if score is not None:
        hg, ag = (int(v) for v in score)
        out["p_score"] = float(dist[hg, ag]) if hg < dist.shape[0] and ag < dist.shape[1] else 0.0
    return out


def score_fixtures(fixtures, *, model, elo_fn, forecast_at, weights, odds=None, max_goals=10,
                   goal_calibration=GOAL_CALIBRATION, score_fn=None, neutral_fn=None):
    lookup = match_odds(fixtures, odds, as_of=forecast_at) if odds is not None else {}
    iso = pd.Timestamp(forecast_at).isoformat()
    forecasts = []
    for row in fixtures.to_dict("records"):
        home, away = str(row["homeTeam"]), str(row["awayTeam"])
        neutral = neutral_fn(row) if neutral_fn is not None else False
        kwargs = {"neutral": neutral} if neutral_fn is not None else {}
        _, matrix = model.score_matrix(home, away, max_goals=max_goals, **kwargs)
        p_elo = elo_fn(home, away, neutral=neutral) if neutral_fn is not None else elo_fn(home, away)
        p = blend_probabilities(outcome_probs_from_matrix(matrix), p_elo=p_elo, p_odds=lookup.get((home, away)), weights=weights)
        score = score_fn(row) if score_fn is not None else ((row["homeGoals"], row["awayGoals"]) if row.get("status") == "FINISHED" else None)
        forecasts.append({"forecast_at": iso, "elo": list(p_elo), **describe_match(matrix, p, score=score, goal_calibration=goal_calibration)})
    return forecasts


def match_days(fixtures):
    return pd.to_datetime(fixtures["utcDate"], utc=True).dt.floor("D")


def forecast_played(played, fit, forecast):
    out = {}
    if played.empty:
        return out
    for origin, group in played.groupby(match_days(played), sort=True):
        model = fit(origin)
        if model is not None:
            out.update(zip(group.index, forecast(model, group, origin)))
    return out


def match_records(fixtures, forecasts, columns):
    cols = [c for c in columns if c in fixtures.columns]
    return [{**{c: _plain(row.get(c)) for c in cols}, **forecasts.get(i, {})} for i, row in fixtures.iterrows()]


def write_match_forecasts(path, records, metadata):
    Path(path).write_text(json.dumps({**metadata, "matches": records}, ensure_ascii=False, allow_nan=False, default=_plain) + "\n")


def _plain(value):
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.isoformat()
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return None if not math.isfinite(value) else float(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def matchup_params(dc, elo, weights, *, teams, generated_at, as_of, rate_bounds=None, max_goals=10):
    main, elo_w = float(weights.get("main", 0.0)), float(weights.get("elo", 0.0))
    return {
        "generated_at": generated_at, "as_of": as_of, "max_goals": max_goals,
        "rate_bounds": list(rate_bounds) if rate_bounds is not None else None,
        "intercept": float(dc.intercept), "home_advantage": float(dc.home_advantage), "rho": float(dc.rho),
        "goal_shape": dc.shape, "goal_calibration": goal_map(dc.shape)[0].get("markets", {}),
        "elo": {"home_advantage": float(elo.home_advantage), "draw_base": float(elo.draw_base), "draw_scale": float(elo.draw_scale)},
        "weights": {"main": main / (main + elo_w), "elo": elo_w / (main + elo_w)},
        "teams": {t: {"attack": float(dc.attack[dc.team_index[t]]), "defense": float(dc.defense[dc.team_index[t]]),
                      "elo": float(elo.ratings.get(t, 1500.0))} for t in teams if t in dc.team_index},
        "reference": [],
    }


def single_reference(model, elo, weights, home, away, *, neutral=False, max_goals=10):
    kwargs = {"neutral": neutral} if neutral else {}
    _, matrix = model.score_matrix(home, away, max_goals=max_goals, **kwargs)
    p = blend_probabilities(outcome_probs_from_matrix(matrix), p_elo=elo(home, away), weights=weights)
    gc = goal_map(model.shape)[1]
    dist, grid = scoreline_distribution(matrix, p), forecast_grid(matrix, p, gc)
    shown = describe_match(matrix, p, goal_calibration=gc)
    return {"kind": "single", "home": home, "away": away, "neutral": neutral, "p": list(p),
            "rates": list(model.expected_goals(home, away, **kwargs)), "score_1_1": float(dist[1, 1]),
            "over_2_5": shown["over_2_5"], "btts": shown["btts"], "raked_1_1": float(grid[1, 1]),
            "exp_goals": [shown["exp_home_goals"], shown["exp_away_goals"]],
            "clean_sheets": [float(grid[:, 0].sum()), float(grid[0].sum())]}


def write_matchup_params(path, params):
    Path(path).write_text(json.dumps(params, ensure_ascii=False, allow_nan=False) + "\n")
