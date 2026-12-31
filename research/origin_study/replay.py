import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import platform

import numpy as np
import pandas as pd
import scipy

from standing_prediction import defaults
from standing_prediction.dixon_coles import blend_probabilities
from standing_prediction.predict_positions import fit_model_components
from standing_prediction.xg import blend_xg_strengths

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "out/origin_study"
PLAN = json.loads((HERE / "protocol.json").read_text())
DEV = PLAN["development"]
KEY = ["id", "league", "season", "utcDate", "homeTeam", "awayTeam"]
SCORES = ["homeGoals", "awayGoals"]
XG = ["home_xg", "away_xg"]


def digest(paths):
    h = sha256()
    for p in sorted(paths):
        h.update(f"{p.relative_to(ROOT)} {sha256(p.read_bytes()).hexdigest()}\n".encode())
    return h.hexdigest()


def verify():
    src = ROOT / "src/standing_prediction"
    if Path(defaults.__file__).resolve().parent != src:
        raise ValueError("Set PYTHONPATH=src to use the frozen checkout")
    if digest(p for p in src.iterdir() if p.suffix in {".py", ".json"}) != PLAN["source_digest"]:
        raise ValueError(f"Model or artifact drift from {PLAN['base']}")
    if digest((ROOT / "data/xg").glob("*/*.csv.gz")) != PLAN["understat_digest"]:
        raise ValueError("Understat archive drift")


def validate(frame):
    if frame[KEY + SCORES].isna().any().any() or frame.id.duplicated().any():
        raise ValueError("Missing identity, missing score or duplicate Understat ID")
    if frame.duplicated(["league", "season", "homeTeam", "awayTeam"]).any() or (frame.homeTeam == frame.awayTeam).any():
        raise ValueError("Ambiguous ordered fixture")
    for col in ["id", *SCORES]:
        if not pd.api.types.is_integer_dtype(frame[col]) or (frame[col] < 0).any():
            raise ValueError(f"Invalid {col}")
    if (frame.id == 0).any() or (frame[XG] < 0).any().any() or np.isinf(frame[XG]).any().any():
        raise ValueError("Invalid ID or xG")
    if not (frame.utcDate.dt.year - frame.season).isin([0, 1]).all():
        raise ValueError("Kickoff outside source season years")


def load():
    pieces = []
    for league in PLAN["leagues"]:
        directory = ROOT / "data/xg" / defaults.LEAGUES[league]["understat"]
        for year in [DEV["warmup"], *DEV["seasons"], DEV["partial_season_separate"]]:
            frame = pd.read_csv(directory / f"{year}.csv.gz").rename(columns={"understat_id": "id"})
            frame["league"], frame["season"] = league, year
            pieces.append(frame[KEY + SCORES + XG])
    frame = pd.concat(pieces, ignore_index=True)
    frame["utcDate"] = pd.to_datetime(frame.utcDate, utc=True)
    validate(frame)
    frame["origin"] = frame.utcDate.dt.normalize() - pd.Timedelta(days=1)
    frame["result_at"] = frame.utcDate + pd.Timedelta(hours=DEV["result_delay_hours"])
    return frame.sort_values(["utcDate", "id"]).reset_index(drop=True)


def training(history, origin):
    # Independent clocks. Never drop a result just because xG is still masked.
    eligible = (history.utcDate < origin) & (history.result_at < origin)
    train = history.loc[eligible, KEY + SCORES + XG + ["result_at", "xg_at"]].copy()
    hidden = ~train.xg_at.lt(origin) | train[XG].isna().any(axis=1)
    train.loc[hidden, XG] = np.nan
    train.loc[hidden, "xg_at"] = pd.NaT
    return train


def iso(value):
    return None if pd.isna(value) else value.isoformat().replace("+00:00", "Z")


def predict(train, targets, origin, diagnostics):
    if (train.empty or targets.id.isin(train.id).any() or not (targets.utcDate > origin).all()
            or not train.utcDate.lt(origin).all() or not train.result_at.lt(origin).all()
            or not train.loc[train[XG].notna().any(axis=1), "xg_at"].lt(origin).all()):
        raise ValueError("Invalid training window or fixture overlap")
    teams = sorted(set(targets.homeTeam) | set(targets.awayTeam))
    raw, elo, xg = fit_model_components(train, teams=teams, reference_date=origin, xg=True)
    model = blend_xg_strengths(raw, xg, defaults.DEFAULT_XG_WEIGHT, defaults.DEFAULT_XG_SCALE)
    result_ids = train.id.to_numpy(dtype="<i8")
    xg_ids = train.loc[train.xg_at.notna(), "id"].to_numpy(dtype="<i8")
    # These IDs index the byte-frozen archive, not a mutable provider API.
    info = dict(origin=iso(origin), results=len(train), xg=len(xg_ids),
                last_result=iso(train.result_at.max()), last_xg=iso(train.xg_at.max()),
                input_ids_sha256=sha256(result_ids.tobytes() + b"|" + xg_ids.tobytes()).hexdigest())
    for m in targets.itertuples(index=False):
        dc = model.match_outcome_probs(m.homeTeam, m.awayTeam)
        e = elo.predict_probs(m.homeTeam, m.awayTeam)
        blend = blend_probabilities(dc, p_elo=e, weights=defaults.DEFAULT_WEIGHTS)
        row = dict(id=m.id, league=m.league, season=m.season, home=m.homeTeam, away=m.awayTeam,
                   kickoff=iso(m.utcDate), **info, dc=dc, elo=e, blend=blend)
        if diagnostics:
            share = defaults.CALIBRATION["no_odds_weights"]["elo"]
            row["half"] = blend_probabilities(dc, p_elo=e, weights={"main": 1 - share / 2, "elo": share / 2})
            row["linear"] = ((1 - share) * np.array(dc) + share * np.array(e)).tolist()
            row["legacy_like"] = blend_probabilities(raw.match_outcome_probs(m.homeTeam, m.awayTeam),
                                                     p_elo=e, weights={"main": .35, "elo": .10})
        yield row


def replay(job):
    history, year, delay = job
    if history.league.nunique() != 1 or not history.season.between(year - defaults.DEFAULT_FIT["prior_seasons"], year).all():
        raise ValueError("Mixed leagues or seasons outside history window")
    history = history.assign(xg_at=history.utcDate + pd.Timedelta(hours=delay))
    targets = history.loc[history.season == year, KEY + ["origin"]]
    if targets.empty or not targets.origin.eq(targets.utcDate.dt.normalize() - pd.Timedelta(days=1)).all():
        raise ValueError("Missing target season or drifted forecast origin")
    diagnostics = year in DEV["seasons"] and delay == DEV["xg_delay_hours"]
    rows = []
    for origin, group in targets.groupby("origin", sort=True):
        rows.extend(predict(training(history, origin), group[KEY], origin, diagnostics))
    return rows


def settle(rows, expected):
    if not expected.id.is_unique:
        raise ValueError("Duplicate outcome ID")
    outcomes = expected.set_index("id").to_dict("index")
    for r in rows:
        m = outcomes.pop(r["id"], None)
        if m is None or (m["league"], m["season"], m["homeTeam"], m["awayTeam"], iso(m["utcDate"]), iso(m["origin"])) != (
                r["league"], r["season"], r["home"], r["away"], r["kickoff"], r["origin"]):
            raise ValueError(f"Missing, duplicate or conflicting fixture {r['id']}")
        h, a = m["homeGoals"], m["awayGoals"]
        r.update(score=[h, a], y=0 if h > a else 1 if h == a else 2)
    if outcomes:
        raise ValueError("Unforecast fixtures in denominator")
    return sorted(rows, key=lambda r: (r["kickoff"], r["id"]))


def main():
    parser = argparse.ArgumentParser(description="Development only. Requires no provider credentials or caches.")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    verify()
    data = load()
    OUT.mkdir(parents=True, exist_ok=True)
    meta = dict(protocol_sha256=sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
                python=platform.python_version(), numpy=np.__version__, pandas=pd.__version__, scipy=scipy.__version__,
                replay_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), files={})
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for label, delay, years in [
            ("development", DEV["xg_delay_hours"], DEV["seasons"] + [DEV["partial_season_separate"]]),
            ("stress", DEV["stress_xg_delay_hours"], DEV["seasons"]),
        ]:
            jobs = [(group[group.season.between(year - defaults.DEFAULT_FIT["prior_seasons"], year)], year, delay)
                    for year in years for _, group in data.groupby("league")]
            rows = [row for group in pool.map(replay, jobs) for row in group]
            paired = settle(rows, data.loc[data.season.isin(years), KEY + SCORES + ["origin"]])
            file = OUT / f"{label}.jsonl"
            file.write_text("".join(json.dumps(r, allow_nan=False) + "\n" for r in paired))
            meta["files"][file.name] = sha256(file.read_bytes()).hexdigest()
            print(label, len(paired), meta["files"][file.name], flush=True)
    (OUT / "run.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    main()
