import json

import pandas as pd
import pytest

from standing_prediction import odds
from standing_prediction.odds import PROB_COLUMNS, match_odds, the_odds_api_archive_snapshots
from standing_prediction.scorecard import market_quotes

EVENT = {
    "id": "abc", "commence_time": "2026-10-18T14:00:00Z", "home_team": "Arsenal", "away_team": "Chelsea",
    "bookmakers": [
        {"key": "pinnacle", "last_update": "2026-10-13T05:00:00Z", "markets": [{"key": "h2h", "outcomes": [
            {"name": "Arsenal", "price": 2.0}, {"name": "Draw", "price": 4.0}, {"name": "Chelsea", "price": 4.0}]}]},
        {"key": "unibet", "last_update": "2026-10-13T05:10:00Z", "markets": [{"key": "h2h", "outcomes": [
            {"name": "Arsenal", "price": 1.9}, {"name": "Draw", "price": 3.8}, {"name": "Chelsea", "price": 3.9}]}]},
    ],
}


def test_snapshot_summarizes_bookmakers_and_is_a_valid_odds_snapshot(monkeypatch):
    monkeypatch.setattr(odds, "cached_get", lambda url, params=None, timeout=30: json.dumps([EVENT]))
    snapshot = the_odds_api_archive_snapshots(sport_key="soccer_epl", competition="PL", api_key="test",
                                              fetched_at="2026-10-13T05:30:00Z")[0]
    row = snapshot.iloc[0]
    assert (row.competition, row.books, row.observed_at) == ("PL", 2, "2026-10-13T05:30:00+00:00")
    assert (row.pinnacle_home, row.pinnacle_draw, row.pinnacle_away) == pytest.approx((0.5, 0.25, 0.25))
    assert row[PROB_COLUMNS].sum() == pytest.approx(1)
    assert 0.5 < row.p_home_book < 0.51  # mean of Pinnacle's 0.5 and the other book's de-margined price
    fixtures = pd.DataFrame({"homeTeam": ["Arsenal FC"], "awayTeam": ["Chelsea FC"],
                             "utcDate": [pd.Timestamp("2026-10-18T14:00:00Z")]})
    assert ("Arsenal FC", "Chelsea FC") in match_odds(fixtures, snapshot, as_of="2026-10-14")
    assert match_odds(fixtures, snapshot, as_of="2026-10-12") == {}  # not yet observed at that origin


def test_market_quote_is_the_latest_one_inside_the_day_before_the_forecast(tmp_path):
    def quote(observed_at, p_home, kickoff="2026-10-17T14:00:00Z"):
        return {"observed_at": observed_at, "commence_time": kickoff, "home_team": "Borussia Monchengladbach",
                "away_team": "Bayern Munich", "p_home_book": p_home, "p_draw_book": 0.2, "p_away_book": 0.8 - p_home}

    match = {"id": 1, "status": "FINISHED", "published": True, "at": "2026-10-17T06:00:00+00:00",
             "kickoff": "2026-10-17T14:00:00+00:00"}
    raw = {"matches": [{"id": 1, "homeTeam": "Borussia Mönchengladbach", "awayTeam": "FC Bayern München"}]}
    path = tmp_path / "BL1.csv"
    pd.DataFrame([
        quote("2026-10-16T05:00:00+00:00", 0.1),
        quote("2026-10-16T07:00:00+00:00", 0.2),
        quote("2026-10-17T05:00:00+00:00", 0.3),
        quote("2026-10-17T06:00:00+00:00", 0.4),
        quote("2026-10-17T07:00:00+00:00", 0.5),
        quote("2026-10-17T15:00:00+00:00", 0.6),
    ]).to_csv(path, index=False)

    assert market_quotes([match], raw, path)[1] == pytest.approx((0.3, 0.2, 0.5))
    # The quote's own kickoff also has to be later than the quote.
    pd.DataFrame([quote("2026-10-17T05:00:00+00:00", 0.3, "2026-10-17T04:00:00Z")]).to_csv(path, index=False)
    assert market_quotes([match], raw, path) == {}
    assert market_quotes([match], raw, tmp_path / "missing.csv") == {}
