from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class FixtureSimulationSpec:
    home: str
    away: str
    p_home_win: float
    p_draw: float
    p_away_win: float
    scorelines: np.ndarray
    score_probs_by_outcome: tuple[np.ndarray, np.ndarray, np.ndarray]


def _standings_arrays(standings):
    return (standings["team"].tolist(), *(standings[column].to_numpy(dtype=np.int64)
                                          for column in ("points", "goals_for", "goals_against")))


def _played_stats(teams, matches):
    size = len(teams)
    points = np.zeros((size, size), dtype=np.int64)
    goals = np.zeros_like(points)
    away_goals = np.zeros_like(points)
    wins = np.zeros(size, dtype=np.int64)
    away_wins = np.zeros_like(wins)
    if matches is None or matches.empty:
        return points, goals, away_goals, wins, away_wins
    indices = {team: i for i, team in enumerate(teams)}
    scores = matches[["homeGoals", "awayGoals"]].to_numpy(dtype=np.int64)
    for (home, away), (hg, ag) in zip(matches[["homeTeam", "awayTeam"]].itertuples(index=False, name=None), scores):
        h, a = indices[home], indices[away]
        goals[h, a] += hg
        goals[a, h] += ag
        away_goals[a, h] += ag
        points[h, a] += 3 if hg > ag else int(hg == ag)
        points[a, h] += 3 if ag > hg else int(hg == ag)
        wins[h] += int(hg > ag)
        wins[a] += int(ag > hg)
        away_wins[a] += int(ag > hg)
    return points, goals, away_goals, wins, away_wins


def _groups(indices, values):
    groups = {}
    for i in indices:
        groups.setdefault(values[i], []).append(i)
    return [groups[value] for value in sorted(groups, reverse=True)]


def _rank_indices(points, gf, ga, hp, hg, ha, wins, away_wins, competition, tie):
    gd = gf - ga

    def fixed(group, criteria):
        return sorted(group, key=lambda i: tuple(value[i] for value in criteria) + (tie[i],), reverse=True)

    def head_values(group):
        return hp[:, group].sum(axis=1), (hg - hg.T)[:, group].sum(axis=1)

    def spanish(group):
        if len(group) < 2:
            return group
        h_points, h_gd = head_values(group)
        criteria = [h_gd, gd, gf] if len(group) == 2 else [h_points, h_gd, gd, gf]
        for values in criteria:
            subgroups = _groups(group, values)
            if len(subgroups) > 1:
                # RFEF reapplies the applicable rules to the remaining tied clubs.
                return [i for subgroup in subgroups for i in spanish(subgroup)]
        return fixed(group, [])

    result = []
    for group in _groups(range(len(points)), points):
        if competition == "PD":
            result.extend(spanish(group))
        elif competition == "SA":
            result.extend(fixed(group, [*head_values(group), gd, gf]))
        else:
            primary = [gd] if competition == "FL1" else [gd, gf]
            remaining = [group]
            for criterion in primary:
                remaining = [subgroup for g in remaining for subgroup in _groups(g, criterion)]
            for tied in remaining:
                h_points, h_gd = head_values(tied)
                if competition == "PL":
                    criteria = [h_points, ha[:, tied].sum(axis=1)]
                elif competition == "BL1":
                    criteria = [h_gd, ha[:, tied].sum(axis=1), ha.sum(axis=1)]
                elif competition == "FL1":
                    criteria = [h_points, h_gd, gf, wins, away_wins]
                else:
                    criteria = []
                result.extend(fixed(tied, criteria))
    return np.asarray(result, dtype=int)


def rank_table(standings, played_matches=None, competition="PD"):
    teams, points, gf, ga = _standings_arrays(standings)
    order = _rank_indices(points, gf, ga, *_played_stats(teams, played_matches), competition, -np.arange(len(teams)))
    return [teams[i] for i in order]


def _fixture_distribution(fixture):
    mixture = np.asarray([fixture.p_home_win, fixture.p_draw, fixture.p_away_win]) @ np.asarray(fixture.score_probs_by_outcome)
    return np.asarray(fixture.scorelines, dtype=np.int64), mixture / mixture.sum()


def simulate_season_scores(
    fixtures, standings, n_sim=3000, seed=None, *, played_matches=None,
    competition="PD", return_details=False, track=None,
):
    """Simulate the rest of the season; returns the position counts (and points with `return_details`).

    With `track` (fixture indices), also returns `{"outcomes", "places"}`: each tracked fixture's simulated
    result per simulation (0 home win, 1 draw, 2 away win) and every team's finishing place (0 = champion).
    Tracking only records; the random draws are the same.
    """
    teams, base_points, base_gf, base_ga = _standings_arrays(standings)
    indices = {team: i for i, team in enumerate(teams)}
    prepared = [(indices[fixture.home], indices[fixture.away], *_fixture_distribution(fixture)) for fixture in fixtures]

    rng = np.random.default_rng(seed)
    shape = (n_sim, len(teams))
    points = np.broadcast_to(base_points, shape).copy()
    gf = np.broadcast_to(base_gf, shape).copy()
    ga = np.broadcast_to(base_ga, shape).copy()
    hp, hg, ha, wins, away_wins = [
        np.broadcast_to(values, (n_sim, *values.shape)).copy()
        for values in _played_stats(teams, played_matches)
    ]

    tracked = {fixture: k for k, fixture in enumerate(track if track is not None else [])}
    outcomes = np.empty((n_sim, len(tracked)), np.int8)
    # Sample every simulation together; retain scorelines for league tie-breaks.
    for f, (home, away, scores, probabilities) in enumerate(prepared):
        sample = scores[rng.choice(len(scores), size=n_sim, p=probabilities)]
        home_goals, away_goals = sample[:, 0], sample[:, 1]
        home_win, away_win = home_goals > away_goals, away_goals > home_goals
        draw = home_goals == away_goals
        if f in tracked:
            outcomes[:, tracked[f]] = np.where(home_win, 0, np.where(draw, 1, 2))
        home_points, away_points = 3 * home_win + draw, 3 * away_win + draw
        points[:, home] += home_points
        points[:, away] += away_points
        gf[:, home] += home_goals
        ga[:, home] += away_goals
        gf[:, away] += away_goals
        ga[:, away] += home_goals
        hp[:, home, away] += home_points
        hp[:, away, home] += away_points
        hg[:, home, away] += home_goals
        hg[:, away, home] += away_goals
        ha[:, away, home] += away_goals
        wins[:, home] += home_win
        wins[:, away] += away_win
        away_wins[:, away] += away_win

    counts = np.zeros((len(teams), len(teams)), dtype=np.int64)
    tie = rng.random(shape)
    positions = np.arange(len(teams))
    places = np.empty(shape, np.int16)
    for i in range(n_sim):
        order = _rank_indices(points[i], gf[i], ga[i], hp[i], hg[i], ha[i], wins[i], away_wins[i], competition, tie[i])
        counts[order, positions] += 1
        places[i, order] = positions
    counts = pd.DataFrame(counts, index=teams, columns=np.arange(1, len(teams) + 1))
    if track is not None:
        return counts, points, {"outcomes": outcomes, "places": places}
    return (counts, points) if return_details else counts
