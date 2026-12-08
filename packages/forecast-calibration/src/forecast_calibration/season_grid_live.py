from __future__ import annotations

import argparse
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from dotenv import load_dotenv

from forecast_calibration.season_grid import _events, _simulate, paired_changes, paired_specs, spec_grid
from standing_prediction.defaults import GOAL_CALIBRATION
from standing_prediction.match_forecasts import rake_goal_markets

COMPETITIONS = ("PL", "PD", "BL1", "SA", "FL1")


# Today's domestic forecasts, as the daily refresh runs them, with the raw and raked draws beside the published run.
def domestic(competitions, n_sim, seed, out_dir):
    import standing_prediction.predict_positions as pp

    original, results = pp.simulate_season_scores, {}

    def compare(specs, standings, *, n_sim, seed, played_matches, competition, track):
        published = original(specs, standings, n_sim=n_sim, seed=seed, played_matches=played_matches,
                             competition=competition, track=track)
        pairs = [paired_specs(s.home, s.away, spec_grid(s), GOAL_CALIBRATION) for s in specs]
        runs = {}
        for arm, k in (("raw", 0), ("raked", 1)):
            _, points, places = _simulate([pair[k] for pair in pairs], standings, played_matches, competition, n_sim, seed)
            runs[arm] = {"points": points, "places": places}
        teams = list(published[0].index)
        out = {"remaining": len(specs), **paired_changes(teams, runs["raw"], runs["raked"])}
        # Reordering the draws alone, which shipping raked draws would also do: the one-off Monte Carlo jump.
        before, after = _events(published[2]["places"], len(teams)), _events(runs["raw"]["places"], len(teams))
        for event in before:
            out[f"{event}_reorder_max_abs_pp"] = float(100 * np.abs(after[event].mean(axis=0) - before[event].mean(axis=0)).max())
        results[competition] = out
        return published

    with patch.object(pp, "simulate_season_scores", compare):
        for competition in competitions:
            pp.run_prediction(competition=competition, n_sim=n_sim, seed=seed, use_odds=False,
                              out_dir=Path(out_dir) / competition, match_forecasts=False)
    return results


# Today's Champions League forecast with raw and raked draws (same seed), and a second raw seed as the noise floor.
def champions_league(n_sim, seed):
    from champions_league.cli import DEFAULT_EUROPEAN_HISTORY, DEFAULT_OFFSET_RIDGE
    from champions_league.coefficients import fetch_coefficients
    from champions_league.data import load_inputs, load_market_quotes
    from champions_league.strengths import fit_strengths
    from champions_league.tournament import MatchupCache, simulate_tournament
    from standing_prediction.defaults import DEFAULT_FIT

    origin = pd.Timestamp.now(tz="UTC")
    season = origin.year - (origin.month < 7)
    inputs = load_inputs(season=season, as_of=origin, prior_seasons=DEFAULT_FIT["prior_seasons"], cache=True,
                         european_history=DEFAULT_EUROPEAN_HISTORY)
    teams = inputs.standings["team"].tolist()
    coefficients, coefficient_metadata = fetch_coefficients(season, teams, cache=True)
    coefficients = coefficients if coefficient_metadata["complete"] else None
    market = load_market_quotes(season, inputs.team_leagues, fixtures=inputs.fixtures, archive=Path("data/odds"))
    model = fit_strengths(inputs.history, teams=teams, team_leagues=inputs.team_leagues, as_of=origin,
                          offset_ridge=DEFAULT_OFFSET_RIDGE, market=market)
    blend = MatchupCache._blend

    def raked_blend(self, matrix, elo, odds=None):
        p = blend(self, matrix, elo, odds)
        return rake_goal_markets(p.reshape(self.width, self.width), GOAL_CALIBRATION).ravel()

    def run(run_seed):
        result = simulate_tournament(inputs.fixtures, inputs.standings, model, n_sim=n_sim, seed=run_seed,
                                     season=season, as_of=origin, coefficients=coefficients)
        return result.summary[[c for c in result.summary.columns if c.endswith("_pct")]]

    raw = run(seed)
    with patch.object(MatchupCache, "_blend", raked_blend):
        raked = run(seed)
    floor = run(seed + 1)
    out = {"as_of": origin.isoformat(), "finished_league_matches": int(inputs.fixtures.status.eq("FINISHED").sum()), "events": {}}
    for column in raw.columns:
        out["events"][column] = {"raked_max_abs_pp": float((raked[column] - raw[column]).abs().max()),
                                 "raked_mean_abs_pp": float((raked[column] - raw[column]).abs().mean()),
                                 "other_seed_max_abs_pp": float((floor[column] - raw[column]).abs().max()),
                                 "other_seed_mean_abs_pp": float((floor[column] - raw[column]).abs().mean())}
    return out


# Past Champions League seasons at evaluate.py's origins: tournament scores with raw and raked draws, and a second raw seed.
def champions_league_history(seasons, n_sim, seed):
    from champions_league.coefficients import fetch_coefficients
    from champions_league.data import load_inputs
    from champions_league.evaluate import _origins, _teams
    from champions_league.strengths import fit_strengths
    from champions_league.tournament import MatchupCache, simulate_tournament

    blend = MatchupCache._blend

    def raked_blend(self, matrix, elo, odds=None):
        return rake_goal_markets(blend(self, matrix, elo, odds).reshape(self.width, self.width), GOAL_CALIBRATION).ravel()

    rows = []
    for season in seasons:
        targets = load_inputs(season=season, as_of=pd.Timestamp.now(tz="UTC"), cache=True, european_history="both")
        coefficients, coefficient_metadata = fetch_coefficients(season, targets.standings.team, cache=True)
        coefficients = coefficients if coefficient_metadata["complete"] else None
        final_positions = targets.standings.set_index("team").position.to_dict()
        future = targets.fixtures[targets.fixtures.status.eq("FINISHED")].copy()
        stages = {"playoffs_pct": "PLAYOFFS", "round16_pct": "LAST_16", "quarterfinal_pct": "QUARTER_FINALS",
                  "semifinal_pct": "SEMI_FINALS", "final_pct": "FINAL"}
        reach = {event: _teams(future[future.stage.eq(stage)]) for event, stage in stages.items()}
        final = future[future.stage.eq("FINAL")].iloc[0]
        reach["title_pct"] = {final.homeTeam if final.get("winner") == "HOME_TEAM" else final.awayTeam}
        for label, origin in _origins(future):
            data = load_inputs(season=season, as_of=origin, cache=True)
            teams = data.standings.team.tolist()
            model = fit_strengths(data.history, teams=teams, team_leagues=data.team_leagues, as_of=origin)
            truth = np.array([final_positions[team] for team in teams])
            target_cdf = np.arange(1, 37)[None, :] >= truth[:, None]
            row = {"season": season, "snapshot": label, "as_of": origin.isoformat()}
            for arm, run_seed, raked in (("raw", seed, False), ("raked", seed, True), ("other_seed", seed + 1, False)):
                with patch.object(MatchupCache, "_blend", raked_blend if raked else blend):
                    result = simulate_tournament(data.fixtures, data.standings, model, season=season, n_sim=n_sim,
                                                 seed=run_seed, as_of=origin, coefficients=coefficients)
                probabilities = result.probabilities.loc[teams].to_numpy() / 100
                row[f"{arm}_position_rps"] = float(np.square(probabilities.cumsum(axis=1)[:, :-1] - target_cdf[:, :-1]).mean())
                for event, reached in reach.items():
                    if event in result.summary:
                        target = np.array([float(team in reached) for team in teams])
                        row[f"{arm}_{event.replace('_pct', '_brier')}"] = float(np.square(result.summary.loc[teams, event].to_numpy() / 100 - target).mean())
            rows.append(row)
    frame = pd.DataFrame(rows)
    metrics = [c[4:] for c in frame.columns if c.startswith("raw_")]
    return {"snapshots": len(frame), "seasons": list(seasons), "n_sim": n_sim,
            "metrics": {m: {"raw": float(frame[f"raw_{m}"].mean()), "raked": float(frame[f"raked_{m}"].mean()),
                            "raked_change": float((frame[f"raked_{m}"] - frame[f"raw_{m}"]).mean()),
                            "other_seed_change": float((frame[f"other_seed_{m}"] - frame[f"raw_{m}"]).mean()),
                            "raked_mean_abs_change": float((frame[f"raked_{m}"] - frame[f"raw_{m}"]).abs().mean()),
                            "other_seed_mean_abs_change": float((frame[f"other_seed_{m}"] - frame[f"raw_{m}"]).abs().mean())}
                        for m in metrics if frame[f"raw_{m}"].notna().any()}}


def main(argv=None):
    parser = argparse.ArgumentParser(description="How far today's published standings and tournament chances move with raked draws.")
    parser.add_argument("--competitions", nargs="+", default=list(COMPETITIONS))
    parser.add_argument("--n-sim", type=int, default=10000)
    parser.add_argument("--cl-n-sim", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--env", type=Path, default=Path(".env"))
    parser.add_argument("--skip-cl", action="store_true")
    parser.add_argument("--cl-history", nargs="*", type=int, help="Score past Champions League seasons instead (e.g. 2024 2025).")
    parser.add_argument("--out-dir", type=Path, default=Path("out/season-grid-live"))
    args = parser.parse_args(argv)
    load_dotenv(args.env)
    if args.cl_history:
        report = champions_league_history(args.cl_history, args.cl_n_sim, args.seed)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "cl_history.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
        return 0
    report = {"n_sim": args.n_sim, "seed": args.seed, "domestic": domestic(args.competitions, args.n_sim, args.seed, args.out_dir)}
    if not args.skip_cl:
        report["champions_league"] = champions_league(args.cl_n_sim, args.seed)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
