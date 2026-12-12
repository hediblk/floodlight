import argparse
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv

from champions_league.data import DEFAULT_EUROPEAN_HISTORY, EUROPEAN_HISTORY_OPTIONS, load_inputs, load_market_quotes
from champions_league.strengths import DEFAULT_OFFSET_RIDGE, EUROPEAN_COMPETITIONS, RATE_BOUNDS, fit_strengths
from champions_league.tournament import MatchupCache, _neutral, _score, _stage, simulate_tournament
from standing_prediction.defaults import CALIBRATION_VERSION, DEFAULT_FIT, DEFAULT_WEIGHTS, DEFAULT_XG_SCALE, DEFAULT_XG_WEIGHT, goal_map
from standing_prediction.dixon_coles import club_ratings
from standing_prediction.match_forecasts import (
    PLAYED_FORECAST_RULE, forecast_played, match_records, matchup_params, score_fixtures,
    single_reference, write_match_forecasts, write_matchup_params,
)
from standing_prediction.simulate import event_stakes, stakes_payload, upcoming_fixtures
from standing_prediction.utils import canonical_team, digest, normalize_team

UCL_FIXTURE_COLUMNS = ["id", "utcDate", "stage", "matchday", "status", "homeTeam", "awayTeam",
                       "homeTeamId", "awayTeamId", "homeGoals", "awayGoals", "duration", "neutral"]


def fixture_forecasts(model, fixtures, forecast_at, max_goals=10):
    return score_fixtures(fixtures, model=model, elo_fn=model.elo_probs, forecast_at=forecast_at,
                          weights=DEFAULT_WEIGHTS, max_goals=max_goals, goal_calibration=goal_map(model.shape)[1],
                          score_fn=_score, neutral_fn=_neutral)


def match_forecasts(inputs, model, *, origin, offset_ridge=DEFAULT_OFFSET_RIDGE, market=None):
    fixtures, teams = inputs.fixtures, inputs.standings["team"].tolist()
    played = fixtures[[_score(row) is not None for row in fixtures.to_dict("records")]]
    upcoming = fixtures.drop(index=played.index)
    forecasts = dict(zip(upcoming.index, fixture_forecasts(model, upcoming, origin)))
    xg_available_at = pd.to_datetime(inputs.history["utcDate"], utc=True).dt.normalize() + pd.Timedelta(days=1) if not played.empty else None

    def fit(day):
        history = inputs.history.copy()
        history.loc[xg_available_at >= day, [c for c in ("home_xg", "away_xg") if c in history]] = np.nan
        return fit_strengths(history, teams=teams, team_leagues=inputs.team_leagues, as_of=day, offset_ridge=offset_ridge, market=market)

    forecasts.update(forecast_played(played, fit, fixture_forecasts))
    return match_records(fixtures, forecasts, UCL_FIXTURE_COLUMNS)


def compute_club_ratings(inputs, model, *, origin):
    dates = pd.to_datetime(inputs.history["utcDate"], utc=True)
    recent = inputs.history[~inputs.history["competition"].isin(EUROPEAN_COMPETITIONS) & dates.lt(origin) & dates.ge(origin - pd.Timedelta(days=365))]
    clubs = sorted((set(recent["homeTeam"]) | set(recent["awayTeam"])) & set(model.european.team_index))
    ratings = club_ratings(model.european, clubs)
    ratings.insert(1, "league", ratings["team"].map(inputs.team_leagues))
    within = {}
    for _, members in ratings.groupby("league")["team"]:
        within.update(club_ratings(model.european, members.tolist()).set_index("team")["rating"])
    ratings["league_rating"] = ratings["team"].map(within)
    return ratings


def build_matchup_params(model, teams, *, origin, generated_at):
    params = matchup_params(model.european, model.elo, DEFAULT_WEIGHTS, teams=model.european.teams,
                            generated_at=generated_at, as_of=origin.isoformat(), rate_bounds=RATE_BOUNDS)
    t1, t2, t3, t4 = teams[:4]
    cache = MatchupCache([t1, t2, t3, t4], model)
    params["reference"] = [
        single_reference(model, lambda h, a, neutral=neutral: model.elo_probs(h, a, neutral=neutral), DEFAULT_WEIGHTS, h, a, neutral=neutral)
        for h, a, neutral in ((t1, t2, False), (t1, t2, True), (t3, t4, False))
    ] + [
        {"kind": "two_legs", "team1": t1, "team2": t2, "second_home": t2, "first_leg": None,
         "p": cache.tie_probability(t1, t2, home_second_leg=t2)},
        {"kind": "two_legs", "team1": t3, "team2": t4, "second_home": t4, "first_leg": [2, 1],
         "p": cache.tie_probability(t3, t4, rows=[{"homeTeam": t3, "awayTeam": t4, "status": "FINISHED", "homeGoals": 2, "awayGoals": 1}])},
        {"kind": "final", "team1": t1, "team2": t3, "p": cache.tie_probability(t1, t3, final=True)},
    ]
    return params


def next_round(fixtures, origin):
    league = fixtures.loc[fixtures["stage"].map(_stage).eq("league")]
    kickoff = pd.to_datetime(league["utcDate"], utc=True)
    unplayed = league.loc[kickoff.ge(origin).to_numpy() | np.array([_score(r) is None for r in league.to_dict("records")], bool)]
    return unplayed.iloc[upcoming_fixtures(unplayed, origin)] if len(unplayed) else unplayed


def run_forecast(*, season=None, as_of=None, n_sim=10000, seed=7, out_dir="out", cache=True,
                 odds_snapshot=None, inputs=None, offset_ridge=DEFAULT_OFFSET_RIDGE, sensitivity=True,
                 odds_archive=Path("data/odds"), match_forecasts_flag=True, client=None,
                 european_history=DEFAULT_EUROPEAN_HISTORY, coefficients=None, write_files=True,
                 match_forecasts=None):
    if match_forecasts is not None:
        match_forecasts_flag = match_forecasts
    if n_sim < 1:
        raise ValueError("n_sim must be positive.")
    origin = pd.Timestamp(as_of) if as_of is not None else pd.Timestamp.now(tz="UTC")
    origin = origin.tz_localize("UTC") if origin.tzinfo is None else origin.tz_convert("UTC")
    season = season if season is not None else origin.year - (origin.month < 7)
    inputs = inputs or load_inputs(season=season, as_of=origin, prior_seasons=DEFAULT_FIT["prior_seasons"],
                                   cache=cache, client=client, european_history=european_history)
    teams = inputs.standings["team"].tolist()
    market = load_market_quotes(season, inputs.team_leagues, fixtures=inputs.fixtures, archive=odds_archive) if odds_archive else None
    logging.info("Fitting %s dated results across %s leagues.", len(inputs.history), len(set(inputs.team_leagues.values())))
    model = fit_strengths(inputs.history, teams=teams, team_leagues=inputs.team_leagues, as_of=origin,
                          offset_ridge=offset_ridge, market=market)
    odds = pd.read_csv(odds_snapshot) if odds_snapshot else None
    if odds is not None:
        for side in ("home", "away"):
            src = f"{side}_team" if f"{side}_team" in odds else f"{side}_norm"
            if src in odds:
                odds[f"{side}_norm"] = odds[src].map(lambda n: normalize_team(canonical_team(n)))
    upcoming = next_round(inputs.fixtures, origin)
    result = simulate_tournament(inputs.fixtures, inputs.standings, model, n_sim=n_sim, seed=seed,
                                 season=season, odds=odds, as_of=origin, coefficients=coefficients,
                                 track=upcoming.index.tolist())
    result.metadata.update({
        "competition": "CL", "season": season, "as_of": origin.isoformat(),
        "data_start": pd.to_datetime(inputs.history["utcDate"], utc=True).min().isoformat() if not inputs.history.empty else None,
        "data_cutoff": pd.to_datetime(inputs.history["utcDate"], utc=True).max().isoformat() if not inputs.history.empty else None,
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(), "n_sim": n_sim, "seed": seed,
        "weight_calibration_version": CALIBRATION_VERSION, "goal_shape": model.shape,
        "goal_calibration_version": goal_map(model.shape)[0].get("version"), "weights": DEFAULT_WEIGHTS,
        "xg_weight": DEFAULT_XG_WEIGHT, "xg_scale": DEFAULT_XG_SCALE, "fit_settings": DEFAULT_FIT,
        "data": inputs.metadata, "strengths": model.metadata,
        "market_archive": str(odds_archive) if market is not None else None,
        "code_fingerprint": digest(b"".join(p.read_bytes() for p in sorted(Path(__file__).parent.glob("*.py"))))[:16],
    })
    sparse = set(model.metadata["graph"]["sparse_leagues"]) & {inputs.team_leagues[t] for t in teams}
    if sensitivity and sparse:
        title_sens = {str(offset_ridge): result.summary["title_pct"].to_dict()}
        for ridge in (offset_ridge / 4, offset_ridge * 4):
            alt = fit_strengths(inputs.history, teams=teams, team_leagues=inputs.team_leagues, as_of=origin, offset_ridge=ridge, market=market)
            fc = simulate_tournament(inputs.fixtures, inputs.standings, alt, n_sim=n_sim, seed=seed, season=season, odds=odds, as_of=origin, coefficients=coefficients)
            title_sens[str(ridge)] = fc.summary["title_pct"].to_dict()
        result.metadata["prior_sensitivity"] = {"sparse_leagues": sorted(sparse), "title_pct_by_offset_ridge": title_sens}
        alt_df = pd.DataFrame(title_sens)
        result.summary["prior_title_min_pct"], result.summary["prior_title_max_pct"] = alt_df.min(axis=1), alt_df.max(axis=1)

    mf_payload = None
    if match_forecasts_flag:
        records = globals()["match_forecasts"](inputs, model, origin=origin, offset_ridge=offset_ridge, market=market)
        mf_payload = {
            "competition": "CL", "season": season, "generated_at": origin.isoformat(), "weights": DEFAULT_WEIGHTS,
            "frequency_baseline": inputs.metadata.get("frequency_baseline"), "xg_weight": DEFAULT_XG_WEIGHT,
            "xg_scale": DEFAULT_XG_SCALE, "odds": False, "weight_calibration_version": CALIBRATION_VERSION,
            "played_forecast_rule": PLAYED_FORECAST_RULE, "score_rule": "Scores and forecasts cover 90 minutes.",
            "display_names": inputs.metadata["display_names"], "matches": records,
        }
    ratings_df = compute_club_ratings(inputs, model, origin=origin)
    params_data = build_matchup_params(model, teams, origin=origin, generated_at=result.metadata["generated_at"])
    stakes_data = None
    if result.tracked is not None and not upcoming.empty:
        places, champs = result.tracked["places"], result.tracked["champions"]
        events = {"top8": places < 8, "top24": places < 24, "title": champs[:, None] == np.arange(len(teams))}
        stakes_data = stakes_payload(upcoming, event_stakes(result.tracked["outcomes"], events, teams),
                                     {"competition": "CL", "season": season, "as_of": origin.isoformat(), "n_sim": n_sim, "metrics": list(events)})
    result.inputs, result.club_ratings, result.match_forecasts = inputs, ratings_df, mf_payload
    result.matchup_params, result.stakes = params_data, stakes_data

    if write_files:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        forecast_json = {
            "summary": result.summary.to_dict(orient="index"),
            "position_probabilities_pct": {t: {str(k): float(v) for k, v in row.items()}
                                           for t, row in result.probabilities.to_dict(orient="index").items()},
            "bracket": result.bracket,
        }
        (out_dir / "cl_forecast.json").write_text(json.dumps(forecast_json, indent=2) + "\n")
        (out_dir / "cl_metadata.json").write_text(json.dumps(result.metadata, indent=2, default=str) + "\n")
        mf_path = out_dir / "cl_match_forecasts.json"
        mf_path.unlink(missing_ok=True)
        if mf_payload is not None:
            write_match_forecasts(mf_path, mf_payload["matches"], {k: v for k, v in mf_payload.items() if k != "matches"})
        ratings_df.to_csv(out_dir / "cl_club_ratings.csv", index=False, float_format="%.4f")
        write_matchup_params(out_dir / "cl_matchup_params.json", params_data)
        stakes_path = out_dir / "cl_stakes.json"
        stakes_path.unlink(missing_ok=True)
        if stakes_data is not None:
            stakes_path.write_text(json.dumps(stakes_data, ensure_ascii=False, allow_nan=False) + "\n")
        inputs.fixtures.to_csv(out_dir / "cl_matches_snapshot.csv", index=False)
        inputs.standings.to_csv(out_dir / "cl_standings_snapshot.csv", index=False)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Forecast Champions League standings and the knockout bracket.")
    parser.add_argument("--season", type=int)
    parser.add_argument("--as-of")
    parser.add_argument("--n-sim", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out-dir", type=Path, default=Path("out"))
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--odds-snapshot", type=Path)
    parser.add_argument("--odds-archive", type=Path, default=Path("data/odds"))
    parser.add_argument("--no-market", action="store_true")
    parser.add_argument("--no-match-forecasts", action="store_true")
    parser.add_argument("--no-sensitivity", action="store_true")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--european-history", choices=EUROPEAN_HISTORY_OPTIONS, default=DEFAULT_EUROPEAN_HISTORY)
    args = parser.parse_args(argv)
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if args.evaluate:
        from champions_league.evaluate import evaluate
        evaluate(n_sim=args.n_sim, seed=args.seed, out_dir=args.out_dir, cache=not args.no_cache,
                 european_history=args.european_history)
        return
    result = run_forecast(season=args.season, as_of=args.as_of, n_sim=args.n_sim, seed=args.seed, out_dir=args.out_dir,
                          cache=not args.no_cache, odds_snapshot=args.odds_snapshot,
                          odds_archive=None if args.no_market else args.odds_archive,
                          european_history=args.european_history,
                          match_forecasts=not args.no_match_forecasts, sensitivity=not args.no_sensitivity)
    fav = result.summary["title_pct"].idxmax()
    names = result.metadata["data"].get("display_names", {})
    print(f"Title favorite: {names.get(fav, fav)} ({result.summary.loc[fav, 'title_pct']:.2f}%).")
    print(f"Wrote Champions League forecast files to {args.out_dir.resolve()}")


if __name__ == "__main__":
    main()
