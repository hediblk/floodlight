from __future__ import annotations

import json
import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from standing_prediction.defaults import LEAGUES
from standing_prediction.utils import cached_get, normalize_team, pair_lookup

LOG = logging.getLogger(__name__)
XG_PROVIDER = "understat"
XG_COLUMNS = ["home_xg", "away_xg"]
COMPETITION_TO_UNDERSTAT_LEAGUE = {code: info["understat"] for code, info in LEAGUES.items()}
UNDERSTAT_FIRST_SEASON = 2014
UNDERSTAT_COLUMNS = ["understat_id", "utcDate", "homeTeam", "awayTeam", "homeGoals", "awayGoals", *XG_COLUMNS]
UNDERSTAT_ARCHIVE = Path(__file__).resolve().parents[2] / "data" / "xg"
ESPN_SITE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
ESPN_CORE = "https://sports.core.api.espn.com/v2/sports/soccer/leagues"
COMPETITION_TO_ESPN_LEAGUE = {code: info["espn"] for code, info in LEAGUES.items()}
ESPN_FIRST_SEASON = 2026
ESPN_TO_UNDERSTAT = {code: info["espn_scale"] for code, info in LEAGUES.items()}
ESPN_XG_COLUMNS = ["espn_home_xg", "espn_away_xg"]
XG_PROVIDERS = "understat, espn where understat has none"
XG_STALE_AFTER = pd.Timedelta(days=2)


def _coerce_xg_frame(df, columns):
    out = pd.DataFrame(df, columns=columns)
    out["utcDate"] = pd.to_datetime(out["utcDate"], utc=True, errors="coerce")
    for col in ["homeGoals", "awayGoals", *XG_COLUMNS]:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def fetch_understat_matches(*, competition, season, archive=UNDERSTAT_ARCHIVE):
    league = COMPETITION_TO_UNDERSTAT_LEAGUE.get(competition)
    if league is None:
        raise ValueError(f"Understat does not cover competition {competition}.")
    if season < UNDERSTAT_FIRST_SEASON:
        raise ValueError(f"Understat xG starts in {UNDERSTAT_FIRST_SEASON}/{UNDERSTAT_FIRST_SEASON + 1 - 2000}.")
    path = Path(archive) / league / f"{season}.csv.gz"
    if not path.exists():
        raise FileNotFoundError(f"No archived Understat xG for {competition} {season}.")
    return _coerce_xg_frame(pd.read_csv(path, dtype={"understat_id": str}), UNDERSTAT_COLUMNS).sort_values("utcDate").reset_index(drop=True)


def _espn_json(url, path, keep, *, timeout, use_cache):
    if use_cache and path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
        if keep(payload):
            return payload
    payload = json.loads(cached_get(url, timeout=timeout, cache_dir=None))
    if use_cache and keep(payload):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
    return payload


def _espn_team_xg(payload):
    for category in payload.get("splits", {}).get("categories", []):
        for stat in category.get("stats", []):
            if stat.get("name") == "expectedGoals" and stat.get("value") is not None:
                return float(stat["value"])
    return None


def fetch_espn_xg(*, competition, dates, timeout=30, cache_dir=".cache/espn/xg", use_cache=True):
    league = COMPETITION_TO_ESPN_LEAGUE.get(competition)
    if league is None:
        raise ValueError(f"ESPN xG is not configured for competition {competition}.")
    cache = Path(cache_dir) / league
    rows = []
    for date in sorted({pd.Timestamp(v).strftime("%Y%m%d") for v in dates}):
        board = _espn_json(f"{ESPN_SITE}/{league}/scoreboard?dates={date}", cache / "scoreboards" / f"{date}.json",
                           lambda b: all(e["status"]["type"]["state"] == "post" for e in b.get("events", [])),
                           timeout=timeout, use_cache=use_cache)
        for event in board.get("events", []):
            comp = event["competitions"][0]
            if not comp["status"]["type"]["completed"]:
                continue
            sides = {row["homeAway"]: row for row in comp["competitors"]}
            xg = [_espn_team_xg(_espn_json(
                f"{ESPN_CORE}/{league}/events/{event['id']}/competitions/{comp['id']}/competitors/{sides[side]['id']}/statistics",
                cache / "teams" / f"{event['id']}-{sides[side]['id']}.json", lambda p: bool(_espn_team_xg(p)),
                timeout=timeout, use_cache=use_cache)) for side in ("home", "away")]
            if xg == [0.0, 0.0]:
                xg = [None, None]
            rows.append({"espn_id": str(event["id"]), "utcDate": comp["date"],
                         "homeTeam": sides["home"]["team"]["displayName"], "awayTeam": sides["away"]["team"]["displayName"],
                         "homeGoals": sides["home"]["score"], "awayGoals": sides["away"]["score"],
                         "home_xg": xg[0], "away_xg": xg[1]})
    return _coerce_xg_frame(rows, ["espn_id", "utcDate", "homeTeam", "awayTeam", "homeGoals", "awayGoals", *XG_COLUMNS])


def attach_xg(matches, xg, *, max_kickoff_gap=pd.Timedelta(days=2)):
    out = matches.copy()
    out["understat_id"] = out["xg_source"] = None
    out[XG_COLUMNS] = np.nan
    finished = out["homeGoals"].notna() & out["awayGoals"].notna()
    coverage = {"provider": XG_PROVIDER, "finished": int(finished.sum()), "matched": 0,
                "unmatched": 0, "kickoff_mismatch": 0, "score_mismatch": 0}
    if xg is None or xg.empty or not finished.any():
        coverage["unmatched"] = coverage["finished"]
        out.attrs["xg_coverage"] = coverage
        return out
    source = pair_lookup(xg)
    kickoffs = pd.to_datetime(out["utcDate"], utc=True, errors="coerce")
    for i in out.index[finished]:
        key = (normalize_team(out.at[i, "homeTeam"]), normalize_team(out.at[i, "awayTeam"]))
        if key not in source.index:
            coverage["unmatched"] += 1
            continue
        row = source.loc[key]
        if pd.isna(kickoffs[i]) or abs(row["utcDate"] - kickoffs[i]) > max_kickoff_gap:
            coverage["kickoff_mismatch"] += 1
            continue
        if (row["homeGoals"], row["awayGoals"]) != (out.at[i, "homeGoals"], out.at[i, "awayGoals"]):
            coverage["score_mismatch"] += 1
            continue
        out.loc[i, XG_COLUMNS] = row[XG_COLUMNS].to_numpy(dtype=float)
        out.at[i, "understat_id"] = row.get("understat_id")
        out.at[i, "xg_source"] = XG_PROVIDER
        coverage["matched"] += 1
    out.attrs["xg_coverage"] = coverage
    return out


def _same_club(ours, theirs):
    ours, theirs = normalize_team(ours), normalize_team(theirs)
    return bool(ours and theirs) and (ours in theirs or theirs in ours)


def attach_espn_xg(matches, espn, *, scale=1.0, max_kickoff_gap=pd.Timedelta(hours=3)):
    out = matches.copy()
    out[ESPN_XG_COLUMNS] = np.nan
    coverage = {**out.attrs.get("xg_coverage", {}), "espn_matched": 0, "espn_unmatched": 0, "espn_scale": scale}
    kickoffs = pd.to_datetime(out["utcDate"], utc=True, errors="coerce")
    missing = out["homeGoals"].notna() & out["awayGoals"].notna() & out["home_xg"].isna()
    for i in out.index[missing]:
        cands = espn[(espn["utcDate"] - kickoffs[i]).abs().le(max_kickoff_gap)
                     & espn["homeGoals"].eq(out.at[i, "homeGoals"]) & espn["awayGoals"].eq(out.at[i, "awayGoals"])]
        agree = [_same_club(out.at[i, "homeTeam"], r.homeTeam) + _same_club(out.at[i, "awayTeam"], r.awayTeam)
                 for r in cands.itertuples()]
        best = cands[[0 < c == max(agree) for c in agree]]
        if len(best) != 1 or np.isnan(best[XG_COLUMNS].to_numpy(dtype=float)).any():
            coverage["espn_unmatched"] += 1
            continue
        raw = best[XG_COLUMNS].to_numpy(dtype=float)[0]
        out.loc[i, ESPN_XG_COLUMNS] = raw
        out.loc[i, XG_COLUMNS] = raw * scale
        out.at[i, "xg_source"] = "espn"
        coverage["espn_matched"] += 1
    out.attrs["xg_coverage"] = coverage
    return out


def load_season_xg(matches, *, competition, season, cache=True):
    try:
        out = attach_xg(matches, fetch_understat_matches(competition=competition, season=season))
    except (ValueError, OSError, RuntimeError, KeyError) as exc:
        LOG.warning("Understat xG unavailable for %s %s (%s).", competition, season, type(exc).__name__)
        out = attach_xg(matches, None)
        out.attrs["xg_coverage"]["error"] = type(exc).__name__
    finished = out["homeGoals"].notna() & out["awayGoals"].notna()
    if competition in COMPETITION_TO_ESPN_LEAGUE and season >= ESPN_FIRST_SEASON and out.loc[finished, "home_xg"].isna().any():
        dates = pd.to_datetime(out.loc[finished & out["home_xg"].isna(), "utcDate"], utc=True, errors="coerce").dropna()
        try:
            out = attach_espn_xg(out, fetch_espn_xg(competition=competition, dates=dates, use_cache=cache), scale=ESPN_TO_UNDERSTAT[competition])
        except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
            LOG.warning("ESPN xG unavailable for %s %s (%s).", competition, season, type(exc).__name__)
            out.attrs["xg_coverage"]["espn_error"] = type(exc).__name__
    kickoffs = pd.to_datetime(out["utcDate"], utc=True, errors="coerce")
    stale = finished & out["home_xg"].isna() & kickoffs.lt(kickoffs[finished].max() - XG_STALE_AFTER)
    out.attrs["xg_coverage"]["stale"] = int(stale.sum())
    if stale.any() and season >= ESPN_FIRST_SEASON:
        LOG.warning("xG missing for %s finished %s matches before %s.", int(stale.sum()), competition,
                    (kickoffs[finished].max() - XG_STALE_AFTER).date())
    return out


@dataclass(frozen=True)
class XgStrengths:
    attack: Dict[str, float]
    defense: Dict[str, float]
    intercept: float
    home_advantage: float
    matches: int


def fit_xg_strengths(matches, *, reference_date=None, xi=0.003, lambda_reg=0.1, max_iter=2000):
    if not set(XG_COLUMNS).issubset(matches.columns):
        return None
    data = matches.dropna(subset=XG_COLUMNS).copy()
    data["utcDate"] = pd.to_datetime(data["utcDate"], utc=True)
    if reference_date is not None:
        reference_date = pd.to_datetime(reference_date, utc=True)
        data = data[data["utcDate"] < reference_date]
    if data.empty:
        return None
    latest = reference_date if reference_date is not None else data["utcDate"].max()
    teams = sorted(pd.unique(data[["homeTeam", "awayTeam"]].values.ravel("K")))
    if len(teams) < 2:
        return None
    index = {team: i for i, team in enumerate(teams)}
    n = len(teams)
    home = data["homeTeam"].map(index).to_numpy(dtype=int)
    away = data["awayTeam"].map(index).to_numpy(dtype=int)
    y_home, y_away = data["home_xg"].to_numpy(dtype=float), data["away_xg"].to_numpy(dtype=float)
    weights = np.exp(-xi * (latest - data["utcDate"]).dt.total_seconds().to_numpy() / 86400.0)

    def objective(params):
        intercept, home_adv, attack, defense = params[0], params[1], params[2:2 + n], params[2 + n:]
        log_home = intercept + home_adv + attack[home] + defense[away]
        log_away = intercept + attack[away] + defense[home]
        mu_home, mu_away = np.exp(np.clip(log_home, -15, 15)), np.exp(np.clip(log_away, -15, 15))
        loss = (weights * (mu_home - y_home * log_home + mu_away - y_away * log_away)).sum()
        loss += lambda_reg * (home_adv**2 + np.square(attack).sum() + np.square(defense).sum())
        r_home, r_away = weights * (mu_home - y_home), weights * (mu_away - y_away)
        grad = np.empty_like(params)
        grad[0], grad[1] = r_home.sum() + r_away.sum(), r_home.sum() + 2 * lambda_reg * home_adv
        grad[2:2 + n] = np.bincount(home, r_home, n) + np.bincount(away, r_away, n) + 2 * lambda_reg * attack
        grad[2 + n:] = np.bincount(away, r_home, n) + np.bincount(home, r_away, n) + 2 * lambda_reg * defense
        return float(loss), grad

    x0 = np.zeros(2 + 2 * n)
    x0[0] = np.log(max(np.average(y_away, weights=weights), 1e-3))
    result = minimize(objective, x0, jac=True, method="L-BFGS-B", options={"maxiter": max_iter})
    if not result.success:
        raise RuntimeError(f"xG strength fit failed: {result.message}")
    attack, defense = result.x[2:2 + n], result.x[2 + n:]
    sa, sd = attack.mean(), defense.mean()
    return XgStrengths({t: float(attack[i] - sa) for t, i in index.items()},
                       {t: float(defense[i] - sd) for t, i in index.items()},
                       float(result.x[0] + sa + sd), float(result.x[1]), len(data))


def blend_xg_strengths(dc, xg, weight, scale=1.0):
    if xg is None or weight == 0:
        return dc
    if not 0 <= weight <= 1:
        raise ValueError("xG weight must be between 0 and 1.")
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("xG scale must be positive.")
    attack, defense = dc.attack.copy(), dc.defense.copy()
    for team, i in dc.team_index.items():
        if team in xg.attack:
            attack[i] = (1 - weight) * attack[i] + weight * scale * xg.attack[team]
            defense[i] = (1 - weight) * defense[i] + weight * scale * xg.defense[team]
    return replace(dc, attack=attack, defense=defense)
