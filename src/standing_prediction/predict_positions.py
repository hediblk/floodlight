from __future__ import annotations

import argparse
from dataclasses import dataclass
from html import escape
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv

from standing_prediction.data import (
    RESULT_DELAY, FootballDataClient, fetch_matches, fetch_standings, fill_lagging_results,
    load_fixture_overrides, resolve_fixture_statuses, rewind_season, validate_schedule,
)
from standing_prediction.defaults import (
    CALIBRATION_VERSION, DEFAULT_FIT, DEFAULT_WEIGHTS, DEFAULT_XG_SCALE, DEFAULT_XG_WEIGHT,
    GOAL_SHAPE_ARTIFACT, LEAGUES,
)
from standing_prediction.dixon_coles import blend_probabilities, fit_dixon_coles, outcome_probs_from_matrix
from standing_prediction.elo import fit_elo
from standing_prediction.match_forecasts import (
    forecast_played, match_records, matchup_params, score_fixtures, single_reference,
    write_match_forecasts, write_matchup_params,
)
from standing_prediction.odds import (
    COMPETITION_TO_FOOTBALL_DATA_UK_LEAGUE, fetch_football_data_uk_matches,
    fetch_the_odds_api_h2h_probs, match_odds,
)
from standing_prediction.scorecard import frequency_baseline
from standing_prediction.simulate import (
    FixtureSimulationSpec, fixture_stakes, simulate_season_scores, stakes_payload,
    upcoming_fixtures, write_stakes,
)
from standing_prediction.utils import normalize_team
from standing_prediction.xg import (
    ESPN_XG_COLUMNS, XG_COLUMNS, XG_PROVIDERS, _same_club, blend_xg_strengths,
    fetch_espn_xg, fit_xg_strengths, load_season_xg,
)

LOG = logging.getLogger(__name__)
DEFAULT_FIXTURE_OVERRIDES = "fixture_overrides.csv"
COMPETITION_TO_THE_ODDS_API_SPORT = {code: info["odds"] for code, info in LEAGUES.items()}
MATCH_FORECAST_COLUMNS = ["id", "utcDate", "matchday", "status", "reported_status", "homeTeam", "awayTeam",
                          "homeTeamId", "awayTeamId", "homeGoals", "awayGoals", "understat_id", "xg_source", *XG_COLUMNS, *ESPN_XG_COLUMNS]
PLAYED_FORECAST_RULE = "Played matches are forecast from models fitted at 00:00 UTC on match day, using only earlier results."
_YLGNBU = np.array([[255, 255, 217], [237, 248, 177], [199, 233, 180], [127, 205, 187],
                    [65, 182, 196], [29, 145, 192], [34, 94, 168], [37, 52, 148], [8, 29, 88]], dtype=float)


@dataclass
class Forecast:
    probabilities: pd.DataFrame
    summary: pd.DataFrame
    standings: pd.DataFrame
    metadata: dict
    matches: pd.DataFrame | None = None
    match_forecasts: dict | None = None
    matchup_params: dict | None = None
    stakes: dict | None = None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Predict final league positions from a dated season snapshot.")
    parser.add_argument("--competition", default="PD", choices=list(COMPETITION_TO_THE_ODDS_API_SPORT))
    parser.add_argument("--season", type=int)
    parser.add_argument("--as-of")
    parser.add_argument("--n-sim", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--max-goals", type=int, default=10)
    parser.add_argument("--xi", type=float, default=DEFAULT_FIT["xi"])
    parser.add_argument("--lambda-reg", type=float, default=DEFAULT_FIT["lambda_reg"])
    parser.add_argument("--prior-seasons", type=int, default=DEFAULT_FIT["prior_seasons"])
    parser.add_argument("--use-odds", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--odds-provider", choices=["the_odds_api", "none"], default="the_odds_api")
    parser.add_argument("--odds-days", type=int, default=180)
    parser.add_argument("--odds-snapshot", type=Path)
    parser.add_argument("--out-dir", type=Path, default=Path("out"))
    parser.add_argument("--weights")
    parser.add_argument("--xg-weight", type=float, default=DEFAULT_XG_WEIGHT)
    parser.add_argument("--xg-scale", type=float, default=DEFAULT_XG_SCALE)
    parser.add_argument("--cache", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--fixture-overrides", type=Path, default=Path(DEFAULT_FIXTURE_OVERRIDES))
    parser.add_argument("--strict-fixtures", action="store_true")
    parser.add_argument("--match-forecasts", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    load_dotenv()
    options = vars(args)
    options["weights"] = _parse_weights(options["weights"]) if options["weights"] else None
    result = run_prediction(**options)
    print(result.summary.to_string(float_format=lambda x: f"{x:.2f}"))
    print(f"Wrote forecast files to {args.out_dir}")
    return 0


def load_season_results(client, competition, season, *, cache=True, xg=False):
    league = COMPETITION_TO_FOOTBALL_DATA_UK_LEAGUE.get(competition)
    matches = None
    if league:
        try:
            matches = fetch_football_data_uk_matches(league_code=league, season_start_year=season, use_cache=cache)
        except (ValueError, OSError, RuntimeError) as exc:
            LOG.warning("Historical CSV unavailable for season %s (%s).", season, type(exc).__name__)
    if matches is None:
        if client is None:
            raise ValueError(f"Cannot load season {season}; no football-data.org client is configured.")
        matches = fetch_matches(client, competition=competition, season=season, status="FINISHED")
    return load_season_xg(matches, competition=competition, season=season, cache=cache) if xg else matches


def load_history(client, competition, season, teams, *, prior_seasons=2, cache=True, xg=False, frequency=False):
    frames, loaded, coverage = [], [], {}
    names = {normalize_team(team): team for team in teams}
    for year in range(season - prior_seasons, season):
        try:
            matches = load_season_results(client, competition, year, cache=cache, xg=xg).copy()
        except (ValueError, OSError, RuntimeError) as exc:
            LOG.warning("Prior season %s unavailable (%s); continuing with available history.", year, type(exc).__name__)
            continue
        if "xg_coverage" in matches.attrs:
            coverage[year] = matches.attrs["xg_coverage"]
        for col in ("homeTeam", "awayTeam"):
            matches[col] = matches[col].map(lambda t: names.get(normalize_team(t), t))
        frames.append(matches)
        loaded.append(year)
    history = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    history.attrs["seasons"], history.attrs["xg_coverage"] = loaded, coverage
    if frequency:
        baseline_frames = dict(zip(loaded, frames))
        for year in range(season - 5, season):
            if year not in baseline_frames:
                try:
                    baseline_frames[year] = load_season_results(client, competition, year, cache=cache)
                except (ValueError, OSError, RuntimeError) as exc:
                    LOG.warning("Frequency baseline season %s unavailable (%s).", year, type(exc).__name__)
        history.attrs["frequency_baseline"] = frequency_baseline(baseline_frames, season)
    return history


def fit_model_components(finished, *, teams, history=None, reference_date=None, xi=DEFAULT_FIT["xi"],
                         lambda_reg=DEFAULT_FIT["lambda_reg"], xg=False):
    frames = [f for f in (history, finished) if f is not None and not f.empty]
    if not frames:
        raise ValueError("No results available: load prior seasons before forecasting an unplayed season.")
    matches = pd.concat(frames, ignore_index=True)
    matches["utcDate"] = pd.to_datetime(matches["utcDate"], utc=True)
    if reference_date is not None:
        matches = matches[matches["utcDate"] < pd.to_datetime(reference_date, utc=True)]
    matches = matches.drop_duplicates(["utcDate", "homeTeam", "awayTeam"])
    dc = fit_dixon_coles(matches, teams=teams, reference_date=reference_date, xi=xi, lambda_reg=lambda_reg)
    elo = fit_elo(matches, teams=teams, reference_date=reference_date)
    xg_strengths = fit_xg_strengths(matches, reference_date=reference_date, xi=xi, lambda_reg=lambda_reg) if xg else None
    return dc, elo, xg_strengths


def fit_prediction_models(finished, *, teams, history=None, reference_date=None, xi=DEFAULT_FIT["xi"],
                          lambda_reg=DEFAULT_FIT["lambda_reg"],
                          xg_weight=DEFAULT_XG_WEIGHT, xg_scale=DEFAULT_XG_SCALE):
    dc, elo, xg_strengths = fit_model_components(
        finished, teams=teams, history=history, reference_date=reference_date,
        xi=xi, lambda_reg=lambda_reg, xg=xg_weight > 0)
    return blend_xg_strengths(dc, xg_strengths, xg_weight, xg_scale), elo


def run_prediction(*, competition="PD", season=None, n_sim=10000, seed=7, max_goals=10,
                   xi=DEFAULT_FIT["xi"], lambda_reg=DEFAULT_FIT["lambda_reg"], prior_seasons=DEFAULT_FIT["prior_seasons"],
                   use_odds=True, odds_provider="the_odds_api", odds_days=180, odds_snapshot=None,
                   out_dir=Path("out"), weights=None, cache=True, client=None,
                   xg_weight=DEFAULT_XG_WEIGHT, xg_scale=DEFAULT_XG_SCALE,
                   fixture_overrides=DEFAULT_FIXTURE_OVERRIDES, strict_fixtures=False,
                   match_forecasts=True, as_of=None, write_files=True):
    now = pd.Timestamp.now(tz="UTC")
    origin = now if as_of is None else pd.to_datetime(as_of, utc=True)
    if origin > now:
        raise ValueError("as_of cannot be in the future.")
    season = _guess_season_start_year(origin) if season is None else season
    client = client or FootballDataClient(use_cache=cache)
    standings = fetch_standings(client, competition=competition, season=season).sort_values("position").reset_index(drop=True)
    matches = fetch_matches(client, competition=competition, season=season, status=None)
    matches, fixture_adjustments = resolve_fixture_statuses(matches, load_fixture_overrides(fixture_overrides, competition, season), strict=strict_fixtures)
    matches, filled = fill_lagging_results(matches, standings, lambda: _espn_results(competition, matches, cache))
    fixture_adjustments += filled
    remaining = validate_schedule(matches, standings)
    point_adjustments = {}
    if as_of is not None:
        matches, standings, point_adjustments = rewind_season(matches, standings, origin, competition=competition)
        fixture_adjustments = [n for n in fixture_adjustments if n["kickoff"] and pd.Timestamp(n["kickoff"]) + RESULT_DELAY <= origin]
        remaining = validate_schedule(matches, standings)
    finished = load_season_xg(matches[matches["status"] == "FINISHED"].copy(), competition=competition, season=season, cache=cache)
    xg_coverage = {season: finished.attrs.get("xg_coverage")}
    matches[XG_COLUMNS] = finished[XG_COLUMNS]
    for col in ("understat_id", "xg_source", *ESPN_XG_COLUMNS):
        if col in finished:
            matches[col] = finished[col]
    teams = standings["team"].tolist()
    history, odds, lookup, current_models, tracked, details = pd.DataFrame(), None, {}, None, [], None
    cutoff = origin
    if remaining.empty:
        counts = pd.DataFrame(0, index=teams, columns=range(1, len(teams) + 1))
        for row in standings.itertuples():
            counts.loc[row.team, int(row.position)] = n_sim
        points = np.broadcast_to(standings["points"].to_numpy(), (n_sim, len(teams))).copy()
        LOG.info("Season is complete; using the official final standings.")
    else:
        history = load_history(client, competition, season, teams, prior_seasons=prior_seasons, cache=cache,
                               xg=xg_weight > 0, frequency=match_forecasts)
        xg_coverage.update(history.attrs.get("xg_coverage", {}))
        if use_odds:
            odds = pd.read_csv(odds_snapshot) if odds_snapshot is not None else (_load_odds(competition=competition, days=odds_days) if odds_provider != "none" else None)
        cutoff = pd.Timestamp.now(tz="UTC") if as_of is None else origin
        dc, elo = fit_prediction_models(finished, teams=teams, history=history, reference_date=cutoff, xi=xi,
                                        lambda_reg=lambda_reg, xg_weight=xg_weight, xg_scale=xg_scale)
        current_models = dc, elo
        lookup = match_odds(remaining, odds, as_of=cutoff) if odds is not None else {}
        LOG.info("Odds coverage: %s/%s remaining fixtures.", len(lookup), len(remaining))
        specs = build_fixture_specs(remaining, dc=dc, elo=elo, odds=odds, as_of=cutoff,
                                    max_goals=max_goals, weights=weights or DEFAULT_WEIGHTS)
        tracked = upcoming_fixtures(remaining, cutoff)
        counts, points, details = simulate_season_scores(specs, standings, n_sim=n_sim, seed=seed,
                                                         played_matches=finished, competition=competition, track=tracked)
    probabilities = counts / n_sim * 100
    summary = forecast_summary(probabilities, points)
    model_weights = weights or DEFAULT_WEIGHTS
    metadata = {
        "competition": competition, "season": season, "generated_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "as_of": cutoff.isoformat(), "rewound": as_of is not None,
        "data_cutoff": finished["utcDate"].max().isoformat() if not finished.empty else None,
        "finished_fixtures": len(finished), "remaining_fixtures": len(remaining), "completed": remaining.empty,
        "fixture_adjustments": fixture_adjustments, "point_adjustments": point_adjustments,
        "odds_matched": len(lookup), "odds_requested": bool(use_odds),
        "odds_provider": "snapshot" if odds_snapshot else odds_provider if use_odds else "none",
        "prior_seasons": history.attrs.get("seasons", []), "n_sim": n_sim, "seed": seed,
        "max_goals": max_goals, "xi": xi, "lambda_reg": lambda_reg, "weights": model_weights,
        "weight_calibration_version": CALIBRATION_VERSION, "goal_shape_version": GOAL_SHAPE_ARTIFACT.get("version"),
        "global_defaults_overridden": bool(
            (weights is not None and weights != DEFAULT_WEIGHTS) or xg_weight != DEFAULT_XG_WEIGHT
            or xg_scale != DEFAULT_XG_SCALE or xi != DEFAULT_FIT["xi"]
            or lambda_reg != DEFAULT_FIT["lambda_reg"] or prior_seasons != DEFAULT_FIT["prior_seasons"]),
        "xg_weight": xg_weight, "xg_scale": xg_scale, "xg_provider": XG_PROVIDERS, "xg_coverage": xg_coverage,
        "tiebreak_fallback": "Random ordering only after modeled sporting criteria; fair-play and playoff matches are not modeled.",
        "uncertainty": "Point intervals reflect simulated match results, conditional on fitted team strengths.",
    }
    params_data = None
    if current_models is not None:
        dc, elo = current_models
        params_data = matchup_params(dc, elo, model_weights, teams=teams, generated_at=metadata["generated_at"],
                                     as_of=cutoff.isoformat(), max_goals=max_goals)
        params_data["reference"] = [single_reference(dc, elo.predict_probs, model_weights, h, a, max_goals=max_goals)
                                    for h, a in zip(teams[0:4:2], teams[1:4:2])]
    stakes_data = None
    if details is not None:
        stakes_data = stakes_payload(
            remaining.iloc[tracked], fixture_stakes(details["outcomes"], details["places"], teams, top=4, releg_from=len(teams) - 2),
            {"competition": competition, "season": season, "as_of": cutoff.isoformat(), "n_sim": n_sim, "top": 4, "releg_from": len(teams) - 2})
    mf_payload = None
    if match_forecasts:
        if remaining.empty:
            history = load_history(client, competition, season, teams, prior_seasons=prior_seasons, cache=cache,
                                   xg=xg_weight > 0, frequency=match_forecasts)
        records = season_match_forecasts(
            matches, teams=teams, history=history, current_models=current_models, cutoff=cutoff,
            weights=model_weights, odds=odds, max_goals=max_goals, xi=xi, lambda_reg=lambda_reg,
            xg_weight=xg_weight, xg_scale=xg_scale)
        mf_payload = {
            "competition": competition, "season": season, "generated_at": cutoff.isoformat(),
            "frequency_baseline": history.attrs.get("frequency_baseline"), "weights": model_weights,
            "xg_weight": xg_weight, "xg_scale": xg_scale, "weight_calibration_version": CALIBRATION_VERSION,
            "played_forecast_rule": PLAYED_FORECAST_RULE, "matches": records,
        }
    result = Forecast(probabilities, summary, standings, metadata, matches=matches,
                      match_forecasts=mf_payload, matchup_params=params_data, stakes=stakes_data)
    if write_files:
        out_dir = Path(out_dir)
        prefix = competition.lower()
        write_forecast(result, out_dir)
        for suffix, payload, writer in (
            ("matchup_params.json", params_data, write_matchup_params),
            ("stakes.json", stakes_data, lambda p, d: Path(p).write_text(json.dumps(d, ensure_ascii=False, allow_nan=False) + "\n")),
            ("match_forecasts.json", mf_payload, lambda p, d: write_match_forecasts(p, d["matches"], {k: v for k, v in d.items() if k != "matches"})),
        ):
            path = out_dir / f"{prefix}_{suffix}"
            path.unlink(missing_ok=True)
            if payload is not None:
                writer(path, payload)
        matches.to_csv(out_dir / f"{prefix}_matches_snapshot.csv", index=False)
        standings.to_csv(out_dir / f"{prefix}_standings_snapshot.csv", index=False)
        odds_path = out_dir / f"{prefix}_odds_snapshot.csv"
        if odds is not None and not odds.empty:
            odds.to_csv(odds_path, index=False)
        else:
            odds_path.unlink(missing_ok=True)
    return result


def forecast_summary(probabilities, points):
    p = probabilities / 100
    n_teams = len(p)
    summary = pd.DataFrame(index=p.index)
    summary["expected_position"] = p.mul(np.arange(1, n_teams + 1), axis=1).sum(axis=1)
    summary["expected_points"] = points.mean(axis=0)
    summary["points_p10"] = np.quantile(points, 0.1, axis=0)
    summary["points_p90"] = np.quantile(points, 0.9, axis=0)
    events = {"title_pct": p.iloc[:, 0], "top_four_pct": p.iloc[:, :min(4, n_teams)].sum(axis=1),
              "bottom_three_pct": p.iloc[:, max(0, n_teams - 3):].sum(axis=1)}
    for name, event in events.items():
        event = event.clip(0, 1)
        summary[name] = 100 * event
        summary[name.replace("_pct", "_mc_se_pp")] = 100 * np.sqrt(event * (1 - event) / len(points))
    return summary.round(4)


def write_forecast(result, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = result.metadata["competition"].lower()
    result.probabilities.to_csv(out_dir / f"{prefix}_position_probs.csv", float_format="%.4f")
    result.summary.to_csv(out_dir / f"{prefix}_summary.csv", float_format="%.4f")
    (out_dir / f"{prefix}_metadata.json").write_text(json.dumps(result.metadata, indent=2) + "\n")
    _write_html(result.probabilities, standings=result.standings, path=out_dir / f"{prefix}_position_probs.html",
                summary=result.summary, metadata=result.metadata)


def build_fixture_specs(remaining, *, dc, elo, odds, max_goals, weights, as_of=None):
    home_g, away_g = np.meshgrid(np.arange(max_goals + 1), np.arange(max_goals + 1), indexing="ij")
    scorelines = np.column_stack([home_g.ravel(), away_g.ravel()])
    masks = [scorelines[:, 0] > scorelines[:, 1], scorelines[:, 0] == scorelines[:, 1], scorelines[:, 0] < scorelines[:, 1]]
    lookup = match_odds(remaining, odds, as_of=as_of) if odds is not None else {}
    specs = []
    for row in remaining.itertuples():
        home, away = str(row.homeTeam), str(row.awayTeam)
        _, matrix = dc.score_matrix(home, away, max_goals=max_goals)
        p = blend_probabilities(outcome_probs_from_matrix(matrix), p_elo=elo.predict_probs(home, away),
                                p_odds=lookup.get((home, away)), weights=weights)
        flat = matrix.reshape(-1)
        specs.append(FixtureSimulationSpec(home, away, *p, scorelines, tuple((flat * m) / (flat * m).sum() for m in masks)))
    return specs


def fixture_forecasts(fixtures, *, dc, elo, forecast_at, weights, odds=None, max_goals=10):
    return score_fixtures(fixtures, model=dc, elo_fn=elo.predict_probs, forecast_at=forecast_at,
                          weights=weights, odds=odds, max_goals=max_goals)


def season_match_forecasts(matches, *, teams, history, current_models, cutoff, weights, odds=None, max_goals=10, **fit_options):
    played = matches[matches["status"].eq("FINISHED")]
    upcoming = matches[~matches["status"].eq("FINISHED")]
    forecasts = {}
    if current_models is not None and not upcoming.empty:
        dc, elo = current_models
        forecasts.update(zip(upcoming.index, fixture_forecasts(upcoming, dc=dc, elo=elo, forecast_at=cutoff,
                                                               weights=weights, odds=odds, max_goals=max_goals)))

    def fit(origin):
        try:
            return fit_prediction_models(played, teams=teams, history=history, reference_date=origin, **fit_options)
        except ValueError:
            return None

    forecasts.update(forecast_played(played, fit, lambda m, f, o: fixture_forecasts(
        f, dc=m[0], elo=m[1], forecast_at=o, weights=weights, odds=odds, max_goals=max_goals)))
    return match_records(matches, forecasts, MATCH_FORECAST_COLUMNS)


def _parse_weights(spec):
    weights = dict(part.strip().split("=", 1) for part in spec.split(",") if part.strip())
    return {key: float(weights.get(key, 0.0)) for key in DEFAULT_WEIGHTS}


def _espn_results(competition, matches, cache):
    kickoffs = pd.to_datetime(matches["utcDate"], utc=True, errors="coerce")
    pending = matches.assign(kickoff=kickoffs)[~matches["status"].eq("FINISHED") & kickoffs.lt(pd.Timestamp.now(tz="UTC"))]
    try:
        espn = fetch_espn_xg(competition=competition, dates=pending["kickoff"], use_cache=cache)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        LOG.warning("ESPN results unavailable (%s); lagging fixtures stay unplayed.", type(exc).__name__)
        return None
    for i, row in espn.iterrows():
        near = pending[(pending["kickoff"] - row["utcDate"]).abs().le(pd.Timedelta(hours=3))
                       & np.array([_same_club(h, row["homeTeam"]) or _same_club(a, row["awayTeam"])
                                   for h, a in zip(pending["homeTeam"], pending["awayTeam"])], bool)]
        if len(near) == 1:
            espn.loc[i, ["homeTeam", "awayTeam"]] = near[["homeTeam", "awayTeam"]].iloc[0].to_numpy()
    return espn


def _load_odds(*, competition, days):
    try:
        return fetch_the_odds_api_h2h_probs(sport_key=COMPETITION_TO_THE_ODDS_API_SPORT[competition], days=days)
    except (ValueError, OSError, RuntimeError) as exc:
        LOG.warning("Odds unavailable (%s); using team models. Check provider configuration and quota.", type(exc).__name__)
        return None


def _cell_style(value):
    if value == 0:
        return "background-color:#fff;color:#64748b"
    t = float(np.clip((value / 100.0) ** 0.4, 0.0, 1.0)) * (len(_YLGNBU) - 1)
    i = min(int(t), len(_YLGNBU) - 2)
    r, g, b = (int(round(c)) for c in _YLGNBU[i] + (t - i) * (_YLGNBU[i + 1] - _YLGNBU[i]))
    fg = "#f1f1f1" if (0.299 * r + 0.587 * g + 0.114 * b) < 128 else "#000"
    return f"background-color:rgb({r},{g},{b});color:{fg}"


def _probs_html(probs, *, headers=True):
    if len(probs) > 1:
        pos = probs.columns.to_numpy(dtype=float)
        order = pd.DataFrame({"m": probs.idxmax(axis=1).astype(float), "e": probs.mul(pos, axis=1).sum(axis=1) / 100}
                             ).sort_values(["m", "e"], kind="stable").index
        probs = probs.loc[order]
    head = f"<thead><tr><th></th>{''.join(f'<th>{escape(str(c))}</th>' for c in probs.columns)}</tr></thead>" if headers else ""
    rows = []
    for team, vals in probs.iterrows():
        label = f"<th>{escape(str(team))}</th>" if headers else ""
        cells = "".join(f'<td style="{_cell_style(float(v))}">{float(v):.2f}%</td>' for v in vals)
        rows.append(f"<tr>{label}{cells}</tr>")
    return f"<table>{head}<tbody>{''.join(rows)}</tbody></table>"


def _write_html(probs, *, standings, path, summary, metadata):
    probs = probs.reindex(standings["team"])
    season = metadata["season"]
    title = f"{LEAGUES[metadata['competition']]['name']} {season}/{str(season + 1)[-2:]} — final-position forecast"
    fmt_dt = lambda v: pd.to_datetime(v, utc=True).strftime("%Y-%m-%d %H:%M UTC") if v else "no completed matches"
    details = f"Generated {fmt_dt(metadata['generated_at'])} · Results through {fmt_dt(metadata['data_cutoff'])} · {metadata['n_sim']:,} simulations"
    coverage = f"Odds: {metadata['odds_matched']}/{metadata['remaining_fixtures']} remaining fixtures. Top four and bottom three describe table positions; qualification/playoff rules can differ."
    shown = pd.DataFrame({
        "Title": summary["title_pct"].map("{:.1f}%".format),
        "Top four": summary["top_four_pct"].map("{:.1f}%".format),
        "Bottom three": summary["bottom_three_pct"].map("{:.1f}%".format),
        "Avg. position": summary["expected_position"], "Avg. points": summary["expected_points"],
        "Points: 80% range": [f"{lo:.0f}–{hi:.0f}" for lo, hi in zip(summary["points_p10"], summary["points_p90"])],
    }, index=summary.index)
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)}</title><style>body{{font:15px system-ui,sans-serif;margin:32px;color:#18332a;background:#f8faf8}}'
            f'h1{{font-size:26px}}table{{border-collapse:collapse;background:white}}th,td{{padding:8px;border-bottom:1px solid #ddd;text-align:right;white-space:nowrap}}'
            f'th:first-child{{text-align:left}}.scroll{{overflow:auto;margin:20px 0}}p{{max-width:1000px;line-height:1.5}}</style></head><body>'
            f'<h1>{escape(title)}</h1><div class="scroll">{_probs_html(probs)}</div>'
            f'<p>Probability color scale: continuous, with more detail at low probabilities. Exact zeros are white.</p>'
            f'<div class="scroll">{_probs_html(pd.DataFrame([[0, 0.1, 0.5, 1, 2, 5, 10, 20, 50, 100]]), headers=False)}</div>'
            f'<p>{escape(details)}</p><p>{escape(coverage)}</p><div class="scroll">{shown.to_html(float_format=lambda v: f"{v:.2f}")}</div>'
            f'<p>Point intervals cover the 10th–90th simulated percentiles. The summary CSV includes Monte Carlo standard errors in percentage points; they measure simulation sampling error, not model error.</p>'
            f'<p>{escape(metadata["uncertainty"])}</p><p>{escape(metadata["tiebreak_fallback"])}</p></body></html>')
    Path(path).write_text(html, encoding="utf-8")


def _guess_season_start_year(today=None):
    today = pd.Timestamp.now(tz="UTC") if today is None else today
    return today.year if today.month >= 7 else today.year - 1


if __name__ == "__main__":
    raise SystemExit(main())
