from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import gammaln

from standing_prediction.defaults import DEFAULT_FIT, DEFAULT_XG_SCALE, DEFAULT_XG_WEIGHT, POISSON
from standing_prediction.dixon_coles import DixonColesModel, tau_nll_and_grad
from standing_prediction.elo import EloModel, fit_elo
from standing_prediction.xg import fit_xg_strengths

EUROPEAN_COMPETITIONS = {"CL", "EL", "ECL"}
RATE_BOUNDS = (0.08, 6.0)
DEFAULT_OFFSET_RIDGE = 1.0
DEFAULT_CLUB_RIDGE = 16.0
DEFAULT_MARKET_WEIGHT = 10.0
DEFAULT_SHIFT_RIDGE = 5.0


def market_quotes(market, team_index, as_of):
    quotes = market.copy()
    quotes["observed_at"] = pd.to_datetime(quotes.observed_at, utc=True, errors="coerce")
    kickoff = pd.to_datetime(quotes["commence_time"], utc=True, errors="coerce") if "commence_time" in quotes else None
    probs = quotes[["p_home", "p_draw", "p_away"]].to_numpy(dtype=float)
    keep = (quotes.observed_at.lt(as_of) & quotes.homeTeam.isin(team_index) & quotes.awayTeam.isin(team_index)
            & np.isfinite(probs).all(axis=1) & (probs > 0).all(axis=1))
    if kickoff is not None:
        keep &= quotes.observed_at.lt(kickoff)
        quotes["fixture"] = kickoff.dt.strftime("%Y-%m-%d")
    else:
        quotes["fixture"] = ""
    quotes = quotes.loc[keep].sort_values("observed_at", kind="stable").groupby(["homeTeam", "awayTeam", "fixture"], sort=False).tail(1).reset_index(drop=True)
    quotes[["p_home", "p_draw", "p_away"]] = quotes[["p_home", "p_draw", "p_away"]].div(quotes[["p_home", "p_draw", "p_away"]].sum(axis=1), axis=0)
    return quotes


def _market_terms(mu_home, mu_away, rho, quotes, weights, max_goals=10):
    goals = np.arange(max_goals + 1)
    log_fact = gammaln(goals + 1)
    home_p = np.exp(goals * np.log(mu_home)[:, None] - mu_home[:, None] - log_fact)
    away_p = np.exp(goals * np.log(mu_away)[:, None] - mu_away[:, None] - log_fact)
    base = home_p[:, :, None] * away_p[:, None, :]
    tau, tau_h, tau_a, tau_r = np.ones_like(base), np.zeros_like(base), np.zeros_like(base), np.zeros_like(base)
    tau[:, 0, 0], tau[:, 0, 1], tau[:, 1, 0], tau[:, 1, 1] = 1 - mu_home * mu_away * rho, 1 + mu_home * rho, 1 + mu_away * rho, 1 - rho
    tau_h[:, 0, 0] = tau_a[:, 0, 0] = -mu_home * mu_away * rho
    tau_h[:, 0, 1], tau_a[:, 1, 0] = mu_home * rho, mu_away * rho
    tau_r[:, 0, 0], tau_r[:, 0, 1], tau_r[:, 1, 0], tau_r[:, 1, 1] = -mu_home * mu_away, mu_home, mu_away, -1
    active = tau > 0
    cells = base * np.where(active, tau, 0.0)
    outcomes = np.stack([np.tril(np.ones((max_goals + 1,) * 2), -1), np.eye(max_goals + 1), np.triu(np.ones((max_goals + 1,) * 2), 1)])
    totals = np.maximum(np.einsum("fij,kij->fk", cells, outcomes), 1e-300)
    norm = totals.sum(axis=1)
    loss = -np.dot(weights, (quotes * np.log(totals)).sum(axis=1) - np.log(norm))
    coef = np.einsum("fk,kij->fij", -weights[:, None] * (quotes / totals - 1 / norm[:, None]), outcomes)
    d_home = cells * (goals[None, :, None] - mu_home[:, None, None]) + base * np.where(active, tau_h, 0.0)
    d_away = cells * (goals[None, None, :] - mu_away[:, None, None]) + base * np.where(active, tau_a, 0.0)
    d_rho = base * np.where(active, tau_r, 0.0)
    return float(loss), (coef * d_home).sum(axis=(1, 2)), (coef * d_away).sum(axis=(1, 2)), float((coef * d_rho).sum())


@dataclass(frozen=True)
class JointStrengths:
    european: DixonColesModel
    neutral: DixonColesModel
    elo: EloModel
    metadata: dict

    @property
    def shape(self):
        return self.european.shape

    def expected_goals(self, home, away, neutral=False):
        return (self.neutral if neutral else self.european).expected_goals(home, away)

    def score_matrix(self, home, away, *, max_goals=10, neutral=False):
        return (self.neutral if neutral else self.european).score_matrix(home, away, max_goals=max_goals)

    def match_outcome_probs(self, home, away, *, max_goals=10, neutral=False):
        return (self.neutral if neutral else self.european).match_outcome_probs(home, away, max_goals=max_goals)

    def elo_probs(self, home, away, neutral=False):
        return self.elo.predict_probs(home, away, neutral=neutral)


def _graph_audit(data, leagues, weights):
    neighbors = {lg: set() for lg in leagues}
    counts, effective = dict.fromkeys(leagues, 0), dict.fromkeys(leagues, 0.0)
    cross = data.homeLeague.to_numpy() != data.awayLeague.to_numpy()
    for h, a, w in zip(data.loc[cross, "homeLeague"], data.loc[cross, "awayLeague"], weights[cross]):
        neighbors[h].add(a)
        neighbors[a].add(h)
        counts[h] += 1
        counts[a] += 1
        effective[h] += float(w)
        effective[a] += float(w)
    remaining, components = set(leagues), []
    while remaining:
        comp, pending = set(), [min(remaining)]
        while pending:
            lg = pending.pop()
            if lg not in comp:
                comp.add(lg)
                pending.extend(neighbors[lg] - comp)
        components.append(sorted(comp))
        remaining -= comp
    return {"components": components, "connected": len(components) == 1, "european_matches": counts,
            "effective_european_matches": effective, "sparse_leagues": [lg for lg in leagues if effective[lg] < 10]}


def fit_strengths(history, *, teams, team_leagues, as_of, xi=DEFAULT_FIT["xi"], lambda_reg=DEFAULT_FIT["lambda_reg"],
                  xg_weight=DEFAULT_XG_WEIGHT, xg_scale=DEFAULT_XG_SCALE, league_offsets=True,
                  offset_ridge=DEFAULT_OFFSET_RIDGE, offset_prior="fitted", club_ridge=DEFAULT_CLUB_RIDGE,
                  market=None, market_weight=DEFAULT_MARKET_WEIGHT, shift_ridge=DEFAULT_SHIFT_RIDGE):
    origin = pd.to_datetime(as_of, utc=True)
    teams = tuple(teams)
    data = history.dropna(subset=["homeGoals", "awayGoals"]).copy()
    data["utcDate"] = pd.to_datetime(data.utcDate, utc=True)
    eligible = data.utcDate < origin
    if "available_at" in data:
        eligible &= pd.to_datetime(data.available_at, utc=True, errors="coerce") < origin
    data = data.loc[eligible].sort_values("utcDate", kind="stable").reset_index(drop=True)
    if data.empty:
        raise ValueError("No finished matches available strictly before as_of.")
    model_teams = tuple(sorted(set(teams) | set(data.homeTeam) | set(data.awayTeam)))
    if missing := set(model_teams) - set(team_leagues):
        raise ValueError(f"Missing domestic-league identities for teams: {sorted(missing)}")
    for side in ("home", "away"):
        mapped, col = data[f"{side}Team"].map(team_leagues), f"{side}League"
        if col in data and (data[col].notna() & data[col].ne(mapped)).any():
            raise ValueError(f"History has inconsistent {col} identities.")
        data[col] = mapped
    data["neutral"] = data.get("neutral", pd.Series(False, index=data.index)).fillna(False).astype(bool)
    goals = data[["homeGoals", "awayGoals"]].to_numpy(dtype=float)

    index = {t: i for i, t in enumerate(model_teams)}
    leagues = tuple(sorted({team_leagues[t] for t in model_teams}))
    league_index = {lg: i for i, lg in enumerate(leagues)}
    n, k = len(model_teams), len(leagues)
    team_group = np.array([league_index[team_leagues[t]] for t in model_teams])
    observed_teams = set(data.homeTeam) | set(data.awayTeam)
    observed_mask = np.array([t in observed_teams for t in model_teams])
    group_sizes = np.maximum(np.bincount(team_group[observed_mask], minlength=k), 1)
    home, away = data.homeTeam.map(index).to_numpy(dtype=int), data.awayTeam.map(index).to_numpy(dtype=int)
    european = (data.competition.isin(EUROPEAN_COMPETITIONS) | data.homeLeague.ne(data.awayLeague)).to_numpy()
    baseline, venue = european.astype(int), (~data.neutral).to_numpy(dtype=float)
    weights = np.exp(-xi * (origin - data.utcDate).dt.total_seconds().to_numpy() / 86400)
    graph = _graph_audit(data, leagues, weights)
    reference = league_index[max(leagues, key=lambda lg: graph["effective_european_matches"][lg])]
    free_offsets = np.array([i for i in range(k) if i != reference], dtype=int) if league_offsets else np.array([], dtype=int)
    offset_penalty = np.array([offset_ridge * max(1.0, 10 / max(graph["effective_european_matches"][lg], 1)) for lg in leagues])
    fitted_mean, n_free = (offset_prior == "fitted" and len(free_offsets) > 0), len(free_offsets)
    european_teams = np.unique(np.concatenate([home[european], away[european]])) if club_ridge else np.array([], dtype=int)
    n_club = len(european_teams)
    club_slot = np.full(n, -1)
    club_slot[european_teams] = np.arange(n_club)

    quotes = market_quotes(market, index, origin) if market is not None and market_weight else None
    n_obs, n_quotes = len(data), 0 if quotes is None else len(quotes)
    q_home = quotes.homeTeam.map(index).to_numpy(dtype=int) if n_quotes else np.array([], dtype=int)
    q_away = quotes.awayTeam.map(index).to_numpy(dtype=int) if n_quotes else np.array([], dtype=int)
    q_european = team_group[q_home] != team_group[q_away]
    if n_quotes and "competition" in quotes:
        q_european |= quotes.competition.isin(EUROPEAN_COMPETITIONS).to_numpy()
    q_neutral = quotes["neutral"].fillna(False).astype(bool).to_numpy() if n_quotes and "neutral" in quotes else np.zeros(n_quotes, dtype=bool)
    q_weights = market_weight * np.exp(-xi * (origin - quotes.observed_at).dt.total_seconds().to_numpy() / 86400) if n_quotes else np.array([])
    q_probs = quotes[["p_home", "p_draw", "p_away"]].to_numpy(dtype=float) if n_quotes else np.zeros((0, 3))
    n_shift = k if n_quotes and shift_ridge else 0
    is_quote = np.r_[np.zeros(n_obs, dtype=bool), np.ones(n_quotes, dtype=bool)]
    row_home, row_away = np.r_[home, q_home], np.r_[away, q_away]
    row_european = np.r_[european, q_european]
    row_baseline, row_venue = row_european.astype(int), np.r_[venue, (~q_neutral).astype(float)]
    row_hl, row_al = team_group[row_home], team_group[row_away]
    eu_home, eu_away = np.where(row_european, club_slot[row_home], -1), np.where(row_european, club_slot[row_away], -1)
    log_factorials = gammaln(goals + 1).sum(axis=1)
    low = tuple((goals[:, 0] == h) & (goals[:, 1] == a) for h, a in ((0, 0), (0, 1), (1, 0), (1, 1)))
    log_min, log_max = np.log(RATE_BOUNDS)

    def center(values):
        means = np.bincount(team_group[observed_mask], weights=values[observed_mask], minlength=k) / group_sizes
        return np.where(observed_mask, values - means[team_group], 0.0)

    def unpack(params):
        attack, defense = center(params[4:4 + n]), center(params[4 + n:4 + 2 * n])
        offsets = np.zeros(k)
        offsets[free_offsets] = params[4 + 2 * n:4 + 2 * n + n_free]
        clubs = params[4 + 2 * n + n_free:4 + 2 * n + n_free + n_club]
        shifts = params[4 + 2 * n + n_free + n_club:4 + 2 * n + n_free + n_club + n_shift] if n_shift else np.zeros(k)
        return params[:2], params[2:4], attack, defense, offsets, clubs, shifts, (params[-2] if fitted_mean else 0.0), params[-1]

    def objective(params):
        intercept, ha, attack, defense, offsets, clubs, shifts, prior_mean, rho = unpack(params)
        contrast = offsets[row_hl] - offsets[row_al]
        if n_shift:
            contrast = contrast + np.where(is_quote, shifts[row_hl] - shifts[row_al], 0.0)
        if n_club:
            padded = np.append(clubs, 0.0)
            contrast = contrast + padded[eu_home] - padded[eu_away]
        log_home = intercept[row_baseline] + ha[row_baseline] * row_venue + attack[row_home] + defense[row_away] + contrast
        log_away = intercept[row_baseline] + attack[row_away] + defense[row_home] - contrast
        rates_h, rates_a = np.exp(np.clip(log_home, log_min, log_max)), np.exp(np.clip(log_away, log_min, log_max))
        loss, r_home, r_away, grad_rho = tau_nll_and_grad(rates_h[:n_obs], rates_a[:n_obs], goals[:, 0], goals[:, 1], weights, rho, low, log_factorials, 1e-10)
        loss += lambda_reg * (np.square(params[4:4 + 2 * n]).sum() + np.square(ha).sum()) + np.dot(offset_penalty, np.square(offsets - prior_mean))
        if n_club:
            loss += club_ridge * np.square(clubs).sum()
        if n_shift:
            loss += shift_ridge * np.square(shifts).sum()
        if n_quotes:
            m_loss, q_hr, q_ar, q_rho = _market_terms(rates_h[n_obs:], rates_a[n_obs:], rho, q_probs, q_weights)
            loss += m_loss
            r_home, r_away, grad_rho = np.r_[r_home, q_hr], np.r_[r_away, q_ar], grad_rho + q_rho
        r_home = r_home * ((log_home > log_min) & (log_home < log_max))
        r_away = r_away * ((log_away > log_min) & (log_away < log_max))
        grad_att = np.bincount(row_home, r_home, minlength=n) + np.bincount(row_away, r_away, minlength=n)
        grad_def = np.bincount(row_away, r_home, minlength=n) + np.bincount(row_home, r_away, minlength=n)
        grad_off = np.bincount(row_hl, r_home - r_away, minlength=k) + np.bincount(row_al, r_away - r_home, minlength=k)
        gradient = np.concatenate([
            np.bincount(row_baseline, r_home + r_away, minlength=2),
            np.bincount(row_baseline, r_home * row_venue, minlength=2) + 2 * lambda_reg * ha,
            center(grad_att) + 2 * lambda_reg * params[4:4 + n],
            center(grad_def) + 2 * lambda_reg * params[4 + n:4 + 2 * n],
            (grad_off + 2 * offset_penalty * (offsets - prior_mean))[free_offsets],
            (np.bincount(eu_home[row_european], (r_home - r_away)[row_european], minlength=n_club)
             + np.bincount(eu_away[row_european], (r_away - r_home)[row_european], minlength=n_club)
             + 2 * (club_ridge or 0) * clubs) if n_club else [],
            (np.bincount(row_hl[is_quote], (r_home - r_away)[is_quote], minlength=k)
             + np.bincount(row_al[is_quote], (r_away - r_home)[is_quote], minlength=k) + 2 * shift_ridge * shifts) if n_shift else [],
            [-2 * np.dot(offset_penalty, offsets - prior_mean)] if fitted_mean else [],
            [grad_rho],
        ])
        return float(loss), gradient

    initial = np.zeros(5 + 2 * n + n_free + n_club + n_shift + int(fitted_mean))
    for cat in (0, 1):
        sel = baseline == cat
        sel = sel if sel.any() else np.ones(len(data), dtype=bool)
        mh, ma = np.average(goals[sel], axis=0, weights=weights[sel])
        initial[cat] = np.log(max(ma, 0.3))
        initial[2 + cat] = np.clip(np.log(max(mh, 0.3)) - initial[cat], -0.2, 0.6)
    bounds = ([(np.log(0.3), np.log(3))] * 2 + [(-0.2, 0.6)] * 2 + [(-1.5, 1.5)] * (2 * n)
              + [(-1.2, 1.2)] * n_free + [(-1.0, 1.0)] * n_club + [(-0.6, 0.6)] * n_shift
              + [(-1.2, 1.2)] * int(fitted_mean) + [(-0.15, 0.15)])
    result = minimize(objective, initial, jac=True, method="L-BFGS-B", bounds=bounds, options={"maxiter": 2000, "ftol": 1e-9})
    if not result.success or not np.isfinite(result.fun):
        raise RuntimeError(f"Joint European strength fit failed: {result.message}")
    intercept, ha, attack, defense, offsets, clubs, shifts, prior_mean, rho = unpack(result.x)
    results_offsets, offsets = offsets, offsets + shifts
    club_effects = np.zeros(n)
    club_effects[european_teams] = clubs
    xg_meta = {"weight": float(xg_weight), "scale": float(xg_scale), "matches": 0, "teams": 0, "leagues": {}}
    if xg_weight and {"home_xg", "away_xg"}.issubset(data.columns):
        for lg in leagues:
            dom = data.loc[~european & data.homeLeague.eq(lg)]
            if dom.empty or (xg := fit_xg_strengths(dom, reference_date=origin, xi=xi, lambda_reg=lambda_reg)) is None:
                continue
            obs = [t for t in model_teams if team_leagues[t] == lg and t in xg.attack]
            pos = np.array([index[t] for t in obs])
            for vals, est in ((attack, xg.attack), (defense, xg.defense)):
                adj = xg_scale * np.array([est[t] for t in obs]) - vals[pos]
                vals[pos] += xg_weight * (adj - adj.mean())
            xg_meta["leagues"][lg] = {"matches": xg.matches, "teams": len(obs)}
            xg_meta["matches"] += xg.matches
            xg_meta["teams"] += len(obs)

    domestic_teams = set(data.loc[~european, ["homeTeam", "awayTeam"]].to_numpy().ravel())
    common = DixonColesModel(
        model_teams, index, float(intercept[1]), float(ha[1]),
        attack + offsets[team_group] + club_effects, defense - offsets[team_group] - club_effects,
        float(rho), float(xi), datetime.now(timezone.utc), **POISSON, rate_bounds=RATE_BOUNDS,
    )
    field_rates = [r for h in teams for a in teams if h != a for r in common.expected_goals(h, a, bounded=False)]
    metadata = {
        "model": "joint-european-dixon-coles", "as_of": origin.isoformat(), "matches": len(data),
        "domestic_matches": int((~european).sum()), "european_matches": int(european.sum()),
        "latest_result": data.utcDate.max().isoformat(), "xi": float(xi), "lambda_reg": float(lambda_reg),
        "league_offsets_enabled": bool(league_offsets), "offset_ridge": float(offset_ridge),
        "offset_prior": offset_prior, "offset_prior_mean": float(prior_mean),
        "club_ridge": club_ridge, "market_quotes": n_quotes, "market_weight": float(market_weight) if n_quotes else 0.0,
        "club_effects": {model_teams[i]: float(club_effects[i]) for i in european_teams},
        "reference_league": leagues[reference], "league_offsets": {lg: float(offsets[i]) for i, lg in enumerate(leagues)},
        "results_league_offsets": {lg: float(results_offsets[i]) for i, lg in enumerate(leagues)}, "shift_ridge": shift_ridge,
        "graph": graph, "xg": xg_meta, "goal_rate_bounds": list(RATE_BOUNDS),
        "guarded_field_rates": int(sum(r < RATE_BOUNDS[0] or r > RATE_BOUNDS[1] for r in field_rates)),
        "field_rates_evaluated": len(field_rates),
        "raw_field_rate_range": [min(field_rates), max(field_rates)] if field_rates else [],
        "domestic_baseline": {"intercept": float(intercept[0]), "home_advantage": float(ha[0])},
        "european_baseline": {"intercept": float(intercept[1]), "home_advantage": float(ha[1]), "rho": float(rho)},
        "teams_without_domestic_history": sorted(set(teams) - domestic_teams),
        "teams_without_any_history": sorted(set(teams) - observed_teams),
        "optimizer": {"success": bool(result.success), "iterations": int(result.nit), "objective": float(result.fun)},
    }
    elo = fit_elo(data, teams=model_teams, reference_date=origin, team_leagues=team_leagues, strict_before=True, draw_iters=40)
    return JointStrengths(common, replace(common, home_advantage=0.0), elo, metadata)
