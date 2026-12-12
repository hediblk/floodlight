import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from champions_league.data import DEFAULT_EUROPEAN_HISTORY, EUROPEAN_COMPETITIONS, load_inputs
from champions_league.strengths import fit_strengths
from champions_league.tournament import simulate_tournament
from standing_prediction.defaults import CALIBRATION_VERSION, DEFAULT_WEIGHTS
from standing_prediction.dixon_coles import blend_probabilities


def _teams(df):
    return set(df.homeTeam) | set(df.awayTeam)


def _origins(fixtures):
    league = fixtures[fixtures.stage.eq("LEAGUE_STAGE")]
    origins = [(f"MD{md}", league.loc[league.matchday.le(md), "utcDate"].max().normalize() + pd.Timedelta(days=1, seconds=1))
               for md in (2, 4, 6, 8)]
    for stage in ("PLAYOFFS", "LAST_16", "QUARTER_FINALS", "SEMI_FINALS", "FINAL"):
        if not (rows := fixtures[fixtures.stage.eq(stage)]).empty:
            origins.append((f"before_{stage}", rows.utcDate.min().normalize()))
    return sorted(origins, key=lambda x: x[1])


def _nll(model, match, *, elo_only=False):
    neutral = bool(getattr(match, "neutral", False))
    outcome = 0 if match.homeGoals > match.awayGoals else 1 if match.homeGoals == match.awayGoals else 2
    p_elo = model.elo_probs(match.homeTeam, match.awayTeam, neutral=neutral)
    p = p_elo if elo_only else blend_probabilities(model.match_outcome_probs(match.homeTeam, match.awayTeam, neutral=neutral),
                                                   p_elo=p_elo, weights=DEFAULT_WEIGHTS)
    return float(-np.log(max(p[outcome], 1e-12)))


def evaluate(*, seasons=(2024, 2025), n_sim=2000, seed=7, out_dir="out", cache=True,
             european_history=DEFAULT_EUROPEAN_HISTORY):
    if n_sim < 1:
        raise ValueError("n_sim must be positive.")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    snapshots, matches, cross_matches = [], [], []
    stages = {"playoffs_pct": "PLAYOFFS", "round16_pct": "LAST_16", "quarterfinal_pct": "QUARTER_FINALS",
              "semifinal_pct": "SEMI_FINALS", "final_pct": "FINAL"}
    for season in seasons:
        targets = load_inputs(season=season, as_of=pd.Timestamp.now(tz="UTC"), cache=cache, european_history="both")
        dom_clubs = _teams(targets.history[~targets.history.competition.isin(EUROPEAN_COMPETITIONS)])
        cross_future = targets.history[targets.history.competition.isin(["EL", "ECL"]) & targets.history.season.eq(season)
                                       & targets.history.homeTeam.isin(dom_clubs) & targets.history.awayTeam.isin(dom_clubs)]
        final_pos = targets.standings.set_index("team").position.to_dict()
        future = targets.fixtures[targets.fixtures.status.eq("FINISHED")]
        if len(future[future.stage.eq("LEAGUE_STAGE")]) != 144:
            raise ValueError(f"Season {season} is not complete; cannot evaluate final positions.")
        reach = {ev: _teams(future[future.stage.eq(st)]) for ev, st in stages.items()}
        final = future[future.stage.eq("FINAL")].iloc[0]
        winner = final.get("winner")
        if winner in ("HOME_TEAM", "AWAY_TEAM"):
            winner = final.homeTeam if winner == "HOME_TEAM" else final.awayTeam
        if winner not in (final.homeTeam, final.awayTeam):
            raise ValueError(f"Season {season} final winner is missing.")
        reach["title_pct"] = {winner}
        origins = _origins(future)
        for i, (label, origin) in enumerate(origins):
            logging.info("Historical Champions League %s %s (%s).", season, label, origin)
            data = load_inputs(season=season, as_of=origin, cache=cache, european_history=european_history)
            teams = data.standings.team.tolist()
            model = fit_strengths(data.history, teams=teams, team_leagues=data.team_leagues, as_of=origin)
            res = simulate_tournament(data.fixtures, data.standings, model, season=season, n_sim=n_sim, seed=seed, as_of=origin)
            p = res.probabilities.loc[teams].to_numpy() / 100
            target_cdf = np.arange(1, 37)[None, :] >= np.array([final_pos[t] for t in teams])[:, None]
            xg_teams = set(data.history.loc[data.history.get("home_xg", pd.Series(np.nan, index=data.history.index)).notna(), "homeTeam"])
            row = {"season": season, "snapshot": label, "as_of": origin.isoformat(), "history_matches": len(data.history),
                   "reference_league": model.metadata["reference_league"], "league_offsets": model.metadata["league_offsets"]}
            for suffix, mask in (("", np.ones(len(teams), bool)),
                                 ("_xg_True", np.array([t in xg_teams for t in teams])),
                                 ("_xg_False", np.array([t not in xg_teams for t in teams]))):
                if not mask.any():
                    continue
                row[f"position_rps{suffix}"] = float(np.square(p.cumsum(axis=1)[mask, :-1] - target_cdf[mask, :-1]).mean())
                for ev, reached in reach.items():
                    if ev in res.summary:
                        target = np.isin(np.array(teams)[mask], list(reached)).astype(float)
                        pred = res.summary.loc[teams, ev].to_numpy()[mask] / 100
                        row[f"{ev.replace('_pct', '_brier')}{suffix}"] = float(np.square(pred - target).mean())
            end = origins[i + 1][1] if i + 1 < len(origins) else future.utcDate.max() + pd.Timedelta(days=1)
            no_off = fit_strengths(data.history, teams=teams, team_leagues=data.team_leagues, as_of=origin, league_offsets=False)
            goals_only = fit_strengths(data.history, teams=teams, team_leagues=data.team_leagues, as_of=origin, xg_weight=0)
            for m in future[future.utcDate.ge(origin) & future.utcDate.lt(end)].itertuples():
                matches.append({
                    "season": season, "snapshot": label, "id": m.id, "home": m.homeTeam, "away": m.awayTeam,
                    "kickoff": m.utcDate.isoformat(), "xg_covered": m.homeTeam in xg_teams and m.awayTeam in xg_teams,
                    "joint": _nll(model, m), "without_offsets": _nll(no_off, m), "goals_only": _nll(goals_only, m),
                    "elo": _nll(model, m, elo_only=True),
                })
            known_dom = _teams(data.history[~data.history.competition.isin(EUROPEAN_COMPETITIONS)])
            cross_sub = cross_future[cross_future.utcDate.ge(origin) & cross_future.utcDate.lt(end)]
            scored_cross = 0
            for m in cross_sub.itertuples():
                if {m.homeTeam, m.awayTeam} <= known_dom:
                    cross_matches.append({"season": season, "snapshot": label, "competition": m.competition,
                                          "kickoff": m.utcDate.isoformat(), "home": m.homeTeam, "away": m.awayTeam, "joint": _nll(model, m)})
                    scored_cross += 1
            row["cross_match_coverage"] = {"candidates": len(cross_sub), "scored": scored_cross,
                                           "excluded_no_domestic_history_at_origin": len(cross_sub) - scored_cross}
            snapshots.append(row)
            (out_dir / "cl_evaluation_snapshots.json").write_text(json.dumps(snapshots, indent=2, default=str) + "\n")
    mf = pd.DataFrame(matches)
    cf = pd.DataFrame(cross_matches, columns=["season", "snapshot", "competition", "kickoff", "home", "away", "joint"])
    mf.to_csv(out_dir / "cl_evaluation_matches.csv", index=False)
    cf.to_csv(out_dir / "cl_evaluation_cross_matches.csv", index=False)
    metrics = ["joint", "without_offsets", "goals_only", "elo"]
    briers = [ev.replace("_pct", "_brier") for ev in (*stages, "title_pct")]
    by_season = {
        str(s): {
            "matches": len(g := mf[mf.season.eq(s)]), "match_log_loss": g[metrics].mean().to_dict(),
            "cross_matches": len(c := cf[cf.season.eq(s)]), "cross_match_log_loss": float(c.joint.mean()),
            "tournament_metrics": pd.DataFrame(sr := [r for r in snapshots if r["season"] == s])[["position_rps", *briers]].mean().to_dict(),
            "position_rps_after_MD2_MD4_MD6": float(np.mean([r["position_rps"] for r in sr if r["snapshot"] in {"MD2", "MD4", "MD6"}])),
            "latest_origin": sr[-1]["as_of"], "reference_league": sr[-1]["reference_league"], "league_offsets": sr[-1]["league_offsets"],
        } for s in seasons
    }
    report = {
        "seasons": list(seasons), "n_sim": n_sim, "seed": seed, "weight_calibration_version": CALIBRATION_VERSION,
        "european_history": european_history, "snapshots": len(snapshots), "matches": len(matches),
        "match_log_loss": mf[metrics].mean().to_dict(),
        "match_log_loss_by_xg": {str(k): g[metrics].mean().to_dict() for k, g in mf.groupby("xg_covered")},
        "tournament_metrics": pd.DataFrame(snapshots).select_dtypes(include="number").drop(columns=["season", "history_matches"]).mean().to_dict(),
        "position_rps_after_MD2_MD4_MD6": float(np.mean([r["position_rps"] for r in snapshots if r["snapshot"] in {"MD2", "MD4", "MD6"}])),
        "cross_matches": len(cf), "cross_match_log_loss": float(cf.joint.mean()), "by_season": by_season,
    }
    (out_dir / "cl_evaluation.json").write_text(json.dumps(report, indent=2) + "\n")
    return report
