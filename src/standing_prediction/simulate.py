from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
import pandas as pd

from standing_prediction.site_history import chance

RESULT_DELAY = pd.Timedelta(hours=3)
MIN_SIMS = 200
MIN_SWING = 2.0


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
    return (standings["team"].tolist(), *(standings[c].to_numpy(dtype=np.int64) for c in ("points", "goals_for", "goals_against")))


def _played_stats(teams, matches):
    size = len(teams)
    points, goals, away_goals = np.zeros((size, size), np.int64), np.zeros((size, size), np.int64), np.zeros((size, size), np.int64)
    wins, away_wins = np.zeros(size, np.int64), np.zeros(size, np.int64)
    if matches is None or matches.empty:
        return points, goals, away_goals, wins, away_wins
    idx = {t: i for i, t in enumerate(teams)}
    for (home, away), (hg, ag) in zip(matches[["homeTeam", "awayTeam"]].itertuples(index=False, name=None),
                                      matches[["homeGoals", "awayGoals"]].to_numpy(dtype=np.int64)):
        h, a = idx[home], idx[away]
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
    return [groups[v] for v in sorted(groups, reverse=True)]


def _rank_indices(points, gf, ga, hp, hg, ha, wins, away_wins, competition, tie):
    gd = gf - ga

    def fixed(group, criteria):
        return sorted(group, key=lambda i: tuple(v[i] for v in criteria) + (tie[i],), reverse=True)

    def head_values(group):
        return hp[:, group].sum(axis=1), (hg - hg.T)[:, group].sum(axis=1)

    def spanish(group):
        if len(group) < 2:
            return group
        h_points, h_gd = head_values(group)
        for values in ([h_gd, gd, gf] if len(group) == 2 else [h_points, h_gd, gd, gf]):
            subgroups = _groups(group, values)
            if len(subgroups) > 1:
                return [i for sg in subgroups for i in spanish(sg)]
        return fixed(group, [])

    result = []
    for group in _groups(range(len(points)), points):
        if competition == "PD":
            result.extend(spanish(group))
        elif competition == "SA":
            result.extend(fixed(group, [*head_values(group), gd, gf]))
        else:
            remaining = [group]
            for crit in ([gd] if competition == "FL1" else [gd, gf]):
                remaining = [sg for g in remaining for sg in _groups(g, crit)]
            for tied in remaining:
                h_points, h_gd = head_values(tied)
                criteria = ([h_points, ha[:, tied].sum(axis=1)] if competition == "PL" else
                            [h_gd, ha[:, tied].sum(axis=1), ha.sum(axis=1)] if competition == "BL1" else
                            [h_points, h_gd, gf, wins, away_wins] if competition == "FL1" else [])
                result.extend(fixed(tied, criteria))
    return np.asarray(result, dtype=int)


def rank_table(standings, played_matches=None, competition="PD"):
    teams, points, gf, ga = _standings_arrays(standings)
    order = _rank_indices(points, gf, ga, *_played_stats(teams, played_matches), competition, -np.arange(len(teams)))
    return [teams[i] for i in order]


def _fixture_distribution(fixture):
    mixture = np.asarray([fixture.p_home_win, fixture.p_draw, fixture.p_away_win]) @ np.asarray(fixture.score_probs_by_outcome)
    return np.asarray(fixture.scorelines, dtype=np.int64), mixture / mixture.sum()


def simulate_season_scores(fixtures, standings, n_sim=3000, seed=None, *, played_matches=None,
                           competition="PD", return_details=False, track=None):
    teams, base_points, base_gf, base_ga = _standings_arrays(standings)
    idx = {t: i for i, t in enumerate(teams)}
    prepared = [(idx[f.home], idx[f.away], *_fixture_distribution(f)) for f in fixtures]
    rng = np.random.default_rng(seed)
    shape = (n_sim, len(teams))
    points, gf, ga = (np.broadcast_to(arr, shape).copy() for arr in (base_points, base_gf, base_ga))
    hp, hg, ha, wins, away_wins = [np.broadcast_to(v, (n_sim, *v.shape)).copy() for v in _played_stats(teams, played_matches)]

    tracked = {f: k for k, f in enumerate(track if track is not None else [])}
    outcomes = np.empty((n_sim, len(tracked)), np.int8)
    for f, (home, away, scores, probs) in enumerate(prepared):
        sample = scores[rng.choice(len(scores), size=n_sim, p=probs)]
        h_g, a_g = sample[:, 0], sample[:, 1]
        hw, aw, dr = h_g > a_g, a_g > h_g, h_g == a_g
        if f in tracked:
            outcomes[:, tracked[f]] = np.where(hw, 0, np.where(dr, 1, 2))
        h_pts, a_pts = 3 * hw + dr, 3 * aw + dr
        points[:, home] += h_pts
        points[:, away] += a_pts
        gf[:, home] += h_g
        ga[:, home] += a_g
        gf[:, away] += a_g
        ga[:, away] += h_g
        hp[:, home, away] += h_pts
        hp[:, away, home] += a_pts
        hg[:, home, away] += h_g
        hg[:, away, home] += a_g
        ha[:, away, home] += a_g
        wins[:, home] += hw
        wins[:, away] += aw
        away_wins[:, away] += aw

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


def upcoming_fixtures(remaining, cutoff, days=7, fallback=10):
    kickoff = pd.to_datetime(remaining["utcDate"], utc=True)
    soon = ((kickoff > cutoff - RESULT_DELAY) & (kickoff <= cutoff + pd.Timedelta(days=days))).to_numpy()
    if soon.any():
        return np.flatnonzero(soon).tolist()
    future = (kickoff > cutoff).to_numpy()
    pool = future if future.any() else np.ones(len(remaining), bool)
    matchday = pd.to_numeric(remaining["matchday"], errors="coerce") if "matchday" in remaining else None
    if matchday is not None and matchday[pool].notna().any():
        return np.flatnonzero(pool & (matchday == matchday[pool].min()).to_numpy()).tolist()
    return np.flatnonzero(pool)[np.argsort(kickoff.to_numpy()[pool], kind="stable")[:fallback]].tolist()


def fixture_stakes(outcomes, places, teams, *, top, releg_from, min_swing=MIN_SWING):
    events = {"title": places == 0, "ucl": places < top, "releg": places >= releg_from - 1}
    return event_stakes(outcomes, events, teams, min_swing=min_swing)


def event_stakes(outcomes, events, teams, *, min_swing=MIN_SWING):
    stakes = []
    for f in range(outcomes.shape[1]):
        masks = [outcomes[:, f] == o for o in range(3)]
        counts = [int(m.sum()) for m in masks]
        chances = {metric: [ev[m].mean(axis=0) * 100 if n >= MIN_SIMS else None for m, n in zip(masks, counts)]
                   for metric, ev in events.items()}
        out = {}
        for t, team in enumerate(teams):
            kept = {}
            for metric, values in chances.items():
                known = [o for o, v in enumerate(values) if v is not None]
                if len(known) < 2:
                    continue
                a, b = max(known, key=lambda o: values[o][t]), min(known, key=lambda o: values[o][t])
                p = events[metric][:, t].mean()
                se = 100 * np.sqrt(p * (1 - p) * (1 / counts[a] + 1 / counts[b]))
                if values[a][t] - values[b][t] >= max(min_swing, 3 * se):
                    kept[metric] = [None if v is None else chance(v[t]) for v in values]
            if kept:
                out[team] = kept
        stakes.append({"n": counts, "teams": out})
    return stakes


def stakes_payload(fixtures, stakes, metadata):
    rows = [{"id": int(r.id), "home": r.homeTeam, "away": r.awayTeam, "utcDate": pd.Timestamp(r.utcDate).isoformat(), **stake}
            for r, stake in zip(fixtures.itertuples(), stakes) if stake["teams"]]
    return {**metadata, "fixtures": rows}


def write_stakes(path, fixtures, stakes, metadata):
    Path(path).write_text(json.dumps(stakes_payload(fixtures, stakes, metadata), ensure_ascii=False, allow_nan=False) + "\n")
