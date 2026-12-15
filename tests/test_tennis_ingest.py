import copy
import json

import pytest

from tennis.espn import Client, DrawUnavailable, parse_bracket
from tennis.ingest import attach_draws, coverage, main, merge_observations, normalize_scoreboard


def fake_player(id, order, winner=False, value=6, tiebreak=None):
    item = {"value": value}
    if tiebreak is not None:
        item["tiebreak"] = tiebreak
    return {
        "id": str(id), "type": "athlete", "order": order, "winner": winner,
        "athlete": {"displayName": f"Player {id}", "flag": {"alt": "CAN"}},
        "linescores": [item],
    }


def fake_match(mid, rd, p1, p2, status="FINAL"):
    return {
        "id": str(mid), "date": "2026-01-25T13:30Z", "timeValid": True,
        "format": {"regulation": {"periods": 5}},
        "round": {"displayName": rd},
        "venue": {"court": "Feature Court"},
        "status": {"type": {"name": f"STATUS_{status}"}},
        "competitors": [fake_player(p2, 2, value=6, tiebreak=4), fake_player(p1, 1, True, 7, 7)],
    }


def fake_event(groups, eid="154-2026"):
    return {"id": eid, "season": {"year": 2026}, "name": "Synthetic Open",
            "date": "2026-01-17T15:00Z", "endDate": "2026-01-25T13:30Z", "groupings": [
                {"grouping": {"slug": slug}, "competitions": matches}
                for slug, matches in groups.items()
            ]}


def fake_html(rows, tour="atp", season=2026):
    body = {"page": {"content": {"bracket": {
        "id": "154", "season": str(season), "analyticsLeague": tour.upper(), "matchups": rows,
    }}}}
    return f"<script>window['__espnfitt__']={json.dumps(body)};</script>"


def fake_spot(mid, rd, loc, p1, p2):
    return {"matchupId": str(mid), "roundId": rd, "bracketLocation": loc,
            "competitorOne": {"id": str(p1), "seed": "1"}, "competitorTwo": {"id": str(p2)}}


def test_tour_round_retirement_tiebreak_and_origin():
    payload = {"events": [fake_event({
        "mens-singles": [fake_match(11, "Final", 4, 5)],
        "womens-doubles": [fake_match(12, "Final", 3, 4)],
        "womens-singles": [
            fake_match(11, "Final", 1, 2, "RETIRED"),
            fake_match(13, "Qualifying Final", 2, 7, "WALKOVER"),
            fake_match(14, "Round 2", 2, 8, "SUSPENDED"),
            fake_match(15, "Round 3", 2, 8, "DEFAULTED"),
        ],
    })]}
    a = normalize_scoreboard("atp", payload)
    w = normalize_scoreboard("wta", payload)
    assert a["matches"][0]["best_of"] == 5
    assert w["events"][0]["start"] == "2026-01-18"
    m, q, suspended, defaulted = w["matches"]
    assert (m["id"], m["best_of"], m["player_ids"], m["winner_id"]) == ("wta:11", 3, ["wta:1", "wta:2"], "wta:1")
    assert m["status"] == "retired" and m["final_seen_at"] is None
    assert (m["score"], m["tiebreak"], m["scheduled_at"]) == ([[7, 6]], [[7, 4]], "2026-01-25T13:30:00+00:00")
    assert q["status"] == "walkover" and q["qualifying"] and q["best_of"] == 3
    assert suspended["status"] == "suspended" and suspended["winner_id"] is None
    assert defaulted["status"] == "defaulted" and defaulted["winner_id"] == "wta:2"
    assert len(merge_observations([a, w])["matches"]) == 5


def test_unknown_metadata_is_not_guessed_and_duplicate_does_not_regress():
    payload = {"events": [fake_event({"mens-singles": [fake_match(7, "Final", 1, 2)]}, "321-2026")]}
    original = normalize_scoreboard("atp", payload)
    altered = copy.deepcopy(original)
    altered["matches"][0].update(status="scheduled", winner_id=None)
    merged = merge_observations([original, altered])
    assert merged["events"][0]["surface"] is None and merged["matches"][0]["best_of"] is None
    assert merged["matches"][0]["status"] == "completed"
    assert coverage(merged)["issues"] == {"duplicate_match": 1, "missing_tournament_metadata": 1}


def test_draw_identity_duplicate_and_missing_payload():
    rows = [fake_spot(1, 1, 1, 11, 12)]
    draw = parse_bracket(fake_html(rows), tour="atp", tournament_id="154", season=2026)
    assert draw["rows"][0]["slot"] == 0 and draw["rows"][0]["players"][0]["seed"] == 1
    for html in ("<p>no draw</p>", fake_html(rows, "wta"), fake_html(rows * 2)):
        with pytest.raises(DrawUnavailable):
            parse_bracket(html, tour="atp", tournament_id="154", season=2026)


def test_smaller_draw_progression_and_fail_closed():
    part = normalize_scoreboard("atp", {"events": [fake_event({
        "mens-singles": [fake_match(1, "Round 1", 11, 12), fake_match(2, "Round 1", 13, 14),
                         fake_match(3, "Quarterfinal", 11, 13)]
    })]})
    data = merge_observations([part])

    class FakeClient:
        def bracket(self, tour, tournament_id, season):
            return parse_bracket(fake_html([
                fake_spot(1, 1, 1, 11, 12), fake_spot(2, 1, 2, 13, 14),
                fake_spot(3, 5, 1, 11, 13),
            ]), tour=tour, tournament_id=tournament_id, season=season)

    attach_draws(data, FakeClient())
    assert data["draws"]["atp:154-2026"]["progression_checks"] == {"QF": 1}
    assert [m["slot"] for m in data["matches"]] == [0, 1, 0]
    assert not data["issues"]

    class EmptyClient:
        def bracket(self, tour, tournament_id, season):
            raise DrawUnavailable("schema changed")

    attach_draws(data, EmptyClient())
    assert data["draws"]["atp:154-2026"]["available"] is False
    assert len(data["matches"]) == 3
    assert data["issues"][0]["kind"] == "draw_unavailable"


def test_offline_cli_deterministic_and_does_not_replace_on_failed_ingest(tmp_path, monkeypatch):
    payload = {"events": [fake_event({"mens-singles": [fake_match(1, "Round 1", 11, 12)]})]}
    monkeypatch.setattr(Client, "scoreboard", lambda self, tour, dates: payload)
    path = tmp_path / "out.json"
    argv = ["--dates", "2026", "--tour", "atp", "--tournament", "154", "--offline", "--output", str(path)]
    assert main(argv) == 0
    first = path.read_bytes()
    assert main(argv) == 0 and first == path.read_bytes()

    def missing(*args):
        raise FileNotFoundError("offline cache missing")

    monkeypatch.setattr(Client, "scoreboard", missing)
    assert main(argv) == 1 and first == path.read_bytes()


def test_wimbledon_mens_qualifying_final_is_best_of_five():
    payload = {"events": [fake_event({"mens-singles": [
        fake_match(1, "Qualifying 1st Round", 11, 12), fake_match(2, "Qualifying Final", 11, 12),
    ]}, "188-2026")]}
    assert [m["best_of"] for m in normalize_scoreboard("atp", payload)["matches"]] == [3, 5]


def test_legacy_draw_uses_verified_round_slot_and_athlete_pair():
    html = """
    <select id="matchTypes">
      <option value="/tennis/bracket?id=154&amp;matchType=1&amp;year=2026" selected>Singles</option>
    </select>
    <div class="bracket lite">
      <div class="round-text">First Round</div>
      <div class="game round--1" data-draw-order="2">
        <div class="team winner"><div class="seed">12</div><a href="/tennis/player/_/id/1/one">One</a></div>
        <div class="team"><div class="seed"></div><a href="/tennis/player/_/id/2/two">Two</a></div>
      </div>
    </div>
    """
    dataset = merge_observations([normalize_scoreboard("atp", {"events": [
        fake_event({"mens-singles": [fake_match(123, "Round 1", 1, 2)]})
    ]})])

    class FakeClient:
        def bracket(self, tour, tournament_id, season):
            return parse_bracket(html, tour=tour, tournament_id=tournament_id, season=season)

    attach_draws(dataset, FakeClient())
    draw = dataset["draws"]["atp:154-2026"]
    assert draw["available"] and draw["seat_count"] == 128
    assert draw["rows"] == [{
        "round": "R1", "slot": 1, "match_id": "atp:123",
        "players": [{"id": "atp:1", "seed": 12, "entry": None}, {"id": "atp:2", "seed": None, "entry": None}],
    }]
    assert dataset["matches"][0]["slot"] == 1 and not dataset["issues"]
    with pytest.raises(DrawUnavailable):
        parse_bracket(html, tour="wta", tournament_id="154", season=2026)
