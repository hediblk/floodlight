import argparse
from collections import defaultdict
from datetime import date, timedelta
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from zoneinfo import ZoneInfo

from tennis.draw import forecast_draw
from tennis.evaluation import eligible
from tennis.ratings import Calibration, Ratings
from validate_tennis_data import (
    METADATA, RESULT, TOURS, check_event, event_file, load, require, unique, utc, validate,
)


# The ratings use Jeff Sackmann's data (through the mirror), so they share its licence.
LICENCE = {
    "name": "CC BY-NC-SA 4.0", "url": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
    "credit": "Ratings use Jeff Sackmann's tennis data (tennis-sackmann-archive mirror), "
              "ESPN results and tennis-data.co.uk tournament details.",
}


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False,
                               ensure_ascii=False) + "\n", encoding="utf-8")


# Export mode controls the candidate site. Only an acknowledged deploy can prove publication.
MODE = "rehearsal"


def header(at):
    return {"schema_version": 1, "generated_at": at, "mode": MODE}


def person(row):
    return {"name": row["name"], "country": row.get("country") or None}


def status(event, at):
    today = utc(at).astimezone(ZoneInfo(event.get("tz") or "UTC")).date()
    if not event.get("start") or not event.get("end"):
        return "unknown"
    if today < date.fromisoformat(event["start"]):
        return "upcoming"
    return "recent" if today > date.fromisoformat(event["end"]) else "current"


def match_row(row):
    return {
        "id": row["id"], "round": row.get("round"), "slot": row.get("slot"),
        "scheduled": row.get("scheduled_at"), "court": row.get("court") or None,
        "status": row["status"], "players": row["player_ids"], "score": row.get("score") or [],
        "winner": row.get("winner_id"), "retired": row["status"] == "retired",
        "qualifying": row["qualifying"], "p": None, "at": None,
        "final_seen_at": row.get("final_seen_at"), "best_of": row.get("best_of"), "surface": row.get("surface"),
    }


def qualifier_mix(event, ratings, seats, placed):
    """Each open seat's mix of the players still alive in qualifying, or None if unknown."""
    qual = [m for m in event["matches"] if m["qualifying"]]
    if not qual or any(m["round"] not in ("Q1", "Q2", "Q3") for m in qual):
        return None
    entrants = {p for m in qual if m["round"] == "Q1" for p in m["players"]}
    lost = {p for m in qual if m["winner"] for p in m["players"] if p != m["winner"]}
    # Qualifiers already in the main draw count; lucky losers (who lost) don't.
    qualifiers = seats + len(placed & {p for m in qual for p in m["players"]} - lost)
    # Slams play three qualifying rounds and label them Q1-Q3; other events
    # play two, labelled Q1 and Q3. Before Q2 is listed, count from the field.
    rounds = 3 if any(m["round"] == "Q2" for m in qual) else round(len(entrants) / qualifiers).bit_length() - 1
    if rounds not in (2, 3) or len(entrants) != qualifiers * 2 ** rounds:
        return None
    wins = defaultdict(int)
    for m in qual:
        if m["winner"]:
            wins[m["winner"]] += 1
    alive = sorted({p for m in qual for p in m["players"]} - lost - placed)
    win = lambda a, b: ratings.probability(a, b, event["surface"], 3, qualifying=True)
    odds = {}
    for p in alive:
        left = rounds - wins[p]
        if left <= 0:
            odds[p] = 1.0
            continue
        pending = next((m for m in qual if not m["winner"] and p in m["players"]), None)
        chance = 1.0
        if pending:
            chance, left = win(p, next(q for q in pending["players"] if q != p)), left - 1
        # Later opponents are unknown: use the average chance against the live field.
        others = [q for q in alive if q != p]
        if left and others:
            chance *= (sum(win(p, q) for q in others) / len(others)) ** left
        odds[p] = chance
    sure = [p for p, x in odds.items() if x == 1.0]
    rest = sum(x for x in odds.values() if x < 1.0)
    target = seats - len(sure)
    if target < 0 or (target and not rest):
        return None
    # Scale the uncertain chances so that exactly the open seats are filled.
    weights = {p: (1.0 if x == 1.0 else x * target / rest) / seats for p, x in odds.items()}
    return {p: w for p, w in weights.items() if w > 0}


def draw_forecast(event, bracket, ratings):
    if not bracket or not bracket.get("available") or not event["surface"] or not event["best_of"]:
        return [], {}
    entrants = event["draw_size"]
    size = bracket.get("seat_count") or entrants
    if (not entrants or not size or size < 2 or size > 256 or size & (size - 1)
            or not size // 2 < entrants <= size or bracket.get("progression_mismatches")):
        return [], {}
    depth = size.bit_length() - 1
    rounds = ([f"R{i}" for i in range(1, depth - 2)] + ["QF", "SF", "F"])[-depth:]
    matches = {m["id"]: m for m in event["matches"] if not m["qualifying"]}
    slots = [None] * size
    listed = set()  # first-round matches present in the bracket
    draw, winners = [], {}
    for row in bracket["rows"]:
        m = matches.get(row["match_id"])
        players = [p["id"] for p in row["players"]]
        # A row whose players are still unknown (a qualifier seat, a later round)
        # is pending: it may have no scoreboard match yet, and never has a result.
        if (len(players) != 2 or row["round"] not in rounds
                or (m and (set(players) != set(m["players"]) or row["slot"] != m["slot"] or row["round"] != m["round"]))
                or (not m and None not in players and any(m2["round"] == row["round"] and m2["slot"] == row["slot"]
                                                          for m2 in matches.values()))):
            return [], {}
        rnd, slot = rounds.index(row["round"]) + 1, row["slot"]
        if type(slot) is not int or slot < 0 or slot >= size >> rnd:
            return [], {}
        if rnd == 1:
            slots[slot * 2:slot * 2 + 2] = players
            listed.add(slot)
        if m and m["winner"]:
            winners[rnd, slot] = m["winner"]
        draw.append({**row, "players": players, "seeds": [p.get("seed") for p in row["players"]],
                     "entries": [p.get("entry") for p in row["players"]]})
    if (not set(matches) <= {r["match_id"] for r in draw}
            or len({(r["round"], r["slot"]) for r in draw}) != len(draw)):
        return [], {}
    # Legacy ESPN pages omit byes. A complete first-round census and the
    # player already listed in round two uniquely identify each bye.
    holes = set(range(size // 2)) - listed
    if len(holes) != size - entrants:
        return [], {}
    if holes:
        for row in draw:
            if row["round"] != rounds[1]:
                continue
            a = 2 * row["slot"]
            missing = holes.intersection((a, a + 1))
            if len(missing) != 1:
                continue
            slot = missing.pop()
            bye = set(row["players"]) - {winners.get((1, slot ^ 1)), None}
            if len(bye) == 1:
                slots[2 * slot] = winners[1, slot] = bye.pop()
        if any(slots[2 * slot] is None for slot in holes):
            return [], {}
    known = [p for p in slots if p is not None]
    if len(set(known)) != len(known):
        return [], {}
    # Empty seats outside the byes wait for qualifiers.
    open_seats = [i for i, p in enumerate(slots) if p is None and i // 2 not in holes]
    if len(known) + len(open_seats) != entrants:
        return [], {}
    for row in draw:
        rnd = rounds.index(row["round"]) + 1
        feeders = {winners.get((rnd - 1, row["slot"] * 2 + i)) for i in (0, 1)}
        if rnd > 1 and not set(row["players"]) - {None} <= feeders:
            return [], {}
    entries = list(slots)
    if open_seats:
        mix = qualifier_mix(event, ratings, len(open_seats), set(known))
        if not mix:
            return [], {}
        # Every open seat takes the same mix. Tag candidates by seat so the engine
        # keeps the seats apart, then add their chances back together.
        for seat in open_seats:
            entries[seat] = {f"{p}~{seat}": w for p, w in mix.items()}
    base = lambda key: key.split("~")[0]
    # Seats are mixed independently, so two open seats drawn together can both hold
    # the same qualifier. That pairing can't happen; an even chance keeps the mass whole.
    chance = lambda a, b: 0.5 if base(a) == base(b) else ratings.probability(
        base(a), base(b), event["surface"], event["best_of"])
    reach = {}
    for key, values in forecast_draw(entries, chance, winners=winners).items():
        total = reach.setdefault(base(key), [0.0] * len(values))
        for i, v in enumerate(values):
            total[i] += v
    return draw, {pid: [round(min(1.0, p), 7) for p in values] for pid, values in reach.items()}


def read_published_baseline(path, deployed_at, at):
    require(bool(path) == bool(deployed_at), "supply both a published baseline and its deployment time")
    if path is None:
        return {}, {}, None
    deployed = utc(deployed_at)
    require(not path.is_symlink() and not any(p.is_symlink() for p in path.rglob("*")),
            "unexpected symlink in published baseline")
    index = validate(path)
    require(utc(index["generated_at"]) <= deployed < utc(at), "invalid published baseline deployment time")
    if index["mode"] != "published" or index["source"] != "snapshot":
        return {}, {}, None
    events = {}
    for group in index["tours"].values():
        for info in group:
            event = load(path / info["file"])
            if event["mode"] == "published":
                events[event["id"]] = {m["id"]: m for m in event["matches"]}
    receipts = {}
    for file in (path / "history").glob("*/tennis-forecasts/*.json"):
        receipts[file.relative_to(path)] = {
            mid: r for mid, r in load(file).items()
            if r["mode"] == "published" and r.get("published_at") and utc(r["published_at"]) <= deployed
        }
    return events, receipts, deployed


def freeze_candidate(match, candidate, at, started, deployed):
    if not candidate or not candidate["p"] or candidate["players"] != match["players"] or not match["scheduled"]:
        return False
    origin = utc(candidate["at"])
    scheduled = utc(match["scheduled"])
    if origin >= scheduled or (started and origin >= utc(started)):
        return False
    if deployed is None:
        return MODE == "rehearsal"
    # A site can show a pre-match estimate after the match has already started.
    # Check the successful deployment, not just the candidate's origin time.
    return (candidate["status"] in {"scheduled", "delayed", "postponed"} and started
            and origin <= deployed < min(scheduled, utc(candidate["scheduled"]), utc(started), utc(at)))


def make_event(meta, rows, players, bracket, ratings, old, receipts, at, source, observed, published, deployed):
    event = {**meta, **header(at), "status": status(meta, at), "model": ratings.model_id,
             "source": source, "players": dict(old.get("players", {})), "matches": [],
             "history": old.get("history", [])}
    event["slug"] = str(meta["espn_id"])
    event["file"] = event_file(event)
    previous = {m["id"]: m for m in old.get("matches", [])}
    for row in rows:
        m = match_row(row)
        mid, pair, scheduled = m["id"], m["players"], m["scheduled"]
        for pid in pair:
            event["players"][pid] = person(players[pid])
        earlier = previous.get(mid)
        started = row.get("started_seen_at")
        current = not observed or utc(row["last_seen_at"]) == observed
        candidate = published.get(mid) if MODE == "published" else earlier
        first_evidence = started or row.get("final_seen_at")
        if (current and source == "snapshot" and mid not in receipts
                and m["status"] in {"completed", "retired", "in_progress", "suspended"}
                and freeze_candidate(m, candidate, at, first_evidence, deployed)):
            receipts[mid] = {**header(candidate["at"]), "scheduled": scheduled, "players": pair,
                             "p": candidate["p"], "model": candidate["model"], "event_id": meta["id"]}
            if deployed:
                receipts[mid]["published_at"] = deployed.isoformat()
        receipt = receipts.get(mid)
        if receipt:
            if (receipt["players"] == pair and receipt["event_id"] == meta["id"] and scheduled
                    and utc(receipt["generated_at"]) < utc(scheduled)):
                m.update(p=receipt["p"], at=receipt["generated_at"], model=receipt["model"])
        elif (current and not started and m["status"] == "scheduled" and scheduled and utc(at) < utc(scheduled)
              and row.get("best_of") and row.get("surface")):
            p = ratings.probability(*pair, row["surface"], row["best_of"], qualifying=m["qualifying"])
            m.update(p=[round(p, 7), round(1 - p, 7)], at=at, model=ratings.model_id)
        elif (not started and earlier and earlier["players"] == pair and earlier["p"] and scheduled
              and utc(earlier["at"]) < utc(scheduled) and m["status"] in {"scheduled", "delayed", "postponed"}):
            # Retain the pre-match candidate without freezing it just because the clock passed.
            m.update(p=earlier["p"], at=earlier["at"], model=earlier["model"])
        event["matches"].append(m)
    # Players drawn before the scoreboard lists their match still need a name.
    for row in (bracket or {}).get("rows", []) if (bracket or {}).get("available") else []:
        for entrant in row["players"]:
            pid = entrant["id"]
            if pid and pid not in event["players"]:
                event["players"][pid] = person(players[pid]) if pid in players else {
                    "name": entrant.get("name") or "To be decided", "country": None}
    try:
        event["draw"], event["reach"] = draw_forecast(event, bracket, ratings)
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        print(f'Ignoring invalid draw {meta["id"]}: {exc}', file=sys.stderr)
        event["draw"], event["reach"] = [], {}
    if event["reach"]:
        history = event["history"]
        if not history or utc(history[-1]["at"]).date() != utc(at).date():
            history.append({"at": at, "reach": event["reach"]})
    check_event(event)
    return event


def rankings(stage, tour, ratings, players, at, events):
    path = stage / f"players-{tour}.json"
    prior = {p["id"]: p["history"] for p in load(path)["players"]} if path.exists() else {}
    rows = [r for r in ratings.rows() if r["tour"] == tour]
    today = utc(at).date()
    week = (today - timedelta(days=today.weekday())).isoformat()
    since = (today - timedelta(weeks=52)).isoformat()
    ranked = lambda r: r["n"] >= 20 and r["last_match"] >= since
    played = defaultdict(list)
    for info in reversed(events):  # newest start first
        event = load(stage / info["file"])
        for pid in {p for row in event["matches"] + event["draw"] for p in row["players"] if p}:
            played[pid].append(info["id"])
    board, rank = [], 0
    for row in sorted(rows, key=lambda r: (not ranked(r), -r["overall"], r["id"])):
        pid = row["id"]
        history = prior.get(pid, [])
        place = None
        if ranked(row):
            place = rank = rank + 1
            if rank <= 300 and (not history or history[-1]["week"] != week):
                history.append({"week": week, "overall": row["overall"]})
        board.append({**row, **person(players[pid]), "rank": place, "history": history, "events": played[pid][:3]})
    save(path, {**header(at), "tour": tour, "players": board, "model": ratings.model_id, "licence": LICENCE})


def build(stage, data, at, *, replay=False, history=None, calibration=None, published_baseline=None, published_at=None):
    require(MODE != "published" or not replay, "replays cannot be published")
    require(MODE == "published" or not (published_baseline or published_at),
            "publication acknowledgement requires published mode")
    published, acknowledged, deployed = read_published_baseline(published_baseline, published_at, at)
    index = validate(stage) if (stage / "index.json").exists() else {"tours": dict.fromkeys(TOURS, [])}
    source = "replay" if replay else "snapshot"
    observed = utc(data["observed_at"]) if data.get("observed_at") else None
    if observed:
        require(not replay and observed < utc(at), "observations must precede snapshot origin")
        if index.get("generated_at"):
            require(observed >= utc(index["generated_at"]), "stale ledger capture")
    if "generated_at" in index:
        require(index["source"] == source, "use separate output for replays and snapshots")
        require(utc(index["generated_at"]) <= utc(at), "cannot refresh backwards")
    require(data["schema_version"] == 1, "unsupported source schema")
    unique(data["events"], "id")
    unique(data["players"], "id")
    unique(data["matches"], "id")
    previous = {e["id"]: e for group in index["tours"].values() for e in group}
    prior = {eid: load(stage / info["file"]) for eid, info in previous.items()}
    players = {p["id"]: p for p in (history or {}).get("players", []) + data["players"]}
    if calibration:
        require(utc(at).year > 2019, "calibration includes results through 2019")
    ratings = Ratings(calibration)
    cutoff = None
    if history:
        require(history["schema_version"] == 1, "unsupported history schema")
        dates = [utc(row["scheduled_at"]) for row in data["matches"] if row["scheduled_at"]]
        dates.extend(utc(m["scheduled"]) for e in prior.values() for m in e["matches"] if m["scheduled"])
        first = min(dates, default=utc(at))
        # Same validity rules as the walk-forward evaluation. Keep the separate
        # boundary check below: never silently trim a history that leaks dates.
        dated, skipped = eligible(history["matches"], through=9999)
        if skipped:
            print(f"Excluded from rating history: {skipped}", file=sys.stderr)
        require(dated, "empty rating history")
        historical = [m for _, m in dated]
        cutoff = dated[-1][0]
        require(cutoff.date() < min(first, utc(at)).date(), "history must end before snapshot days")
        require(not {m["id"] for m in historical}.intersection(m["id"] for m in data["matches"]),
                "overlapping historical and snapshot IDs")
        ratings.fit(historical, as_of=first, live=False)
    if index.get("history_cutoff"):
        require(cutoff and cutoff >= utc(index["history_cutoff"]), "history cutoff moved backwards")
    rows = defaultdict(list)
    for row in data["matches"]:
        if None in row["player_ids"] and row["status"] not in RESULT:
            continue  # Unresolved placeholders are not two-player matchups.
        rows[row["event_id"]].append(dict(row))
    require(rows.keys() <= {e["id"] for e in data["events"]}, "orphan match")
    snapshots = {}
    for event in data["events"]:
        eid = event["id"]
        try:
            require(rows[eid], "empty snapshot")
            matches = rows[eid]
            if observed:
                latest = max(utc(m["last_seen_at"]) for m in matches)
                require(latest == observed, "tournament not refreshed in latest capture")
            require(event["tour"] in TOURS, "unknown tour")
            if eid in prior:
                old = prior[eid]
                incoming = {r["id"]: r for r in matches}
                for m in old["matches"]:
                    require(m["id"] in incoming, "partial tournament snapshot")
                    if m["status"] in RESULT:
                        incoming_row = incoming[m["id"]]
                        require(incoming_row["status"] in RESULT, "result disappeared")
                        require(m["winner"] == incoming_row["winner_id"] and m["status"] == incoming_row["status"]
                                and m["players"] == incoming_row["player_ids"], "terminal result changed")
                        if m.get("final_seen_at"):
                            incoming_row["final_seen_at"] = m["final_seen_at"]
            for row in matches:
                require(row["tour"] == event["tour"] and all(pid in players for pid in row["player_ids"]),
                        f'invalid match identity: {row["id"]}')
                require(len(set(row["player_ids"])) == len(row["player_ids"]) == 2 and
                        all(p.startswith(event["tour"] + ":") for p in row["player_ids"]), "invalid players")
                if row["status"] in RESULT:
                    require(row["winner_id"] in row["player_ids"], "invalid result")
                    if replay:
                        visible = row["scheduled_at"] and utc(row["scheduled_at"]).date() < utc(at).date()
                    else:
                        visible = (row.get("final_seen_at") and utc(row["final_seen_at"]) < utc(at)
                                   and (row["status"] in {"walkover", "defaulted"} or not row["scheduled_at"]
                                        or utc(row["scheduled_at"]) <= utc(row["final_seen_at"])))
                    require(visible, f'result not yet observed: {row["id"]}')
                if row.get("started_seen_at"):
                    require(utc(row["started_seen_at"]) < utc(at), "start not yet observed")
            snapshots[eid] = event
        except (ValueError, TypeError, KeyError) as exc:
            print(f"Skipped {eid}: {exc}", file=sys.stderr)
    # Preserve the rating contribution of retained/absent tournaments. Only
    # previously validated observations may stand in for a failed snapshot.
    inputs = [r for eid in snapshots for r in rows[eid]]
    for eid in prior.keys() - snapshots.keys():
        old = prior[eid]
        for pid, player in old["players"].items():
            players.setdefault(pid, player)
        for m in old["matches"]:
            if m["status"] in RESULT:
                inputs.append({**m, "scheduled_at": m["scheduled"], "winner_id": m["winner"],
                               "player_ids": m["players"], "level": old["level"]})
    ratings.fit([r for r in inputs if r.get("surface") and r.get("best_of")], as_of=at, live=not replay)
    # Staged receipts may be from a preview or a failed deploy; only the
    # acknowledged tree is carried forward in live mode, including untouched events.
    if MODE == "published":
        for path in (stage / "history").glob("*/tennis-forecasts/*.json"):
            path.unlink()
        for path, receipts in acknowledged.items():
            if receipts:
                save(stage / path, receipts)
    fresh = set()
    for eid, meta in snapshots.items():
        tour, season = meta["tour"], meta["season"]
        try:
            event_file({"tour": tour, "season": season, "slug": str(meta["espn_id"])})
            path = stage / "history" / str(season) / "tennis-forecasts" / f"{tour}.json"
            receipts = load(path) if path.exists() else {}
            old = prior.get(eid, {})
            event = make_event(meta, rows[eid], players, data.get("draws", {}).get(eid),
                               ratings, old, receipts, at, source, observed, published.get(eid, {}), deployed)
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            print(f"Skipped {eid}: {exc}", file=sys.stderr)
            continue
        save(stage / event["file"], event)
        if not replay:
            save(path, receipts)
        previous[eid] = {key: event[key] for key in METADATA}
        fresh.add(eid)
    require(fresh, "no tournament refreshed")
    tours = {}
    for tour in TOURS:
        tours[tour] = sorted((e for e in previous.values() if e["tour"] == tour),
                             key=lambda e: (e["start"] or "", e["id"]))
        path = stage / f"players-{tour}.json"
        # Files from before 24 December 2026 rank retired players, so replace them at the first refresh.
        if (any(e["id"] in fresh for e in tours[tour]) or not path.exists()
                or any("events" not in p for p in load(path)["players"])):
            rankings(stage, tour, ratings, players, at, tours[tour])
    save(stage / "index.json", {**header(at), "tours": tours, "source": source,
                               "history_cutoff": cutoff.isoformat() if cutoff else None})
    validate(stage, require_publication_proof=MODE == "published")
    return len(fresh), len(previous) - len(fresh)


def refresh(out, data, at, **kwargs):
    require(out.name == "tennis" and not out.is_symlink(), "use a dedicated directory ending in /tennis")
    require(out.resolve() != (Path(__file__).resolve().parents[1] / "site/data/tennis"),
            "stage outside the football site")
    require(not out.exists() or not any(out.iterdir()) or (out / "index.json").is_file(),
            "output is not a tennis rehearsal directory")
    baseline = kwargs.get("published_baseline")
    require(not baseline or baseline.resolve() != out.resolve(), "keep deployed baseline separate from staged output")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage, backup = Path(tmp) / "new", Path(tmp) / "previous"
        if out.exists():
            require(not any(p.is_symlink() for p in out.rglob("*")), "unexpected symlink in state")
            shutil.copytree(out, stage)
        counts = build(stage, data, at, **kwargs)
        if out.exists():
            out.rename(backup)
        try:
            stage.rename(out)
        except OSError:
            if backup.exists():
                backup.rename(out)
            raise
        return counts


def main():
    global MODE
    parser = argparse.ArgumentParser(description="Build the tennis files, staged outside site/data.")
    parser.add_argument("--data", type=Path, required=True, help="Normalized snapshot, not raw ESPN data")
    parser.add_argument("--as-of", required=True, help="UTC forecast origin, e.g. 2026-02-03T00:00:00Z")
    parser.add_argument("--out", type=Path, default=Path("out/tennis"))
    parser.add_argument("--replay", action="store_true", help="Use previous completed UTC days instead of final_seen_at")
    parser.add_argument("--history", type=Path, help="Disjoint normalized ratings history before the snapshot")
    parser.add_argument("--calibration", type=Path, help="Optional saved calibration; never refitted")
    parser.add_argument("--mode", choices=("rehearsal", "published"), default="rehearsal",
                        help="published only when the views are live")
    parser.add_argument("--published-baseline", type=Path, help="Exact tennis tree from a successful prior live deploy")
    parser.add_argument("--published-at", help="UTC completion time of that deployment")
    args = parser.parse_args()
    if os.environ.get("ENABLE_TENNIS") != "1":
        parser.error("set ENABLE_TENNIS=1 to export tennis")
    MODE = args.mode
    try:
        at = utc(args.as_of).isoformat()
        counts = refresh(args.out, load(args.data), at, replay=args.replay,
                         history=load(args.history) if args.history else None,
                         calibration=Calibration.load(args.calibration) if args.calibration else None,
                         published_baseline=args.published_baseline, published_at=args.published_at)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print("Tennis %s: %d fresh, %d retained" % (MODE, *counts))


if __name__ == "__main__":
    main()
