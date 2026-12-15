from __future__ import annotations

import argparse
import csv
import json
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from .espn import Client
from .ingest import merge_observations, normalize_scoreboard


def _name(value):
    normalized = unicodedata.normalize("NFKD", value or "").casefold()
    return "".join(c for c in normalized if c.isalpha())


def _reference(path):
    tournaments = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["tourney_level"] not in {"A", "P", "PM", "M", "I", "G", "W", "F", "O"}:
                continue
            surface = row["surface"].lower()
            if surface not in {"grass", "hard", "clay", "carpet"}:
                continue
            start = datetime.strptime(row["tourney_date"], "%Y%m%d").date()
            key = (row["tourney_id"], start, surface, row["tourney_level"])
            pairs, ranks, formats = tournaments.setdefault(key, (set(), defaultdict(set), defaultdict(set)))
            names = []
            for field in ("winner", "loser"):
                name = _name(row[field + "_name"])
                rank = row[field + "_rank"]
                if rank.isdigit() and int(rank) > 0:
                    ranks[name].add(int(rank))
                names.append(name)
            if all(names):
                pair = tuple(sorted(names))
                pairs.add(pair)
                if row.get("best_of") in {"3", "5"}:
                    formats[pair].add(int(row["best_of"]))
    return tournaments


def annotate(dataset, reference_file):
    # Only static event descriptors and pre-event ranks. Score, winner, round
    # and odds never enter matching; IDs and played results remain ESPN's.
    reference = _reference(reference_file)
    names = {p["id"]: _name(p["name"]) for p in dataset["players"]}
    fixtures = defaultdict(list)
    for match in dataset["matches"]:
        fixtures[match["event_id"]].append(match)
    for event in dataset["events"]:
        rows = fixtures[event["id"]]
        pairs = {tuple(sorted(names.get(p, "") for p in row["player_ids"]))
                 for row in rows if not row["qualifying"]}
        start = date.fromisoformat(event["start"]) if event["start"] else None
        candidates = [key for key, (other, _, _) in reference.items()
                      if start and abs((key[1] - start).days) <= 14
                      and len(pairs & other) >= max(3, len(pairs) / 2, len(other) / 2)]
        if len(candidates) != 1:
            dataset["issues"].append({"id": event["id"], "kind": "no_unique_reference_event"})
            continue
        key = candidates[0]
        _, _, surface, level = key
        # The mirror is season-specific; tournaments.csv holds the current format.
        if event["surface"] and event["surface"] != surface:
            dataset["issues"].append({"id": event["id"], "kind": "metadata_surface_differs"})
        main_draw, ranks, formats = reference[key]
        best_of = 5 if event["tour"] == "atp" and level == "G" else 3
        event.update(surface=surface, level=level, best_of=best_of, reference_event=key[0])
        for row in rows:
            row.update(surface=surface, level=level, best_of=row["best_of"] if row["qualifying"] else best_of)
            if not row["qualifying"]:
                pair = tuple(sorted(names.get(p, "") for p in row["player_ids"]))
                # ESPN occasionally omits the round on qualifying rows. Never
                # accidentally score these as best-of-five men's Slam matches.
                if (not row.get("round") and pair not in main_draw) or (
                    event["tour"] == "atp" and event["espn_id"] == "865"
                ):  # Next Gen Finals uses short sets.
                    row["best_of"] = None
                    dataset["issues"].append({"id": row["id"], "kind": "unverified_or_short_format"})
                    continue
                if len(formats[pair]) == 1:
                    row["best_of"] = next(iter(formats[pair]))
                values = [ranks.get(names.get(p)) for p in row["player_ids"]]
                if all(v and len(v) == 1 for v in values):
                    row["ranks"] = [next(iter(v)) for v in values]


# The pinned mirror's last results; later events take tournaments.csv's format.
MIRROR_END = date(2026, 5, 25)


def prepare(cache, mirror, through):
    client = Client(cache, offline=True)
    parts = []
    for tour, start in (("atp", 2010), ("wta", 2012)):
        for year in range(start, through + 1):
            rows = normalize_scoreboard(tour, client.scoreboard(tour, str(year)))
            part = merge_observations([rows])
            part["events"] = [e for e in part["events"] if e["season"] == year]
            ids = {e["id"] for e in part["events"]}
            part["matches"] = [m for m in part["matches"] if m["event_id"] in ids]
            annotate(part, mirror / f"{tour}_matches_{year}.csv")
            parts.append(part)
    data = merge_observations(parts)
    for event in data["events"]:
        if (not event.get("reference_event") and event["start"]
                and date.fromisoformat(event["start"]) > MIRROR_END and event["surface"] and event["best_of"]):
            event["format_source"] = "tournaments.csv"
    linked = {e["id"] for e in data["events"] if e.get("reference_event") or e.get("format_source")}
    data["coverage"] = {
        "matched": len(linked), "total": len(data["events"]),
        "unmatched": [e["id"] for e in data["events"] if e["id"] not in linked],
        "issues": dict(Counter(i["kind"] for i in data["issues"])),
    }
    # Mirror-linked events, plus complete tournaments.csv rows after the mirror ends.
    # Older unlinked events are dropped: their current surface may be wrong for that season.
    data["events"] = [e for e in data["events"] if e["id"] in linked]
    data["matches"] = [m for m in data["matches"] if m["event_id"] in linked]
    return data


def main():
    parser = argparse.ArgumentParser(description="Offline ESPN/Sackmann event crosswalk for evaluation")
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--mirror", type=Path, required=True)
    parser.add_argument("--through", type=int, choices=range(2019, 2027), default=2025,
                        help="2025 for evaluation; 2026 for the rating history behind live forecasts")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = prepare(args.cache, args.mirror, args.through)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    print(json.dumps(data["coverage"]))


if __name__ == "__main__":
    main()
