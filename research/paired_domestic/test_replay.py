import json
import math
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from research.paired_domestic import evaluate as ev
from standing_prediction.predict_positions import fixture_forecasts


@pytest.fixture(scope="module")
def example():
    slug = "bundesliga"
    rev = "a1b31af0aeded76cdd9906e68891893abc100660"
    engine = ev.archive(rev, "matchups")["engines"][slug]
    before = ev.load_origin(rev, "BL1", slug, engine)[565852]
    match = ev.fixtures(ev.archive(ev.END, f"matches/{slug}"), slug)[565852]
    receipt = ev.archive(ev.END, f"history/2026/forecasts/{slug}")["fixtures"]["565852"]
    return match, receipt, before, engine, "2026-11-06T08:02:33Z"


def test_original_engine_reference_and_current_shape(example):
    _, _, before, engine, _ = example
    dc, elo = ev.models(engine)
    original = replace(dc, **ev.defaults.POISSON)
    for ref in engine["reference"]:
        home, away = ref["home"], ref["away"]
        p = ev.blend_probabilities(original.match_outcome_probs(home, away),
                                   p_elo=elo.predict_probs(home, away), weights=engine["weights"])
        np.testing.assert_allclose(p, ref["p"], rtol=0, atol=1e-12)
    clubs = before["home_slug"], before["away_slug"]
    assert dc.match_outcome_probs(*clubs) != original.match_outcome_probs(*clubs)


def test_no_odds_production_path_and_later_quote(example):
    match, receipt, before, engine, captured = example
    pair = ev.pair(*example)
    home, away = before["home_slug"], before["away_slug"]
    dc, elo = ev.models(engine)
    origin = ev.utc(engine["as_of"])
    fixture = pd.DataFrame([dict(homeTeam=home, awayTeam=away, utcDate=before["kickoff"])])
    quote = dict(home_team=home, away_team=away, commence_time=before["kickoff"],
                 p_home_book=.98, p_draw_book=.01, p_away_book=.01)

    def production(offset):
        odds = None if offset is None else pd.DataFrame([{**quote, "observed_at": origin + offset}])
        row, = fixture_forecasts(fixture, dc=dc, elo=elo, forecast_at=origin,
                                 weights=ev.defaults.DEFAULT_WEIGHTS, odds=odds)
        return tuple(row[f"p_{side}"] for side in ("home", "draw", "away"))

    assert production(None) == pair["blend"] == production(timedelta(seconds=1))
    assert production(-timedelta(seconds=1)) != pair["blend"]  # Positive control
    grid = dc.score_matrix(home, away)[1]
    np.testing.assert_allclose(pair["dc"], [np.tril(grid, -1).sum(), grid.trace(), np.triu(grid, 1).sum()],
                               atol=1e-14, rtol=0)
    altered = ev.pair(match, receipt, {**before, "odds": quote}, engine, captured)
    assert altered == pair


@pytest.mark.parametrize("change", [{"id": 1}, {"home_id": 1}, {"away_id": 1},
                                     {"kickoff": "2026-11-06T20:00:00Z"}])
def test_wrong_fixture_rejected(example, change):
    match, receipt, before, engine, captured = example
    with pytest.raises(ValueError, match="Wrong fixture"):
        ev.pair(match, receipt, {**before, **change}, engine, captured)


def test_no_late_origins_duplicate_ids_or_drift(example, monkeypatch):
    match, receipt, before, engine, captured = example
    with pytest.raises(ValueError, match="origin"):
        ev.pair(match, receipt, before, engine, match["kickoff"])
    with pytest.raises(ValueError, match="origin"):
        ev.pair(match, receipt, before, {**engine, "as_of": captured}, captured)
    with pytest.raises(ValueError, match="duplicate"):
        ev.fixtures({"slug": "s", "matches": [match, match]}, "s")
    monkeypatch.setitem(ev.PLAN, "weights_sha256", "changed")
    with pytest.raises(ValueError, match="digest"):
        ev.verify_freeze()


def test_frozen_cli():
    subprocess.run([sys.executable, str(Path(ev.__file__).relative_to(ev.ROOT))],
                   cwd=ev.ROOT, check=True)
    rows = json.loads((ev.OUT / "ledger.json").read_text())
    summary = json.loads((ev.OUT / "summary.json").read_text())
    assert len({(r["league"], r["id"]) for r in rows}) == len(rows) == 657
    assert [(summary["league"][lg]["eligible"], summary["league"][lg]["scored"])
            for lg in ev.PLAN["leagues"]] == [(140, 49), (152, 43), (108, 36), (140, 40), (117, 36)]
    pairs = [r for r in rows if r["status"] == "paired"]
    assert len(pairs) == 204
    assert [r["id"] for r in rows if r["status"] == "kickoff_changed"] == [560673]
    for r in pairs:
        assert ev.utc(r["origin"]) <= ev.utc(r["generated_at"]) <= ev.utc(r["captured"]) < ev.utc(r["kickoff"])
        y = 1 + (r["score"][0] < r["score"][1]) - (r["score"][0] > r["score"][1])
        assert r["delta"]["log_loss"] == pytest.approx(math.log(r["dc"][y] / r["blend"][y]))
        assert r["delta"]["brier"] == pytest.approx(sum(
            (r["blend"][i] - (i == y))**2 - (r["dc"][i] - (i == y))**2 for i in range(3)))
    overall = summary["overall"]
    for metric, expected in [("log_loss", .002119919027), ("brier", .001587496658)]:
        assert overall["scores"]["delta"][metric] == pytest.approx(expected)
        assert sum(r["delta"][metric] for r in pairs) / len(pairs) == pytest.approx(expected)
    assert overall["log_loss_interval"] == pytest.approx([.000461543943, .004758838612])
    future = summary["plan"]["prospective"]
    start, stop = map(ev.utc, [future["kickoff_start_inclusive"], future["kickoff_end_exclusive"]])
    assert start.weekday() == 0 and stop - start == timedelta(weeks=12)
    assert ev.utc(ev.PLAN["as_of"]) < start < stop < ev.utc(future["outcomes_as_of"])
