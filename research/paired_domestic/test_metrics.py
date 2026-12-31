import math

import pytest

from research.paired_domestic.evaluate import block_interval, summarize


def row(week, blend, dc, published, y):
    return {"week": week, "blend": blend, "dc": dc, "published": published, "y": y}


def test_summarize_uses_natural_log_sum_brier_and_signed_delta():
    rows = [
        row("2025-01-06", [.6, .3, .1], [.5, .3, .2], [.4, .4, .2], 0),
        row("2025-01-13", [.2, .5, .3], [.3, .4, .3], [.2, .3, .5], 2),
    ]
    result = summarize(rows)
    for key in ("blend", "dc", "published"):
        probs = [r[key] for r in rows]
        ll = sum(-math.log(p[r["y"]]) for p, r in zip(probs, rows)) / 2
        brier = sum(sum((p[i] - (i == r["y"])) ** 2 for i in range(3)) for p, r in zip(probs, rows)) / 2
        assert result[key]["log_loss"] == pytest.approx(ll)
        assert result[key]["brier"] == pytest.approx(brier)
    for metric in ("log_loss", "brier"):
        assert result["delta"][metric] == pytest.approx(result["blend"][metric] - result["dc"][metric])


def test_summarize_equal_probabilities_have_expected_scores():
    rows = [row("2025-01-06", [1 / 3] * 3, [1 / 3] * 3, [1 / 3] * 3, y) for y in range(3)]
    result = summarize(rows)
    for key in ("blend", "dc", "published"):
        assert result[key]["log_loss"] == pytest.approx(math.log(3))
        assert result[key]["brier"] == pytest.approx(2 / 3)


def test_block_interval_is_paired_order_invariant_and_week_bootstrapped():
    rows = [
        row("2025-01-06", [.7, .2, .1], [.5, .3, .2], [.4, .4, .2], 0),
        row("2025-01-06", [.2, .6, .2], [.3, .5, .2], [.3, .4, .3], 1),
        row("2025-01-13", [.3, .3, .4], [.2, .3, .5], [.2, .4, .4], 2),
    ]
    # With two weeks each endpoint is a draw of one whole week twice.
    # Individual match resampling would also admit the extreme single match.
    expected = [(math.log(.5 / .7) + math.log(.5 / .6)) / 2, math.log(.5 / .4)]
    assert block_interval(rows) == pytest.approx(expected)
    assert block_interval(rows[::-1]) == pytest.approx(expected)


def test_block_interval_needs_two_populated_weeks():
    one = [row("2025-01-06", [.6, .3, .1], [.5, .3, .2], [.4, .4, .2], 0)]
    assert block_interval([]) is None
    assert block_interval(one) is None
