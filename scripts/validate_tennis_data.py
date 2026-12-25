import argparse
from datetime import datetime
import json
from pathlib import Path

from validate_site_data import (
    NONNEG_INT, NUM, OPT_STR, OPT_TS, POS_INT, PROB, SLUG, STR, arr, const, day, enum, finite,
    is_bool, mapping, obj, opt, require, ts, unique,
)

TOURS = ("atp", "wta")
RESULT = {"completed", "retired", "walkover", "defaulted"}
STATUS = enum(*RESULT, "scheduled", "cancelled", "unknown", "in_progress", "suspended", "delayed", "postponed")
HEADER = {"schema_version": const(1), "generated_at": ts, "mode": enum("rehearsal", "published")}
METADATA = {
    "id": STR, "slug": SLUG, "tour": enum(*TOURS), "season": POS_INT, "name": STR,
    "level": OPT_STR, "surface": opt(enum("hard", "clay", "grass")), "start": opt(day),
    "end": opt(day), "status": enum("current", "upcoming", "recent", "unknown"),
    "file": STR, "generated_at": ts, "tz": OPT_STR,
}
SOURCE = enum("snapshot", "replay")
PLAYER = {"name": STR, "country": OPT_STR}
REACH = mapping(STR, arr(PROB, lo=1))
PAIR = arr(STR, 2, 2, uniq=True)
P = arr(PROB, 2, 2)
MATCH = obj({
    "id": STR, "round": OPT_STR, "slot": opt(NONNEG_INT), "scheduled": OPT_TS,
    "court": OPT_STR, "status": STATUS, "players": PAIR, "score": arr(arr(NONNEG_INT, 2, 2)),
    "final_seen_at": OPT_TS, "best_of": opt(enum(3, 5)), "surface": opt(enum("hard", "clay", "grass")),
    "winner": OPT_STR, "qualifying": is_bool, "retired": is_bool, "p": opt(P), "at": OPT_TS,
})
EVENT = obj({
    **HEADER, **METADATA, "source": SOURCE, "best_of": opt(enum(3, 5)), "draw_size": opt(POS_INT),
    "players": mapping(STR, obj(PLAYER)), "matches": arr(MATCH, lo=1),
    # A pending row (qualifier seat, later round) has unknown players and may have no match yet.
    "draw": arr(obj({"round": STR, "slot": NONNEG_INT, "players": arr(OPT_STR, 2, 2), "match_id": OPT_STR})),
    "model": STR, "reach": REACH, "history": arr(obj({"at": ts, "reach": REACH})),
})
RANKINGS = obj({
    **HEADER, "tour": enum(*TOURS), "licence": obj({"name": STR, "url": STR, "credit": STR}), "players": arr(obj({
        **PLAYER, "id": STR, "rank": opt(POS_INT), "overall": NUM, "hard": NUM, "clay": NUM,
        "grass": NUM, "n": NONNEG_INT, "last_match": OPT_STR,
        "history": arr(obj({"week": day, "overall": NUM})),
    }, {"events": arr(STR)})),
})
RECEIPTS = mapping(STR, obj({**HEADER, "scheduled": ts, "players": PAIR, "p": P, "model": STR, "event_id": STR},
                            {"published_at": ts}))


def utc(s):
    value = datetime.fromisoformat(s)
    require(value.utcoffset() is not None and not value.utcoffset(), f"expected UTC: {s}")
    return value


def load(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    finite(data)
    return data


def event_file(e):
    SLUG(e["slug"], "slug")
    require(e["tour"] in TOURS and type(e["season"]) is int, "invalid tour/season")
    return f'events/{e["season"]}/{e["tour"]}-{e["slug"]}.json'


def check_event(e):
    finite(e)
    EVENT(e, e["id"])
    require(e["file"] == event_file(e), "bad event path")
    unique(e["matches"], "id")
    players = set(e["players"])
    origin = utc(e["generated_at"])
    matches = {m["id"]: m for m in e["matches"]}
    for m in matches.values():
        require(players.issuperset(m["players"]), f'unknown players: {m["id"]}')
        if m["scheduled"]:
            utc(m["scheduled"])
        require((m["winner"] in m["players"]) if m["status"] in RESULT else m["winner"] is None,
                f'invalid winner: {m["id"]}')
        require(m["retired"] == (m["status"] == "retired"), "retired flag mismatch")
        if e["source"] == "snapshot" and m["status"] in RESULT:
            require(m["final_seen_at"] and utc(m["final_seen_at"]) < origin, "unobserved result")
        if m["p"] is not None:
            STR(m["model"], "forecast model")
            require(m["scheduled"] and m["at"] and utc(m["at"]) < utc(m["scheduled"])
                    and utc(m["at"]) <= origin and abs(sum(m["p"]) - 1) < 1e-6, "invalid forecast")
        else:
            require(m["at"] is None, "timestamp without a forecast")
    positions = set()
    for row in e["draw"]:
        key = row["round"], row["slot"]
        match = matches.get(row["match_id"])
        named = [p for p in row["players"] if p]
        require(key not in positions and len(set(named)) == len(named) and players.issuperset(named)
                and (set(row["players"]) == set(match["players"]) if match else not any(
                    m["round"] == row["round"] and m["slot"] == row["slot"] for m in matches.values())),
                f"bad draw row: {key}")
        positions.add(key)
    dates = [utc(pt["at"]).date() for pt in e["history"]]
    require(dates == sorted(set(dates)) and all(utc(pt["at"]) <= origin for pt in e["history"]),
            "invalid event history")
    for reach in [e["reach"], *(pt["reach"] for pt in e["history"])]:
        if not reach:
            continue
        require(reach.keys() <= players, "unknown draw player")
        rounds = len(next(iter(reach.values())))
        # Open qualifier seats spread over every live qualifier, so there can be more
        # players than entrants; the round totals below still have to add up.
        require(len(reach) >= e["draw_size"] and (e["draw_size"] - 1).bit_length() == rounds, "draw depth mismatch")
        for p in reach.values():
            require(len(p) == rounds and p == sorted(p, reverse=True), "invalid round chances")
        for i in range(rounds):
            expected = 2 ** (rounds - 1 - i)
            require(abs(sum(p[i] for p in reach.values()) - expected) < .0001, "round mass mismatch")


def validate(root, *, require_publication_proof=False):
    index = load(root / "index.json")
    obj({**HEADER, "source": SOURCE, "history_cutoff": OPT_TS,
         "tours": obj({t: arr(obj(METADATA)) for t in TOURS})})(index, "index")
    if index["history_cutoff"]:
        require(utc(index["history_cutoff"]) < utc(index["generated_at"]), "future history cutoff")
    summaries = [e for tour in TOURS for e in index["tours"][tour]]
    require(summaries, "empty index")
    unique(summaries, "file")
    unique(summaries, "id")
    all_matches = set()
    for tour in TOURS:
        board = load(root / f"players-{tour}.json")
        RANKINGS(board, tour)
        require(board["tour"] == tour and utc(board["generated_at"]) <= utc(index["generated_at"]),
                "bad rankings metadata")
        unique(board["players"], "id")
        ranks = [player["rank"] for player in board["players"]]
        count = sum(rank is not None for rank in ranks)
        require(ranks == [*range(1, count + 1), *[None] * (len(ranks) - count)], "invalid player ranks")
        events = {info["id"] for info in index["tours"][tour]}
        for player in board["players"]:
            require(player["id"].startswith(tour + ":"), "invalid player id")
            require(events.issuperset(player.get("events", [])), "unknown player event")
            weeks = [row["week"] for row in player["history"]]
            require(weeks == sorted(set(weeks)), "invalid weekly history")
        for info in index["tours"][tour]:
            require(info["tour"] == tour and info["file"] == event_file(info), "invalid event reference")
            e = load(root / info["file"])
            check_event(e)
            require(index["source"] == e["source"] and all(e[k] == info[k] for k in METADATA)
                    and utc(e["generated_at"]) <= utc(index["generated_at"]), "event/index mismatch")
            for m in e["matches"]:
                require(m["id"] not in all_matches and m["id"].startswith(tour + ":"), "duplicate or foreign match")
                all_matches.add(m["id"])
        for path in (root / "history").glob(f"*/tennis-forecasts/{tour}.json"):
            require(index["source"] == "snapshot", "replays must not contain receipts")
            receipts = load(path)
            RECEIPTS(receipts, str(path))
            for mid, r in receipts.items():
                require(mid.startswith(tour + ":") and utc(r["generated_at"]) < utc(r["scheduled"])
                        and utc(r["generated_at"]) <= utc(index["generated_at"])
                        and abs(sum(r["p"]) - 1) < 1e-6, f"invalid receipt: {mid}")
                if "published_at" in r:
                    require(r["mode"] == "published"
                            and utc(r["generated_at"]) <= utc(r["published_at"]) < utc(r["scheduled"])
                            and utc(r["published_at"]) <= utc(index["generated_at"]),
                            f"invalid publication timestamp: {mid}")
                if require_publication_proof:
                    require(r["mode"] == "published" and "published_at" in r,
                            f"missing publication acknowledgement: {mid}")
    return index


def validate_demo(root):
    index = load(root / "index.json")
    require(index["schema_version"] == 1 and index["mode"] == "rehearsal" and index.get("sample")
            and index["source"] == "replay", "the design demo must be labeled as a replay")
    expected = {root / "index.json"}
    require(set(index["tours"]) == {"atp", "wta"}, "invalid demo tours")
    for tour, infos in index["tours"].items():
        require(bool(infos), f"missing {tour} demo event")
        for info in infos:
            require(info["file"] == f"events/{info['season']}/{tour}-{info['slug']}.json"
                    and info["season"] == 2026 and info["slug"] == "154", "invalid demo event path")
            event = load(root / info["file"])
            check_event(event)
            require(all(event[k] == info[k] for k in METADATA)
                    and event["mode"] == "rehearsal" and event["source"] == "replay",
                    "demo event/index mismatch")
            expected.add(root / info["file"])
    require(expected == {p for p in root.rglob("*") if p.is_file()}, "unexpected file in design demo")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("out/tennis"))
    parser.add_argument("--require-publication-proof", action="store_true",
                        help="Reject receipts that lack a successful deploy timestamp")
    parser.add_argument("--demo", action="store_true", help="Validate the static, non-live design fixture")
    args = parser.parse_args()
    if args.demo:
        validate_demo(args.data)
    else:
        validate(args.data, require_publication_proof=args.require_publication_proof)
    print("Validated tennis data")
