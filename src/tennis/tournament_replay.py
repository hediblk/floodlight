from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import timedelta
from math import fsum
from pathlib import Path
from statistics import fmean

from .draw import forecast_draw
from .espn import Client
from .evaluation import _bins, _loss, eligible
from .ingest import MATCH_ROUNDS, TERMINAL, attach_draws
from .ratings import Calibration, Ratings, logistic, utc


def _bracket(draw, matches):
    if not draw.get("available"):
        raise ValueError(draw.get("reason") or "draw unavailable")
    by_round = defaultdict(dict)
    for spot in draw["rows"]:
        rd = spot["round"]
        if rd not in MATCH_ROUNDS or spot["slot"] in by_round[rd]:
            raise ValueError("not a knockout draw or duplicate slot")
        by_round[rd][spot["slot"]] = spot
    rounds = [r for r in MATCH_ROUNDS if r in by_round]
    if not rounds or rounds[-1] != "F":
        raise ValueError("missing final")
    slots, seeds, results = [], {}, {}
    for r, rd in enumerate(rounds, 1):
        width = 2 ** (len(rounds) - r)
        if set(by_round[rd]) != set(range(width)):
            raise ValueError("incomplete draw or byes without first-round roster")
        for i in range(width):
            spot = by_round[rd][i]
            match = matches.get(spot["match_id"])
            if (not match or match["status"] not in TERMINAL or match.get("slot") != i
                    or match["round"] != rd or match["winner_id"] not in match["player_ids"]):
                raise ValueError("missing or conflicting result")
            if r == 1:
                for p in spot["players"]:
                    if not p["id"] or p["id"] in seeds:
                        raise ValueError("incomplete or overlapping first-round entries")
                    slots.append(p["id"])
                    seeds[p["id"]] = p["seed"]
                participants = set(slots[-2:])
            else:
                participants = {results[(r - 1, 2 * i + j)][1] for j in range(2)}
            if participants != set(match["player_ids"]):
                raise ValueError("inconsistent draw progression")
            day = utc(match["scheduled_at"]).date() if match["scheduled_at"] else None
            if not day and (r == 1 or match["status"] != "walkover"):
                raise ValueError("missing scheduled date")
            results[(r, i)] = day, match["winner_id"]
    return slots, seeds, results


def _score(reach, results):
    rounds = len(next(iter(reach.values())))
    champion = results[(rounds, 0)][1]
    actual = {(player, r) for (r, _), (_, player) in results.items()}
    return {
        "winner_log_loss": _loss(reach[champion][-1], 1),
        "reach_brier_sum": fsum((p - ((player, r) in actual)) ** 2
                                for player, row in reach.items() for r, p in enumerate(row, 1)),
        "titles": [(row[-1], int(player == champion)) for player, row in reach.items()],
    }


def _summary(records):
    return {
        method: {
            "n": len(rows),
            "winner_log_loss": fmean(row["winner_log_loss"] for row in rows),
            "reach_brier_sum": fmean(row["reach_brier_sum"] for row in rows),
            "title_calibration": _bins(pair for row in rows for pair in row["titles"]),
        }
        for method, rows in records.items() if rows
    }


def replay(data, model, *, holdout=False):
    first, last = (2026, 2026) if holdout else (2023, 2025)
    dated, _ = eligible(data["matches"], through=last)
    matches = {m["id"]: m for m in data["matches"]}
    agenda = defaultdict(list)
    omitted, daily_exclusions = {}, {}
    opening, daily = defaultdict(list), defaultdict(list)
    for event in data["events"]:
        if not first <= event["season"] <= last:
            continue
        eid = event["id"]
        try:
            bracket = _bracket(data["draws"].get(eid, {}), matches)
        except ValueError as exc:
            omitted[eid] = str(exc)
            continue
        results = bracket[2]
        start = min(day for (r, i), (day, _) in results.items() if r == 1)
        end = max(day for day, _ in results.values() if day)
        # An undated walkover identifies who advanced, not when we knew it.
        if any(day is None for day, _ in results.values()):
            daily_exclusions[eid] = "undated walkover"
            end = start
        for offset in range((end - start).days + 1):
            agenda[start + timedelta(days=offset)].append((event, bracket, offset == 0))

    ratings = Ratings(model)
    cursor = 0
    for day, events in sorted(agenda.items()):
        while cursor < len(dated) and dated[cursor][0].date() < day:
            when, match = dated[cursor]
            ratings._update(match, when)
            cursor += 1
        for event, (slots, seeds, results), initial in events:
            known = {key: player for key, (when, player) in results.items() if when and when < day}
            surface, best_of = event["surface"], event["best_of"]

            def seed(a, b):
                rank_a, rank_b = seeds[a] or 999, seeds[b] or 999
                return 0.5 if rank_a == rank_b else 0.6 if rank_a < rank_b else 0.4

            methods = {
                "model": lambda a, b: ratings.probability(a, b, surface, best_of),
                "overall": lambda a, b: logistic(ratings.features(a, b, surface, best_of)[0]),
                "seed_only": seed,
            }
            for name, chance in methods.items():
                reach = forecast_draw(slots, chance, winners=known)
                (opening if initial else daily)[name].append(_score(reach, results))
    return {
        "model": ratings.model_id, "seasons": [first, last],
        "origins": "00:00 UTC before main play (as-played roster), then daily through final",
        "availability": "Results known at end of scheduled UTC day (approximation)",
        "opening": _summary(opening), "subsequent_days": _summary(daily),
        "omitted": omitted, "daily_exclusions": daily_exclusions,
    }


def main():
    parser = argparse.ArgumentParser(description="Offline tournament replay of cached ESPN brackets")
    parser.add_argument("input", type=Path, help="Historical data from tennis.history")
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--holdout-2026", action="store_true")
    parser.add_argument("--all-events", action="store_true", help="Include non-majors and report absent caches")
    args = parser.parse_args()
    data = json.loads(args.input.read_text())
    years = (2026,) if args.holdout_2026 else (2023, 2024, 2025)
    data["events"] = [e for e in data["events"] if e["season"] in years
                      and (args.all_events or e["level"] in {"G", "grand_slam"})]
    attach_draws(data, Client(args.cache, offline=True))
    result = replay(data, Calibration.load(args.calibration), holdout=args.holdout_2026)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
