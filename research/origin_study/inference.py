from datetime import date, datetime, timedelta
from math import ceil

import numpy as np

MODELS = ("dc", "blend")
OUTCOMES = ("home", "draw", "away")


def _monday(value):
    day = date.fromisoformat(value)
    if value != day.isoformat() or day.weekday():
        raise ValueError("Window boundaries must be UTC Mondays (YYYY-MM-DD)")
    return day


def _inputs(rows, start, end):
    seen = set()
    weeks, results = [], []
    for row in rows:
        if not isinstance(row, dict) or not {"id", "kickoff", "dc", "blend", "y"} <= row.keys():
            raise ValueError("Incomplete pair")
        fixture, kickoff, result = row["id"], row["kickoff"], row["y"]
        if type(fixture) is not int or fixture in seen:
            raise ValueError(f"Invalid or repeated fixture ID {fixture}")
        seen.add(fixture)
        if type(result) is not int or not 0 <= result <= 2:
            raise ValueError(f"Invalid H/D/A outcome for fixture {fixture}")
        if not isinstance(kickoff, str) or kickoff[10:11] != "T" or not kickoff.endswith("Z"):
            raise ValueError(f"Expected UTC kickoff ending in Z for fixture {fixture}")
        day = datetime.fromisoformat(kickoff).date()
        if not start <= day < end:
            raise ValueError(f"Fixture {fixture} outside window")
        weeks.append((day - start).days // 7)
        results.append(result)

    p = np.array([[r[k] for r in rows] for k in MODELS]) if rows else np.empty((2, 0, 3))
    if p.shape != (2, len(rows), 3) or p.dtype.kind != "f":
        raise ValueError("Expected two numeric probability triples per fixture")
    p = p.astype(float, copy=False)
    if (not np.isfinite(p).all() or (p <= 0).any() or (p >= 1).any()
            or (np.abs(p.sum(axis=2) - 1) > 1e-10).any()):
        raise ValueError("Each H/D/A triple must be strictly positive and sum to one")
    return np.array(weeks, dtype=int), np.array(results, dtype=int), p


def _calibration(probs, truth):
    classes = {}
    for label, p, y in zip(OUTCOMES, probs.T, truth.T):
        index = np.searchsorted(np.arange(1, 10) / 10, p, side="right")
        counts = np.bincount(index, minlength=10)
        expected = np.bincount(index, weights=p, minlength=10)
        actual = np.bincount(index, weights=y, minlength=10)
        bins = [{"lo": i / 10, "hi": (i + 1) / 10, "n": int(n),
                 "probability": float(expected[i] / n) if n else None,
                 "observed": float(actual[i] / n) if n else None} for i, n in enumerate(counts)]
        ece = float(np.abs(expected - actual).sum() / len(p)) if len(p) else None
        classes[label] = {"bias": float((p - y).mean()) if len(p) else None, "ece": ece, "bins": bins}
    return {"calibration": classes, "ece": sum(c["ece"] for c in classes.values()) / 3 if len(probs) else None}


def _bootstrap(weekly, width, draws, seed):
    # Sample the whole calendar, including empty weeks. Keep all fixtures in a
    # sampled week together, then divide by the resampled number of fixtures.
    out = {"draws": 0, "valid": 0, "log_loss": None, "brier": None,
           "bias": {model: dict.fromkeys(OUTCOMES) for model in MODELS}}
    size = len(weekly)
    if not draws or width >= size or np.count_nonzero(weekly[:, 0]) < 2:
        return out
    rng = np.random.default_rng(seed)
    batches = []
    for first in range(0, draws, 256):
        batch = min(draws - first, 256)
        starts = rng.integers(size, size=(batch, ceil(size / width)))
        blocks = (starts[:, :, None] + np.arange(width)) % size
        # Count each week's multiplicity per draw without copying score rows.
        selected = blocks.reshape(batch, -1)[:, :size]
        bins = selected + np.arange(batch)[:, None] * size
        weights = np.bincount(bins.ravel(), minlength=batch * size).reshape(batch, size)
        sample = weights @ weekly
        valid = sample[sample[:, 0] > 0]
        batches.append(valid[:, 1:] / valid[:, :1])
    values = np.vstack(batches)
    out.update(draws=draws, valid=len(values))
    if len(values):
        bounds = np.quantile(values, [0.025, 0.975], axis=0, method="linear").T
        out["log_loss"], out["brier"] = bounds[:2].tolist()
        for model, intervals in zip(MODELS, np.split(bounds[2:], len(MODELS))):
            out["bias"][model] = dict(zip(OUTCOMES, intervals.tolist()))
    return out


def _means(n, sums):
    return {"log_loss": float(sums[0] / n) if n else None, "brier": float(sums[1] / n) if n else None}


def summarize(rows, start, end, *, draws=10000, seed=127):
    start, end = _monday(start), _monday(end)
    if end <= start or type(draws) is not int or draws < 0 or type(seed) is not int or seed < 0:
        raise ValueError("Expected a nonempty window and nonnegative integer draws and seed")
    week, y, p = _inputs(list(rows), start, end)
    n = len(y)
    truth = np.eye(3)[y]
    losses = np.stack((-np.log(p[:, np.arange(n), y]), np.square(p - truth).sum(axis=2)), axis=2)
    deltas = losses[1] - losses[0]
    # Store counts, two paired loss differences, then signed H/D/A calibration
    # errors (forecast minus outcome) for each model.
    contributions = np.column_stack((np.ones(n), deltas, p[0] - truth, p[1] - truth))
    weekly = np.zeros(((end - start).days // 7, contributions.shape[1]))
    np.add.at(weekly, week, contributions)
    return {
        "n": n, "populated_weeks": int(np.count_nonzero(weekly[:, 0])),
        **{key: {**_means(n, losses[i].sum(axis=0)), **_calibration(p[i], truth)}
           for i, key in enumerate(MODELS)},
        "delta": _means(n, deltas.sum(axis=0)),
        "weekly": [{"week": (start + timedelta(weeks=i)).isoformat(), "n": int(count), **_means(count, sums)}
                   for i, (count, *sums) in enumerate(weekly[:, :3])],
        "bootstrap": {str(w): _bootstrap(weekly, w, draws, seed) for w in (1, 2, 3)},
    }
