from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from functools import partial
from multiprocessing import Pool
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from forecast_calibration import backtest_replay as replay
from forecast_calibration.dataset import load_season
from standing_prediction.defaults import CALIBRATION_VERSION, DEFAULT_WEIGHTS, GOAL_SHAPE_ARTIFACT
from standing_prediction.ensemble import blend_probabilities
from standing_prediction.match_forecasts import describe_match

LEAGUES = ("E0", "SP1", "D1", "I1", "F1")
MARKETS = {"over_2_5": "over", "btts": "both"}
ARTIFACT = replay.ROOT / "src/standing_prediction/goal_market_calibration.json"


# Every match of one league-season with its replayed goal matrix and blended no-odds outcome chances.
def replayed_matches(job, *, cache_dir, offline):
    league, season = job
    artifact = json.loads(replay.ARTIFACT.read_text())
    settings = artifact["fit_settings"]
    contents = {url: replay._load_content(Path(cache_dir).resolve(), url, offline)
                for url in replay._input_urls(league, season, settings["prior_seasons"])}

    def read_cached(url, **kwargs):
        if url in contents:
            return contents[url]
        raise FileNotFoundError(f"Missing cached replay input: {url}")

    with patch("standing_prediction.odds.cached_get", read_cached), patch("standing_prediction.xg.cached_get", read_cached):
        history = [load_season(league, year) for year in range(max(2014, season - settings["prior_seasons"]), season + 1)]
    matches = history[-1]
    teams = sorted(set(matches.homeTeam) | set(matches.awayTeam))
    for origin, group in matches.groupby("forecast_at", sort=True):
        cutoff = pd.to_datetime(origin, utc=True)
        try:
            _, model, elo = replay._model_inputs(history, cutoff, teams, settings, artifact)
        except ValueError:
            continue  # No results before the season's first origin.
        for match in group.itertuples(index=False):
            _, matrix = model.score_matrix(match.homeTeam, match.awayTeam)
            lam, mu = model.expected_goals(match.homeTeam, match.awayTeam, shrink=1.0)
            p_elo = elo.predict_probs(match.homeTeam, match.awayTeam)
            p = blend_probabilities(model.match_outcome_probs(match.homeTeam, match.awayTeam), p_elo=p_elo, weights=DEFAULT_WEIGHTS)
            yield {"league": league, "season": season, "forecast_at": cutoff.isoformat(),
                   "utcDate": pd.Timestamp(match.utcDate).isoformat(), "homeTeam": match.homeTeam,
                   "awayTeam": match.awayTeam, "homeGoals": int(match.homeGoals), "awayGoals": int(match.awayGoals),
                   "lam": lam, "mu": mu, "rho": model.rho,
                   "openness": (np.log(lam) + np.log(mu)) / 2 - model.intercept - model.home_advantage / 2,
                   **dict(zip(("elo_home", "elo_draw", "elo_away"), p_elo))}, matrix, p


def replay_goal_markets(job, *, cache_dir, offline):
    rows = []
    for row, matrix, p in replayed_matches(job, cache_dir=cache_dir, offline=offline):
        raw = describe_match(matrix, p, goal_calibration=None)
        rows.append({**row, "over_2_5": raw["over_2_5"], "btts": raw["btts"]})
    return pd.DataFrame(rows)


def _logit(p):
    p = np.clip(np.asarray(p, dtype=float), 1e-9, 1 - 1e-9)
    return np.log(p / (1 - p))


def fit_logistic(p, y):
    x = np.column_stack([np.ones(len(p)), _logit(p)])
    beta = np.array([0.0, 1.0])
    for _ in range(100):
        q = 1 / (1 + np.exp(-x @ beta))
        step = np.linalg.solve((x * (q * (1 - q))[:, None]).T @ x, x.T @ (y - q))
        beta += step
        if np.abs(step).max() < 1e-12:
            break
    return float(beta[0]), float(beta[1])


def recalibrate(p, coefficients):
    return 1 / (1 + np.exp(-(coefficients[0] + coefficients[1] * _logit(p))))


def log_loss(p, y):
    p = np.clip(np.asarray(p, dtype=float), 1e-12, 1 - 1e-12)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def outcomes(frame):
    return {"over": (frame.homeGoals + frame.awayGoals >= 3).to_numpy(float),
            "both": ((frame.homeGoals > 0) & (frame.awayGoals > 0)).to_numpy(float)}


# Expanding window: each test season is recalibrated with coefficients fitted on earlier seasons only.
def evaluate(frame, first_test):
    tests = []
    for season in sorted(s for s in frame.season.unique() if s >= first_test):
        train, test = frame[frame.season < season], frame[frame.season == season].copy()
        y_train = outcomes(train)
        for market, outcome in MARKETS.items():
            test[f"{market}_recalibrated"] = recalibrate(test[market], fit_logistic(train[market], y_train[outcome]))
        tests.append(test)
    test = pd.concat(tests, ignore_index=True)
    y = outcomes(test)
    report = {"test_seasons": sorted(int(s) for s in test.season.unique()), "matches": len(test)}
    for market, outcome in MARKETS.items():
        raw, new = log_loss(test[market], y[outcome]), log_loss(test[f"{market}_recalibrated"], y[outcome])
        by_league_season = pd.Series(new - raw).groupby([test.league, test.season]).mean()
        by_season = pd.Series(new - raw).groupby(test.season).mean()
        report[market] = {
            "observed": float(y[outcome].mean()), "raw_mean": float(test[market].mean()),
            "recalibrated_mean": float(test[f"{market}_recalibrated"].mean()),
            "raw_log_loss": float(raw.mean()), "recalibrated_log_loss": float(new.mean()),
            "change": float((new - raw).mean()),
            "change_se_league_season": float(by_league_season.std(ddof=1) / np.sqrt(len(by_league_season))),
            "league_seasons_improved": f"{int((by_league_season < 0).sum())}/{len(by_league_season)}",
            "seasons_improved": f"{int((by_season < 0).sum())}/{len(by_season)}",
            "raw_slope": fit_logistic(test[market], y[outcome])[1],
            "recalibrated_slope": fit_logistic(test[f"{market}_recalibrated"], y[outcome])[1],
        }
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Fit the logistic recalibration of over 2.5 and both-teams-score.")
    parser.add_argument("--leagues", nargs="+", default=list(LEAGUES))
    parser.add_argument("--seasons", nargs="+", type=int, default=list(range(2015, 2026)))
    parser.add_argument("--first-test", type=int, default=2017)
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache"))
    parser.add_argument("--offline", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--replays", type=Path, default=Path("out/goal-markets/replays.csv"))
    parser.add_argument("--out", type=Path, default=ARTIFACT)
    args = parser.parse_args(argv)

    jobs = [(league, season) for season in args.seasons for league in args.leagues]
    build = partial(replay_goal_markets, cache_dir=args.cache_dir, offline=args.offline)
    with Pool(args.jobs) as pool:
        frame = pd.concat(pool.map(build, jobs), ignore_index=True)
    args.replays.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.replays, index=False)
    y = outcomes(frame)
    markets = {market: dict(zip(("intercept", "slope"), fit_logistic(frame[market], y[outcome])))
               for market, outcome in MARKETS.items()}
    replay_hash = hashlib.sha256(args.replays.read_bytes()).hexdigest()
    report = {
        "schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
        "version": "goals-" + hashlib.sha256(json.dumps([markets, replay_hash], sort_keys=True).encode()).hexdigest()[:12],
        "method": "p' = 1 / (1 + exp(-(intercept + slope * logit(p)))), applied to the score grid's over 2.5 and "
                  "both-teams-score probabilities after its outcomes are matched to the blended forecast.",
        "markets": markets,
        "dataset": {"leagues": args.leagues, "seasons": args.seasons, "matches": len(frame),
                    "origins": "Calibration replay origins: Tuesday and Friday 00:00 UTC before each match.",
                    "weight_calibration_version": CALIBRATION_VERSION, "replays_sha256": replay_hash,
                    "goal_shape_version": GOAL_SHAPE_ARTIFACT.get("version")},
        "evaluation": evaluate(frame, args.first_test),
        "limitations": [
            "Fitted on the five domestic leagues; the Champions League and What if use the same coefficients.",
            "Seasons 2015/16-2025/26 also set the xG weight and scale, which shape the raw score grid.",
            "Score grids, likeliest scores and season simulations keep the raw goal model.",
        ],
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"version": report["version"], "markets": markets, "evaluation": report["evaluation"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
