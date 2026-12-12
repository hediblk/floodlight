import numpy as np
import pandas as pd

from conftest import TEAMS
from standing_prediction.simulate import FixtureSimulationSpec, fixture_stakes, simulate_season_scores, upcoming_fixtures

SCORES = np.array([[1, 0], [0, 0], [0, 1]])
ONE_HOT = tuple(np.eye(3))


def spec(home, away, p):
    return FixtureSimulationSpec(home, away, *p, SCORES, ONE_HOT)


def standings():
    return pd.DataFrame({"team": TEAMS, "points": [10, 10, 1, 0], "goals_for": [10, 8, 2, 1], "goals_against": [5, 5, 9, 9]})


def league(p_decider=(0.4, 0.2, 0.4)):
    return [spec("Alpha", "Bravo", p_decider), spec("Charlie", "Delta", (0.5, 0.25, 0.25)), spec("Delta", "Alpha", (0.3, 0.3, 0.4))]


def test_tracking_changes_nothing_else():
    plain = simulate_season_scores(league(), standings(), n_sim=500, seed=3)
    counts, _, details = simulate_season_scores(league(), standings(), n_sim=500, seed=3, track=[0, 1], return_details=True)
    pd.testing.assert_frame_equal(plain, counts)
    assert details["outcomes"].shape == (500, 2) and details["places"].shape == (500, 4)


def test_outcomes_follow_the_sampled_scores_and_places_rebuild_the_counts():
    n_sim = 800
    counts, _, details = simulate_season_scores(league(), standings(), n_sim=n_sim, seed=11, track=[0, 2])
    drawn = SCORES[np.random.default_rng(11).choice(3, size=n_sim, p=[0.4, 0.2, 0.4])]
    assert (details["outcomes"][:, 0] == np.where(drawn[:, 0] > drawn[:, 1], 0, np.where(drawn[:, 0] == drawn[:, 1], 1, 2))).all()
    for pos in range(4):
        assert np.bincount(np.where(details["places"] == pos)[1], minlength=4).tolist() == counts.iloc[:, pos].tolist()


def test_a_decisive_game_moves_the_title_to_the_winner_only():
    _, _, details = simulate_season_scores(league(), standings(), n_sim=2000, seed=5, track=[0])
    stakes = fixture_stakes(details["outcomes"], details["places"], TEAMS, top=2, releg_from=3)[0]
    assert sum(stakes["n"]) == 2000
    assert stakes["teams"]["Alpha"] == {"title": [100, 100, 0]}
    assert stakes["teams"]["Bravo"] == {"title": [0, 0, 100]}
    assert set(stakes["teams"]) == {"Alpha", "Bravo"}


def test_teams_a_fixture_does_not_touch_show_no_noise():
    table = pd.DataFrame({"team": TEAMS, "points": [0, 0, 10, 10], "goals_for": [5, 5, 10, 10], "goals_against": [5] * 4})
    games = [spec("Alpha", "Bravo", (0.4, 0.2, 0.4)), spec("Charlie", "Delta", (0.5, 0.0, 0.5))]
    for seed in range(1, 6):
        _, _, details = simulate_season_scores(games, table, n_sim=1000, seed=seed, track=[0, 1])
        apart, decider = fixture_stakes(details["outcomes"], details["places"], TEAMS, top=2, releg_from=4)
        assert set(apart["teams"]) == {"Alpha", "Bravo"} and set(apart["teams"]["Alpha"]) == {"releg"}
        assert decider["teams"]["Charlie"] == {"title": [100, None, 0]} and decider["teams"]["Delta"] == {"title": [0, None, 100]}


def test_thin_results_are_hidden_and_small_swings_dropped():
    outcomes = np.repeat([0, 1, 2], [250, 100, 250])[:, None]
    leader = np.where(outcomes[:, 0] == 2, 1, 0)
    places = np.column_stack([leader, 1 - leader, np.full(600, 2)])
    stakes = fixture_stakes(outcomes, places, ["A", "B", "C"], top=1, releg_from=3)[0]
    assert stakes["n"] == [250, 100, 250]
    assert stakes["teams"]["A"] == {"title": [100, None, 0], "ucl": [100, None, 0]}
    assert stakes["teams"]["B"] == {"title": [0, None, 100], "ucl": [0, None, 100]}
    assert "C" not in stakes["teams"]
    assert fixture_stakes(outcomes, places, ["A", "B", "C"], top=1, releg_from=3, min_swing=101)[0]["teams"] == {}


def test_a_chance_that_does_not_move_is_not_a_stake():
    outcomes = np.repeat([0, 1, 2], 300)[:, None]
    places = np.tile([0, 1], (900, 1))
    assert fixture_stakes(outcomes, places, ["A", "B"], top=1, releg_from=2)[0]["teams"] == {}


def test_next_round_is_the_kickoffs_within_a_week_else_the_earliest_matchday():
    cutoff = pd.Timestamp("2026-10-13 05:30", tz="UTC")
    day = lambda d: cutoff + pd.Timedelta(days=d)
    frame = pd.DataFrame({"utcDate": [day(10), day(2), day(3), day(9), day(30)], "matchday": [8, 7, 7, 8, 9]})
    assert upcoming_fixtures(frame, cutoff) == [1, 2]
    assert upcoming_fixtures(frame.iloc[[0, 3, 4]].reset_index(drop=True), cutoff) == [0, 1]
    assert upcoming_fixtures(frame.drop(columns="matchday").iloc[[4, 3, 0]].reset_index(drop=True), cutoff, fallback=2) == [1, 2]
