from __future__ import annotations

import argparse
import json
from functools import partial
from multiprocessing import Pool
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from forecast_calibration import backtest_replay as replay
from forecast_calibration.dataset import load_season
from forecast_calibration.goal_markets import LEAGUES, fit_logistic, outcomes
from standing_prediction.backtest import position_metrics, snapshot_split
from standing_prediction.data import standings_from_matches
from standing_prediction.defaults import DEFAULT_WEIGHTS
from standing_prediction.ensemble import blend_probabilities
from standing_prediction.match_forecasts import rake_goal_markets, scoreline_distribution
from standing_prediction.simulate import FixtureSimulationSpec, rank_table, simulate_season_scores

COMPETITIONS = {"E0": "PL", "SP1": "PD", "D1": "BL1", "I1": "SA", "F1": "FL1"}
SIZE = 11
SCORES = np.column_stack(np.divmod(np.arange(SIZE ** 2), SIZE))
OUTCOME = np.sign(SCORES[:, 1] - SCORES[:, 0]) + 1
# Scores ordered home wins, draws, away wins: with one seed, both arms then draw the same result in every simulation.
ORDER = np.argsort(OUTCOME, kind="stable")


def _spec(home, away, grid):
    flat, outcome = grid.ravel()[ORDER], OUTCOME[ORDER]
    p = [flat[outcome == k].sum() for k in range(3)]
    conditionals = tuple(np.where(outcome == k, flat, 0.0) / p[k] for k in range(3))
    return FixtureSimulationSpec(home, away, *p, SCORES[ORDER], conditionals)


# Raw and raked simulation specs for one fixture, from the blended score grid.
def paired_specs(home, away, grid, calibration):
    grid = np.asarray(grid, dtype=float).reshape(SIZE, SIZE)
    return _spec(home, away, grid), _spec(home, away, rake_goal_markets(grid, calibration))


def spec_grid(spec):
    flat = np.zeros(len(spec.scorelines))
    for p, conditional in zip((spec.p_home_win, spec.p_draw, spec.p_away_win), spec.score_probs_by_outcome):
        flat += p * np.asarray(conditional)
    grid = np.zeros((SIZE, SIZE))
    grid[spec.scorelines[:, 0], spec.scorelines[:, 1]] = flat
    return grid / grid.sum()


def _events(places, n_teams):
    places = np.asarray(places)
    return {"title": places == 0, "top_four": places < 4, "bottom_three": places >= n_teams - 3}


# Paired comparison of two runs that share their result draws: how often any place moved and the event changes.
def paired_changes(teams, raw, raked):
    n_teams = len(teams)
    moved = (raw["places"] != raked["places"]).any(axis=1)
    out = {"sims": len(moved), "sims_with_any_place_change": float(moved.mean()),
           "points_identical": bool(np.array_equal(raw["points"], raked["points"]))}
    a, b = _events(raw["places"], n_teams), _events(raked["places"], n_teams)
    for event in a:
        delta = 100 * (b[event].astype(float) - a[event]).mean(axis=0)
        out[f"{event}_max_abs_pp"] = float(np.abs(delta).max())
        out[f"{event}_mean_abs_pp"] = float(np.abs(delta).mean())
    position = (raked["places"].astype(float) - raw["places"]).mean(axis=0)
    out["expected_position_max_abs"] = float(np.abs(position).max())
    return out


def _simulate(specs, standings, played, competition, n_sim, seed):
    counts, points, details = simulate_season_scores(specs, standings, n_sim=n_sim, seed=seed, played_matches=played,
                                                     competition=competition, track=[])
    return counts, points, details["places"]


def _expected_goals(specs_grids, fixtures, base):
    gf, ga = base["goals_for"].astype(float).copy(), base["goals_against"].astype(float).copy()
    goals = np.arange(SIZE)
    for grid, (home, away) in zip(specs_grids, fixtures):
        eh, ea = grid.sum(axis=1) @ goals, grid.sum(axis=0) @ goals
        gf[home] += eh
        ga[home] += ea
        gf[away] += ea
        ga[away] += eh
    return gf, ga


# One league-season: forecast the final table at each cutoff round with raw and raked score draws.
def season_snapshots(job, *, cache_dir, offline, calibrations, cutoffs, n_sim, seed):
    league, season = job
    competition, calibration = COMPETITIONS[league], calibrations[season]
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
    matches = history[-1].copy()
    matches["utcDate"] = pd.to_datetime(matches["utcDate"], utc=True)
    teams = sorted(set(matches.homeTeam) | set(matches.awayTeam))
    final = standings_from_matches(matches, teams=teams, competition=competition)
    final_order = rank_table(final, matches, competition=competition)
    final_table = final.set_index("team")
    rows = []
    for cutoff_round in cutoffs:
        split = snapshot_split(matches, cutoff_round)
        if split is None:
            continue
        _, cutoff, played, future = split
        _, model, elo = replay._model_inputs(history, cutoff, teams, settings, artifact)
        standings = standings_from_matches(played, teams=teams, competition=competition)
        pairs, grids = [], {"raw": [], "raked": []}
        for match in future.itertuples(index=False):
            _, matrix = model.score_matrix(match.homeTeam, match.awayTeam)
            p = blend_probabilities(model.match_outcome_probs(match.homeTeam, match.awayTeam),
                                    p_elo=elo.predict_probs(match.homeTeam, match.awayTeam), weights=DEFAULT_WEIGHTS)
            raw, raked = paired_specs(match.homeTeam, match.awayTeam, scoreline_distribution(matrix, p), calibration)
            pairs.append((raw, raked))
            grids["raw"].append(spec_grid(raw))
            grids["raked"].append(spec_grid(raked))
        runs = {}
        for arm, k in (("raw", 0), ("raked", 1)):
            counts, points, places = _simulate([pair[k] for pair in pairs], standings, played, competition, n_sim, seed)
            runs[arm] = {"points": points, "places": places, "p": counts / n_sim}
        base = standings.set_index("team").loc[teams]
        fixtures = list(zip(future.homeTeam, future.awayTeam))
        index = {team: i for i, team in enumerate(teams)}
        actual_gf = final_table.loc[teams, "goals_for"].to_numpy(float)
        actual_gd = actual_gf - final_table.loc[teams, "goals_against"].to_numpy(float)
        row = {"league": league, "season": season, "cutoff_round": cutoff_round, "forecast_at": cutoff.isoformat(),
               "remaining": len(future), "n_sim": n_sim, "seed": seed,
               **paired_changes(teams, runs["raw"], runs["raked"])}
        for arm, run in runs.items():
            metrics = position_metrics(run["p"], run["points"], final_order, final)
            row.update({f"{arm}_{name}": value for name, value in metrics.items()})
            gf, ga = _expected_goals(grids[arm], [(index[h], index[a]) for h, a in fixtures],
                                     {"goals_for": base.goals_for.to_numpy(), "goals_against": base.goals_against.to_numpy()})
            row[f"{arm}_final_gf_mae"] = float(np.abs(gf - actual_gf).mean())
            row[f"{arm}_final_gd_mae"] = float(np.abs(gf - ga - actual_gd).mean())
            row[f"{arm}_final_gf_bias"] = float((gf - actual_gf).mean())
        rows.append(row)
    return rows


# Expanding-window goal-market maps: each season's coefficients come from the PR 2 replays of earlier seasons only.
def expanding_calibrations(replays, grids, seasons):
    frame, grids = pd.read_csv(replays), np.load(grids)
    goals = np.arange(grids.shape[1])
    over = grids[:, np.add.outer(goals, goals) >= 3].sum(axis=1)
    both = grids[:, 1:, 1:].sum(axis=(1, 2))
    y = outcomes(frame)
    out = {}
    for season in seasons:
        train = (frame.season < season).to_numpy()
        out[season] = {"over_2_5": fit_logistic(over[train], y["over"][train]), "btts": fit_logistic(both[train], y["both"][train])}
    return out, frame, grids


def summarize(frame, metrics):
    out = {"snapshots": len(frame), "league_seasons": int(frame.groupby(["league", "season"]).ngroups),
           "points_identical_everywhere": bool(frame.points_identical.all()),
           "sims_with_any_place_change": float(frame.sims_with_any_place_change.mean())}
    for metric in metrics:
        change = frame[f"raked_{metric}"] - frame[f"raw_{metric}"]
        clusters = change.groupby([frame.league, frame.season]).mean()
        out[metric] = {"raw": float(frame[f"raw_{metric}"].mean()), "raked": float(frame[f"raked_{metric}"].mean()),
                       "change": float(change.mean()), "change_se_league_season": float(clusters.std(ddof=1) / np.sqrt(len(clusters))),
                       "league_seasons_better": f"{int((clusters < 0).sum())}/{len(clusters)}",
                       "league_seasons_worse": f"{int((clusters > 0).sum())}/{len(clusters)}"}
    for event in ("title", "top_four", "bottom_three"):
        out[f"{event}_change_pp"] = {"mean_max_abs": float(frame[f"{event}_max_abs_pp"].mean()),
                                     "largest": float(frame[f"{event}_max_abs_pp"].max())}
    return out


# Domestic home-and-away pairs as two-leg ties: the aggregate result from the first leg's home side, ahead / level / behind.
def two_leg_proxy(frame, raw, raked):
    size = raw.shape[1]
    d = np.subtract.outer(np.arange(size), np.arange(size)) + size - 1
    rows = []
    frame = frame.assign(date=pd.to_datetime(frame.utcDate, utc=True))
    for (league, season), group in frame.groupby(["league", "season"]):
        legs = {(r.homeTeam, r.awayTeam): i for i, r in zip(group.index, group.itertuples(index=False))}
        for (home, away), first in legs.items():
            second = legs.get((away, home))
            if second is None or frame.date[first] > frame.date[second]:
                continue
            aggregate = (frame.homeGoals[first] - frame.awayGoals[first]) - (frame.homeGoals[second] - frame.awayGoals[second])
            row = {"league": league, "season": season, "result": int(np.sign(aggregate)) + 1}
            for arm, grids in (("raw", raw), ("raked", raked)):
                one = np.bincount(d.ravel(), weights=grids[first].ravel(), minlength=2 * size - 1)
                two = np.bincount(d.ravel(), weights=grids[second].ravel(), minlength=2 * size - 1)[::-1]
                total = np.convolve(one, two)
                diff = np.arange(len(total)) - 2 * (size - 1)
                p = np.array([total[diff < 0].sum(), total[diff == 0].sum(), total[diff > 0].sum()])
                row[f"{arm}_log_loss"] = float(-np.log(max(p[row["result"]], 1e-12)))
                row[f"{arm}_level"] = float(p[1])
            rows.append(row)
    pairs = pd.DataFrame(rows)
    change = pairs.raked_log_loss - pairs.raw_log_loss
    clusters = change.groupby([pairs.league, pairs.season]).mean()
    by_season = change.groupby(pairs.season).mean()
    return {"pairs": len(pairs), "observed_level": float((pairs.result == 1).mean()),
            "raw_level": float(pairs.raw_level.mean()), "raked_level": float(pairs.raked_level.mean()),
            "raw_log_loss": float(pairs.raw_log_loss.mean()), "raked_log_loss": float(pairs.raked_log_loss.mean()),
            "change": float(change.mean()), "change_se_league_season": float(clusters.std(ddof=1) / np.sqrt(len(clusters))),
            "seasons_better": f"{int((by_season < 0).sum())}/{len(by_season)}"}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compare season simulations drawing scores from the raw and the raked grid.")
    parser.add_argument("--leagues", nargs="+", default=list(LEAGUES))
    parser.add_argument("--seasons", nargs="+", type=int, default=list(range(2017, 2026)))
    parser.add_argument("--cutoffs", nargs="+", type=int, default=[5, 10, 20, 30])
    parser.add_argument("--n-sim", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache"))
    parser.add_argument("--offline", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--goal-grid", type=Path, default=Path("out/goal-grid"), help="PR 2 replays from football-evaluate-goal-grid.")
    parser.add_argument("--out-dir", type=Path, default=Path("out/season-grid"))
    args = parser.parse_args(argv)

    calibrations, frame, grids = expanding_calibrations(args.goal_grid / "replays.csv", args.goal_grid / "grids.npy", args.seasons)
    jobs = [(league, season) for season in args.seasons for league in args.leagues]
    run = partial(season_snapshots, cache_dir=args.cache_dir, offline=args.offline, calibrations=calibrations,
                  cutoffs=args.cutoffs, n_sim=args.n_sim, seed=args.seed)
    with Pool(args.jobs) as pool:
        snapshots = pd.DataFrame([row for rows in pool.map(run, jobs) for row in rows])
    args.out_dir.mkdir(parents=True, exist_ok=True)
    snapshots.to_csv(args.out_dir / "snapshots.csv", index=False)

    test = frame.season.isin(args.seasons).to_numpy()
    raked = grids.copy()
    for i in np.flatnonzero(test):
        raked[i] = rake_goal_markets(grids[i], calibrations[int(frame.season[i])])
    metrics = ["position_rps", "title_brier", "top_four_brier", "bottom_three_brier", "expected_position_mae",
               "expected_points_mae", "final_gf_mae", "final_gd_mae", "final_gf_bias"]
    report = {"seasons": args.seasons, "leagues": args.leagues, "cutoffs": args.cutoffs, "n_sim": args.n_sim, "seed": args.seed,
              "standings": summarize(snapshots, metrics),
              "by_cutoff": {int(c): summarize(g, ["position_rps", "title_brier", "top_four_brier", "bottom_three_brier"])
                            for c, g in snapshots.groupby("cutoff_round")},
              "two_leg_proxy": two_leg_proxy(frame[test].reset_index(drop=True), grids[test], raked[test])}
    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
