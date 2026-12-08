import numpy as np
import pandas as pd
import pytest

from standing_prediction.dixon_coles import fit_dixon_coles
from standing_prediction.xg import attach_xg, blend_xg_strengths, fit_xg_strengths

TEAMS = ["Alpha", "Bravo", "Charlie", "Delta"]


def round_robin(start, seasons=1, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    day = pd.Timestamp(start, tz="UTC")
    for _ in range(seasons):
        for home in TEAMS:
            for away in TEAMS:
                if home != away:
                    strength = TEAMS.index(away) - TEAMS.index(home)
                    rows.append({"utcDate": day, "homeTeam": home, "awayTeam": away,
                                 "homeGoals": int(rng.poisson(1.4 + 0.2 * strength)),
                                 "awayGoals": int(rng.poisson(1.1 - 0.1 * strength))})
                    day += pd.Timedelta(days=3)
    out = pd.DataFrame(rows)
    out["home_xg"] = out["homeGoals"] * 0.8 + 0.3
    out["away_xg"] = out["awayGoals"] * 0.8 + 0.3
    return out


def test_attach_xg_rejects_score_and_kickoff_mismatches():
    results = pd.DataFrame({
        "utcDate": pd.to_datetime(["2024-08-01 18:00", "2024-08-02 18:00", "2024-08-03 18:00"], utc=True),
        "homeTeam": ["Alpha", "Bravo", "Charlie"], "awayTeam": ["Bravo", "Charlie", "Alpha"],
        "homeGoals": [1, 2, 0], "awayGoals": [0, 2, 0],
    })
    xg = pd.DataFrame({
        "utcDate": pd.to_datetime(["2024-08-01 18:00", "2024-08-02 18:00", "2024-08-09 18:00"], utc=True),
        "homeTeam": ["Alpha", "Bravo", "Charlie"], "awayTeam": ["Bravo", "Charlie", "Alpha"],
        "homeGoals": [1, 1, 0], "awayGoals": [0, 2, 0], "home_xg": [1.5, 0.9, 0.4], "away_xg": [0.2, 1.1, 0.6],
    })
    out = attach_xg(results, xg)
    assert out["home_xg"].tolist()[0] == 1.5
    assert out[["home_xg", "away_xg"]].iloc[1:].isna().all().all()
    coverage = out.attrs["xg_coverage"]
    assert (coverage["matched"], coverage["score_mismatch"], coverage["kickoff_mismatch"]) == (1, 1, 1)


def test_xg_blend_is_identity_at_zero_and_uses_xg_strengths_at_one():
    matches = round_robin("2023-08-01", seasons=2)
    dc = fit_dixon_coles(matches)
    xg = fit_xg_strengths(matches)
    assert blend_xg_strengths(dc, xg, 0.0) is dc
    full = blend_xg_strengths(dc, xg, 1.0)
    assert full.attack[full.team_index["Alpha"]] == pytest.approx(xg.attack["Alpha"])


def test_xg_scale_stretches_only_the_xg_part_of_the_blend():
    matches = round_robin("2023-08-01", seasons=2)
    dc = fit_dixon_coles(matches)
    xg = fit_xg_strengths(matches)
    plain, scaled = blend_xg_strengths(dc, xg, 0.75), blend_xg_strengths(dc, xg, 0.75, scale=1.2)
    assert blend_xg_strengths(dc, xg, 0.75, scale=1.0).attack == pytest.approx(plain.attack)
    i = dc.team_index["Alpha"]
    assert scaled.attack[i] == pytest.approx(0.25 * dc.attack[i] + 0.75 * 1.2 * xg.attack["Alpha"])
    assert scaled.defense[i] == pytest.approx(0.25 * dc.defense[i] + 0.75 * 1.2 * xg.defense["Alpha"])
    assert blend_xg_strengths(dc, xg, 0.0, scale=1.2) is dc
    with pytest.raises(ValueError):
        blend_xg_strengths(dc, xg, 0.75, scale=0.0)


def test_xg_fit_excludes_matches_at_or_after_reference_date():
    matches = round_robin("2023-08-01")
    cutoff = matches["utcDate"].iloc[6]
    before = fit_xg_strengths(matches, reference_date=cutoff)
    altered = matches.copy()
    altered.loc[6:, ["home_xg", "away_xg"]] = 5.0
    assert fit_xg_strengths(altered, reference_date=cutoff).attack == before.attack
    assert before.matches == 6
