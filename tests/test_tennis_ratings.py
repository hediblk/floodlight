import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from tennis import evaluation
from tennis.history import annotate
from tennis.ratings import Calibration, Parameters, Ratings, utc

ARTIFACT = Path(__file__).parents[1] / "src/tennis/tennis_calibration.json"


def played(i, *, day=None, surface="hard", winner=0, tour="atp", best_of=3, **kwargs):
    pair = [tour + ":a", tour + ":b"]
    scheduled = day or date(2015, 1, 1) + timedelta(days=i)
    return {"id": f"{tour}:{best_of}:{i}", "tour": tour, "player_ids": pair, "winner_id": pair[winner],
            "scheduled_at": f"{scheduled}T12:00:00Z", "surface": surface, "best_of": best_of,
            "qualifying": False, "status": "completed", **kwargs}


def test_frozen_rating_updates():
    matches = [played(0), played(1, surface="grass"), played(2, winner=1)]
    table = Ratings().fit(reversed(matches), as_of="2015-01-04T00:00:00Z", live=False)
    a, b = table.rows()
    assert (a["id"], a["n"], a["n_hard"], a["last_match"]) == ("atp:a", 3, 2, "2015-01-03")
    assert [a[k] for k in ("overall", "hard", "grass", "clay")] == pytest.approx(
        [1516.351178234444, 1482.5835859066203, 1565.6631951100942, 1500], abs=1e-10
    )
    assert b["overall"] == pytest.approx(3000 - a["overall"])
    assert table.probability("atp:a", "atp:b", "hard", 3) == pytest.approx(0.4984670071727241, abs=1e-12)
    assert table.probability("atp:b", "atp:a", "indoor", 3) == pytest.approx(1 - 0.4984670071727241)
    assert table.probability("wta:a", "wta:b", "grass", 3) == 0.5
    assert len(table.rows()) == 2  # Forecasting doesn't insert hypothetical players.


def test_live_needs_an_observed_final_and_utc_day_replays_are_conservative():
    match = played(0, final_seen_at="2015-01-01T14:00:00Z")
    for stamp in [None, "2015-01-01T11:00:00Z", "2015-01-01T14:01:00Z", "2015-01-01T14:00:00Z"]:
        assert not Ratings().fit([{**match, "final_seen_at": stamp}], as_of="2015-01-01T09:00:00-05:00").rows()
    assert Ratings().fit([match], as_of="2015-01-01T14:00:01Z").rows()
    assert not Ratings().fit([match], as_of="2015-01-02T00:05:00+01:00", live=False).rows()
    assert Ratings().fit([match], as_of="2015-01-01T19:00:00-05:00", live=False).rows()
    with pytest.raises(ValueError):
        utc("2015-01-02T00:00:00")


def test_result_policy_and_model_boundaries():
    matches = [played(i, status=s, qualifying=True) for i, s in enumerate(
        ["walkover", "defaulted", "in_progress", "cancelled", "retired"]
    )]
    opts = {"as_of": "2016-01-01T00:00:00Z", "live": False}
    assert not Ratings(parameters=Parameters(update_retirements=False)).fit(matches, **opts).rows()
    player = Ratings(parameters=Parameters(qualifying_start=1400)).fit(matches, **opts).rows()[0]
    assert (player["n"], player["clay"]) == (1, 1400)
    with pytest.raises(ValueError, match="Duplicate"):
        Ratings().fit(matches * 2, **opts)
    with pytest.raises(ValueError, match="Repeated"):
        evaluation.eligible(matches * 2)
    for args in [("atp:1", None, "clay", 3), ("atp:1", "wta:1", "clay", 3),
                 ("atp:1", "atp:1", "clay", 3), ("wta:1", "wta:2", "hard", 5),
                 ("atp:1", "atp:2", None, 3)]:
        with pytest.raises(ValueError):
            Ratings().probability(*args)


def test_replay_uses_one_origin_per_day_and_exactly_paired_baselines():
    matches = [played(1, day="2015-01-01"), played(0), played(2, status="retired"),
               played(3, status="walkover"), played(4, best_of=None), played(5, day="2026-01-01")]
    dated, skipped = evaluation.eligible(matches)
    assert skipped == {"missing_format": 1, "outside_window": 1, "walkover": 1}
    rows = list(evaluation.walk_forward(dated))
    assert [r["p"][0] for r in rows[:2]] == [0.5, 0.5]
    assert rows[2]["p"][0] > 0.5
    result = evaluation.report(rows, {matches[1]["id"]: 0.8})
    assert result["completed"]["brier"] == 0.25
    assert result["completed"]["n"] == 2
    assert result["retired"]["n"] == 1
    assert result["baselines"]["market"]["n"] == 1
    assert result["baselines"]["market"]["delta"] > 0
    assert result["baselines"]["ranking"] == {"n": 0}


def test_frozen_model_and_no_refit_with_future_outcomes(tmp_path):
    table = Calibration.load(ARTIFACT)
    assert table.model_id == "tennis-v1-db8eada3a6ad"
    assert table.slopes == {"atp3": 0.7750117787, "atp5": 1.1278842736, "wta3": 0.8170879949}
    path = tmp_path / "calibration.json"
    table.save(path)
    with pytest.raises(FileExistsError):
        table.save(path)
    path.write_text(json.dumps({**json.loads(path.read_text()), "training_sha256": "changed"}))
    with pytest.raises(ValueError, match="fingerprint"):
        Calibration.load(path)
    train = [played(i, tour=tour, best_of=best, winner=int(i % 7 in (2, 6)), ranks=[3, 5])
             for tour, best in [("atp", 3), ("atp", 5), ("wta", 3)] for i in range(70)]
    model = evaluation.fit_calibration(evaluation.eligible(train)[0])
    assert model == evaluation.fit_calibration(evaluation.eligible(train + [played(100, day="2020-01-03")])[0])
    assert model.sample_sizes == {"atp3": 70, "atp5": 70, "wta3": 70}


def test_crosswalk_requires_unambiguous_pairs_and_uses_neither_winner_nor_score(tmp_path):
    csv = tmp_path / "example.csv"
    header = "tourney_id,tourney_date,tourney_level,surface,winner_name,loser_name,winner_rank,loser_rank,best_of\n"
    source = "".join(f"100,20230101,G,Hard,{a},{b},2,1,5\n" for a, b in [("B", "A"), ("D", "C"), ("F", "E")])
    csv.write_text(header + source)
    event = {"id": "atp:1", "espn_id": "1", "tour": "atp", "start": "2023-01-03", "surface": None}
    rows = [{"event_id": event["id"], "id": pair, "player_ids": list(pair), "qualifying": False}
            for pair in ("AB", "CD", "EF", "GH")]
    data = {"players": [{"id": p, "name": p} for p in "ABCDEFGH"], "events": [event],
            "matches": rows, "issues": []}
    annotate(data, csv)
    assert event["reference_event"] == "100"
    assert rows[0]["ranks"] == [1, 2] and rows[0]["best_of"] == 5
    assert rows[3]["best_of"] is None
    csv.write_text(header + source + source.replace("100,", "101,"))
    annotate(data, csv)
    assert data["issues"][-1]["kind"] == "no_unique_reference_event"
