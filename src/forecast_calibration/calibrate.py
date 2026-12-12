from __future__ import annotations

import argparse
from datetime import datetime, timezone
from functools import partial
import json
import logging
from multiprocessing import Pool
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd
from scipy.optimize import minimize, minimize_scalar
from scipy.special import logsumexp

from standing_prediction.defaults import CALIBRATION_VERSION, DEFAULT_WEIGHTS, LEAGUES
from standing_prediction.dixon_coles import score_matrix_from_rates
from standing_prediction.odds import _football_data_csv, _uk_dates
from standing_prediction.predict_positions import fit_model_components
from standing_prediction.utils import digest, normalize_team
from standing_prediction.xg import attach_xg, blend_xg_strengths, fetch_understat_matches

LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
CALIBRATION_LEAGUES = ("E0", "SP1", "D1", "I1", "F1")
ROBUSTNESS_LEAGUES = ("P1", "N1", "B1", "T1", "G1", "SC0")
XG_COMPETITIONS = {info["uk"]: code for code, info in LEAGUES.items()}
XG_GRID = (0.0, 0.25, 0.5, 0.75, 1.0)
XG_SCALE_GRID = (1.0, 1.1, 1.2, 1.3, 1.4, 1.5)
LEGACY_WEIGHTS = {"main": 0.35, "odds": 0.55, "elo": 0.10}
GOAL_SHAPE_ARTIFACT_PATH = ROOT / "src/standing_prediction/goal_shape.json"
TRIALS_GRID = (20, 25, 30, 35, 40, 50, 60)


def dc_prefix(xg_weight, xg_scale=1.0):
    return f"dc_{xg_weight:g}" if xg_scale == 1 or xg_weight == 0 else f"dc_{xg_weight:g}x{xg_scale:g}"


def collection_time(dates):
    dates = pd.to_datetime(dates, utc=True).dt.tz_convert("Europe/London")
    day = pd.to_datetime(dates.dt.strftime("%Y-%m-%d"), utc=True)
    wd = dates.dt.weekday
    return day - pd.to_timedelta(np.where((wd >= 4) | (wd == 0), (wd - 4) % 7, wd - 1), unit="D")


def load_season(league, season, *, cache=True):
    raw = _football_data_csv(league, season, 30, ".cache/football-data-uk", cache)
    matches = raw[["HomeTeam", "AwayTeam", "FTHG", "FTAG"]].rename(
        columns={"HomeTeam": "homeTeam", "AwayTeam": "awayTeam", "FTHG": "homeGoals", "FTAG": "awayGoals"}).copy()
    dates = _uk_dates(raw)
    match_day = pd.to_datetime(dates.dt.tz_convert("Europe/London").dt.strftime("%Y-%m-%d"), utc=True)
    has_time = raw["Time"].astype(str).str.fullmatch(r"\d{1,2}:\d{2}", na=False) if "Time" in raw else pd.Series(False, index=raw.index)
    matches["utcDate"] = dates.where(has_time, match_day + pd.Timedelta(hours=12))
    matches["available_at"] = match_day + pd.Timedelta(days=1)
    matches["forecast_at"] = collection_time(dates)
    for col in ("homeTeam", "awayTeam"):
        matches[col] = matches[col].map(normalize_team)
    for col in ("homeGoals", "awayGoals"):
        matches[col] = pd.to_numeric(matches[col], errors="coerce")
    matches["odds_source"], matches[[f"book_{c}" for c in "hda"]] = "", np.nan
    for prefix in ("Avg", "BbAv", "B365"):
        cols = [f"{prefix}{c}" for c in "HDA"]
        if not set(cols).issubset(raw.columns):
            continue
        dec = raw[cols].apply(pd.to_numeric, errors="coerce")
        valid = np.isfinite(dec).all(axis=1) & dec.gt(1).all(axis=1) & matches["odds_source"].eq("")
        probs = 1 / dec.loc[valid].to_numpy(dtype=float)
        probs /= probs.sum(axis=1, keepdims=True)
        matches.loc[valid, [f"book_{c}" for c in "hda"]] = probs
        matches.loc[valid, "odds_source"] = prefix
    matches = matches.dropna(subset=["homeGoals", "awayGoals", "utcDate"]).sort_values("utcDate").reset_index(drop=True)
    scores = matches[["homeGoals", "awayGoals"]].to_numpy(dtype=float)
    if (scores < 0).any() or (scores != np.floor(scores)).any():
        raise ValueError(f"Invalid scores in {league}/{season}.")
    if matches[["utcDate", "homeTeam", "awayTeam"]].duplicated().any():
        raise ValueError(f"Duplicate fixtures in {league}/{season}.")
    if league in XG_COMPETITIONS:
        matches = attach_xg(matches, fetch_understat_matches(competition=XG_COMPETITIONS[league], season=season))
    matches["season"], matches["league"] = season, league
    return matches


def feature_code_hash():
    import standing_prediction
    root = Path(standing_prediction.__file__).parent
    paths = [Path(__file__), *(root / n for n in ("dixon_coles.py", "elo.py", "xg.py", "odds.py", "utils.py", "predict_positions.py"))]
    return digest(b"".join(p.read_bytes() for p in paths))


def build_dataset(*, leagues, seasons, out_dir, xg_grid=XG_GRID, xg_scale_grid=XG_SCALE_GRID, prior_seasons=2,
                  xi=0.003, lambda_reg=2.0, cache=True):
    seasons, leagues = sorted(set(seasons)), list(dict.fromkeys(leagues))
    xg_grid, xg_scale_grid = sorted({float(w) for w in xg_grid}), sorted({float(s) for s in xg_scale_grid})
    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    config = {"schema_version": 1, "leagues": leagues, "seasons": seasons, "xg_grid": xg_grid,
              "xg_scale_grid": xg_scale_grid, "prior_seasons": prior_seasons, "xi": xi, "lambda_reg": lambda_reg,
              "feature_code_sha256": feature_code_hash()}
    frames, coverage = [], []
    for league in leagues:
        history = {yr: load_season(league, yr, cache=cache) for yr in range(max(2014, min(seasons) - prior_seasons), max(seasons) + 1)}
        for yr, matches in history.items():
            coverage.append({"league": league, "season": yr, "matches": len(matches),
                             "odds": int(matches["book_h"].notna().sum()), "xg": matches.attrs.get("xg_coverage")})
        for season in seasons:
            part_path, cfg_path = output / f"{league}_{season}.csv", output / f"{league}_{season}.json"
            part_cfg = {**config, "league": league, "season": season}
            if cache and part_path.exists() and cfg_path.exists() and json.loads(cfg_path.read_text()) == part_cfg:
                frame = pd.read_csv(part_path)
            else:
                matches = history[season]
                prior = pd.concat([history[y] for y in history if season - prior_seasons <= y <= season], ignore_index=True)
                teams, rows = sorted(set(matches["homeTeam"]) | set(matches["awayTeam"])), []
                for cutoff, future in matches.groupby("forecast_at", sort=True):
                    train = prior[(prior["available_at"] <= cutoff) & (prior["utcDate"] < cutoff)]
                    dc, elo, xg = fit_model_components(train, teams=teams, reference_date=cutoff, xi=xi,
                                                       lambda_reg=lambda_reg, xg=league in XG_COMPETITIONS)
                    models = {dc_prefix(w, s): blend_xg_strengths(dc, xg, w, s)
                              for w in xg_grid for s in (xg_scale_grid if w else [1.0])}
                    for m in future.itertuples(index=False):
                        row = {"league": league, "season": season, "forecast_at": cutoff.isoformat(),
                               "utcDate": m.utcDate.isoformat(), "training_last_available_at": train["available_at"].max().isoformat(),
                               "training_matches": len(train), "homeTeam": m.homeTeam, "awayTeam": m.awayTeam,
                               "y": 0 if m.homeGoals > m.awayGoals else 1 if m.homeGoals == m.awayGoals else 2,
                               "odds_source": m.odds_source, **{f"book_{c}": getattr(m, f"book_{c}") for c in "hda"},
                               **{f"elo_{c}": p for c, p in zip("hda", elo.predict_probs(m.homeTeam, m.awayTeam))}}
                        for prefix, model in models.items():
                            row.update({f"{prefix}_{c}": p for c, p in zip("hda", model.match_outcome_probs(m.homeTeam, m.awayTeam))})
                        rows.append(row)
                frame = pd.DataFrame(rows)
                frame.to_csv(part_path, index=False)
                cfg_path.write_text(json.dumps(part_cfg, indent=2) + "\n")
                LOG.info("Built %s/%s: %s matches.", league, season, len(frame))
            frames.append(frame)
    dataset = pd.concat(frames, ignore_index=True)
    path = output / "dataset.csv"
    dataset.to_csv(path, index=False)
    metadata = {**config, "matches": len(dataset), "coverage": coverage, "sha256": digest(path)}
    (output / "dataset.json").write_text(json.dumps(metadata, indent=2) + "\n")
    return dataset, metadata


def _balance(frame):
    w = 1 / frame.groupby(["league", "season"])["y"].transform("size").to_numpy(dtype=float)
    return w / w.sum()


def _inputs(frame, xg_weight, xg_scale=1.0):
    arrays = [frame[[f"{p}_{c}" for c in "hda"]].to_numpy(dtype=float) for p in (dc_prefix(xg_weight, xg_scale), "elo", "book")]
    return *(np.log(np.clip(p, 1e-12, 1)) for p in arrays), np.isfinite(arrays[2]).all(axis=1)


def _loss(logits, y, weights):
    return float(weights @ (logsumexp(logits, axis=1) - logits[np.arange(len(y)), y]))


def score(frame, xg_weight, weights, xg_scale=1.0):
    dc, elo, book, avail = _inputs(frame, xg_weight, xg_scale)
    y, bal = frame["y"].to_numpy(dtype=int), _balance(frame)
    ms = weights["main"] / (weights["main"] + weights["elo"])
    model = ms * dc + (1 - ms) * elo
    no_odds = _loss(model, y, bal)
    res = {"matches": len(frame), "odds_matches": int(avail.sum()), "no_odds_log_loss": no_odds,
           "dc_log_loss": _loss(dc, y, bal), "elo_log_loss": _loss(elo, y, bal)}
    if avail.any():
        ob = _balance(frame.loc[avail])
        with_odds = _loss((1 - weights["odds"]) * model[avail] + weights["odds"] * book[avail], y[avail], ob)
        res.update(with_odds_log_loss=with_odds, book_log_loss=_loss(book[avail], y[avail], ob), objective=(no_odds + with_odds) / 2)
    else:
        res["objective"] = no_odds
    return res


def fit_weights(frame, xg_weight, xg_scale=1.0):
    dc, elo, book, avail = _inputs(frame, xg_weight, xg_scale)
    y, bal, diff = frame["y"].to_numpy(dtype=int), _balance(frame), dc - elo
    ob = _balance(frame.loc[avail]) if avail.any() else None
    actual = np.eye(3)[y]

    def objective(params):
        odds_s, main_s = params
        model = elo + main_s * diff
        res = np.exp(model - logsumexp(model, axis=1, keepdims=True)) - actual
        loss, grad = _loss(model, y, bal), np.array([0.0, bal @ (res * diff).sum(axis=1)])
        if avail.any():
            mdiff = book[avail] - model[avail]
            mkt = model[avail] + odds_s * mdiff
            mres = np.exp(mkt - logsumexp(mkt, axis=1, keepdims=True)) - actual[avail]
            loss = (loss + _loss(mkt, y[avail], ob)) / 2
            grad = (grad + [ob @ (mres * mdiff).sum(axis=1), ob @ (mres * ((1 - odds_s) * diff[avail])).sum(axis=1)]) / 2
        return loss, grad

    fits = [minimize(objective, [q, 0.75], jac=True, method="L-BFGS-B", bounds=[(0, 1 - 1e-6), (0, 1)],
                     options={"ftol": 1e-12, "gtol": 1e-8}) for q in (0.0, 0.55, 0.9)]
    ok = [f for f in fits if f.success]
    if not ok:
        raise RuntimeError(f"Weight optimization failed: {fits[0].message}")
    odds_s, main_s = min(ok, key=lambda f: f.fun).x
    if not avail.any():
        odds_s = 0.0
    weights = {"main": float((1 - odds_s) * main_s), "odds": float(odds_s), "elo": float((1 - odds_s) * (1 - main_s))}
    return {"xg_weight": float(xg_weight), "xg_scale": float(xg_scale), "weights": weights,
            "no_odds_weights": {"main": float(main_s), "elo": float(1 - main_s)}, "metrics": score(frame, xg_weight, weights, xg_scale)}


def select_weights(frame, xg_grid, xg_scale_grid=(1.0,)):
    cands = [fit_weights(frame, w, s) for w in xg_grid for s in (xg_scale_grid if w else [1.0])]
    return min(cands, key=lambda c: (c["metrics"]["objective"], c["xg_weight"], abs(c["xg_scale"] - 1))), cands


def calibrate(frame, metadata, *, robustness=None, robustness_metadata=None, holdout_seasons=2):
    seasons, leagues = sorted(frame["season"].unique().tolist()), sorted(frame["league"].unique().tolist())
    if frame.empty or len(seasons) <= holdout_seasons or holdout_seasons < 1 or len(leagues) < 2:
        raise ValueError("Calibration needs multiple leagues and more seasons than the chronological holdout.")
    if frame[["league", "season", "utcDate", "homeTeam", "awayTeam"]].duplicated().any():
        raise ValueError("Calibration contains duplicate matches.")
    if (pd.to_datetime(frame["training_last_available_at"], utc=True) > pd.to_datetime(frame["forecast_at"], utc=True)).any():
        raise ValueError("Training results extend past a forecast origin.")
    xg_grid, xg_scale_grid = metadata["xg_grid"], metadata.get("xg_scale_grid", [1.0])
    if 0 not in xg_grid or not frame["book_h"].notna().any():
        raise ValueError("Calibration needs the xG=0 baseline and historical odds.")
    held_out = seasons[-holdout_seasons:]
    frozen, _ = select_weights(frame[~frame["season"].isin(held_out)], xg_grid, xg_scale_grid)
    ev = lambda sub, f: {"fitted": score(sub, f["xg_weight"], f["weights"], f["xg_scale"]), "baseline": score(sub, 0, LEGACY_WEIGHTS)}
    chronological = {"training_seasons": seasons[:-holdout_seasons], "held_out_seasons": held_out, **frozen,
                     "evaluation": ev(frame[frame["season"].isin(held_out)], frozen)}
    folds = [{"held_out": col, "value": val, **(f := select_weights(frame[frame[col] != val], xg_grid, xg_scale_grid)[0]),
              "evaluation": ev(frame[frame[col] == val], f)} for col, vals in (("season", seasons), ("league", leagues)) for val in vals]
    fitted, grid = select_weights(frame, xg_grid, xg_scale_grid)
    report = {"schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(), **fitted,
              "fit_settings": {k: metadata[k] for k in ("xi", "lambda_reg", "prior_seasons")},
              "dataset": metadata, "grid": grid, "chronological_holdout": chronological, "folds": folds,
              "baseline": score(frame, 0, LEGACY_WEIGHTS)}
    if robustness is not None:
        outside = sorted(robustness["league"].unique().tolist())
        if set(outside) & set(leagues):
            raise ValueError("Robustness leagues must be excluded from fitting.")
        report["robustness"] = {lg: ev(robustness[robustness["league"] == lg], fitted) for lg in outside}
        report["robustness_dataset"] = robustness_metadata
    try:
        rev = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        rev = None
    report["code_version"] = {"git_revision": rev, "feature_sha256": metadata["feature_code_sha256"], "optimizer_sha256": digest(Path(__file__))}
    sig = json.dumps({k: v for k, v in report.items() if k != "created_at"}, sort_keys=True)
    report["version"] = f"global-{digest(sig)[:12]}"
    return report


def _slim_weights_artifact(report):
    return {
        "schema_version": report["schema_version"], "version": report["version"], "created_at": report["created_at"],
        "weights": report["weights"], "no_odds_weights": report["no_odds_weights"],
        "xg_weight": report["xg_weight"], "xg_scale": report["xg_scale"], "fit_settings": report["fit_settings"],
        "dataset": {k: report["dataset"][k] for k in ("leagues", "seasons", "sha256")},
    }


def _read_dataset(path):
    metadata = json.loads(path.with_suffix(".json").read_text())
    if digest(path) != metadata["sha256"]:
        raise ValueError("Dataset checksum does not match its metadata.")
    return pd.read_csv(path), metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build prior-only multi-league forecasts and fit global weights.")
    parser.add_argument("--leagues", nargs="+", default=list(CALIBRATION_LEAGUES))
    parser.add_argument("--robustness-leagues", nargs="*", default=list(ROBUSTNESS_LEAGUES))
    parser.add_argument("--seasons", nargs="+", type=int, default=list(range(2015, 2026)))
    parser.add_argument("--xg-grid", nargs="+", type=float, default=list(XG_GRID))
    parser.add_argument("--xg-scale-grid", nargs="+", type=float, default=list(XG_SCALE_GRID))
    parser.add_argument("--prior-seasons", type=int, default=2)
    parser.add_argument("--xi", type=float, default=0.003)
    parser.add_argument("--lambda-reg", type=float, default=2.0)
    parser.add_argument("--holdout-seasons", type=int, default=2)
    parser.add_argument("--out-dir", type=Path, default=Path("out/global-calibration"))
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--robustness-dataset", type=Path)
    parser.add_argument("--weights-out", type=Path)
    parser.add_argument("--cache", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    opts = {k: getattr(args, k) for k in ("seasons", "prior_seasons", "xi", "lambda_reg", "cache")}
    frame, metadata = _read_dataset(args.dataset) if args.dataset else build_dataset(
        leagues=args.leagues, out_dir=args.out_dir / "features", xg_grid=args.xg_grid, xg_scale_grid=args.xg_scale_grid, **opts)
    rob, rob_meta = (None, None)
    if args.robustness_dataset:
        rob, rob_meta = _read_dataset(args.robustness_dataset)
    elif not args.dataset and args.robustness_leagues:
        rob, rob_meta = build_dataset(leagues=args.robustness_leagues, out_dir=args.out_dir / "robustness",
                                      xg_grid=metadata["xg_grid"], xg_scale_grid=metadata.get("xg_scale_grid", [1.0]), **opts)
    report = calibrate(frame, metadata, robustness=rob, robustness_metadata=rob_meta, holdout_seasons=args.holdout_seasons)
    (args.out_dir / "calibrated_weights.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    if args.weights_out:
        args.weights_out.parent.mkdir(parents=True, exist_ok=True)
        args.weights_out.write_text(json.dumps(_slim_weights_artifact(report), indent=2, allow_nan=False) + "\n")
    print(json.dumps({k: report[k] for k in ("version", "weights", "no_odds_weights", "xg_weight", "xg_scale", "metrics")}, indent=2))
    return 0


def _shape_loss(frame, shrink, trials):
    goals = np.arange(11)
    masks = (goals[:, None] > goals, goals[:, None] == goals, goals[:, None] < goals)
    pull = np.exp(-(1 - shrink) * frame.openness.to_numpy())
    _, raw = score_matrix_from_rates(frame.lam.to_numpy() * pull, frame.mu.to_numpy() * pull, frame.rho.to_numpy(), trials=trials)
    w = DEFAULT_WEIGHTS["main"] / (DEFAULT_WEIGHTS["main"] + DEFAULT_WEIGHTS["elo"])
    mass = np.stack([raw[:, m].sum(axis=1) for m in masks], axis=1)
    elo = frame[["elo_home", "elo_draw", "elo_away"]].to_numpy()
    p = np.exp(w * np.log(np.clip(mass, 1e-12, 1)) + (1 - w) * np.log(np.clip(elo, 1e-12, 1)))
    p /= p.sum(axis=1, keepdims=True)
    out = raw.copy()
    for j, m in enumerate(masks):
        out[:, m] *= (p[:, j] / mass[:, j])[:, None]
    out /= out.sum(axis=(1, 2), keepdims=True)
    hg, ag = frame.homeGoals.to_numpy(), frame.awayGoals.to_numpy()
    exact = np.where((hg <= 10) & (ag <= 10), out[np.arange(len(out)), np.minimum(hg, 10), np.minimum(ag, 10)], 0.0)
    return float(-np.log(np.clip(exact, 1e-12, None)).mean())


def fit_goal_shape(frame):
    fits = {t: (float(r.x), float(r.fun)) for t in TRIALS_GRID
            if (r := minimize_scalar(lambda s, tr=t: _shape_loss(frame, s, tr), bounds=(0.3, 1.0), method="bounded", options={"xatol": 1e-4}))}
    trials = min(fits, key=lambda t: fits[t][1])
    return {"shrink": fits[trials][0], "trials": trials, "train_exact_log_loss": fits[trials][1]}


def _replay_shape_rows(job, *, cache_dir, offline):
    from forecast_calibration.replay import replayed_matches
    return pd.DataFrame([row for row, _, _ in replayed_matches(job, cache_dir=cache_dir, offline=offline)])


def main_goal_shape(argv=None):
    parser = argparse.ArgumentParser(description="Refit the goal model shape (openness shrink and binomial trials).")
    parser.add_argument("--leagues", nargs="+", default=list(CALIBRATION_LEAGUES))
    parser.add_argument("--seasons", nargs="+", type=int, default=list(range(2015, 2026)))
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache"))
    parser.add_argument("--offline", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--replays", type=Path, default=Path("out/goal-shape/replays.csv"))
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("--out", type=Path, default=GOAL_SHAPE_ARTIFACT_PATH)
    args = parser.parse_args(argv)
    if not args.reuse:
        jobs = [(lg, s) for s in args.seasons for lg in args.leagues]
        with Pool(args.jobs) as pool:
            frame = pd.concat(pool.map(partial(_replay_shape_rows, cache_dir=args.cache_dir, offline=args.offline), jobs), ignore_index=True)
        args.replays.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(args.replays, index=False)
    frame = pd.read_csv(args.replays)
    shape = fit_goal_shape(frame)
    rhash = digest(args.replays)
    artifact = {
        "schema_version": 1, "version": "shape-" + digest(json.dumps([shape["shrink"], shape["trials"], rhash]))[:12],
        "created_at": datetime.now(timezone.utc).isoformat(), "shrink": shape["shrink"], "trials": shape["trials"],
    }
    args.out.write_text(json.dumps(artifact, indent=2) + "\n")
    print(json.dumps({**artifact, "train_exact_log_loss": shape["train_exact_log_loss"], "weight_calibration_version": CALIBRATION_VERSION}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
