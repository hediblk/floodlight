import json
import math
from copy import deepcopy

import pytest

from tennis.market import join_prices, main, market_p1, scorecard

START = "2026-01-21T23:30:00Z"
ORIGIN = "2026-01-21T12:00:00Z"
DOWNLOADED = "2026-02-02T07:00:00Z"
PLAYER_IDS = ["atp:20", "atp:10"]
EVENT = "atp:154-2026"
MATCH = {
    "id": "m", "tour": "atp", "event_id": EVENT, "scheduled_at": START,
    "status": "completed", "player_ids": PLAYER_IDS, "winner_id": PLAYER_IDS[1],
}
ROW = {"Date": "22/01/2026", "Tournament": "Open", "Winner": "Jones N.", "Loser": "Doe J.",
       "Comment": "Completed", "PSW": 1.5, "PSL": 2.5, "AvgW": 1.8, "AvgL": 2.2}
RECEIPT = {"scheduled": START, "generated_at": ORIGIN, "players": PLAYER_IDS,
           "event_id": EVENT, "p": [0.25, 0.75], "mode": "published", "published_at": ORIGIN}


def normalized(n=1):
    return {
        "events": [{"id": EVENT, "tour": "atp", "name": "Open", "tz": "Australia/Melbourne"}],
        "players": [{"id": PLAYER_IDS[0], "tour": "atp", "name": "Jill Doe"},
                    {"id": PLAYER_IDS[1], "tour": "atp", "name": "Néa Jones"}],
        "matches": [{**MATCH, "id": "m" if not i else f"m{i}"} for i in range(n)],
    }


def test_join_removes_overround_and_orients_by_player_not_winner():
    odds, audit = join_prices(normalized(), [("atp", DOWNLOADED, "file", [ROW])])
    assert audit == [{"source": "file", "row": 2, "id": "m", "tour": "atp", "reason": "matched"}]
    assert odds["m"]["book"] == "pinnacle"
    assert odds["m"]["price1"] == 2.5
    assert market_p1(odds)["m"] == pytest.approx(1.5 / 4)
    assert odds["m"]["observed_at"] == "2026-02-02T07:00:00+00:00"
    odds, _ = join_prices(normalized(), [("atp", DOWNLOADED, "file", [{**ROW, "PSL": "nan"}])])
    assert odds["m"]["book"] == "average"
    assert market_p1(odds)["m"] == pytest.approx(1.8 / 4)


@pytest.mark.parametrize(("change", "reason"), [
    ({"Winner": "Jones M."}, "no_match"),
    ({"Tournament": "Other"}, "no_match"),
    ({"Date": "24/01/2026"}, "no_match"),
    ({"Date": "invalid"}, "invalid_date"),
    ({"Winner": ROW["Loser"], "Loser": ROW["Winner"]}, "result_conflict"),
    ({"PSW": 1, "AvgL": float("inf")}, "missing_price"),
    ({"Comment": "Retired"}, "not_completed"),
])
def test_no_silent_drop(change, reason):
    odds, audit = join_prices(normalized(), [("atp", DOWNLOADED, "file", [{**ROW, **change}])])
    assert not odds and audit[0]["reason"] == reason


def test_ambiguity_duplicates_and_identity_overrides():
    odds, audit = join_prices(normalized(2), [("atp", DOWNLOADED, "file", [ROW])])
    assert not odds and audit[0]["reason"] == "ambiguous_match"
    odds, audit = join_prices(normalized(), [("atp", DOWNLOADED, "file", [ROW, ROW])])
    assert not odds and [r["reason"] for r in audit] == ["duplicate_price_rows"] * 2
    overrides = {"players": {"atp:10": "Lee N."}, "events": {EVENT: "New Open"}}
    row = {**ROW, "Winner": "Lee N.", "Tournament": "New Open"}
    assert join_prices(normalized(), [("atp", DOWNLOADED, "file", [row])], overrides)[0]
    assert not join_prices(normalized(), [("wta", DOWNLOADED, "file", [ROW])])[0]
    assert not join_prices(normalized(), [("atp", START, "file", [ROW])])[0]


@pytest.mark.parametrize("change", [
    {"mode": "rehearsal"}, {"mode": "replay"}, {"mode": None},
    {"generated_at": START}, {"scheduled": ORIGIN}, {"players": PLAYER_IDS[::-1]},
    {"event_id": "other"},
])
def test_rehearsals_mismatched_and_late_receipts_dont_count(change):
    card, exclusions = scorecard(normalized(), {}, {"m": {**RECEIPT, **change}}, {})
    assert card["published"]["all"]["model"] is None
    assert card["n_published_paired"] == 0 and len(exclusions) == 1


def test_threshold_counts_only_priced_published_matches_and_paired_losses():
    data = normalized(302)
    published = {m["id"]: RECEIPT for m in data["matches"]}
    published["m300"] = {**RECEIPT, "p": [0.8, 0.2]}  # unpriced
    published["m301"] = {**RECEIPT, "mode": "rehearsal"}
    replay = {m["id"]: {**m, "origin": ORIGIN, "p": [0.6, 0.4]} for m in data["matches"]}
    before = deepcopy(published)
    odds = {mid: {"price1": 4, "price2": 2} for mid in published if mid not in {"m299", "m300"}}
    card, _ = scorecard(data, odds, published, replay)
    assert card["n_published_paired"] == 299 and not card["ready"]
    assert card["replay"]["all"]["n_paired"] == 300
    for section in ("published", "replay"):
        assert card[section]["all"]["comparison"] is None
    odds["m299"] = {"price1": 4, "price2": 2}
    card, _ = scorecard(data, odds, published, replay)
    assert card["ready"] and card["n_published_paired"] == 300
    assert card["published"]["atp"]["model"]["n"] == 301
    assert card["published"]["wta"]["comparison"] is None
    pair = card["published"]["all"]["comparison"]
    assert pair["model"]["n"] == pair["market"]["n"] == 300
    assert pair["model"]["log_loss"] == pytest.approx(-math.log(0.75))
    assert pair["market"]["log_loss"] == pytest.approx(-math.log(2 / 3))
    assert pair["model"]["brier"] == pytest.approx(0.25 ** 2)
    assert pair["model"]["calibration"][7]["n"] == 300
    assert card["replay"]["all"]["comparison"]["model"]["log_loss"] == pytest.approx(-math.log(0.4))
    assert published == before


def test_cli_archives_by_content_without_rewriting_observation(tmp_path):
    season, matches, forecasts = [tmp_path / name for name in ("season.csv", "matches.json", "forecasts.json")]
    season.write_text(",".join(ROW) + "\n" + ",".join(map(str, ROW.values())) + "\n")
    matches.write_text(json.dumps(normalized()))
    forecasts.write_text(json.dumps({"m": RECEIPT}))
    out = tmp_path / "private"
    args = ["--matches", str(matches), "--published", str(forecasts), "--out", str(out)]
    for when in (DOWNLOADED, "2026-02-05T00:00:00Z"):
        main(args + ["--prices", "atp", when, str(season)])
    archives = list((out / "seasons/atp").glob("*.csv"))
    assert len(archives) == 1 and archives[0].read_bytes() == season.read_bytes()
    assert json.loads((out / "tennis_odds.json").read_text())[0]["observed_at"] == "2026-02-02T07:00:00+00:00"
    assert json.loads((out / "market-p1.json").read_text())["m"] == pytest.approx(0.375)
    assert json.loads((out / "tennis-scorecard.json").read_text())["n_published_paired"] == 1
    assert json.loads(forecasts.read_text()) == {"m": RECEIPT}
    with pytest.raises(SystemExit):
        main(args + ["--prices", "atp", DOWNLOADED, str(season), "--published", str(forecasts)])


def test_missing_mode_unknown_tour_and_naive_times_fail_closed():
    unmarked = {key: value for key, value in RECEIPT.items() if key != "mode"}
    assert scorecard(normalized(), {}, {"m": unmarked}, {})[0]["published"]["all"]["model"] is None
    data = normalized()
    data["players"][1]["tour"] = "wta"
    with pytest.raises(ValueError, match="Inconsistent tour"):
        join_prices(data, [("atp", DOWNLOADED, "file", [ROW])])
    with pytest.raises(ValueError, match="Missing timezone"):
        scorecard(normalized(), {}, {"m": {**RECEIPT, "generated_at": ORIGIN[:-1]}}, {})
