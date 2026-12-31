from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import numpy as np

from standing_prediction import defaults
from standing_prediction.dixon_coles import DixonColesModel, blend_probabilities
from standing_prediction.elo import EloModel
from standing_prediction.scorecard import proper_scores

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLAN = json.loads((HERE / "manifest.json").read_text())
END = PLAN["outcomes_revision"]
OUT = ROOT / "out/paired_domestic"


def utc(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Timestamp missing offset")
    return stamp.astimezone(timezone.utc)


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def verify_freeze():
    source = ROOT / "src/standing_prediction"
    if Path(defaults.__file__).resolve().parent != source:
        raise ValueError("Use PYTHONPATH=src from this checkout")
    files = ["defaults.py", "dixon_coles.py", "elo.py", "scorecard.py",
             "calibrated_weights.json", "goal_shape.json", "goal_market_calibration.json",
             "goal_market_calibration_poisson.json", "odds.py", "utils.py", "__init__.py"]
    for path in [source / name for name in files] + [ROOT / "requirements-lock.txt"]:
        if path.read_bytes() != git("show", f"{PLAN['model_revision']}:{path.relative_to(ROOT)}"):
            raise ValueError(f"Frozen code or settings changed: {path}")
    for name, key in [("calibrated_weights", "weights_sha256"), ("goal_shape", "shape_sha256")]:
        if sha256((source / f"{name}.json").read_bytes()).hexdigest() != PLAN[key]:
            raise ValueError(f"Unexpected {name} digest")
    if utc(git("show", "-s", "--format=%cI", END).decode().strip()) != utc(PLAN["as_of"]):
        raise ValueError("Outcome snapshot date mismatch")


def summarize(rows):
    means = {}
    for field in ("blend", "dc", "published"):
        scores = [proper_scores(r[field], r["y"]) for r in rows]
        means[field] = {m: float(np.mean([s[m] for s in scores])) for m in ("log_loss", "brier")}
    means["delta"] = {m: means["blend"][m] - means["dc"][m] for m in means["dc"]}
    return means


def block_interval(rows):
    blocks = defaultdict(list)
    for r in rows:
        blocks[r["week"]].append(np.log(r["dc"][r["y"]]) - np.log(r["blend"][r["y"]]))
    if len(blocks) < 2:
        return None
    spec = PLAN["bootstrap"]
    weeks = sorted(blocks)
    sums = np.array([sum(blocks[w]) for w in weeks])
    sizes = np.array([len(blocks[w]) for w in weeks])
    indices = np.random.default_rng(spec["seed"]).integers(len(weeks), size=(spec["draws"], len(weeks)))
    draws = sums[indices].sum(axis=1) / sizes[indices].sum(axis=1)
    return np.quantile(draws, spec["quantiles"]).tolist()


def models(engine):
    clubs = engine["clubs"]
    if (engine["weights"] != defaults.CALIBRATION["no_odds_weights"]
            or engine["rate_bounds"] is not None or engine["max_goals"] != 10):
        raise ValueError("Unexpected domestic settings")
    # The saved strengths already include xG. Apply today's frozen goal shape once.
    dc = DixonColesModel(
        teams=tuple(clubs), team_index={team: i for i, team in enumerate(clubs)},
        intercept=engine["intercept"], home_advantage=engine["home_advantage"], rho=engine["rho"],
        attack=np.array([t["attack"] for t in clubs.values()]),
        defense=np.array([t["defense"] for t in clubs.values()]),
        xi=defaults.DEFAULT_FIT["xi"], fitted_at=utc(engine["as_of"]), **defaults.GOAL_SHAPE,
    )
    elo = EloModel({team: t["elo"] for team, t in clubs.items()}, **engine["elo"])
    return dc, elo


def predict(engine, home, away):
    if home == away or not {home, away} <= engine["clubs"].keys():
        raise ValueError("Invalid clubs")
    dc, elo = models(engine)
    component = dc.match_outcome_probs(home, away, max_goals=engine["max_goals"])
    p_elo = elo.predict_probs(home, away)
    blend = blend_probabilities(component, p_elo=p_elo, weights=defaults.DEFAULT_WEIGHTS)
    for p in (component, p_elo, blend):
        if not all(0 < v < 1 for v in p) or abs(sum(p) - 1) > 1e-12:
            raise ValueError("Invalid probabilities")
    return {"dc": component, "elo": p_elo, "blend": blend}


def archive(revision, path):
    return json.loads(git("show", f"{revision}:site/data/{path}.json"))


def snapshots():
    history = git("log", "--first-parent", "--reverse", "--format=%H %cI", END,
                  "--", "site/data/matchups.json")
    if sha256(history).hexdigest() != PLAN["snapshot_index_sha256"]:
        raise ValueError("Incomplete snapshot index. Use a full checkout of the frozen history.")
    index = {}
    for line in history.decode().splitlines():
        revision, captured = line.split()
        engines = archive(revision, "matchups")["engines"]
        for slug, engine in engines.items():
            key = slug, engine["generated_at"]
            index.setdefault(key, (revision, captured, engine))
    return index


def fixtures(data, slug):
    matches = {m["id"]: m for m in data["matches"]}
    if data["slug"] != slug or len(matches) != len(data["matches"]):
        raise ValueError("Wrong league or duplicate fixture")
    return matches


def pair(match, receipt, before, engine, captured):
    if any(match[k] != before[k] for k in ("id", "home_id", "away_id", "kickoff")):
        raise ValueError("Wrong fixture")
    if (before["status"] not in {"TIMED", "SCHEDULED"} or before.get("score") is not None
            or receipt["kickoff"] != match["kickoff"]
            or receipt["generated_at"] != match["at"] or engine["generated_at"] != match["at"]
            or before["at"] != engine["as_of"]
            or not utc(before["at"]) <= utc(match["at"]) <= utc(captured) < utc(match["kickoff"])):
        raise ValueError("Unverified forecast origin")
    if (not before.get("receipt") or any(before["receipt"][k] != receipt[k]
            for k in ("kickoff", "generated_at", "p", "elo"))
            or before["p"] != receipt["p"] or match["p"] != receipt["p"]):
        raise ValueError("Receipt differs from archived forecast")
    predictions = predict(engine, before["home_slug"], before["away_slug"])
    if not np.allclose(predictions["elo"], receipt["elo"], atol=1e-6, rtol=0):
        raise ValueError("Archived Elo mismatch")
    return {**predictions, "origin": before["at"], "generated_at": match["at"],
            "captured": captured, "published": receipt["p"]}


def load_origin(rev, code, slug, engine):
    league = archive(rev, slug)
    data = archive(rev, f"matches/{slug}")
    if (league["code"] != code or league["slug"] != slug or league["season"] != PLAN["season"]
            or league["generated_at"] != engine["generated_at"]
            or league["as_of"] != engine["as_of"] or data["generated_at"] != engine["as_of"]):
        raise ValueError("League snapshot mismatch")
    clubs = {t["id"]: t["slug"] for t in league["teams"]}
    if len(clubs) != len(league["teams"]) or set(clubs.values()) != set(engine["clubs"]):
        raise ValueError("Invalid team mapping")
    matches = fixtures(data, slug)
    receipts = archive(rev, f"history/{PLAN['season'][:4]}/forecasts/{slug}")["fixtures"]
    for m in matches.values():
        m["receipt"] = receipts.get(str(m["id"]))
        m.update(home_slug=clubs[m["home_id"]], away_slug=clubs[m["away_id"]])
    return matches


def ledger():
    index = snapshots()
    for code in PLAN["leagues"]:
        slug = defaults.LEAGUES[code]["slug"]
        data = archive(END, f"matches/{slug}")
        history = archive(END, f"history/{PLAN['season'][:4]}/forecasts/{slug}")
        if (history["slug"] != slug or history["season"] != PLAN["season"]
                or utc(data["generated_at"]) > utc(PLAN["as_of"])):
            raise ValueError("Invalid settlement snapshot")
        origins = {}
        for m in fixtures(data, slug).values():
            if m["status"] != "FINISHED":
                continue
            kickoff = utc(m["kickoff"])
            h, a = m["score"]
            if kickoff >= utc(data["generated_at"]) or any(type(g) is not int or g < 0 for g in (h, a)):
                raise ValueError("Invalid outcome")
            row = {k: m[k] for k in ("id", "home_id", "away_id", "kickoff", "score")}
            row.update(league=code, y=0 if h > a else 1 if h == a else 2,
                       week=(kickoff.date() - timedelta(days=kickoff.weekday())).isoformat())
            receipt = history["fixtures"].get(str(m["id"]))
            if not m.get("published") or receipt is None:
                row["status"] = "no_receipt"
            elif receipt["kickoff"] != m["kickoff"]:
                row["status"] = "kickoff_changed"
            elif (slug, receipt["generated_at"]) not in index:
                row["status"] = "no_engine"
            else:
                rev, captured, engine = index[slug, receipt["generated_at"]]
                if rev not in origins:
                    origins[rev] = load_origin(rev, code, slug, engine)
                before = origins[rev][m["id"]]
                predictions = pair(m, receipt, before, engine, captured)
                row.update(predictions, status="paired", revision=rev)
                scores = summarize([row])
                row.update(delta=scores["delta"])
            yield row


def report(rows):
    paired = [r for r in rows if r["status"] == "paired"]
    result = {"coverage": dict(Counter(r["status"] for r in rows)),
              "eligible": len(rows), "scored": len(paired)}
    if paired:
        result.update(scores=summarize(paired), log_loss_interval=block_interval(paired))
    return result


def main():
    verify_freeze()
    rows = sorted(ledger(), key=lambda r: (r["kickoff"], r["league"], r["id"]))
    summary = {"plan": PLAN, "overall": report(rows)}
    weeks = sorted({r["week"] for r in rows if r["status"] == "paired"})
    for key, values in [("league", PLAN["leagues"]), ("week", weeks)]:
        summary[key] = {v: report([r for r in rows if r[key] == v]) for v in values}
    OUT.mkdir(parents=True, exist_ok=True)
    for name, value in [("ledger", rows), ("summary", summary)]:
        path = OUT / f"{name}.json"
        path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")
        print(path.relative_to(ROOT), sha256(path.read_bytes()).hexdigest())
    print(json.dumps(summary["overall"], indent=2))


if __name__ == "__main__":
    main()
