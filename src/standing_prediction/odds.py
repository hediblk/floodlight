from __future__ import annotations

import io
import json
import os

import numpy as np
import pandas as pd

from standing_prediction.defaults import LEAGUES
from standing_prediction.utils import cache_max_age, cached_get, normalize_team

THE_ODDS_API_BASE = "https://api.the-odds-api.com/v4"
FOOTBALL_DATA_UK_BASE = "https://www.football-data.co.uk/mmz4281"
PROB_COLUMNS = ["p_home_book", "p_draw_book", "p_away_book"]
COMPETITION_TO_FOOTBALL_DATA_UK_LEAGUE = {code: info["uk"] for code, info in LEAGUES.items()}
ARCHIVE_COLUMNS = ["fetched_at", "competition", "match_id", "commence_time", "observed_at", "home_team", "away_team",
                   "books", "last_update", *PROB_COLUMNS, "pinnacle_home", "pinnacle_draw", "pinnacle_away"]
PRICE_COLUMNS = [
    "fetched_at", "competition", "match_id", "commence_time", "observed_at", "home_team", "away_team",
    "average_home", "average_draw", "average_away", "best_home", "best_draw", "best_away",
    "pinnacle_home", "pinnacle_draw", "pinnacle_away", "average_over_2_5", "average_under_2_5",
    "best_over_2_5", "best_under_2_5", "pinnacle_over_2_5", "pinnacle_under_2_5",
]


def implied_probs_from_decimal_odds(home_odds, draw_odds, away_odds):
    odds = np.array([home_odds, draw_odds, away_odds], dtype=float)
    if not np.isfinite(odds).all() or (odds <= 1).any():
        raise ValueError("Decimal odds must be finite and greater than 1.")
    probs = 1.0 / odds
    probs /= probs.sum()
    return tuple(float(p) for p in probs)


def _api_decimal(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if np.isfinite(value) and value > 1 else None


def _fetch_odds_events(sport_key, *, api_key=None, regions="eu", markets="h2h", extra=None, timeout=30, on_response_headers=None):
    key = api_key or os.getenv("ODDS_API_KEY") or os.getenv("ODDS_DATA_API_KEY")
    if not key:
        raise ValueError("Missing ODDS_API_KEY / ODDS_DATA_API_KEY for The Odds API.")
    params = {"apiKey": key, "regions": regions, "markets": markets, "oddsFormat": "decimal", "dateFormat": "iso", **(extra or {})}
    req = {"params": params, "timeout": timeout}
    if on_response_headers is not None:
        req["on_response_headers"] = on_response_headers
    return json.loads(cached_get(f"{THE_ODDS_API_BASE}/sports/{sport_key}/odds", **req))


def _parse_odds_events(events, competition=None, fetched_at=None):
    quotes, prices = [], []
    iso = fetched_at.isoformat() if fetched_at is not None else None
    for event in events:
        home, away = event.get("home_team"), event.get("away_team")
        if not home or not away:
            continue
        h2h, totals = {k: [] for k in ("home", "draw", "away")}, {"over": [], "under": []}
        pin_h2h, pin_tot = dict.fromkeys(h2h), dict.fromkeys(totals)
        for bk in event.get("bookmakers") or []:
            bk_key = bk.get("key")
            for mkt in bk.get("markets") or []:
                mkey = mkt.get("key")
                if mkey == "h2h":
                    outs = {o.get("name"): _api_decimal(o.get("price")) for o in mkt.get("outcomes") or []}
                    vals = {"home": outs.get(home), "draw": outs.get("Draw"), "away": outs.get(away)}
                    if all(v is not None for v in vals.values()):
                        probs = implied_probs_from_decimal_odds(vals["home"], vals["draw"], vals["away"])
                        quotes.append({"match_id": event.get("id"), "commence_time": event.get("commence_time"),
                                       "observed_at": mkt.get("last_update") or bk.get("last_update"),
                                       "bookmaker": bk_key, "home_team": home, "away_team": away,
                                       **dict(zip(PROB_COLUMNS, probs))})
                        for side, val in vals.items():
                            h2h[side].append(val)
                            if bk_key == "pinnacle":
                                pin_h2h[side] = val
                elif mkey == "totals":
                    outs = {o.get("name"): _api_decimal(o.get("price")) for o in mkt.get("outcomes") or []
                            if pd.to_numeric(o.get("point"), errors="coerce") == 2.5}
                    vals = {"over": outs.get("Over"), "under": outs.get("Under")}
                    if all(v is not None for v in vals.values()):
                        for side, val in vals.items():
                            totals[side].append(val)
                            if bk_key == "pinnacle":
                                pin_tot[side] = val
        if iso is not None:
            row = {"fetched_at": iso, "observed_at": iso, "competition": competition, "match_id": event.get("id"),
                   "commence_time": event.get("commence_time"), "home_team": home, "away_team": away}
            for suffix, book_map, pin_map in (("", h2h, pin_h2h), ("_2_5", totals, pin_tot)):
                for side, vals in book_map.items():
                    row[f"average_{side}{suffix}"] = float(np.mean(vals)) if vals else np.nan
                    row[f"best_{side}{suffix}"] = max(vals) if vals else np.nan
                    row[f"pinnacle_{side}{suffix}"] = pin_map[side] if pin_map[side] is not None else np.nan
            prices.append(row)
    return quotes, prices


def fetch_the_odds_api_h2h_probs(*, sport_key, api_key=None, regions="uk", days=180, timeout=30):
    if int(days) <= 0:
        raise ValueError("Odds horizon must be a positive number of days.")
    until = (pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=int(days))).strftime("%Y-%m-%dT%H:%M:%SZ")
    quotes, _ = _parse_odds_events(_fetch_odds_events(sport_key, api_key=api_key, regions=regions, extra={"commenceTimeTo": until}, timeout=timeout))
    cols = ["match_id", "commence_time", "observed_at", "home_team", "away_team", "home_norm", "away_norm", *PROB_COLUMNS]
    if not quotes:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(quotes)
    for col in ("commence_time", "observed_at"):
        df[col] = pd.to_datetime(df[col], errors="coerce", utc=True)
    df["home_norm"], df["away_norm"] = df["home_team"].map(normalize_team), df["away_team"].map(normalize_team)
    grouped = df.groupby(["home_norm", "away_norm", "commence_time"], as_index=False).agg({
        "match_id": "first", "home_team": "first", "away_team": "first",
        "observed_at": lambda v: v.max() if v.notna().all() else pd.NaT,
        **{col: "mean" for col in PROB_COLUMNS},
    })
    grouped[PROB_COLUMNS] = grouped[PROB_COLUMNS].div(grouped[PROB_COLUMNS].sum(axis=1), axis=0)
    return grouped[cols]


def the_odds_api_archive_snapshots(*, sport_key, competition, api_key=None, regions="eu", timeout=30,
                                   fetched_at=None, markets="h2h", on_response_headers=None):
    fetched_at = pd.Timestamp.now(tz="UTC") if fetched_at is None else pd.to_datetime(fetched_at, utc=True)
    events = _fetch_odds_events(sport_key, api_key=api_key, regions=regions, markets=markets,
                                timeout=timeout, on_response_headers=on_response_headers)
    q_rows, p_rows = _parse_odds_events(events, competition, fetched_at)
    if not q_rows:
        archive = pd.DataFrame(columns=ARCHIVE_COLUMNS)
    else:
        quotes = pd.DataFrame(q_rows)
        out = quotes.groupby(["match_id", "commence_time", "home_team", "away_team"], as_index=False).agg(
            books=("bookmaker", "nunique"), last_update=("observed_at", "max"),
            **{col: (col, "mean") for col in PROB_COLUMNS})
        out[PROB_COLUMNS] = out[PROB_COLUMNS].div(out[PROB_COLUMNS].sum(axis=1), axis=0)
        pin = quotes[quotes["bookmaker"].eq("pinnacle")].drop_duplicates("match_id").set_index("match_id")[PROB_COLUMNS]
        pin.columns = ["pinnacle_home", "pinnacle_draw", "pinnacle_away"]
        out = out.join(pin, on="match_id")
        out["fetched_at"] = out["observed_at"] = fetched_at.isoformat()
        out["competition"] = competition
        archive = out[ARCHIVE_COLUMNS].sort_values(["commence_time", "home_team"]).reset_index(drop=True)
    prices = (pd.DataFrame(p_rows, columns=PRICE_COLUMNS).sort_values(["commence_time", "home_team"]).reset_index(drop=True)
              if p_rows else pd.DataFrame(columns=PRICE_COLUMNS))
    return archive, prices


def _football_data_uk_season_code(season_start_year):
    return f"{season_start_year % 100:02d}{(season_start_year + 1) % 100:02d}"


def _football_data_csv(league_code, season_start_year, timeout=30, cache_dir=".cache/football-data-uk", use_cache=True):
    url = f"{FOOTBALL_DATA_UK_BASE}/{_football_data_uk_season_code(season_start_year)}/{league_code}.csv"
    content = cached_get(url, timeout=timeout, cache_dir=cache_dir if use_cache else None, max_age=cache_max_age(season_start_year))
    return pd.read_csv(io.StringIO(content))


def _uk_dates(df):
    dates = pd.to_datetime(df["Date"], dayfirst=True, errors="coerce", format="mixed")
    times = df["Time"].astype(str).str.strip() if "Time" in df else pd.Series("", index=df.index)
    has_time = times.str.fullmatch(r"\d{1,2}:\d{2}", na=False)
    if has_time.any():
        dates.loc[has_time] = pd.to_datetime(dates.loc[has_time].dt.strftime("%Y-%m-%d") + " " + times.loc[has_time], errors="coerce")
    return dates.dt.tz_localize("Europe/London", ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")


def _football_data_matches(df):
    required = {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"}
    if missing := required - set(df.columns):
        raise ValueError(f"football-data.co.uk CSV missing columns: {sorted(missing)}")
    out = df[["HomeTeam", "AwayTeam", "FTHG", "FTAG"]].rename(
        columns={"HomeTeam": "homeTeam", "AwayTeam": "awayTeam", "FTHG": "homeGoals", "FTAG": "awayGoals"}).copy()
    out["utcDate"] = _uk_dates(df)
    for col in ("homeGoals", "awayGoals"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["homeGoals", "awayGoals", "utcDate"]).sort_values("utcDate").reset_index(drop=True)
    out["status"] = "FINISHED"
    teams = pd.unique(out[["homeTeam", "awayTeam"]].to_numpy().ravel())
    out["matchday"] = np.arange(len(out)) // max(1, len(teams) // 2) + 1
    return out[["utcDate", "matchday", "status", "homeTeam", "awayTeam", "homeGoals", "awayGoals"]]


def fetch_football_data_uk_matches(*, league_code, season_start_year, timeout=30, cache_dir=".cache/football-data-uk", use_cache=True):
    return _football_data_matches(_football_data_csv(league_code, season_start_year, timeout, cache_dir, use_cache))


def match_odds(fixtures, odds, as_of):
    if odds is None or odds.empty or fixtures.empty:
        return {}
    cands = odds.copy()
    cands["kickoff"] = pd.to_datetime(cands["commence_time"], errors="coerce", utc=True)
    cands["observed_at"] = pd.to_datetime(cands["observed_at"], errors="coerce", utc=True)
    cands = cands[cands["observed_at"].le(pd.to_datetime(as_of, utc=True)) & cands["observed_at"].lt(cands["kickoff"])].copy()
    if cands.empty:
        return {}
    for side in ("home", "away"):
        cands[f"{side}_norm"] = cands[f"{side}_team"].map(normalize_team)
    cands["match_date"] = cands["kickoff"].dt.tz_convert("Europe/London").dt.date
    probs = cands[PROB_COLUMNS].apply(pd.to_numeric, errors="coerce")
    valid = np.isfinite(probs).all(axis=1) & probs.sum(axis=1).gt(0)
    cands = cands.loc[valid].copy()
    cands[PROB_COLUMNS] = probs.loc[valid].div(probs.loc[valid].sum(axis=1), axis=0)
    lookup = (cands.sort_values("observed_at").drop_duplicates(["home_norm", "away_norm", "match_date"], keep="last")
              .set_index(["home_norm", "away_norm", "match_date"]))
    matched = {}
    for row in fixtures.itertuples(index=False):
        key = (normalize_team(row.homeTeam), normalize_team(row.awayTeam), pd.to_datetime(row.utcDate, utc=True).tz_convert("Europe/London").date())
        if key in lookup.index:
            matched[(row.homeTeam, row.awayTeam)] = tuple(float(p) for p in lookup.loc[key, PROB_COLUMNS])
    return matched
