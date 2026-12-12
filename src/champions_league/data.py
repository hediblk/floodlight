from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from html import unescape
import io
import json
import logging
from pathlib import Path
import re

import pandas as pd
from dotenv import load_dotenv

from standing_prediction.data import FootballDataClient, STANDING_COLUMNS, fetch_standings, standings_from_matches
from standing_prediction.odds import fetch_football_data_uk_matches
from standing_prediction.scorecard import frequency_baseline
from standing_prediction.utils import AREA_LEAGUES, COUNTRY_LEAGUES, cache_max_age, cached_get, canonical_team, digest, normalize_team
from standing_prediction.xg import load_season_xg

LOG = logging.getLogger(__name__)
EUROPE_COMMIT = "0bf83f88e8feb22904c5f9d93c6407574c1347e0"
EURO_CUPS_COMMIT = "abfaeddc2ee3d14f99ecc163c9ddb46cb4d67cef"
CSV_LEAGUES = {"PL": "E0", "PD": "SP1", "BL1": "D1", "SA": "I1", "FL1": "F1",
               "SC0": "SC0", "P1": "P1", "N1": "N1", "B1": "B1", "T1": "T1", "G1": "G1"}
SOURCE_COLUMNS = ["utcDate", "homeTeam", "awayTeam", "homeGoals", "awayGoals"]
EUROPEAN_COMPETITIONS = {"CL", "EL", "ECL"}
DEFAULT_EUROPEAN_HISTORY = "openfootball"
EUROPEAN_HISTORY_OPTIONS = ("none", "openfootball", "both")
RELOCATED_VENUES = {
    2023: "Volksparkstadion, Hamburg", 2024: "Veltins-Arena, Gelsenkirchen",
    2025: "Stadion Miejski, Kraków", 2026: "Stamford Bridge, London",
}
PERIODS = ["fullTime", "regularTime", "extraTime", "penalties"]


@dataclass
class UCLInputs:
    fixtures: pd.DataFrame
    standings: pd.DataFrame
    history: pd.DataFrame
    team_leagues: dict
    coverage: pd.DataFrame
    metadata: dict


def _get_source(url, *, season=None, cache=True, params=None, pinned=False):
    return cached_get(url, params=params, cache_dir=".cache/ucl-sources" if cache else None,
                      max_age=None if pinned else cache_max_age(season))


def _text(html_str):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", html_str)).split())


def _frame(rows, *, source, season, league=None, date_only=False):
    out = pd.DataFrame(rows) if rows else pd.DataFrame(columns=SOURCE_COLUMNS)
    out["utcDate"] = pd.to_datetime(out["utcDate"], utc=True, errors="coerce")
    out["available_at"] = (out["utcDate"].dt.normalize() + pd.Timedelta(days=1)) if date_only else out["utcDate"] + pd.Timedelta(hours=3)
    for col in ("homeGoals", "awayGoals"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=SOURCE_COLUMNS).copy()
    out["season"], out["source"], out["neutral"], out["competition"] = season, source, out.get("neutral", False), league
    if league:
        out["homeLeague"] = out["awayLeague"] = league
    out.attrs["source"] = source
    out.attrs["latest"] = out["utcDate"].max().isoformat() if not out.empty else None
    return out.reset_index(drop=True)


def csv_matches(league, season, *, cache=True):
    if league in CSV_LEAGUES:
        out = fetch_football_data_uk_matches(league_code=CSV_LEAGUES[league], season_start_year=season, use_cache=cache)
        url = f"https://www.football-data.co.uk/mmz4281/{season % 100:02d}{(season + 1) % 100:02d}/{CSV_LEAGUES[league]}.csv"
    else:
        url = f"https://www.football-data.co.uk/new/{league}.csv"
        data = pd.read_csv(io.StringIO(_get_source(url, season=season, cache=cache)))
        wanted = str(season) if league == "NOR" else f"{season}/{season + 1}"
        out = data[data["Season"].astype(str).eq(wanted)].rename(
            columns={"Home": "homeTeam", "Away": "awayTeam", "HG": "homeGoals", "AG": "awayGoals"}).copy()
        out["utcDate"] = pd.to_datetime(out["Date"], format="mixed", dayfirst=True, utc=True, errors="coerce")
    return _frame(out.to_dict("records"), source=url, season=season, league=league, date_only=True)


def football_txt(content, *, season, source, competition, domestic_league=None):
    rows, date, year, final = [], None, season, False
    months = dict(zip("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), range(1, 13)))
    for line in content.splitlines():
        if line.lstrip().startswith("▪"):
            final = bool(re.search(r"\bFinal\b", line, flags=re.I))
        if stamp := re.match(r"\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+(\w{3})\s+(\d{1,2})(?:\s+(20\d{2}))?\s*$", line):
            month = months[stamp[1]]
            year = int(stamp[3]) if stamp[3] else (season if month >= 7 else season + 1)
            date = pd.Timestamp(year=year, month=month, day=int(stamp[2]), tz="UTC")
            continue
        if date is None:
            continue
        value = re.sub(r"^\s*(?:\d{1,2}:\d{2}\s+)?", "", line)
        if domestic_league:
            if m := re.match(r"(.+?)\s{2,}(\d+)-(\d+)(?:\s+\([^)]*\))?\s{2,}(.+?)\s*$", value):
                home, hg, ag, away = m.groups()
            elif m := re.match(r"(.+?)\s+v\s+(.+?)\s{2,}(\d+)-(\d+)", value):
                home, away, hg, ag = m.groups()
            else:
                continue
            row = {"homeTeam": home, "awayTeam": away, "homeGoals": hg, "awayGoals": ag}
        else:
            m = re.match(r"(.+?)\s+\(([A-Z]{3})\)\s+v\s+(.+?)\s+\(([A-Z]{3})\)\s+(.*)", value)
            if not m:
                continue
            home, hc, away, ac, score = m.groups()
            if "a.e.t." in score:
                reg = re.search(r"a\.e\.t\.\s*\((\d+)-(\d+),", score)
                if reg is None:
                    raise ValueError(f"Missing regular-time score in {source}: {line.strip()}")
                hg, ag = reg.groups()
            elif reg := re.match(r"(\d+)-(\d+)", score):
                hg, ag = reg.groups()
            else:
                continue
            row = {"homeTeam": home, "awayTeam": away, "homeGoals": hg, "awayGoals": ag,
                   "homeLeague": COUNTRY_LEAGUES.get(hc, hc), "awayLeague": COUNTRY_LEAGUES.get(ac, ac), "neutral": final}
        row["utcDate"] = date
        rows.append(row)
    out = _frame(rows, source=source, season=season, league=domestic_league, date_only=True)
    out["competition"] = competition
    if out.empty:
        raise ValueError(f"No scored fixtures parsed from {source}.")
    return out


def czech_matches(season, *, cache=True):
    url = f"https://raw.githubusercontent.com/openfootball/europe/{EUROPE_COMMIT}/czech-republic/{season}-{(season + 1) % 100:02d}_cz1.txt"
    return football_txt(_get_source(url, cache=cache, pinned=True), season=season, source=url, competition="CZ1", domestic_league="CZ1")


def european_supplement(*, cache=True):
    return [football_txt(_get_source(url := f"https://raw.githubusercontent.com/openfootball/champions-league/{EURO_CUPS_COMMIT}/2024-25/{fn}",
                                     cache=cache, pinned=True), season=2024, source=url, competition=comp)
            for fn, comp in (("el.txt", "EL"), ("conf.txt", "ECL"))]


def openfootball_ucl(season, *, cache=True):
    url = f"https://raw.githubusercontent.com/openfootball/champions-league/{EURO_CUPS_COMMIT}/{season}-{(season + 1) % 100:02d}/cl.txt"
    return football_txt(_get_source(url, cache=cache, pinned=True), season=season, source=url, competition="CL")


def slovak_matches(season, *, cache=True):
    base = f"https://www.nikeliga.sk/zapasy/{season}"
    stages = sorted(set(re.findall(r'id_stage=([123])(?:[&\"\s]|$)', _get_source(base, season=season, cache=cache))))
    rows = []
    for stage in stages:
        page = _get_source(f"{base}?id_round=999&id_stage={stage}", season=season, cache=cache)
        table = re.search(r'<table class="schedule_table">(.*?)</table>', page, re.S)
        if table is None:
            raise ValueError(f"Missing Slovak fixture table for {season}.")
        for row in re.findall(r'<tr[^>]*>(.*?)</tr>', table[1], re.S):
            names = re.findall(r'<span class="schedule_table__team__name">(.*?)</span>', row, re.S)
            score = re.search(r'class="schedule_table__score"[^>]*>.*?>(\d+):(\d+)</a>', row, re.S)
            dt = re.search(r'class="schedule_table__date--full">.*?(\d{1,2}\.\d{1,2}\.\d{4})', row, re.S)
            if len(names) == 2 and score and dt:
                rows.append({"homeTeam": _text(names[0]), "awayTeam": _text(names[1]),
                             "homeGoals": score[1], "awayGoals": score[2],
                             "utcDate": pd.to_datetime(dt[1], dayfirst=True, utc=True)})
    out = _frame(rows, source=base, season=season, league="SK1", date_only=True)
    if out.empty:
        raise ValueError(f"No Slovak results for {season}.")
    return out


def ukrainian_matches(season, *, cache=True):
    index = _get_source("https://upl.ua/en/tournaments/championship/432/calendar", season=2026, cache=cache)
    seasons = {int(yr): tid for tid, yr in re.findall(r'<option value="(\d+)"[^>]*>(\d{4})/\d{2}</option>', index)}
    if season not in seasons:
        raise ValueError(f"UPL season {season} is absent from senior competition selector.")
    url = f"https://upl.ua/en/tournaments/championship/{seasons[season]}/calendar"
    rows, date = [], None
    for piece in re.split(r'(<div class="tour-date">.*?</div>)', _get_source(url, season=season, cache=cache), flags=re.S):
        if found := re.search(r'class="tour-date">(\d{2}\.\d{2}\.\d{4})', piece):
            date = pd.to_datetime(found[1], dayfirst=True, utc=True)
            continue
        if date is None:
            continue
        for home, res, away in re.findall(r'<div class="team first-team">(.*?)<div class="resualt">(.*?)<div class="team second-team">(.*?)(?=<div class="tour-match">|<div class="table-tour|$)', piece, re.S):
            if score := re.fullmatch(r"(\d+)\s+:\s+(\d+)", _text(res)):
                rows.append({"homeTeam": _text(home), "awayTeam": _text(re.sub(r"^.*?</div>", "", away, count=1, flags=re.S).split("</div>")[0]),
                             "homeGoals": score[1], "awayGoals": score[2], "utcDate": date})
    out = _frame(rows, source=url, season=season, league="UA1", date_only=True)
    if out.empty:
        raise ValueError(f"No senior UPL results for {season}.")
    return out


def azerbaijan_matches(season, *, cache=True):
    index = json.loads(_get_source("https://pfl.az/api/v1/seasons", season=2026, cache=cache, params={"project_id": 1}))
    selected = next((r for r in index["data"] if r["title"] == f"{season}-{season + 1}"), None)
    if selected is None:
        raise ValueError(f"PFL season {season} is unavailable.")
    league = next(r for r in selected["leagues"] if r["project"]["id"] == 1)
    url, rows, page = "https://pfl.az/api/v1/tours/get-games", [], 1
    while page:
        data = json.loads(_get_source(url, season=season, cache=cache,
                                      params={"league_id": league["id"], "withGames": "true", "page": page}))
        for tour in data["data"]:
            if not str(tour["title"]).isdigit():
                continue
            for g in tour.get("games", []):
                if g["status"] == 3:
                    rows.append({"id": f"pfl-{g['id']}", "homeTeam": g["club_1"]["title"], "awayTeam": g["club_2"]["title"],
                                 "homeGoals": g["club_score_1"], "awayGoals": g["club_score_2"],
                                 "utcDate": pd.to_datetime(g["start_date"], format="%d/%m/%Y %H:%M").tz_localize("Asia/Baku").tz_convert("UTC")})
        page = page + 1 if data.get("next_page_url") else 0
    out = _frame(rows, source=f"{url}?league_id={league['id']}&withGames=true", season=season, league="AZ1")
    if out.empty:
        raise ValueError(f"No PFL results for {season}.")
    return out


DOMESTIC_LEAGUES = [*CSV_LEAGUES, "AUT", "NOR", "CZ1", "SK1", "UA1", "AZ1"]
DOMESTIC_ADAPTERS = {"CZ1": czech_matches, "SK1": slovak_matches, "UA1": ukrainian_matches, "AZ1": azerbaijan_matches}


def matches_from_api(matches, *, season):
    rows = []
    for match in matches:
        score = match.get("score", {})
        duration = score.get("duration", "REGULAR")
        regular = {} if match.get("status") != "FINISHED" else (score.get("fullTime", {}) if duration == "REGULAR" else score.get("regularTime", {}))
        if match.get("status") == "FINISHED" and any(regular.get(s) is None for s in ("home", "away")):
            raise ValueError(f"Finished UCL fixture {match.get('id')} has no reliable 90-minute score.")
        home, away = match["homeTeam"], match["awayTeam"]
        home_name, away_name = canonical_team(home["name"]), canonical_team(away["name"])
        relocated = home_name == "shakhtar donetsk" and season in RELOCATED_VENUES
        rows.append({
            "id": match.get("id"), "utcDate": match.get("utcDate"), "stage": match.get("stage"),
            "matchday": match.get("matchday"), "status": match.get("status"),
            "homeTeam": home_name, "awayTeam": away_name, "homeTeamId": home.get("id"), "awayTeamId": away.get("id"),
            "homeGoals": regular.get("home"), "awayGoals": regular.get("away"), "duration": duration, "winner": score.get("winner"),
            **{p: score.get(p, {"home": None, "away": None}) for p in PERIODS},
            "neutral": match.get("stage") == "FINAL" or relocated,
            "venue": RELOCATED_VENUES[season] if relocated else match.get("venue"),
            "relocated": relocated, "season": season, "competition": "CL",
            "source": "https://api.football-data.org/v4/competitions/CL/matches",
        })
    out = pd.DataFrame(rows)
    out["utcDate"] = pd.to_datetime(out["utcDate"], utc=True)
    out["available_at"] = out["utcDate"] + pd.Timedelta(hours=3)
    return out


def fetch_ucl_fixtures(client=None, *, season=2026, cache=True):
    if client is None:
        load_dotenv()
        client = FootballDataClient(use_cache=cache)
    return matches_from_api(client.get("/competitions/CL/matches", params={"season": season})["matches"], season=season)


def _known_fixtures(fixtures, origin, season):
    out = fixtures.copy()
    future = out["available_at"] >= origin
    out.loc[future, ["homeGoals", "awayGoals", "winner"]] = None
    out.loc[future, "status"] = "SCHEDULED"
    out.loc[future, "duration"] = "REGULAR"
    for p in PERIODS:
        out.loc[future, p] = pd.Series([{"home": None, "away": None} for _ in range(int(future.sum()))], index=out.index[future], dtype=object)
    league = out[out["stage"].eq("LEAGUE_STAGE")]
    if not league.empty and not league["status"].eq("FINISHED").all():
        return league.copy()
    draw_dates = {2024: {"PLAYOFFS": "2025-01-31 12:00Z", "LAST_16": "2025-02-21 12:00Z"},
                  2025: {"PLAYOFFS": "2026-01-30 12:00Z", "LAST_16": "2026-02-27 12:00Z"}}
    prev = "LEAGUE_STAGE"
    for stage in ("PLAYOFFS", "LAST_16", "QUARTER_FINALS", "SEMI_FINALS", "FINAL"):
        dates = fixtures.loc[fixtures["stage"].eq(prev), "available_at"]
        avail = dates.max() if not dates.empty else origin
        if draw_date := draw_dates.get(season, {}).get(stage):
            avail = max(avail, pd.Timestamp(draw_date))
        if origin < avail:
            out = out[~out["stage"].eq(stage)]
        prev = stage
    return out.reset_index(drop=True)


def _domestic(league, season, cache):
    data = DOMESTIC_ADAPTERS[league](season, cache=cache) if league in DOMESTIC_ADAPTERS else csv_matches(league, season, cache=cache)
    return load_season_xg(data, competition=league, season=season, cache=cache) if league in {"PL", "PD", "BL1", "SA", "FL1"} else data


def _canonicalize_teams(data, team_leagues, display_names, league=None):
    for side in ("home", "away"):
        col = f"{side}Team"
        if league is not None:
            for name in data[col].unique():
                c = canonical_team(name)
                display_names.setdefault(c, name)
                team_leagues[c] = league
        else:
            for name, lg in zip(data[col], data[f"{side}League"]):
                c = canonical_team(name)
                display_names.setdefault(c, name)
                team_leagues.setdefault(c, lg)
        data[col] = data[col].map(canonical_team)


def repeated_fixtures(matches):
    games = pd.concat([matches[["competition", s, "utcDate"]].set_axis(["competition", "team", "utcDate"], axis=1)
                       for s in ("homeTeam", "awayTeam")], ignore_index=True)
    games["day"] = games["utcDate"].dt.normalize()
    games = games.sort_values(["competition", "team", "day"])
    return games.loc[games.groupby(["competition", "team"])["day"].diff().le(pd.Timedelta(days=1)),
                     ["competition", "team", "utcDate"]].reset_index(drop=True)


def api_aliases(csv, api, *, window=pd.Timedelta(days=2)):
    csv_clubs = set(csv["homeTeam"]) | set(csv["awayTeam"])
    api_clubs = set(api["homeTeam"]) | set(api["awayTeam"])
    found = {}
    for m in api.itertuples(index=False):
        near = csv[(csv["utcDate"] - m.utcDate).abs().le(window) & csv["homeGoals"].eq(m.homeGoals) & csv["awayGoals"].eq(m.awayGoals)]
        for side, other in (("homeTeam", "awayTeam"), ("awayTeam", "homeTeam")):
            name = getattr(m, side)
            if name not in csv_clubs:
                found.setdefault(name, set()).update(near.loc[near[other].eq(getattr(m, other)), side])
    pairs = {name: clubs.pop() for name, clubs in found.items() if len(clubs) == 1}
    targets = list(pairs.values())
    return {name: club for name, club in pairs.items() if club not in api_clubs and targets.count(club) == 1}


def merge_refresh(csv, api):
    renamed = api_aliases(csv, api)
    api = api.assign(homeTeam=api["homeTeam"].replace(renamed), awayTeam=api["awayTeam"].replace(renamed))
    overlap, disagreements = pd.Series(False, index=csv.index), []
    for m in api.itertuples(index=False):
        same = csv["homeTeam"].eq(m.homeTeam) & csv["awayTeam"].eq(m.awayTeam) & (csv["utcDate"] - m.utcDate).abs().le(pd.Timedelta(days=2))
        if same.any() and not csv.loc[same, ["homeGoals", "awayGoals"]].eq([m.homeGoals, m.awayGoals]).all().all():
            disagreements.append({"home": m.homeTeam, "away": m.awayTeam, "date": m.utcDate.isoformat()})
        overlap |= same
    merged = pd.concat([csv.loc[~overlap], api], ignore_index=True)
    repeated = repeated_fixtures(merged)
    if not repeated.empty:
        raise ValueError(f"CSV and API results repeat {len(repeated)} games of {sorted(set(repeated['team']))}; "
                         "an opponent is probably named differently by the two sources.")
    return merged, renamed, disagreements


def archived_european_results(seasons, team_leagues, domestic_clubs, *, as_of, archive=Path("data/results")):
    frames, audits = [], []
    covered_leagues = {team_leagues[t] for t in domestic_clubs}
    for season in seasons:
        if season < 2025:
            continue
        for code in ("EL", "ECL"):
            path = Path(archive) / str(season) / f"{code}.csv"
            if not path.exists():
                continue
            raw = pd.read_csv(path)
            data = raw.rename(columns={"kickoff": "utcDate", "home_team": "homeTeam", "away_team": "awayTeam",
                                       "home_goals": "homeGoals", "away_goals": "awayGoals"}).copy()
            for side in ("home", "away"):
                data[f"{side}Team"] = data[f"{side}Team"].map(canonical_team)
                data[f"{side}League"] = data[f"{side}Team"].map(team_leagues)
            data["utcDate"] = pd.to_datetime(data["utcDate"], utc=True, errors="coerce")
            data["available_at"] = data["utcDate"] + pd.Timedelta(hours=3)
            goals = data[["homeGoals", "awayGoals"]].apply(pd.to_numeric, errors="coerce")
            reasons = pd.Series("", index=data.index)
            for mask, reason in (
                (data["status"].eq("after extra time"), "after_extra_time"),
                (data["status"].eq("penalties"), "penalties"),
                (~data["status"].eq("full time"), "unsupported_status"),
                (data["utcDate"].isna(), "invalid_kickoff"),
                ((goals.isna() | goals.lt(0) | goals.ne(goals.round())).any(axis=1), "invalid_score"),
                ((data[["homeLeague", "awayLeague"]].notna() & ~data[["homeLeague", "awayLeague"]].isin(covered_leagues)).any(axis=1), "unmodelled_domestic_league"),
                (~data[["homeTeam", "awayTeam"]].isin(domestic_clubs).all(axis=1), "no_domestic_history"),
                (~data["available_at"].lt(as_of), "not_available_at_origin"),
            ):
                reasons.loc[mask & reasons.eq("")] = reason
            elig = data.loc[reasons.eq("")]
            dup = elig.duplicated("espn_id") | elig.assign(day=elig["utcDate"].dt.date).duplicated(["homeTeam", "awayTeam", "day"])
            reasons.loc[elig.index[dup]] = "duplicate_result"
            data = data.loc[reasons.eq("")].copy()
            data[["homeGoals", "awayGoals"]] = goals.loc[data.index]
            data["id"] = "espn-" + data["espn_id"].astype(str)
            data["season"], data["competition"], data["source"], data["status"] = season, code, str(path), "FINISHED"
            data["neutral"] = data["stage"].eq("final") | data["homeTeam"].isin(["shakhtar donetsk", "dynamo kyiv"])
            audits.append({"competition": code, "season": season, "source": str(path), "sha256": digest(path),
                           "rows": len(raw), "matches": len(data), "excluded": reasons[reasons.ne("")].value_counts().to_dict(),
                           "clubs_without_domestic_history": sorted(n for n in set(raw["home_team"]) | set(raw["away_team"]) if canonical_team(n) not in domestic_clubs)})
            frames.append(data)
    return frames, audits


def load_inputs(*, season=2026, as_of=None, prior_seasons=2, cache=True, client=None,
                european_history=DEFAULT_EUROPEAN_HISTORY, results_archive=Path("data/results")):
    load_dotenv()
    origin = pd.Timestamp.now(tz="UTC") if as_of is None else pd.to_datetime(as_of, utc=True)
    client = client or FootballDataClient(use_cache=cache)
    raw_fixtures = fetch_ucl_fixtures(client, season=season, cache=cache)
    official = fetch_standings(client, competition="CL", season=season)
    display_names = {canonical_team(n): n for n in official["team"]}
    official["team"] = official["team"].map(canonical_team)
    team_leagues, api_frames, errors = {}, [], []
    for year in range(season - prior_seasons, season + 1):
        try:
            for club in client.get("/competitions/CL/teams", params={"season": year})["teams"]:
                name, area = canonical_team(club["name"]), club.get("area", {}).get("name")
                if area:
                    team_leagues[name] = AREA_LEAGUES.get(area, f"country:{area}")
                display_names.setdefault(name, club.get("shortName") or club["name"])
            api_frames.append(raw_fixtures if year == season else fetch_ucl_fixtures(client, season=year, cache=cache))
        except (KeyError, ValueError, RuntimeError, OSError) as exc:
            if year == season:
                raise
            errors.append({"source": "football-data.org", "season": year, "error": str(exc)})
    baseline_frames = {int(yr): fr for fr in api_frames for yr in fr["season"].unique() if int(yr) < season}
    for year in range(season - 5, season):
        if year in baseline_frames:
            continue
        for loader in (lambda y=year: fetch_ucl_fixtures(client, season=y, cache=cache), lambda y=year: openfootball_ucl(y, cache=cache)):
            try:
                baseline_frames[year] = loader()
                break
            except (KeyError, ValueError, RuntimeError, OSError):
                continue
    frequency = frequency_baseline(baseline_frames, season)
    source_audits, domestic_frames = [], []
    leagues = sorted(set(DOMESTIC_LEAGUES) | ({"SC0"} if "SC0" in team_leagues.values() else set()))
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = {pool.submit(_domestic, lg, yr, cache): (lg, yr) for lg in leagues for yr in range(season - prior_seasons, season + 1)}
        for future in as_completed(jobs):
            lg, yr = jobs[future]
            try:
                data = future.result()
            except (KeyError, ValueError, RuntimeError, OSError) as exc:
                errors.append({"competition": lg, "season": yr, "error": str(exc)})
                LOG.warning("Domestic source unavailable: %s %s (%s)", lg, yr, exc)
                continue
            _canonicalize_teams(data, team_leagues, display_names, league=lg)
            source_audits.append({"competition": lg, "season": yr, "source": data.attrs.get("source"),
                                  "matches": len(data), "latest_result": data.attrs.get("latest"), "xg": data.attrs.get("xg_coverage")})
            domestic_frames.append(data)
    for lg, code in (("PL", "PL"), ("PD", "PD"), ("BL1", "BL1"), ("SA", "SA"), ("FL1", "FL1"), ("P1", "PPL"), ("N1", "DED")):
        try:
            payload = client.get(f"/competitions/{code}/matches", params={"season": season})
            api = matches_from_api([m for m in payload["matches"] if m["status"] == "FINISHED"], season=season)
            if api.empty:
                continue
            api["competition"] = api["homeLeague"] = api["awayLeague"] = lg
            api["source"] = f"https://api.football-data.org/v4/competitions/{code}/matches"
            cur = [d for d in domestic_frames if not d.empty and d["competition"].iloc[0] == lg and d["season"].iloc[0] == season]
            if cur:
                merged, renamed, disagreements = merge_refresh(cur[0], api)
                domestic_frames = [d for d in domestic_frames if d is not cur[0]]
            else:
                merged, renamed, disagreements = api, {}, []
            if renamed:
                LOG.warning("Matched football-data.org %s names to CSV clubs by fixture: %s", lg, renamed)
            for m in payload["matches"]:
                for side in ("homeTeam", "awayTeam"):
                    n = renamed.get(c := canonical_team(m[side]["name"]), c)
                    team_leagues[n] = lg
                    display_names.setdefault(n, m[side]["name"])
            if lg in {"PL", "PD", "BL1", "SA", "FL1"}:
                merged = load_season_xg(merged, competition=lg, season=season, cache=cache)
            domestic_frames.append(merged)
            source_audits.append({"competition": lg, "season": season, "source": api["source"].iloc[0],
                                  "matches": len(api), "latest_result": api["utcDate"].max().isoformat(),
                                  "csv_score_disagreements_overridden": disagreements,
                                  "api_names_matched_by_fixture": renamed, "xg": merged.attrs.get("xg_coverage")})
        except (KeyError, ValueError, RuntimeError, OSError) as exc:
            errors.append({"competition": lg, "season": season, "source": "football-data.org domestic refresh", "error": str(exc)})
            LOG.warning("Current domestic API refresh unavailable: %s (%s)", lg, exc)
    try:
        supplements = european_supplement(cache=cache) if european_history != "none" and season - prior_seasons <= 2024 <= season else []
    except (KeyError, ValueError, RuntimeError, OSError) as exc:
        supplements = []
        errors.append({"source": "openfootball European supplements", "error": str(exc)})
    for data in supplements:
        _canonicalize_teams(data, team_leagues, display_names)
        reloc = data["homeTeam"].isin(["shakhtar donetsk", "dynamo kyiv", "maccabi tel aviv"])
        reloc |= data["homeTeam"].eq("besiktas") & data["awayTeam"].eq("maccabi tel aviv") & data["utcDate"].eq(pd.Timestamp("2024-11-28", tz="UTC"))
        data.loc[reloc, "neutral"] = True
        source_audits.append({"competition": data["competition"].iloc[0], "season": 2024, "source": data.attrs.get("source"),
                              "matches": len(data), "latest_result": data.attrs.get("latest")})
    for data in api_frames:
        for side in ("home", "away"):
            data[f"{side}League"] = data[f"{side}Team"].map(team_leagues)
        source_audits.append({"competition": "CL", "season": int(data["season"].iloc[0]), "source": data["source"].iloc[0],
                              "matches": int(data["status"].eq("FINISHED").sum()),
                              "latest_result": data.loc[data["status"].eq("FINISHED"), "utcDate"].max().isoformat()})
    if european_history == "both":
        dom = pd.concat(domestic_frames, ignore_index=True)
        dom = dom.loc[dom["available_at"].lt(origin)]
        archived, audits = archived_european_results(range(season - prior_seasons, season + 1), team_leagues,
                                                     set(dom["homeTeam"]) | set(dom["awayTeam"]), as_of=origin, archive=results_archive)
        supplements.extend(archived)
        source_audits.extend(audits)
    history = pd.concat([*domestic_frames, *api_frames, *supplements], ignore_index=True)
    finished = history["status"].isna() | history["status"].eq("FINISHED")
    history = history[finished & history["available_at"].lt(origin) & history["homeGoals"].notna() & history["awayGoals"].notna()].copy()
    history = history[history["utcDate"].ge(pd.Timestamp(year=season - prior_seasons, month=1 if "NOR" in leagues else 7, day=1, tz="UTC"))]
    history.loc[history["utcDate"].dt.normalize() + pd.Timedelta(days=1) >= origin, ["home_xg", "away_xg"]] = float("nan")
    history["homeLeague"], history["awayLeague"] = history["homeTeam"].map(team_leagues), history["awayTeam"].map(team_leagues)
    if history[["homeLeague", "awayLeague"]].isna().any().any():
        missing = sorted(set(history.loc[history["homeLeague"].isna(), "homeTeam"]) | set(history.loc[history["awayLeague"].isna(), "awayTeam"]))
        raise ValueError(f"Unmapped European team leagues: {missing}.")
    history["match_date"] = history["utcDate"].dt.date
    dup_key = ["competition", "homeTeam", "awayTeam", "match_date"]
    if history.groupby(dup_key)[["homeGoals", "awayGoals"]].nunique().gt(1).any(axis=1).any():
        raise ValueError("Overlapping result sources disagree on a score.")
    history = history.sort_values(["utcDate", "source"]).drop_duplicates(dup_key).drop(columns="match_date").reset_index(drop=True)
    fixtures = _known_fixtures(raw_fixtures, origin, season)
    league_df = fixtures[fixtures["stage"].eq("LEAGUE_STAGE")]
    if len(league_df) != 144:
        raise ValueError(f"Expected 144 league-phase fixtures; received {len(league_df)}.")
    standings = standings_from_matches(league_df, teams=official["team"])
    use_official = league_df["status"].eq("FINISHED").sum() == raw_fixtures[raw_fixtures["stage"].eq("LEAGUE_STAGE") & raw_fixtures["status"].eq("FINISHED")].shape[0]
    if use_official:
        for col in ("played", "points", "goals_for", "goals_against"):
            if not standings.set_index("team")[col].sort_index().equals(official.set_index("team")[col].sort_index()):
                raise ValueError(f"Official UCL standings disagree with fixture {col} totals; refresh source data.")
        standings = official[STANDING_COLUMNS]
    metadata = {
        "season": season, "as_of": origin.isoformat(), "prior_seasons": prior_seasons, "european_history": european_history,
        "frequency_baseline": frequency, "history_matches": len(history), "display_names": display_names,
        "sources": sorted(source_audits, key=lambda x: (x["competition"], x["season"])), "source_errors": errors,
        "source_versions": {"openfootball_europe": EUROPE_COMMIT, "openfootball_european_cups": EURO_CUPS_COMMIT},
        "standings_source": "official" if use_official else "reconstructed at forecast origin",
    }
    return UCLInputs(fixtures.reset_index(drop=True), standings.reset_index(drop=True), history, team_leagues, pd.DataFrame(), metadata)


def load_market_quotes(season, teams, *, fixtures=None, archive=Path("data/odds"), competitions=("CL",)):
    frames = [pd.read_csv(p).assign(competition=code) for code in competitions if (p := Path(archive) / str(season) / f"{code}.csv").exists()]
    if not frames:
        return None
    raw = pd.concat(frames, ignore_index=True)
    lookup = {normalize_team(t): t for t in teams}
    name = lambda v: lookup.get(normalize_team(canonical_team(v)), canonical_team(v))
    quotes = pd.DataFrame({
        "competition": raw["competition"], "homeTeam": raw["home_team"].map(name), "awayTeam": raw["away_team"].map(name),
        "p_home": raw["p_home_book"], "p_draw": raw["p_draw_book"], "p_away": raw["p_away_book"],
        "observed_at": raw["observed_at"], "commence_time": raw["commence_time"],
    })
    if fixtures is not None and "neutral" in fixtures:
        neutral = {(h, a): bool(f) for h, a, f in zip(fixtures["homeTeam"], fixtures["awayTeam"], fixtures["neutral"].fillna(False))}
        quotes["neutral"] = [neutral.get(pair, False) for pair in zip(quotes["homeTeam"], quotes["awayTeam"])]
    return quotes
