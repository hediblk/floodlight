from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from functools import partial
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

from forecast_calibration.backtest_replay import ROOT
from forecast_calibration.goal_markets import LEAGUES, fit_logistic, outcomes, replayed_matches
from standing_prediction.defaults import CALIBRATION_VERSION, DEFAULT_WEIGHTS
from standing_prediction.dixon_coles import score_matrix_from_rates
from standing_prediction.match_forecasts import rake_goal_markets

ARTIFACT = ROOT / "src/standing_prediction/goal_shape.json"
TRIALS = (20, 25, 30, 35, 40, 50, 60)
GOALS = np.arange(11)
TOTAL = np.add.outer(GOALS, GOALS)
OUTCOMES = np.stack([GOALS[:, None] > GOALS, GOALS[:, None] == GOALS, GOALS[:, None] < GOALS])


def replay_rows(job, *, cache_dir, offline):
    return pd.DataFrame([row for row, _, _ in replayed_matches(job, cache_dir=cache_dir, offline=offline)])


def outcome_mass(grids):
    return np.stack([grids[:, m].sum(axis=1) for m in OUTCOMES], axis=1)


# Every replayed match's published grid for one goal shape: the goal model's grid, its 1X2 pooled with Elo as
# ensemble.blend_probabilities does, and the grid rescaled within home win, draw and away win to that blend.
def grids(frame, shrink=1.0, trials=None):
    pull = np.exp(-(1 - shrink) * frame.openness.to_numpy())
    _, raw = score_matrix_from_rates(frame.lam.to_numpy() * pull, frame.mu.to_numpy() * pull, frame.rho.to_numpy(), trials=trials)
    w = DEFAULT_WEIGHTS["main"] / (DEFAULT_WEIGHTS["main"] + DEFAULT_WEIGHTS["elo"])
    mass = outcome_mass(raw)
    elo = frame[["elo_home", "elo_draw", "elo_away"]].to_numpy()
    p = np.exp(w * np.log(np.clip(mass, 1e-12, 1)) + (1 - w) * np.log(np.clip(elo, 1e-12, 1)))
    p /= p.sum(axis=1, keepdims=True)
    out = raw.copy()
    for j, m in enumerate(OUTCOMES):
        out[:, m] *= (p[:, j] / mass[:, j])[:, None]
    return out / out.sum(axis=(1, 2), keepdims=True)


def exact_loss(frame, g):
    hg, ag = frame.homeGoals.to_numpy(), frame.awayGoals.to_numpy()
    p = np.where((hg <= 10) & (ag <= 10), g[np.arange(len(g)), np.minimum(hg, 10), np.minimum(ag, 10)], 0.0)
    return -np.log(np.clip(p, 1e-12, None))


# The shrink and binomial trials with the best exact-score likelihood on `frame`.
def fit(frame):
    fits = {}
    for trials in TRIALS:
        best = minimize_scalar(lambda s: exact_loss(frame, grids(frame, s, trials)).mean(), bounds=(0.3, 1.0),
                               method="bounded", options={"xatol": 1e-4})
        fits[trials] = (float(best.x), float(best.fun))
    trials = min(fits, key=lambda t: fits[t][1])
    return {"shrink": fits[trials][0], "trials": trials, "train_exact_log_loss": fits[trials][1]}


def scores(frame, g):
    y = outcomes(frame)
    hg, ag = frame.homeGoals.to_numpy(), frame.awayGoals.to_numpy()
    ll = lambda p, o: -(o * np.log(np.clip(p, 1e-12, 1)) + (1 - o) * np.log(np.clip(1 - p, 1e-12, 1)))
    totals = np.stack([g[:, TOTAL == t].sum(axis=1) for t in range(21)], axis=1)
    observed = np.arange(20)[None, :] >= (hg + ag)[:, None]
    return {"exact": exact_loss(frame, g),
            "1x2": -np.log(np.clip(outcome_mass(g)[np.arange(len(g)), np.sign(ag - hg) + 1], 1e-12, None)),
            "over_2_5": ll(g[:, TOTAL >= 3].sum(axis=1), y["over"]), "btts": ll(g[:, 1:, 1:].sum(axis=(1, 2)), y["both"]),
            "total_goals_rps": ((np.cumsum(totals, axis=1)[:, :-1] - observed) ** 2).sum(axis=1) / 20}


def shares(frame, g):
    hg, ag = frame.homeGoals.to_numpy(), frame.awayGoals.to_numpy()
    expected = g.sum(axis=2) @ GOALS + g.sum(axis=1) @ GOALS
    return {"goals_per_match": [float(expected.mean()), float((hg + ag).mean())],
            "draw": [float(np.trace(g, axis1=1, axis2=2).mean()), float((hg == ag).mean())],
            "goalless": [float(g[:, 0, 0].mean()), float(((hg + ag) == 0).mean())],
            "seven_plus": [float(g[:, TOTAL >= 7].sum(axis=1).mean()), float(((hg + ag) >= 7).mean())],
            "home_scoreless": [float(g[:, 0].sum(axis=1).mean()), float((hg == 0).mean())],
            "away_scoreless": [float(g[:, :, 0].sum(axis=1).mean()), float((ag == 0).mean())],
            "total_goals_slope": float(np.polyfit(expected, hg + ag, 1)[0])}


def compare(base, new, frame):
    out = {}
    for metric in base:
        change = pd.Series(new[metric] - base[metric])
        clusters = change.groupby([frame.league.to_numpy(), frame.season.to_numpy()]).mean()
        out[metric] = {"before": float(base[metric].mean()), "after": float(new[metric].mean()), "change": float(change.mean()),
                       "change_se_league_season": float(clusters.std(ddof=1) / np.sqrt(len(clusters))),
                       "seasons_improved": f"{int((change.groupby(frame.season.to_numpy()).mean() < 0).sum())}/{frame.season.nunique()}"}
    return out


# Domestic home-and-away pairs as two-leg ties: the aggregate ahead / level / behind from the first leg's home side.
def two_leg(frame, arms):
    diff = (np.subtract.outer(GOALS, GOALS) + 10).ravel()
    frame = frame.assign(date=pd.to_datetime(frame.utcDate, utc=True))
    rows = []
    for (league, season), group in frame.groupby(["league", "season"]):
        legs = dict(zip(zip(group.homeTeam, group.awayTeam), group.index))
        for (home, away), first in legs.items():
            second = legs.get((away, home))
            if second is None or frame.date[first] > frame.date[second]:
                continue
            row = {"league": league, "season": season, "result": int(np.sign(
                frame.homeGoals[first] - frame.awayGoals[first] - frame.homeGoals[second] + frame.awayGoals[second])) + 1}
            for arm, g in arms.items():
                total = np.convolve(np.bincount(diff, g[first].ravel(), 21), np.bincount(diff, g[second].ravel(), 21)[::-1])
                p = [total[:20].sum(), total[20], total[21:].sum()]
                row[arm], row[f"{arm}_level"] = -np.log(max(p[row["result"]], 1e-12)), p[1]
            rows.append(row)
    pairs = pd.DataFrame(rows)
    base = list(arms)[0]
    out = {"pairs": len(pairs), "observed_level": float((pairs.result == 1).mean()), base: {"level": float(pairs[f"{base}_level"].mean())}}
    for arm in list(arms)[1:]:
        out[arm] = {"level": float(pairs[f"{arm}_level"].mean()),
                    **compare({"aggregate": pairs[base].to_numpy()}, {"aggregate": pairs[arm].to_numpy()}, pairs)["aggregate"]}
    return out


def _raked(frame, g, rows, train):
    y = outcomes(frame)
    over, both = g[:, TOTAL >= 3].sum(axis=1), g[:, 1:, 1:].sum(axis=(1, 2))
    coefficients = {"over_2_5": fit_logistic(over[train], y["over"][train]), "btts": fit_logistic(both[train], y["both"][train])}
    return np.array([rake_goal_markets(g[i], coefficients) for i in rows])


# Expanding window: each test season gets the shape, and for the mapped arms the goal-market map, fitted on earlier
# seasons only. Today's published grid is the Poisson grid with its map and raking.
def evaluate(frame, first_test):
    raw, fits = grids(frame), {}
    published, new, new_mapped = raw.copy(), raw.copy(), raw.copy()
    for season in sorted(s for s in frame.season.unique() if s >= first_test):
        train, rows = (frame.season < season).to_numpy(), np.flatnonzero((frame.season == season).to_numpy())
        fits[int(season)] = fit(frame[train])
        print(season, fits[int(season)], flush=True)
        shaped = grids(frame, fits[int(season)]["shrink"], fits[int(season)]["trials"])
        new[rows] = shaped[rows]
        published[rows] = _raked(frame, raw, rows, train)
        new_mapped[rows] = _raked(frame, shaped, rows, train)
    test = (frame.season >= first_test).to_numpy()
    sub = frame[test].reset_index(drop=True)
    arms = {"raw": raw[test], "published": published[test], "new": new[test], "new_mapped": new_mapped[test]}
    s = {arm: scores(sub, g) for arm, g in arms.items()}
    return {"test_seasons": sorted(fits), "matches": int(test.sum()), "fits": fits,
            "new_vs_published": compare(s["published"], s["new"], sub),
            "new_mapped_vs_published": compare(s["published"], s["new_mapped"], sub),
            "new_vs_raw": compare(s["raw"], s["new"], sub),
            "shares": {arm: shares(sub, g) for arm, g in arms.items()},
            "two_leg_vs_raw": two_leg(sub, arms)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Fit the goal model's shape: the openness shrink and binomial goal counts.")
    parser.add_argument("--leagues", nargs="+", default=list(LEAGUES))
    parser.add_argument("--seasons", nargs="+", type=int, default=list(range(2015, 2026)))
    parser.add_argument("--first-test", type=int, default=2017)
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache"))
    parser.add_argument("--offline", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--replays", type=Path, default=Path("out/goal-shape/replays.csv"))
    parser.add_argument("--reuse", action="store_true", help="Fit the saved replays instead of rebuilding them.")
    parser.add_argument("--out", type=Path, default=ARTIFACT)
    args = parser.parse_args(argv)

    if not args.reuse:
        jobs = [(league, season) for season in args.seasons for league in args.leagues]
        with Pool(args.jobs) as pool:
            frame = pd.concat(pool.map(partial(replay_rows, cache_dir=args.cache_dir, offline=args.offline), jobs), ignore_index=True)
        args.replays.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(args.replays, index=False)
    frame = pd.read_csv(args.replays)
    shape = fit(frame)
    replay_hash = hashlib.sha256(args.replays.read_bytes()).hexdigest()
    report = {
        "schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
        "version": "shape-" + hashlib.sha256(json.dumps([shape["shrink"], shape["trials"], replay_hash]).encode()).hexdigest()[:12],
        "method": "Goal rates are pulled toward an average pairing: log rates drop by (1 - shrink) x openness, half the summed "
                  "attack and defence of both clubs. Each side's goals are binomial(trials, rate / trials); the Dixon-Coles "
                  "correction uses each side's P(1)/P(0) with the fitted rho. Strengths are still fitted by Poisson likelihood.",
        "shrink": shape["shrink"], "trials": shape["trials"],
        "dataset": {"leagues": args.leagues, "seasons": args.seasons, "matches": len(frame),
                    "train_exact_log_loss": shape["train_exact_log_loss"],
                    "origins": "Calibration replay origins: Tuesday and Friday 00:00 UTC before each match.",
                    "weight_calibration_version": CALIBRATION_VERSION, "replays_sha256": replay_hash},
        "evaluation": evaluate(frame, args.first_test),
        "limitations": [
            "Fitted on the five domestic leagues; the Champions League and What if use the same shape.",
            "Seasons 2015/16-2025/26 also set the xG weight and scale, which shape the goal rates.",
        ],
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report[key] for key in ("version", "shrink", "trials")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
