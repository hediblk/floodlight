import math
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from standing_prediction.odds import match_odds

MISS_KINDS = ("draw", "upset", "called", "missed_draw_call")
XG_VERDICTS = ("won", "level", "lost", "unknown")
GOAL_METRICS = ("predicted", "goals", "xg", "mae_goals", "mae_xg")


def valid_pair(pair):
    return pair is not None and len(pair) == 2 and all(v is not None and math.isfinite(v) and v >= 0 for v in pair)


def _poisson_pmf(k, log_fact, mean):
    if mean <= 0:
        out = np.zeros(len(k))
        out[0] = 1.0
        return out
    return np.exp(k * math.log(mean) - mean - log_fact)


def on_chances(xg):
    if not valid_pair(xg):
        return None
    m = max(xg)
    k_max = max(25, int(m + 10 * math.sqrt(m) + 25))
    k = np.arange(k_max + 1, dtype=float)
    log_fact = np.r_[0.0, np.cumsum(np.log(np.arange(1, k_max + 1, dtype=float)))]
    home, away = _poisson_pmf(k, log_fact, xg[0]), _poisson_pmf(k, log_fact, xg[1])
    home_lt, away_lt = np.r_[0.0, np.cumsum(home)[:-1]], np.r_[0.0, np.cumsum(away)[:-1]]
    p = np.array([(home * away_lt).sum(), (home * away).sum(), (away * home_lt).sum()])
    return (p / p.sum()).tolist()


def miss_breakdown(p, result, xg):
    call, fav = max(range(3), key=lambda i: p[i]), (0 if p[0] >= p[2] else 2)
    kind = "called" if call == result else "missed_draw_call" if call == 1 else "draw" if result == 1 else "upset"
    verdict = "unknown"
    if valid_pair(xg):
        margin = (xg[0] - xg[1]) * (1 if fav == 0 else -1)
        verdict = "level" if abs(margin) <= 0.5 + 1e-12 else "won" if margin > 0 else "lost"
    return {"kind": kind, "xg": verdict}


def scoring_forecast(match, original):
    if match.get("published"):
        return {"p": match.get("p"), "elo": match.get("elo"), "call": match.get("call", [])[:2], "exp": match.get("exp")}
    if "p_home" in original:
        return {"p": [original[k] for k in ("p_home", "p_draw", "p_away")], "elo": original.get("elo"),
                "call": original.get("pick_score", [])[:2], "exp": [original.get(k) for k in ("exp_home_goals", "exp_away_goals")]}
    return {"p": None}


def fixture_diagnostics(match, original):
    if match["status"] != "FINISHED":
        return {}
    xg, p = match.get("xg"), scoring_forecast(match, original)["p"]
    home, away = match["score"]
    result = 0 if home > away else 1 if home == away else 2
    fields = {"miss": miss_breakdown(p, result, xg)} if p is not None else {}
    if (xg_p := on_chances(xg)) is not None:
        fields["xg_p"] = xg_p
    return fields


def miss_summary(rows):
    confusion = [[0] * 3 for _ in range(3)]
    kinds = {k: {"xg": dict.fromkeys(XG_VERDICTS, 0)} for k in MISS_KINDS}
    for row in rows:
        confusion[max(range(3), key=lambda i: row["p"][i])][row["result"]] += 1
        miss = miss_breakdown(row["p"], row["result"], row.get("xg"))
        kinds[miss["kind"]]["xg"][miss["xg"]] += 1
    covered = [r for r in rows if valid_pair(r.get("xg")) and valid_pair(r.get("exp"))]
    team_games = 2 * len(covered)
    vals = {"predicted": [v for r in covered for v in r["exp"]],
            "goals": [v for r in covered for v in r["score"]],
            "xg": [v for r in covered for v in r["xg"]]}
    for key in ("goals", "xg"):
        vals[f"mae_{key}"] = [abs(p - v) for p, v in zip(vals["predicted"], vals[key])]
    goals = {"team_games": team_games, **{k: sum(vals[k]) / team_games if team_games else None for k in GOAL_METRICS}}
    chances = [(r, on_chances(r.get("xg"))) for r in rows]
    xg_scored = {}
    for key, field in (("model", "p"), ("elo", "elo"), ("frequency", "frequency")):
        sample = [(r, q) for r, q in chances if q is not None and r.get(field) is not None]
        n = len(sample)
        xg_scored[key] = {
            "n": n,
            "log_loss": sum(-sum(qi * math.log(max(pi, 1e-15)) for qi, pi in zip(q, r[field])) for r, q in sample) / n if n else None,
            "real_log_loss": sum(proper_scores(r[field], r["result"])["log_loss"] for r, _ in sample) / n if n else None,
        }
    return {"confusion": confusion, "kinds": kinds, "goals": goals, "xg_scored": xg_scored,
            "outcomes": {"expected": [sum(r["p"][i] / sum(r["p"]) for r in rows) for i in range(3)],
                         "actual": [sum(line[i] for line in confusion) for i in range(3)]}}


def _weighted(items, key, weight_key="n"):
    total = sum(item[weight_key] for item in items)
    return sum(item[key] * item[weight_key] for item in items if item[weight_key]) / total if total else None


def combine_misses(records):
    blocks = [r["misses"] for r in records]
    team_games = sum(b["goals"]["team_games"] for b in blocks)
    return {
        "confusion": [[sum(b["confusion"][i][j] for b in blocks) for j in range(3)] for i in range(3)],
        "outcomes": {k: [sum(b["outcomes"][k][i] for b in blocks) for i in range(3)] for k in ("expected", "actual")},
        "kinds": {k: {"xg": {v: sum(b["kinds"][k]["xg"][v] for b in blocks) for v in XG_VERDICTS}} for k in MISS_KINDS},
        "goals": {"team_games": team_games, **{k: _weighted([b["goals"] for b in blocks], k, "team_games") for k in GOAL_METRICS}},
        "xg_scored": {key: {"n": sum(b["xg_scored"][key]["n"] for b in blocks),
                            **{m: _weighted([b["xg_scored"][key] for b in blocks], m) for m in ("log_loss", "real_log_loss")}}
                      for key in ("model", "elo", "frequency")},
    }


def _to_utc(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    return None


def frequency_baseline(frames, season):
    counts, used = [0, 0, 0], []
    cutoff = datetime(season, 7, 1, tzinfo=timezone.utc)
    for year, frame in sorted(frames.items()):
        if not season - 5 <= year < season:
            continue
        has_avail, has_status = "available_at" in frame, "status" in frame
        rows = frame.to_dict("records") if hasattr(frame, "to_dict") else frame
        added = 0
        for row in rows:
            hg, ag = row.get("homeGoals"), row.get("awayGoals")
            if hg is None or ag is None or (isinstance(hg, float) and math.isnan(hg)) or (isinstance(ag, float) and math.isnan(ag)):
                continue
            if has_status and row.get("status") not in ("FINISHED", "AWARDED"):
                continue
            dt = _to_utc(row.get("utcDate"))
            if dt is None or dt >= cutoff:
                continue
            if has_avail:
                av = _to_utc(row.get("available_at"))
                if av is None or av >= cutoff:
                    continue
            counts[0 if hg > ag else 1 if hg == ag else 2] += 1
            added += 1
        if added:
            used.append(int(year))
    n = sum(counts)
    return {"seasons": used, "requested_seasons": list(range(season - 5, season)), "n": n,
            "p": [c / n for c in counts] if len(used) == 5 and n else None}


def proper_scores(p, result):
    truth = [int(i == result) for i in range(3)]
    return {"log_loss": -math.log(max(p[result], 1e-15)),
            "brier": sum((prob - act) ** 2 for prob, act in zip(p, truth)),
            "rps": sum((sum(p[:i]) - sum(truth[:i])) ** 2 for i in (1, 2)) / 2}


def score_summary(rows, field="p"):
    rows = [r for r in rows if r.get(field) is not None]
    n = len(rows)
    scores = [proper_scores(r[field], r["result"]) for r in rows]
    return {"n": n, **{k: sum(s[k] for s in scores) / n if n else None for k in ("log_loss", "brier", "rps")}}


def calibration(rows):
    bins = [{"lo": i / 10, "hi": (i + 1) / 10, "n": 0, "probability": None, "observed": None} for i in range(10)]
    probs, hits = [0.0] * 10, [0] * 10
    for row in rows:
        for outcome, p in enumerate(row["p"]):
            i = min(9, int(p * 10))
            bins[i]["n"] += 1
            probs[i] += p
            hits[i] += outcome == row["result"]
    for i, cell in enumerate(bins):
        if cell["n"]:
            cell.update(probability=probs[i] / cell["n"], observed=hits[i] / cell["n"])
    return bins


def market_quotes(matches, raw, path):
    try:
        odds = pd.read_csv(path)
    except (OSError, pd.errors.EmptyDataError):
        return {}
    names = {m["id"]: (m["homeTeam"], m["awayTeam"]) for m in raw["matches"]}
    groups = {}
    for m in matches:
        if m.get("published") and m["status"] == "FINISHED" and m["id"] in names:
            groups.setdefault((m["at"], min(_to_utc(m["at"]), _to_utc(m["kickoff"]))), []).append(m)
    observed = pd.to_datetime(odds["observed_at"], errors="coerce", utc=True, format="ISO8601")
    quotes = {}
    for (at, before), group in groups.items():
        window = odds[observed.lt(before) & observed.ge(_to_utc(at) - timedelta(hours=24))]
        fixtures = pd.DataFrame([(*names[m["id"]], m["kickoff"]) for m in group], columns=["homeTeam", "awayTeam", "utcDate"])
        found = match_odds(fixtures, window, at)
        quotes.update({m["id"]: found[names[m["id"]]] for m in group if names[m["id"]] in found})
    return quotes


def record(rows):
    weeks = sorted({r["week"] for r in rows})
    series = [{"week": w, "model": score_summary(c := [r for r in rows if r["week"] <= w]),
               **{k: score_summary(c, k) for k in ("frequency", "elo")}} for w in weeks]
    n = len(rows)
    priced = [r for r in rows if r.get("market") is not None]
    return {
        "n": n, "n_published": sum(r["published"] for r in rows), "model": score_summary(rows),
        "baselines": {k: {**score_summary(rows, k), "model": score_summary([r for r in rows if r.get(k) is not None])}
                      for k in ("frequency", "elo")},
        "called": sum(max(range(3), key=lambda i: r["p"][i]) == r["result"] for r in rows),
        "exact": sum(r.get("call") == r["score"] for r in rows),
        "avg_chance_given": sum(r["p"][r["result"]] for r in rows) / n if n else None,
        "calibration": calibration(rows), "weekly": series, "misses": miss_summary(rows),
        "market": {**score_summary(priced, "market"), "model": score_summary(priced)} if priced else None,
    }


def scorecard_entry(rows):
    return {**record(rows), "published": record([r for r in rows if r["published"]]),
            "reconstructed": record([r for r in rows if not r["published"]])}


def combine_scores(scores):
    n = sum(s["n"] for s in scores)
    return {"n": n, **{k: _weighted(scores, k) for k in ("log_loss", "brier", "rps")}}


def combine_baselines(items):
    return {**combine_scores(items), "model": combine_scores([b["model"] for b in items])}


def combine_records(records):
    total = {k: sum(r[k] for r in records) for k in ("n", "n_published", "called", "exact")}
    total["model"] = combine_scores([r["model"] for r in records])
    total["baselines"] = {k: combine_baselines([r["baselines"][k] for r in records]) for k in ("frequency", "elo")}
    total["avg_chance_given"] = _weighted(records, "avg_chance_given")
    total["calibration"] = [
        {"lo": i / 10, "hi": (i + 1) / 10, "n": sum(c["n"] for c in cells),
         **{k: _weighted(cells, k) for k in ("probability", "observed")}}
        for i in range(10) for cells in ([r["calibration"][i] for r in records],)
    ]
    total["weekly"] = []
    for week in sorted({pt["week"] for r in records for pt in r["weekly"]}):
        latest = [next((pt for pt in reversed(r["weekly"]) if pt["week"] <= week), None) for r in records]
        total["weekly"].append({"week": week, **{k: combine_scores([pt[k] for pt in latest if pt]) for k in ("model", "frequency", "elo")}})
    priced = [r["market"] for r in records if r.get("market")]
    total["market"] = combine_baselines(priced) if priced else None
    total["misses"] = combine_misses(records)
    return total


def combine_entries(entries):
    return {**combine_records(entries), **{k: combine_records([e[k] for e in entries]) for k in ("published", "reconstructed")}}


def scoring_rows(matches, raw, frequency, market=None):
    forecasts = {m["id"]: m for m in raw["matches"]}
    rows = []
    for match in matches:
        if match["status"] != "FINISHED" or "score" not in match:
            continue
        fc = scoring_forecast(match, forecasts.get(match["id"], {}))
        if fc["p"] is None:
            continue
        home, away = match["score"]
        day = datetime.fromisoformat(match["kickoff"].replace("Z", "+00:00")).date()
        rows.append({**fc, "frequency": (frequency or {}).get("p"), "market": (market or {}).get(match["id"]), "xg": match.get("xg"),
                     "score": match["score"], "result": 0 if home > away else 1 if home == away else 2,
                     "published": match.get("published", False), "week": (day - timedelta(days=day.weekday())).isoformat()})
    return rows
