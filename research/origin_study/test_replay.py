from copy import deepcopy
import json
import socket

import numpy as np
import pandas as pd
import pytest

import replay
from standing_prediction.predict_positions import fit_prediction_models, fixture_forecasts


@pytest.fixture(scope="module")
def history():
    replay.verify()
    data = replay.load()
    assert len(data) == 21886
    assert len(data[data.season.isin(replay.DEV["seasons"])]) == 19763
    pl = data[(data.league == "PL") & data.season.isin([2021, 2022, 2023])]
    return pl.assign(xg_at=pl.utcDate + pd.Timedelta(hours=48))


def example(history):
    origin = history[history.season == 2023].origin.iloc[40]
    group = history[history.origin == origin]
    return origin, group


def test_component_matches_production_on_identical_history(history, monkeypatch):
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("network"))
    origin, group = example(history)
    train = replay.training(history, origin)
    rows = list(replay.predict(train, group[replay.KEY], origin, True))
    dc, elo = fit_prediction_models(train, teams=sorted(set(history.homeTeam)), reference_date=origin)
    prod = fixture_forecasts(group[replay.KEY], dc=dc, elo=elo, forecast_at=origin,
                             weights=replay.defaults.DEFAULT_WEIGHTS, odds=None)
    for r, p in zip(rows, prod, strict=True):
        np.testing.assert_allclose(r["blend"], [p["p_home"], p["p_draw"], p["p_away"]], rtol=0, atol=1e-12)
        np.testing.assert_allclose(r["dc"], dc.match_outcome_probs(r["home"], r["away"]), rtol=0, atol=1e-12)
        assert "y" not in r and r["last_result"] < r["origin"] < r["kickoff"]


def test_mutating_hidden_data_and_all_prices_cannot_change_predictions(history):
    origin, group = example(history)
    altered = history.copy()
    altered.loc[altered.result_at >= origin, replay.SCORES] = [9, 9]
    altered.loc[altered.xg_at >= origin, replay.XG] = [12., 0.]
    altered["observed_at"], altered["odds"] = origin - pd.Timedelta(hours=1), 1.1
    def run(frame):
        return list(replay.predict(replay.training(frame, origin), group[replay.KEY], origin, True))
    assert run(history) == run(altered)


def test_equality_is_too_late_and_missing_xg_does_not_drop_results(history):
    origin, group = example(history)
    subset = history.iloc[:4].copy()
    a, b, c, d = subset.index
    subset.loc[a, "result_at"] = origin
    subset.loc[b, "xg_at"] = origin
    subset.loc[c, "home_xg"] = np.nan
    train = replay.training(subset, origin)
    assert list(train.index) == [b, c, d]
    assert train.loc[[b, c], replay.XG].isna().all().all()
    assert train.loc[d, replay.XG].notna().all()
    assert replay.training(group, origin).empty


@pytest.mark.parametrize("field,value", [
    ("home", "another club"), ("away", "another club"), ("id", 99_999_999), ("season", 2024),
    ("league", "BL1"), ("kickoff", "2023-10-12T00:00:00Z"), ("origin", "2023-10-11T00:00:00Z"),
])
def test_wrong_identity_or_time_is_rejected(history, field, value):
    origin, group = example(history)
    m = group.iloc[:1]
    row = next(replay.predict(replay.training(history, origin), m[replay.KEY], origin, False))
    with pytest.raises(ValueError, match="conflicting"):
        replay.settle([{**row, field: value}], m)


def test_no_selective_or_duplicated_predictions(history):
    origin, group = example(history)
    rows = list(replay.predict(replay.training(history, origin), group[replay.KEY], origin, False))
    with pytest.raises(ValueError, match="Unforecast"):
        replay.settle(rows[:-1], group)
    with pytest.raises(ValueError, match="duplicate"):
        replay.settle(rows + rows, group)
    scored = replay.settle(deepcopy(rows), group)
    assert len(scored) == len(group)
    assert all(r["y"] in (0, 1, 2) and "half" not in r for r in scored)
    json.dumps(scored, allow_nan=False)


def test_invalid_source_cannot_disappear_silently(history):
    duplicate = history.iloc[:2].copy()
    duplicate["id"] = 99
    with pytest.raises(ValueError, match="duplicate"):
        replay.validate(duplicate)
    duplicate["id"] = [99, 100]
    duplicate[["homeTeam", "awayTeam"]] = ["a", "b"]
    with pytest.raises(ValueError, match="Ambiguous"):
        replay.validate(duplicate)
    with pytest.raises(ValueError, match="Invalid"):
        replay.validate(history.assign(awayGoals=-1))


def test_archive_hash_guard(monkeypatch):
    monkeypatch.setitem(replay.PLAN, "understat_digest", "changed")
    with pytest.raises(ValueError, match="archive drift"):
        replay.verify()


def test_overlaps_and_feature_clock_bypass_fail_closed(history):
    origin, group = example(history)
    train = replay.training(history, origin)
    for invalid in (train.assign(xg_at=origin), train.assign(result_at=origin),
                    train.assign(id=group.iloc[0].id)):
        with pytest.raises(ValueError, match="training window"):
            list(replay.predict(invalid, group[replay.KEY], origin, False))
    with pytest.raises(ValueError, match="Duplicate outcome"):
        replay.settle([], pd.concat([group, group]))
    with pytest.raises(ValueError, match="Mixed"):
        replay.replay((pd.concat([history, history.assign(league="SA")]), 2023, 48))
    with pytest.raises(ValueError, match="drifted"):
        replay.replay((history.assign(origin=origin), 2023, 48))


def test_analysis_requires_unchanged_ledger_and_source_outcomes(history, monkeypatch, tmp_path):
    import analyze

    monkeypatch.setattr(analyze, "OUT", tmp_path)
    origin, group = example(history)
    rows = list(replay.predict(replay.training(history, origin), group[replay.KEY], origin, False))
    scored = replay.settle(rows, group)
    path = tmp_path / "test.jsonl"

    def write():
        path.write_text("".join(json.dumps(r) + "\n" for r in scored))
        return {"files": {path.name: analyze.sha256(path.read_bytes()).hexdigest()}}

    run = write()
    assert len(analyze.read("test", run, group)) == len(group)
    scored[0]["y"] = (scored[0]["y"] + 1) % 3
    updated = write()
    with pytest.raises(ValueError, match="Changed ledger"):
        analyze.read("test", run, group)
    with pytest.raises(ValueError, match="outcomes disagree"):
        analyze.read("test", updated, group)
    scored[0]["last_xg"] = scored[0]["origin"]
    with pytest.raises(ValueError, match="timestamp"):
        analyze.read("test", write(), group)
