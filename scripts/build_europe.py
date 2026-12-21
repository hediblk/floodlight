import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from build_schedule import fetch_json
from fetch_events import UEFA_MATCHES, team_name, write_json
from validate_site_data import validate_payload

UEFA_STANDINGS = "https://standings.uefa.com/v1/standings"
COMPETITION_IDS = {"europa-league": "14", "conference-league": "2019"}


def standings(slug, season, clubs, games=None):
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
    fixtures = ([g for g in games if g["round"]["id"] == group["roundId"]] if games is not None else
                fetch_json(UEFA_MATCHES, {**params, "roundId": group["roundId"], "offset": 0, "limit": 200}))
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


def europa_games(year):
    return fetch_json(UEFA_MATCHES, {"competitionId": "14", "seasonYear": str(year + 1), "offset": 0, "limit": 500})


def europa_seasons(year, games):
    import pandas as pd
    from champions_league.europa import europa_fixtures

    prior = europa_fixtures(europa_games(year - 1), year - 1)
    current = europa_fixtures(games, year)
    if len(prior) != 189 or not prior.status.eq("FINISHED").all() or current.stage.eq("league").sum() != 144:
        raise ValueError("Incomplete Europa League schedule or previous season")
    return pd.concat([prior, current], ignore_index=True)


def europa_predictions(table, games, inputs, n_sim):
    import pandas as pd
    from build_site_data import export_bracket, UCL_STAGES
    from champions_league.europa import forecast_europa, team_key

    year = int(table["season"][:4])
    if inputs is None or inputs.metadata["season"] != year:
        raise ValueError("Current European model inputs unavailable")
    fixtures = europa_seasons(year, games)
    current = fixtures.loc[fixtures.season.eq(year)]
    origin = pd.Timestamp(table["generated_at"])
    result, counts = forecast_europa(table, inputs.history, fixtures, as_of=origin, n_sim=n_sim)
    teams = {team_key(t["name"]): t for t in table["teams"]}
    ids = {key: t["club_id"] for key, t in teams.items()}
    forecasts = []
    for key, row in result.summary.iterrows():
        forecasts.append({
            "uefa_id": teams[key]["uefa_id"], "domestic_games": counts[key],
            "xpts": round(row.expected_points, 2), "r16": round(row.top8_pct, 2),
            "playoff": round(row.playoffs_pct, 2), "out": round(row.eliminated_pct, 2),
            "title": round(row.title_pct, 2), "stages": {s: round(row[s + "_pct"], 2) for s in UCL_STAGES},
        })
    return {
        "as_of": origin.isoformat(), "n_sim": n_sim, "teams": forecasts,
        "knockout_ids": current.loc[current.stage.ne("league") & current.status.eq("FINISHED"), "id"].astype(int).tolist(),
        "bracket": export_bracket(result.bracket, lambda key: teams[key]["name"], ids),
    }


def refresh(data, *, inputs=None, n_sim=10000, load_history=False):
    clubs = json.loads((data / "clubs.json").read_text())
    failed = False
    for slug in COMPETITION_IDS:
        dest = data / "standings" / f"{slug}.json"
        try:
            prior = json.loads(dest.read_text()) if dest.exists() else {}
            if prior.get("season") != clubs["season"]:
                prior = {}
            year = int(clubs["season"][:4])
            predict = slug == "europa-league" and (inputs is not None or load_history or "forecast" in prior)
            games = europa_games(year) if predict else None
            table = standings(slug, clubs["season"], clubs["clubs"], games)
            completed = {(m["home"], m["away"]) for m in prior.get("matches", []) if "score" in m}
            if completed - {(m["home"], m["away"]) for m in table["matches"] if "score" in m}:
                raise ValueError("missing previously completed matches")
            if predict:
                try:
                    if load_history:
                        from champions_league.data import load_inputs
                        inputs = load_inputs(season=year, as_of=table["generated_at"])
                    forecast = europa_predictions(table, games, inputs, n_sim)
                    if set(prior.get("forecast", {}).get("knockout_ids", [])) - set(forecast["knockout_ids"]):
                        raise ValueError("missing previously completed knockout matches")
                    validate_payload({**table, "forecast": forecast}, "standings")
                    table["forecast"] = forecast
                except Exception as exc:
                    failed = True
                    print(f"WARNING: Europa forecast: {exc}")
                    if "forecast" in prior:
                        continue
            write_json(dest, table)
            print(f"{slug}: {len(table['teams'])} clubs, {len(table['matches'])} fixtures")
        except Exception as exc:
            failed = True
            print(f"WARNING: {slug}: {exc}")
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description="Refresh UEFA league-phase standings and fixtures.")
    parser.add_argument("--data", type=Path, default=Path("site/data"))
    parser.add_argument("--forecast", action="store_true", help="Load European match history for the Europa forecast")
    args = parser.parse_args()
    prior = args.data / "standings/europa-league.json"
    load_history = args.forecast or (prior.exists() and "forecast" in json.loads(prior.read_text()))
    return refresh(args.data, load_history=load_history)


if __name__ == "__main__":
    raise SystemExit(main())
