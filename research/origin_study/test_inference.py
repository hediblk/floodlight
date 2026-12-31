import json
import math
from datetime import date, timedelta
from statistics import quantiles

import numpy as np
import pytest

from inference import summarize

START, END = "2026-08-03", "2026-11-02"  # 13 UTC weeks


def pair(i=1, week=0, y=0):
    day = date.fromisoformat(START) + timedelta(weeks=week)
    return {"id": i, "kickoff": f"{day}T00:00:00Z", "y": y,
            "dc": [0.6, 0.3, 0.1], "blend": [0.5, 0.3, 0.2]}


def test_paired_scores_and_classwise_calibration_at_bin_edges():
    data = summarize([pair(3, 2, 2), pair(), pair(2)], START, END)
    assert data["n"] == 3 and data["populated_weeks"] == 2
    assert data["dc"]["log_loss"] == pytest.approx(-(2 * math.log(0.6) + math.log(0.1)) / 3)
    assert data["dc"]["brier"] == pytest.approx((2 * 0.26 + 1.26) / 3)
    assert data["delta"]["log_loss"] == pytest.approx((2 * math.log(1.2) + math.log(0.5)) / 3)
    assert data["delta"]["brier"] == pytest.approx((2 * (0.38 - 0.26) + (0.98 - 1.26)) / 3)
    assert data["dc"]["ece"] == pytest.approx(0.2)
    calibration = data["dc"]["calibration"]
    assert calibration["home"]["bins"][6]["observed"] == pytest.approx(2 / 3)
    assert calibration["home"]["bias"] == pytest.approx(0.6 - 2 / 3)
    assert sum(c["bias"] for c in calibration.values()) == pytest.approx(0)
    assert calibration["draw"]["bins"][3]["n"] == 3
    assert calibration["draw"]["ece"] == pytest.approx(0.3)
    assert calibration["away"]["bins"][1]["probability"] == pytest.approx(0.1)
    assert data["weekly"][1] == {"week": "2026-08-10", "n": 0, "log_loss": None, "brier": None}
    assert data["weekly"][2]["log_loss"] == pytest.approx(math.log(0.5))
    json.dumps(data, allow_nan=False)


def test_circular_intervals_match_fixture_level_resampling():
    by_week = [[] for _ in range(13)]
    for i, week in enumerate([0, 3, 3, 3, 5, 5, 5, 5, 11, 11]):
        by_week[week].append(pair(i + 1, week, i % 3))
    rows = [row for group in by_week for row in group]
    draws, seed = 777, 739
    result = summarize(rows, START, END, draws=draws, seed=seed)
    assert result["bootstrap"]["1"]["valid"] < draws
    for width in (1, 2, 3):
        # Independent check using the sampled fixtures themselves, including
        # repeated fixtures and truncation of the final block at 13 weeks.
        rng = np.random.default_rng(seed)
        losses, briers, frequencies = [], [], []
        for starts in rng.integers(13, size=(draws, math.ceil(13 / width))):
            weeks = [(s + j) % 13 for s in starts for j in range(width)]
            outcomes = [row["y"] for w in weeks[:13] for row in by_week[w]]
            if outcomes:
                frequencies.append([outcomes.count(y) / len(outcomes) for y in range(3)])
                losses.append(sum(math.log([1.2, 1.0, 0.5][y]) for y in outcomes) / len(outcomes))
                briers.append(sum([0.12, -0.08, -0.28][y] for y in outcomes) / len(outcomes))
        interval = result["bootstrap"][str(width)]
        assert interval["valid"] == len(losses) and interval["draws"] == draws
        for metric, values in (("log_loss", losses), ("brier", briers)):
            cuts = quantiles(values, n=40, method="inclusive")
            assert interval[metric] == pytest.approx([cuts[0], cuts[-1]])
        for model in ("dc", "blend"):
            for y, label in enumerate(("home", "draw", "away")):
                errors = [rows[0][model][y] - f[y] for f in frequencies]
                cuts = quantiles(errors, n=40, method="inclusive")
                assert interval["bias"][model][label] == pytest.approx([cuts[0], cuts[-1]])


def test_sparse_samples_and_identical_forecasts():
    for rows in ([], [pair(), pair(2)]):
        result = summarize(rows, START, END)
        assert all(r["valid"] == 0 and r["log_loss"] is None for r in result["bootstrap"].values())
        assert result["bootstrap"]["2"]["bias"]["dc"]["home"] is None
        json.dumps(result, allow_nan=False)
    rows = [{**row, "blend": row["dc"]} for row in (pair(), pair(2, 3, 2), pair(3, 9, 1))]
    result = summarize(rows, START, END, draws=100)
    assert result["delta"] == {"log_loss": 0, "brier": 0}
    assert result["bootstrap"]["2"]["log_loss"] == [0, 0]


@pytest.mark.parametrize("change", [
    {"id": True}, {"id": 2}, {"y": -1}, {"y": True}, {"y": 3}, {"kickoff": "2026-08-10T00:00:00"},
    {"kickoff": "2026-08-02T23:59:59Z"}, {"kickoff": END + "T00:00:00Z"}, {"dc": [0.7, 0.3]},
    {"dc": [0.5, 0.5, 0]}, {"dc": [0.1, 0.4, 0.4]}, {"blend": [0.5, float("nan"), 0.5]},
    {"dc": [-0.1, 0.5, 0.6]}, {"blend": ["0.4", "0.3", "0.3"]},
])
def test_reject_invalid_pairs(change):
    with pytest.raises(ValueError):
        summarize([{**pair(), **change}, pair(2, 1)], START, END)


def test_reject_partial_week_or_empty_window():
    for start in ("2026-08-04", END):
        with pytest.raises(ValueError):
            summarize([], start, END)
