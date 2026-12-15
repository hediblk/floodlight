"""Regression witness for an independently fetched 2026 Australian Open dataset."""
import argparse
import json
from collections import Counter
from pathlib import Path


def verify(data):
    if data.get("schema_version") != 1 or data["issues"]:
        raise ValueError("Expected normalized v1 Australian Open data with no ingestion issues")
    for tour, statuses, champion in (
        ("atp", {"completed": 229, "retired": 9, "walkover": 1}, "Carlos Alcaraz"),
        ("wta", {"completed": 232, "retired": 6, "walkover": 1}, "Elena Rybakina"),
    ):
        event_id = f"{tour}:154-2026"
        ms = [m for m in data["matches"] if m["event_id"] == event_id]
        draw = data["draws"][event_id]
        players = {p["id"]: p["name"] for p in data["players"]}
        final = [m for m in ms if m["round"] == "F"]
        checks = {
            "main matches": sum(not m["qualifying"] for m in ms) == 127,
            "qualifying matches": sum(m["qualifying"] for m in ms) == 112,
            "statuses": Counter(m["status"] for m in ms) == statuses,
            "draw": draw["available"] and len(draw["rows"]) == 127,
            "R2 pairings": draw["progression_checks"].get("R2") == 32,
            "all downstream pairings": sum(draw["progression_checks"].values()) == 63,
            "no mismatch": not draw["progression_mismatches"],
            "champion": len(final) == 1 and players[final[0]["winner_id"]] == champion,
            "no invented observation times": all(m["final_seen_at"] is None for m in ms),
        }
        if failed := [name for name, ok in checks.items() if not ok]:
            raise ValueError(f"{tour}: failed check(s): {', '.join(failed)}")
        print(f"{tour}: 239 matches, 127 draw slots, all 63 round transitions verified ({champion})")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", type=Path)
    args = p.parse_args()
    verify(json.loads(args.dataset.read_text(encoding="utf-8")))
