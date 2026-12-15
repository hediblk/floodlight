from copy import deepcopy
import json

import pytest

from tennis.observations import ObservationConflict, apply_observation, main

AT = "2026-01-23T00:00:00Z"
START = "2026-01-23T01:00:00Z"
LIVE = "2026-01-23T01:10:00Z"
FINAL = "2026-01-23T02:45:00Z"
LATER = "2026-01-23T04:00:00Z"


def raw(*, mid="atp:1", eid="atp:154-2026", status="scheduled", scheduled=START):
    return {
        "schema_version": 1, "source": "espn",
        "events": [{"id": eid, "tour": "atp", "espn_id": eid.split(":")[1].split("-")[0], "season": 2026}],
        "players": [{"id": f"atp:{n}", "tour": "atp", "espn_id": str(n)} for n in (4, 5)],
        "matches": [{
            "id": mid, "tour": "atp", "event_id": eid, "qualifying": False,
            "scheduled_at": scheduled, "status": status, "player_ids": ["atp:4", "atp:5"],
            "winner_id": "atp:4" if status in {"completed", "walkover"} else None,
            "score": [[6, 3], [6, 4]] if status == "completed" else [], "tiebreak": [],
            "final_seen_at": None,
        }],
        "draws": {eid: {"available": False}},
    }


def observed(state):
    return state["snapshot"]["matches"][0]


def test_first_seen_and_cumulative_result_retention_are_immutable():
    before = raw()
    original = deepcopy(before)
    a = apply_observation(None, before, AT)
    assert before == original
    assert observed(a)["started_seen_at"] is None
    b = apply_observation(a, raw(status="in_progress"), LIVE)
    c = apply_observation(b, raw(status="completed"), FINAL)
    d = apply_observation(c, raw(status="completed"), LATER)
    e = apply_observation(d, raw(mid="atp:2", eid="atp:970-2026"), "2026-01-24T04:00:00Z")
    assert observed(d)["started_seen_at"] == "2026-01-23T01:10:00+00:00"
    assert observed(d)["final_seen_at"] == "2026-01-23T02:45:00+00:00"
    assert observed(d)["last_seen_at"] == "2026-01-23T04:00:00+00:00"
    assert observed(e) == observed(d) and len(e["snapshot"]["events"]) == 2
    assert observed(b)["final_seen_at"] is None


def test_schedule_is_not_evidence_and_pre_play_reschedule_is_allowed():
    a = apply_observation(None, raw(), AT)
    b = apply_observation(a, raw(status="delayed"), LIVE)
    c = apply_observation(b, raw(scheduled="2026-01-23T03:00:00Z"), FINAL)
    assert observed(b)["started_seen_at"] is None
    assert observed(c)["scheduled_at"] == "2026-01-23T03:00:00Z"
    d = apply_observation(c, raw(scheduled="2026-01-23T03:00:00Z", status="in_progress"), LATER)
    with pytest.raises(ObservationConflict, match="Reschedule"):
        apply_observation(d, raw(scheduled=START, status="in_progress"), "2026-01-23T05:00:00Z")


def test_terminal_correction_fails_closed_and_walkover_can_precede_schedule():
    a = apply_observation(None, raw(status="walkover"), AT)
    assert observed(a)["started_seen_at"] is None
    assert observed(a)["final_seen_at"] == "2026-01-23T00:00:00+00:00"
    corrected = raw(status="walkover")
    corrected["matches"][0]["winner_id"] = "atp:5"
    with pytest.raises(ObservationConflict, match="corrected or regressed"):
        apply_observation(a, corrected, LIVE)
    assert observed(a)["winner_id"] == "atp:4"


def test_observation_time_and_source_identity_guards():
    with pytest.raises(ObservationConflict, match="UTC"):
        apply_observation(None, raw(), "2026-01-23T00:00:00+01:00")
    a = apply_observation(None, raw(), AT)
    with pytest.raises(ObservationConflict, match="must advance"):
        apply_observation(a, raw(), AT)
    with pytest.raises(ObservationConflict, match="Changed match identity"):
        apply_observation(a, raw(eid="atp:999-2026"), LIVE)
    invalid = raw(status="completed")
    with pytest.raises(ObservationConflict, match="precedes"):
        apply_observation(None, invalid, AT)
    invalid["matches"][0]["final_seen_at"] = AT
    with pytest.raises(ObservationConflict, match="must not supply"):
        apply_observation(None, invalid, FINAL)


def test_fresh_partial_observation_never_claims_old_bracket_is_fresh():
    a = apply_observation(None, raw(), AT)
    b = raw(status="in_progress")
    b["draws"] = {}
    assert not apply_observation(a, b, LIVE)["snapshot"]["draws"]


def test_cli_failed_reconciliation_retains_state_and_export_can_recreate_output(tmp_path):
    state = tmp_path / "tennis-observations"
    capture = tmp_path / "capture.json"
    capture.write_text(json.dumps(raw(status="completed")))
    assert main(["--capture", str(capture), "--captured-at", FINAL, "--state-dir", str(state)]) == 0
    ledger = state / "ledger.json"
    exported = state / "normalized.json"
    old_ledger, old_exported = ledger.read_bytes(), exported.read_bytes()
    capture.write_text(json.dumps(raw()))
    assert main(["--capture", str(capture), "--captured-at", LATER, "--state-dir", str(state)]) == 1
    assert (ledger.read_bytes(), exported.read_bytes()) == (old_ledger, old_exported)
    exported.unlink()
    assert main(["--export", "--state-dir", str(state)]) == 0
    assert exported.read_bytes() == old_exported
