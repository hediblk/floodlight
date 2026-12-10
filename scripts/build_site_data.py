"""Export forecast outputs into the compact JSON files the static site reads.

Usage: python scripts/build_site_data.py [--src out/site] [--dest site/data]

Reads `<prefix>_summary.csv`, `<prefix>_position_probs.csv`, `<prefix>_standings_snapshot.csv`,
`<prefix>_matches_snapshot.csv`, `<prefix>_club_ratings.csv`, `<prefix>_match_forecasts.json` and
`<prefix>_metadata.json` for each league, plus the `cl_*` files for the Champions League.
Each fresh forecast also adds a point to `history/<season>/<slug>.json`, and the first refresh of a
week freezes the club ratings into `history/<season>/clubs.json`; every refresh with fresh ratings also appends
them to `history/<season>/ratings/<YYYY-MM>.json` (see standing_prediction.site_history).
"""

import argparse
import hashlib
import io
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

from champions_league.identities import AREA_LEAGUES, COUNTRY_LEAGUES, canonical_team
from standing_prediction import site_history
from standing_prediction.defaults import GOAL_CALIBRATION_ARTIFACT
from standing_prediction.scorecard import combine_entries, fixture_diagnostics, scorecard_entry, scoring_rows, valid_pair


LEAGUES = [
    # slug, code, name, country, zones as (key, label, first, last)
    ("premier-league", "PL", "Premier League", "England",
     [("ucl", "Champions League", 1, 4), ("europe", "Europe", 5, 6), ("releg", "Relegation", 18, 20)]),
    ("la-liga", "PD", "La Liga", "Spain",
     [("ucl", "Champions League", 1, 4), ("europe", "Europe", 5, 6), ("releg", "Relegation", 18, 20)]),
    ("bundesliga", "BL1", "Bundesliga", "Germany",
     [("ucl", "Champions League", 1, 4), ("europe", "Europe", 5, 6), ("releg", "Relegation", 16, 18)]),
    ("serie-a", "SA", "Serie A", "Italy",
     [("ucl", "Champions League", 1, 4), ("europe", "Europe", 5, 6), ("releg", "Relegation", 18, 20)]),
    ("ligue-1", "FL1", "Ligue 1", "France",
     [("ucl", "Champions League", 1, 4), ("europe", "Europe", 5, 6), ("releg", "Relegation", 16, 18)]),
]
UCL_ZONES = [("r16", "Round of 16", 1, 8), ("playoff", "Knockout play-offs", 9, 24), ("out", "Eliminated", 25, 36)]
UCL_STAGES = ["round16", "quarterfinal", "semifinal", "final"]
# What's at stake: domestic title/top-four/relegation, Champions League top eight/top 24/winner.
STAKE_METRICS = ("title", "ucl", "releg", "top8", "top24")
FORECAST_FIELDS = ("p", "exp", "top", "call", "btts", "o25", "stakes", "elo")
# The Champions League model's league codes, for clubs from outside the five leagues.
COUNTRIES = {code: area for area, code in AREA_LEAGUES.items()}
COUNTRY_CODES = {code: short for short, code in COUNTRY_LEAGUES.items()}

SHORT_NAMES = {
    "Brighton & Hove Albion FC": "Brighton", "Tottenham Hotspur FC": "Tottenham", "AFC Bournemouth": "Bournemouth",
    "Wolverhampton Wanderers FC": "Wolves", "West Ham United FC": "West Ham", "Nottingham Forest FC": "Nottingham Forest",
    "FC Bayern München": "Bayern München", "Bayer 04 Leverkusen": "Leverkusen", "1. FSV Mainz 05": "Mainz 05",
    "Borussia Dortmund": "Dortmund",
    "SV 07 Elversberg": "Elversberg", "TSG 1899 Hoffenheim": "Hoffenheim", "Borussia Mönchengladbach": "Gladbach",
    "FC Schalke 04": "Schalke 04", "SC Paderborn 07": "Paderborn", "FC St. Pauli 1910": "St. Pauli",
    "FC Internazionale Milano": "Inter", "Internazionale Milano": "Inter", "AC Milan": "Milan",
    "Olympique Lyonnais": "Lyon", "Olympique de Marseille": "Marseille", "Stade Rennais FC 1901": "Rennes",
    "Stade Brestois 29": "Brest", "Racing Club de Lens": "Lens", "RC Strasbourg Alsace": "Strasbourg",
    "Paris Saint-Germain FC": "Paris SG", "Club Atlético de Madrid": "Atlético Madrid",
    "Real Betis Balompié": "Real Betis", "Real Sociedad de Fútbol": "Real Sociedad",
    "RCD Espanyol de Barcelona": "Espanyol", "Rayo Vallecano de Madrid": "Rayo Vallecano",
    "RC Celta de Vigo": "Celta Vigo", "RC Deportivo La Coruña": "Deportivo", "Real Racing Club de Santander": "Racing Santander",
    "Sporting Clube de Portugal": "Sporting CP", "Sport Lisboa e Benfica": "Benfica", "FK Bodø/Glimt": "Bodø/Glimt",
    "Manchester United FC": "Man United", "Manchester City FC": "Man City", "Paris FC": "Paris FC",
    "Deportivo Alavés": "Alavés", "PAE AEK": "AEK Athens", "FK Shakhtar Donetsk": "Shakhtar",
    "Feyenoord Rotterdam": "Feyenoord", "LASK Linz": "LASK",
}
# The big clubs the Clubs tab opens with, by football-data.org team id.
FEATURED_CLUBS = [81, 86, 78, 5, 4, 524, 108, 98, 109, 64, 65, 57]
AFFIXES = r"^(?:FC|AFC|CF|AC|ACF|AS|SS|SSC|US|SC|SV|RC|RCD|CA|UD|SD|OGC|AJ|ES|BC|FK|SK|ŠK|VfB|VfL|1\.)\s+|\s+(?:FC|AFC|CF|CFC|BC|OSC|SCO|AC|UD|FK|SK|KV|Calcio|\d{4}|\d{2})$"


def short_name(name):
    if name in SHORT_NAMES:
        return SHORT_NAMES[name]
    previous = None
    while previous != name:
        previous, name = name, re.sub(AFFIXES, "", name).strip()
    return name


def slugify(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def num(value, digits=2):
    return round(float(value), digits)


def team_ids(matches):
    """football-data.org team ids by provider name, from a matches snapshot."""
    pairs = pd.concat([matches[["homeTeam", "homeTeamId"]].set_axis(["team", "id"], axis=1),
                       matches[["awayTeam", "awayTeamId"]].set_axis(["team", "id"], axis=1)])
    return {team: int(team_id) for team, team_id in pairs.dropna().drop_duplicates("team").itertuples(index=False)}


def zone_probabilities(row, zones):
    return {key: num(sum(row[str(p)] for p in range(first, last + 1))) for key, _, first, last in zones}


def zones_json(zones):
    return [{"key": key, "label": label, "from": first, "to": last} for key, label, first, last in zones]


def export_league(src, slug, code, name, country, zones):
    prefix = code.lower()
    summary = pd.read_csv(src / f"{prefix}_summary.csv", index_col=0)
    probs = pd.read_csv(src / f"{prefix}_position_probs.csv", index_col=0)
    standings = pd.read_csv(src / f"{prefix}_standings_snapshot.csv").set_index("team")
    ids = team_ids(pd.read_csv(src / f"{prefix}_matches_snapshot.csv"))
    meta = json.loads((src / f"{prefix}_metadata.json").read_text())
    teams = []
    for team in summary.sort_values(["expected_position", "expected_points"], ascending=[True, False]).index:
        row, now = summary.loc[team], standings.loc[team]
        teams.append({
            "id": ids.get(team), "slug": slugify(short_name(team)), "name": short_name(team), "full": team,
            "position": int(now["position"]), "played": int(now["played"]), "points": int(now["points"]),
            "gd": int(now["goal_diff"]),
            "xpts": num(row["expected_points"], 1), "p10": int(row["points_p10"]), "p90": int(row["points_p90"]),
            "xpos": num(row["expected_position"]),
            "title": num(row["title_pct"]),
            "probs": [num(v) for v in probs.loc[team]],
            **zone_probabilities(probs.loc[team], zones),
        })
    return {
        "slug": slug, "kind": "league", "code": code, "name": name, "country": country,
        "season": f"{meta['season']}/{str(meta['season'] + 1)[-2:]}",
        "generated_at": meta["generated_at"], "as_of": meta.get("as_of", meta["generated_at"]),
        "data_cutoff": meta["data_cutoff"], "n_sim": meta["n_sim"],
        "played_fixtures": meta["finished_fixtures"], "remaining_fixtures": meta["remaining_fixtures"],
        "zones": zones_json(zones), "teams": teams,
        "fixture_notes": [{
            "home": short_name(note["home"]), "away": short_name(note["away"]), "kickoff": note["kickoff"],
            "reported_status": note["reported_status"], "used_status": note["used_status"],
            "score": note["score"], "reason": note["reason"],
        } for note in meta.get("fixture_adjustments", [])],
    }


def export_ucl(src):
    forecast = json.loads((src / "cl_forecast.json").read_text())
    meta = json.loads((src / "cl_metadata.json").read_text())
    standings = pd.read_csv(src / "cl_standings_snapshot.csv").set_index("team")
    ids = team_ids(pd.read_csv(src / "cl_matches_snapshot.csv"))
    names = meta["data"]["display_names"]
    label = lambda key: short_name(names.get(key, key.title()))
    summary = pd.DataFrame(forecast["summary"]).T
    teams = []
    for key in summary.sort_values(["expected_position", "expected_points"], ascending=[True, False]).index:
        row, now = summary.loc[key], standings.loc[key]
        probs = forecast["position_probabilities_pct"][key]
        teams.append({
            "key": key, "id": ids.get(key), "slug": slugify(label(key)), "name": label(key), "full": names.get(key, key),
            "position": int(now["position"]), "played": int(now["played"]), "points": int(now["points"]),
            "gd": int(now["goal_diff"]),
            "xpts": num(row["expected_points"], 1), "p10": int(row["points_p10"]), "p90": int(row["points_p90"]),
            "xpos": num(row["expected_position"]),
            "probs": [num(probs[str(p)]) for p in range(1, len(summary) + 1)],
            "r16": num(row["top8_pct"]), "playoff": num(row["playoffs_pct"]), "out": num(row["eliminated_pct"]),
            "stages": {stage: num(row[f"{stage}_pct"]) for stage in UCL_STAGES},
            "title": num(row["title_pct"]),
        })
    bracket = forecast["bracket"]
    stages = {
        stage: [{
            "team1": label(tie["team1"]), "team2": label(tie["team2"]), "winner": label(tie["winner"]),
            "team1_id": ids.get(tie["team1"]), "team2_id": ids.get(tie["team2"]), "winner_id": ids.get(tie["winner"]),
            "advance": num(tie["advance_probability"], 1), "observed": bool(tie["observed"]),
        } for tie in ties]
        for stage, ties in bracket["stages"].items()
    }
    validation = meta["league_validation"]
    return {
        "slug": "champions-league", "kind": "ucl", "code": "CL", "name": "Champions League", "country": "Europe",
        "season": f"{meta['season']}/{str(meta['season'] + 1)[-2:]}",
        "generated_at": meta["generated_at"], "as_of": meta["as_of"],
        "data_cutoff": meta.get("data_cutoff") or meta["as_of"], "n_sim": meta["n_sim"],
        "played_fixtures": validation["finished"], "remaining_fixtures": validation["remaining"],
        "zones": zones_json(UCL_ZONES), "teams": teams,
        "bracket": {"stages": stages, "champion": label(bracket["champion"]), "champion_id": ids.get(bracket["champion"]), "note": bracket["draw_label"],
                    # league-phase places behind the draw, so the site can mark the top eight and play-off seeds
                    "seeds": [label(team) for team in bracket.get("projected_league_order", [])[:24]]},
    }


def match_stakes(src, prefix, name=short_name):
    """The next round's `{n, teams}` stakes by match id, teams sorted by their biggest swing (empty without the file)."""
    path = src / f"{prefix}_stakes.json"
    if not path.exists():
        return {}
    ids = team_ids(pd.read_csv(src / f"{prefix}_matches_snapshot.csv"))
    swing = lambda entry: max(max(v for v in values if v is not None) - min(v for v in values if v is not None)
                              for key, values in entry.items() if key in STAKE_METRICS)
    stakes = {}
    for fixture in json.loads(path.read_text())["fixtures"]:
        teams = [{"id": ids.get(team), "name": name(team), **entry} for team, entry in fixture["teams"].items()]
        stakes[fixture["id"]] = {"n": fixture["n"], "teams": sorted(teams, key=swing, reverse=True)}
    return stakes


def export_matches(src, slug, prefix, receipts=None, previous=None):
    data = json.loads((src / f"{prefix}_match_forecasts.json").read_text())
    display = data.get("display_names", {})
    name = lambda team: short_name(display.get(team, team))
    stakes = match_stakes(src, prefix, name)
    # Domestic xG is Understat's, or ESPN's where marked; fetch_ucl_xg.py adds ESPN's Champions League xG for display.
    espn_xg = read_json(src / f"{prefix}_espn_xg.json") or {"matches": {}}
    matches = []
    retained_xg = 0
    for match in data["matches"]:
        row = {
            "id": match["id"], "kickoff": match["utcDate"], "status": match["status"],
            "md": int(match["matchday"]) if match.get("matchday") is not None else None,
            "home": name(match["homeTeam"]), "away": name(match["awayTeam"]),
            "home_id": match.get("homeTeamId"), "away_id": match.get("awayTeamId"),
        }
        if match.get("reported_status") not in (None, match["status"]):
            row["reported"] = match["reported_status"]
        if match.get("stage"):
            row["stage"] = match["stage"]
        if match.get("neutral"):
            row["neutral"] = True
        if match["status"] == "FINISHED":
            row["score"] = [int(match["homeGoals"]), int(match["awayGoals"])]
        if match.get("home_xg") is not None and match.get("away_xg") is not None:
            row["xg"] = [num(match["home_xg"]), num(match["away_xg"])]
            if match.get("xg_source") == "espn":
                # The model fits ESPN xG scaled to Understat's level; the site shows ESPN's own figures.
                row.update(xg=[num(match["espn_home_xg"]), num(match["espn_away_xg"])], xg_source="espn")
        elif match["status"] == "FINISHED" and str(match["id"]) in espn_xg["matches"]:
            row.update(xg=espn_xg["matches"][str(match["id"])]["xg"], xg_source="espn")
        saved = (previous or {}).get(match["id"], {})
        identity = ("kickoff", "status", "home_id", "away_id", "home", "away", "score")
        # ESPN's 0.0/0.0 means unpublished xG, so it is never carried forward.
        if (row["status"] == "FINISHED" and "xg" not in row and valid_pair(saved.get("xg")) and any(saved["xg"])
                and all(row.get(key) == saved.get(key) for key in identity)):
            row.update({key: saved[key] for key in ("xg", "xg_source") if key in saved})
            retained_xg += 1
        if "p_home" in match:
            row.update({
                "p": [num(match[key], 4) for key in ("p_home", "p_draw", "p_away")],
                "exp": [num(match["exp_home_goals"]), num(match["exp_away_goals"])],
                "top": [[home, away, num(p, 4)] for home, away, p in match["scorelines"]],
                "btts": num(match["btts"], 3), "o25": num(match["over_2_5"], 3), "at": match["forecast_at"],
            })
            if "elo" in match:
                row["elo"] = [num(p, 6) for p in match["elo"]]
            if "pick_score" in match:
                home, away, p = match["pick_score"]
                row["call"] = [home, away, num(p, 4)]
            if "p_score" in match:
                row["p_score"] = num(match["p_score"], 4)
        if match["status"] != "FINISHED" and match["id"] in stakes:
            row["stakes"] = stakes[match["id"]]
        receipt = (receipts or {}).get(str(match["id"]))
        if match["status"] == "FINISHED" and receipt:
            for key in (*FORECAST_FIELDS, "p_score"):
                row.pop(key, None)
            row.update({key: receipt[key] for key in FORECAST_FIELDS if key in receipt})
            row.update(at=receipt["generated_at"], published=True)
            for home, away, p in [*receipt["top"], *([receipt["call"]] if "call" in receipt else [])]:
                if row["score"] == [home, away]:
                    row["p_score"] = p
                    break
        row.update(fixture_diagnostics(row, match))
        matches.append(row)
    matches.sort(key=lambda row: (row["kickoff"] or "", row["id"]))
    if retained_xg:
        print(f"WARNING: {slug}: retained published xG for {retained_xg} fixtures missing fresh xG.")
    rule = "Finished fixtures use published forecasts saved before kickoff where available; otherwise reconstructed forecasts as of 00:00 UTC on match day, from results before then."
    return {"slug": slug, "generated_at": data["generated_at"], "rule": rule, "matches": matches}


NOTE_STREAKS = {
    "winning": lambda gf, ga: gf > ga,
    "unbeaten": lambda gf, ga: gf >= ga,
    "winless": lambda gf, ga: gf <= ga,
    "scoring": lambda gf, ga: gf > 0,
    "clean_sheet": lambda gf, ga: ga == 0,
}


def cached_note_content(url, cache_dir, params=None):
    public_params = {key: value for key, value in (params or {}).items()
                     if key.lower() not in {"apikey", "api_key", "token"}}
    key = hashlib.sha256(json.dumps([url, public_params], sort_keys=True).encode()).hexdigest()
    try:
        content = json.loads((Path(cache_dir) / f"{key}.json").read_text(encoding="utf-8"))["content"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return content if isinstance(content, str) else None


def note_id(value):
    if pd.isna(value):
        return None
    try:
        return str(int(value))
    except (TypeError, ValueError):
        return str(value)


def note_result(row, season, *, display_home=None, display_away=None, home_key=None, away_key=None,
                forecast=None, current=False):
    kickoff = pd.to_datetime(row.get("utcDate"), errors="coerce", utc=True)
    home_goals, away_goals = row.get("homeGoals"), row.get("awayGoals")
    if current and row.get("score"):
        home_goals, away_goals = row["score"]
    if pd.isna(kickoff) or pd.isna(home_goals) or pd.isna(away_goals):
        return None
    if current and row.get("status") != "FINISHED":
        return None
    home, away = str(row["homeTeam"]), str(row["awayTeam"])
    available = row.get("available_at")
    if available is None or pd.isna(available):
        available = kickoff + pd.Timedelta(hours=3)
        if not current:
            local = kickoff.tz_convert("Europe/London")
            if local.hour == 0 and local.minute == 0:
                available = (local.normalize() + pd.DateOffset(days=1)).tz_convert("UTC")
    neutral = row.get("neutral", False)
    return {
        "kickoff": kickoff, "available_at": pd.to_datetime(available, utc=True), "season": int(season),
        "home": display_home or short_name(home), "away": display_away or short_name(away),
        "home_key": home_key if home_key is not None else canonical_team(home),
        "away_key": away_key if away_key is not None else canonical_team(away),
        "hg": int(home_goals), "ag": int(away_goals), "p": (forecast or {}).get("p"),
        "forecast_at": (forecast or {}).get("at"), "published": bool((forecast or {}).get("published")),
        "neutral": False if pd.isna(neutral) else bool(neutral),
    }


def note_results(src, competition, match_file):
    season = int(competition["season"].split("/")[0])
    prefix = competition["code"].lower()
    current = pd.read_csv(src / f"{prefix}_matches_snapshot.csv")
    exported = {str(match["id"]): match for match in match_file["matches"]}
    results, years, identities = [], [], {}
    team_keys = {}
    for team in competition["teams"]:
        key = canonical_team(team.get("key") or team.get("full") or team["name"])
        team_id = note_id(team.get("id"))
        if team_id is not None:
            team_keys[team_id] = key
        team_keys[team["name"]] = key
        if team.get("full"):
            team_keys[team["full"]] = key
    for fixture in match_file["matches"]:
        home_key = team_keys.get(note_id(fixture.get("home_id"))) or team_keys.get(fixture["home"])
        away_key = team_keys.get(note_id(fixture.get("away_id"))) or team_keys.get(fixture["away"])
        if home_key and away_key:
            identities[note_id(fixture["id"])] = (home_key, away_key)
    for row in current.to_dict("records"):
        fixture_id = note_id(row.get("id"))
        forecast = exported.get(fixture_id, {})
        keys = identities.get(fixture_id, (None, None))
        item = note_result(row, season, display_home=forecast.get("home"), display_away=forecast.get("away"),
                           home_key=keys[0], away_key=keys[1], forecast=forecast, current=True)
        if item:
            results.append(item)
    years.append(season)
    if competition["kind"] == "league":
        from standing_prediction.odds import (
            FOOTBALL_DATA_UK_BASE, _football_data_matches, _football_data_uk_season_code,
        )
        from standing_prediction.predict_positions import COMPETITION_TO_FOOTBALL_DATA_UK_LEAGUE

        for year in range(season - 8, season):  # eight seasons of past meetings for match notes
            league = COMPETITION_TO_FOOTBALL_DATA_UK_LEAGUE.get(competition["code"])
            url = f"{FOOTBALL_DATA_UK_BASE}/{_football_data_uk_season_code(year)}/{league}.csv"
            content = cached_note_content(url, ".cache/football-data-uk")
            if content is None:
                print(f"Match notes: {competition['slug']} history {year} unavailable (no local cache)")
                continue
            try:
                history = _football_data_matches(pd.read_csv(io.StringIO(content)))
            except (ValueError, pd.errors.ParserError) as exc:
                print(f"Match notes: {competition['slug']} history {year} unavailable ({type(exc).__name__})")
                continue
            for row in history.to_dict("records"):
                item = note_result(row, year)
                if item:
                    results.append(item)
            years.append(year)
    else:
        from champions_league.data import matches_from_api
        from standing_prediction.data import BASE_URL

        for year in range(max(2023, season - 2), season):
            params = {"season": year}
            content = cached_note_content(f"{BASE_URL}/competitions/CL/matches", ".cache/football-data", params)
            if content is None:
                print(f"Match notes: Champions League history {year} unavailable (no local cache)")
                continue
            try:
                history = matches_from_api(json.loads(content)["matches"], season=year)
            except (KeyError, TypeError, ValueError) as exc:
                print(f"Match notes: Champions League history {year} unavailable ({type(exc).__name__})")
                continue
            for row in history.to_dict("records"):
                item = note_result(row, year)
                if item:
                    results.append(item)
            years.append(year)
    return (sorted(results, key=lambda row: (row["kickoff"], row["home_key"], row["away_key"])),
            sorted(set(years)), identities)


def contiguous_note_seasons(seasons, current):
    covered = set(seasons)
    if current not in covered:
        return []
    start = current
    while start - 1 in covered:
        start -= 1
    return list(range(start, current + 1))


def note_streak_length(results, team, scope, predicate):
    games = [row for row in results if (row["home_key"] == team or row["away_key"] == team)
             and (scope == "overall" or (scope == "home" and row["home_key"] == team)
                  or (scope == "away" and row["away_key"] == team))]
    length = 0
    for row in reversed(games):
        gf, ga = (row["hg"], row["ag"]) if row["home_key"] == team else (row["ag"], row["hg"])
        if not predicate(gf, ga):
            break
        length += 1
    return length


def note_actual_probability(row):
    if not row.get("p") or row.get("forecast_at") is None:
        return None
    if pd.to_datetime(row["forecast_at"], utc=True) >= row["kickoff"]:
        return None
    outcome = 0 if row["hg"] > row["ag"] else 2 if row["hg"] < row["ag"] else 1
    return float(row["p"][outcome])


def note_record_text(row):
    return f"{row['home']} {row['hg']}–{row['ag']} {row['away']}"


def fixture_note_data(fixture, results, season, coverage_seasons, competition_name, identities):
    kickoff = pd.to_datetime(fixture["kickoff"], utc=True)
    identity = identities.get(note_id(fixture["id"]))
    if identity is None:
        return {"pre": [], "post": [], "meetings": []}
    home_key, away_key = identity
    contiguous_seasons = contiguous_note_seasons(coverage_seasons, season)
    covered = set(contiguous_seasons)
    competition_phrase = {"Premier League": "the Premier League", "Bundesliga": "the Bundesliga",
                         "Champions League": "the Champions League"}.get(competition_name, competition_name)
    all_before = [row for row in results if row["kickoff"] < kickoff and row["available_at"] < kickoff]
    before = [row for row in all_before if row["season"] in covered]
    meetings = sorted((row for row in all_before if {row["home_key"], row["away_key"]} == {home_key, away_key}),
                      key=lambda row: row["kickoff"], reverse=True)[:6]
    sides = [("home", fixture["home"], home_key, "home"), ("away", fixture["away"], away_key, "away")]
    pre, post = {"home": [], "away": []}, {"home": [], "away": []}

    def add(target, side, kind, rank, text):
        target[side].append((rank, kind, text))

    for side, name, team, venue_scope in sides:
        for scope in ("overall", venue_scope):
            where = " at home" if scope == "home" else " away" if scope == "away" else ""
            for kind, predicate in NOTE_STREAKS.items():
                length = note_streak_length(before, team, scope, predicate)
                if length < 5:
                    continue
                if kind == "winning":
                    text = f"{name} have won {length} straight matches{where} in {competition_phrase}."
                elif kind == "unbeaten":
                    text = f"{name} are unbeaten in {length} matches{where} in {competition_phrase}."
                elif kind == "winless":
                    text = f"{name} have gone {length} matches{where} without a win in {competition_phrase}."
                elif kind == "scoring":
                    text = f"{name} have scored in {length} straight matches{where} in {competition_phrase}."
                else:
                    text = f"{name} have kept {length} straight clean sheets{where} in {competition_phrase}."
                add(pre, side, kind, length, text)

    if len(meetings) >= 3:
        home_wins = sum(row["hg"] > row["ag"] if row["home_key"] == home_key else row["ag"] > row["hg"]
                        for row in meetings)
        away_wins = sum(row["hg"] > row["ag"] if row["home_key"] == away_key else row["ag"] > row["hg"]
                        for row in meetings)
        draws = len(meetings) - home_wins - away_wins
        add(pre, "home", "head_to_head", len(meetings),
            f"Among our last {len(meetings)} recorded meetings, {fixture['home']} have won {home_wins}, "
            f"{fixture['away']} {away_wins}; {draws} were drawn.")

    season_rows = [row for row in before if row["season"] == season]
    decisive = [row for row in season_rows if row["hg"] != row["ag"]]
    biggest_win = max(decisive, key=lambda row: abs(row["hg"] - row["ag"]), default=None)
    most_goals = max(season_rows, key=lambda row: row["hg"] + row["ag"], default=None)
    upsets = [(note_actual_probability(row), row) for row in season_rows]
    upsets = [(chance, row) for chance, row in upsets if chance is not None]
    biggest_upset = min(upsets, key=lambda item: item[0], default=None)
    for side, name, team, _ in sides:
        if biggest_win and team in (biggest_win["home_key"], biggest_win["away_key"]):
            winner = biggest_win["home"] if biggest_win["hg"] > biggest_win["ag"] else biggest_win["away"]
            if canonical_team(winner) == team:
                margin = abs(biggest_win["hg"] - biggest_win["ag"])
                add(pre, side, "record", margin,
                    f"{name}'s biggest win in {competition_phrase} this season is {note_record_text(biggest_win)}.")
        if most_goals and team in (most_goals["home_key"], most_goals["away_key"]):
            total = most_goals["hg"] + most_goals["ag"]
            add(pre, side, "record", total,
                f"{name} featured in one of the highest-scoring {competition_name} matches this season: "
                f"{note_record_text(most_goals)} ({total} goals).")
        if biggest_upset and team in (biggest_upset[1]["home_key"], biggest_upset[1]["away_key"]):
            chance, result = biggest_upset
            origin = "published forecast" if result.get("published") else "reconstructed forecast"
            add(pre, side, "upset", round((1 - chance) * 1000),
                f"{name} featured in the biggest upset in {competition_phrase} this season: "
                f"{note_record_text(result)} (the {origin} gave the result {chance:.1%}).")

    def selected(target):
        chosen, seen = [], set()
        for side in ("home", "away"):
            count = 0
            for note in sorted(target[side], key=lambda item: (-item[0], item[1], item[2])):
                if note[2] in seen:
                    continue
                seen.add(note[2])
                chosen.append(note)
                count += 1
                if count == 4:
                    break
        chosen.sort(key=lambda item: (-item[0], item[1], item[2]))
        return [{"kind": kind, "text": text} for _, kind, text in chosen]

    score = fixture.get("score")
    finished = bool(score and fixture.get("status") == "FINISHED")
    if finished:
        focal = {
            "kickoff": kickoff, "available_at": kickoff + pd.Timedelta(hours=3), "season": season,
            "home": fixture["home"], "away": fixture["away"], "home_key": home_key, "away_key": away_key,
            "hg": int(score[0]), "ag": int(score[1]), "p": fixture.get("p"), "forecast_at": fixture.get("at"),
            "published": bool(fixture.get("published")),
        }
        after = [*before, focal]
        for side, name, team, venue_scope in sides:
            for scope in ("overall", venue_scope):
                current_for, current_against = ((focal["hg"], focal["ag"]) if team == home_key
                                                else (focal["ag"], focal["hg"]))
                if (scope == "home" and team != home_key) or (scope == "away" and team != away_key):
                    continue
                for kind, predicate in NOTE_STREAKS.items():
                    prior_length = note_streak_length(before, team, scope, predicate)
                    current_matches = predicate(current_for, current_against)
                    if current_matches:
                        length = note_streak_length(after, team, scope, predicate)
                        if length >= 5 and length > prior_length:
                            label = "clean-sheet" if kind == "clean_sheet" else kind
                            add(post, side, kind, length,
                                f"{name}'s {length - 1}-match {label} run was extended to {length}{' at home' if scope == 'home' else ' away' if scope == 'away' else ''}.")
                    elif prior_length >= 5:
                        label = "clean-sheet" if kind == "clean_sheet" else kind
                        add(post, side, kind, prior_length,
                            f"{name}'s {prior_length}-match {label} run ended{' at home' if scope == 'home' else ' away' if scope == 'away' else ''}.")

        winner_key = home_key if score[0] > score[1] else away_key if score[1] > score[0] else None
        if winner_key is not None and not fixture.get("neutral"):
            winner_side = "home" if winner_key == home_key else "away"
            ground = sorted((row for row in before if row["home_key"] == home_key and row["away_key"] == away_key
                             and not row.get("neutral", False)), key=lambda row: row["kickoff"])
            last_win = next((row for row in reversed(ground)
                             if (row["hg"] > row["ag"] if winner_side == "home" else row["ag"] > row["hg"])), None)
            # A drought runs from the last win at this ground, or from the first meeting there if there was none,
            # and needs a meeting since that win.
            since_year = last_win["season"] if last_win else ground[0]["season"] if ground else season
            gap = season - since_year
            years_after = range(since_year + 1, season)
            complete = all(year in covered for year in years_after)
            drought = last_win is None or any(row["kickoff"] > last_win["kickoff"] for row in ground)
            if gap >= 3 and complete and drought:
                since = _season_label(since_year)
                winner = fixture[winner_side]
                records = " in our records" if last_win is None else ""
                text = (f"First home win for {winner} over {fixture['away']}{records} since {since}." if winner_side == "home"
                        else f"First {winner} win at {fixture['home']}{records} since {since}.")
                add(post, winner_side, "head_to_head", gap, text)

        prior_season = [row for row in before if row["season"] == season]
        prior_margin = max((abs(row["hg"] - row["ag"]) for row in prior_season if row["hg"] != row["ag"]), default=0)
        margin, total = abs(score[0] - score[1]), sum(score)
        prior_total = max((row["hg"] + row["ag"] for row in prior_season), default=-1)
        result_text = note_record_text(focal)
        outcome_side = "home" if score[0] >= score[1] else "away"
        if margin and margin > prior_margin:
            add(post, outcome_side, "record", margin,
                f"New biggest win in {competition_phrase} this season: {result_text} ({margin} goals).")
        if total > prior_total:
            for side, _, _, _ in sides:
                add(post, side, "record", total,
                    f"Highest-scoring {competition_name} match this season: {result_text} ({total} goals).")
        chance = note_actual_probability(focal)
        prior_upsets = [note_actual_probability(row) for row in prior_season]
        prior_upsets = [value for value in prior_upsets if value is not None]
        if chance is not None and chance < min(prior_upsets, default=float("inf")):
            origin = "published forecast" if focal["published"] else "reconstructed forecast"
            for side in ("home", "away") if score[0] == score[1] else (outcome_side,):
                add(post, side, "upset", round((1 - chance) * 1000),
                    f"Biggest upset in {competition_phrase} this season: {result_text} (the {origin} gave the result {chance:.1%}).")

    meetings_json = [{
        "date": row["kickoff"].date().isoformat(), "venue": row["home"], "home": row["home"], "away": row["away"],
        "score": [row["hg"], row["ag"]],
    } for row in meetings]
    return {"pre": selected(pre), "post": selected(post), "meetings": meetings_json}


def _season_label(year):
    return f"{year}/{str(year + 1)[-2:]}"


def export_match_notes(src, competition, match_file):
    results, seasons, identities = note_results(src, competition, match_file)
    as_of = pd.to_datetime(competition["as_of"], utc=True)
    first_season = seasons[0]
    competition_name = competition["name"]
    fixtures = {}
    season = int(competition["season"].split("/")[0])
    for fixture in match_file["matches"]:
        kickoff = pd.to_datetime(fixture.get("kickoff"), errors="coerce", utc=True)
        if pd.isna(kickoff) or not (as_of - pd.Timedelta(days=14) <= kickoff <= as_of + pd.Timedelta(days=14)):
            continue
        fixtures[str(fixture["id"])] = fixture_note_data(
            fixture, results, season, seasons, competition_name, identities,
        )
    return {
        "generated_at": competition["generated_at"], "as_of": competition["as_of"],
        "first_season": _season_label(first_season), "seasons": [_season_label(year) for year in seasons],
        "fixtures": fixtures,
    }


def club_entry(team, row, league, ucl):
    return {
        "id": team["id"], "slug": team["slug"], "name": team["name"], "full": team["full"],
        "league": league, "ucl": ucl,
        "rating": num(row["rating"], 1), "attack": num(row["attack_rating"], 1),
        "defense": num(row["defense_rating"], 1), "home": num(row["home_rating"], 1),
        "away": num(row["away_rating"], 1), "league_rating": num(row["league_rating"], 1),
        "gf": num(row["goals_for"]), "ga": num(row["goals_against"]),
    }


def export_clubs(src, leagues, ucl, previous=None):
    """Club ratings on one European scale from the Champions League joint model, with ranks.

    Ratings are shares of points against an average European top-flight club (`cl_club_ratings.csv`),
    so leagues compare through the model's league offsets. Every club in the five leagues is ranked, plus the
    Champions League clubs from elsewhere (`league` null, with their country). Without fresh ratings the previous
    file is kept; a club missing from them keeps its previous entry.
    """
    path = src / "cl_club_ratings.csv"
    if not path.exists():
        if previous is None:
            raise FileNotFoundError(path)
        print("Club ratings unavailable; kept the previous file")
        return previous
    ratings = pd.read_csv(path).set_index("team")
    earlier = {club["id"]: club for club in (previous or {}).get("clubs", [])}
    in_ucl = {team["id"] for team in ucl["teams"]}
    clubs, missing = [], []
    for league in leagues:
        for team in league["teams"]:
            key = canonical_team(team["full"])
            if key not in ratings.index:
                missing.append(team["name"])
                if team["id"] in earlier:
                    clubs.append(earlier[team["id"]])
                continue
            clubs.append(club_entry(team, ratings.loc[key], league["slug"], team["id"] in in_ucl))
    domestic = {team["id"] for league in leagues for team in league["teams"]}
    for team in ucl["teams"]:
        if team["id"] in domestic:
            continue
        if team["key"] not in ratings.index:
            missing.append(team["name"])
            if team["id"] in earlier:
                clubs.append(earlier[team["id"]])
            continue
        row = ratings.loc[team["key"]]
        code = str(row["league"])
        country = COUNTRIES.get(code, code.removeprefix("country:"))
        clubs.append({**club_entry(team, row, None, True), "country": country,
                      "country_code": COUNTRY_CODES.get(code, country[:3].upper()), "league_rank": None})
    for field in ("rating", "attack", "defense"):
        for rank, club in enumerate(sorted(clubs, key=lambda club: -club[field]), start=1):
            club[f"{field}_rank"] = rank
    for league in leagues:
        members = sorted((club for club in clubs if club["league"] == league["slug"]), key=lambda club: -club["rating"])
        for rank, club in enumerate(members, start=1):
            club["league_rank"] = rank
    clubs.sort(key=lambda club: club["rating_rank"])
    if missing:
        print(f"No European-scale rating for {', '.join(missing)}; kept previous entries where available")
    meta = read_json(src / "cl_metadata.json") or {}
    start = meta.get("data_start")
    # The dates of the results behind the ratings.
    window = {"window": {"from": start[:10], "to": ucl["data_cutoff"][:10]}} if start else {}
    averages = {league["slug"]: num(sum(c["rating"] for c in clubs if c["league"] == league["slug"])
                                    / max(1, sum(c["league"] == league["slug"] for c in clubs)), 1) for league in leagues}
    return {
        "generated_at": ucl["generated_at"], "season": ucl["season"],
        "scale": {"reference": "average European top-flight club", "clubs": len(ratings), "leagues": int(ratings["league"].nunique())},
        "league_averages": averages, **window,
        "featured": [club_id for club_id in FEATURED_CLUBS if any(club["id"] == club_id for club in clubs)],
        "clubs": clubs,
    }


# What-if parameters keyed by site slug: the joint European model for any pairing, plus each league's own model.
# An engine without fresh parameters keeps its previous block and timestamp.
def export_matchups(src, leagues, ucl, previous=None):
    europe = {canonical_team(team["full"]): team["slug"] for league in leagues for team in league["teams"]}
    europe.update({team["key"]: team["slug"] for team in ucl["teams"] if team["key"] not in europe})
    sources = [("europe", "cl", europe)] + [
        (league["slug"], league["code"].lower(), {team["full"]: team["slug"] for team in league["teams"]}) for league in leagues]
    kept = (previous or {}).get("engines", {})
    engines = {}
    for name, prefix, slugs in sources:
        path = src / f"{prefix}_matchup_params.json"
        if not path.exists():
            if name in kept:
                # A block from before per-engine maps was raked with the file-level map it shipped with.
                legacy = {"goal_calibration": previous["goal_calibration"]} if "goal_calibration" in previous else {}
                engines[name] = {**legacy, **kept[name]}
                print(f"Matchup parameters for {name} unavailable; kept the previous block")
            continue
        raw = json.loads(path.read_text())
        fields = ("home", "away", "team1", "team2", "second_home")
        reference = [{**case, **{f: slugs[case[f]] for f in fields if f in case}} for case in raw["reference"]
                     if all(case[f] in slugs for f in fields if f in case)]
        engines[name] = {
            **{key: raw[key] for key in ("generated_at", "as_of", "max_goals", "rate_bounds", "intercept",
                                         "home_advantage", "rho", "elo", "weights")},
            **{key: raw[key] for key in ("goal_shape", "goal_calibration") if key in raw},
            "clubs": {slugs[team]: values for team, values in raw["teams"].items() if team in slugs},
            "reference": reference,
        }
    if "europe" not in engines:
        raise FileNotFoundError(src / "cl_matchup_params.json")
    return {"generated_at": max(engine["generated_at"] for engine in engines.values()),
            "goal_calibration": GOAL_CALIBRATION_ARTIFACT.get("markets", {}), "engines": engines}


def rated_clubs(src, leagues, ucl):
    """{football-data.org id: (rating, attack, defense)} for every club in the five leagues and the
    Champions League, from `cl_club_ratings.csv`; None without fresh ratings."""
    path = src / "cl_club_ratings.csv"
    if not path.exists():
        return None
    ratings = pd.read_csv(path).set_index("team")
    keys = {team["id"]: canonical_team(team["full"]) for league in leagues for team in league["teams"]}
    keys.update({team["id"]: team["key"] for team in ucl["teams"] if team["id"] not in keys})
    return {club_id: tuple(ratings.loc[key, ["rating", "attack_rating", "defense_rating"]])
            for club_id, key in keys.items() if club_id is not None and key in ratings.index}


def history_path(dest, data, name):
    return dest / "history" / site_history.season_key(data["season"]) / f"{name}.json"


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else None


def publish_matches(src, dest, competition, prefix):
    slug = competition["slug"]
    path = history_path(dest, competition, f"forecasts/{slug}")
    history = read_json(path) or {"slug": slug, "season": competition["season"], "fixtures": {}}
    receipts = history["fixtures"]
    previous = read_json(dest / "matches" / f"{slug}.json") or {"matches": []}
    previous = {row["id"]: row for row in previous["matches"]}
    data = export_matches(src, slug, prefix, receipts, previous)
    now = pd.Timestamp.now(tz="UTC")
    generated = pd.Timestamp(competition["generated_at"])
    changed = False
    for match in data["matches"]:
        old = previous.get(match["id"], {})
        if (match["status"] == old.get("status") == "FINISHED" and match["kickoff"] != old["kickoff"]
                and all(match[key] is not None and match[key] == old.get(key) for key in ("home_id", "away_id"))):
            detail_path = dest / "match" / competition["season"][:4] / slug / f"{match['id']}.json"
            detail = read_json(detail_path)
            if detail and (detail["id"], detail["competition"], detail["kickoff"]) == (match["id"], slug, old["kickoff"]):
                detail["kickoff"] = match["kickoff"]
                write_json(detail_path, detail)
        saved = receipts.get(str(match["id"]))
        if saved and pd.Timestamp(saved["kickoff"]) <= now:
            continue
        if match["status"] == "FINISHED" or "p" not in match or pd.Timestamp(match["kickoff"]) <= max(now, generated):
            continue
        receipt = {
            "kickoff": match["kickoff"], "generated_at": competition["generated_at"],
            **{key: match[key] for key in FORECAST_FIELDS if key in match},
        }
        if receipt != saved:
            receipts[str(match["id"])] = receipt
            changed = True
    if changed:
        write_json(path, history)
    return data


def update_history(dest, competitions, ratings=None, leagues=None):
    """Add each fresh forecast to its competition's history, save this run's club ratings and freeze the week's."""
    for data in competitions:
        path = history_path(dest, data, data["slug"])
        try:
            history = site_history.add_point(read_json(path), data, data["as_of"][:10])
        except ValueError as exc:
            print(f"History unchanged: {exc}")
            continue
        write_json(path, history)
    ucl = next((data for data in competitions if data["kind"] == "ucl"), None)
    if ratings and ucl:
        path = history_path(dest, ucl, "clubs")
        history, added = site_history.freeze_week(read_json(path), ratings, as_of=ucl["as_of"], season=ucl["season"],
                                                  cutoff=ucl["data_cutoff"])
        if added:
            write_json(path, history)
            print(f"Froze the club ranking for the week of {history['weeks'][-1]['date']}")
        path = history_path(dest, ucl, f"ratings/{site_history.run_month(ucl['as_of'])}")
        history, added = site_history.add_run(read_json(path), ratings, as_of=ucl["as_of"], season=ucl["season"],
                                              cutoff=ucl["data_cutoff"], leagues=leagues)
        if added:
            write_json(path, history)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")


def publish_match_notes(src, dest, competition, match_file):
    path = dest / "notes" / f"{competition['slug']}.json"
    try:
        write_json(path, export_match_notes(src, competition, match_file))
    except Exception as exc:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        print(f"Match notes unavailable for {competition['slug']} ({type(exc).__name__}); omitted for this refresh")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--src", type=Path, default=Path("out/site"))
    parser.add_argument("--dest", type=Path, default=Path("site/data"))
    parser.add_argument("--history", action=argparse.BooleanOptionalAction, default=True,
                        help="Add season history points and weekly ratings (default: on; match receipts are always saved)")
    args = parser.parse_args(argv)
    args.dest.mkdir(parents=True, exist_ok=True)
    jobs = [(league[0], lambda league=league: export_league(args.src, *league)) for league in LEAGUES]
    jobs.append(("champions-league", lambda: export_ucl(args.src)))
    jobs += [(f"matches/{league[0]}", lambda league=league: publish_matches(args.src, args.dest, exports[league[0]], league[1].lower()))
             for league in LEAGUES]
    jobs.append(("matches/champions-league", lambda: publish_matches(args.src, args.dest, exports["champions-league"], "cl")))
    exports, kept, missing = {}, [], []
    for slug, export in jobs:
        path = args.dest / f"{slug}.json"
        try:
            if slug.startswith("matches/") and slug.split("/")[1] in kept:
                raise FileNotFoundError(slug)
            data = export()
        except FileNotFoundError:
            # No fresh outputs (e.g. the forecast run failed): keep the last published file.
            if path.exists():
                data = json.loads(path.read_text())
                kept.append(slug)
            elif slug.startswith("matches/"):
                missing.append(slug)  # The site shows these fixtures as unavailable.
                continue
            else:
                raise
        else:
            write_json(path, data)
        exports[slug] = data
    competitions = [exports[league[0]] for league in LEAGUES] + [exports["champions-league"]]
    clubs_path = args.dest / "clubs.json"
    previous = json.loads(clubs_path.read_text()) if clubs_path.exists() else None
    clubs = export_clubs(args.src, competitions[:-1], competitions[-1], previous)
    write_json(clubs_path, clubs)
    matchups_path = args.dest / "matchups.json"
    try:
        write_json(matchups_path, export_matchups(args.src, competitions[:-1], competitions[-1], read_json(matchups_path)))
    except FileNotFoundError:
        print("Matchup parameters unavailable; the What if tab keeps its previous file" if matchups_path.exists()
              else "Matchup parameters unavailable; no matchups.json yet")
    if args.history:
        fresh = [data for data in competitions if data["slug"] not in kept]
        ucl_fresh = "champions-league" not in kept
        update_history(args.dest, fresh, rated_clubs(args.src, competitions[:-1], competitions[-1]) if ucl_fresh else None,
                       clubs["league_averages"])
    for competition in competitions:
        slug = competition["slug"]
        if slug in kept or f"matches/{slug}" in kept or f"matches/{slug}" not in exports:
            continue
        publish_match_notes(args.src, args.dest, competition, exports[f"matches/{slug}"])
    previous_scorecard = read_json(args.dest / "scorecard.json") or {"competitions": {}}
    records = {}
    for competition in competitions:
        slug = competition["slug"]
        prefix = competition["code"].lower()
        if slug in kept or f"matches/{slug}" in kept or f"matches/{slug}" not in exports:
            if slug in previous_scorecard["competitions"]:
                records[slug] = previous_scorecard["competitions"][slug]
            continue
        raw = read_json(args.src / f"{prefix}_match_forecasts.json")
        frequency = raw.get("frequency_baseline")
        rows = scoring_rows(exports[f"matches/{slug}"]["matches"], raw, frequency)
        records[slug] = {"season": competition["season"], "generated_at": competition["generated_at"],
                         "frequency_baseline": frequency, **scorecard_entry(rows)}
    write_json(args.dest / "scorecard.json", {
        "generated_at": max(c["generated_at"] for c in competitions),
        "competitions": records, "all": combine_entries(list(records.values())),
    })
    index = [{key: data[key] for key in ("slug", "code", "name", "country", "season", "generated_at")} for data in competitions]
    (args.dest / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n")
    print(f"Wrote site data to {args.dest}" + (f"; kept previous data for {', '.join(kept)}" if kept else "")
          + (f"; no data yet for {', '.join(missing)}" if missing else ""))


if __name__ == "__main__":
    main()
