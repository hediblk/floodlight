import argparse
from copy import deepcopy
from pathlib import Path
import os

from build_tennis_data import refresh
from validate_tennis_data import TOURS, load, require, validate


def sample():
    data = {"schema_version": 1, "matches": [], "players": [], "events": [], "draws": {}}
    for tour in TOURS:
        eid = f"{tour}:999-2027"
        data["events"].append({
            "id": eid, "espn_id": "999", "tour": tour, "season": 2027, "name": "Rehearsal Open",
            "level": "grand_slam", "surface": "hard", "best_of": 3, "draw_size": 4,
            "start": "2027-01-12", "end": "2027-01-17", "tz": "Australia/Melbourne",
        })
        draw = data["draws"][eid] = {"available": True, "rows": []}
        for n in range(4):
            data["players"].append({"id": f"{tour}:{n}", "name": f"{tour.upper()} Player {n}"})
        for slot, start in enumerate(("2027-01-15T01:00:00Z", "2027-01-15T08:00:00Z")):
            pair = [f"{tour}:{2 * slot + i}" for i in range(2)]
            mid = f"{tour}:m{slot}"
            data["matches"].append({
                "id": mid, "event_id": eid, "tour": tour, "player_ids": pair, "qualifying": False,
                "status": "scheduled", "scheduled_at": start, "round": "SF", "slot": slot,
                "surface": "hard", "best_of": 3,
            })
            draw["rows"].append({"round": "SF", "slot": slot, "match_id": mid,
                                 "players": [{"id": pid} for pid in pair]})
    return data


def rehearse(out):
    require(not out.exists(), "use a fresh rehearsal destination")
    data = sample()
    refresh(out, data, "2027-01-14T23:00:00Z")
    origin = "2027-01-15T00:30:00Z"
    refresh(out, data, origin)
    files = {tour: out / f"events/2027/{tour}-999.json" for tour in TOURS}
    require(load(files["atp"])["reach"]["atp:0"] == [.5, .25], "unexpected initial draw")
    receipt = out / "history/2027/tennis-forecasts/atp.json"
    data["matches"][0]["status"] = "delayed"
    data["matches"].append({**data["matches"][0], "id": "atp:tbd", "player_ids": [None, None]})
    refresh(out, data, "2027-01-15T01:15:00Z")
    require(not load(receipt), "froze a delayed match on the scheduled clock")
    data["matches"][0].update(status="scheduled", scheduled_at="2027-01-15T01:50:00Z")
    origin = "2027-01-15T01:30:00Z"
    refresh(out, data, origin)
    data["matches"][0]["status"] = "in_progress"
    missing = deepcopy(data)
    missing["matches"] = missing["matches"][:2]
    missing["draws"]["atp:999-2027"] = {"available": False}
    retained = files["wta"].read_bytes()
    require(refresh(out, missing, "2027-01-15T02:00:00Z") == (1, 1), "expected one retention")
    require(retained == files["wta"].read_bytes(), "changed retained event")
    require(not load(files["atp"])["reach"], "odds survived a missing bracket")
    saved = load(receipt)
    require(set(saved) == {"atp:m0"} and saved["atp:m0"]["generated_at"] == origin, "wrong origin")
    data["matches"][0].update(status="completed", winner_id="atp:0", score=[[6, 3], [6, 4]],
                              final_seen_at="2027-01-15T02:10:00Z")
    at = "2027-01-15T03:00:00Z"
    refresh(out, data, at)
    require(saved == load(receipt), "receipt changed after result")
    require(load(files["atp"])["reach"]["atp:1"] == [0, 0], "loser still alive in draw")
    before = (out / "index.json").read_bytes()
    try:
        refresh(out, {**data, "matches": []}, "2027-01-15T04:00:00Z")
    except ValueError:
        pass
    else:
        raise ValueError("empty refresh incorrectly accepted")
    require(before == (out / "index.json").read_bytes(), "changed index on failed refresh")
    validate(out)


def rehearse_qualifiers(out):
    """A draw published before qualifying ends: the open seat takes the live qualifiers' mix."""
    require(not out.exists(), "use a fresh rehearsal destination")
    eid = "atp:998-2027"
    data = {"schema_version": 1, "events": [{
        "id": eid, "espn_id": "998", "tour": "atp", "season": 2027, "name": "Qualifier Open",
        "level": "250", "surface": "hard", "best_of": 3, "draw_size": 4,
        "start": "2027-01-10", "end": "2027-01-17", "tz": "UTC",
    }], "players": [{"id": f"atp:{n}", "name": f"Player {n}"} for n in range(7)], "matches": [], "draws": {}}
    def match(mid, rd, pair, qualifying, status="scheduled", winner=None, slot=None):
        data["matches"].append({
            "id": f"atp:{mid}", "event_id": eid, "tour": "atp", "player_ids": [f"atp:{p}" for p in pair],
            "qualifying": qualifying, "status": status, "winner_id": winner and f"atp:{winner}",
            "scheduled_at": {"Q1": "2027-01-11T10:00:00Z", "Q3": "2027-01-12T10:00:00Z"}.get(rd, "2027-01-13T10:00:00Z"),
            "final_seen_at": "2027-01-11T12:00:00Z" if winner else None,
            "round": rd, "slot": slot, "surface": "hard", "best_of": 3,
        })
    # Qualifying: four players for one seat; two have reached the final round.
    match("q1", "Q1", (3, 4), True, "completed", 3)
    match("q2", "Q1", (5, 6), True, "completed", 5)
    match("q3", "Q3", (3, 5), True)
    match("m0", "SF", (0, 1), False, slot=0)
    data["draws"][eid] = {"available": True, "rows": [
        {"round": "SF", "slot": 0, "match_id": "atp:m0", "players": [{"id": "atp:0"}, {"id": "atp:1"}]},
        {"round": "SF", "slot": 1, "match_id": None, "players": [{"id": "atp:2"}, {"id": None, "entry": "Q"}]},
        {"round": "F", "slot": 0, "match_id": None, "players": [{"id": None}, {"id": None}]},
    ]}
    refresh(out, data, "2027-01-12T00:00:00Z")
    event = load(out / "events/2027/atp-998.json")
    reach = event["reach"]
    require(set(reach) == {f"atp:{n}" for n in (0, 1, 2, 3, 5)}, "qualifier seat not mixed")
    require(abs(reach["atp:3"][0] + reach["atp:5"][0] + reach["atp:2"][0] - 1) < 1e-6, "seat mass lost")
    require(len(event["draw"]) == 3, "pending rows dropped")
    validate(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rehearse a synthetic two-tour refresh without network or credentials.")
    parser.add_argument("--out", type=Path, default=Path("out/rehearsal/tennis"))
    args = parser.parse_args()
    if os.environ.get("ENABLE_TENNIS") != "1":
        parser.error("set ENABLE_TENNIS=1 for a rehearsal")
    rehearse(args.out)
    rehearse_qualifiers(args.out.parent / "qualifiers" / "tennis")
    print(f"Verified pre-start receipts, bracket fallback, retained tournament, rollback and a qualifier seat in {args.out.parent}")
