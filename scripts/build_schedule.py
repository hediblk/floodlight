import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import threading
import time

import requests

from fetch_events import ESPN_SITE, LEAGUES, team_name, write_json
from validate_site_data import COMPETITIONS, DOMESTIC_CUPS, validate_payload

EXTRA_COMPS = [
    ("uefa.europa", "europa-league", "Europa League", "UEL"),
    ("uefa.europa_qual", "europa-league", "Europa League", "UEL"),
    ("uefa.europa.conf", "conference-league", "Conference League", "UECL"),
    ("uefa.europa.conf_qual", "conference-league", "Conference League", "UECL"),
    ("uefa.champions_qual", "champions-league-qualifying", "UCL Qualifying", "UCLQ"),
    ("eng.fa", "fa-cup", "FA Cup", "FAC"),
    ("eng.league_cup", "carabao-cup", "Carabao Cup", "EFL"),
    ("esp.copa_del_rey", "copa-del-rey", "Copa del Rey", "CDR"),
    ("fra.coupe_de_france", "coupe-de-france", "Coupe de France", "CDF"),
    ("ita.coppa_italia", "coppa-italia", "Coppa Italia", "CIT"),
    ("ger.dfb_pokal", "dfb-pokal", "DFB-Pokal", "DFB"),
    ("uefa.super_cup", "uefa-super-cup", "UEFA Super Cup", "USC"),
    ("eng.charity", "community-shield", "Community Shield", "CS"),
    ("esp.super_cup", "supercopa-de-espana", "Supercopa de España", "SCE"),
    ("fra.super_cup", "trophee-des-champions", "Trophée des Champions", "TDC"),
    ("ita.super_cup", "supercoppa-italiana", "Supercoppa Italiana", "SCI"),
    ("ger.super_cup", "german-supercup", "German Supercup", "SUP"),
    ("fifa.intercontinental_cup", "fifa-intercontinental-cup", "FIFA Intercontinental Cup", "FIC"),
    ("fifa.cwc", "fifa-club-world-cup", "FIFA Club World Cup", "CWC"),
]
COMP_MAP = {espn: (slug, label, short) for espn, slug, label, short in EXTRA_COMPS}
COMP_ORDER = list(dict.fromkeys((slug, label, short) for _, slug, label, short in EXTRA_COMPS))
ALWAYS_NEUTRAL = frozenset({"eng.charity", "esp.super_cup", "uefa.super_cup", "fifa.intercontinental_cup", "fifa.cwc"})
NEUTRAL_FINALS = frozenset({"uefa.europa", "uefa.europa.conf", "eng.fa", "eng.league_cup", "esp.copa_del_rey", "fra.coupe_de_france", "ger.dfb_pokal"})
DOMESTIC_COUNTRIES = {
    "eng.fa": {"england", "wales", "united kingdom"},
    "eng.league_cup": {"england", "wales", "united kingdom"},
    "esp.copa_del_rey": {"spain"},
    "fra.coupe_de_france": {"france", "monaco"},
    "ita.coppa_italia": {"italy"},
    "ger.dfb_pokal": {"germany"},
    "fra.super_cup": {"france", "monaco"},
    "ita.super_cup": {"italy"},
    "ger.super_cup": {"germany"},
}
FINISHED_STATUS = {"STATUS_FULL_TIME": None, "STATUS_FINAL_AET": "AET", "STATUS_FINAL_PEN": "PEN"}
RE_PLACEHOLDER = re.compile(r"\b(?:tbd|winner|loser|unknown|to be determined)\b", re.IGNORECASE)
_LOCAL = threading.local()


def _session():
    sess = getattr(_LOCAL, "session", None)
    if sess is None:
        sess = requests.Session()
        sess.headers.update({"User-Agent": "Mozilla/5.0"})
        _LOCAL.session = sess
    return sess


def fetch_json(url, params=None, stop=None):
    for attempt in range(2):
        if stop and stop.is_set():
            raise RuntimeError("cancelled")
        try:
            resp = _session().get(url, params=params, timeout=10)
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError):
            if attempt == 1 or (stop and stop.is_set()):
                raise
            stop.wait(0.5) if stop else time.sleep(0.5)


def map_espn_clubs(clubs, executor):
    def teams(code):
        payload = fetch_json(f"{ESPN_SITE}/{code}/teams", {"limit": 100})
        return [row["team"] for row in payload["sports"][0]["leagues"][0]["teams"]]

    pools = dict(zip(LEAGUES, executor.map(teams, LEAGUES.values())))
    espn_to_club, domestic = {}, []
    for club in clubs:
        pool = pools[club["league"]] if club["league"] else pools["champions-league"]
        wants = {team_name(club["name"]), team_name(club["full"])}
        hits = [t for t in pool if wants & {team_name(t[f]) for f in ("displayName", "shortDisplayName", "name", "nickname") if t.get(f)}]
        if len(hits) != 1:
            if club["league"]:
                raise ValueError(f"could not uniquely map domestic club {club['name']} ({club['league']}): {len(hits)} hits")
            print(f"WARNING: schedule could not map non-domestic club {club['name']} ({len(hits)} hits)")
            continue
        espn_id = str(hits[0]["id"])
        if espn_id in espn_to_club:
            raise ValueError(f"duplicate ESPN team ID {espn_id} for {club['name']} and {espn_to_club[espn_id]['name']}")
        espn_to_club[espn_id] = club
        if club["league"]:
            domestic.append((espn_id, club))
    return espn_to_club, domestic


def load_core_keys(data_dir):
    keys = set()
    for slug in COMPETITIONS:
        path = data_dir / "matches" / f"{slug}.json"
        if not path.exists():
            continue
        for match in json.loads(path.read_text()).get("matches", []):
            h, a = match.get("home_id"), match.get("away_id")
            if h is not None and a is not None:
                keys.add((h, a, match["kickoff"][:10]))
    return keys


def parse_int(value):
    if isinstance(value, dict):
        value = value.get("value", value.get("displayValue"))
    if value is None or value == "":
        return None
    val = int(round(float(value)))
    if val < 0:
        raise ValueError(f"negative score {val}")
    return val


def is_placeholder(comp_side):
    team = comp_side.get("team") or {}
    name = (team.get("displayName") or team.get("name") or "").strip()
    if not name or RE_PLACEHOLDER.search(name):
        return True
    try:
        return int(comp_side["id"]) <= 0
    except (KeyError, TypeError, ValueError):
        return True


def clean_stage(event, espn_slug):
    stage = ((event.get("seasonType") or {}).get("name") or "").strip()
    if not stage or re.match(r"^\d{4}\b", stage):
        return "Qualifying" if espn_slug.endswith("_qual") else None
    if espn_slug.endswith("_qual") and "qual" not in stage.lower():
        return f"Qualifying · {stage}"
    return stage


def is_neutral(comp_obj, espn_slug, stage):
    if comp_obj.get("neutralSite") or espn_slug in ALWAYS_NEUTRAL:
        return True
    if stage and (stage.lower() == "final" and espn_slug in NEUTRAL_FINALS or espn_slug == "eng.fa" and "semifinal" in stage.lower()):
        return True
    if espn_slug in DOMESTIC_COUNTRIES:
        country = ((comp_obj.get("venue") or {}).get("address") or {}).get("country") or ""
        if country.strip() and country.strip().lower() not in DOMESTIC_COUNTRIES[espn_slug]:
            return True
    return False


def parse_event(event, espn_to_club, domestic_ids=(), core_keys=(), *, cup=None):
    espn_slug = cup or (event.get("league") or {}).get("slug") or ""
    if espn_slug not in COMP_MAP:
        return None
    comp_obj = event["competitions"][0]
    sides = {row["homeAway"]: row for row in comp_obj["competitors"]}
    if "home" not in sides or "away" not in sides:
        return None
    unknown = [side for side in ("home", "away") if is_placeholder(sides[side])]
    if unknown:
        if not cup or len(unknown) == 2:
            return None
        if comp_obj["status"]["type"].get("completed"):
            raise ValueError(f"unknown participant in finished match {event['id']}")
        sides[unknown[0]] = {"id": None, "team": {"displayName": "To be confirmed"}}
    home_side, away_side = sides["home"], sides["away"]
    home_club = espn_to_club.get(str(home_side["id"]))
    away_club = espn_to_club.get(str(away_side["id"]))
    home_id = home_club["id"] if home_club else None
    away_id = away_club["id"] if away_club else None
    if not cup and home_id not in domestic_ids and away_id not in domestic_ids:
        return None
    if home_id is not None and home_id == away_id:
        return None
    kickoff_dt = datetime.fromisoformat(comp_obj["date"].replace("Z", "+00:00"))
    if kickoff_dt.tzinfo is None:
        return None
    kickoff = kickoff_dt.astimezone(timezone.utc).isoformat()
    if home_id is not None and away_id is not None and (home_id, away_id, kickoff[:10]) in core_keys:
        return None
    slug, _, _ = COMP_MAP[espn_slug]
    st_type = comp_obj["status"]["type"]
    st_name = st_type["name"]
    completed = bool(st_type.get("completed"))
    row = {
        "id": int(event["id"]),
        "comp": slug,
        "kickoff": kickoff,
        "status": "TIMED",
        "home": home_club["name"] if home_club else home_side["team"]["displayName"].strip(),
        "away": away_club["name"] if away_club else away_side["team"]["displayName"].strip(),
        "home_id": home_id,
        "away_id": away_id,
    }
    if cup:
        stage = event["season"]["slug"].replace("-", " ").title().replace(" Of ", " of ")
        if not completed and (unknown or not comp_obj.get("timeValid")):
            row["provisional"] = True
    else:
        stage = clean_stage(event, espn_slug)
    if stage:
        row["stage"] = stage
    if is_neutral(comp_obj, espn_slug, stage):
        row["neutral"] = True
    if completed and st_name in FINISHED_STATUS:
        hg, ag = parse_int(home_side.get("score")), parse_int(away_side.get("score"))
        if hg is None or ag is None:
            return None
        row["status"] = "FINISHED"
        row["score"] = [hg, ag]
        ended = FINISHED_STATUS[st_name]
        if ended == "PEN":
            hp = parse_int((home_side.get("score") or {}).get("shootoutScore") if isinstance(home_side.get("score"), dict) else home_side.get("shootoutScore"))
            ap = parse_int((away_side.get("score") or {}).get("shootoutScore") if isinstance(away_side.get("score"), dict) else away_side.get("shootoutScore"))
            if hp is not None and ap is not None:
                row["ended"] = "PEN"
                row["pens"] = [hp, ap]
        elif ended == "AET":
            row["ended"] = "AET"
    elif "POSTPON" in st_name:
        row["status"] = "POSTPONED"
    elif "CANCEL" in st_name:
        row["status"] = "CANCELLED"
    elif "SUSPEND" in st_name or "ABANDON" in st_name:
        row["status"] = "SUSPENDED"
    elif completed:
        return None
    elif st_type.get("state") == "in":
        row["status"] = "IN_PLAY"
    return row


def _read_schedule_events(payload, espn_id, label):
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise ValueError(f"malformed ESPN {label} schedule for team {espn_id}: missing events list")
    team_id = str((payload.get("team") or {}).get("id") or "")
    if team_id != str(espn_id):
        raise ValueError(f"ESPN {label} schedule team mismatch: requested {espn_id}, got {team_id!r}")
    return payload["events"]


def fetch_club_schedule(espn_id, season_year, stop):
    url = f"{ESPN_SITE}/all/teams/{espn_id}/schedule"
    upcoming = _read_schedule_events(fetch_json(url, {"season": season_year, "fixture": "true"}, stop), espn_id, "upcoming")
    results = _read_schedule_events(fetch_json(url, {"season": season_year}, stop), espn_id, "results")
    return upcoming, results


def guard_finished_history(dest, season, matches):
    if not dest.exists():
        return
    prev = json.loads(dest.read_text())
    if prev.get("season") != season:
        return
    prev_finished = {m["id"] for m in prev.get("matches", []) if m.get("status") == "FINISHED"}
    new_finished = {m["id"] for m in matches if m["status"] == "FINISHED"}
    missing = prev_finished - new_finished
    if missing:
        raise ValueError(f"refusing to drop {len(missing)} finished match(es) from {season} schedule: {sorted(missing)[:5]}")


def build_cup(data_dir, season, espn_slug, espn_to_club):
    slug = COMP_MAP[espn_slug][0]
    year = int(season[:4])
    matches = []
    limit = 300
    # Scoreboards span calendar years. The team calendars omit ties between two untracked clubs.
    for calendar_year in (year, year + 1):
        board = fetch_json(f"{ESPN_SITE}/{espn_slug}/scoreboard", {"dates": calendar_year, "limit": limit})
        if board["leagues"][0]["slug"] != espn_slug:
            raise ValueError("wrong ESPN competition")
        if len(board["events"]) >= limit:
            raise ValueError(f"{calendar_year} scoreboard reached the {limit}-event limit")
        for event in board["events"]:
            if event["season"]["year"] != year:
                continue
            if event["season"]["slug"] in ("qualifying-round", "seventh-round", "eighth-round"):
                continue
            row = parse_event(event, espn_to_club, cup=espn_slug)
            if row:
                matches.append(row)
    matches.sort(key=lambda m: (m["kickoff"], m["id"]))
    payload = {"slug": slug, "season": season, "generated_at": datetime.now(timezone.utc).isoformat(), "matches": matches}
    validate_payload(payload, "cup")
    dest = data_dir / "cups" / f"{slug}.json"
    guard_finished_history(dest, season, matches)
    write_json(dest, payload)
    print(f"{slug}: {len(matches)} cup fixtures")


def build_schedule(data_dir, workers=6):
    clubs_file = json.loads((data_dir / "clubs.json").read_text())
    season = clubs_file["season"]
    year = int(season[:4])
    by_id, stop = {}, threading.Event()
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        espn_to_club, domestic = map_espn_clubs(clubs_file["clubs"], pool)
        cups = {slug: pool.submit(build_cup, data_dir, season, code, espn_to_club)
                for code, slug, _, _ in EXTRA_COMPS if slug in DOMESTIC_CUPS}
        for slug, draw in cups.items():
            try:
                draw.result()
            except (requests.RequestException, KeyError, IndexError, TypeError, ValueError, OSError) as exc:
                print(f"WARNING: {slug} draw refresh failed, keeping the previous file: {exc}")

        domestic_ids = {club["id"] for _, club in domestic}
        core_keys = load_core_keys(data_dir)
        futures = [pool.submit(fetch_club_schedule, espn_id, year, stop) for espn_id, _ in domestic]
        for fut in as_completed(futures):
            upcoming, results = fut.result()
            # Process upcoming before results so completed scores override pre-match copies on matchday.
            for event in [*upcoming, *results]:
                row = parse_event(event, espn_to_club, domestic_ids, core_keys)
                if row is None:
                    continue
                prev = by_id.get(row["id"])
                if prev is None or (prev["status"] != "FINISHED" and row["status"] == "FINISHED"):
                    by_id[row["id"]] = row
    except Exception:
        stop.set()
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    else:
        pool.shutdown(wait=True)
    matches = sorted(by_id.values(), key=lambda m: (m["kickoff"], m["comp"], m["id"]))
    present = {m["comp"] for m in matches}
    competitions = [{"slug": s, "label": l, "short": sh} for s, l, sh in COMP_ORDER if s in present]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "season": season,
        "competitions": competitions,
        "matches": matches,
    }
    validate_payload(payload, "schedule")
    dest = data_dir / "schedule.json"
    guard_finished_history(dest, season, matches)
    write_json(dest, payload)
    finished = sum(1 for m in matches if m["status"] == "FINISHED")
    print(f"Schedule: {len(matches)} matches ({finished} finished, {len(matches) - finished} upcoming) across {len(competitions)} competitions for {len(domestic)} clubs")
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the extra competitive schedule and domestic cup draws.")
    parser.add_argument("--data", type=Path, default=Path("site/data"))
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args(argv)
    build_schedule(args.data, workers=args.workers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
