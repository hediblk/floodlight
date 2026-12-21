import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import requests

from build_schedule import fetch_json
from fetch_events import UEFA_MATCHES, team_name, write_json
from validate_site_data import validate_payload

UEFA_STANDINGS = "https://standings.uefa.com/v1/standings"
COMPETITION_IDS = {"europa-league": "14", "conference-league": "2019"}


def standings(slug, season, clubs):
    params = {"competitionId": COMPETITION_IDS[slug], "seasonYear": str(int(season[:4]) + 1)}
    table, = fetch_json(UEFA_STANDINGS, params)
    group = table["group"]
    if (table["status"] != "OFFICIAL" or group["phase"] != "TOURNAMENT"
            or any(group[k] != v for k, v in params.items())):
        raise ValueError("expected official league-phase standings for the requested competition and season")

    teams = []
    for row in sorted(table["items"], key=lambda r: r["rank"]):
        team = row["team"]
        name = team["internationalName"]
        key = team_name(name)
        ids = [c["id"] for c in clubs if key in (team_name(c["name"]), team_name(c["full"]))]
        teams.append({
            "uefa_id": int(team["id"]), "club_id": ids[0] if len(ids) == 1 else None,
            "name": name, "country": team["countryCode"], "rank": row["rank"],
            "played": row["played"], "points": row["totalPoints"], "won": row["won"],
            "drawn": row["drawn"], "lost": row["lost"], "gf": row["goalsFor"], "ga": row["goalsAgainst"],
        })

    matches = []
    fixtures = fetch_json(UEFA_MATCHES, {**params, "roundId": group["roundId"], "offset": 0, "limit": 200})
    for game in fixtures:
        if game["round"]["id"] != group["roundId"] or game["status"] not in ("FINISHED", "UPCOMING"):
            raise ValueError(f"unexpected round or status for UEFA match {game['id']}")
        match = {"md": int(game["matchday"]["sequenceNumber"]), "kickoff": game["kickOffTime"]["dateTime"],
                 "home": int(game["homeTeam"]["id"]), "away": int(game["awayTeam"]["id"])}
        if game["status"] == "FINISHED":
            score = game["score"]["total"]
            match["score"] = [score["home"], score["away"]]
        matches.append(match)

    payload = {"slug": slug, "season": season, "generated_at": datetime.now(timezone.utc).isoformat(),
               "teams": teams, "matches": sorted(matches, key=lambda m: m["kickoff"])}
    validate_payload(payload, "standings")
    return payload


def main():
    parser = argparse.ArgumentParser(description="Refresh UEFA league-phase standings and fixtures.")
    parser.add_argument("--data", type=Path, default=Path("site/data"))
    data = parser.parse_args().data
    clubs = json.loads((data / "clubs.json").read_text())
    failed = False
    for slug in COMPETITION_IDS:
        dest = data / "standings" / f"{slug}.json"
        try:
            table = standings(slug, clubs["season"], clubs["clubs"])
            if dest.exists():
                prior = json.loads(dest.read_text())
                if prior["season"] == table["season"]:
                    completed = {(m["home"], m["away"]) for m in prior["matches"] if "score" in m}
                    if completed - {(m["home"], m["away"]) for m in table["matches"] if "score" in m}:
                        raise ValueError("missing previously completed matches")
            write_json(dest, table)
            print(f"{slug}: {len(table['teams'])} clubs, {len(table['matches'])} fixtures")
        except (requests.RequestException, OSError, ValueError, KeyError, TypeError) as exc:
            failed = True
            print(f"WARNING: {slug}: {exc}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
