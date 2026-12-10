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
    # The grid's goal shape (docs/goal-shape.md): `shrink` pulls the match's openness (both clubs' attack plus
    # defence) toward an average pairing, and goals are binomial with `trials` trials (None: Poisson).
    shrink: float = GOAL_SHAPE["shrink"]
    trials: Optional[int] = GOAL_SHAPE["trials"]

    @property
    def shape(self):
        return {"shrink": self.shrink, "trials": self.trials}

    def expected_goals(self, home, away, *, shrink=None):
        shrink = self.shrink if shrink is None else shrink
        home_idx = self.team_index.get(home)
        away_idx = self.team_index.get(away)
        home_attack = float(self.attack[home_idx]) if home_idx is not None else 0.0
        home_defense = float(self.defense[home_idx]) if home_idx is not None else 0.0
        away_attack = float(self.attack[away_idx]) if away_idx is not None else 0.0
        away_defense = float(self.defense[away_idx]) if away_idx is not None else 0.0

        pull = (1 - shrink) * openness(home_attack, home_defense, away_attack, away_defense)
        log_lambda = self.intercept + self.home_advantage + home_attack + away_defense - pull
        log_mu = self.intercept + away_attack + home_defense - pull

        lambda_ = float(np.exp(np.clip(log_lambda, -15.0, 15.0)))
        mu_ = float(np.exp(np.clip(log_mu, -15.0, 15.0)))

        return lambda_, mu_

    def score_matrix(self, home, away, *, max_goals=10):
        lambda_, mu_ = self.expected_goals(home, away)
        return score_matrix_from_rates(lambda_, mu_, self.rho, max_goals=max_goals, trials=self.trials)

    def match_outcome_probs(self, home, away, *, max_goals=10):
        _, matrix = self.score_matrix(home, away, max_goals=max_goals)
        return outcome_probs_from_matrix(matrix)


def outcome_probs_from_matrix(matrix):
    p_draw = float(np.trace(matrix))
    p_home = float(np.tril(matrix, -1).sum())
    p_away = float(np.triu(matrix, 1).sum())

    total = p_home + p_draw + p_away
    if total <= 0:
        return 1 / 3, 1 / 3, 1 / 3
    return p_home / total, p_draw / total, p_away / total


def fit_dixon_coles(
    matches,
    *,
    teams=None,
    reference_date=None,
    xi=0.003,
    lambda_reg=0.1,
    rho_bounds=(-0.2, 0.2),
    max_iter=2000,
):
    finished = matches.dropna(subset=["homeGoals", "awayGoals"]).copy()
    if finished.empty:
        raise ValueError("No finished matches available to fit the model.")

    finished["utcDate"] = pd.to_datetime(finished["utcDate"], utc=True)
    latest_date = (
        pd.to_datetime(reference_date, utc=True)
        if reference_date is not None
        else finished["utcDate"].max()
    )
    finished = finished[finished["utcDate"] <= latest_date].sort_values("utcDate")
    if finished.empty:
        raise ValueError("No finished matches available before reference_date.")

    observed_teams = tuple(
        sorted(pd.unique(finished[["homeTeam", "awayTeam"]].values.ravel("K")))
    )
    observed_index = {team: i for i, team in enumerate(observed_teams)}
    model_teams = tuple(dict.fromkeys([*(teams if teams is not None else ()), *observed_teams]))
    team_index = {team: i for i, team in enumerate(model_teams)}
    n_teams = len(observed_teams)
    if n_teams < 2:
        raise ValueError("Need at least two teams to fit the model.")

    home_idx = finished["homeTeam"].map(observed_index).to_numpy(dtype=int)
    away_idx = finished["awayTeam"].map(observed_index).to_numpy(dtype=int)
    home_goals = finished["homeGoals"].to_numpy(dtype=int)
    away_goals = finished["awayGoals"].to_numpy(dtype=int)

    days_ago = (latest_date - finished["utcDate"]).dt.total_seconds().to_numpy() / 86400.0
    weights = np.exp(-xi * days_ago)
    log_factorials = gammaln(home_goals + 1) + gammaln(away_goals + 1)
    mask_00 = (home_goals == 0) & (away_goals == 0)
    mask_01 = (home_goals == 0) & (away_goals == 1)
    mask_10 = (home_goals == 1) & (away_goals == 0)
    mask_11 = (home_goals == 1) & (away_goals == 1)

    # Reasonable initial values
    intercept0 = float(np.log(max(away_goals.mean(), 1e-3)))
    home_adv0 = float(np.log(max(home_goals.mean(), 1e-3)) - intercept0)

    # The last team strength enforces a zero sum; all teams share the same penalty.
    # Parameter vector:
    # [intercept, home_adv, attack (n-1), defense (n-1), rho]
    x0 = np.zeros(2 + 2 * (n_teams - 1) + 1, dtype=float)
    x0[0] = intercept0
    x0[1] = home_adv0

    bounds = [(None, None), (None, None)]
    bounds += [(None, None)] * (n_teams - 1)  # attack
    bounds += [(None, None)] * (n_teams - 1)  # defense
    bounds += [rho_bounds]

    def unpack(params):
        intercept = float(params[0])
        home_adv = float(params[1])
        attack_free = params[2 : 2 + (n_teams - 1)]
        defense_free = params[2 + (n_teams - 1) : 2 + 2 * (n_teams - 1)]
        rho = float(params[-1])

        attack = np.append(attack_free, -attack_free.sum())
        defense = np.append(defense_free, -defense_free.sum())

        return intercept, home_adv, attack, defense, rho

    def neg_log_likelihood(params):
        intercept, home_adv, attack, defense, rho = unpack(params)

        log_lambda = (
            intercept + home_adv + attack[home_idx] + defense[away_idx]
        )  # type: ignore[index]
        log_mu = intercept + attack[away_idx] + defense[home_idx]  # type: ignore[index]

        lambda_ = np.exp(np.clip(log_lambda, -15.0, 15.0))
        mu_ = np.exp(np.clip(log_mu, -15.0, 15.0))

        log_poisson = home_goals * np.log(lambda_) - lambda_ + away_goals * np.log(mu_) - mu_ - log_factorials

        # Tau correction (only for low scores)
        tau = np.ones_like(lambda_)
        tau[mask_00] = 1.0 - (lambda_[mask_00] * mu_[mask_00] * rho)
        tau[mask_01] = 1.0 + (lambda_[mask_01] * rho)
        tau[mask_10] = 1.0 + (mu_[mask_10] * rho)
        tau[mask_11] = 1.0 - rho

        # Guard against log(<=0) from extreme parameters.
        active = tau > 1e-12
        tau = np.clip(tau, 1e-12, None)
        log_tau = np.log(tau)

        ll = (weights * (log_tau + log_poisson)).sum()

        reg = lambda_reg * (home_adv**2 + np.square(attack).sum() + np.square(defense).sum())
        tau_home, tau_away, tau_rho = np.zeros((3, len(weights)))
        tau_home[mask_00] = tau_away[mask_00] = -lambda_[mask_00] * mu_[mask_00] * rho
        tau_home[mask_01] = lambda_[mask_01] * rho
        tau_away[mask_10] = mu_[mask_10] * rho
        tau_rho[mask_00] = -lambda_[mask_00] * mu_[mask_00]
        tau_rho[mask_01] = lambda_[mask_01]
        tau_rho[mask_10] = mu_[mask_10]
        tau_rho[mask_11] = -1
        correction = weights * active / tau
        r_home = (weights * (lambda_ - home_goals) - correction * tau_home) * (abs(log_lambda) < 15)
        r_away = (weights * (mu_ - away_goals) - correction * tau_away) * (abs(log_mu) < 15)
        grad_attack = np.bincount(home_idx, r_home, n_teams) + np.bincount(away_idx, r_away, n_teams) + 2 * lambda_reg * attack
        grad_defense = np.bincount(away_idx, r_home, n_teams) + np.bincount(home_idx, r_away, n_teams) + 2 * lambda_reg * defense
        gradient = np.concatenate([
            [r_home.sum() + r_away.sum(), r_home.sum() + 2 * lambda_reg * home_adv],
            grad_attack[:-1] - grad_attack[-1], grad_defense[:-1] - grad_defense[-1],
            [-(correction * tau_rho).sum()],
        ])
        return float(-(ll - reg)), gradient

    result = minimize(
        neg_log_likelihood,
        x0=x0,
        jac=True,
        method="L-BFGS-B",
        bounds=bounds,
        options={"maxiter": max_iter},
    )
    if not result.success:
        raise RuntimeError(f"Dixon–Coles fit failed: {result.message}")

    intercept, home_adv, attack, defense, rho = unpack(result.x)
    model_attack = np.zeros(len(model_teams), dtype=float)
    model_defense = np.zeros(len(model_teams), dtype=float)
    observed_positions = [team_index[team] for team in observed_teams]
    model_attack[observed_positions] = attack
    model_defense[observed_positions] = defense
    return DixonColesModel(
        teams=model_teams,
        team_index=team_index,
        intercept=intercept,
        home_advantage=home_adv,
        attack=model_attack,
        defense=model_defense,
        rho=rho,
        xi=xi,
        fitted_at=datetime.now(timezone.utc),
    )


# Half the summed attack and defence of both clubs: the match's log goal level relative to an average pairing.
def openness(home_attack, home_defense, away_attack, away_defense):
    return (home_attack + home_defense + away_attack + away_defense) / 2


def score_matrix_from_rates(lambda_, mu_, rho, *, max_goals=10, trials=GOAL_SHAPE["trials"]):
    """Home-by-away goal probabilities with the Dixon–Coles low-score correction.

    Each side's goals are Poisson, or binomial with `trials` trials and the same mean. The correction
    uses each side's P(1)/P(0) (the rate itself for Poisson), which keeps both margins. Rates may be
    arrays, giving one matrix per pair.
    """
    goals = np.arange(max_goals + 1, dtype=int)
    home_p, away_p = _goal_probs(goals, lambda_, trials), _goal_probs(goals, mu_, trials)
    a, b = home_p[..., 1] / home_p[..., 0], away_p[..., 1] / away_p[..., 0]
    base = home_p[..., :, None] * away_p[..., None, :]

    # Dixon–Coles low-score correction (tau) affects only 0/1 goals combinations.
    matrix = base.copy()
    matrix[..., 0, 0] *= np.maximum(0.0, 1.0 - a * b * rho)
    matrix[..., 0, 1] *= np.maximum(0.0, 1.0 + a * rho)
    matrix[..., 1, 0] *= np.maximum(0.0, 1.0 + b * rho)
    matrix[..., 1, 1] *= np.maximum(0.0, 1.0 - rho)
    total = matrix.sum(axis=(-2, -1), keepdims=True)
    # Fall back to the independent grid if the correction collapses mass.
    matrix = np.where(total > 0, matrix, base)
    return goals, matrix / matrix.sum(axis=(-2, -1), keepdims=True)


def _goal_probs(goals, mean, trials=None):
    # Poisson, or binomial(trials, mean / trials), renormalized over 0..max_goals via log space.
    mean = np.maximum(np.asarray(mean, dtype=float), 1e-9)[..., None]
    if trials is None:
        log_p = goals * np.log(mean) - mean - gammaln(goals + 1)
    else:
        q = np.minimum(mean / trials, 1 - 1e-12)
        log_p = (gammaln(trials + 1) - gammaln(goals + 1) - gammaln(trials - goals + 1)
                 + goals * np.log(q) + (trials - goals) * np.log1p(-q))
    p = np.exp(log_p - log_p.max(axis=-1, keepdims=True))
    return p / p.sum(axis=-1, keepdims=True)
