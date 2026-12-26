from __future__ import annotations

import argparse
from datetime import datetime, timezone
from functools import partial
import json
from multiprocessing import Pool
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from forecast_calibration.calibrate import CALIBRATION_LEAGUES, ROOT, dc_prefix, feature_code_hash, load_season
from standing_prediction.defaults import CALIBRATION_VERSION, DEFAULT_WEIGHTS, GOAL_CALIBRATION_ARTIFACT, GOAL_SHAPE_ARTIFACT
from standing_prediction.dixon_coles import blend_probabilities, outcome_probs_from_matrix, score_matrix_from_rates
from standing_prediction.match_forecasts import describe_match, forecast_grid
from standing_prediction.odds import FOOTBALL_DATA_UK_BASE, _football_data_uk_season_code
from standing_prediction.predict_positions import fit_model_components
from standing_prediction.utils import cache_max_age, cached_get, digest
from standing_prediction.xg import blend_xg_strengths

ARTIFACT = ROOT / "src/standing_prediction/calibrated_weights.json"
GOAL_MARKET_ARTIFACT = ROOT / "src/standing_prediction/goal_market_calibration.json"
MATCH_KEYS = ["utcDate", "homeTeam", "awayTeam"]
MARKETS = {"over_2_5": "over", "btts": "both"}
MARGINS = range(-5, 6)  # Home goals minus away goals; the ends include every bigger margin.
OUTPUT_COLUMNS = [
    "league", "season", "utcDate", "forecast_at", "homeTeam", "awayTeam", "homeGoals", "awayGoals",
    "home_xg", "away_xg", "p_h", "p_d", "p_a", "elo_h", "elo_d", "elo_a", "exp_home", "exp_away",
    "o25", *(f"margin_{m}" for m in MARGINS),
]


def _load_content(cache_dir, url, offline):
    folder = Path(cache_dir) / "football-data-uk"
    if offline:
        try:
            key = digest(json.dumps([url, {}], sort_keys=True))
            return json.loads((folder / f"{key}.json").read_text())["content"]
        except (OSError, ValueError, KeyError, TypeError):
            raise FileNotFoundError(f"Missing cached replay input: {url}") from None
    season = 2000 + int(url.rstrip("/").split("/")[-2][:2])
    try:
        return cached_get(url, cache_dir=str(folder), max_age=cache_max_age(season))
    except RuntimeError as exc:
        raise RuntimeError(f"Replay source unavailable: {url} ({exc})") from None


def _input_urls(league, season, prior_seasons):
    return [f"{FOOTBALL_DATA_UK_BASE}/{_football_data_uk_season_code(yr)}/{league}.csv"
            for yr in range(max(2014, season - prior_seasons), season + 1)]


def _load_history(league, season, cache_dir, settings, offline):
    cache_dir = Path(cache_dir).resolve()
    urls = _input_urls(league, season, settings["prior_seasons"])
    contents = {url: _load_content(cache_dir, url, offline) for url in urls}

    def read_cached(url, **kwargs):
        if url in contents:
            return contents[url]
        if offline:
            raise FileNotFoundError(f"Missing cached replay input: {url}")
        kwargs.pop("cache_dir", None)
        return cached_get(url, cache_dir=str(cache_dir / "football-data-uk"), **kwargs)

    with patch("standing_prediction.odds.cached_get", read_cached):
        history = [load_season(league, yr) for yr in range(max(2014, season - settings["prior_seasons"]), season + 1)]
    return history, contents


def _model_inputs(history, origin, teams, settings, artifact):
    prior = pd.concat(history, ignore_index=True)
    train = prior[(prior.available_at <= origin) & (prior.utcDate < origin)]
    if train.empty:
        raise ValueError(f"No eligible training results before {origin}.")
    dc, elo, xg = fit_model_components(train, teams=teams, reference_date=origin,
                                       xi=settings["xi"], lambda_reg=settings["lambda_reg"], xg=True)
    return train, blend_xg_strengths(dc, xg, artifact["xg_weight"], artifact["xg_scale"]), elo


def margin_chances(grid):
    margin = np.clip(np.subtract.outer(*map(np.arange, grid.shape)), MARGINS[0], MARGINS[-1])
    return {f"margin_{m}": float(grid[margin == m].sum()) for m in MARGINS}


def replay_season(league, season, cache_dir, out_dir, features=None, offline=True):
    out_dir = Path(out_dir).resolve()
    artifact = json.loads(ARTIFACT.read_text())
    settings = artifact["fit_settings"]
    history, contents = _load_history(league, season, cache_dir, settings, offline)
    signature = {
        "inputs": {url: digest(c) for url, c in contents.items()},
        "artifact": digest(ARTIFACT), "code": digest(Path(__file__)),
        "match_forecasts_code": digest(ROOT / "src/standing_prediction/match_forecasts.py"),
        "feature_code": feature_code_hash(),
        "features": digest(features.to_csv(index=False)) if features is not None else None,
        "goal_shape": GOAL_SHAPE_ARTIFACT.get("version"), "goal_calibration": GOAL_CALIBRATION_ARTIFACT.get("version"),
    }
    part = out_dir / "parts" / f"{league}_{season}.csv"
    stamp = part.with_suffix(".json")
    if part.exists() and stamp.exists():
        try:
            saved = json.loads(stamp.read_text())
            if saved["signature"] == signature and saved["output_sha256"] == digest(part):
                return pd.read_csv(part, parse_dates=["utcDate", "forecast_at"], float_precision="round_trip")
        except (OSError, ValueError, KeyError, TypeError):
            pass

    matches = history[-1]
    teams = sorted(set(matches.homeTeam) | set(matches.awayTeam))
    if features is not None:
        sel = features[(features.league == league) & (features.season == season)].copy()
        if sel.empty:
            raise ValueError(f"No saved calibration features for {league}/{season}.")
        sel["utcDate"] = pd.to_datetime(sel.utcDate, utc=True)
        source = sel.merge(matches, on=MATCH_KEYS, suffixes=("", "_source"), validate="one_to_one")
        if len(source) != len(sel):
            raise ValueError(f"Saved features do not cover the source fixtures for {league}/{season}.")
        truth = np.where(source.homeGoals > source.awayGoals, 0, np.where(source.homeGoals == source.awayGoals, 1, 2))
        if not np.array_equal(truth, source.y.to_numpy()):
            raise ValueError(f"Results differ from saved features for {league}/{season}.")
        source = source.sort_values("forecast_at").reset_index(drop=True)
    else:
        source = matches.copy()

    rows = []
    for origin, group in source.groupby("forecast_at", sort=True):
        cutoff = pd.to_datetime(origin, utc=True)
        if not (pd.to_datetime(group.utcDate, utc=True) > cutoff).all():
            raise ValueError(f"Forecast origin is at or after kickoff for {league}/{season}.")
        train, model, elo = _model_inputs(history, cutoff, teams, settings, artifact)
        if features is not None:
            if not group.training_matches.eq(len(train)).all() or not pd.to_datetime(group.training_last_available_at, utc=True).eq(train.available_at.max()).all():
                raise ValueError(f"Training provenance differs from saved features for {league}/{season}.")
        for m in group.to_dict("records"):
            home, away = m["homeTeam"], m["awayTeam"]
            dc_probs, elo_probs = np.asarray(model.match_outcome_probs(home, away)), np.asarray(elo.predict_probs(home, away))
            if features is not None:
                prefix = dc_prefix(artifact["xg_weight"], artifact["xg_scale"])
                saved_dc = np.asarray([m[f"{prefix}_{c}"] for c in "hda"], dtype=float)
                saved_elo = np.asarray([m[f"elo_{c}"] for c in "hda"], dtype=float)
                lam, mu = model.expected_goals(home, away, shrink=1.0)
                pois = np.asarray(outcome_probs_from_matrix(score_matrix_from_rates(lam, mu, model.rho, trials=None)[1]))
                if (drift := max(np.max(np.abs(pois - saved_dc)), np.max(np.abs(elo_probs - saved_elo)))) > 1e-6:
                    raise ValueError(f"Replay probability drift {league}/{season}: {drift}")
                elo_probs = saved_elo
            probs = blend_probabilities(dc_probs, p_elo=elo_probs, weights=artifact["no_odds_weights"])
            matrix = model.score_matrix(home, away)[1]
            described = describe_match(matrix, probs)
            rows.append({
                "league": league, "season": season, "utcDate": m["utcDate"], "forecast_at": cutoff,
                "homeTeam": home, "awayTeam": away, "homeGoals": m["homeGoals"], "awayGoals": m["awayGoals"],
                "home_xg": m["home_xg"], "away_xg": m["away_xg"],
                **dict(zip(("p_h", "p_d", "p_a"), probs)), **dict(zip(("elo_h", "elo_d", "elo_a"), elo_probs)),
                "exp_home": described["exp_home_goals"], "exp_away": described["exp_away_goals"],
                "o25": described["over_2_5"], **margin_chances(forecast_grid(matrix, probs)),
            })
    frame = pd.DataFrame(rows, columns=OUTPUT_COLUMNS)
    part.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(part, index=False)
    stamp.write_text(json.dumps({"signature": signature, "output_sha256": digest(part)}, indent=2) + "\n")
    return pd.read_csv(part, parse_dates=["utcDate", "forecast_at"], float_precision="round_trip")


def replayed_matches(job, *, cache_dir, offline):
    league, season = job
    artifact = json.loads(ARTIFACT.read_text())
    settings = artifact["fit_settings"]
    history, _ = _load_history(league, season, cache_dir, settings, offline)
    matches = history[-1]
    teams = sorted(set(matches.homeTeam) | set(matches.awayTeam))
    for origin, group in matches.groupby("forecast_at", sort=True):
        cutoff = pd.to_datetime(origin, utc=True)
        try:
            _, model, elo = _model_inputs(history, cutoff, teams, settings, artifact)
        except ValueError:
            continue
        for m in group.itertuples(index=False):
            _, matrix = model.score_matrix(m.homeTeam, m.awayTeam)
            lam, mu = model.expected_goals(m.homeTeam, m.awayTeam, shrink=1.0)
            p_elo = elo.predict_probs(m.homeTeam, m.awayTeam)
            p = blend_probabilities(model.match_outcome_probs(m.homeTeam, m.awayTeam), p_elo=p_elo, weights=DEFAULT_WEIGHTS)
            yield {"league": league, "season": season, "forecast_at": cutoff.isoformat(),
                   "utcDate": pd.Timestamp(m.utcDate).isoformat(), "homeTeam": m.homeTeam, "awayTeam": m.awayTeam,
                   "homeGoals": int(m.homeGoals), "awayGoals": int(m.awayGoals), "lam": lam, "mu": mu, "rho": model.rho,
                   "openness": (np.log(lam) + np.log(mu)) / 2 - model.intercept - model.home_advantage / 2,
                   **dict(zip(("elo_home", "elo_draw", "elo_away"), p_elo))}, matrix, p


def _replay_goal_markets(job, *, cache_dir, offline):
    return pd.DataFrame([{**row, "over_2_5": (raw := describe_match(mat, p, goal_calibration=None))["over_2_5"], "btts": raw["btts"]}
                         for row, mat, p in replayed_matches(job, cache_dir=cache_dir, offline=offline)])


def _logit(p):
    p = np.clip(np.asarray(p, dtype=float), 1e-9, 1 - 1e-9)
    return np.log(p / (1 - p))


def fit_logistic(p, y):
    x, beta = np.column_stack([np.ones(len(p)), _logit(p)]), np.array([0.0, 1.0])
    for _ in range(100):
        q = 1 / (1 + np.exp(-x @ beta))
        step = np.linalg.solve((x * (q * (1 - q))[:, None]).T @ x, x.T @ (y - q))
        beta += step
        if np.abs(step).max() < 1e-12:
            break
    return float(beta[0]), float(beta[1])


def main_goal_markets(argv=None):
    parser = argparse.ArgumentParser(description="Fit the logistic recalibration of over 2.5 and both-teams-score.")
    parser.add_argument("--leagues", nargs="+", default=list(CALIBRATION_LEAGUES))
    parser.add_argument("--seasons", nargs="+", type=int, default=list(range(2015, 2026)))
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache"))
    parser.add_argument("--offline", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--replays", type=Path, default=Path("out/goal-markets/replays.csv"))
    parser.add_argument("--out", type=Path, default=GOAL_MARKET_ARTIFACT)
    args = parser.parse_args(argv)
    jobs = [(lg, s) for s in args.seasons for lg in args.leagues]
    with Pool(args.jobs) as pool:
        frame = pd.concat(pool.map(partial(_replay_goal_markets, cache_dir=args.cache_dir, offline=args.offline), jobs), ignore_index=True)
    args.replays.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.replays, index=False)
    y = {"over": (frame.homeGoals + frame.awayGoals >= 3).to_numpy(float),
         "both": ((frame.homeGoals > 0) & (frame.awayGoals > 0)).to_numpy(float)}
    markets = {mkt: dict(zip(("intercept", "slope"), fit_logistic(frame[mkt], y[out]))) for mkt, out in MARKETS.items()}
    artifact = {
        "schema_version": 1, "version": "goals-" + digest(json.dumps([markets, digest(args.replays)], sort_keys=True))[:12],
        "created_at": datetime.now(timezone.utc).isoformat(), "markets": markets,
        "dataset": {"goal_shape_version": GOAL_SHAPE_ARTIFACT.get("version")},
    }
    args.out.write_text(json.dumps(artifact, indent=2) + "\n")
    print(json.dumps({**artifact, "weight_calibration_version": CALIBRATION_VERSION}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main_goal_markets())
