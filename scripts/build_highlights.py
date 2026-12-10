import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from validate_site_data import validate_payload


ROOT = Path(__file__).resolve().parents[1]
COMPETITIONS = ["premier-league", "la-liga", "bundesliga", "serie-a", "ligue-1", "champions-league"]
LATE = 85  # goals from this displayed minute on count as late
SCORERS, RUNNERS = 10, 5


def points(home, away):
    return (3, 0) if home > away else (1, 1) if home == away else (0, 3)


def goals(events, before=None):
    # Own goals carry the scorer's side but count for the other team.
    score = {"h": 0, "a": 0}
    for event in events:
        if before is not None and event["minute"] >= before:
            continue
        if event["type"] in ("goal", "penalty_goal"):
            score[event["side"]] += 1
        elif event["type"] == "own_goal":
            score["a" if event["side"] == "h" else "h"] += 1
    return [score["h"], score["a"]]


def build(data):
    scorers = defaultdict(lambda: {"league": 0, "ucl": 0, "pens": 0})
    late_points, late_games, runs = defaultdict(int), [], defaultdict(list)
    season = json.loads((data / "champions-league.json").read_text())["season"]
    for slug in COMPETITIONS:
        table = json.loads((data / f"{slug}.json").read_text())
        year = table["season"].split("/")[0]
        for match in json.loads((data / f"matches/{slug}.json").read_text())["matches"]:
            path = data / f"match/{year}/{slug}/{match['id']}.json"
            if "score" not in match or not path.exists():
                continue
            detail = json.loads(path.read_text())
            events = detail.get("events")
            # Only timelines that add up to the final score say what the late goals changed.
            if events and goals(events) == match["score"]:
                ids = {"h": match["home_id"], "a": match["away_id"]}
                for event in events:
                    if event["type"] in ("goal", "penalty_goal") and event["players"]:
                        row = scorers[(event["players"][0], ids[event["side"]])]
                        row["ucl" if slug == "champions-league" else "league"] += 1
                        row["pens"] += event["type"] == "penalty_goal"
                before = goals(events, LATE)
                if points(*before) != points(*match["score"]):
                    for side, change in zip("ha", (a - b for a, b in zip(points(*match["score"]), points(*before)))):
                        late_points[ids[side]] += change
                    last = [event for event in events if event["minute"] >= LATE and event["type"] in ("goal", "penalty_goal", "own_goal")][-1]
                    late_games.append({"competition": slug, "id": match["id"], "kickoff": match["kickoff"],
                                       "clock": last["clock"], "player": last["players"][0] if last["players"] else None,
                                       "own_goal": last["type"] == "own_goal", "at_85": before, "score": match["score"]})
            if slug == "champions-league" and match.get("stage") == "LEAGUE_STAGE" and detail.get("physical"):
                for side, club in (("h", match["home_id"]), ("a", match["away_id"])):
                    for player in detail["physical"][side]["players"]:
                        runs[match["md"]].append({"player": player["player"], "club_id": club, "fixture": match["id"],
                                                  "minutes": player["minutes"], "distance": round(player["distance"], 2),
                                                  "top_speed": round(player["top_speed"], 2)})
    names = {}
    for slug in COMPETITIONS:
        for match in json.loads((data / f"matches/{slug}.json").read_text())["matches"]:
            names[match["home_id"]], names[match["away_id"]] = match["home"], match["away"]
    top = sorted(scorers.items(), key=lambda kv: (-(kv[1]["league"] + kv[1]["ucl"]), kv[1]["pens"], kv[0][0]))[:SCORERS]
    runners = None
    if runs:
        md = max(runs)
        rows = runs[md]
        runners = {"md": md, "speed": sorted(rows, key=lambda r: -r["top_speed"])[:RUNNERS],
                   "distance": sorted([r for r in rows if r["minutes"] >= 90], key=lambda r: -r["distance"])[:3]}
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "season": season,
        "late_from": LATE,
        "scorers": [{"player": player, "club_id": club, "club": names.get(club, ""), **row} for (player, club), row in top],
        "late_points": sorted(({"club_id": club, "club": names.get(club, ""), "points": change}
                               for club, change in late_points.items() if change), key=lambda r: (-r["points"], r["club"])),
        "late_games": sorted(late_games, key=lambda r: r["kickoff"]),
        "runners": runners,
    }


def main():
    parser = argparse.ArgumentParser(description="Summarise this season's match timelines and running data for the home page.")
    parser.add_argument("--data", type=Path, default=ROOT / "site/data")
    args = parser.parse_args()
    highlights = build(args.data)
    validate_payload(highlights, "highlights")
    path = args.data / "highlights.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(highlights, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    temporary.replace(path)
    print(f"Highlights: {len(highlights['scorers'])} scorers, {len(highlights['late_games'])} late swings")


if __name__ == "__main__":
    main()
