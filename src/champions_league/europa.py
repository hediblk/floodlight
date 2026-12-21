import pandas as pd

from champions_league.strengths import EUROPEAN_COMPETITIONS, fit_strengths
from champions_league.tournament import simulate_tournament
from standing_prediction.utils import COUNTRY_LEAGUES, canonical_team

STAGES = {
    ("GROUP_PHASE", 36): "league", ("PLAYOFF", 16): "playoffs", ("KNOCKOUT_PHASE", 16): "round16",
    ("KNOCKOUT_PHASE", 8): "quarterfinal", ("KNOCKOUT_PHASE", 4): "semifinal", ("FINALS", 2): "final",
}
# Keep UEFA short names local so they cannot change existing domestic or Champions League identities.
UEFA_NAMES = {"n e c": "nijmegen", "gnk dinamo": "dinamo zagreb", "jagiellonia": "jagiellonia bialystok",
              "celje": "nk celje", "omonia": "omonia nikosia", "h beer sheva": "hapoel be er sheva",
              "m tel aviv": "maccabi tel aviv", "malmo": "malmo ff", "ludogorets": "pfc ludogorets razgrad",
              "elfsborg": "if elfsborg", "rfs": "fk rfs"}


def team_key(name):
    key = canonical_team(name)
    return UEFA_NAMES.get(key, key)


def europa_fixtures(games, season):
    rows = []
    for game in games:
        rnd = game["round"]
        if rnd["phase"] != "TOURNAMENT":
            continue
        if rnd["competitionId"] != "14" or int(rnd["seasonYear"]) != season + 1:
            raise ValueError("Wrong Europa League competition or season")
        stage = STAGES[rnd["secondaryType"], int(rnd["teamCount"])]
        if any(game[side + "Team"].get("isPlaceHolder") for side in ("home", "away")):
            continue
        kickoff = pd.Timestamp(game["kickOffTime"]["dateTime"])
        venue = (game.get("stadium") or {}).get("countryCode")
        relocated = bool(venue and venue != game["homeTeam"]["countryCode"])
        row = {"id": game["id"], "competition": "EL", "season": season, "stage": stage, "utcDate": kickoff,
               "available_at": kickoff + pd.Timedelta(hours=3), "matchday": int(game["matchday"]["sequenceNumber"]),
               "status": game["status"], "neutral": stage == "final" or relocated}
        for side in ("home", "away"):
            club = game[side + "Team"]
            row[side + "Team"] = team_key(club["internationalName"])
            row[side + "Id"] = int(club["id"])
            country = club["countryCode"]
            row[side + "League"] = COUNTRY_LEAGUES.get(country, country)
            row[side + "Goals"] = None
        if row["status"] == "FINISHED":
            score = game["score"]
            for side in ("home", "away"):
                row[side + "Goals"] = score["regular"][side]
            row["extraTime"] = {s: score["total"][s] - score["regular"][s] for s in ("home", "away")}
            row["penalties"] = score.get("penalty")
            if game.get("fullTimeAt"):
                row["available_at"] = max(row["available_at"], pd.Timestamp(game["fullTimeAt"]))
        elif row["status"] != "UPCOMING":
            raise ValueError(f"Unresolved Europa League fixture {row['id']}")
        rows.append(row)
    fixtures = pd.DataFrame(rows).sort_values(["utcDate", "id"]).reset_index(drop=True)
    if fixtures.id.duplicated().any() or fixtures.duplicated(["stage", "homeId", "awayId"]).any():
        raise ValueError("Duplicate Europa League fixture")
    return fixtures


def fit_europa(history, fixtures, *, as_of):
    origin = pd.to_datetime(as_of, utc=True)
    season = fixtures.season.max()
    field = fixtures.loc[fixtures.season.eq(season) & fixtures.stage.eq("league")]
    teams = sorted(set(field.homeTeam) | set(field.awayTeam))
    if len(teams) != 36:
        raise ValueError("Expected 36 distinct Europa League clubs")
    # Replace any overlapping supplements with UEFA's regular-time results.
    previous = history.loc[~(history.competition.eq("EL") & history.season.isin(fixtures.season.unique()))]
    played = fixtures.loc[fixtures.status.eq("FINISHED")]
    data = pd.concat([previous, played], ignore_index=True)
    data = data.loc[data.utcDate.lt(origin) & data.available_at.lt(origin)].copy()
    data.loc[data.utcDate.dt.normalize() + pd.Timedelta(days=1) >= origin, ["home_xg", "away_xg"]] = float("nan")
    leagues = dict(zip(data.homeTeam, data.homeLeague)) | dict(zip(data.awayTeam, data.awayLeague))
    if set(teams) - leagues.keys():
        raise ValueError("Some Europa League clubs have no results at this forecast origin")
    domestic = data.loc[~data.competition.isin(EUROPEAN_COMPETITIONS) & data.season.eq(season)]
    counts = pd.concat([domestic.homeTeam, domestic.awayTeam]).value_counts()
    model = fit_strengths(data, teams=teams, team_leagues=leagues, as_of=origin)
    return model, {t: int(counts.get(t, 0)) for t in teams}


def forecast_europa(table, history, fixtures, *, as_of, n_sim=10000, seed=7):
    season = int(table["season"][:4])
    current = fixtures.loc[fixtures.season.eq(season)]
    if current.loc[current.status.eq("FINISHED"), "available_at"].ge(as_of).any():
        raise ValueError("Latest Europa League results not yet available at forecast origin")
    if current.loc[~current.status.eq("FINISHED"), "utcDate"].le(as_of).any():
        raise ValueError("Missing Europa League results")
    names = {t["uefa_id"]: team_key(t["name"]) for t in table["teams"]}
    for side in ("home", "away"):
        if not current[side + "Id"].map(names).eq(current[side + "Team"]).all():
            raise ValueError("Europa League fixture and table identities differ")
    standings = pd.DataFrame(table["teams"]).rename(columns={"rank": "position", "gf": "goals_for", "ga": "goals_against"})
    standings["team"] = standings.uefa_id.map(names)
    model, counts = fit_europa(history, fixtures, as_of=as_of)
    result = simulate_tournament(current, standings, model, season=season, n_sim=n_sim, seed=seed, as_of=as_of)
    return result, counts
