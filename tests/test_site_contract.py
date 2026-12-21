import copy
import json
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT, load_script
from champions_league.europa import europa_fixtures, forecast_europa
from standing_prediction.predict_positions import Forecast
from standing_prediction.scorecard import frequency_baseline

ZONES = [("ucl", "Top one", 1, 1), ("europe", "Europe", 2, 2), ("releg", "Relegation", 3, 3)]
BUILD = load_script("build_site_data")
CONTRACT = load_script("validate_site_data")


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def make_ucl_forecast(ratings_rows):
    keys = [f"club-{i:02}" for i in range(1, 37)]
    names = {key: f"Club Number{i:02} FC" for i, key in enumerate(keys, 1)}
    summary = pd.DataFrame.from_dict({key: {
        "expected_position": 18.5, "expected_points": 10.26, "points_p10": 5.9, "points_p90": 15.1,
        "top8_pct": 800 / 36, "playoffs_pct": 1600 / 36, "eliminated_pct": 1200 / 36,
        "round16_pct": 1600 / 36, "quarterfinal_pct": 800 / 36,
        "semifinal_pct": 400 / 36, "final_pct": 200 / 36, "title_pct": 100 / 36,
    } for key in keys}, orient="index")
    summary.loc[keys[0], "title_pct"] = 5
    summary.loc[keys[1], "title_pct"] = 100 - 5 - 34 * 100 / 36
    stages = {}
    pairs = {"playoffs": (range(8, 16), range(16, 24)), "round16": (range(8), range(8, 16)),
             "quarterfinal": (range(4), range(4, 8)), "semifinal": (range(2), range(2, 4)),
             "final": ([0], [1])}
    for stage, (first, second) in pairs.items():
        stages[stage] = [{"team1": keys[a], "team2": keys[b],
                          "winner": keys[b] if stage == "final" else keys[a],
                          "advance_probability": 61.24, "observed": False} for a, b in zip(first, second)]
    probs = pd.DataFrame({p: [100 / 36] * 36 for p in range(1, 37)}, index=keys)
    standings = pd.DataFrame([{"team": key, "position": i, "played": 1, "points": 0, "goal_diff": 0}
                              for i, key in enumerate(keys, 1)])
    fixtures = pd.DataFrame([{"homeTeam": key, "homeTeamId": 1000 + i, "awayTeam": keys[i % 36],
                              "awayTeamId": 1000 + i % 36 + 1} for i, key in enumerate(keys, 1)])
    return SimpleNamespace(
        summary=summary, probabilities=probs,
        bracket={"stages": stages, "champion": keys[1], "draw_label": "Illustrative draw",
                 "projected_league_order": keys},
        metadata={"season": 2026, "generated_at": "2026-10-13T05:35:00+00:00", "as_of": "2026-10-13T05:30:00+00:00",
                  "data_cutoff": None, "n_sim": 1000, "data": {"display_names": names},
                  "league_validation": {"finished": 18, "remaining": 126}},
        inputs=SimpleNamespace(standings=standings, fixtures=fixtures),
        club_ratings=pd.DataFrame(ratings_rows), match_forecasts=None, stakes=None, matchup_params=None,
    )


@pytest.fixture
def exported():
    raw = json.loads((ROOT / "tests/fixtures/site_export.json").read_text())
    pl = Forecast(
        probabilities=pd.DataFrame(raw["position_probs"]).set_index("team"),
        summary=pd.DataFrame(raw["summary"]).set_index("team"),
        standings=pd.DataFrame(raw["standings"]),
        metadata=raw["metadata"],
        matches=pd.DataFrame(raw["matches"]["matches"]),
        match_forecasts=raw["matches"],
        stakes=raw["stakes"],
    )
    bundle = {"pl": pl, "cl": make_ucl_forecast(raw["ratings"])}
    league = BUILD.export_league(bundle, "premier-league", "PL", "Premier League", "England", ZONES)
    ucl = BUILD.export_ucl(bundle)
    leagues = [league] + [{"slug": slug, "teams": []} for slug in CONTRACT.COMPETITIONS
                         if slug not in ("premier-league", "champions-league")]
    clubs = BUILD.export_clubs(bundle, leagues, ucl)
    return {"league": league, "ucl": ucl, "matches": BUILD.export_matches(bundle, "premier-league", "pl"),
            "clubs": clubs, "bundle": bundle}


def test_domestic_export_preserves_known_values_and_units(exported):
    data = exported["league"]
    CONTRACT.validate_payload(data, "league")
    assert [team["name"] for team in data["teams"]] == ["Alpha", "Bravo", "Charlie"]
    alpha, _, charlie = data["teams"]
    assert {key: alpha[key] for key in ("id", "position", "xpts", "xpos", "probs", "title", "ucl", "europe", "releg")} == {
        "id": 57, "position": 2, "xpts": 12.3, "xpos": 1.5, "probs": [60, 30, 10],
        "title": 60, "ucl": 60, "europe": 30, "releg": 10,
    }
    assert charlie["id"] is None and charlie["points"] == -6 and charlie["xpts"] == -2.4
    assert data["data_cutoff"] is None and data["fixture_notes"][0]["score"] == "0-2"


def test_ucl_export_distinguishes_direct_entry_and_progression(exported):
    data = exported["ucl"]
    CONTRACT.validate_payload(data, "ucl")
    first = data["teams"][0]
    assert {key: first[key] for key in ("key", "id", "name", "xpts", "p10", "p90", "r16", "playoff", "out", "title")} == {
        "key": "club-01", "id": 1001, "name": "Club Number01", "xpts": 10.3,
        "p10": 5, "p90": 15, "r16": 22.22, "playoff": 44.44, "out": 33.33, "title": 5,
    }
    assert first["stages"] == {"round16": 44.44, "quarterfinal": 22.22, "semifinal": 11.11, "final": 5.56}
    assert first["probs"] == [2.78] * 36
    assert data["data_cutoff"] == "2026-10-13T05:30:00+00:00"
    assert data["bracket"]["champion"] == "Club Number02"
    assert data["bracket"]["stages"]["final"][0]["advance"] == 61.2
    assert len(data["bracket"]["seeds"]) == 24


def test_europa_keeps_regular_time_and_waits_for_the_result():
    game = {"id": "1", "status": "FINISHED", "kickOffTime": {"dateTime": "2026-05-20T19:00Z"},
            "round": {"phase": "TOURNAMENT", "competitionId": "14", "seasonYear": "2026", "secondaryType": "FINALS", "teamCount": 2},
            "matchday": {"sequenceNumber": 1}, "homeTeam": {"id": 1, "countryCode": "ENG", "internationalName": "Alpha"},
            "awayTeam": {"id": 2, "countryCode": "ESP", "internationalName": "Bravo"},
            "score": {"regular": {"home": 1, "away": 1}, "total": {"home": 2, "away": 1}}}
    fixtures = europa_fixtures([game], 2025)
    row = fixtures.iloc[0]
    assert (row.homeGoals, row.awayGoals, row.extraTime) == (1, 1, {"home": 1, "away": 0})
    with pytest.raises(ValueError, match="not yet available"):
        forecast_europa({"season": "2025/26"}, None, fixtures, as_of=pd.Timestamp("2026-05-20T22:00Z"))


def test_europa_rejects_more_wins_than_final_appearances(exported):
    forecast = exported["ucl"]
    for team in forecast["teams"]:
        team["uefa_id"] = team["id"]
    teams = [{"uefa_id": t["id"], "club_id": t["id"], "rank": i} for i, t in enumerate(forecast["teams"], 1)]
    first, second = forecast["teams"][:2]
    first["stages"]["final"] -= 1
    second["stages"]["final"] += 1
    with pytest.raises(ValueError, match="inconsistent Europa League progression"):
        CONTRACT.validate_standings({"slug": "europa-league", "teams": teams, "forecast": forecast, "generated_at": forecast["generated_at"]})


def test_europa_failure_keeps_previous_forecast_while_conference_updates(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import build_europe

    write_json(tmp_path / "clubs.json", {"season": "2026/27", "clubs": []})
    dest = tmp_path / "standings/europa-league.json"
    write_json(dest, {"season": "2026/27", "generated_at": "2026-12-01T00:00Z", "forecast": {}})
    previous = dest.read_bytes()
    fresh = {"teams": [], "matches": [], "generated_at": "2026-12-02T00:00Z"}
    monkeypatch.setattr(build_europe, "standings", lambda *args: fresh.copy())
    monkeypatch.setattr(build_europe, "europa_games", lambda year: [])
    monkeypatch.setattr(build_europe, "europa_predictions", Mock(side_effect=ValueError("unavailable history")))
    assert build_europe.refresh(tmp_path) == 1
    build_europe.europa_predictions.assert_called_once()
    assert dest.read_bytes() == previous
    assert json.loads((tmp_path / "standings/conference-league.json").read_text()) == fresh


def test_match_export_checks_known_tuple_direction_and_precision(exported):
    data = exported["matches"]
    CONTRACT.validate_payload(data, "matches")
    assert [match["id"] for match in data["matches"]] == [2, 1]
    upcoming, played = data["matches"]
    assert played["p"] == [0.55, 0.25, 0.2]
    assert played["score"] == [0, 2] and played["xg"] == [1.23, 0.46]
    assert played["exp"] == [1.61, 0.98] and played["call"] == [2, 1, 0.13]
    assert played["top"][0] == [2, 1, 0.13] and played["p_score"] == 0.0346
    assert (played["btts"], played["o25"]) == (0.532, 0.613)
    assert upcoming["reported"] == "CANCELLED" and upcoming["md"] is None
    assert upcoming["stakes"] == {"n": [100, 500, 400], "teams": [
        {"id": 57, "name": "Alpha", "title": [None, 60, 20]},
        {"id": None, "name": "Charlie", "releg": [None, 30, 50]},
    ]}


def test_club_export_uses_reference_scale_and_independent_ranks(exported):
    data = exported["clubs"]
    CONTRACT.validate_payload(data, "clubs")
    first, second, _ = data["clubs"]
    assert (first["rating"], first["attack"], first["gf"], first["ga"]) == (70, 75.1, 2.35, 1.13)
    assert (first["rating_rank"], first["defense_rank"], second["defense_rank"]) == (1, 2, 1)
    assert data["featured"] == [65, 57] and data["league_averages"]["premier-league"] == 56.7


@pytest.fixture
def dataset(tmp_path, exported):
    dest = tmp_path / "site/data"
    competitions = []
    for slug, code in CONTRACT.COMPETITIONS.items():
        data = copy.deepcopy(exported["ucl"] if code == "CL" else exported["league"])
        data.update(slug=slug, code=code)
        competitions.append(data)
        write_json(dest / f"{slug}.json", data)
    write_json(dest / "index.json", [{key: data[key] for key in CONTRACT.INDEX_FIELDS} for data in competitions])
    write_json(dest / "clubs.json", exported["clubs"])
    write_json(dest / "matches/premier-league.json", exported["matches"])
    BUILD.update_history(dest, [exported["league"], exported["ucl"]], {57: (70.04, 75.06, 65.02), 1001: (40, 42, 38)})
    write_json(dest / "crests.json", {"57": {"name": "Alpha", "source": "https://example.org/57.svg",
                                             "path": "assets/crests/57.svg"}})
    crest = dest.parent / "assets/crests/57.svg"
    crest.parent.mkdir(parents=True)
    crest.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"/>')
    return dest


def test_complete_exported_dataset_and_history(dataset):
    assert CONTRACT.validate_site_data(dataset) == 14
    history = json.loads((dataset / "history/2026/premier-league.json").read_text())
    assert history["teams"][2]["id"] == "charlie" and history["teams"][0]["title"] == [60]
    ucl_history = json.loads((dataset / "history/2026/champions-league.json").read_text())
    assert [ucl_history["teams"][0][key][0] for key in ucl_history["metrics"]] == [22, 67, 44, 22, 11, 5.6, 5]
    weekly = json.loads((dataset / "history/2026/clubs.json").read_text())
    assert weekly["weeks"][0]["date"] == "2026-10-12" and weekly["weeks"][0]["clubs"]["57"] == [70, 75.1, 65]


def test_retained_files_optional_absence_and_old_history_are_valid(dataset):
    for path in (dataset / "matches").glob("*.json"):
        path.unlink()
    (dataset / "crests.json").unlink()
    table = json.loads((dataset / "la-liga.json").read_text())
    table.update(season="2025/26", generated_at="2025-10-12T05:30:00Z", as_of="2025-10-12T05:30:00Z")
    table["extra_compatible_field"] = True
    write_json(dataset / "la-liga.json", table)
    index = json.loads((dataset / "index.json").read_text())
    next(row for row in index if row["slug"] == "la-liga").update(season=table["season"], generated_at=table["generated_at"])
    write_json(dataset / "index.json", index)
    old = {"slug": "la-liga", "season": "2025/26", "metrics": ["title", "ucl", "releg"],
           "dates": ["2025-08-20", "2025-08-30"], "cutoff": None,
           "teams": [{"id": "departed-club", "name": "Departed club", "title": [None, 1.2],
                      "ucl": [None, 10], "releg": [None, 0]}]}
    write_json(dataset / "history/2025/la-liga.json", old)
    assert CONTRACT.validate_site_data(dataset) == 13


@pytest.mark.parametrize("family,change,message", [
    ("league", lambda d: d["teams"][0].pop("xpts"), "required property"),
    ("league", lambda d: d["teams"][0].update(xpts=float("nan")), "nonfinite"),
    ("league", lambda d: d["teams"][1].update(id=57), "duplicate id"),
    ("league", lambda d: d["teams"][0].update(probs=[50, 30, 10]), "probability sum"),
    ("league", lambda d: d["teams"][0].update(probs=[60, 20, 20], europe=20, releg=20, xpos=1.6), "column probability sum"),
    ("league", lambda d: d.update(as_of="2026-10-13T05:30:00"), "date-time"),
    ("ucl", lambda d: d["bracket"].update(champion="Club Number01"), "champion differs"),
    ("matches", lambda d: d["matches"][1].update(p=[55, 25, 20]), "greater than"),
])
def test_invalid_payloads_fail(exported, family, change, message):
    data = copy.deepcopy(exported[family])
    change(data)
    with pytest.raises(ValueError, match=message):
        CONTRACT.validate_payload(data, family)


@pytest.mark.parametrize("path,change,message", [
    ("index.json", lambda d: d[0].update(generated_at="2020-01-01T00:00:00Z"), "metadata differs"),
    ("crests.json", lambda d: d["57"].update(path="assets/crests/absent.svg"), "missing asset"),
])
def test_invalid_dataset_references_fail(dataset, path, change, message):
    data = json.loads((dataset / path).read_text())
    change(data)
    write_json(dataset / path, data)
    with pytest.raises(ValueError, match=message):
        CONTRACT.validate_site_data(dataset)


def test_unknown_files_nonfinite_json_and_required_absence_fail(dataset):
    write_json(dataset / "unrecognized.json", {})
    (dataset / "clubs.json").write_text('{"bad": NaN}')
    (dataset / "serie-a.json").unlink()
    with pytest.raises(ValueError) as error:
        CONTRACT.validate_site_data(dataset)
    assert "unknown JSON file family" in str(error.value)
    assert "nonfinite JSON number" in str(error.value)
    assert "serie-a.json: required valid file missing" in str(error.value)


def test_first_win_note_needs_an_earlier_meeting_at_that_ground():
    def result(day, season, hg, ag):
        kickoff = pd.Timestamp(day, tz="UTC")
        return {"kickoff": kickoff, "available_at": kickoff + pd.Timedelta(hours=3), "season": season, "home": "Alpha",
                "away": "Bravo", "home_key": "alpha", "away_key": "bravo", "hg": hg, "ag": ag, "p": None,
                "forecast_at": None, "published": False, "neutral": False}

    fixture = {"id": 1, "kickoff": "2026-11-21T15:00:00Z", "home": "Alpha", "away": "Bravo", "score": [2, 0],
               "status": "FINISHED"}
    seasons = list(range(2021, 2027))

    def first_win(results):
        notes = BUILD.fixture_note_data(fixture, results, 2026, seasons, "Bundesliga", {"1": ("alpha", "bravo")})["post"]
        return [note["text"] for note in notes if note["text"].startswith("First")]

    assert first_win([]) == []  # never met there: no drought to end
    assert first_win([result("2021-10-02", 2021, 2, 1)]) == []  # last meeting was a win
    assert first_win([result("2021-10-02", 2021, 0, 1)]) == ["First home win for Alpha over Bravo in our records since 2021/22."]
    assert first_win([result("2024-10-02", 2024, 0, 1)]) == []  # one meeting two seasons ago is no long drought
    assert first_win([result("2021-10-02", 2021, 2, 1), result("2022-10-02", 2022, 1, 1)]) == [
        "First home win for Alpha over Bravo since 2021/22."]


def test_in_memory_refresh_notes_scorecard_and_xg_warning(exported, tmp_path, monkeypatch, capsys):
    frames = {np.int64(yr): pd.DataFrame([{"utcDate": f"{yr}-10-01T15:00:00Z", "homeGoals": 2, "awayGoals": 1}])
              for yr in range(2021, 2026)}
    freq = frequency_baseline(frames, 2026)
    assert all(type(y) is int for y in freq["seasons"])
    json.dumps(freq)
    bundle = exported["bundle"]
    notes = BUILD.export_match_notes(bundle, exported["league"], exported["matches"])
    assert notes["seasons"] == ["2026/27"]
    stub = SimpleNamespace(metadata={"season": 2026, "xg_coverage": {2026: {"stale": 4}}}, match_forecasts=None)
    import standing_prediction.predict_positions as dom
    import champions_league.cli as cl
    monkeypatch.setattr(dom, "run_prediction", lambda **kw: stub)
    monkeypatch.setattr(cl, "run_forecast", lambda **kw: SimpleNamespace(metadata={"season": 2026}, match_forecasts=None))
    BUILD.run_refresh_forecasts(100, pause=False)
    captured = capsys.readouterr()
    assert "4 finished matches have no xG" in (captured.out + captured.err)
