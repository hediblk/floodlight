import argparse
from collections import Counter
import json
from pathlib import Path

from build_tennis_data import draw_forecast, match_row
from tennis.ingest import TERMINAL, tournament_metadata
from tennis.ratings import Ratings
from validate_tennis_data import load, require


def inspect_event(data, event_id, metadata):
    event = next((e for e in data["events"] if e["id"] == event_id), None)
    if not event:
        return {"event": event_id, "state": "absent"}
    tour, series = event["tour"], event["espn_id"]
    require(event_id == f'{tour}:{series}-{event["season"]}', "event identity mismatch")
    config = metadata.get((tour, series))
    matches = [m for m in data["matches"] if m["event_id"] == event_id]
    known = [m for m in matches if all(m["player_ids"])]
    require(all(len(m["player_ids"]) == len(set(m["player_ids"])) == 2 and m["tour"] == tour
                and all(p.startswith(tour + ":") for p in m["player_ids"]) for m in known),
            f"invalid singles pair in {event_id}")
    qual = [m for m in known if m["qualifying"]]
    bracket = data["draws"].get(event_id, {})
    first = [r for r in bracket.get("rows", []) if r["round"] == "R1"]
    ids = {event_id} | {m["id"] for m in matches}
    report = {
        "event": event_id, "name": event["name"],
        "calendar": [event["start"], event["end"]],
        "configured_entrants": config and config["draw_size"],
        "scoreboard_rows": len(matches), "named_pairs": len(known),
        "qualifying_pairs": len(qual),
        "first_qualifying_utc": min((m["scheduled_at"] for m in qual if m["scheduled_at"]), default=None),
        "bracket_parsed": bool(bracket.get("available")),
        "r1_rows": len(first),
        "r1_unknown_seats": sum(not p["id"] for r in first for p in r["players"]),
        "issues": Counter(i["kind"] for i in data["issues"] if i["id"] in ids),
    }
    if not config or not all(config[k] and config[k] == event.get(k)
                             for k in ("surface", "best_of", "tz", "draw_size")):
        return {**report, "state": "check_metadata"}
    if config["level"] == "finals":
        return {**report, "state": "not_knockout"}
    if not known:
        return {**report, "state": "no_pairs"}
    if not report["bracket_parsed"]:
        return {**report, "state": "no_bracket", "reason": bracket.get("reason") or "missing draw"}
    # Exercise the exporter's own bye, feeder and qualifier checks. Neutral ratings
    # only probe the structure; never report these as real player probabilities.
    if any(m["status"] in TERMINAL and (not all(m["player_ids"]) or m["winner_id"] not in m["player_ids"])
           for m in matches):
        return {**report, "state": "incomplete_result"}
    try:
        draw, reach = draw_forecast({**event, "matches": [match_row(m) for m in known]}, bracket, Ratings())
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        return {**report, "state": "incomplete_draw", "reason": str(exc)}
    if not reach:
        return {**report, "state": "incomplete_draw"}
    entrants = {p for row in draw for p in row["players"] if p}
    if len(entrants) + report["r1_unknown_seats"] != config["draw_size"]:
        return {**report, "state": "incomplete_draw"}
    winners = {m["winner_id"] for m in qual if m["round"] == "Q3" and m["winner_id"]}
    return {
        **report, "state": "provisional" if report["r1_unknown_seats"] else "resolved",
        "named_entrants": len(entrants), "qualifying_winners_placed": len(winners & entrants),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check draw structure in one raw ESPN singles capture, without writes.")
    parser.add_argument("capture", type=Path)
    parser.add_argument("--event", action="append", required=True, help="e.g. wta:925-2027; repeat for other draws")
    args = parser.parse_args()
    try:
        data = load(args.capture)
        require(data["schema_version"] == 1 and data["source"] == "espn" and not data.get("observed_at"),
                "use the raw tennis.ingest output, not a cumulative observation ledger")
        metadata = tournament_metadata()
        reports = [inspect_event(data, eid, metadata) for eid in args.event]
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(reports, ensure_ascii=False, indent=2))
    raise SystemExit(0 if all(r["state"] == "resolved" for r in reports) else 1)
