import contextlib
from functools import wraps
import importlib.metadata
import inspect
import io
import json
from pathlib import Path
import platform
import socket
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import requests

from champions_league import cli as ucl_cli, strengths
from champions_league.data import UCLInputs
from standing_prediction import defaults, predict_positions as domestic
from standing_prediction.data import standings_from_matches
from standing_prediction.match_forecasts import scoreline_distribution
from standing_prediction.odds import match_odds
from standing_prediction.utils import digest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures" / "numerical"
SEED, N_SIM = 7, 10000
DEPENDENCIES = ("numpy", "pandas", "scipy")


def frame(rows):
    result = pd.DataFrame(rows)
    for col in ("utcDate", "available_at"):
        if col in result:
            result[col] = pd.to_datetime(result[col], utc=True)
    return result


def load_case(name):
    data = json.loads((FIXTURES / f"{name}.json").read_text())
    data["history"], data["fixtures"] = frame(data["history"]), frame(data["fixtures"])
    return data


def forbid_network(*args, **kwargs):
    pytest.fail("Numerical regressions must not access the network")


def cli_options(module, command):
    captured = {}
    fake = SimpleNamespace(summary=pd.DataFrame({"title_pct": [100]}, index=["A"]), metadata={"data": {}})
    with pytest.MonkeyPatch.context() as patch, contextlib.redirect_stdout(io.StringIO()):
        patch.setattr(module, "run_prediction" if module is domestic else "run_forecast",
                      lambda **kw: (captured.update(kw), fake)[1])
        patch.setattr(module, "load_dotenv", lambda: None)
        module.main(command)
    keys = ("n_sim", "seed", "max_goals", "xi", "lambda_reg", "prior_seasons", "use_odds", "weights",
            "xg_weight", "xg_scale", "odds_snapshot", "odds_archive", "match_forecasts", "sensitivity")
    return {k: str(v) if isinstance(v, Path) else v for k, v in captured.items() if k in keys}


def effective_configuration(name):
    pkg = Path(defaults.__file__).parent
    settings = {
        "calibration_version": defaults.CALIBRATION_VERSION,
        "calibration_sha256": digest(pkg / "calibrated_weights.json"),
        "goal_calibration_sha256": digest(pkg / "goal_market_calibration.json"),
        "goal_calibration": defaults.GOAL_CALIBRATION_ARTIFACT["markets"],
        "goal_shape_sha256": digest(pkg / "goal_shape.json"),
        "goal_shape": defaults.GOAL_SHAPE,
        "fit": defaults.DEFAULT_FIT, "weights": defaults.DEFAULT_WEIGHTS,
        "no_odds_weights": {k: defaults.DEFAULT_WEIGHTS[k] / (1 - defaults.DEFAULT_WEIGHTS["odds"]) for k in ("main", "elo")},
        "xg_weight": defaults.DEFAULT_XG_WEIGHT, "xg_scale": defaults.DEFAULT_XG_SCALE,
        "ucl": {"offset_ridge": strengths.DEFAULT_OFFSET_RIDGE, "club_ridge": strengths.DEFAULT_CLUB_RIDGE,
                "market_weight": strengths.DEFAULT_MARKET_WEIGHT, "shift_ridge": strengths.DEFAULT_SHIFT_RIDGE},
        "cli_domestic": cli_options(domestic, []), "cli_ucl": cli_options(ucl_cli, []),
    }
    from conftest import load_script
    site_build = load_script("build_site_data")
    dom_calls, ucl_calls = [], []
    stub = SimpleNamespace(metadata={}, match_forecasts=None)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(domestic, "run_prediction", lambda **kw: (dom_calls.append(kw), stub)[1])
        patch.setattr(ucl_cli, "run_forecast", lambda **kw: (ucl_calls.append(kw), stub)[1])
        site_build.run_refresh_forecasts(10000, pause=False)
    assert [c["competition"] for c in dom_calls] == [lg[1] for lg in site_build.LEAGUES]
    dom_base = {k: v for k, v in dom_calls[0].items() if k != "competition"}
    assert all({k: v for k, v in c.items() if k != "competition"} == dom_base for c in dom_calls)
    assert len(ucl_calls) == 1
    def bound_options(fn, kwargs, skip=()):
        bound = inspect.signature(fn).bind(**kwargs)
        bound.apply_defaults()
        return {k: str(v) if isinstance(v, Path) else v for k, v in bound.arguments.items() if k not in skip}

    settings["daily_domestic"] = bound_options(domestic.run_prediction, dom_calls[0], skip=("competition",))
    settings["daily_ucl"] = bound_options(ucl_cli.run_forecast, ucl_calls[0])
    if name == "ucl":
        del settings["goal_shape_sha256"]
        settings.update(goal_shape=defaults.POISSON, goal_calibration=defaults.POISSON_GOAL_CALIBRATION_ARTIFACT["markets"],
                        goal_calibration_sha256=digest(pkg / "goal_market_calibration_poisson.json"))
    for fn in (domestic.run_prediction, domestic.fit_prediction_models, ucl_cli.run_forecast, strengths.fit_strengths):
        settings[fn.__module__ + "." + fn.__name__] = {
            k: p.default for k, p in inspect.signature(fn).parameters.items()
            if k in ("xi", "lambda_reg", "prior_seasons", "xg_weight", "xg_scale",
                     "offset_ridge", "club_ridge", "market_weight", "shift_ridge")}
    return settings


def provenance(name):
    raw = json.loads((FIXTURES / f"{name}.json").read_text())
    return {"python": platform.python_version(), "platform": platform.platform(),
            "dependencies": {dep: importlib.metadata.version(dep) for dep in DEPENDENCIES},
            "input_sha256": digest(json.dumps(raw, sort_keys=True, separators=(",", ":"))),
            "seed": SEED, "n_sim": N_SIM}


def run_case(name, out_dir, patch):
    data = load_case(name)
    fixtures, history, teams = data["fixtures"], data["history"], data["teams"]
    table = standings_from_matches(fixtures, teams=teams)
    models = []
    patch.setattr(requests.sessions.Session, "request", forbid_network)
    patch.setattr(socket.socket, "connect", forbid_network)
    patch.setattr(socket, "create_connection", forbid_network)
    out_dir.mkdir(parents=True, exist_ok=True)
    if name == "domestic":
        orig = domestic.fit_prediction_models

        @wraps(orig)
        def fit(*args, **kwargs):
            m = orig(*args, **kwargs)
            if not models:
                models.append(m)
            return m

        patch.setattr(domestic, "fit_prediction_models", fit)
        patch.setattr(domestic, "fetch_matches", lambda *a, **kw: fixtures.copy())
        patch.setattr(domestic, "fetch_standings", lambda *a, **kw: table.copy())
        patch.setattr(domestic, "load_history", lambda *a, **kw: history.copy())
        patch.setattr(domestic, "load_season_xg", lambda matches, **kw: matches.copy())
        patch.setattr(domestic, "_write_html", lambda *a, **kw: None)
        odds_path = out_dir / "frozen_odds.csv"
        pd.DataFrame(data["odds"]).to_csv(odds_path, index=False)
        result = domestic.run_prediction(competition="PL", season=data["season"], as_of=data["origin"],
                                         n_sim=N_SIM, seed=SEED, out_dir=out_dir, odds_snapshot=odds_path, client=object())
        forecasts = json.loads((out_dir / "pl_match_forecasts.json").read_text())["matches"]
        model = models[0][0]
        fitting = {k: result.metadata[k] for k in ("xi", "lambda_reg", "weights", "xg_weight", "xg_scale", "odds_matched")}
        assert 0 < result.metadata["odds_matched"] < result.metadata["remaining_fixtures"]
    else:
        orig = strengths.fit_strengths

        @wraps(orig)
        def fit(*args, **kwargs):
            m = orig(*args, **kwargs)
            if not models:
                models.append(m)
            return m

        patch.setattr(ucl_cli, "fit_strengths", fit)
        patch.setattr(ucl_cli, "load_market_quotes", lambda *a, **kw: pd.DataFrame(data["market"]))
        inputs = UCLInputs(fixtures.copy(), table, history.copy(), data["team_leagues"], pd.DataFrame(),
                           {"display_names": {t: t for t in teams}})
        result = ucl_cli.run_forecast(season=data["season"], as_of=data["origin"], n_sim=N_SIM, seed=SEED,
                                      out_dir=out_dir, inputs=inputs, coefficients=data["coefficients"])
        forecasts = json.loads((out_dir / "cl_match_forecasts.json").read_text())["matches"]
        model = models[0]
        fitting = {k: result.metadata[k] for k in ("fit_settings", "weights", "xg_weight", "xg_scale")}
        fitting["market_quotes"] = model.metadata["market_quotes"]
        fitting["joint_fit"] = {k: model.metadata[k] for k in
                                ("xi", "lambda_reg", "offset_ridge", "offset_prior", "club_ridge", "market_weight", "shift_ridge")}
        fitting["xg"] = {k: model.metadata["xg"][k] for k in ("weight", "scale", "matches")}
        assert fitting["market_quotes"] > 0
        assert result.metadata["quoted_fixtures"] == 0
    match_fields = ("p_home", "p_draw", "p_away", "exp_home_goals", "exp_away_goals", "btts", "over_2_5")
    match_values = {str(r["id"]): {k: r[k] for k in match_fields} for r in forecasts}
    selected = [r for r in forecasts if r["status"] != "FINISHED"][:2]
    distributions, rates = {}, {}
    for row in selected:
        _, matrix = model.score_matrix(row["homeTeam"], row["awayTeam"])
        distributions[str(row["id"])] = scoreline_distribution(matrix, [row[k] for k in ("p_home", "p_draw", "p_away")]).tolist()
        rates[str(row["id"])] = list(model.expected_goals(row["homeTeam"], row["awayTeam"]))
    payload = {"configuration": effective_configuration(name), "fitting": fitting, "matches": match_values,
               "rates": rates, "distributions": distributions,
               "positions": result.probabilities.to_dict(orient="index"),
               "summary": {t: {k: v for k, v in row.items() if not k.startswith("points_p")}
                           for t, row in result.summary.to_dict(orient="index").items()}}
    return {"payload": payload, "result": result, "data": data, "model": models[0], "table": table}


@pytest.fixture(scope="module", params=("domestic", "ucl"))
def regression(request, tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        yield request.param, run_case(request.param, tmp_path_factory.mktemp(request.param), patch)


def close(actual, expected, tolerance, label):
    actual, expected = np.asarray(actual, dtype=float), np.asarray(expected, dtype=float)
    assert actual.shape == expected.shape and np.isfinite(actual).all(), label
    diff = np.abs(actual - expected)
    assert diff.max(initial=0) <= tolerance, f"{label}: maximum absolute difference {diff.max():.8g} > {tolerance}"


def test_frozen_forecast_matches_reviewed_baseline(regression):
    name, actual = regression
    baseline = json.loads((FIXTURES / f"{name}_baseline.json").read_text())
    metadata, expected, current = baseline["provenance"], baseline["payload"], actual["payload"]
    assert metadata["input_sha256"] == provenance(name)["input_sha256"]
    assert metadata["dependencies"] == provenance(name)["dependencies"]
    assert current["configuration"] == expected["configuration"]
    assert current["fitting"] == expected["fitting"]
    for category, tol in (("matches", 1e-6), ("rates", 1e-5), ("distributions", 1e-6), ("positions", 0.1)):
        assert current[category].keys() == expected[category].keys(), category
        for key, value in current[category].items():
            wanted = expected[category][key]
            if isinstance(value, dict):
                value = {str(f): n for f, n in value.items()}
                assert value.keys() == wanted.keys(), f"{name}/{category}/{key} labels"
                for f, n in value.items():
                    lim = 1e-5 if category == "matches" and f in ("exp_home_goals", "exp_away_goals") else tol
                    close(n, wanted[f], lim, f"{name}/{category}/{key}/{f}")
            else:
                close(value, wanted, tol, f"{name}/{category}/{key}")
    assert current["summary"].keys() == expected["summary"].keys()
    for team, row in current["summary"].items():
        assert row.keys() == expected["summary"][team].keys(), f"{name}/summary/{team} metrics"
        for metric, value in row.items():
            close(value, expected["summary"][team][metric], 0.1 if metric.endswith("_pct") else 0.01, f"{name}/summary/{team}/{metric}")


def test_forecast_conserves_probabilities_and_feasible_points(regression):
    name, actual = regression
    result, table = actual["result"], actual["table"].set_index("team")
    probs, summary = result.probabilities, result.summary
    assert np.isfinite(probs).all().all() and probs.ge(0).all().all() and probs.le(100).all().all()
    close(probs.sum(axis=0), np.full(len(table), 100), 1e-9, "one club per position")
    close(probs.sum(axis=1), np.full(len(table), 100), 1e-9, "one position per club")
    close(summary["expected_position"], (probs @ np.arange(1, len(table) + 1) / 100).reindex(summary.index), 5.1e-5, "expected position")
    if name == "domestic":
        close(summary["title_pct"], probs[1].reindex(summary.index), 5.1e-5, "title equals first place")
    rem = actual["data"]["fixtures"].query("status != 'FINISHED'")
    left = pd.concat([rem.homeTeam, rem.awayTeam]).value_counts().reindex(summary.index, fill_value=0)
    pts_now = table.points.reindex(summary.index)
    assert summary.points_p10.le(summary.points_p90).all()
    for col in ("expected_points", "points_p10", "points_p90"):
        assert np.isfinite(summary[col]).all() and summary[col].ge(pts_now).all() and summary[col].le(pts_now + 3 * left).all()
    for fix, row in actual["payload"]["matches"].items():
        p = np.array([row[k] for k in ("p_home", "p_draw", "p_away")])
        assert ((p >= 0) & (p <= 1)).all()
        close(p.sum(), 1, 1e-12, f"match {fix} outcomes")
    for fix, vals in actual["payload"]["distributions"].items():
        mat = np.array(vals)
        assert np.isfinite(mat).all() and (mat >= 0).all()
        close(mat.sum(), 1, 1e-12, "scoreline normalization")
        h, a = np.indices(mat.shape)
        row = actual["payload"]["matches"][fix]
        close([mat[m].sum() for m in (h > a, h == a, h < a)], [row[k] for k in ("p_home", "p_draw", "p_away")], 1e-12, "blended outcome masses")
    assert all(np.isfinite(r).all() and (np.asarray(r) > 0).all() for r in actual["payload"]["rates"].values())
    if name == "ucl":
        for stage, count in (("top8", 8), ("playoffs", 16), ("eliminated", 12), ("round16", 16), ("quarterfinal", 8), ("semifinal", 4), ("final", 2), ("title", 1)):
            close(summary[f"{stage}_pct"].sum(), count * 100, 1e-9, stage)
        close(summary[["top8_pct", "playoffs_pct", "eliminated_pct"]].sum(axis=1), np.full(36, 100), 1e-9, "qualification partition")
        assert (np.diff(summary[[f"{s}_pct" for s in ("title", "final", "semifinal", "quarterfinal", "round16")]], axis=1) >= -1e-9).all()
        assert summary.round16_pct.le(summary.top8_pct + summary.playoffs_pct + 1e-9).all()
        assert summary.top8_pct.le(summary.round16_pct + 1e-9).all()
        assert np.array_equal(np.sort(result.league_orders, axis=1), np.broadcast_to(np.arange(36), result.league_orders.shape))


def test_excluded_future_information_cannot_move_the_fit(regression):
    name, actual = regression
    data, origin = actual["data"], pd.Timestamp(actual["data"]["origin"])
    history = data["history"].copy()
    future = history.iloc[:1].copy()
    future["utcDate"] = origin
    future[["homeGoals", "awayGoals", "home_xg", "away_xg"]] = [20, 0, 20, 0]
    changed = pd.concat([history, future], ignore_index=True)
    if name == "domestic":
        played = data["fixtures"].query("status == 'FINISHED'")
        before = domestic.fit_prediction_models(played, teams=data["teams"], history=history, reference_date=origin)[0]
        after = domestic.fit_prediction_models(played, teams=data["teams"], history=changed, reference_date=origin)[0]
        history.loc[0, "homeGoals"] += 8
        eligible = domestic.fit_prediction_models(played, teams=data["teams"], history=history, reference_date=origin)[0]
    else:
        market = pd.DataFrame(data["market"])
        future["utcDate"], future["available_at"] = origin - pd.Timedelta(hours=1), origin
        changed = pd.concat([changed, future], ignore_index=True)
        bad_q = market.iloc[:1].assign(observed_at=origin.isoformat(), p_home=0.9, p_draw=0.05, p_away=0.05)
        before = strengths.fit_strengths(history, teams=data["teams"], team_leagues=data["team_leagues"], as_of=origin, market=market)
        after = strengths.fit_strengths(changed, teams=data["teams"], team_leagues=data["team_leagues"], as_of=origin,
                                        market=pd.concat([market, bad_q], ignore_index=True))
        market.loc[0, ["p_home", "p_draw", "p_away"]] = [0.8, 0.1, 0.1]
        eligible = strengths.fit_strengths(history, teams=data["teams"], team_leagues=data["team_leagues"], as_of=origin, market=market)
    pair = data["teams"][:2]
    close(after.match_outcome_probs(*pair), before.match_outcome_probs(*pair), 1e-12, "future result/quote leakage")
    assert np.max(np.abs(np.array(eligible.match_outcome_probs(*pair)) - before.match_outcome_probs(*pair))) > 1e-6


def test_domestic_quotes_respect_origin_and_kickoff():
    data = load_case("domestic")
    odds, origin = pd.DataFrame(data["odds"]), pd.Timestamp(data["origin"])
    expected = match_odds(data["fixtures"], odds, as_of=origin)
    changed = odds.iloc[:1].assign(observed_at=(origin + pd.Timedelta(seconds=1)).isoformat(), p_home_book=0.9, p_draw_book=0.05, p_away_book=0.05)
    assert match_odds(data["fixtures"], pd.concat([odds, changed]), as_of=origin) == expected
    changed["observed_at"] = origin.isoformat()
    assert match_odds(data["fixtures"], pd.concat([odds, changed]), as_of=origin) != expected
    kickoff = pd.Timestamp(changed.iloc[0].commence_time)
    changed["observed_at"] = kickoff.isoformat()
    assert match_odds(data["fixtures"], pd.concat([odds, changed]), as_of=kickoff + pd.Timedelta(hours=1)) == expected


def test_ucl_played_match_refit_masks_unpublished_xg(monkeypatch):
    data = load_case("ucl")
    recent = data["history"].iloc[:2].copy()
    recent["utcDate"] = pd.to_datetime(["2026-08-30T15:00Z", "2026-08-31T15:00Z"])
    recent[["home_xg", "away_xg"]] = [4.0, 3.0]
    fixture = data["fixtures"].iloc[:1].copy()
    fixture["utcDate"] = pd.Timestamp("2026-09-01T15:00Z")
    captured = []
    monkeypatch.setattr(ucl_cli, "fit_strengths", lambda history, **kw: captured.append(history.copy()))
    monkeypatch.setattr(ucl_cli, "fixture_forecasts", lambda model, fixtures, origin: [{} for _ in range(len(fixtures))])
    inputs = SimpleNamespace(fixtures=fixture, history=recent, standings=pd.DataFrame({"team": data["teams"]}),
                             team_leagues=data["team_leagues"])
    ucl_cli.fixture_records(inputs, None, origin=pd.Timestamp("2026-09-02T05:30Z"))
    assert captured[0].iloc[0][["home_xg", "away_xg"]].tolist() == [4.0, 3.0]
    assert captured[0].iloc[1][["home_xg", "away_xg"]].isna().all()
