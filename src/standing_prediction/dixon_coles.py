from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import gammaln

from standing_prediction.defaults import GOAL_SHAPE


@dataclass(frozen=True)
class DixonColesModel:
    teams: Tuple[str, ...]
    team_index: Dict[str, int]
    intercept: float
    home_advantage: float
    attack: np.ndarray
    defense: np.ndarray
    rho: float
    xi: float
    fitted_at: datetime
    shrink: float = GOAL_SHAPE["shrink"]
    trials: Optional[int] = GOAL_SHAPE["trials"]
    rate_bounds: Optional[Tuple[float, float]] = None

    @property
    def shape(self):
        return {"shrink": self.shrink, "trials": self.trials}

    def expected_goals(self, home, away, *, shrink=None, bounded=True):
        shrink = self.shrink if shrink is None else shrink
        hi, ai = self.team_index.get(home), self.team_index.get(away)
        ha, hd = (float(self.attack[hi]), float(self.defense[hi])) if hi is not None else (0.0, 0.0)
        aa, ad = (float(self.attack[ai]), float(self.defense[ai])) if ai is not None else (0.0, 0.0)
        pull = (1 - shrink) * openness(ha, hd, aa, ad)
        lam = float(np.exp(np.clip(self.intercept + self.home_advantage + ha + ad - pull, -15.0, 15.0)))
        mu = float(np.exp(np.clip(self.intercept + aa + hd - pull, -15.0, 15.0)))
        if bounded and self.rate_bounds is not None:
            return tuple(float(np.clip(r, *self.rate_bounds)) for r in (lam, mu))
        return lam, mu

    def score_matrix(self, home, away, *, max_goals=10):
        lam, mu = self.expected_goals(home, away)
        return score_matrix_from_rates(lam, mu, self.rho, max_goals=max_goals, trials=self.trials)

    def match_outcome_probs(self, home, away, *, max_goals=10):
        return outcome_probs_from_matrix(self.score_matrix(home, away, max_goals=max_goals)[1])


def openness(home_attack, home_defense, away_attack, away_defense):
    return (home_attack + home_defense + away_attack + away_defense) / 2


def outcome_probs_from_matrix(matrix):
    p_draw, p_home, p_away = float(np.trace(matrix)), float(np.tril(matrix, -1).sum()), float(np.triu(matrix, 1).sum())
    total = p_home + p_draw + p_away
    return (1 / 3, 1 / 3, 1 / 3) if total <= 0 else (p_home / total, p_draw / total, p_away / total)


def tau_nll_and_grad(mu_home, mu_away, home_goals, away_goals, weights, rho, low_masks, log_factorials, tau_eps=1e-12):
    m00, m01, m10, m11 = low_masks
    log_poisson = home_goals * np.log(mu_home) - mu_home + away_goals * np.log(mu_away) - mu_away - log_factorials
    tau = np.ones_like(mu_home)
    tau[m00] = 1.0 - mu_home[m00] * mu_away[m00] * rho
    tau[m01] = 1.0 + mu_home[m01] * rho
    tau[m10] = 1.0 + mu_away[m10] * rho
    tau[m11] = 1.0 - rho
    active = tau > tau_eps
    safe_tau = np.maximum(tau, tau_eps)
    nll = -float(np.dot(weights, log_poisson + np.log(safe_tau)))
    tau_home, tau_away, tau_rho = np.zeros((3, len(weights)))
    tau_home[m00] = tau_away[m00] = -mu_home[m00] * mu_away[m00] * rho
    tau_home[m01] = mu_home[m01] * rho
    tau_away[m10] = mu_away[m10] * rho
    tau_rho[m00] = -mu_home[m00] * mu_away[m00]
    tau_rho[m01] = mu_home[m01]
    tau_rho[m10] = mu_away[m10]
    tau_rho[m11] = -1.0
    correction = weights * active / safe_tau
    r_home = weights * (mu_home - home_goals) - correction * tau_home
    r_away = weights * (mu_away - away_goals) - correction * tau_away
    return nll, r_home, r_away, float(-np.dot(correction, tau_rho))


def fit_dixon_coles(matches, *, teams=None, reference_date=None, xi=0.003, lambda_reg=0.1, rho_bounds=(-0.2, 0.2), max_iter=2000):
    finished = matches.dropna(subset=["homeGoals", "awayGoals"]).copy()
    if finished.empty:
        raise ValueError("No finished matches available to fit the model.")
    finished["utcDate"] = pd.to_datetime(finished["utcDate"], utc=True)
    latest_date = pd.to_datetime(reference_date, utc=True) if reference_date is not None else finished["utcDate"].max()
    finished = finished[finished["utcDate"] <= latest_date].sort_values("utcDate")
    if finished.empty:
        raise ValueError("No finished matches available before reference_date.")

    observed_teams = tuple(sorted(pd.unique(finished[["homeTeam", "awayTeam"]].values.ravel("K"))))
    observed_index = {team: i for i, team in enumerate(observed_teams)}
    model_teams = tuple(dict.fromkeys([*(teams or ()), *observed_teams]))
    team_index = {team: i for i, team in enumerate(model_teams)}
    n_teams = len(observed_teams)
    if n_teams < 2:
        raise ValueError("Need at least two teams to fit the model.")

    home_idx = finished["homeTeam"].map(observed_index).to_numpy(dtype=int)
    away_idx = finished["awayTeam"].map(observed_index).to_numpy(dtype=int)
    home_goals = finished["homeGoals"].to_numpy(dtype=int)
    away_goals = finished["awayGoals"].to_numpy(dtype=int)
    weights = np.exp(-xi * (latest_date - finished["utcDate"]).dt.total_seconds().to_numpy() / 86400.0)
    log_factorials = gammaln(home_goals + 1) + gammaln(away_goals + 1)
    low_masks = tuple((home_goals == h) & (away_goals == a) for h, a in ((0, 0), (0, 1), (1, 0), (1, 1)))

    x0 = np.zeros(2 + 2 * (n_teams - 1) + 1, dtype=float)
    x0[0] = float(np.log(max(away_goals.mean(), 1e-3)))
    x0[1] = float(np.log(max(home_goals.mean(), 1e-3)) - x0[0])
    bounds = [(None, None)] * (len(x0) - 1) + [rho_bounds]

    def unpack(params):
        af, df = params[2 : 2 + n_teams - 1], params[2 + n_teams - 1 : -1]
        return float(params[0]), float(params[1]), np.append(af, -af.sum()), np.append(df, -df.sum()), float(params[-1])

    def neg_log_likelihood(params):
        intercept, home_adv, attack, defense, rho = unpack(params)
        log_lambda = intercept + home_adv + attack[home_idx] + defense[away_idx]
        log_mu = intercept + attack[away_idx] + defense[home_idx]
        lam, mu = np.exp(np.clip(log_lambda, -15.0, 15.0)), np.exp(np.clip(log_mu, -15.0, 15.0))
        nll, r_home, r_away, grad_rho = tau_nll_and_grad(lam, mu, home_goals, away_goals, weights, rho, low_masks, log_factorials, 1e-12)
        reg = lambda_reg * (home_adv**2 + np.square(attack).sum() + np.square(defense).sum())
        r_home = r_home * (abs(log_lambda) < 15)
        r_away = r_away * (abs(log_mu) < 15)
        grad_attack = np.bincount(home_idx, r_home, n_teams) + np.bincount(away_idx, r_away, n_teams) + 2 * lambda_reg * attack
        grad_defense = np.bincount(away_idx, r_home, n_teams) + np.bincount(home_idx, r_away, n_teams) + 2 * lambda_reg * defense
        gradient = np.concatenate([
            [r_home.sum() + r_away.sum(), r_home.sum() + 2 * lambda_reg * home_adv],
            grad_attack[:-1] - grad_attack[-1], grad_defense[:-1] - grad_defense[-1], [grad_rho],
        ])
        return float(nll + reg), gradient

    result = minimize(neg_log_likelihood, x0=x0, jac=True, method="L-BFGS-B", bounds=bounds, options={"maxiter": max_iter})
    if not result.success:
        raise RuntimeError(f"Dixon–Coles fit failed: {result.message}")
    intercept, home_adv, attack, defense, rho = unpack(result.x)
    model_attack, model_defense = np.zeros(len(model_teams)), np.zeros(len(model_teams))
    pos = [team_index[team] for team in observed_teams]
    model_attack[pos], model_defense[pos] = attack, defense
    return DixonColesModel(model_teams, team_index, intercept, home_adv, model_attack, model_defense, rho, xi, datetime.now(timezone.utc))


def score_matrix_from_rates(lambda_, mu_, rho, *, max_goals=10, trials=GOAL_SHAPE["trials"]):
    goals = np.arange(max_goals + 1, dtype=int)
    home_p, away_p = _goal_probs(goals, lambda_, trials), _goal_probs(goals, mu_, trials)
    a, b = home_p[..., 1] / home_p[..., 0], away_p[..., 1] / away_p[..., 0]
    base = home_p[..., :, None] * away_p[..., None, :]
    matrix = base.copy()
    matrix[..., 0, 0] *= np.maximum(0.0, 1.0 - a * b * rho)
    matrix[..., 0, 1] *= np.maximum(0.0, 1.0 + a * rho)
    matrix[..., 1, 0] *= np.maximum(0.0, 1.0 + b * rho)
    matrix[..., 1, 1] *= np.maximum(0.0, 1.0 - rho)
    total = matrix.sum(axis=(-2, -1), keepdims=True)
    matrix = np.where(total > 0, matrix, base)
    return goals, matrix / matrix.sum(axis=(-2, -1), keepdims=True)


def _goal_probs(goals, mean, trials=None):
    mean = np.maximum(np.asarray(mean, dtype=float), 1e-9)[..., None]
    if trials is None:
        log_p = goals * np.log(mean) - mean - gammaln(goals + 1)
    else:
        q = np.minimum(mean / trials, 1 - 1e-12)
        log_p = (gammaln(trials + 1) - gammaln(goals + 1) - gammaln(trials - goals + 1)
                 + goals * np.log(q) + (trials - goals) * np.log1p(-q))
    p = np.exp(log_p - log_p.max(axis=-1, keepdims=True))
    return p / p.sum(axis=-1, keepdims=True)


def blend_probabilities(p_main, *, p_odds=None, p_elo=None, weights=None, eps=1e-12):
    w = {"main": 1.0, "odds": 0.0, "elo": 0.0, **(weights or {})}
    items = [(float(w.get(k, 0.0)), p) for k, p in (("main", p_main), ("odds", p_odds), ("elo", p_elo))
             if p is not None and float(w.get(k, 0.0)) > 0]
    if not items:
        return 1 / 3, 1 / 3, 1 / 3
    ww = np.array([wt for wt, _ in items], dtype=float)
    ww /= ww.sum()
    log_p = np.tensordot(ww, np.stack([np.log(np.clip(np.asarray(p, dtype=float), eps, 1.0)) for _, p in items]), axes=1)
    p = np.exp(log_p)
    p /= p.sum()
    return float(p[0]), float(p[1]), float(p[2])


def points_share(attack, defense, opponent_attack, opponent_defense, *, intercept, rho, home_advantage=0.0,
                 max_goals=10, shape=GOAL_SHAPE):
    host, visit = max(home_advantage, 0.0), max(-home_advantage, 0.0)
    pull = (1 - shape["shrink"]) * openness(attack, defense, opponent_attack, opponent_defense)
    lam = np.exp(np.clip(intercept + host + attack + opponent_defense - pull, -15.0, 15.0))
    mu = np.exp(np.clip(intercept + visit + opponent_attack + defense - pull, -15.0, 15.0))
    _, matrix = score_matrix_from_rates(lam, mu, rho, max_goals=max_goals, trials=shape["trials"])
    home, away = np.indices(matrix.shape[-2:])
    share = 100 * (3 * matrix[..., home > away].sum(axis=-1) + matrix[..., home == away].sum(axis=-1)) / 3
    return float(share) if np.ndim(share) == 0 else share


def club_ratings(dc, teams, reference=None):
    index = [dc.team_index[team] for team in teams]
    a, d = dc.attack[index], dc.defense[index]
    pool = index if reference is None else [dc.team_index[team] for team in reference]
    ma, md = float(dc.attack[pool].mean()), float(dc.defense[pool].mean())
    share = lambda att, dfn, venue=0.0: points_share(att, dfn, ma, md, intercept=dc.intercept, rho=dc.rho,
                                                     home_advantage=venue, shape=dc.shape)
    pull = (1 - dc.shrink) * openness(a, d, ma, md)
    return pd.DataFrame({
        "team": list(teams),
        "rating": share(a, d),
        "attack_rating": share(a, md - (a - ma)),
        "defense_rating": share(ma + (md - d), d),
        "home_rating": share(a, d, dc.home_advantage),
        "away_rating": share(a, d, -dc.home_advantage),
        "goals_for": np.exp(dc.intercept + a + md - pull),
        "goals_against": np.exp(dc.intercept + ma + d - pull),
        "attack": a, "defense": d,
    }).sort_values("rating", ascending=False, kind="stable").reset_index(drop=True)
