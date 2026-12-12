from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

import numpy as np
import pandas as pd


def _elo_probs(r_home, r_away, home_advantage, draw_base, draw_scale):
    diff = (float(r_home) + home_advantage) - float(r_away)
    p_home_2way = 1.0 / (1.0 + 10.0 ** (-diff / 400.0))
    p_draw = float(np.clip(draw_base * np.exp(-abs(diff) / max(draw_scale, 1e-6)), 0.05, 0.35))
    return float((1.0 - p_draw) * p_home_2way), p_draw, float((1.0 - p_draw) * (1.0 - p_home_2way))


def _calibrate_draw_base(decay, draw_target, iters=50):
    decay = np.asarray(decay, dtype=float)
    lower, upper = 0.0, 1.0
    while np.clip(upper * decay, 0.05, 0.35).mean() < draw_target and upper < 1e6:
        upper *= 2
    for _ in range(iters):
        mid = (lower + upper) / 2
        if np.clip(mid * decay, 0.05, 0.35).mean() < draw_target:
            lower = mid
        else:
            upper = mid
    return (lower + upper) / 2


@dataclass(frozen=True)
class EloModel:
    ratings: Dict[str, float]
    k_factor: float = 30.0
    home_advantage: float = 55.0
    draw_base: float = 0.26
    draw_scale: float = 300.0

    def predict_probs(self, home, away, *, neutral=False):
        return _elo_probs(self.ratings.get(home, 1500.0), self.ratings.get(away, 1500.0),
                          0.0 if neutral else self.home_advantage, self.draw_base, self.draw_scale)


def fit_elo(matches, *, teams=None, reference_date=None, team_leagues=None, season_regression=0.75,
            k_factor=30.0, home_advantage=55.0, draw_base=None, draw_scale=300.0,
            initial_rating=1500.0, strict_before=False, draw_iters=50):
    finished = matches.dropna(subset=["homeGoals", "awayGoals"]).copy()
    finished["utcDate"] = pd.to_datetime(finished["utcDate"], utc=True)
    if reference_date is not None:
        reference_date = pd.to_datetime(reference_date, utc=True)
        finished = finished[finished["utcDate"] < reference_date if strict_before else finished["utcDate"] <= reference_date]
    finished = finished.sort_values("utcDate", kind="stable")
    if finished.empty:
        raise ValueError("No finished matches available before reference_date.")

    calibrate_draws = draw_base is None
    draw_target = float(np.clip((finished["homeGoals"] == finished["awayGoals"]).mean(), 0.05, 0.35))
    loop_draw_base = (0.26 if team_leagues is not None else draw_target / max(np.exp(-abs(home_advantage) / draw_scale), 1e-12)) if calibrate_draws else float(draw_base)

    draw_decay = []
    if team_leagues is None:
        observed = pd.unique(finished[["homeTeam", "awayTeam"]].values.ravel("K"))
        ratings = {team: float(initial_rating) for team in [*observed, *(teams or ())]}
        prev_season = None
        for row in finished.itertuples(index=False):
            season = row.utcDate.year - (row.utcDate.month < 7)
            if prev_season is not None and season > prev_season:
                retained = season_regression ** (season - prev_season)
                ratings = {t: float(initial_rating + retained * (r - initial_rating)) for t, r in ratings.items()}
            prev_season = season
            diff = ratings[row.homeTeam] + home_advantage - ratings[row.awayTeam]
            draw_decay.append(np.exp(-abs(diff) / draw_scale))
            p_home, p_draw, _ = _elo_probs(ratings[row.homeTeam], ratings[row.awayTeam], home_advantage, loop_draw_base, draw_scale)
            act = 1.0 if row.homeGoals > row.awayGoals else 0.5 if row.homeGoals == row.awayGoals else 0.0
            delta = k_factor * (act - p_home - 0.5 * p_draw)
            ratings[row.homeTeam] = float(ratings[row.homeTeam] + delta)
            ratings[row.awayTeam] = float(ratings[row.awayTeam] - delta)
        if reference_date is not None and prev_season is not None:
            season = reference_date.year - (reference_date.month < 7)
            if season > prev_season:
                retained = season_regression ** (season - prev_season)
                ratings = {t: float(initial_rating + retained * (r - initial_rating)) for t, r in ratings.items()}
    else:
        ratings, prev_season, groups = {}, {}, {}
        for team in teams:
            groups.setdefault(team_leagues[team], []).append(team)

        def center(league):
            vals = [ratings[t] for t in groups[league] if t in ratings]
            return float(np.mean(vals)) if vals else float(initial_rating)

        def regress(league, date):
            season = date.year if league == "NOR" else date.year - (date.month < 7)
            prev = prev_season.get(league, season)
            if season > prev:
                lc = center(league)
                retained = season_regression ** (season - prev)
                for t in groups[league]:
                    if t in ratings:
                        ratings[t] = lc + retained * (ratings[t] - lc)
            prev_season[league] = season

        has_neutral = "neutral" in finished.columns
        for row in finished.itertuples(index=False):
            for team in (row.homeTeam, row.awayTeam):
                league = team_leagues[team]
                regress(league, row.utcDate)
                if team not in ratings:
                    ratings[team] = center(league)
            ha = 0.0 if (has_neutral and row.neutral) else home_advantage
            p_home, p_draw, _ = _elo_probs(ratings[row.homeTeam], ratings[row.awayTeam], ha, loop_draw_base, draw_scale)
            act = 1.0 if row.homeGoals > row.awayGoals else 0.5 if row.homeGoals == row.awayGoals else 0.0
            delta = k_factor * (act - p_home - 0.5 * p_draw)
            draw_decay.append(np.exp(-abs(ratings[row.homeTeam] + ha - ratings[row.awayTeam]) / draw_scale))
            ratings[row.homeTeam] += delta
            ratings[row.awayTeam] -= delta
        for league in groups:
            regress(league, reference_date)
        for team in teams:
            if team not in ratings:
                ratings[team] = center(team_leagues[team])

    final_draw_base = _calibrate_draw_base(draw_decay, draw_target, iters=draw_iters) if calibrate_draws else float(draw_base)
    return EloModel(ratings, k_factor, home_advantage, float(final_draw_base), draw_scale)
