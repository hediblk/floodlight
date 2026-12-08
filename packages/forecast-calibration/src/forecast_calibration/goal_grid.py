from __future__ import annotations

import argparse
import json
from functools import partial
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from forecast_calibration.goal_markets import LEAGUES, fit_logistic, log_loss, outcomes, replayed_matches
from standing_prediction.defaults import GOAL_CALIBRATION, GOAL_CALIBRATION_ARTIFACT
from standing_prediction.match_forecasts import rake_goal_markets, scoreline_distribution

SHOWN_SCORES = [(h, a) for h in range(4) for a in range(4)]


def replay_grids(job, *, cache_dir, offline):
    rows, grids = [], []
    for row, matrix, p in replayed_matches(job, cache_dir=cache_dir, offline=offline):
        rows.append(row)
        grids.append(scoreline_distribution(matrix, p))
    return pd.DataFrame(rows), np.array(grids).reshape(len(grids), 11, 11)


def _masks(n):
    home, away = np.indices((n, n))
    return np.stack([home > away, home == away, home < away])


# Per-match scores of one set of grids: exact score, 1X2, over 2.5, BTTS, the call and the overall likeliest score.
def _scores(grids, frame):
    n, size = len(grids), grids.shape[1]
    masks, goals = _masks(size), np.arange(size)
    hg, ag = frame.homeGoals.to_numpy(), frame.awayGoals.to_numpy()
    inside = (hg < size) & (ag < size)
    exact = np.where(inside, grids[np.arange(n), np.minimum(hg, size - 1), np.minimum(ag, size - 1)], 0.0)
    outcome = np.stack([grids[:, m].sum(axis=1) for m in masks], axis=1)
    actual = np.sign(ag - hg) + 1
    within = np.where(masks[outcome.argmax(axis=1)], grids, -1.0).reshape(n, -1).argmax(axis=1)
    top = grids.reshape(n, -1).argmax(axis=1)
    y = outcomes(frame)
    return {
        "exact": -np.log(np.clip(exact, 1e-12, None)),
        "1x2": -np.log(np.clip(outcome[np.arange(n), actual], 1e-12, None)),
        "over_2_5": log_loss(grids[:, np.add.outer(goals, goals) >= 3].sum(axis=1), y["over"]),
        "btts": log_loss(grids[:, 1:, 1:].sum(axis=(1, 2)), y["both"]),
        "call_hit": (within == hg * size + ag).astype(float), "top_hit": (top == hg * size + ag).astype(float),
        "call": within, "top": top,
        "exp_goals": (grids.sum(axis=2) @ goals) + (grids.sum(axis=1) @ goals),
    }


def _compare(raw, new, frame):
    out = {}
    for metric in ("exact", "1x2", "over_2_5", "btts"):
        change = pd.Series(new[metric] - raw[metric])
        by_league_season = change.groupby([frame.league.to_numpy(), frame.season.to_numpy()]).mean()
        by_season = change.groupby(frame.season.to_numpy()).mean()
        out[f"{metric}_log_loss"] = {
            "raw": float(raw[metric].mean()), "raked": float(new[metric].mean()), "change": float(change.mean()),
            "change_se_league_season": float(by_league_season.std(ddof=1) / np.sqrt(len(by_league_season))),
            "seasons_improved": f"{int((by_season < 0).sum())}/{len(by_season)}",
        }
    out["exact_hit_rate"] = {"call": [float(raw["call_hit"].mean()), float(new["call_hit"].mean())],
                             "top": [float(raw["top_hit"].mean()), float(new["top_hit"].mean())],
                             "call_changed": float((raw["call"] != new["call"]).mean()),
                             "top_changed": float((raw["top"] != new["top"]).mean())}
    out["exp_goals"] = {"raw": float(raw["exp_goals"].mean()), "raked": float(new["exp_goals"].mean())}
    return out


# Each test season is raked with the goal-market map fitted on earlier seasons only, as in the goal-market evaluation;
# the shipped full-history map is reported beside it.
def evaluate(frame, grids, first_test):
    size = grids.shape[1]
    goals = np.arange(size)
    over = grids[:, np.add.outer(goals, goals) >= 3].sum(axis=1)
    both = grids[:, 1:, 1:].sum(axis=(1, 2))
    y = outcomes(frame)
    test = (frame.season >= first_test).to_numpy()
    expanding, shipped = grids.copy(), grids.copy()
    for season in sorted(frame.season[test].unique()):
        train, rows = (frame.season < season).to_numpy(), np.flatnonzero((frame.season == season).to_numpy())
        coefficients = {"over_2_5": fit_logistic(over[train], y["over"][train]), "btts": fit_logistic(both[train], y["both"][train])}
        for i in rows:
            expanding[i] = rake_goal_markets(grids[i], coefficients)
            shipped[i] = rake_goal_markets(grids[i], GOAL_CALIBRATION)
    sub = frame[test].reset_index(drop=True)
    raw, new, full = _scores(grids[test], sub), _scores(expanding[test], sub), _scores(shipped[test], sub)
    hg, ag = sub.homeGoals.to_numpy(), sub.awayGoals.to_numpy()
    return {
        "test_seasons": sorted(int(s) for s in sub.season.unique()), "matches": int(test.sum()),
        "outside_grid": int(((hg >= size) | (ag >= size)).sum()),
        "goal_calibration_version": GOAL_CALIBRATION_ARTIFACT.get("version"),
        "observed_goals": float((hg + ag).mean()),
        "expanding_window": _compare(raw, new, sub), "shipped_map": _compare(raw, full, sub),
        "score_shares": {f"{h}-{a}": {"observed": float(((hg == h) & (ag == a)).mean()),
                                      "raw": float(grids[test][:, h, a].mean()), "raked": float(expanding[test][:, h, a].mean())}
                         for h, a in SHOWN_SCORES},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Score the score grid raked to the recalibrated goal markets against the raw grid.")
    parser.add_argument("--leagues", nargs="+", default=list(LEAGUES))
    parser.add_argument("--seasons", nargs="+", type=int, default=list(range(2015, 2026)))
    parser.add_argument("--first-test", type=int, default=2017)
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache"))
    parser.add_argument("--offline", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--out-dir", type=Path, default=Path("out/goal-grid"))
    parser.add_argument("--reuse", action="store_true", help="Score the saved replays instead of rebuilding them.")
    args = parser.parse_args(argv)

    replays, saved = args.out_dir / "replays.csv", args.out_dir / "grids.npy"
    if args.reuse:
        frame, grids = pd.read_csv(replays), np.load(saved)
    else:
        jobs = [(league, season) for season in args.seasons for league in args.leagues]
        with Pool(args.jobs) as pool:
            parts = pool.map(partial(replay_grids, cache_dir=args.cache_dir, offline=args.offline), jobs)
        frame = pd.concat([part[0] for part in parts], ignore_index=True)
        grids = np.concatenate([part[1] for part in parts])
        args.out_dir.mkdir(parents=True, exist_ok=True)
        frame.to_csv(replays, index=False)
        np.save(saved, grids)
    report = evaluate(frame, grids, args.first_test)
    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
