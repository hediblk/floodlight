from __future__ import annotations

from datetime import datetime, timedelta, timezone

LEAGUE_METRICS = ("title", "ucl", "releg")
UCL_METRICS = ("top8", "top24", "last16", "qf", "sf", "final", "title")
CLUB_FIELDS = ("rating", "attack", "defense")
FREEZE_DAYS = 2


def _utc(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _round(value):
    return None if value is None else round(float(value), 1)


def chance(value):
    if value is None:
        return None
    value = float(value)
    value = round(value, 1) if value < 10 else float(int(value + 0.5))
    return int(value) if value.is_integer() else value


def competition_values(data):
    if data["kind"] == "ucl":
        rows = [(t, [t["r16"], t["r16"] + t["playoff"], t["stages"]["round16"],
                     t["stages"]["quarterfinal"], t["stages"]["semifinal"], t["stages"]["final"], t["title"]]) for t in data["teams"]]
        metrics = UCL_METRICS
    else:
        rows = [(t, [t["title"], t["ucl"], t["releg"]]) for t in data["teams"]]
        metrics = LEAGUE_METRICS
    return metrics, [(team_key(t), t["name"], [chance(v) for v in vals]) for t, vals in rows]


def team_key(team):
    return team["id"] if team.get("id") is not None else team["slug"]


def season_key(season):
    return str(season).split("/")[0]


def _pad(series, length):
    return (series + [None] * (length - len(series)))[:length]


def add_point(history, data, date):
    metrics, rows = competition_values(data)
    if not history or history.get("season") != data["season"] or tuple(history.get("metrics", ())) != metrics:
        history = {"slug": data["slug"], "season": data["season"], "metrics": list(metrics), "dates": [], "cutoff": None, "teams": []}
    dates = history["dates"]
    if dates and date < dates[-1]:
        raise ValueError(f"{data['slug']}: {date} precedes the latest point ({dates[-1]}).")
    cutoff = data.get("data_cutoff")
    if not dates or (date != dates[-1] and cutoff != history["cutoff"]):
        dates.append(date)
    at = len(dates) - 1
    teams = {t["id"]: t for t in history["teams"]}
    for team_id, name, values in rows:
        if team_id not in teams:
            teams[team_id] = {"id": team_id, "name": name, **{m: [] for m in metrics}}
            history["teams"].append(teams[team_id])
        teams[team_id]["name"] = name
        for m, v in zip(metrics, values):
            teams[team_id][m] = _pad(teams[team_id][m], len(dates))
            teams[team_id][m][at] = v
    for team in history["teams"]:
        for m in metrics:
            team[m] = _pad(team[m], len(dates))
    history["cutoff"] = cutoff
    return history


def points(history):
    names = {t["id"]: t["name"] for t in history["teams"]}
    out = []
    for i, date in enumerate(history["dates"]):
        vals = {t["id"]: [t[m][i] for m in history["metrics"]] for t in history["teams"]}
        out.append({"date": date, "values": {k: r for k, r in vals.items() if any(v is not None for v in r)}})
    return out, names


def merge_points(earlier, later):
    if not later or later.get("season") != earlier["season"] or later["metrics"] != earlier["metrics"]:
        return earlier
    first, names = points(earlier)
    second, later_names = points(later)
    last = first[-1]["date"] if first else ""
    combined = first + [pt for pt in second if pt["date"] > last]
    names = {**names, **later_names}
    ids = list(dict.fromkeys([t["id"] for t in earlier["teams"]] + [t["id"] for t in later["teams"]]))
    return {
        **earlier, "dates": [pt["date"] for pt in combined],
        "cutoff": later["cutoff"] if len(combined) > len(first) else earlier["cutoff"],
        "teams": [{"id": tid, "name": names[tid], **{m: [pt["values"].get(tid, [None] * len(earlier["metrics"]))[idx] for pt in combined]
                                                     for idx, m in enumerate(earlier["metrics"])}} for tid in ids],
    }


def week_of(as_of):
    dt = _utc(as_of)
    return (dt.date() - timedelta(days=dt.weekday())).isoformat(), dt.weekday() < FREEZE_DAYS


def freeze_week(history, ratings, *, as_of, season, cutoff=None):
    monday, open_ = week_of(as_of)
    if not history or history.get("season") != season:
        history = {"season": season, "fields": list(CLUB_FIELDS), "weeks": []}
    weeks = history["weeks"]
    if not open_ or not ratings or any(w["date"] >= monday for w in weeks):
        return history, False
    weeks.append({"date": monday, "cutoff": cutoff, "clubs": {str(c): [_round(v) for v in vals] for c, vals in ratings.items()}})
    return history, True


def merge_weeks(earlier, later):
    if not later or later.get("season") != earlier["season"]:
        return earlier
    last = earlier["weeks"][-1]["date"] if earlier["weeks"] else ""
    return {**earlier, "weeks": earlier["weeks"] + [w for w in later["weeks"] if w["date"] > last]}


def run_month(as_of):
    return _utc(as_of).strftime("%Y-%m")


def add_run(history, ratings, *, as_of, season, cutoff=None, leagues=None):
    month = run_month(as_of)
    if not history or history.get("season") != season or history.get("month") != month:
        history = {"season": season, "month": month, "fields": list(CLUB_FIELDS), "runs": []}
    runs = history["runs"]
    if not ratings or (runs and _utc(runs[-1]["as_of"]) >= _utc(as_of)):
        return history, False
    runs.append({"as_of": as_of, "cutoff": cutoff, "leagues": dict(leagues or {}),
                 "clubs": {str(c): [_round(v) for v in vals] for c, vals in ratings.items()}})
    return history, True
