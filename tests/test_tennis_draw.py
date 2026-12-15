import math

import pytest

from tennis.draw import forecast_draw
from tennis.tournament_replay import replay


def test_exact_knockout_and_no_resampling():
    calls = []
    def p(a, b):
        calls.append((a, b))
        return 0.5

    result = forecast_draw([str(i) for i in range(128)], p)
    assert result["42"] == [0.5 ** r for r in range(1, 8)]
    assert [sum(row) for row in zip(*result.values())] == [64, 32, 16, 8, 4, 2, 1]
    assert len(set(calls)) == len(calls) == 8128


def test_qualifying_mixture_bye_and_result():
    result = forecast_draw(["a", None, {"b": 0.75, "c": 0.25}, "d"], lambda a, b: 0.5)
    assert result == {"a": [1, 0.5], "b": [0.375, 0.1875], "c": [0.125, 0.0625], "d": [0.5, 0.25]}
    updated = forecast_draw(["a", None, "b", "replacement"], lambda a, b: 0.6,
                            {(1, 1): "replacement"})
    assert updated == {"a": [1, 0.6], "replacement": [1, 0.4], "b": [0, 0]}


@pytest.mark.parametrize("slots,winners", [
    (["a", "a"], {}), (["a", "b", "c"], {}), ([None, None], {}),
    (["a", {"b": 0.5, "a": 0.5}], {}), (["a", {"b": 0.3}], {}),
    (["a", "b"], {(1, 1): "a"}), (["a", "b"], {(1, 0): "x"}),
    (["a", "b", "c", "d"], {(2, 0): "a"}),
    (["a", "b", "c", "d"], {(1, 0): "b", (1, 1): "c", (2, 0): "a"}),
])
def test_rejects_incomplete_and_contradictory_draws(slots, winners):
    with pytest.raises(ValueError):
        forecast_draw(slots, lambda a, b: 0.5, winners)


@pytest.mark.parametrize("invalid", [-1, 2, math.nan])
def test_rejects_invalid_chances(invalid):
    with pytest.raises(ValueError):
        forecast_draw(["a", "b"], lambda a, b: invalid)


def test_opening_replay_does_not_peek_at_winners_and_walkovers_need_dates():
    event = {"id": "atp:1-2025", "season": 2025, "surface": "hard", "best_of": 3}
    spots, matches = [], []
    for i, pair in enumerate(["ab", "cd", "ac"]):
        rd, slot = ("SF", i) if i < 2 else ("F", 0)
        players = ["atp:" + p for p in pair]
        spots.append({"match_id": str(i), "round": rd, "slot": slot,
                      "players": [{"id": p, "seed": None} for p in players]})
        matches.append({"id": str(i), "player_ids": players, "winner_id": players[0],
                        "status": "completed", "round": rd, "slot": slot, "tour": "atp",
                        "scheduled_at": f"2025-01-0{1 + i // 2}T12:00:00Z",
                        "surface": "hard", "best_of": 3})
    data = {"events": [event], "matches": matches, "draws": {
        event["id"]: {"available": True, "rows": spots}
    }}
    scores = replay(data, None)
    assert scores["opening"]["model"]["winner_log_loss"] == pytest.approx(math.log(4))
    assert scores["opening"]["model"]["reach_brier_sum"] == 1.75
    assert scores["subsequent_days"]["model"]["winner_log_loss"] == pytest.approx(math.log(2))
    matches[2].update(status="walkover", scheduled_at=None)
    scores = replay(data, None)
    assert scores["daily_exclusions"] == {event["id"]: "undated walkover"}
    assert not scores["subsequent_days"]
