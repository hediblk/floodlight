import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import hashlib
import html
import json
import math
from pathlib import Path
import re
from urllib.request import urlopen

from dotenv import load_dotenv

from standing_prediction.data import FootballDataClient
from standing_prediction.squads import (
    FORMATIONS, aliases, birth_date, identify_appearance, match_player, match_squads,
    name_score, name_tokens, player_index, select_xi,
)
from standing_prediction.utils import digest as sha256, normalize_team
from validate_site_data import COMPETITIONS as SLUG_CODES, validate_payload

ROOT = Path(__file__).resolve().parents[1]
COMPETITIONS = {code: slug for slug, code in SLUG_CODES.items()}
EA_SOURCE = "https://raw.githubusercontent.com/LakshmiKanth11/EA_FC_ANALYSIS/c0b2542d9fcae72d2c538a472a30ee57c4e7c75e/EA_FC_PLAYERS_DATASET_AND_%20DASHBOARD/data/players.csv"
EA_ATTRS = ("positions", "pace", "shooting", "passing", "dribbling", "defending", "physical")


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def ea_date(value):
    return birth_date(value) or datetime.strptime(value, "%d-%m-%Y").date().isoformat()


def ea_block(ea):
    return {"id": ea["id"], "overall": ea["rating"], **{k: ea[k] for k in EA_ATTRS}} if ea else None


def load_players(path):
    required = {"player_id", "first_name", "last_name", "common_name", "birthdate", "overall_rating",
                "position", "alternate_positions", "club", "gender", "edition", "snapshot_date"}
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        cols = set(reader.fieldnames or ())
        if not required <= cols:
            raise ValueError(f"EA CSV missing columns: {sorted(required - cols)}")
        editions, snapshots, records = set(), set(), []
        for row in reader:
            editions.add(row["edition"])
            snapshots.add(ea_date(row["snapshot_date"]))
            if row["gender"] != "Men's Football":
                continue
            rating = int(row["overall_rating"]) if row["overall_rating"].isdigit() else None
            records.append({
                "id": int(row["player_id"]), "name": f"{row['first_name']} {row['last_name']}".strip(),
                "common_name": row["common_name"], "dob": ea_date(row["birthdate"]),
                "rating": rating if rating is not None and 1 <= rating <= 99 else None,
                "positions": list(dict.fromkeys(re.findall(r"[A-Z]+", row["position"] + " " + row["alternate_positions"]))),
                "dataset_club": row["club"],
                **{k: int(row[c]) if row.get(c, "").isdigit() else None
                   for k, c in (("pace", "pace"), ("shooting", "shooting"), ("passing", "passing"),
                                ("dribbling", "dribbling"), ("defending", "defending"), ("physical", "physicality"))},
            })
    if len(editions) != 1 or len(snapshots) != 1:
        raise ValueError("Use one EA edition and snapshot per baseline; do not mix rating scales or vintages.")
    if not records:
        raise ValueError("EA CSV has no men's player records.")
    return records, {"edition": next(iter(editions)), "snapshot_date": next(iter(snapshots))}


def rosters(code, cache_dir, roster_date, offline, archive):
    cutoff = datetime.fromisoformat(roster_date).replace(tzinfo=timezone.utc) + timedelta(days=1)
    snapshots = []
    for directory in dict.fromkeys((cache_dir, archive)):
        for path in directory.glob(f"*/{code}.json"):
            data = json.loads(path.read_text())
            observed = datetime.fromisoformat(data["fetched_at"])
            if observed < cutoff:
                snapshots.append((observed, path, data))
    latest = max(snapshots, key=lambda row: row[0]) if snapshots else None
    now = datetime.now(timezone.utc)
    if latest and (offline or now - latest[0] < timedelta(days=7)):
        observed, path, data = latest
    else:
        if offline:
            raise ValueError(f"Missing roster snapshot: {code} at {roster_date}")
        payload = FootballDataClient(use_cache=False).get(f"/competitions/{code}/teams")
        observed = datetime.now(timezone.utc)
        data = {"fetched_at": observed.isoformat(),
                "url": f"https://api.football-data.org/v4/competitions/{code}/teams", "payload": payload}
        path = cache_dir / observed.date().isoformat() / f"{code}.json"
        if path.exists():
            raise ValueError(f"Refusing to replace roster observation: {path}")
        write_json(path, data)
    archived = archive / observed.date().isoformat() / f"{code}.json"
    if archived.exists():
        if archived.read_bytes() != path.read_bytes():
            raise ValueError(f"Immutable roster differs: {archived}")
    else:
        archived.parent.mkdir(parents=True, exist_ok=True)
        archived.write_bytes(path.read_bytes())
    return {**data, "sha256": sha256(archived),
            "snapshot": f"data/players/rosters/{observed.date().isoformat()}/{code}.json"}


def publish_clubs(clubs, sources, dataset, args):
    catalog = json.loads((args.site_data / "clubs.json").read_text())["clubs"]
    overrides = json.loads(args.overrides.read_text())
    if set(clubs) != {club["id"] for club in catalog}:
        raise ValueError("Squad club set differs from clubs.json; publish all six competitions together.")
    pending = []
    for entry in catalog:
        club = clubs[entry["id"]]
        code = max((c for c, (_, _, sup) in sources.items() if club["id"] in sup),
                   key=lambda c: datetime.fromisoformat(sources[c][1]["fetched_at"]))
        published, source, _ = sources[code]
        season = published["season"][:4]
        players = [{**{k: row[k] for k in ("id", "name", "dob", "provider_position", "status", "method")},
                    "ea": ea_block(row["ea"]),
                    **{k: row[k] for k in ("reason", "identity_override") if k in row}} for row in club["players"]]
        xi = club["best_xi"]
        applied = {str(row["id"]): overrides[str(row["id"])] for row in club["players"] if str(row["id"]) in overrides}
        data = {
            "slug": entry["slug"], "club_id": club["id"], "name": club["name"], "season": season,
            "ratings": {"source": "EA SPORTS FC", **dataset},
            "roster": {"source": "football-data.org", "status": "available" if players else "unavailable",
                       "observed_at": source["fetched_at"], **{k: source[k] for k in ("url", "sha256", "snapshot")}},
            "identity_overrides_sha256": hashlib.sha256(json.dumps(applied, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
            "method": "ea-position-assignment-v1",
            "coverage": {"players": len(players), "matched": club["coverage"]["matched"]},
            "ideal_xi": {"formation": xi["formation"], "status": xi["status"], "mean_overall": xi["mean_rating"],
                         "slots": [{"role": s["role"], "player": s["player_id"]} for s in xi["slots"]]},
            "players": players,
        }
        baseline_id = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()[:16]
        snapshot = args.baselines / season / entry["slug"] / f"{baseline_id}.json"
        if snapshot.exists():
            saved = json.loads(snapshot.read_text())
            if {k: v for k, v in saved.items() if k not in {"baseline_id", "generated_at"}} != data:
                raise ValueError(f"Frozen club baseline differs: {snapshot}")
            data = saved
        else:
            data.update(baseline_id=baseline_id, generated_at=datetime.now(timezone.utc).isoformat())
        path = args.site_data / "squads" / season / f"{entry['slug']}.json"
        if not players and path.exists():
            print(f"WARNING: {entry['slug']}: empty provider squad; retaining previous file.")
            continue
        if not players:
            print(f"WARNING: {entry['slug']}: provider returned an empty squad; publishing unavailable state.")
        validate_payload(data, "squad")
        pending.append((snapshot, path, data))
    for snapshot, path, data in pending:
        if not snapshot.exists():
            write_json(snapshot, data)
        previous = json.loads(path.read_text()) if path.exists() else {}
        if previous.get("baseline_id") == data["baseline_id"]:
            observed = [row for row in previous["players"] if row["status"] == "observed"]
            data = {**data, "players": data["players"] + observed,
                    **{k: previous[k] for k in ("usage", "usage_generated_at") if k in previous}}
        if not path.exists() or json.loads(path.read_text()) != data:
            write_json(path, data)


def freeze_baseline(data, out):
    baseline_id = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()[:16]
    path = out / "snapshots" / data["competition"] / f"{baseline_id}.json"
    if path.exists():
        saved = json.loads(path.read_text())
        if {k: v for k, v in saved.items() if k not in {"baseline_id", "created_at"}} != data:
            raise ValueError(f"Frozen baseline differs from its content hash: {path}")
        return saved
    data = {**data, "baseline_id": baseline_id, "created_at": datetime.now(timezone.utc).isoformat()}
    write_json(path, data)
    return data


def report(data):
    cov = data["coverage"]
    lines = [f"# {data['name']} ideal XIs", "",
             f"Baseline {data['baseline_id']}, frozen {data['created_at']}. Season {data['season']}.",
             f"EA {data['dataset']['edition']} ratings snapshot: {data['dataset']['snapshot_date']}. Squads observed: {data['roster']['fetched_at']}.", "",
             f"Matched {cov['matched']} of {cov['players']} players across {cov['clubs']} clubs.", "",
             "| Club | Matched / squad | XI | Mean overall |", "| --- | ---: | --- | ---: |"]
    for club in data["clubs"]:
        xi = club["best_xi"]
        lines.append(f"| {club['name']} | {club['coverage']['matched']} / {len(club['players'])} | {xi['status']} | {xi['mean_rating'] or '—'} |")
    for club in data["clubs"]:
        xi = club["best_xi"]
        players = {r["id"]: r for r in club["players"]}
        lines += ["", f"## {club['name']}", "", f"{xi['formation']} · {xi['status']}", "", "| Role | Player | Overall |", "| --- | --- | ---: |"]
        lines += [f"| {s['role']} | {players[s['player_id']]['name'] if s['player_id'] in players else 'Unfilled'} | {s['rating'] or '—'} |" for s in xi["slots"]]
        unresolved = [r["name"] for r in club["players"] if r["status"] != "matched"]
        if unresolved:
            lines += ["", "Unmatched or ambiguous: " + ", ".join(unresolved) + "."]
    return "\n".join(lines) + "\n"


def _match_sheet(detail, side, source):
    if source not in detail.get("sources", {}):
        return None
    if source == "understat":
        rows = detail.get("players", {}).get(side)
        return None if rows is None else [{"source_id": r["id"], "name": r["player"], "minutes": r["minutes"],
                                           "starter": r["position"] != "Sub", "xg": r["xg"], "xa": r["xa"]} for r in rows]
    physical, positions = detail.get("physical", {}).get(side), detail.get("positions", {}).get(side)
    if physical is None or positions is None:
        return None
    starters, observed = {r["id"]: r for r in positions}, {r["id"]: r for r in physical["players"]}
    if (len(positions) != 11 or len(starters) != 11 or not starters.keys() <= observed.keys()
            or any(r["player"] != observed[pid]["player"] for pid, r in starters.items())):
        return []
    rows = []
    for r in physical["players"]:
        pos = starters.get(r["id"])
        item = {"source_id": r["id"], "name": r["player"], "minutes": r["minutes"], "starter": pos is not None}
        if pos:
            item.update(avg_x=pos["x"] if side == "h" else round(1 - pos["x"], 4),
                        avg_y=pos["y"] if side == "h" else round(1 - pos["y"], 4))
        rows.append(item)
    return rows


def _valid_sheet(rows):
    return (sum(r["starter"] for r in rows) == 11 and len({r["source_id"] for r in rows}) == len(rows)
            and all(isinstance(r["minutes"], (int, float)) and not isinstance(r["minutes"], bool)
                    and math.isfinite(r["minutes"]) and 0 <= r["minutes"] <= 130 for r in rows))


def competition_usage(club, sheets, source):
    players = club["players"]
    listed = [p for p in players if p["status"] != "observed"]
    extra = {pid: p["id"] for p in players if p["status"] == "observed"
             for pid in p["providers"].get(source, {}).get("ids", [])}
    ideal = {s["player"] for s in club["ideal_xi"]["slots"] if s["player"] is not None}
    games, bindings, by_name = [], defaultdict(set), {}
    for fixture, detail, digest, side in sheets:
        rows = _match_sheet(detail, side, source)
        reason = "missing_match_sheet" if rows is None else "invalid_match_sheet" if not _valid_sheet(rows) else None
        mapped = []
        if reason is None:
            for r in rows:
                name = r["name"]
                if name not in by_name:
                    by_name[name] = identify_appearance(name, listed)
                pid = extra.get(r["source_id"], by_name[name])
                mapped.append({**r, "player": pid})
                if pid is not None:
                    bindings[r["source_id"]].add(pid)
        games.append({"fixture_id": fixture["id"], "kickoff": fixture["kickoff"],
                      "opponent_id": fixture["away_id" if side == "h" else "home_id"],
                      "status": "missing" if rows is None else "partial", "reason": reason,
                      "sheet_sha256": digest, "appearances": mapped})
    for g in games:
        rows = g["appearances"]
        counts = Counter(r["player"] for r in rows if r["player"] is not None)
        for r in rows:
            if r["player"] is not None and (counts[r["player"]] > 1 or len(bindings[r["source_id"]]) > 1):
                r["player"] = None
        if g["reason"] is None:
            g["status"] = "complete" if all(r["player"] is not None for r in rows) else "partial"
            if g["status"] == "partial":
                g["reason"] = "unmapped_appearances"
        g["starters"] = [r["player"] for r in rows if r["player"] is not None and r["starter"]]
        g["subs"] = [r["player"] for r in rows if r["player"] is not None and not r["starter"]]
        known = set(g["starters"] + g["subs"])
        g["ideal_started"] = (len(ideal & set(g["starters"])) if len(ideal) == 11 and
                              (g["status"] == "complete" or len(g["starters"]) == 11 or ideal <= known) else None)
    covered = sum(g["reason"] in (None, "unmapped_appearances") for g in games)
    totals = {}
    for p in players:
        pid = p["id"]
        obs = [r for g in games for r in g["appearances"] if r["player"] == pid]
        known = sum(g["status"] == "complete" or any(r["player"] == pid for r in g["appearances"]) for g in games)
        mins = round(sum(r["minutes"] for r in obs), 1) if known else None
        tot = {"starts": sum(r["starter"] for r in obs) if known else None,
               "sub": sum(not r["starter"] for r in obs) if known else None,
               "minutes": mins, "share": round(mins / (90 * covered), 6) if known and covered else None,
               "known_games": known, "unknown_games": len(games) - known,
               "provider_ids": sorted({r["source_id"] for r in obs})}
        if source == "understat":
            tot.update({k: round(sum(r[k] for r in obs), 4) if known else None for k in ("xg", "xa")})
        else:
            pos = [r for r in obs if "avg_x" in r]
            tot.update(avg_x=round(sum(r["avg_x"] for r in pos) / len(pos), 4) if pos else None,
                       avg_y=round(sum(r["avg_y"] for r in pos) / len(pos), 4) if pos else None)
        totals[str(pid)] = tot
    sel = select_xi(players, club["ideal_xi"]["formation"], minutes={p["id"]: totals[str(p["id"])]["minutes"] for p in players})
    return {"source": source, "games": len(games), "covered": covered,
            "fully_mapped": sum(g["status"] == "complete" for g in games), "players": totals,
            "most_used_xi": {"formation": sel["formation"], "status": sel["status"],
                             "slots": [{"role": s["role"], "player": s["player_id"]} for s in sel["slots"]]},
            "games_list": games}


def _observed_ea(names, club_name, by_token):
    # Even a given-name variant in name_score shares at least one other token.
    candidates = {ea["id"]: ea for name in names for token in name_tokens(name) for ea in by_token.get(token, ())}
    scored = [(min(s), ea) for ea in candidates.values()
              if (s := [sc for n in names if (sc := name_score(n, [ea["name"], ea["common_name"]], appearance=True)) is not None])]
    local = [(s, ea) for s, ea in scored if normalize_team(ea["dataset_club"]) == normalize_team(club_name)]
    pool = local or [(s, ea) for s, ea in scored if s == 0]
    best = [ea for s, ea in pool if s == min(x for x, _ in pool)] if pool else []
    if len(best) != 1:
        return None, None, "ambiguous_name_match" if best else "no_name_match"
    return best[0], "name_and_club" if local else "unique_name", None


def _possible_alias(name, player):
    tokens = name_tokens(name)
    if not tokens:
        return True
    compact = lambda t: "".join(sorted(name_tokens(t.replace("'", "").replace("’", "").replace("-", ""))))
    return any(name_score(name, [a], appearance=True) is not None or name_tokens(name.split()[-1]) & name_tokens(a)
               or name_tokens(a.split()[-1]) & tokens or SequenceMatcher(None, compact(name), compact(a)).ratio() >= 0.8
               for a in filter(None, aliases(player)))


def observed_players(club, usage, listed, by_token):
    identities = defaultdict(list)
    for slug, cohort in usage.items():
        for g in cohort["games_list"]:
            for r in g["appearances"]:
                identities[cohort["source"], r["source_id"]].append((slug, g, r))
    groups, qualified = {}, set()
    for (source, sid), apps in sorted(identities.items()):
        names = sorted({html.unescape(r["name"]) for _, _, r in apps})
        if any(r["player"] is not None for _, _, r in apps) or any(_possible_alias(n, p) for n in names for p in listed):
            continue
        games = defaultdict(set)
        for slug, g, _ in apps:
            games[slug].add(g["fixture_id"])
        ea, method, reason = _observed_ea(names, club["name"], by_token)
        if ea and any(p["dob"] == ea["dob"] for p in listed):
            continue
        key = ("ea", ea["id"]) if ea else ("name", tuple(sorted(name_tokens(names[0]))))
        if max(map(len, games.values())) >= 2:
            qualified.add(key)
        dates = [g["kickoff"][:10] for _, g, _ in apps]
        if key not in groups:
            groups[key] = {"id": f"observed:{source}:{sid}", "name": names[0], "dob": None,
                           "provider_position": None, "status": "observed", "source": "match_sheet",
                           "method": method, "ea": ea_block(ea), "providers": {},
                           "first_seen": min(dates), "last_seen": max(dates), **({"reason": reason} if ea is None else {})}
        p = groups[key]
        prov = p["providers"].setdefault(source, {"ids": [], "names": []})
        prov["ids"].append(sid)
        prov["names"] = sorted(set(prov["names"]) | set(names))
        p["first_seen"], p["last_seen"] = min(p["first_seen"], min(dates)), max(p["last_seen"], max(dates))
    assigned = {p["ea"]["id"] for p in listed if p["ea"]}
    return [p for k, p in groups.items() if k in qualified and all(len(v["ids"]) == 1 for v in p["providers"].values())
            and not (p["ea"] and p["ea"]["id"] in assigned)]


def build_usage(club, data_dir, ea_records, by_token):
    players = [{**r, "ea": {**ea_records[r["ea"]["id"]], "rating": r["ea"]["overall"],
                            "positions": r["ea"]["positions"]} if r["ea"] else None}
               for r in club["players"] if r["status"] != "observed"]
    usage, inputs = {}, {}
    for slug in SLUG_CODES:
        table = json.loads((data_dir / f"{slug}.json").read_text())
        if table["season"][:4] != club["season"] or club["club_id"] not in {r["id"] for r in table["teams"]}:
            continue
        fixtures = sorted((r for r in json.loads((data_dir / "matches" / f"{slug}.json").read_text())["matches"]
                           if r["status"] == "FINISHED" and club["club_id"] in (r["home_id"], r["away_id"])),
                          key=lambda r: (r["kickoff"], r["id"]))
        sheets = []
        for f in fixtures:
            path = data_dir / "match" / club["season"] / slug / f"{f['id']}.json"
            detail = json.loads(path.read_text()) if path.exists() else {}
            if detail and (detail["id"] != f["id"] or detail["competition"] != slug or detail["kickoff"] != f["kickoff"]):
                raise ValueError(f"Match identity differs: {path}")
            sheets.append((f, detail, sha256(path) if path.exists() else None, "h" if f["home_id"] == club["club_id"] else "a"))
        source = "uefa" if slug == "champions-league" else "understat"
        inputs[slug] = (sheets, source)
        usage[slug] = competition_usage({**club, "players": players}, sheets, source)
    observed = observed_players(club, usage, players, by_token)
    club["players"] = [p for p in club["players"] if p["status"] != "observed"] + observed
    if observed:
        players += [{**p, "ea": {**p["ea"], "rating": p["ea"]["overall"]} if p["ea"] else None} for p in observed]
        usage = {slug: competition_usage({**club, "players": players}, sheets, source) for slug, (sheets, source) in inputs.items()}
    return usage


def run_usage(site_data, players_path, records):
    ea_records, file_digest = {r["id"]: r for r in records}, sha256(players_path)
    by_token = defaultdict(list)
    for ea in ea_records.values():
        for token in name_tokens(ea["name"]) | name_tokens(ea["common_name"]):
            by_token[token].append(ea)
    catalog = json.loads((site_data / "clubs.json").read_text())
    paths = sorted((site_data / "squads" / catalog["season"][:4]).glob("*.json"))
    if {p.stem for p in paths} != {c["slug"] for c in catalog["clubs"]}:
        raise ValueError("Squad files differ from the club catalog; refusing partial season usage.")
    pending = []
    for path in paths:
        club = json.loads(path.read_text())
        if club["ratings"]["sha256"] != file_digest:
            raise ValueError(f"EA aliases differ from frozen squad input: {path}")
        old_players = club["players"]
        usage = build_usage(club, site_data, ea_records, by_token)
        if club.get("usage") != usage or old_players != club["players"]:
            club.update(usage=usage, usage_generated_at=datetime.now(timezone.utc).isoformat())
            pending.append((path, club))
        validate_payload(club, "squad")
    for path, club in pending:
        write_json(path, club)
    print(f"Squad usage: {len(pending)} files updated; frozen EA baselines unchanged.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Match squads to EA ratings, freeze ideal XIs, and compute season usage.")
    parser.add_argument("--players", type=Path, default=ROOT / ".cache/players/ea/fc27-2026-09-12.csv")
    parser.add_argument("--download-players", action="store_true")
    parser.add_argument("--source-url")
    parser.add_argument("--competition", nargs="+", choices=COMPETITIONS, default=list(COMPETITIONS))
    parser.add_argument("--formation", choices=FORMATIONS, default="4-3-3")
    parser.add_argument("--site-data", type=Path, default=ROOT / "site/data")
    parser.add_argument("--overrides", type=Path, default=ROOT / "data/players/identity_overrides.json")
    parser.add_argument("--roster-cache", type=Path, default=ROOT / ".cache/players/rosters")
    parser.add_argument("--roster-archive", type=Path, default=ROOT / "data/players/rosters")
    parser.add_argument("--baselines", type=Path, default=ROOT / "data/players/baselines")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--usage", action="store_true", help="Also rebuild per-competition season usage after publishing")
    parser.add_argument("--usage-only", action="store_true", help="Only rebuild season usage for already published squad files")
    parser.add_argument("--roster-date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "out/squads")
    args = parser.parse_args(argv)
    if args.roster_date != datetime.now(timezone.utc).date().isoformat() and not args.offline:
        parser.error("An older --roster-date requires --offline; current squads cannot reconstruct past squads.")
    expected = (ROOT / "data/players/ea.sha256").read_text().strip()
    if args.download_players and (not args.players.is_file() or sha256(args.players) != expected):
        with urlopen(EA_SOURCE, timeout=90) as response:
            content = response.read()
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError("Downloaded EA CSV sha256 mismatch; keeping previous squad files.")
        args.players.parent.mkdir(parents=True, exist_ok=True)
        args.players.write_bytes(content)
    if (args.publish or args.usage_only) and sha256(args.players) != expected:
        raise ValueError("EA CSV sha256 mismatch; keeping previous squad files.")
    records, metadata = load_players(args.players)
    if args.usage_only:
        run_usage(args.site_data, args.players, records)
        return 0
    overrides = json.loads(args.overrides.read_text())
    load_dotenv(ROOT / ".env")
    teams, sources, observed_at = {}, {}, {}
    for code in dict.fromkeys(args.competition):
        published = json.loads((args.site_data / f"{COMPETITIONS[code]}.json").read_text())
        source = rosters(code, args.roster_cache, args.roster_date, args.offline, args.roster_archive)
        payload = source["payload"]
        if payload["competition"]["code"] != code or payload["season"]["startDate"][:4] != published["season"][:4]:
            raise ValueError(f"{code}: roster competition/season differs from the published competition.")
        supported = {t["id"]: t for t in published["teams"]}
        found = {t["id"]: t for t in payload["teams"] if t["id"] in supported}
        if found.keys() != supported.keys() or (not args.publish and any(not t["squad"] for t in found.values())):
            raise ValueError(f"{code}: missing supported clubs or empty squads; refusing a partial roster.")
        for tid, team in found.items():
            if not isinstance(team.get("squad"), list):
                raise ValueError(f"{code}: invalid squad for team {tid}.")
            observed = datetime.fromisoformat(source["fetched_at"])
            if tid in teams and teams[tid]["squad"] != team["squad"] and (not args.publish or observed_at[tid] == observed):
                raise ValueError(f"Conflicting squad snapshots for team {tid}.")
            if tid not in teams or observed > observed_at[tid]:
                teams[tid], observed_at[tid] = team, observed
        sources[code] = (published, source, supported)
    source_url = args.source_url or (EA_SOURCE if args.publish or args.download_players or args.players == parser.get_default("players") else None)
    dataset = {"file": args.players.name, "sha256": sha256(args.players), "rows": len(records), "url": source_url, **metadata}
    index, conflicts = player_index(records), set()
    if args.publish:
        counts = Counter(r["id"] for t in teams.values() for r in t["squad"])
        conflicts = {pid for pid, cnt in counts.items() if cnt > 1}
        for t in teams.values():
            ids = [r["id"] for r in t["squad"]]
            if len(ids) != len(set(ids)):
                raise ValueError(f"Repeated player ID within squad {t['id']}.")
    clean = [{**t, "squad": [r for r in t["squad"] if r["id"] not in conflicts]} for t in teams.values()]
    clubs = {c["id"]: c for c in match_squads(clean, index, overrides)}
    for tid, team in teams.items():
        for row in team["squad"]:
            if row["id"] in conflicts:
                print(f"WARNING: {team['name']}: ambiguous club membership for {row['name']} ({row['id']}).")
                p = match_player(row, {})
                p.update(status="ambiguous", reason="provider_id_in_multiple_clubs")
                clubs[tid]["players"].append(p)
    for club in clubs.values():
        club["best_xi"] = select_xi(club["players"], args.formation)
        club["coverage"] = {**Counter(r["status"] for r in club["players"])}
        club["coverage"].setdefault("matched", 0)
    if args.publish:
        publish_clubs(clubs, sources, dataset, args)
        if args.usage:
            run_usage(args.site_data, args.players, records)
    for code, (published, source, supported) in sources.items():
        selected = [{**clubs[tid], "slug": supported[tid]["slug"]} for tid in sorted(supported)]
        data = {"competition": code, "name": published["name"], "season": published["season"], "dataset": dataset,
                "method": "ea-position-assignment-v1", "identity_overrides_sha256": sha256(args.overrides),
                "roster": {k: source[k] for k in ("fetched_at", "url", "sha256")},
                "coverage": {"clubs": len(selected), "players": sum(len(c["players"]) for c in selected),
                             "matched": sum(c["coverage"]["matched"] for c in selected)}, "clubs": selected}
        data = freeze_baseline(data, args.out)
        write_json(args.out / f"{code}.json", data)
        (args.out / f"{code}.md").write_text(report(data), encoding="utf-8")
        print(f"{code}: {data['coverage']}, baseline {data['baseline_id']} -> {args.out / (code + '.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
