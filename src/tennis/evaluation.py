from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import groupby
from pathlib import Path
from statistics import fmean

from .ratings import FORMATS, PLAYED, Calibration, Parameters, Ratings, digest, logistic, utc


def eligible(matches, through=2025):
    dated, skipped, seen = [], Counter(), set()
    for row in matches:
        if row["status"] not in PLAYED:
            skipped[row["status"]] += 1
            continue
        if not row.get("scheduled_at"):
            skipped["missing_time"] += 1
            continue
        scheduled = utc(row["scheduled_at"])
        if scheduled.year > through:
            skipped["outside_window"] += 1
            continue
        ids = row["player_ids"]
        if len(ids) != 2 or not all(ids) or ids[0] == ids[1] or row["winner_id"] not in ids:
            skipped["invalid_result"] += 1
            continue
        if not row.get("surface") or not row.get("best_of"):
            skipped["missing_format"] += 1
            continue
        if row["id"] in seen:
            raise ValueError(f"Repeated match: {row['id']}")
        seen.add(row["id"])
        dated.append((scheduled, row))
    dated.sort(key=lambda item: (item[0], item[1]["id"]))
    return dated, dict(skipped)


def _rank_logit(row):
    ranks = row.get("ranks")
    if ranks and len(ranks) == 2 and all(r and r > 0 for r in ranks):
        return math.log(ranks[1] / ranks[0])
    return None


def walk_forward(dated, *, model=None, parameters=None):
    ratings = Ratings(model, parameters=parameters)
    for day, batch in groupby(dated, key=lambda item: item[0].date()):
        rows = list(batch)
        # All forecasts at 00:00 UTC. Do not update between matches on the same day.
        for _, row in rows:
            a, b = row["player_ids"]
            overall, surface, blend, logit, n = ratings.features(
                a, b, row["surface"], row["best_of"], qualifying=row.get("qualifying", False)
            )
            p = logistic(logit)
            rank = _rank_logit(row)
            coefficient = model.ranking_slopes.get(row["tour"]) if model else None
            yield {
                **row, "origin": f"{day}T00:00:00Z", "model": ratings.model_id,
                "p": [p, 1 - p], "overall": logistic(overall), "surface_only": logistic(surface),
                "blend_logit": blend, "ranking": logistic(rank * coefficient)
                if rank is not None and coefficient is not None else None,
                "cohort": "established" if n >= 20 else "newcomer",
                "y": int(row["winner_id"] == a),
            }
        for scheduled, row in rows:
            ratings._update(row, scheduled)


def _slope(pairs):
    # No intercept: swapping the players must complement the probability.
    if not pairs or not any(x != 0 for x, _ in pairs):
        raise ValueError("No informative matches for calibration")
    slope = 1.0
    for _ in range(40):
        gradient = hessian = 0.0
        for x, y in pairs:
            p = logistic(x * slope)
            gradient += (p - y) * x
            hessian += p * (1 - p) * x * x
        if hessian <= 0:
            break
        step = gradient / hessian
        slope -= step
        if slope <= 0 or not math.isfinite(slope):
            break
        if abs(step) < 1e-10:
            return round(slope, 10)
    raise ValueError("No finite positive calibration slope")


def fit_calibration(dated, parameters=Parameters()):
    training = [(when, row) for when, row in dated if when.year <= 2019]
    samples, ranks = defaultdict(list), defaultdict(list)
    for m in walk_forward(training, parameters=parameters):
        if m["origin"][:4] < "2012" or m["status"] != "completed" or m.get("level") == "challenger":
            continue
        samples[m["tour"] + str(m["best_of"])].append((m["blend_logit"], m["y"]))
        if (x := _rank_logit(m)) is not None:
            ranks[m["tour"]].append((x, m["y"]))
    keys = ("id", "tour", "scheduled_at", "player_ids", "winner_id", "surface",
            "best_of", "qualifying", "status", "level", "ranks")
    return Calibration(
        parameters, {k: _slope(samples[k]) for k in FORMATS},
        {k: len(samples[k]) for k in FORMATS},
        digest([[row.get(key) for key in keys] for _, row in training]),
        {tour: _slope(pairs) for tour, pairs in ranks.items()},
    )


def _loss(p, y):
    if not 0 <= p <= 1:
        raise ValueError("Invalid probability")
    return -math.log(max(1e-15, p if y else 1 - p))


def _bins(rows):
    bins = [[] for _ in range(10)]
    for p, outcome in rows:
        bins[min(9, int(p * 10))].append((p, outcome))
    return [{"n": len(bucket), "mean": fmean(p for p, y in bucket) if bucket else None,
             "observed": fmean(y for p, y in bucket) if bucket else None}
            for bucket in bins]


def metrics(rows):
    if not rows:
        return {"n": 0}
    pairs = [(m["p"][0], m["y"]) for m in rows]
    return {
        "n": len(pairs), "log_loss": fmean(_loss(p, y) for p, y in pairs),
        "brier": fmean((p - y) ** 2 for p, y in pairs),
        "accuracy": fmean(0.5 if p == 0.5 else float((p > 0.5) == y) for p, y in pairs),
        "calibration": _bins(pairs),
    }


def compare(rows, baseline):
    paired = [(m, baseline(m)) for m in rows]
    pairs = [(m, p) for m, p in paired if p is not None]
    if not pairs:
        return {"n": 0}
    groups, deltas = defaultdict(list), []
    for row, p in pairs:
        delta = _loss(row["p"][0], row["y"]) - _loss(p, row["y"])
        groups[utc(row["origin"]).isocalendar()[:2]].append(delta)
        deltas.append(delta)
    count, n = len(groups), len(pairs)
    mean = fmean(deltas)
    residuals = [(sum(group) - len(group) * mean) ** 2 for group in groups.values()]
    se = math.sqrt(count / (count - 1) * sum(residuals)) / n if count > 1 else None
    return {"n": n, "weeks": count, "model_log_loss": fmean(_loss(m["p"][0], m["y"]) for m, _ in pairs),
            "baseline_log_loss": fmean(_loss(p, m["y"]) for m, p in pairs),
            "delta": mean, "weekly_cluster_se": se}


def report(predictions, market):
    completed = [m for m in predictions if m["status"] == "completed"]
    sections = {}
    for key in ("tour", "surface", "best_of", "level", "round", "cohort", "qualifying"):
        by_value = defaultdict(list)
        for m in completed:
            by_value[str(m.get(key) if m.get(key) is not None else "unknown")].append(m)
        sections[key] = {value: metrics(group) for value, group in by_value.items()}
    return {
        "completed": metrics(completed),
        "retired": metrics([m for m in predictions if m["status"] == "retired"]),
        "splits": sections,
        "baselines": {
            "coin": compare(completed, lambda m: 0.5),
            "overall": compare(completed, lambda m: m["overall"]),
            "surface": compare(completed, lambda m: m["surface_only"]),
            "raw_blend": compare(completed, lambda m: logistic(m["blend_logit"])),
            "ranking": compare(completed, lambda m: m["ranking"]),
            "market": compare(completed, lambda m: market.get(m["id"])),
        },
    }


def sensitivity(dated):
    base = Parameters()
    variants = {"default": base, "k200": replace(base, k=200), "k300": replace(base, k=300),
                "without_retired": replace(base, update_retirements=False),
                "lower_qualifiers": replace(base, qualifying_start=1400)}
    if any(m.get("level") == "challenger" for _, m in dated):
        variants["with_challengers"] = replace(base, use_challengers=True)
    output = {}
    for name, parameters in variants.items():
        model = fit_calibration(dated, parameters)
        rows = [m for m in walk_forward(dated, model=model)
                if "2012" <= m["origin"][:4] <= "2025" and m["status"] == "completed"
                and m.get("level") != "challenger" and not m.get("qualifying")]
        output[name] = {period: metrics([m for m in rows if first <= m["origin"][:4] <= last])
                        for period, first, last in [("tune", "2012", "2019"), ("test", "2020", "2025")]}
    return output


def main():
    parser = argparse.ArgumentParser(description="Explicit tennis calibration or frozen walk-forward replay")
    parser.add_argument("input", type=Path, help="Normalized ESPN JSON")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fit", type=Path, help="Create a new calibration artifact; never overwrite")
    mode.add_argument("--calibration", type=Path, help="Previously frozen artifact")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--market", type=Path, help="Optional market-p1.json; report only")
    parser.add_argument("--sensitivity", action="store_true")
    parser.add_argument("--holdout-2026", action="store_true")
    args = parser.parse_args()
    if args.holdout_2026 and (args.fit or args.sensitivity):
        parser.error("Use a frozen calibration for the 2026 holdout; no model selection")
    data = json.loads(args.input.read_text())
    dated, skipped = eligible(data["matches"], 2026 if args.holdout_2026 else 2025)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.fit:
        model = fit_calibration(dated)
        model.save(args.fit)
    else:
        model = Calibration.load(args.calibration)
    first = "2026" if args.holdout_2026 else "2020"
    predictions = [m for m in walk_forward(dated, model=model) if m["origin"][:4] >= first]
    market = json.loads(args.market.read_text()) if args.market else {}
    summary = {
        "model": model.model_id, "evaluation_years": [int(first), 2026 if args.holdout_2026 else 2025],
        "availability": "All scheduled results available at end of UTC match day (approximation)",
        "skipped": skipped, "coverage": data.get("coverage"),
        **report(predictions, market),
    }
    if args.sensitivity:
        summary["sensitivity"] = sensitivity(dated)
    replay = {"schema_version": 1, "predictions": predictions, "players": data.get("players", []),
              "events": data.get("events", [])}
    (args.out / "report.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    (args.out / "replay.json").write_text(json.dumps(replay, allow_nan=False) + "\n")
    print(json.dumps({"model": model.model_id, "completed": summary["completed"]}))


if __name__ == "__main__":
    main()
