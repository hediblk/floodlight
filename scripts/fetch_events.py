import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from threading import Lock
import time

import requests

from standing_prediction.utils import normalize_team
from validate_site_data import COMPETITIONS, validate_match_events, validate_payload

LEAGUES = {
    "premier-league": "eng.1", "la-liga": "esp.1", "bundesliga": "ger.1",
    "serie-a": "ita.1", "ligue-1": "fra.1", "champions-league": "uefa.champions",
}
OVERRIDES = {
    "psv eindhoven": "psv", "sporting cp": "sporting",
    "lask linz": "lask", "viking fk": "viking", "bod glimt": "bodo glimt", "slavia prague": "slavia praha",
}
STATS = {
    "possession": "possessionPct", "shots": "totalShots", "shots_on_target": "shotsOnTarget",
    "corners": "wonCorners", "fouls": "foulsCommitted", "offsides": "offsides", "saves": "saves",
    "yellow": "yellowCards", "red": "redCards",
}
EVENT_TYPES = {
    "goal": "goal", "own-goal": "own_goal", "penalty---scored": "penalty_goal",
    "penalty---missed": "missed_penalty", "yellow-card": "yellow", "red-card": "red",
    "penalty---saved": "missed_penalty", "penalty---hit-woodwork": "missed_penalty",
    "yellow-red-card": "red", "substitution": "substitution",
}
ESPN_SITE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
ESPN_CORE = f"https://sports.core.api.espn.com/v2/sports/soccer/leagues/{LEAGUES['champions-league']}"
UEFA_MATCHES = "https://match.uefa.com/v5/matches"
UEFA_STATS = "https://matchstats.uefa.com/v1"
MATCH_WRITE = Lock()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def merge_detail(path, derived, fixture):
    # Both providers can finish the same fixture while the other request is in flight.
    with MATCH_WRITE:
        existing = json.loads(path.read_text()) if path.exists() else {}
        merged = {**existing, **derived, "sources": {**existing.get("sources", {}), **derived["sources"]}}
        validate_payload(merged, "match_events")
        validate_match_events(merged, fixture)
        write_json(path, merged)


def team_name(name):
    norm = normalize_team(name)
    return OVERRIDES.get(norm, norm)


class Fetcher:
    def __init__(self, label, headers=None):
        self.label, self.fetched, self.last, self.loaded = label, 0, 0.0, {}
        self.session = requests.Session()
        if headers:
            self.session.headers.update(headers)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.session.close()

    def raw(self, path, url, retry=False):
        if path not in self.loaded:
            cached = json.loads(path.read_text()) if path.exists() else None
            if not cached or cached.get("failed") or retry:
                time.sleep(max(0, 1 - (time.monotonic() - self.last)))
                self.last = time.monotonic()
                self.fetched += 1
                cached = {"fetched_at": datetime.now(timezone.utc).isoformat(), "failed": True}
                write_json(path, cached)
                self.loaded[path] = cached
                response = self.session.get(url, timeout=30, allow_redirects=False)
                response.raise_for_status()
                cached["payload"] = response.json()
                cached.pop("failed")
                write_json(path, cached)
            self.loaded[path] = cached
        cached = self.loaded[path]
        if cached.get("failed"):
            raise ValueError(f"{self.label} request failed earlier in this run")
        return cached


def competitors(event):
    comp = event["competitions"][0]
    sides = {row["homeAway"]: row for row in comp["competitors"]}
    return comp, [sides["home"], sides["away"]]


def find_event(board, fixture):
    found = []
    for event in board["events"]:
        comp, sides = competitors(event)
        if comp["date"][:10] != fixture["kickoff"][:10]:
            continue
        if all(team_name(fixture[key]) in {team_name(row["team"][f]) for f in
               ("displayName", "shortDisplayName", "name") if row["team"].get(f)}
               for key, row in zip(("home", "away"), sides)):
            found.append(event)
    if len(found) != 1:
        raise ValueError(f"unmapped: expected one ESPN event, found {len(found)}")
    return found[0]


def check_score(event, fixture):
    comp, sides = competitors(event)
    if not comp["status"]["type"]["completed"]:
        raise ValueError("ESPN event is not final")
    score = [int(row["score"]) for row in sides]
    if score != fixture["score"]:
        raise ValueError(f"ESPN final score {score} differs from ours {fixture['score']}")
    return sides


def derive_espn(payload, fixture, event_id, fetched_at):
    header = payload["header"]
    if str(header["id"]) != str(event_id):
        raise ValueError("ESPN summary identity differs from scoreboard")
    find_event({"events": [header]}, fixture)
    sides = check_score(header, fixture)
    side_ids = {str(row["id"]): side for side, row in zip(("h", "a"), sides)}
    stats = {side_ids[str(row["team"]["id"])]: {
        s["name"]: float(s["displayValue"].rstrip("%")) for s in row["statistics"]
        if s["name"] in {*STATS.values(), "accuratePasses", "totalPasses"}
    } for row in payload["boxscore"]["teams"]}
    box = {k: [stats[s][name] for s in ("h", "a")]
           for k, name in STATS.items() if all(name in stats.get(s, {}) for s in ("h", "a"))}
    if all(stats.get(s, {}).get("totalPasses", 0) > 0 and "accuratePasses" in stats[s] for s in ("h", "a")):
        box["pass_accuracy"] = [round(100 * stats[s]["accuratePasses"] / stats[s]["totalPasses"], 1) for s in ("h", "a")]
    events = []
    for row in payload["keyEvents"]:
        kind = EVENT_TYPES.get(row["type"]["type"]) or ("goal" if row.get("scoringPlay") else None)
        if not kind or row.get("shootout") or row.get("period", {}).get("number", 1) > 4:
            continue
        side = side_ids[str(row["team"]["id"])]
        if kind == "own_goal":
            side = "a" if side == "h" else "h"
        clock = re.findall(r"\d+", row["clock"]["displayValue"])
        if not clock:
            raise ValueError("ESPN event has no minute")
        events.append({"minute": sum(map(int, clock)), "clock": "+".join(clock), "type": kind, "side": side,
                       "players": [p["athlete"]["displayName"] for p in row["participants"]]})
    events.sort(key=lambda r: r["minute"])
    if not box:
        raise ValueError("ESPN box score is missing")
    data = {"id": fixture["id"], "competition": fixture["competition"], "kickoff": fixture["kickoff"],
            "sources": {"espn": {"id": int(event_id), "fetched_at": fetched_at, "score": fixture["score"]}},
            "box": box, "events": events}
    validate_payload(data, "match_events")
    validate_match_events(data, fixture)
    return data


def _active_slugs(src, slugs):
    if slugs is not None:
        return [s for s in COMPETITIONS if s in set(slugs)]
    if src is not None and src.exists():
        return [s for s, code in COMPETITIONS.items() if (src / f"{code.lower()}_match_forecasts.json").exists()]
    return list(COMPETITIONS)


def fetch_espn(data_dir, cache_dir, *, src=None, slugs=None):
    now = datetime.now(timezone.utc)
    monday = now.date() - timedelta(days=now.weekday())
    week_start = monday - timedelta(days=7)
    total = mapped = published = 0
    with Fetcher("ESPN") as fetcher:
        for slug in _active_slugs(src, slugs):
            try:
                fixtures = json.loads((data_dir / "matches" / f"{slug}.json").read_text())["matches"]
                season = json.loads((data_dir / f"{slug}.json").read_text())["season"][:4]
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print(f"WARNING: ESPN {slug}: {exc}")
                continue
            for row in fixtures:
                if row["status"] != "FINISHED":
                    continue
                recent = week_start.isoformat() <= row["kickoff"][:10] < monday.isoformat()
                total += recent
                fixture = {**row, "competition": slug}
                try:
                    path = data_dir / "match" / season / slug / f"{row['id']}.json"
                    existing = json.loads(path.read_text()) if path.exists() else {}
                    if "espn" in existing.get("sources", {}):
                        mapped += recent
                        continue
                    attempt = cache_dir / "fixtures" / slug / f"{row['id']}.json"
                    failed = attempt.exists()
                    if failed and now > datetime.fromisoformat(row["kickoff"]) + timedelta(days=7):
                        raise ValueError("unmapped/unpublished: retry window expired")
                    write_json(attempt, {"failed": True, "fetched_at": now.isoformat()})
                    base = f"{ESPN_SITE}/{LEAGUES[slug]}"
                    day = row["kickoff"][:10].replace("-", "")
                    board = fetcher.raw(cache_dir / "scoreboards" / slug / f"{day}.json", f"{base}/scoreboard?dates={day}", retry=failed)
                    event = find_event(board["payload"], fixture)
                    check_score(event, fixture)
                    summary = fetcher.raw(cache_dir / "summaries" / f"{event['id']}.json", f"{base}/summary?event={event['id']}", retry=failed)
                    derived = derive_espn(summary["payload"], fixture, event["id"], summary["fetched_at"])
                    merge_detail(path, derived, fixture)
                    attempt.unlink()
                    mapped += recent
                    published += 1
                except (requests.RequestException, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                    print(f"WARNING: ESPN {slug} match {row['id']} ({row['kickoff'][:10]} {row['home']} v {row['away']}): {exc}")
    cov = f"{100 * mapped / total:.1f}%" if total else "no finished fixtures"
    print(f"ESPN: {fetcher.fetched} requests, {published} match files published; last week ({week_start} to {monday - timedelta(days=1)}): {mapped}/{total} ({cov}) score-checked mappings")


def find_match(matches, fixture):
    found = [m for m in matches if m["kickOffTime"]["date"] == fixture["kickoff"][:10] and all(
        team_name(fixture[k]) in {team_name(t["internationalName"]),
                                  *(team_name(n["EN"]) for n in t["translations"].values() if "EN" in n)}
        for k, t in zip(("home", "away"), (m["homeTeam"], m["awayTeam"])))]
    if len(found) != 1:
        raise ValueError(f"unmapped: expected one UEFA match, found {len(found)}")
    match = found[0]
    if match["status"] != "FINISHED":
        raise ValueError("UEFA match is not final")
    score = [match["score"]["total"][s] for s in ("home", "away")]
    if score != fixture["score"]:
        raise ValueError(f"UEFA final score {score} differs from ours {fixture['score']}")
    return match


def downsample(value):
    cells = [int(c or 0) for c in value.split(",")]
    if len(cells) != 105 * 69 or any(c < 0 for c in cells):
        raise ValueError("invalid UEFA 105×69 heatmap")
    grid = [0] * 294
    for i, cell in enumerate(cells):
        grid[(i // 105 // 5) * 21 + i % 105 // 5] += cell
    return grid


def derive_uefa(match, teams, players, lineups, fixture, fetched_at):
    if str(lineups["matchId"]) != match["id"]:
        raise ValueError("UEFA lineup identity differs from listing")
    team_stats = {str(r["teamId"]): {s["name"]: s for s in r["statistics"]} for r in teams}
    physical, heat, positions = {}, {}, {}
    for side, key in (("h", "homeTeam"), ("a", "awayTeam")):
        tid, lineup = match[key]["id"], lineups[key]
        if str(lineup["team"]["id"]) != tid:
            raise ValueError("UEFA lineup team differs from listing")
        roster = {r["player"]["id"]: r for r in lineup["field"] + lineup["bench"]}
        starters = {r["player"]["id"] for r in lineup["field"]}
        ts = team_stats[tid]
        physical[side] = {"distance": round(float(ts["distance_covered"]["value"]), 3),
                          "sprints": int(float(ts["sprints"]["value"])),
                          "top_speed": round(float(ts["top_speed"]["value"]), 3), "players": []}
        heat[side] = {"team": [0] * 294, "players": []}
        positions[side] = []
        for row in players:
            if str(row.get("teamId")) != tid:
                continue
            ps = {s["name"]: s for s in row["statistics"]}
            secs = float(ps.get("played_time", {}).get("attributes", {}).get("TotalSeconds", 0))
            if secs <= 0:
                continue
            pid = str(row["playerId"])
            person = roster[pid]
            ident = {"id": int(pid), "player": person["player"]["internationalName"]}
            physical[side]["players"].append({**ident, "minutes": round(secs / 60, 1),
                                              "distance": round(float(ps["distance_covered"]["value"]), 3),
                                              "top_speed": round(float(ps["top_speed"]["value"]), 3)})
            grid = downsample(ps["player_heatmap_105x69"]["value"])
            heat[side]["team"] = [a + b for a, b in zip(heat[side]["team"], grid)]
            if secs >= 1800:
                heat[side]["players"].append({"id": int(pid), "grid": grid})
            if pid in starters:
                x, y = map(float, ps["average_player_position"]["value"].split(","))
                positions[side].append({**ident, "number": person["jerseyNumber"],
                                        "x": round((x / 100 + 52.5) / 105, 4), "y": round((34.5 - y / 100) / 69, 4)})
    data = {"id": fixture["id"], "competition": fixture["competition"], "kickoff": fixture["kickoff"],
            "sources": {"uefa": {"id": int(match["id"]), "fetched_at": fetched_at, "score": fixture["score"]}},
            "physical": physical, "heat": heat, "positions": positions}
    validate_payload(data, "match_events")
    validate_match_events(data, fixture)
    return data


def fetch_uefa(data_dir, cache_dir, *, src=None, slugs=None):
    if "champions-league" not in _active_slugs(src, slugs):
        return
    now = datetime.now(timezone.utc)
    try:
        fixtures = json.loads((data_dir / "matches/champions-league.json").read_text())["matches"]
        season = json.loads((data_dir / "champions-league.json").read_text())["season"][:4]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"WARNING: UEFA: {exc}")
        return
    mapped = published = total = 0
    with Fetcher("UEFA", {"User-Agent": "Mozilla/5.0"}) as fetcher:
        for row in fixtures:
            if row["status"] != "FINISHED":
                continue
            total += 1
            fixture = {**row, "competition": "champions-league"}
            try:
                path = data_dir / "match" / season / "champions-league" / f"{row['id']}.json"
                existing = json.loads(path.read_text()) if path.exists() else {}
                if "uefa" in existing.get("sources", {}):
                    mapped += 1
                    continue
                attempt = cache_dir / "fixtures" / season / f"{row['id']}.json"
                failed = attempt.exists()
                if failed and now > datetime.fromisoformat(row["kickoff"]) + timedelta(days=7):
                    raise ValueError("unmapped/unpublished: retry window expired")
                write_json(attempt, {"failed": True, "fetched_at": now.isoformat()})
                listing = fetcher.raw(cache_dir / "matches" / f"{season}.json",
                                      f"{UEFA_MATCHES}?competitionId=1&seasonYear={int(season) + 1}&offset=0&limit=500", retry=True)
                match = find_match(listing["payload"], fixture)
                mapped += 1
                mid = match["id"]
                teams = fetcher.raw(cache_dir / "team" / f"{mid}.json", f"{UEFA_STATS}/team-statistics/{mid}", failed)
                players = fetcher.raw(cache_dir / "player" / f"{mid}.json", f"{UEFA_STATS}/player-statistics/{mid}", failed)
                lineups = fetcher.raw(cache_dir / "lineups" / f"{mid}.json", f"{UEFA_MATCHES}/{mid}/lineups", failed)
                derived = derive_uefa(match, teams["payload"], players["payload"], lineups["payload"], fixture,
                                      max(item["fetched_at"] for item in (listing, teams, players, lineups)))
                merge_detail(path, derived, fixture)
                attempt.unlink()
                published += 1
            except (requests.RequestException, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                print(f"WARNING: UEFA match {row['id']} ({row['kickoff'][:10]} {row['home']} v {row['away']}): {exc}")
    sizes = [(p.stat().st_size, p) for p in (data_dir / "match" / season / "champions-league").glob("*.json")]
    largest = f"; largest file: {max(sizes)[1].name}, {max(sizes)[0]:,} bytes" if sizes else ""
    print(f"UEFA: {fetcher.fetched} requests, {published} match files published; season: {mapped}/{total} score-checked mappings{largest}")


def _team_xg(payload):
    for cat in payload.get("splits", {}).get("categories", []):
        for stat in cat.get("stats", []):
            if stat["name"] == "expectedGoals" and stat.get("value") is not None:
                return round(float(stat["value"]), 2)
    return None


def fetch_ucl_xg(forecasts, cache_dir, short_name=None):
    if short_name is None:
        from build_site_data import short_name
    display = forecasts.get("display_names", {})
    label = lambda t: short_name(display.get(t, t))
    last, fetched, found, total = 0.0, 0, {}, 0
    site_url = f"{ESPN_SITE}/{LEAGUES['champions-league']}"
    boards = {}

    def get(path, url, keep):
        nonlocal last, fetched
        if path.exists() and keep(payload := json.loads(path.read_text())["payload"]):
            return payload
        time.sleep(max(0, 1 - (time.monotonic() - last)))
        last = time.monotonic()
        fetched += 1
        response = requests.get(url, timeout=30, allow_redirects=False)
        response.raise_for_status()
        payload = response.json()
        if keep(payload):
            write_json(path, {"fetched_at": datetime.now(timezone.utc).isoformat(), "payload": payload})
        return payload

    def complete(board):
        return all(e["competitions"][0]["status"]["type"]["completed"] for e in board["events"])

    def checked_event(board, fixture):
        event = find_event(board, fixture)
        return event, check_score(event, fixture)

    def scoreboard_event(day, fixture):
        if day in boards:
            try:
                return checked_event(boards[day], fixture)
            except (ValueError, KeyError, TypeError, IndexError):
                # A partial scoreboard may have changed since the previous fixture.
                if complete(boards[day]):
                    raise
                del boards[day]
        boards[day] = get(cache_dir / "scoreboards" / f"{day}.json", f"{site_url}/scoreboard?dates={day}", complete)
        return checked_event(boards[day], fixture)

    for match in forecasts["matches"]:
        if match["status"] != "FINISHED":
            continue
        total += 1
        fixture = {"kickoff": match["utcDate"], "home": label(match["homeTeam"]), "away": label(match["awayTeam"]),
                   "score": [int(match["homeGoals"]), int(match["awayGoals"])]}
        try:
            day = fixture["kickoff"][:10].replace("-", "")
            event, sides = scoreboard_event(day, fixture)
            xg = [_team_xg(get(cache_dir / "teams" / f"{event['id']}-{side['id']}.json",
                               f"{ESPN_CORE}/events/{event['id']}/competitions/{event['id']}/competitors/{side['id']}/statistics",
                               lambda p: bool(_team_xg(p)))) for side in sides]
            if None in xg or xg == [0.0, 0.0]:
                raise ValueError("ESPN has no team xG")
            found[str(match["id"])] = {"espn": int(event["id"]), "xg": xg}
        except (requests.RequestException, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            print(f"WARNING: ESPN xG match {match['id']} ({fixture['kickoff'][:10]} {fixture['home']} v {fixture['away']}): {exc}")
    print(f"ESPN UCL xG: {fetched} requests, {len(found)}/{total} finished fixtures")
    return {"source": "espn", "matches": found}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Fetch finished match detail and UCL ESPN xG once, without changing forecasts.")
    parser.add_argument("--src", type=Path)
    parser.add_argument("--data", type=Path, default=Path("site/data"))
    parser.add_argument("--competitions", nargs="+", choices=list(COMPETITIONS))
    parser.add_argument("--espn-cache", type=Path, default=Path(".cache/espn/matches"))
    parser.add_argument("--uefa-cache", type=Path, default=Path(".cache/uefa"))
    parser.add_argument("--xg-cache", type=Path, default=Path(".cache/espn/ucl-xg"))
    parser.add_argument("--provider", choices=("all", "espn", "uefa", "ucl-xg"), default="all")
    args = parser.parse_args(argv)
    if args.provider == "ucl-xg":
        src = args.src or Path("out/site")
        path = src / "cl_match_forecasts.json"
        if not path.exists():
            print("No Champions League forecasts; skipping ESPN xG")
            return
        write_json(src / "cl_espn_xg.json", fetch_ucl_xg(json.loads(path.read_text()), args.xg_cache))
        return
    # Keep each provider's own one-request-per-second limit.
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(fetch, args.data, cache, src=args.src, slugs=args.competitions)
                for name, fetch, cache in (("espn", fetch_espn, args.espn_cache), ("uefa", fetch_uefa, args.uefa_cache))
                if args.provider in ("all", name)]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
