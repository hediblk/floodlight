from __future__ import annotations

from collections import deque
import json
import os
from pathlib import Path
import time
import warnings

import numpy as np
import pandas as pd
import requests

from standing_prediction.simulate import RESULT_DELAY, rank_table
from standing_prediction.utils import cache_max_age, cached_get, normalize_team, pair_lookup

BASE_URL = "https://api.football-data.org/v4"
MATCH_COLUMNS = ["id", "utcDate", "matchday", "status", "homeTeam", "awayTeam", "homeTeamId", "awayTeamId", "homeGoals", "awayGoals"]
STANDING_COLUMNS = ["position", "team", "played", "points", "goals_for", "goals_against", "goal_diff"]
OVERRIDE_COLUMNS = ["competition", "season", "home_team", "away_team", "status", "home_goals", "away_goals", "note"]
CANCELLED_STATUSES = {"CANCELLED", "CANCELED"}


class _FootballDataSession(requests.Session):
    # Ten requests per minute, shared by all competitions. Only real HTTP
    # attempts count, including retries. Cache hits never reach send().
    starts = deque(maxlen=10)

    def send(self, request, **kwargs):
        # Forecasts and squads run in sequence in separate Python processes.
        log = os.getenv("FOOTBALL_DATA_REQUEST_LOG")
        if log and not self.starts and Path(log).exists():
            self.starts.extend(json.loads(Path(log).read_text()))
        if len(self.starts) == self.starts.maxlen:
            delay = self.starts[0] + 61 - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        self.starts.append(time.monotonic())
        if log:
            Path(log).write_text(json.dumps(list(self.starts)))
        return super().send(request, **kwargs)


class FootballDataClient:
    def __init__(self, cache_dir=".cache/football-data", use_cache=True, max_age=None):
        self.api_key = os.getenv("FOOTBALL_DATA_API_KEY")
        if not self.api_key:
            raise ValueError("FOOTBALL_DATA_API_KEY is not set.")
        self.session = _FootballDataSession()
        self.session.headers.update({"X-Auth-Token": self.api_key})
        self.cache_dir = cache_dir if use_cache else None
        self.max_age = max_age

    def get(self, path, params=None):
        default = cache_max_age((params or {}).get("season"))
        content = cached_get(
            f"{BASE_URL}{path}", params=params, session=self.session, cache_dir=self.cache_dir,
            max_age=default if self.max_age is None or default is None else self.max_age,
        )
        return json.loads(content)


def fetch_standings(client, competition="PD", season=None):
    data = client.get(f"/competitions/{competition}/standings", params={"season": season} if season is not None else None)
    tables = data["standings"]
    table = next((s["table"] for s in tables if s.get("type") == "TOTAL"), tables[0]["table"])
    rows = [{"position": r["position"], "team": r["team"]["name"], "played": r["playedGames"],
             "points": r["points"], "goals_for": r["goalsFor"], "goals_against": r["goalsAgainst"],
             "goal_diff": r["goalDifference"]} for r in table]
    return pd.DataFrame(rows, columns=STANDING_COLUMNS)


def fetch_matches(client, competition="PD", season=None, status="FINISHED"):
    params = {k: v for k, v in (("status", status), ("season", season)) if v is not None}
    matches = client.get(f"/competitions/{competition}/matches", params=params)["matches"]
    rows = []
    for m in matches:
        ft = m.get("score", {}).get("fullTime", {})
        rows.append({
            "id": m.get("id"), "utcDate": m.get("utcDate"), "matchday": m.get("matchday"), "status": m.get("status"),
            "homeTeam": m["homeTeam"]["name"], "awayTeam": m["awayTeam"]["name"],
            "homeTeamId": m["homeTeam"].get("id"), "awayTeamId": m["awayTeam"].get("id"),
            "homeGoals": ft.get("home"), "awayGoals": ft.get("away"),
        })
    df = pd.DataFrame(rows, columns=MATCH_COLUMNS)
    df["utcDate"] = pd.to_datetime(df["utcDate"], errors="coerce", utc=True)
    return df


def load_fixture_overrides(path, competition, season):
    if path is None or not os.path.exists(path):
        return pd.DataFrame(columns=OVERRIDE_COLUMNS)
    overrides = pd.read_csv(path, dtype={"competition": str, "home_team": str, "away_team": str, "status": str, "note": str})
    if missing := set(OVERRIDE_COLUMNS) - set(overrides.columns):
        raise ValueError(f"Fixture overrides file is missing columns: {sorted(missing)}")
    return overrides[overrides["competition"].eq(competition) & overrides["season"].eq(season)].reset_index(drop=True)


def resolve_fixture_statuses(matches, overrides=None, *, strict=False):
    out = matches.copy()
    out["reported_status"] = out["status"]
    adjustments = []

    def record(i, reason):
        r = out.loc[i]
        adjustments.append({
            "home": r["homeTeam"], "away": r["awayTeam"],
            "kickoff": r["utcDate"].isoformat() if pd.notna(r["utcDate"]) else None,
            "reported_status": r["reported_status"], "used_status": r["status"],
            "score": None if r["status"] != "FINISHED" else f"{int(r['homeGoals'])}-{int(r['awayGoals'])}",
            "reason": reason,
        })

    for ov in (overrides if overrides is not None else pd.DataFrame(columns=OVERRIDE_COLUMNS)).itertuples(index=False):
        hit = out.index[out["homeTeam"].eq(ov.home_team) & out["awayTeam"].eq(ov.away_team)]
        if len(hit) != 1:
            raise ValueError(f"Fixture override {ov.home_team} v {ov.away_team} matches {len(hit)} fixtures.")
        status = str(ov.status).upper()
        if status == "FINISHED":
            goals = pd.to_numeric(pd.Series([ov.home_goals, ov.away_goals]), errors="coerce")
            if goals.isna().any() or (goals < 0).any() or (goals != goals.round()).any():
                raise ValueError(f"Fixture override {ov.home_team} v {ov.away_team} needs both scores.")
            out.loc[hit, ["homeGoals", "awayGoals"]] = goals.astype(int).tolist()
        elif status == "SCHEDULED":
            out.loc[hit, ["homeGoals", "awayGoals"]] = None
        else:
            raise ValueError("Fixture overrides may only set status FINISHED (with a score) or SCHEDULED.")
        out.loc[hit, "status"] = status
        record(hit[0], f"override: {ov.note}" if isinstance(ov.note, str) and ov.note else "override")

    pending = out["status"].eq(out["reported_status"])
    for i in out.index[pending & out["status"].eq("AWARDED")]:
        if pd.to_numeric(out.loc[i, ["homeGoals", "awayGoals"]], errors="coerce").isna().any():
            raise ValueError(f"Awarded fixture {out.loc[i, 'homeTeam']} v {out.loc[i, 'awayTeam']} has no score; "
                             "add it to the fixture overrides file.")
        out.loc[i, "status"] = "FINISHED"
        record(i, "awarded result counted as played")

    cancelled = pending & out["status"].isin(CANCELLED_STATUSES)
    if cancelled.any() and strict:
        names = ", ".join(f"{r.homeTeam} v {r.awayTeam}" for r in out[cancelled].itertuples())
        raise ValueError(f"Cancelled fixtures need an override in strict mode: {names}")
    for i in out.index[cancelled]:
        out.loc[i, ["status", "homeGoals", "awayGoals"]] = ["SCHEDULED", None, None]
        record(i, "cancelled; simulated as if it will be replayed")
    if adjustments:
        warnings.warn("; ".join(f"{a['home']} v {a['away']}: {a['reason']}" for a in adjustments), stacklevel=2)
    return out, adjustments


def fill_lagging_results(matches, standings, results, *, as_of=None, max_kickoff_gap=pd.Timedelta(days=2)):
    out = matches.copy()
    if "reported_status" not in out:
        out["reported_status"] = out["status"]
    as_of = pd.Timestamp.now(tz="UTC") if as_of is None else pd.to_datetime(as_of, utc=True)
    finished = out["status"].eq("FINISHED")
    counted = pd.concat([out.loc[finished, "homeTeam"], out.loc[finished, "awayTeam"]]).value_counts()
    table = standings.set_index("team")["played"]
    owed = (pd.to_numeric(table, errors="coerce") - counted.reindex(table.index).fillna(0)).to_dict()
    kickoffs = pd.to_datetime(out["utcDate"], utc=True, errors="coerce")
    lagging = ~finished & kickoffs.lt(as_of) & out["homeTeam"].map(owed).gt(0) & out["awayTeam"].map(owed).gt(0)
    if not lagging.any():
        return out, []
    results = results() if callable(results) else results
    if results is None or results.empty:
        return out, []
    source = pair_lookup(results)
    adjustments = []
    for i in kickoffs[lagging].sort_values().index:
        home, away = out.at[i, "homeTeam"], out.at[i, "awayTeam"]
        key = (normalize_team(home), normalize_team(away))
        if key not in source.index or owed[home] <= 0 or owed[away] <= 0:
            continue
        row = source.loc[key]
        goals = pd.to_numeric(pd.Series([row["homeGoals"], row["awayGoals"]]), errors="coerce")
        if goals.isna().any() or (goals < 0).any() or abs(pd.to_datetime(row["utcDate"], utc=True) - kickoffs[i]) > max_kickoff_gap:
            continue
        out.loc[i, ["homeGoals", "awayGoals"]] = goals.astype(int).tolist()
        out.loc[i, "status"] = "FINISHED"
        owed[home] -= 1
        owed[away] -= 1
        adjustments.append({
            "home": home, "away": away, "kickoff": kickoffs[i].isoformat(),
            "reported_status": out.at[i, "reported_status"], "used_status": "FINISHED",
            "score": f"{int(goals[0])}-{int(goals[1])}",
            "reason": "score from ESPN while football-data.org catches up",
        })
    if adjustments:
        warnings.warn("; ".join(f"{a['home']} v {a['away']}: {a['reason']}" for a in adjustments), stacklevel=2)
    return out, adjustments


def rewind_season(matches, standings, as_of, *, competition="PD", delay=RESULT_DELAY):
    as_of = pd.to_datetime(as_of, utc=True)
    out = matches.copy()
    kickoff = pd.to_datetime(out["utcDate"], utc=True, errors="coerce")
    later = out["status"].eq("FINISHED") & ~(kickoff + delay <= as_of)
    out.loc[later, ["homeGoals", "awayGoals"]] = None
    out.loc[later, "status"] = "SCHEDULED"
    if "reported_status" in out:
        out.loc[later, "reported_status"] = "SCHEDULED"
    teams = standings["team"].tolist()
    explained = standings_from_matches(matches, teams=teams).set_index("team")["points"]
    adjustments = (standings.set_index("team")["points"] - explained.reindex(teams)).astype(int)
    table = standings_from_matches(out, teams=teams)
    table["points"] += table["team"].map(adjustments).to_numpy()
    order = rank_table(table, played_matches=out[out["status"].eq("FINISHED")], competition=competition)
    table = table.set_index("team").loc[order].reset_index()
    table["position"] = np.arange(1, len(table) + 1)
    return out, table[STANDING_COLUMNS], {team: int(pts) for team, pts in adjustments.items() if pts}


def validate_schedule(matches, standings):
    for label, cols, df in (("Schedule", {"homeTeam", "awayTeam", "status", "homeGoals", "awayGoals"}, matches),
                            ("Standings", {"team", "position", "played", "goals_for", "goals_against"}, standings)):
        if missing := cols - set(df.columns):
            raise ValueError(f"{label} missing columns: {sorted(missing)}")
    if standings.empty or standings["team"].duplicated().any():
        raise ValueError("Standings must contain each team exactly once.")
    if sorted(pd.to_numeric(standings["position"], errors="coerce")) != list(range(1, len(standings) + 1)):
        raise ValueError("Standings positions must be a permutation of 1 through the number of teams.")
    stat_cols = ["played", "goals_for", "goals_against"]
    reported = standings.set_index("team")[stat_cols].apply(pd.to_numeric, errors="coerce")
    stats = reported.to_numpy(dtype=float)
    if not np.isfinite(stats).all() or (stats < 0).any() or (stats != np.floor(stats)).any():
        raise ValueError("Standings played and goal totals must be nonnegative integers.")
    teams = set(standings["team"])
    if unknown := (set(matches["homeTeam"]) | set(matches["awayTeam"])) - teams:
        raise ValueError(f"Schedule contains teams absent from standings: {sorted(unknown)}")
    if matches[["homeTeam", "awayTeam"]].duplicated().any():
        raise ValueError("Schedule contains duplicate home/away pairings.")
    expected = {(h, a) for h in teams for a in teams if h != a}
    actual = set(zip(matches["homeTeam"], matches["awayTeam"]))
    if actual != expected:
        raise ValueError(f"Incomplete double round-robin schedule: {len(expected - actual)} missing fixtures, {len(actual - expected)} invalid fixtures.")
    if matches["status"].isna().any():
        raise ValueError("Schedule contains fixtures without a status.")
    if unsupported := sorted(set(matches["status"]) & {"CANCELLED", "CANCELED", "AWARDED"}):
        raise ValueError(f"Cannot simulate fixtures with status {', '.join(unsupported)}; resolve their official results first.")
    finished = matches[matches["status"].eq("FINISHED")]
    scores = finished[["homeGoals", "awayGoals"]].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(scores).all() or (scores < 0).any() or (scores != np.floor(scores)).any():
        raise ValueError("Finished fixtures must have nonnegative integer scores.")
    totals = standings_from_matches(finished, teams=reported.index).set_index("team").reindex(reported.index)
    for col in stat_cols:
        if not totals[col].eq(reported[col]).all():
            raise ValueError(f"Finished fixture {col} totals disagree with standings; refresh the data before forecasting.")
    remaining = matches[~matches["status"].eq("FINISHED")].copy()
    live = remaining["status"].isin(["IN_PLAY", "PAUSED", "LIVE", "EXTRA_TIME", "PENALTY_SHOOTOUT"])
    if live.any():
        warnings.warn(f"{int(live.sum())} fixtures are in progress; they will be simulated from kickoff.", stacklevel=2)
    return remaining


def standings_from_matches(matches, teams=None):
    if teams is None:
        teams = pd.unique(matches[["homeTeam", "awayTeam"]].to_numpy().ravel())
    elif isinstance(teams, pd.DataFrame):
        teams = teams["team"]
    team_list = list(teams)
    idx = {t: i for i, t in enumerate(team_list)}
    n = len(team_list)
    finished = matches[matches["status"].eq("FINISHED")] if "status" in matches else matches
    if finished.empty:
        played = pts = gf = ga = np.zeros(n, dtype=int)
    else:
        hi, ai = finished["homeTeam"].map(idx), finished["awayTeam"].map(idx)
        if hi.isna().any() or ai.isna().any():
            raise ValueError("Match contains a team absent from the requested standings.")
        h, a = hi.to_numpy(dtype=int), ai.to_numpy(dtype=int)
        hg, ag = finished["homeGoals"].to_numpy(dtype=int), finished["awayGoals"].to_numpy(dtype=int)
        played = np.bincount(h, minlength=n) + np.bincount(a, minlength=n)
        gf = np.bincount(h, hg, n).astype(int) + np.bincount(a, ag, n).astype(int)
        ga = np.bincount(h, ag, n).astype(int) + np.bincount(a, hg, n).astype(int)
        pts = (np.bincount(h, np.where(hg > ag, 3, (hg == ag).astype(int)), n).astype(int)
               + np.bincount(a, np.where(ag > hg, 3, (hg == ag).astype(int)), n).astype(int))
    table = pd.DataFrame({"team": team_list, "played": played, "points": pts, "goals_for": gf, "goals_against": ga, "goal_diff": gf - ga})
    table = table.sort_values(["points", "goal_diff", "goals_for", "team"], ascending=[False, False, False, True]).reset_index(drop=True)
    table["position"] = np.arange(1, n + 1)
    return table[STANDING_COLUMNS]
