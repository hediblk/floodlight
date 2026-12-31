from datetime import date, timedelta
from hashlib import sha256
import json
from statistics import mean

from inference import summarize
from replay import DEV, HERE, KEY, OUT, PLAN, SCORES, load, settle, verify
from standing_prediction import defaults


def read(name, run, expected):
    path = OUT / f"{name}.jsonl"
    if sha256(path.read_bytes()).hexdigest() != run["files"][path.name]:
        raise ValueError(f"Changed ledger: {name}")
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    for r in rows:
        if not r["last_result"] < r["origin"] < r["kickoff"] or (r["last_xg"] and r["last_xg"] >= r["origin"]):
            raise ValueError("Ineligible feature timestamp")
    outcomes = {r["id"]: (r["score"], r["y"]) for r in rows}
    paired = settle(rows, expected[KEY + SCORES + ["origin"]])
    if any(outcomes[r["id"]] != (r["score"], r["y"]) for r in paired):
        raise ValueError("Ledger outcomes disagree with native archive")
    return paired


def estimate(rows, *, model="blend", draws=PLAN["draws"], weekly=False):
    pairs = [dict(r, blend=r[model]) for r in rows]
    dates = [date.fromisoformat(r["kickoff"][:10]) for r in pairs]
    start = min(dates) - timedelta(days=min(dates).weekday())
    end = max(dates) + timedelta(days=7 - max(dates).weekday())
    result = summarize(pairs, start.isoformat(), end.isoformat(), draws=draws, seed=PLAN["seed"])
    if not weekly:
        result.pop("weekly")
    return result


def coverage(data, rows):
    output = []
    for (league, season), group in data.groupby(["league", "season"]):
        cohort = [r for r in rows if r["league"] == league and r["season"] == season]
        output.append(dict(league=league, season=int(season), source=len(group), paired=len(cohort),
                           missing_xg=int(group[["home_xg", "away_xg"]].isna().any(axis=1).sum()),
                           before_02_utc=int((group.utcDate.dt.hour < 2).sum()),
                           origins=len({r["origin"] for r in cohort}),
                           forecasts_with_masked_xg=sum(r["results"] > r["xg"] for r in cohort)))
    return output


def clean(rows):
    # Historical coverage locates join conflicts only at league-season resolution.
    lookup = {v["uk"]: k for k, v in defaults.LEAGUES.items()}
    exclude = {(lookup[r["league"]], r["season"] + offset)
               for r in defaults.CALIBRATION["dataset"]["coverage"] if r["xg"]["matched"] != r["matches"]
               for offset in range(3)}
    return [r for r in rows if (r["league"], r["season"]) not in exclude]


def main():
    verify()
    run = json.loads((OUT / "run.json").read_text())
    if (run["protocol_sha256"] != sha256((HERE / "protocol.json").read_bytes()).hexdigest()
            or run["replay_sha256"] != sha256((HERE / "replay.py").read_bytes()).hexdigest()):
        raise ValueError("Rerun replay with the frozen protocol and code")
    data = load()
    all_rows = read("development", run, data[data.season != DEV["warmup"]])
    stress = read("stress", run, data[data.season.isin(DEV["seasons"])])
    rows = [r for r in all_rows if r["season"] in DEV["seasons"]]
    partial = [r for r in all_rows if r["season"] == DEV["partial_season_separate"]]
    cells = [estimate([r for r in rows if r["league"] == league and r["season"] == season], draws=0)["delta"]
             for league in PLAN["leagues"] for season in DEV["seasons"]]
    result = {
        "run": run, "coverage": coverage(data, all_rows),
        "full": estimate(rows, weekly=True),
        "by_league": {k: estimate([r for r in rows if r["league"] == k]) for k in PLAN["leagues"]},
        "by_season": {k: estimate([r for r in rows if r["season"] == k]) for k in DEV["seasons"]},
        "equal_league_season_delta": {k: mean(c[k] for c in cells) for k in ("log_loss", "brier")},
        "recent": estimate([r for r in rows if r["season"] in (2024, 2025)]),
        "without_flagged_windows": estimate(clean(rows)),
        "stress": estimate(stress),
        "partial_native_only": estimate(partial),
        "diagnostics_vs_dc": {k: estimate(rows, model=k, draws=0) for k in ("elo", "legacy_like", "half", "linear")},
    }
    (OUT / "summary.json").write_text(json.dumps(result, allow_nan=False, indent=2) + "\n")
    for name in ("full", "recent", "stress", "without_flagged_windows", "partial_native_only"):
        s = result[name]
        print(name, s["n"], s["delta"], s["bootstrap"]["2"]["log_loss"])


if __name__ == "__main__":
    main()
