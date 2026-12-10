import argparse
import hashlib
import json
import logging
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
from dotenv import load_dotenv

from standing_prediction.defaults import CALIBRATION_VERSION, DEFAULT_FIT, DEFAULT_WEIGHTS, DEFAULT_XG_SCALE, DEFAULT_XG_WEIGHT, goal_map
from standing_prediction.utils import normalize_team

from champions_league.strengths import DEFAULT_OFFSET_RIDGE
from champions_league.data import DEFAULT_EUROPEAN_HISTORY, EUROPEAN_HISTORY_OPTIONS


def run_forecast(*, season=None, as_of=None, n_sim=10000, seed=7, out_dir="out",
                 cache=True, odds_snapshot=None, inputs=None, offset_ridge=DEFAULT_OFFSET_RIDGE, sensitivity=True,
                 odds_archive=Path("data/odds"), match_forecasts=True, client=None,
                 european_history=DEFAULT_EUROPEAN_HISTORY):
    from champions_league.data import load_inputs, load_market_quotes
    from champions_league.coefficients import fetch_coefficients
    from champions_league.report import write_report
    from champions_league.strengths import fit_strengths
    from champions_league.tournament import simulate_tournament

    if n_sim < 1:
        raise ValueError("n_sim must be positive.")
    origin = pd.Timestamp(as_of) if as_of is not None else pd.Timestamp.now(tz="UTC")
    origin = origin.tz_localize("UTC") if origin.tzinfo is None else origin.tz_convert("UTC")
    season = season if season is not None else origin.year - (origin.month < 7)
    inputs = inputs or load_inputs(season=season, as_of=origin, prior_seasons=DEFAULT_FIT["prior_seasons"], cache=cache,
                                   client=client, european_history=european_history)
    teams = inputs.standings["team"].tolist()
    coefficients, coefficient_metadata = fetch_coefficients(season, teams, cache=cache)
    coefficients = coefficients if coefficient_metadata["complete"] else None
    # Archived Champions League prices set today's league levels and nudge the quoted clubs (Plan E).
    market = load_market_quotes(season, inputs.team_leagues, fixtures=inputs.fixtures, archive=odds_archive) if odds_archive else None
    logging.info("Fitting %s dated results across %s leagues.", len(inputs.history), len(set(inputs.team_leagues.values())))
    model = fit_strengths(inputs.history, teams=teams, team_leagues=inputs.team_leagues, as_of=origin,
                          offset_ridge=offset_ridge, market=market)
    odds = pd.read_csv(odds_snapshot) if odds_snapshot else None
    if odds is not None:
        from champions_league.identities import canonical_team
        for side in ("home", "away"):
            source = f"{side}_team" if f"{side}_team" in odds else f"{side}_norm"
            if source in odds:
                odds[f"{side}_norm"] = odds[source].map(lambda name: normalize_team(canonical_team(name)))
    upcoming = next_round(inputs.fixtures, origin)
    result = simulate_tournament(inputs.fixtures, inputs.standings, model, n_sim=n_sim, seed=seed,
                                 season=season, odds=odds, as_of=origin, coefficients=coefficients,
                                 track=upcoming.index.tolist())
    result.metadata.update({
        "competition": "CL", "season": season, "as_of": origin.isoformat(),
        # The earliest and latest results in the fit, across every league and cup it uses.
        "data_start": pd.to_datetime(inputs.history["utcDate"], utc=True).min().isoformat() if not inputs.history.empty else None,
        "data_cutoff": pd.to_datetime(inputs.history["utcDate"], utc=True).max().isoformat() if not inputs.history.empty else None,
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(), "n_sim": n_sim, "seed": seed,
        "weight_calibration_version": CALIBRATION_VERSION, "goal_shape": model.shape,
        "goal_calibration_version": goal_map(model.shape)[0].get("version"),
        "weights": DEFAULT_WEIGHTS,
        "xg_weight": DEFAULT_XG_WEIGHT, "xg_scale": DEFAULT_XG_SCALE, "fit_settings": DEFAULT_FIT,
        "data": inputs.metadata, "strengths": model.metadata,
        "market_archive": str(odds_archive) if market is not None else None,
        "coefficients": coefficient_metadata,
        "implementation_version": "football-champions-league/0.1.0",
        "code_fingerprint": hashlib.sha256(b"".join(path.read_bytes() for path in sorted(Path(__file__).parent.glob("*.py")))).hexdigest()[:16],
        "uncertainty": "Probabilities condition on fitted strengths; Monte Carlo errors exclude model, data and squad uncertainty.",
    })
    sparse = set(model.metadata["graph"]["sparse_leagues"]) & {inputs.team_leagues[t] for t in teams}
    if sensitivity and sparse:
        title_sensitivity = {str(offset_ridge): result.summary["title_pct"].to_dict()}
        for ridge in (offset_ridge / 4, offset_ridge * 4):
            alternate = fit_strengths(inputs.history, teams=teams, team_leagues=inputs.team_leagues,
                                      as_of=origin, offset_ridge=ridge, market=market)
            forecast = simulate_tournament(inputs.fixtures, inputs.standings, alternate, n_sim=n_sim,
                                           seed=seed, season=season, odds=odds, as_of=origin, coefficients=coefficients)
            title_sensitivity[str(ridge)] = forecast.summary["title_pct"].to_dict()
        result.metadata["prior_sensitivity"] = {"sparse_leagues": sorted(sparse), "title_pct_by_offset_ridge": title_sensitivity,
            "interpretation": "Sensitivity to league-offset shrinkage, including Monte Carlo noise; not a confidence interval."}
        alternate_titles = pd.DataFrame(title_sensitivity)
        result.summary["prior_title_min_pct"] = alternate_titles.min(axis=1)
        result.summary["prior_title_max_pct"] = alternate_titles.max(axis=1)
    write_report(result, inputs, out_dir)
    out_dir = Path(out_dir)
    if match_forecasts:
        save_match_forecasts(inputs, model, out_dir, origin=origin, season=season, offset_ridge=offset_ridge, market=market)
    else:
        (out_dir / "cl_match_forecasts.json").unlink(missing_ok=True)
    save_club_ratings(inputs, model, out_dir, origin=origin)
    save_matchup_params(model, teams, out_dir, origin=origin, generated_at=result.metadata["generated_at"])
    save_stakes(result, upcoming, teams, out_dir, origin=origin, season=season, n_sim=n_sim)
    inputs.fixtures.to_csv(out_dir / "cl_matches_snapshot.csv", index=False)
    inputs.standings.to_csv(out_dir / "cl_standings_snapshot.csv", index=False)
    inputs.history.to_csv(out_dir / "cl_history_snapshot.csv", index=False)
    inputs.coverage.to_csv(out_dir / "cl_coverage.csv", index=False)
    (out_dir / "cl_identities.json").write_text(json.dumps(inputs.team_leagues, indent=2) + "\n")
    if odds is not None:
        odds.to_csv(out_dir / "cl_odds_snapshot.csv", index=False)
    else:
        (out_dir / "cl_odds_snapshot.csv").unlink(missing_ok=True)
    archive = out_dir / "snapshots" / "cl" / str(season) / pd.Timestamp.now(tz="UTC").strftime("%Y%m%dT%H%M%S%fZ")
    archive.mkdir(parents=True, exist_ok=True)
    for path in out_dir.glob("cl_*"):
        if path.is_file():
            shutil.copy2(path, archive / path.name)
    return result


# The next league-phase round's unplayed fixtures, chosen as the domestic forecasts choose theirs, for what's at stake.
def next_round(fixtures, origin):
    from champions_league.tournament import _score, _stage
    from standing_prediction.predict_positions import upcoming_fixtures

    league = fixtures.loc[fixtures["stage"].map(_stage).eq("league")]
    kickoff = pd.to_datetime(league["utcDate"], utc=True)
    unplayed = league.loc[kickoff.ge(origin).to_numpy() | np.array([_score(row) is None for row in league.to_dict("records")], bool)]
    return unplayed.iloc[upcoming_fixtures(unplayed, origin)] if len(unplayed) else unplayed


# `cl_stakes.json`: how each result of the next round moves every club's top-eight, top-24 and winner chances.
def save_stakes(result, fixtures, teams, out_dir, *, origin, season, n_sim):
    from standing_prediction.predict_positions import write_stakes
    from standing_prediction.stakes import event_stakes

    path = Path(out_dir) / "cl_stakes.json"
    path.unlink(missing_ok=True)
    if result.tracked is None or fixtures.empty:
        return
    places, champions = result.tracked["places"], result.tracked["champions"]
    events = {"top8": places < 8, "top24": places < 24, "title": champions[:, None] == np.arange(len(teams))}
    write_stakes(path, fixtures, event_stakes(result.tracked["outcomes"], events, teams),
                 {"competition": "CL", "season": season, "as_of": origin.isoformat(), "n_sim": n_sim, "metrics": list(events)})


def save_club_ratings(inputs, model, out_dir, *, origin):
    """Rate every club with domestic results in the past year on one European scale.

    `rating` is the share of points a club would take off the average of those clubs (an average
    European top-flight side) on a neutral pitch, so leagues compare through the joint model's
    league offsets. `league_rating` is the same share against the club's own league average.
    """
    from champions_league.strengths import EUROPEAN_COMPETITIONS
    from standing_prediction.club_ratings import club_ratings

    dates = pd.to_datetime(inputs.history["utcDate"], utc=True)
    recent = inputs.history[~inputs.history["competition"].isin(EUROPEAN_COMPETITIONS)
                            & dates.lt(origin) & dates.ge(origin - pd.Timedelta(days=365))]
    clubs = sorted((set(recent["homeTeam"]) | set(recent["awayTeam"])) & set(model.european.team_index))
    ratings = club_ratings(model.european, clubs)
    ratings.insert(1, "league", ratings["team"].map(inputs.team_leagues))
    within = {}
    for _, members in ratings.groupby("league")["team"]:
        within.update(club_ratings(model.european, members.tolist()).set_index("team")["rating"])
    ratings["league_rating"] = ratings["team"].map(within)
    ratings.to_csv(Path(out_dir) / "cl_club_ratings.csv", index=False, float_format="%.4f")
    return ratings


# `cl_matchup_params.json`: the joint model's parameters for what-if matchups; reference cases come from the
# tournament's own `MatchupCache`, so the site can check its port against them.
def save_matchup_params(model, teams, out_dir, *, origin, generated_at):
    from champions_league.strengths import RATE_BOUNDS
    from champions_league.tournament import MatchupCache
    from standing_prediction.matchups import matchup_params, single_reference, write_matchup_params

    params = matchup_params(model.european, model.elo, DEFAULT_WEIGHTS, teams=model.european.teams,
                            generated_at=generated_at, as_of=origin.isoformat(), rate_bounds=RATE_BOUNDS)
    t1, t2, t3, t4 = teams[:4]
    cache = MatchupCache([t1, t2, t3, t4], model)
    params["reference"] = [
        single_reference(model, lambda h, a, neutral=neutral: model.elo_probs(h, a, neutral=neutral), DEFAULT_WEIGHTS,
                         home, away, neutral=neutral)
        for home, away, neutral in ((t1, t2, False), (t1, t2, True), (t3, t4, False))
    ] + [
        {"kind": "two_legs", "team1": t1, "team2": t2, "second_home": t2, "first_leg": None,
         "p": cache.tie_probability(t1, t2, home_second_leg=t2)},
        {"kind": "two_legs", "team1": t3, "team2": t4, "second_home": t4, "first_leg": [2, 1],
         "p": cache.tie_probability(t3, t4, rows=[{"homeTeam": t3, "awayTeam": t4, "status": "FINISHED",
                                                   "homeGoals": 2, "awayGoals": 1}])},
        {"kind": "final", "team1": t1, "team2": t3, "p": cache.tie_probability(t1, t3, final=True)},
    ]
    write_matchup_params(Path(out_dir) / "cl_matchup_params.json", params)


def save_match_forecasts(inputs, model, out_dir, *, origin, season, offset_ridge=DEFAULT_OFFSET_RIDGE, market=None):
    """Every known UCL fixture's 90-minute forecast, with played matches forecast as of their match day."""
    from champions_league.match_forecasts import match_forecasts
    from standing_prediction.match_forecasts import write_match_forecasts
    from standing_prediction.predict_positions import PLAYED_FORECAST_RULE

    records = match_forecasts(inputs, model, origin=origin, offset_ridge=offset_ridge, market=market)
    write_match_forecasts(out_dir / "cl_match_forecasts.json", records, {
        "competition": "CL", "season": season, "generated_at": origin.isoformat(), "weights": DEFAULT_WEIGHTS,
        "frequency_baseline": inputs.metadata.get("frequency_baseline"),
        "xg_weight": DEFAULT_XG_WEIGHT, "xg_scale": DEFAULT_XG_SCALE, "odds": False, "weight_calibration_version": CALIBRATION_VERSION,
        "played_forecast_rule": PLAYED_FORECAST_RULE, "score_rule": "Scores and forecasts cover 90 minutes.",
        "display_names": inputs.metadata["display_names"],
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description="Forecast Champions League standings and the knockout bracket.")
    parser.add_argument("--season", type=int, help="Season start year; defaults to the current July-based season.")
    parser.add_argument("--as-of", help="UTC forecast origin (ISO timestamp); all results must precede it.")
    parser.add_argument("--n-sim", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out-dir", type=Path, default=Path("out"))
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--odds-snapshot", type=Path, help="Optional timestamped fixture odds CSV; default is no odds.")
    parser.add_argument("--odds-archive", type=Path, default=Path("data/odds"),
                        help="Daily odds archive whose Champions League prices inform the strengths (default: data/odds).")
    parser.add_argument("--no-market", action="store_true", help="Fit strengths from results only, ignoring the odds archive.")
    parser.add_argument("--no-match-forecasts", action="store_true", help="Skip the per-fixture forecasts (they refit at every match day).")
    parser.add_argument("--no-sensitivity", action="store_true", help="Skip the league-offset shrinkage sensitivity reruns.")
    parser.add_argument("--evaluate", action="store_true", help="Replay 2024/25 and 2025/26 origins and compare international match forecasts.")
    parser.add_argument("--european-history", choices=EUROPEAN_HISTORY_OPTIONS, default=DEFAULT_EUROPEAN_HISTORY,
                        help="EL/ECL evidence: none, openfootball 2024/25 only, or both (adds ESPN 2025/26 onward); default: %(default)s.")
    args = parser.parse_args(argv)
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if args.evaluate:
        from champions_league.evaluate import evaluate
        evaluate(n_sim=args.n_sim, seed=args.seed, out_dir=args.out_dir, cache=not args.no_cache,
                 european_history=args.european_history)
        return
    result = run_forecast(season=args.season, as_of=args.as_of, n_sim=args.n_sim, seed=args.seed,
                          out_dir=args.out_dir, cache=not args.no_cache, odds_snapshot=args.odds_snapshot,
                          odds_archive=None if args.no_market else args.odds_archive,
                          european_history=args.european_history,
                          match_forecasts=not args.no_match_forecasts, sensitivity=not args.no_sensitivity)
    favorite = result.summary["title_pct"].idxmax()
    names = result.metadata["data"].get("display_names", {})
    print(f"Title favorite: {names.get(favorite, favorite)} ({result.summary.loc[favorite, 'title_pct']:.2f}%).")
    print(f"Report: {(args.out_dir / 'cl_forecast.html').resolve()}")


if __name__ == "__main__":
    main()
