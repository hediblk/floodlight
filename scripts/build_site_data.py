import argparse
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import time
import unicodedata
from zoneinfo import ZoneInfo

from standing_prediction import site_history
from standing_prediction.defaults import GOAL_CALIBRATION_ARTIFACT
from standing_prediction.scorecard import combine_entries, fixture_diagnostics, scorecard_entry, scoring_rows, valid_pair
from standing_prediction.utils import AREA_LEAGUES, COUNTRY_LEAGUES, canonical_team

LEAGUES = [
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
STAKE_METRICS = ("title", "ucl", "releg", "top8", "top24")
FORECAST_FIELDS = ("p", "exp", "top", "call", "btts", "o25", "stakes", "elo")
COUNTRIES = {code: area for area, code in AREA_LEAGUES.items()}
COUNTRY_CODES = {code: short for short, code in COUNTRY_LEAGUES.items()}
DAILY_DOMESTIC_ARGS = ("--n-sim", "10000", "--no-use-odds")
DAILY_UCL_ARGS = ("--n-sim", "10000")
LONDON = ZoneInfo("Europe/London")

SHORT_NAMES = {
    "Brighton & Hove Albion FC": "Brighton", "Tottenham Hotspur FC": "Tottenham", "AFC Bournemouth": "Bournemouth",
    "Wolverhampton Wanderers FC": "Wolves", "West Ham United FC": "West Ham", "Nottingham Forest FC": "Nottingham Forest",
    "FC Bayern München": "Bayern München", "Bayer 04 Leverkusen": "Leverkusen", "1. FSV Mainz 05": "Mainz 05",
    "Borussia Dortmund": "Dortmund", "SV 07 Elversberg": "Elversberg", "TSG 1899 Hoffenheim": "Hoffenheim",
    "Borussia Mönchengladbach": "Gladbach", "FC Schalke 04": "Schalke 04", "SC Paderborn 07": "Paderborn",
    "FC St. Pauli 1910": "St. Pauli", "FC Internazionale Milano": "Inter", "Internazionale Milano": "Inter",
    "AC Milan": "Milan", "Olympique Lyonnais": "Lyon", "Olympique de Marseille": "Marseille",
    "Stade Rennais FC 1901": "Rennes", "Stade Brestois 29": "Brest", "Racing Club de Lens": "Lens",
    "RC Strasbourg Alsace": "Strasbourg", "Paris Saint-Germain FC": "Paris SG",
    "Club Atlético de Madrid": "Atlético Madrid", "Real Betis Balompié": "Real Betis",
    "Real Sociedad de Fútbol": "Real Sociedad", "RCD Espanyol de Barcelona": "Espanyol",
    "Rayo Vallecano de Madrid": "Rayo Vallecano", "RC Celta de Vigo": "Celta Vigo",
    "RC Deportivo La Coruña": "Deportivo", "Real Racing Club de Santander": "Racing Santander",
    "Sporting Clube de Portugal": "Sporting CP", "Sport Lisboa e Benfica": "Benfica", "FK Bodø/Glimt": "Bodø/Glimt",
    "Manchester United FC": "Man United", "Manchester City FC": "Man City", "Paris FC": "Paris FC",
    "Deportivo Alavés": "Alavés", "PAE AEK": "AEK Athens", "FK Shakhtar Donetsk": "Shakhtar",
    "Feyenoord Rotterdam": "Feyenoord", "LASK Linz": "LASK",
}
FEATURED_CLUBS = [81, 86, 78, 5, 4, 524, 108, 98, 109, 64, 65, 57]
AFFIXES = r"^(?:FC|AFC|CF|AC|ACF|AS|SS|SSC|US|SC|SV|RC|RCD|CA|UD|SD|OGC|AJ|ES|BC|FK|SK|ŠK|VfB|VfL|1\.)\s+|\s+(?:FC|AFC|CF|CFC|BC|OSC|SCO|AC|UD|FK|SK|KV|Calcio|\d{4}|\d{2})$"
NOTE_STREAKS = {
    "winning": (lambda gf, ga: gf > ga, "{name} have won {n} straight matches{where} in {comp}."),
    "unbeaten": (lambda gf, ga: gf >= ga, "{name} are unbeaten in {n} matches{where} in {comp}."),
    "winless": (lambda gf, ga: gf <= ga, "{name} have gone {n} matches{where} without a win in {comp}."),
    "scoring": (lambda gf, ga: gf > 0, "{name} have scored in {n} straight matches{where} in {comp}."),
    "clean_sheet": (lambda gf, ga: ga == 0, "{name} have kept {n} straight clean sheets{where} in {comp}."),
}


def short_name(name):
    if name in SHORT_NAMES:
        return SHORT_NAMES[name]
    prev = None
    while prev != name:
        prev, name = name, re.sub(AFFIXES, "", name).strip()
    return name


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()).strip("-")


def num(value, digits=2):
    return round(float(value), digits)


def _dt(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if value != value:
            return None
        dt = value.to_pydatetime() if hasattr(value, "to_pydatetime") else value
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if isinstance(value, float) and value != value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _is_missing(value):
    return value is None or value == "" or (isinstance(value, float) and value != value)


def _season_label(year):
    return f"{year}/{str(year + 1)[-2:]}"


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else None


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")


def _read_csv_rows(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _read_indexed_csv(path):
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        return {row[0]: dict(zip(header[1:], row[1:])) for row in reader if row}


def _df_records(frame):
    return frame.to_dict("records")


def _df_index_dict(frame):
    return {idx: {str(k): v for k, v in row.items()} for idx, row in frame.to_dict("index").items()}


def _source_bundle(src, prefix):
    if isinstance(src, dict):
        if prefix not in src:
            raise FileNotFoundError(prefix)
        obj = src[prefix]
        if prefix == "cl":
            return {
                "meta": obj.metadata, "summary": _df_index_dict(obj.summary),
                "probs": _df_index_dict(obj.probabilities), "bracket": obj.bracket,
                "standings": {r["team"]: r for r in _df_records(obj.inputs.standings)},
                "matches_rows": _df_records(obj.inputs.fixtures),
                "match_forecasts": obj.match_forecasts, "stakes": obj.stakes,
                "matchup_params": obj.matchup_params,
                "club_ratings": {r["team"]: r for r in _df_records(obj.club_ratings)} if obj.club_ratings is not None else None,
                "espn_xg": src.get("cl_espn_xg"),
            }
        return {
            "meta": obj.metadata, "summary": _df_index_dict(obj.summary),
            "probs": _df_index_dict(obj.probabilities),
            "standings": {r["team"]: r for r in _df_records(obj.standings)},
            "matches_rows": _df_records(obj.matches) if obj.matches is not None else [],
            "match_forecasts": obj.match_forecasts, "stakes": obj.stakes,
            "matchup_params": obj.matchup_params, "espn_xg": None,
        }
    return None


def _matches_rows(src, prefix):
    bundle = _source_bundle(src, prefix)
    return bundle["matches_rows"] if bundle is not None else _read_csv_rows(src / f"{prefix}_matches_snapshot.csv")


def team_ids(rows):
    if hasattr(rows, "to_dict"):
        rows = rows.to_dict("records")
    ids = {}
    for row in rows:
        for tcol, icol in (("homeTeam", "homeTeamId"), ("awayTeam", "awayTeamId")):
            team, tid = row.get(tcol), row.get(icol)
            if not _is_missing(team) and not _is_missing(tid) and team not in ids:
                ids[team] = int(float(tid))
    return ids


def _team_base(team_id, slug, name, full, row, now, probs_list):
    return {
        "id": team_id, "slug": slug, "name": name, "full": full,
        "position": int(float(now["position"])), "played": int(float(now["played"])),
        "points": int(float(now["points"])), "gd": int(float(now["goal_diff"])),
        "xpts": num(row["expected_points"], 1), "p10": int(float(row["points_p10"])),
        "p90": int(float(row["points_p90"])), "xpos": num(row["expected_position"]),
        "title": num(row["title_pct"]), "probs": probs_list,
    }


def _competition_envelope(slug, kind, code, name, country, meta, zones, played, remaining, teams, *, data_cutoff):
    return {
        "slug": slug, "kind": kind, "code": code, "name": name, "country": country,
        "season": _season_label(meta["season"]), "generated_at": meta["generated_at"],
        "as_of": meta.get("as_of", meta["generated_at"]), "data_cutoff": data_cutoff,
        "n_sim": meta["n_sim"], "played_fixtures": played, "remaining_fixtures": remaining,
        "zones": [{"key": k, "label": lbl, "from": a, "to": b} for k, lbl, a, b in zones],
        "teams": teams,
    }


def export_league(src, slug, code, name, country, zones):
    prefix = code.lower()
    bundle = _source_bundle(src, prefix)
    if bundle is not None:
        summary, probs, standings, ids, meta = bundle["summary"], bundle["probs"], bundle["standings"], team_ids(bundle["matches_rows"]), bundle["meta"]
    else:
        summary = _read_indexed_csv(src / f"{prefix}_summary.csv")
        probs = _read_indexed_csv(src / f"{prefix}_position_probs.csv")
        standings = {r["team"]: r for r in _read_csv_rows(src / f"{prefix}_standings_snapshot.csv")}
        ids = team_ids(_read_csv_rows(src / f"{prefix}_matches_snapshot.csv"))
        meta = json.loads((src / f"{prefix}_metadata.json").read_text())
    order = sorted(summary, key=lambda t: (float(summary[t]["expected_position"]), -float(summary[t]["expected_points"])))
    n = len(order)
    teams = []
    for team in order:
        p_row = probs[team]
        short = short_name(team)
        zone_probs = {k: num(sum(float(p_row[str(p)]) for p in range(a, b + 1))) for k, _, a, b in zones}
        teams.append({
            **_team_base(ids.get(team), slugify(short), short, team, summary[team], standings[team],
                         [num(p_row[str(p)]) for p in range(1, n + 1)]),
            **zone_probs,
        })
    return {
        **_competition_envelope(slug, "league", code, name, country, meta, zones,
                                meta["finished_fixtures"], meta["remaining_fixtures"], teams,
                                data_cutoff=meta["data_cutoff"]),
        "fixture_notes": [{
            "home": short_name(n_["home"]), "away": short_name(n_["away"]), "kickoff": n_["kickoff"],
            "reported_status": n_["reported_status"], "used_status": n_["used_status"],
            "score": n_["score"], "reason": n_["reason"],
        } for n_ in meta.get("fixture_adjustments", [])],
    }


def export_ucl(src):
    bundle = _source_bundle(src, "cl")
    if bundle is not None:
        summary, probs_map, bracket, meta = bundle["summary"], bundle["probs"], bundle["bracket"], bundle["meta"]
        standings, ids = bundle["standings"], team_ids(bundle["matches_rows"])
    else:
        forecast = json.loads((src / "cl_forecast.json").read_text())
        summary, probs_map, bracket = forecast["summary"], forecast["position_probabilities_pct"], forecast["bracket"]
        meta = json.loads((src / "cl_metadata.json").read_text())
        standings = {r["team"]: r for r in _read_csv_rows(src / "cl_standings_snapshot.csv")}
        ids = team_ids(_read_csv_rows(src / "cl_matches_snapshot.csv"))
    names = meta["data"]["display_names"]
    label = lambda key: short_name(names.get(key, key.title()))
    order = sorted(summary, key=lambda k: (float(summary[k]["expected_position"]), -float(summary[k]["expected_points"])))
    n = len(order)
    teams = [{
        "key": key,
        **_team_base(ids.get(key), slugify(label(key)), label(key), names.get(key, key), summary[key], standings[key],
                     [num(probs_map[key][str(p)]) for p in range(1, n + 1)]),
        "r16": num(summary[key]["top8_pct"]), "playoff": num(summary[key]["playoffs_pct"]),
        "out": num(summary[key]["eliminated_pct"]),
        "stages": {s: num(summary[key][f"{s}_pct"]) for s in UCL_STAGES},
    } for key in order]
    stages = {
        stage: [{
            "team1": label(t["team1"]), "team2": label(t["team2"]), "winner": label(t["winner"]),
            "team1_id": ids.get(t["team1"]), "team2_id": ids.get(t["team2"]), "winner_id": ids.get(t["winner"]),
            "advance": num(t["advance_probability"], 1), "observed": bool(t["observed"]),
        } for t in ties]
        for stage, ties in bracket["stages"].items()
    }
    val = meta["league_validation"]
    return {
        **_competition_envelope("champions-league", "ucl", "CL", "Champions League", "Europe", meta, UCL_ZONES,
                                val["finished"], val["remaining"], teams,
                                data_cutoff=meta.get("data_cutoff") or meta["as_of"]),
        "bracket": {"stages": stages, "champion": label(bracket["champion"]), "champion_id": ids.get(bracket["champion"]),
                    "note": bracket["draw_label"], "seeds": [label(t) for t in bracket.get("projected_league_order", [])[:24]]},
    }


def match_stakes(src, prefix, name=short_name):
    bundle = _source_bundle(src, prefix)
    if bundle is not None:
        raw = bundle["stakes"]
        if not raw:
            return {}
        ids = team_ids(bundle["matches_rows"])
    else:
        path = src / f"{prefix}_stakes.json"
        if not path.exists():
            return {}
        raw = json.loads(path.read_text())
        ids = team_ids(_read_csv_rows(src / f"{prefix}_matches_snapshot.csv"))
    swing = lambda e: max(max(v for v in vals if v is not None) - min(v for v in vals if v is not None)
                          for k, vals in e.items() if k in STAKE_METRICS)
    return {f["id"]: {"n": f["n"], "teams": sorted(
        [{"id": ids.get(t), "name": name(t), **e} for t, e in f["teams"].items()], key=swing, reverse=True)}
        for f in raw["fixtures"]}


def _match_forecasts_payload(src, prefix):
    bundle = _source_bundle(src, prefix)
    if bundle is not None:
        if bundle["match_forecasts"] is None:
            raise FileNotFoundError(f"{prefix}_match_forecasts")
        return bundle["match_forecasts"], bundle["espn_xg"] or {"matches": {}}
    return json.loads((src / f"{prefix}_match_forecasts.json").read_text()), read_json(src / f"{prefix}_espn_xg.json") or {"matches": {}}


def export_matches(src, slug, prefix, receipts=None, previous=None):
    data, espn_xg = _match_forecasts_payload(src, prefix)
    display = data.get("display_names", {})
    name = lambda team: short_name(display.get(team, team))
    stakes = match_stakes(src, prefix, name)
    matches, retained_xg = [], 0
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
                row.update(xg=[num(match["espn_home_xg"]), num(match["espn_away_xg"])], xg_source="espn")
        elif match["status"] == "FINISHED" and str(match["id"]) in espn_xg["matches"]:
            row.update(xg=espn_xg["matches"][str(match["id"])]["xg"], xg_source="espn")
        saved = (previous or {}).get(match["id"], {})
        ident = ("kickoff", "status", "home_id", "away_id", "home", "away", "score")
        if (row["status"] == "FINISHED" and "xg" not in row and valid_pair(saved.get("xg")) and any(saved["xg"])
                and all(row.get(k) == saved.get(k) for k in ident)):
            row.update({k: saved[k] for k in ("xg", "xg_source") if k in saved})
            retained_xg += 1
        if "p_home" in match:
            row.update({
                "p": [num(match[k], 4) for k in ("p_home", "p_draw", "p_away")],
                "exp": [num(match["exp_home_goals"]), num(match["exp_away_goals"])],
                "top": [[h, a, num(p, 4)] for h, a, p in match["scorelines"]],
                "btts": num(match["btts"], 3), "o25": num(match["over_2_5"], 3), "at": match["forecast_at"],
            })
            if "elo" in match:
                row["elo"] = [num(p, 6) for p in match["elo"]]
            if "pick_score" in match:
                h, a, p = match["pick_score"]
                row["call"] = [h, a, num(p, 4)]
            if "p_score" in match:
                row["p_score"] = num(match["p_score"], 4)
        if match["status"] != "FINISHED" and match["id"] in stakes:
            row["stakes"] = stakes[match["id"]]
        receipt = (receipts or {}).get(str(match["id"]))
        if match["status"] == "FINISHED" and receipt:
            for k in (*FORECAST_FIELDS, "p_score"):
                row.pop(k, None)
            row.update({k: receipt[k] for k in FORECAST_FIELDS if k in receipt})
            row.update(at=receipt["generated_at"], published=True)
            for h, a, p in [*receipt["top"], *([receipt["call"]] if "call" in receipt else [])]:
                if row["score"] == [h, a]:
                    row["p_score"] = p
                    break
        row.update(fixture_diagnostics(row, match))
        matches.append(row)
    matches.sort(key=lambda r: (r["kickoff"] or "", r["id"]))
    if retained_xg:
        print(f"WARNING: {slug}: retained published xG for {retained_xg} fixtures missing fresh xG.")
    rule = "Finished fixtures use published forecasts saved before kickoff where available; otherwise reconstructed forecasts as of 00:00 UTC on match day, from results before then."
    return {"slug": slug, "generated_at": data["generated_at"], "rule": rule, "matches": matches}


def cached_note_content(url, cache_dir, params=None):
    public = {k: v for k, v in (params or {}).items() if k.lower() not in {"apikey", "api_key", "token"}}
    key = hashlib.sha256(json.dumps([url, public], sort_keys=True).encode()).hexdigest()
    try:
        content = json.loads((Path(cache_dir) / f"{key}.json").read_text(encoding="utf-8"))["content"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return content if isinstance(content, str) else None


def note_id(value):
    if _is_missing(value):
        return None
    try:
        return str(int(float(value)))
    except (TypeError, ValueError):
        return str(value)


def note_result(row, season, *, display_home=None, display_away=None, home_key=None, away_key=None, forecast=None, current=False):
    kickoff = _dt(row.get("utcDate"))
    hg, ag = row["score"] if current and row.get("score") else (row.get("homeGoals"), row.get("awayGoals"))
    if kickoff is None or _is_missing(hg) or _is_missing(ag) or (current and row.get("status") != "FINISHED"):
        return None
    home, away = str(row["homeTeam"]), str(row["awayTeam"])
    available = _dt(row.get("available_at"))
    if available is None:
        available = kickoff + timedelta(hours=3)
        if not current:
            local = kickoff.astimezone(LONDON)
            if local.hour == 0 and local.minute == 0:
                available = (local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).astimezone(timezone.utc)
    neutral = row.get("neutral", False)
    return {
        "kickoff": kickoff, "available_at": available, "season": int(season),
        "home": display_home or short_name(home), "away": display_away or short_name(away),
        "home_key": home_key if home_key is not None else canonical_team(home),
        "away_key": away_key if away_key is not None else canonical_team(away),
        "hg": int(float(hg)), "ag": int(float(ag)), "p": (forecast or {}).get("p"),
        "forecast_at": (forecast or {}).get("at"), "published": bool((forecast or {}).get("published")),
        "neutral": False if _is_missing(neutral) else (neutral.lower() == "true" if isinstance(neutral, str) else bool(neutral)),
    }


def note_results(src, competition, match_file):
    season, prefix = int(competition["season"].split("/")[0]), competition["code"].lower()
    exported = {str(m["id"]): m for m in match_file["matches"]}
    results, years, identities, team_keys = [], [season], {}, {}
    for team in competition["teams"]:
        key = canonical_team(team.get("key") or team.get("full") or team["name"])
        for k in (note_id(team.get("id")), team["name"], team.get("full")):
            if k:
                team_keys[k] = key
    for f in match_file["matches"]:
        hk = team_keys.get(note_id(f.get("home_id"))) or team_keys.get(f["home"])
        ak = team_keys.get(note_id(f.get("away_id"))) or team_keys.get(f["away"])
        if hk and ak:
            identities[note_id(f["id"])] = (hk, ak)
    for row in _matches_rows(src, prefix):
        fid = note_id(row.get("id"))
        fc, keys = exported.get(fid, {}), identities.get(fid, (None, None))
        if item := note_result(row, season, display_home=fc.get("home"), display_away=fc.get("away"),
                               home_key=keys[0], away_key=keys[1], forecast=fc, current=True):
            results.append(item)
    if competition["kind"] == "league":
        import pandas as pd
        from standing_prediction.odds import COMPETITION_TO_FOOTBALL_DATA_UK_LEAGUE, FOOTBALL_DATA_UK_BASE, _football_data_matches, _football_data_uk_season_code
        lg = COMPETITION_TO_FOOTBALL_DATA_UK_LEAGUE.get(competition["code"])
        hist_spec = [(yr, f"{FOOTBALL_DATA_UK_BASE}/{_football_data_uk_season_code(yr)}/{lg}.csv", ".cache/football-data-uk", None,
                      lambda txt, _y: _football_data_matches(pd.read_csv(io.StringIO(txt))).to_dict("records"))
                     for yr in range(season - 8, season)]
        label = competition["slug"]
    else:
        from champions_league.data import matches_from_api
        from standing_prediction.data import BASE_URL
        hist_spec = [(yr, f"{BASE_URL}/competitions/CL/matches", ".cache/football-data", {"season": yr},
                      lambda txt, y: matches_from_api(json.loads(txt)["matches"], season=y).to_dict("records"))
                     for yr in range(max(2023, season - 2), season)]
        label = "Champions League"
    for yr, url, cdir, params, parse in hist_spec:
        content = cached_note_content(url, cdir, params)
        if content is None:
            print(f"Match notes: {label} history {yr} unavailable (no local cache)")
            continue
        try:
            for row in parse(content, yr):
                if item := note_result(row, yr):
                    results.append(item)
            years.append(yr)
        except Exception as exc:
            print(f"Match notes: {label} history {yr} unavailable ({type(exc).__name__})")
    return sorted(results, key=lambda r: (r["kickoff"], r["home_key"], r["away_key"])), sorted(set(years)), identities


def _streak(results, team, scope, pred):
    length = 0
    for r in reversed(results):
        if team not in (r["home_key"], r["away_key"]):
            continue
        if (scope == "home" and r["home_key"] != team) or (scope == "away" and r["away_key"] != team):
            continue
        gf, ga = (r["hg"], r["ag"]) if r["home_key"] == team else (r["ag"], r["hg"])
        if not pred(gf, ga):
            break
        length += 1
    return length


def _actual_prob(row):
    fc_at = _dt(row.get("forecast_at"))
    if not row.get("p") or fc_at is None or fc_at >= row["kickoff"]:
        return None
    return float(row["p"][0 if row["hg"] > row["ag"] else 2 if row["hg"] < row["ag"] else 1])


def _rec_text(row):
    return f"{row['home']} {row['hg']}–{row['ag']} {row['away']}"


def fixture_note_data(fixture, results, season, coverage_seasons, competition_name, identities):
    kickoff = _dt(fixture["kickoff"])
    identity = identities.get(note_id(fixture["id"]))
    if identity is None:
        return {"pre": [], "post": [], "meetings": []}
    home_key, away_key = identity
    start = season
    if season in set(coverage_seasons):
        while start - 1 in set(coverage_seasons):
            start -= 1
        covered = set(range(start, season + 1))
    else:
        covered = set()
    comp_phrase = {"Premier League": "the Premier League", "Bundesliga": "the Bundesliga",
                   "Champions League": "the Champions League"}.get(competition_name, competition_name)
    all_before = [r for r in results if r["kickoff"] < kickoff and r["available_at"] < kickoff]
    before = [r for r in all_before if r["season"] in covered]
    meetings = sorted((r for r in all_before if {r["home_key"], r["away_key"]} == {home_key, away_key}),
                      key=lambda r: r["kickoff"], reverse=True)[:6]
    sides = [("home", fixture["home"], home_key, "home"), ("away", fixture["away"], away_key, "away")]
    pre, post = {"home": [], "away": []}, {"home": [], "away": []}
    add = lambda target, side, kind, rank, txt: target[side].append((rank, kind, txt))

    for side, name, team, vscope in sides:
        for scope in ("overall", vscope):
            where = " at home" if scope == "home" else " away" if scope == "away" else ""
            for kind, (pred, tmpl) in NOTE_STREAKS.items():
                n = _streak(before, team, scope, pred)
                if n >= 5:
                    add(pre, side, kind, n, tmpl.format(name=name, n=n, where=where, comp=comp_phrase))

    if len(meetings) >= 3:
        hw = sum(r["hg"] > r["ag"] if r["home_key"] == home_key else r["ag"] > r["hg"] for r in meetings)
        aw = sum(r["hg"] > r["ag"] if r["home_key"] == away_key else r["ag"] > r["hg"] for r in meetings)
        add(pre, "home", "head_to_head", len(meetings),
            f"Among our last {len(meetings)} recorded meetings, {fixture['home']} have won {hw}, {fixture['away']} {aw}; {len(meetings) - hw - aw} were drawn.")

    season_rows = [r for r in before if r["season"] == season]
    biggest_win = max((r for r in season_rows if r["hg"] != r["ag"]), key=lambda r: abs(r["hg"] - r["ag"]), default=None)
    most_goals = max(season_rows, key=lambda r: r["hg"] + r["ag"], default=None)
    upsets = [(p, r) for r in season_rows if (p := _actual_prob(r)) is not None]
    biggest_upset = min(upsets, key=lambda x: x[0], default=None)
    for side, name, team, _ in sides:
        if biggest_win and team in (biggest_win["home_key"], biggest_win["away_key"]):
            winner = biggest_win["home"] if biggest_win["hg"] > biggest_win["ag"] else biggest_win["away"]
            if canonical_team(winner) == team:
                add(pre, side, "record", abs(biggest_win["hg"] - biggest_win["ag"]),
                    f"{name}'s biggest win in {comp_phrase} this season is {_rec_text(biggest_win)}.")
        if most_goals and team in (most_goals["home_key"], most_goals["away_key"]):
            tot = most_goals["hg"] + most_goals["ag"]
            add(pre, side, "record", tot,
                f"{name} featured in one of the highest-scoring {competition_name} matches this season: {_rec_text(most_goals)} ({tot} goals).")
        if biggest_upset and team in (biggest_upset[1]["home_key"], biggest_upset[1]["away_key"]):
            chance, res = biggest_upset
            orig = "published forecast" if res.get("published") else "reconstructed forecast"
            add(pre, side, "upset", round((1 - chance) * 1000),
                f"{name} featured in the biggest upset in {comp_phrase} this season: {_rec_text(res)} (the {orig} gave the result {chance:.1%}).")

    score = fixture.get("score")
    if score and fixture.get("status") == "FINISHED":
        focal = {"kickoff": kickoff, "available_at": kickoff + timedelta(hours=3), "season": season,
                 "home": fixture["home"], "away": fixture["away"], "home_key": home_key, "away_key": away_key,
                 "hg": int(score[0]), "ag": int(score[1]), "p": fixture.get("p"), "forecast_at": fixture.get("at"),
                 "published": bool(fixture.get("published"))}
        after = [*before, focal]
        for side, name, team, vscope in sides:
            cf, ca = (focal["hg"], focal["ag"]) if team == home_key else (focal["ag"], focal["hg"])
            for scope in ("overall", vscope):
                where = " at home" if scope == "home" else " away" if scope == "away" else ""
                for kind, (pred, _) in NOTE_STREAKS.items():
                    prior_n = _streak(before, team, scope, pred)
                    lbl = "clean-sheet" if kind == "clean_sheet" else kind
                    if pred(cf, ca):
                        n = _streak(after, team, scope, pred)
                        if n >= 5 and n > prior_n:
                            add(post, side, kind, n, f"{name}'s {n - 1}-match {lbl} run was extended to {n}{where}.")
                    elif prior_n >= 5:
                        add(post, side, kind, prior_n, f"{name}'s {prior_n}-match {lbl} run ended{where}.")
        winner_key = home_key if score[0] > score[1] else away_key if score[1] > score[0] else None
        if winner_key is not None and not fixture.get("neutral"):
            wside = "home" if winner_key == home_key else "away"
            ground = sorted((r for r in before if r["home_key"] == home_key and r["away_key"] == away_key and not r.get("neutral", False)),
                            key=lambda r: r["kickoff"])
            last_win = next((r for r in reversed(ground) if (r["hg"] > r["ag"] if wside == "home" else r["ag"] > r["hg"])), None)
            since_yr = last_win["season"] if last_win else ground[0]["season"] if ground else season
            gap = season - since_yr
            if gap >= 3 and all(y in covered for y in range(since_yr + 1, season)) and (last_win is None or any(r["kickoff"] > last_win["kickoff"] for r in ground)):
                rec = " in our records" if last_win is None else ""
                since = _season_label(since_yr)
                txt = (f"First home win for {fixture['home']} over {fixture['away']}{rec} since {since}." if wside == "home"
                       else f"First {fixture['away']} win at {fixture['home']}{rec} since {since}.")
                add(post, wside, "head_to_head", gap, txt)
        margin, tot = abs(score[0] - score[1]), sum(score)
        res_txt = _rec_text(focal)
        oside = "home" if score[0] >= score[1] else "away"
        if margin > max((abs(r["hg"] - r["ag"]) for r in season_rows if r["hg"] != r["ag"]), default=0):
            add(post, oside, "record", margin, f"New biggest win in {comp_phrase} this season: {res_txt} ({margin} goals).")
        if tot > max((r["hg"] + r["ag"] for r in season_rows), default=-1):
            for side, _, _, _ in sides:
                add(post, side, "record", tot, f"Highest-scoring {competition_name} match this season: {res_txt} ({tot} goals).")
        chance = _actual_prob(focal)
        if chance is not None and chance < min((p for p, _ in upsets), default=float("inf")):
            orig = "published forecast" if focal["published"] else "reconstructed forecast"
            for side in ("home", "away") if score[0] == score[1] else (oside,):
                add(post, side, "upset", round((1 - chance) * 1000),
                    f"Biggest upset in {comp_phrase} this season: {res_txt} (the {orig} gave the result {chance:.1%}).")

    def selected(target):
        chosen, seen = [], set()
        for side in ("home", "away"):
            cnt = 0
            for note in sorted(target[side], key=lambda x: (-x[0], x[1], x[2])):
                if note[2] not in seen:
                    seen.add(note[2])
                    chosen.append(note)
                    cnt += 1
                    if cnt == 4:
                        break
        return [{"kind": k, "text": t} for _, k, t in sorted(chosen, key=lambda x: (-x[0], x[1], x[2]))]

    return {
        "pre": selected(pre), "post": selected(post),
        "meetings": [{"date": r["kickoff"].date().isoformat(), "venue": r["home"], "home": r["home"], "away": r["away"],
                      "score": [r["hg"], r["ag"]]} for r in meetings],
    }


def export_match_notes(src, competition, match_file):
    results, seasons, identities = note_results(src, competition, match_file)
    as_of = _dt(competition["as_of"])
    season = int(competition["season"].split("/")[0])
    fixtures = {
        str(f["id"]): fixture_note_data(f, results, season, seasons, competition["name"], identities)
        for f in match_file["matches"]
        if (ko := _dt(f.get("kickoff"))) is not None and as_of - timedelta(days=14) <= ko <= as_of + timedelta(days=14)
    }
    return {"generated_at": competition["generated_at"], "as_of": competition["as_of"],
            "first_season": _season_label(seasons[0]), "seasons": [_season_label(y) for y in seasons], "fixtures": fixtures}


def _ratings_table(src):
    if isinstance(src, dict):
        if "cl" not in src or src["cl"].club_ratings is None:
            return None, {}
        return {r["team"]: r for r in _df_records(src["cl"].club_ratings)}, src["cl"].metadata
    path = src / "cl_club_ratings.csv"
    if not path.exists():
        return None, {}
    return {r["team"]: r for r in _read_csv_rows(path)}, read_json(src / "cl_metadata.json") or {}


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
    ratings, meta = _ratings_table(src)
    if ratings is None:
        if previous is None:
            raise FileNotFoundError("cl_club_ratings.csv")
        print("Club ratings unavailable; kept the previous file")
        return previous
    earlier = {c["id"]: c for c in (previous or {}).get("clubs", [])}
    in_ucl = {t["id"] for t in ucl["teams"]}
    clubs, missing = [], []
    for league in leagues:
        for team in league["teams"]:
            key = canonical_team(team["full"])
            if key not in ratings:
                missing.append(team["name"])
                if team["id"] in earlier:
                    clubs.append(earlier[team["id"]])
            else:
                clubs.append(club_entry(team, ratings[key], league["slug"], team["id"] in in_ucl))
    domestic = {t["id"] for lg in leagues for t in lg["teams"]}
    for team in ucl["teams"]:
        if team["id"] in domestic:
            continue
        if team["key"] not in ratings:
            missing.append(team["name"])
            if team["id"] in earlier:
                clubs.append(earlier[team["id"]])
            continue
        row = ratings[team["key"]]
        code = str(row["league"])
        country = COUNTRIES.get(code, code.removeprefix("country:"))
        clubs.append({**club_entry(team, row, None, True), "country": country,
                      "country_code": COUNTRY_CODES.get(code, country[:3].upper()), "league_rank": None})
    for field in ("rating", "attack", "defense"):
        for rank, club in enumerate(sorted(clubs, key=lambda c: -c[field]), 1):
            club[f"{field}_rank"] = rank
    for lg in leagues:
        for rank, club in enumerate(sorted((c for c in clubs if c["league"] == lg["slug"]), key=lambda c: -c["rating"]), 1):
            club["league_rank"] = rank
    clubs.sort(key=lambda c: c["rating_rank"])
    if missing:
        print(f"No European-scale rating for {', '.join(missing)}; kept previous entries where available")
    start = meta.get("data_start")
    window = {"window": {"from": start[:10], "to": ucl["data_cutoff"][:10]}} if start else {}
    avgs = {lg["slug"]: num(sum(c["rating"] for c in clubs if c["league"] == lg["slug"])
                            / max(1, sum(c["league"] == lg["slug"] for c in clubs)), 1) for lg in leagues}
    return {
        "generated_at": ucl["generated_at"], "season": ucl["season"],
        "scale": {"reference": "average European top-flight club", "clubs": len(ratings),
                  "leagues": len({str(r["league"]) for r in ratings.values() if not _is_missing(r["league"])})},
        "league_averages": avgs, **window,
        "featured": [cid for cid in FEATURED_CLUBS if any(c["id"] == cid for c in clubs)],
        "clubs": clubs,
    }


def export_matchups(src, leagues, ucl, previous=None):
    europe = {canonical_team(t["full"]): t["slug"] for lg in leagues for t in lg["teams"]}
    europe.update({t["key"]: t["slug"] for t in ucl["teams"] if t["key"] not in europe})
    sources = [("europe", "cl", europe)] + [(lg["slug"], lg["code"].lower(), {t["full"]: t["slug"] for t in lg["teams"]}) for lg in leagues]
    kept, engines = (previous or {}).get("engines", {}), {}
    for name, prefix, slugs in sources:
        if isinstance(src, dict):
            raw = src[prefix].matchup_params if prefix in src else None
        else:
            raw = read_json(src / f"{prefix}_matchup_params.json")
        if raw is None:
            if name in kept:
                legacy = {"goal_calibration": previous["goal_calibration"]} if "goal_calibration" in previous else {}
                engines[name] = {**legacy, **kept[name]}
                print(f"Matchup parameters for {name} unavailable; kept the previous block")
            continue
        fields = ("home", "away", "team1", "team2", "second_home")
        ref = [{**case, **{f: slugs[case[f]] for f in fields if f in case}} for case in raw["reference"]
               if all(case[f] in slugs for f in fields if f in case)]
        engines[name] = {
            **{k: raw[k] for k in ("generated_at", "as_of", "max_goals", "rate_bounds", "intercept", "home_advantage", "rho", "elo", "weights")},
            **{k: raw[k] for k in ("goal_shape", "goal_calibration") if k in raw},
            "clubs": {slugs[t]: v for t, v in raw["teams"].items() if t in slugs}, "reference": ref,
        }
    if "europe" not in engines:
        raise FileNotFoundError("cl_matchup_params.json")
    return {"generated_at": max(e["generated_at"] for e in engines.values()),
            "goal_calibration": GOAL_CALIBRATION_ARTIFACT.get("markets", {}), "engines": engines}


def rated_clubs(src, leagues, ucl):
    ratings, _ = _ratings_table(src)
    if ratings is None:
        return None
    keys = {t["id"]: canonical_team(t["full"]) for lg in leagues for t in lg["teams"]}
    keys.update({t["id"]: t["key"] for t in ucl["teams"] if t["id"] not in keys})
    return {cid: (float(ratings[k]["rating"]), float(ratings[k]["attack_rating"]), float(ratings[k]["defense_rating"]))
            for cid, k in keys.items() if cid is not None and k in ratings}


def history_path(dest, data, name):
    return dest / "history" / site_history.season_key(data["season"]) / f"{name}.json"


def publish_matches(src, dest, competition, prefix):
    slug = competition["slug"]
    path = history_path(dest, competition, f"forecasts/{slug}")
    history = read_json(path) or {"slug": slug, "season": competition["season"], "fixtures": {}}
    receipts = history["fixtures"]
    prev = {r["id"]: r for r in (read_json(dest / "matches" / f"{slug}.json") or {"matches": []})["matches"]}
    data = export_matches(src, slug, prefix, receipts, prev)
    now, generated, changed = datetime.now(timezone.utc), _dt(competition["generated_at"]), False
    for match in data["matches"]:
        old = prev.get(match["id"], {})
        if (match["status"] == old.get("status") == "FINISHED" and match["kickoff"] != old["kickoff"]
                and all(match[k] is not None and match[k] == old.get(k) for k in ("home_id", "away_id"))):
            dpath = dest / "match" / competition["season"][:4] / slug / f"{match['id']}.json"
            detail = read_json(dpath)
            if detail and (detail["id"], detail["competition"], detail["kickoff"]) == (match["id"], slug, old["kickoff"]):
                detail["kickoff"] = match["kickoff"]
                write_json(dpath, detail)
        saved = receipts.get(str(match["id"]))
        if saved and _dt(saved["kickoff"]) <= now:
            continue
        if match["status"] == "FINISHED" or "p" not in match or _dt(match["kickoff"]) <= max(now, generated):
            continue
        receipt = {"kickoff": match["kickoff"], "generated_at": competition["generated_at"],
                   **{k: match[k] for k in FORECAST_FIELDS if k in match}}
        if receipt != saved:
            receipts[str(match["id"])] = receipt
            changed = True
    if changed:
        write_json(path, history)
    return data


def update_history(dest, competitions, ratings=None, leagues=None):
    for data in competitions:
        path = history_path(dest, data, data["slug"])
        try:
            write_json(path, site_history.add_point(read_json(path), data, data["as_of"][:10]))
        except ValueError as exc:
            print(f"History unchanged: {exc}")
    ucl = next((d for d in competitions if d["kind"] == "ucl"), None)
    if ratings and ucl:
        path = history_path(dest, ucl, "clubs")
        hist, added = site_history.freeze_week(read_json(path), ratings, as_of=ucl["as_of"], season=ucl["season"], cutoff=ucl["data_cutoff"])
        if added:
            write_json(path, hist)
            print(f"Froze the club ranking for the week of {hist['weeks'][-1]['date']}")
        path = history_path(dest, ucl, f"ratings/{site_history.run_month(ucl['as_of'])}")
        hist, added = site_history.add_run(read_json(path), ratings, as_of=ucl["as_of"], season=ucl["season"], cutoff=ucl["data_cutoff"], leagues=leagues)
        if added:
            write_json(path, hist)


def _warn(msg):
    print(f"::warning::{msg}" if os.environ.get("GITHUB_ACTIONS") else f"WARNING: {msg}", file=sys.stderr if not os.environ.get("GITHUB_ACTIONS") else sys.stdout)


def run_refresh_forecasts(n_sim, pause=True):
    from dotenv import load_dotenv
    from champions_league.cli import run_forecast
    from standing_prediction.predict_positions import run_prediction
    load_dotenv()
    bundle, failed = {}, []
    for _, code, *_ in LEAGUES:
        print(f"== {code}", flush=True)
        try:
            bundle[code.lower()] = run_prediction(competition=code, n_sim=n_sim, use_odds=False, write_files=False)
        except Exception as exc:
            print(f"{code} failed: {exc}", file=sys.stderr)
            failed.append(code)
        if pause:
            time.sleep(15)
    print("== UCL", flush=True)
    if pause:
        time.sleep(45)
    try:
        bundle["cl"] = run_forecast(n_sim=n_sim, write_files=False)
    except Exception as exc:
        print(f"UCL failed: {exc}", file=sys.stderr)
        failed.append("UCL")
    if failed:
        _warn(f"Forecast failed for {' '.join(failed)}; the site keeps their previous data.")
    for pfx, res in sorted(bundle.items()):
        cov = (res.metadata.get("xg_coverage") or {}).get(str(res.metadata.get("season"))) or {}
        if cov.get("stale"):
            _warn(f"{pfx.upper()}: {cov['stale']} finished matches have no xG from Understat or ESPN.")
    if len(failed) == 6:
        raise SystemExit(1)
    if "cl" in bundle and bundle["cl"].match_forecasts:
        try:
            from fetch_events import fetch_ucl_xg
            bundle["cl_espn_xg"] = fetch_ucl_xg(bundle["cl"].match_forecasts, Path(".cache/espn/ucl-xg"), short_name=short_name)
        except Exception as exc:
            _warn(f"ESPN Champions League xG failed ({exc}); forecasts are still published.")
    return bundle


def build_site(src, dest, *, history=True):
    dest.mkdir(parents=True, exist_ok=True)
    jobs = [(lg[0], lambda lg=lg: export_league(src, *lg)) for lg in LEAGUES]
    jobs.append(("champions-league", lambda: export_ucl(src)))
    jobs += [(f"matches/{lg[0]}", lambda lg=lg: publish_matches(src, dest, exports[lg[0]], lg[1].lower())) for lg in LEAGUES]
    jobs.append(("matches/champions-league", lambda: publish_matches(src, dest, exports["champions-league"], "cl")))
    exports, kept, missing = {}, [], []
    for slug, fn in jobs:
        path = dest / f"{slug}.json"
        try:
            if slug.startswith("matches/") and slug.split("/")[1] in kept:
                raise FileNotFoundError(slug)
            data = fn()
        except FileNotFoundError:
            if path.exists():
                data = json.loads(path.read_text())
                kept.append(slug)
            elif slug.startswith("matches/"):
                missing.append(slug)
                continue
            else:
                raise
        else:
            write_json(path, data)
        exports[slug] = data
    competitions = [exports[lg[0]] for lg in LEAGUES] + [exports["champions-league"]]
    clubs_path = dest / "clubs.json"
    clubs = export_clubs(src, competitions[:-1], competitions[-1], read_json(clubs_path))
    write_json(clubs_path, clubs)
    matchups_path = dest / "matchups.json"
    try:
        write_json(matchups_path, export_matchups(src, competitions[:-1], competitions[-1], read_json(matchups_path)))
    except FileNotFoundError:
        print("Matchup parameters unavailable; the What if tab keeps its previous file" if matchups_path.exists()
              else "Matchup parameters unavailable; no matchups.json yet")
    fresh_slugs = [c["slug"] for c in competitions if c["slug"] not in kept]
    if history:
        fresh = [c for c in competitions if c["slug"] not in kept]
        update_history(dest, fresh, rated_clubs(src, competitions[:-1], competitions[-1]) if "champions-league" not in kept else None, clubs["league_averages"])
    prev_sc = read_json(dest / "scorecard.json") or {"competitions": {}}
    records = {}
    for comp in competitions:
        slug, pfx = comp["slug"], comp["code"].lower()
        if slug in kept or f"matches/{slug}" in kept or f"matches/{slug}" not in exports:
            if slug in prev_sc["competitions"]:
                records[slug] = prev_sc["competitions"][slug]
            continue
        notes_path = dest / "notes" / f"{slug}.json"
        try:
            write_json(notes_path, export_match_notes(src, comp, exports[f"matches/{slug}"]))
        except Exception as exc:
            notes_path.unlink(missing_ok=True)
            print(f"Match notes unavailable for {slug} ({type(exc).__name__}); omitted for this refresh")
        raw, _ = _match_forecasts_payload(src, pfx)
        freq = raw.get("frequency_baseline")
        records[slug] = {"season": comp["season"], "generated_at": comp["generated_at"], "frequency_baseline": freq,
                         **scorecard_entry(scoring_rows(exports[f"matches/{slug}"]["matches"], raw, freq))}
    write_json(dest / "scorecard.json", {
        "generated_at": max(c["generated_at"] for c in competitions),
        "competitions": records, "all": combine_entries(list(records.values())),
    })
    index = [{k: d[k] for k in ("slug", "code", "name", "country", "season", "generated_at")} for d in competitions]
    (dest / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n")
    print(f"Wrote site data to {dest}" + (f"; kept previous data for {', '.join(kept)}" if kept else "")
          + (f"; no data yet for {', '.join(missing)}" if missing else ""))
    return fresh_slugs


def main(argv=None):
    parser = argparse.ArgumentParser(description="Export forecasts into the static site JSON (from disk or in-process --refresh).")
    parser.add_argument("--src", type=Path, default=Path("out/site"))
    parser.add_argument("--dest", type=Path, default=Path("site/data"))
    parser.add_argument("--refresh", action="store_true", help="Run all forecasts in-process without writing intermediate files")
    parser.add_argument("--n-sim", type=int, default=10000)
    parser.add_argument("--fresh-out", type=Path, help="Optional file to write space-separated refreshed competition slugs")
    parser.add_argument("--history", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)
    src = run_refresh_forecasts(args.n_sim) if args.refresh else args.src
    fresh = build_site(src, args.dest, history=args.history)
    if args.fresh_out:
        args.fresh_out.write_text(" ".join(fresh) + "\n")


if __name__ == "__main__":
    main()
