from pathlib import Path
from shutil import copytree

import pytest


@pytest.fixture
def export(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import build_tennis_data as exporter
    from rehearse_tennis import sample

    monkeypatch.setattr(exporter, "MODE", "published")
    return exporter, sample()


BEFORE = "2027-01-15T00:00:00Z"
DEPLOYED = "2027-01-15T00:10:00Z"
STAGED = "2027-01-15T00:30:00Z"
PLAYING = "2027-01-15T01:05:00Z"
ORIGIN = "2027-01-15T01:06:00Z"
FINISHED = "2027-01-15T02:40:00Z"
LATER = "2027-01-15T02:41:00Z"
EVENT = Path("events/2027/atp-999.json")
RECEIPTS = Path("history/2027/tennis-forecasts/atp.json")


def mark_running(data):
    data["matches"][0].update(status="in_progress", started_seen_at=PLAYING)


def test_failed_deploy_uses_acknowledged_candidate_and_preserves_receipts(tmp_path, export):
    exporter, data = export
    baseline, working = (tmp_path / key / "tennis" for key in ("deployed", "working"))
    exporter.refresh(baseline, data, BEFORE)
    copytree(baseline, working)
    exporter.refresh(working, data, STAGED)
    # The failed newer deployment has a different origin, model and prediction.
    changed = exporter.load(working / EVENT)
    changed["matches"][0].update(p=[.4, .6], model="staging-only")
    exporter.save(working / EVENT, changed)
    mark_running(data)
    exporter.refresh(working, data, ORIGIN, published_baseline=baseline, published_at=DEPLOYED)
    receipts = exporter.load(working / RECEIPTS)
    assert receipts["atp:m0"] == {
        "schema_version": 1, "mode": "published", "event_id": "atp:999-2027",
        "generated_at": BEFORE, "published_at": "2027-01-15T00:10:00+00:00",
        "p": [.5, .5], "players": ["atp:0", "atp:1"], "scheduled": "2027-01-15T01:00:00Z",
        "model": exporter.load(baseline / EVENT)["matches"][0]["model"],
    }

    # Recovery from a local staging tree without the receipt still keeps the
    # exact receipt acknowledged by deployment, unchanged through the result.
    acknowledged = tmp_path / "subsequent-deploy" / "tennis"
    copytree(working, acknowledged)
    (working / RECEIPTS).unlink()
    data["matches"][0].update(status="completed", final_seen_at=FINISHED, winner_id="atp:1")
    exporter.refresh(working, data, LATER, published_baseline=acknowledged, published_at="2027-01-15T01:10:00Z")
    assert exporter.load(working / RECEIPTS) == receipts


@pytest.mark.parametrize("baseline_mode, deployed", [
    (None, None),
    ("rehearsal", DEPLOYED),
    ("published", "2027-01-15T01:00:00Z"),
    ("published", PLAYING),
])
def test_unacknowledged_preview_or_late_candidate_is_never_published(
    tmp_path, export, monkeypatch, baseline_mode, deployed
):
    exporter, data = export
    baseline = None
    if baseline_mode:
        baseline = tmp_path / "deployed" / "tennis"
        monkeypatch.setattr(exporter, "MODE", baseline_mode)
        exporter.refresh(baseline, data, BEFORE)
    monkeypatch.setattr(exporter, "MODE", "published")
    working = tmp_path / "working" / "tennis"
    exporter.refresh(working, data, STAGED)
    mark_running(data)
    exporter.refresh(working, data, ORIGIN, published_baseline=baseline, published_at=deployed)
    assert exporter.load(working / RECEIPTS) == {}
    assert exporter.load(working / EVENT)["matches"][0]["p"] is None


def test_pending_stale_candidate_cannot_be_frozen_without_match_observation(tmp_path, export):
    exporter, data = export
    baseline, working = (tmp_path / key / "tennis" for key in ("deployed", "working"))
    exporter.refresh(baseline, data, BEFORE)
    exporter.refresh(working, data, STAGED)
    mark_running(data)
    data["observed_at"] = "2027-01-15T01:05:30Z"
    for i, match in enumerate(data["matches"]):
        match["last_seen_at"] = PLAYING if i == 0 else data["observed_at"]
    exporter.refresh(working, data, ORIGIN, published_baseline=baseline, published_at=DEPLOYED)
    assert exporter.load(working / RECEIPTS) == {}


def test_does_not_carry_legacy_unacknowledged_published_receipt(tmp_path, export):
    exporter, data = export
    baseline = tmp_path / "deployed" / "tennis"
    exporter.refresh(baseline, data, BEFORE)
    candidate = exporter.load(baseline / EVENT)["matches"][0]
    exporter.save(baseline / RECEIPTS, {"atp:m0": {
        **exporter.header(BEFORE), "event_id": "atp:999-2027", "scheduled": candidate["scheduled"],
        "p": candidate["p"], "players": candidate["players"], "model": candidate["model"],
    }})
    # Neither the old receipt's label nor a deployment after play proves it.
    working = tmp_path / "working" / "tennis"
    copytree(baseline, working)
    mark_running(data)
    exporter.refresh(working, data, ORIGIN, published_baseline=baseline, published_at=PLAYING)
    assert exporter.load(working / RECEIPTS) == {}


def test_only_recent_established_players_are_ranked_and_snapshotted(tmp_path, export):
    exporter, _ = export
    rows = [{"id": f"atp:{i}", "tour": "atp", "overall": overall, "n": n, "last_match": last}
            for i, (overall, n, last) in enumerate(
                [(2200, 300, "2025-01-26"), (2100, 19, "2027-01-01"), (1900, 20, "2027-01-01")], 1)]

    class Stub:
        model_id = "stub"
        def rows(self):
            return rows

    exporter.rankings(tmp_path, "atp", Stub(), {r["id"]: {"name": r["id"]} for r in rows}, BEFORE, [])
    board = exporter.load(tmp_path / "players-atp.json")["players"]
    assert [(p["id"], p["rank"], len(p["history"])) for p in board] == [
        ("atp:3", 1, 1), ("atp:1", None, 0), ("atp:2", None, 0)]
