from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv

from standing_prediction.data import FootballDataClient, standings_from_matches, validate_schedule
from standing_prediction.defaults import CALIBRATION_VERSION, DEFAULT_FIT, DEFAULT_WEIGHTS, DEFAULT_XG_SCALE, DEFAULT_XG_WEIGHT, LEAGUES
from standing_prediction.dixon_coles import blend_probabilities
from standing_prediction.odds import match_odds
from standing_prediction.predict_positions import (
    _parse_weights, build_fixture_specs, fit_prediction_models, load_history, load_season_results,
)
from standing_prediction.simulate import rank_table, simulate_season_scores

LOG = logging.getLogger(__name__)


def _log_loss(y, p):
    p = np.asarray(p, dtype=float)
    p = p / np.where(p.sum(axis=1, keepdims=True) > 0, p.sum(axis=1, keepdims=True), 1.0)
    return float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-15, 1.0)).mean())


def snapshot_split(matches, cutoff_matchday):
    matches = matches.assign(utcDate=pd.to_datetime(matches["utcDate"], utc=True)).sort_values("utcDate").reset_index(drop=True)
    teams = sorted(set(matches["homeTeam"]) | set(matches["awayTeam"]))
    target_count = cutoff_matchday * (len(teams) // 2)
    if target_count >= len(matches):
        return None
    cutoff = matches.iloc[target_count - 1]["utcDate"].normalize() + pd.Timedelta(days=1)
    train, future = matches[matches["utcDate"] < cutoff].copy(), matches[matches["utcDate"] >= cutoff].copy()
    return None if future.empty else (teams, cutoff, train, future)


def snapshot_features(matches, *, season, competition="PD", cutoff_matchday=10, history=None,
                      xi=DEFAULT_FIT["xi"], lambda_reg=DEFAULT_FIT["lambda_reg"], weights=None, odds=None,
                      xg_weight=DEFAULT_XG_WEIGHT, xg_scale=DEFAULT_XG_SCALE):
    split = snapshot_split(matches, cutoff_matchday)
    if split is None:
        return pd.DataFrame(), None, None, None
    teams, cutoff, train, future = split
    standings = standings_from_matches(train, teams=teams)
    dc, elo = fit_prediction_models(train, teams=teams, history=history, reference_date=cutoff,
                                    xi=xi, lambda_reg=lambda_reg, xg_weight=xg_weight, xg_scale=xg_scale)
    lookup = match_odds(future, odds, as_of=cutoff) if odds is not None else {}
    rows = []
    for m in future.itertuples():
        p_dc = dc.match_outcome_probs(m.homeTeam, m.awayTeam)
        p_elo = elo.predict_probs(m.homeTeam, m.awayTeam)
        p_book = lookup.get((m.homeTeam, m.awayTeam))
        p_blend = blend_probabilities(p_dc, p_odds=p_book, p_elo=p_elo, weights=weights or DEFAULT_WEIGHTS)
        row = {"season": season, "cutoff_round": cutoff_matchday, "forecast_at": cutoff.isoformat(),
               "utcDate": m.utcDate.isoformat(), "homeTeam": m.homeTeam, "awayTeam": m.awayTeam,
               "y": 0 if m.homeGoals > m.awayGoals else 1 if m.homeGoals == m.awayGoals else 2}
        for name, probs in (("dc", p_dc), ("elo", p_elo), ("book", p_book or (np.nan,) * 3), ("blend", p_blend)):
            row.update({f"{name}_{c}": v for c, v in zip("hda", probs)})
        rows.append(row)
    return pd.DataFrame(rows), standings, future, (dc, elo, cutoff)


def match_metrics(frame):
    results, y = {}, frame["y"].to_numpy(dtype=int)
    actual = np.eye(3)[y]
    for name in ("dc", "elo", "blend"):
        cols = [f"{name}_{c}" for c in "hda"]
        if set(cols).issubset(frame.columns):
            p = frame[cols].to_numpy(dtype=float)
            results[f"{name}_log_loss"] = _log_loss(y, p)
            results[f"{name}_brier"] = float(np.mean(np.square(p - actual).sum(axis=1)))
    available = np.isfinite(frame[[f"book_{c}" for c in "hda"]]).all(axis=1)
    results["odds_matched"] = int(available.sum())
    if available.any():
        for name in ("dc", "elo", "blend", "book"):
            results[f"{name}_log_loss_odds_subset"] = _log_loss(y[available], frame.loc[available, [f"{name}_{c}" for c in "hda"]].to_numpy(dtype=float))
    return results


def position_metrics(probabilities, points, actual_order, actual_standings):
    n = len(probabilities)
    rank = np.array([actual_order.index(team) + 1 for team in probabilities.index])
    p = probabilities.to_numpy(dtype=float)
    cum_actual = np.arange(1, n + 1)[None, :] >= rank[:, None]
    actual_pts = actual_standings.set_index("team").loc[probabilities.index, "points"].to_numpy()
    res = {
        "position_rps": float(np.square(p.cumsum(axis=1)[:, :-1] - cum_actual[:, :-1]).sum(axis=1).mean() / (n - 1)),
        "position_log_loss": float(-np.log(np.clip(p[np.arange(n), rank - 1], 1e-12, 1)).mean()),
        "expected_position_mae": float(np.abs(p @ np.arange(1, n + 1) - rank).mean()),
        "expected_points_mae": float(np.abs(points.mean(axis=0) - actual_pts).mean()),
    }
    for name, pred, act in (("title", p[:, 0], rank == 1),
                            ("top_four", p[:, :min(4, n)].sum(axis=1), rank <= min(4, n)),
                            ("bottom_three", p[:, max(0, n - 3):].sum(axis=1), rank > max(0, n - 3))):
        res[f"{name}_brier"] = float(np.square(pred - act).mean())
    return res


def run_backtest(*, competition="PD", seasons, cutoffs=(5, 10, 20, 30), n_sim=2000, seed=7, prior_seasons=2,
                 xi=DEFAULT_FIT["xi"], lambda_reg=DEFAULT_FIT["lambda_reg"], weights=None, odds_snapshot=None,
                 use_odds=False, out_dir=Path("out/backtests"), cache=True,
                 xg_weight=DEFAULT_XG_WEIGHT, xg_scale=DEFAULT_XG_SCALE):
    client = FootballDataClient(use_cache=cache) if os.getenv("FOOTBALL_DATA_API_KEY") else None
    odds = pd.read_csv(odds_snapshot) if use_odds and odds_snapshot else None
    if use_odds and odds is None:
        LOG.warning("No timestamped odds snapshot supplied; excluding historical CSV odds from dated forecasts.")
    forecast_frames, reports, position_frames = [], [], []
    for season in sorted(set(seasons)):
        matches = load_season_results(client, competition, season, cache=cache, xg=xg_weight > 0)
        teams = sorted(set(matches["homeTeam"]) | set(matches["awayTeam"]))
        actual_standings = standings_from_matches(matches, teams=teams)
        validate_schedule(matches.assign(status="FINISHED"), actual_standings)
        actual_order = rank_table(actual_standings, matches, competition=competition)
        history = load_history(client, competition, season, teams, prior_seasons=prior_seasons, cache=cache, xg=xg_weight > 0)
        for cutoff_round in cutoffs:
            frame, standings, future, models = snapshot_features(
                matches, season=season, competition=competition, cutoff_matchday=cutoff_round, history=history,
                xi=xi, lambda_reg=lambda_reg, weights=weights, odds=odds, xg_weight=xg_weight, xg_scale=xg_scale)
            if frame.empty:
                continue
            dc, elo, cutoff = models
            played = matches[pd.to_datetime(matches["utcDate"], utc=True) < cutoff]
            metrics = match_metrics(frame)
            specs = build_fixture_specs(future, dc=dc, elo=elo, odds=odds, as_of=cutoff,
                                        max_goals=10, weights=weights or DEFAULT_WEIGHTS)
            counts, points = simulate_season_scores(specs, standings, n_sim=n_sim, seed=seed,
                                                    competition=competition, played_matches=played, return_details=True)
            p = counts / n_sim
            reports.append({"season": season, "cutoff_round": cutoff_round, "forecast_at": cutoff.isoformat(),
                            "model": "blend", "matches": len(frame), "n_sim": n_sim,
                            "match_log_loss": metrics["blend_log_loss"], "match_brier": metrics["blend_brier"],
                            **metrics, **position_metrics(p, points, actual_order, actual_standings)})
            saved = p.copy()
            for col, val in (("team", saved.index), ("model", "blend"), ("forecast_at", cutoff.isoformat()), ("season", season)):
                saved.insert(0, col, val)
            position_frames.append(saved.reset_index(drop=True))
            LOG.info("Season %s, cutoff %s: %s matches; blend log loss %.4f.", season, cutoff_round, len(frame), metrics["blend_log_loss"])
            forecast_frames.append(frame)
    if not reports:
        raise ValueError("No snapshots produced; use cutoffs within a completed season.")
    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    report = pd.DataFrame(reports)
    report.to_csv(output / "metrics.csv", index=False)
    pd.concat(forecast_frames, ignore_index=True).to_csv(output / "match_forecasts.csv", index=False)
    pd.concat(position_frames, ignore_index=True).to_csv(output / "position_forecasts.csv", index=False)
    metadata = {"competition": competition, "seasons": sorted(set(seasons)), "cutoff_rounds": list(cutoffs),
                "n_sim": n_sim, "seed": seed, "prior_seasons": prior_seasons, "xi": xi, "lambda_reg": lambda_reg,
                "weights": weights or DEFAULT_WEIGHTS, "odds_snapshot": str(odds_snapshot) if odds_snapshot else None,
                "weight_calibration_version": CALIBRATION_VERSION, "xg_weight": xg_weight, "xg_scale": xg_scale,
                "cutoff": "End of UTC day containing the Nth completed game (N = cutoff round × teams/2).",
                "position_log_loss": "Finite Monte Carlo zeros clipped at 1e-12; prefer RPS and event Brier scores.",
                "historical_tables": "Reconstructed from match scores; disciplinary point deductions, appeals, fair-play rulings and playoff results are excluded."}
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Evaluate dated match and final-position forecasts on completed seasons.")
    parser.add_argument("--competition", default="PD", choices=list(LEAGUES))
    parser.add_argument("--seasons", nargs="+", type=int, required=True)
    parser.add_argument("--cutoffs", "--cutoff-matchday", nargs="+", type=int, default=[5, 10, 20, 30])
    parser.add_argument("--n-sim", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--prior-seasons", type=int, default=2)
    parser.add_argument("--xi", type=float, default=DEFAULT_FIT["xi"])
    parser.add_argument("--lambda-reg", type=float, default=DEFAULT_FIT["lambda_reg"])
    parser.add_argument("--weights")
    parser.add_argument("--use-odds", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--odds-snapshot", type=Path)
    parser.add_argument("--out-dir", type=Path, default=Path("out/backtests"))
    parser.add_argument("--xg-weight", type=float, default=DEFAULT_XG_WEIGHT)
    parser.add_argument("--xg-scale", type=float, default=DEFAULT_XG_SCALE)
    parser.add_argument("--cache", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    options = vars(args)
    options["weights"] = _parse_weights(options["weights"]) if options["weights"] else None
    report = run_backtest(**options)
    cols = ["season", "cutoff_round", "model", "match_log_loss", "position_rps", "expected_points_mae", "title_brier", "top_four_brier", "bottom_three_brier"]
    print(report[cols].to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    print(f"Wrote historical forecasts and metrics to {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
