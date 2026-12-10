from datetime import datetime


def standings(teams, results):
    totals = {team["id"]: [0, 0, 0, 0, 0, 0] for team in teams}
    for game, (home, away) in results:
        for idx, goals, conceded in ((0, home, away), (1, away, home)):
            club = totals[game["home_id"] if idx == 0 else game["away_id"]]
            club[0] += 3 if goals > conceded else int(goals == conceded)
            club[1] += goals - conceded
            club[2] += goals
            club[3] += idx * goals
            club[4] += int(goals > conceded)
            club[5] += idx * int(goals > conceded)

    # UEFA uses criteria a–e through matchday 7. Clubs still level share a rank.
    ordered = sorted(teams, key=lambda team: (
        *(-value for value in totals[team["id"]]), team["name"].casefold(),
    ))
    rows = []
    previous = None
    for place, team in enumerate(ordered, 1):
        line = totals[team["id"]]
        rank = rows[-1]["rank"] if line == previous else place
        rows.append({"id": team["id"], "name": team["name"], "rank": rank,
                     "points": line[0], "gd": line[1]})
        previous = line
    return rows


def round_scenario(teams, matches, matchday):
    if matchday not in range(1, 8):
        raise ValueError("Use league-phase matchday 1–7 for the interim table scenario.")
    league = [game for game in matches if game["stage"] in ("LEAGUE_PHASE", "LEAGUE_STAGE")]
    previous = [game for game in league if game["md"] < matchday]
    round_games = [game for game in league if game["md"] == matchday]
    ids = {team["id"] for team in teams}
    round_ids = {game[key] for game in round_games for key in ("home_id", "away_id")}
    if len(teams) != 36 or len(round_games) != 18 or len(ids) != 36 or round_ids != ids:
        raise ValueError("The scenario needs all 36 teams and all 18 fixtures.")
    if len(previous) != 18 * (matchday - 1) or any(
        game["status"] not in ("FINISHED", "AWARDED") or "score" not in game for game in previous
    ):
        raise ValueError("Earlier matchdays must be complete in the saved snapshot.")
    first_kickoff = min(datetime.fromisoformat(game["kickoff"]) for game in round_games)
    if any(
        game["status"] not in ("SCHEDULED", "TIMED") or not game.get("call") or not game.get("p")
        or datetime.fromisoformat(game["at"]) >= first_kickoff for game in round_games
    ):
        raise ValueError("Use a snapshot with a pick for every match before the round's first kickoff.")

    played = [(game, game["score"]) for game in previous]
    before = standings(teams, played)
    published = {team["id"]: (team["points"], team["gd"], team["played"]) for team in teams}
    if any(published[row["id"]] != (row["points"], row["gd"], matchday - 1) for row in before):
        raise ValueError("Earlier results disagree with the published starting table.")
    after = standings(teams, played + [(game, game["call"][:2]) for game in round_games])
    return round_games, before, after
