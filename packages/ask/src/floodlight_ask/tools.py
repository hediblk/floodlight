import functools
import json
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import UTC, datetime, timedelta
from importlib.resources import files
from typing import Literal

from agents import RunContextWrapper, function_tool

from . import calc
from .data import UnknownSubject, monday, season_year


@dataclass
class Registry:
    data: object
    weights: dict
    status: object
    namespace: str = "turn"
    facts: dict = dataclass_field(default_factory=dict)
    steps: dict = dataclass_field(default_factory=dict)
    charts: dict = dataclass_field(default_factory=dict)
    failed: bool = False

    def read(self, scope, source, tag="exact"):
        return Reading(self, scope, source, tag)


class Reading:
    def __init__(self, registry, scope, source, tag):
        self.registry, self.scope, self.source, self.tag = registry, scope, source, tag
        self.facts = []
        self.steps = []
        self.charts = []

    def fact(self, key, label, value, source, *, display=None):
        if value is None:
            return
        identifier = f"{self.registry.namespace}:{self.scope}:{key}"
        fact = {"id": identifier, "label": label, "value": str(value) if display is None else display,
                "source": source}
        self.registry.facts[identifier] = {**fact, "file": self.source, "tag": self.tag}
        self.facts.append(fact)

    def percent(self, key, label, value, source):
        if value is not None:
            self.fact(key, label, value, source, display=f"{value:.1%}")

    def working(self, steps):
        for i, text in enumerate(steps):
            identifier = f"{self.registry.namespace}:{self.scope}:step:{i + 1}"
            step = {"id": identifier, "text": text}
            self.registry.steps[identifier] = {**step, "file": self.source, "tag": self.tag}
            self.steps.append(step)

    def chart(self, key, kind, title, x, series, note=None):
        # Charts are drawn from the published values; the model only picks one by ID.
        identifier = f"{self.registry.namespace}:{self.scope}:chart:{key}"
        self.registry.charts[identifier] = {"type": kind, "title": title, "unit": "%", "x": list(x),
                                            "series": series, **({"note": note} if note else {})}
        self.charts.append({"id": identifier, "title": title})

    def result(self, **context):
        charts = {"charts": self.charts} if self.charts else {}
        return {**context, "tag": self.tag, "facts": self.facts, "steps": self.steps, **charts}


def tool_error(ctx, error):
    if isinstance(error, UnknownSubject):
        return "That fixture, club or baseline is absent from the published data."
    if isinstance(error, calc.CalculationUnavailable):
        return str(error)
    ctx.context.failed = True
    return "The published data read failed."


def read_tool(description):
    def decorate(read):
        @functools.wraps(read)
        async def as_json(*args, **kwargs):
            return json.dumps(await read(*args, **kwargs), ensure_ascii=False, default=str)

        return function_tool(as_json, description_override=description, use_docstring_info=False,
                             failure_error_function=tool_error)
    return decorate


def bar_series(label, chances, **extra):
    return {"label": label, "values": [round(p * 100, 2) for p in chances],
            "display": [f"{p:.1%}" for p in chances], **{key: value for key, value in extra.items() if value}}


def score_text(score):
    return "–".join(map(str, score))


def outcome_labels(row):
    return (f"{row['home']} win", "Draw", f"{row['away']} win")


def forecast_origin(row):
    if row.get("published"):
        return "Published before kickoff"
    if row.get("status") == "FINISHED":
        return "Reconstructed"
    return "Current forecast"


@read_tool("Read forecast, result, notes and ratings. For score questions quote the actual score's saved chance and the likeliest score and chance. "
           "For a win or loss compare both sides' observed xG and explain the limits of that evidence.")
async def get_match(ctx: RunContextWrapper[Registry], competition: str, fixture_id: int):
    r = ctx.context
    r.status(f"Reading fixture {fixture_id}…")
    row = await r.data.match(competition, fixture_id)
    source = f"matches/{competition}.json · fixture {fixture_id}"
    prefix = f"match:{competition}:{fixture_id}"
    out = r.read(prefix, source)
    sides = (row["home"], row["away"])
    for key, label in (("kickoff", "Kickoff"), ("at", "Forecast origin")):
        out.fact(key, label, row.get(key), key)
    if row.get("score") is not None:
        out.fact("score", "Final score", score_text(row["score"]), "score")
    for field, description in (("p", "forecast"), ("elo", "Elo alone"), ("xg_p", "on observed chances")):
        for i, (label, value) in enumerate(zip(outcome_labels(row), row.get(field, []))):
            out.percent(f"{field}:{i}", f"{label} · {description}", value, field)
    if row.get("p"):
        out.chart("p", "bar", f"{sides[0]} v {sides[1]} · forecast", outcome_labels(row),
                  [bar_series("Forecast", row["p"])])
    for field, description in (("exp", "expected goals · forecast"), ("xg", "observed xG")):
        for i, (side, value) in enumerate(zip(sides, row.get(field, []))):
            out.fact(f"{field}:{i}", f"{side} · {description}", value, field, display=f"{value:.2f}")
    for i, (h, a, p) in enumerate(row.get("top", [])):
        score = score_text((h, a))
        out.fact(f"top:{i}:score", "Likeliest score" if i == 0 else "Likely score", score, "top")
        out.percent(f"top:{i}", f"{score} · {'likeliest score' if i == 0 else 'forecast chance'}", p, "top")
    if row.get("call"):
        h, a, p = row["call"]
        out.fact("call:score", "Predicted score within the likeliest outcome", score_text((h, a)), "call")
        out.percent("call", f"{score_text((h, a))} · predicted score", p, "call")
    for field, label in (("btts", "Both teams score"), ("o25", "Over 2.5 goals"),
                         ("p_score", "Chance of the score that happened")):
        out.percent(field, label, row.get(field), field)
    notes_file = f"notes/{competition}.json"
    notes_data = await r.data.read(notes_file, optional=True)
    notes = (notes_data or {}).get("fixtures", {}).get(str(fixture_id), {})
    notes_read = r.read(f"{prefix}:notes", notes_file)
    for i, meeting in enumerate(notes.get("meetings", [])):
        label = f"{meeting['home']} v {meeting['away']} · {meeting['date']}"
        notes_read.fact(f"meeting:{i}", label, score_text(meeting["score"]), "meetings")
    return out.result(teams=sides, status=row["status"], origin=forecast_origin(row),
                      xg_source=(row.get("xg_source") or "understat") if "xg" in row else None,
                      diagnosis=row.get("miss"), notes=notes_read.result(
                          pre=notes.get("pre", []), post=notes.get("post", [])),
                      ratings=await match_ratings(r, row, competition, prefix))


async def match_ratings(r, row, competition, prefix):
    kickoff = datetime.fromisoformat(row["kickoff"])
    season = season_year((await r.data.competition(competition))["season"])
    months = {(kickoff.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"),
              kickoff.strftime("%Y-%m")}
    if row.get("score"):
        months.add((kickoff.replace(day=1) + timedelta(days=32)).strftime("%Y-%m"))
    runs = []
    for month in sorted(months):
        path = f"history/{season}/ratings/{month}.json"
        history = await r.data.read(path, optional=True)
        runs.extend((run, path, history["fields"]) for run in (history or {}).get("runs", []))
    before = [item for item in runs if datetime.fromisoformat(item[0]["as_of"]) < kickoff]
    after = [item for item in runs if item[0]["cutoff"] and
             datetime.fromisoformat(item[0]["cutoff"]) >= kickoff]
    result = []
    for choices, name in ((before[-1:], "before"), (after[:1] if row.get("score") else [], "after")):
        for run, path, fields in choices:
            out = r.read(f"{prefix}:ratings:{name}", path, "evidence")
            for side in ("home", "away"):
                for metric, value in zip(fields, run["clubs"].get(str(row[f"{side}_id"]), [])):
                    out.fact(f"{side}:{metric}", f"{row[side]} · {METRIC_NAMES[metric]} {name} kickoff",
                             value, "clubs", display=f"{value:.1f}")
            out.fact("league", f"League average overall rating {name} kickoff",
                     run["leagues"].get(competition), "leagues")
            result.append(out.result(as_of=run["as_of"], timing=name))
    return result


@read_tool("Read published post-match team statistics, timeline and shot data for a fixture when available.")
async def get_match_detail(ctx: RunContextWrapper[Registry], competition: str, fixture_id: int):
    r = ctx.context
    r.status(f"Reading match details for fixture {fixture_id}…")
    row = await r.data.match(competition, fixture_id)
    season = season_year((await r.data.competition(competition))["season"])
    path = f"match/{season}/{competition}/{fixture_id}.json"
    out = r.read(f"detail:{competition}:{fixture_id}", path)
    detail = await r.data.read(path, optional=True)
    if detail is None:
        return out.result(available=False)
    for stat, pair in detail.get("box", {}).items():
        for team, value in zip(("home", "away"), pair):
            label = f"{row[team]} · {stat.replace('_', ' ')}"
            if stat in {"possession", "pass_accuracy"}:
                out.percent(f"{stat}:{team}", label, value / 100, "box")
            else:
                out.fact(f"{stat}:{team}", label, value, "box", display=f"{value:g}")
    events, shots = [], []
    for i, event in enumerate(detail.get("events", [])):
        side = row["home" if event["side"] == "h" else "away"]
        label = f"{side} · {event['type'].replace('_', ' ')} · {', '.join(event['players'])}"
        out.fact(f"event:{i}", label, event["minute"], "events", display=event["clock"])
        events.append({"team": side, **event})
    for i, shot in enumerate(detail.get("shots", [])):
        minute, side, x, y, xg, result, situation, body, player, *_ = shot
        out.fact(f"shot:{i}:minute", f"{player} · shot minute", minute, "shots")
        out.fact(f"shot:{i}:xg", f"{player} · shot xG", xg, "shots", display=f"{xg:.2f}")
        for axis, location in (("x", x), ("y", y)):
            out.fact(f"shot:{i}:{axis}", f"{player} · shot location ({axis})", location, "shots",
                     display=f"{location:.2f}")
        shots.append({"team": row["home" if side == "h" else "away"], "player": player,
                      "minute": minute, "xg": xg, "result": result, "situation": situation, "body": body})
    for i, (label, value) in enumerate(zip(outcome_labels(row), detail.get("retro", []))):
        out.percent(f"retro:{i}", f"{label} · chances from observed shots", value, "retro")
    return out.result(available=True, providers=list(detail["sources"]), events=events, shots=shots)


@read_tool("Explain a favourite using that side's goal-model, Elo and combined win shares. For agreement quote the displayed gap in percentage points. "
           "If the split is unavailable, explain why and use the saved forecast from get_match.")
async def blend_breakdown(ctx: RunContextWrapper[Registry], competition: str, fixture_id: int):
    r = ctx.context
    r.status(f"Checking how the models combined for fixture {fixture_id}…")
    row = await r.data.match(competition, fixture_id)
    source = f"matches/{competition}.json · fixture {fixture_id}; calibrated_weights.json"
    at = row.get("at")
    if not (row.get("p") and row.get("elo") and at):
        return {"available": False, "reason": "The fixture lacks saved forecast or Elo probabilities."}
    if datetime.fromisoformat(at) < datetime.fromisoformat(r.weights["created_at"]):
        return {"available": False, "reason": "The forecast predates the available calibration."}
    # Reconstructed rows are generated with the current defaults at refresh. Require
    # a compatible forecast origin as well, so old receipts and replays use one rule.
    probs, steps = calc.invert_blend(row["p"], row["elo"], r.weights["no_odds_weights"])
    out = r.read(f"blend:{competition}:{fixture_id}", source)
    for i, label in enumerate(outcome_labels(row)):
        for key, qualifier, value in (("goal", "goal model alone", probs[i]),
                                      ("elo", "Elo alone", row["elo"][i]),
                                      ("p", "forecast", row["p"][i])):
            out.percent(f"{key}:{i}", f"{label} · {qualifier}", value, key if key != "goal" else "derived")
        gap, step = calc.display_gap(probs[i], row["elo"][i])
        out.fact(f"gap:{i}", f"{label} · gap between displayed model estimates", gap, "derived",
                 display=f"{gap:.1f} percentage points")
        steps.append(f"{label}. {step}")
    out.working(steps)
    return out.result(available=True, origin=forecast_origin(row))


@read_tool("Illustrate how the forecast's expected goals map to chances. Quote home win, draw and away win; the unblended goal estimates are unavailable.")
async def goals_to_chances(ctx: RunContextWrapper[Registry], competition: str, fixture_id: int):
    r = ctx.context
    r.status("Building a score grid from the expected goals…")
    row = await r.data.match(competition, fixture_id)
    if not row.get("exp"):
        return {"available": False, "reason": "The fixture has no saved expected goals."}
    home_goals, away_goals = row["exp"]
    engines = (await r.data.read("matchups.json"))["engines"]
    engine = engines["europe" if competition == "champions-league" else competition]
    probs, steps = calc.goal_chances(home_goals, away_goals, engine["rho"], engine["max_goals"])
    out = r.read(f"grid:{competition}:{fixture_id}",
                 f"matches/{competition}.json · fixture {fixture_id}; matchups.json", "method")
    for i, (label, value) in enumerate(zip(("Home win", "Draw", "Away win"), probs)):
        out.percent(str(i), f"{label} · illustrative score grid", value, "derived")
    out.working(steps)
    return out.result()


Topic = Literal["elo", "goals", "blend", "simulation", "xg", "ratings", "champions-league", "forecast-origins"]


@read_tool("Read a Floodlight method section and name it in the answer. Corpus-only answers have empty evidence and working IDs.")
async def method(ctx: RunContextWrapper[Registry], topic: Topic):
    r = ctx.context
    r.status("Reading Floodlight’s model notes…")
    title, _, content = files("floodlight_ask").joinpath("corpus", f"{topic}.md").read_text().partition("\n")
    return {"title": title.removeprefix("# "), "text": content.strip(), "tag": "method"}


METRIC_NAMES = {"rating": "overall rating", "attack": "attack rating", "defense": "defence rating"}
MATCH_TOOLS = [get_match, get_match_detail, blend_breakdown, goals_to_chances]

Metric = Literal["rating", "attack", "defense"]
LEAGUES = {"premier-league": "Premier League", "la-liga": "La Liga", "bundesliga": "Bundesliga",
           "serie-a": "Serie A", "ligue-1": "Ligue 1", "champions-league": "Champions League"}
STAGES = {"playoffs": "Knockout play-offs", "round16": "Round of 16", "quarterfinal": "Quarter-finals",
          "semifinal": "Semi-finals", "final": "Final"}


async def weekly_ranks(data, clubs, metric, baseline):
    if baseline is None:
        return {}, {}
    week = await data.week(baseline)
    field = (await data.weeks())["fields"].index(metric)
    values = {c["id"]: week["clubs"][str(c["id"])][field]
              for c in clubs["clubs"] if str(c["id"]) in week["clubs"]}
    return values, calc.ranks(values)


async def league_baseline(data, season, week):
    day = datetime.fromisoformat(week["date"])
    months = {day.strftime("%Y-%m"), (day + timedelta(days=1)).strftime("%Y-%m")}
    for month in sorted(months):
        path = f"history/{season}/ratings/{month}.json"
        history = await data.read(path, optional=True)
        for run in (history or {}).get("runs", []):
            if monday(run["as_of"]) == week["date"] and run["cutoff"] == week["cutoff"]:
                return run["leagues"], path
    return {}, None


def register_rating(out, club, metric, values, ranks):
    identifier, name = club["id"], club["name"]
    rank, value = club[f"{metric}_rank"], club[metric]
    out.fact("now", f"{name} · {METRIC_NAMES[metric]} today", value, metric, display=f"{value:.1f}")
    out.fact("rank", f"{name} · rank today", rank, f"{metric}_rank")
    if identifier not in values:
        return
    previous, previous_rank = values[identifier], ranks[identifier]
    out.fact("before", f"{name} · {METRIC_NAMES[metric]} at baseline", previous, "clubs",
             display=f"{previous:.1f}")
    out.fact("old_rank", f"{name} · rank at baseline", previous_rank, "derived")
    delta, value_step = calc.change(previous, value)
    move, rank_step = calc.change(previous_rank, rank, places=True)
    out.fact("change", f"{name} · rating change", delta, "derived", display=f"{delta:+.1f}")
    if delta < 0:
        out.fact("decrease", f"{name} · rating decrease", -delta, "derived", display=f"{-delta:.1f}")
    out.fact("places", f"{name} · places gained or lost", move, "derived", display=f"{move:+d}")
    out.working([f"{name}. {value_step}", f"{name}. {rank_step}"])


async def rating_report(r, clubs, club, metric, baseline, values, ranks, **context):
    season = season_year(clubs["season"])
    scope = f"ranking:{club['id']}:{metric}:{baseline}"
    source = "clubs.json"
    week = await r.data.week(baseline) if baseline else None
    if week:
        source += f" · history/{season}/clubs.json · {baseline}"
    out = r.read(scope, source, "evidence")
    register_rating(out, club, metric, values, ranks)
    league = club["league"]
    average_report = None
    if league:
        values_then, path = await league_baseline(r.data, season, week) if week else ({}, None)
        avg = r.read(f"{scope}:league", f"clubs.json · {path}" if path else "clubs.json", "evidence")
        current, prior = clubs["league_averages"].get(league), values_then.get(league)
        name = LEAGUES[league]
        avg.fact("now", f"{name} · average overall rating today", current, "league_averages")
        avg.fact("before", f"{name} · average overall rating at baseline", prior, "leagues")
        if current is not None and prior is not None:
            delta, step = calc.change(prior, current)
            avg.fact("change", f"{name} · average overall rating change", delta, "derived",
                     display=f"{delta:+.1f}")
            if delta < 0:
                avg.fact("decrease", f"{name} · average overall rating decrease", -delta, "derived",
                         display=f"{-delta:.1f}")
            avg.working([f"{name}. {step}"])
        average_report = avg.result(league=name)
    return out.result(club=club["name"], metric=METRIC_NAMES[metric], baseline=baseline,
                      cutoff=week["cutoff"] if week else None, league_average=average_report, **context)


@read_tool("Explain ranking movement since the attached Monday (null without a baseline). Compare the club and the neighbours it crossed, "
           "including both named leagues’ average changes. A ranking and a match forecast measure different things.")
async def club_rating_change(ctx: RunContextWrapper[Registry], club_id: int, metric: Metric, baseline: str | None):
    r = ctx.context
    r.status("Reading the club’s current and weekly ratings…")
    clubs = await r.data.read("clubs.json")
    club = await r.data.club(club_id)
    values, ranks = await weekly_ranks(r.data, clubs, metric, baseline)
    neighbours = []
    if club_id in values:
        current, previous = club[metric], values[club_id]
        for other in clubs["clubs"]:
            identifier = other["id"]
            if identifier == club_id or identifier not in values:
                continue
            was, now = values[identifier], other[metric]
            if previous <= was and current > now:
                relation = "passed"
            elif previous >= was and current < now:
                relation = "was passed by"
            else:
                continue
            neighbours.append(await rating_report(r, clubs, other, metric, baseline,
                                                  values, ranks, relation=relation))
    return await rating_report(r, clubs, club, metric, baseline, values, ranks, neighbours=neighbours)


@read_tool("List games since the ranking baseline or its cutoff when asked about results. Name each opponent and score with the queried club first.")
async def club_games(ctx: RunContextWrapper[Registry], club_id: int, since: str):
    r = ctx.context
    r.status("Reading the club’s recent results across competitions…")
    club = await r.data.club(club_id)
    week = await r.data.week(since)
    if week["cutoff"] is None:
        return {"available": False, "reason": "That week's results cut-off was not saved."}
    cutoff = datetime.fromisoformat(week["cutoff"])
    results = []
    for competition in await r.data.read("index.json"):
        slug = competition["slug"]
        path = f"matches/{slug}.json"
        payload = await r.data.read(path, optional=True)
        for row in (payload or {}).get("matches", []):
            if row.get("score") is None or club_id not in (row.get("home_id"), row.get("away_id")):
                continue
            if datetime.fromisoformat(row["kickoff"]) <= cutoff:
                continue
            out = r.read(f"games:{slug}:{row['id']}", path, "evidence")
            teams, day = f"{row['home']} v {row['away']}", row["kickoff"][:10]
            out.fact("day", f"{teams} · date", day, "kickoff")
            out.fact("score", f"{teams} · final score", score_text(row["score"]), "score")
            home = row["home_id"] == club_id
            opponent = row["away" if home else "home"]
            if not home and row["score"][0] != row["score"][1]:
                out.fact("club_score", f"{club['name']} v {opponent} · club score first",
                         score_text(row["score"][::-1]), "score")
            for side, value in zip(("home", "away"), row.get("xg", [])):
                out.fact(f"xg:{side}", f"{row[side]} · observed xG", value, "xg", display=f"{value:.2f}")
            results.append((row["kickoff"], out.result(competition=competition["name"], teams=teams,
                                                       opponent=opponent, date=day, fixture_id=row["id"])))
    return {"club": club["name"], "cutoff": week["cutoff"], "games": [item for _, item in sorted(results, key=lambda pair: pair[0])],
            "available": True, "tag": "evidence"}


async def find_club(r, name):
    clubs = await r.data.clubs_named(name)
    if len(clubs) > 1:
        return None, {"available": False, "reason": "Several published clubs match that name.",
                      "candidates": [club["name"] for club in clubs[:6]]}
    return clubs[0], None


def table_row(out, team, zones, level):
    key, name = team["id"], team["name"]
    out.fact(f"{key}:position", f"{name} · position", team["position"], "position")
    out.fact(f"{key}:points", f"{name} · points", team["points"], "points")
    if level == "brief":
        return
    out.fact(f"{key}:xpts", f"{name} · expected final points", team["xpts"], "xpts", display=f"{team['xpts']:.1f}")
    if level not in ("top", "bottom"):
        out.fact(f"{key}:played", f"{name} · games played", team["played"], "played")
        out.fact(f"{key}:gd", f"{name} · goal difference", team["gd"], "gd", display=f"{team['gd']:+d}")
    if level != "bottom":
        out.percent(f"{key}:title", f"{name} · title chance", team["title"] / 100, "title")
    for zone in {"top": zones[:1], "bottom": zones[-1:]}.get(level, zones):
        if zone["key"] in team:
            out.percent(f"{key}:{zone['key']}", f"{name} · {zone['label']} zone chance (places {zone['from']}–{zone['to']})",
                        team[zone["key"]] / 100, zone["key"])
    if level == "club":
        out.fact(f"{key}:xpos", f"{name} · expected finishing position", team["xpos"], "xpos",
                 display=f"{team['xpos']:.1f}")
        place = max(range(len(team["probs"])), key=team["probs"].__getitem__)
        out.fact(f"{key}:likeliest", f"{name} · likeliest finishing position", place + 1, "probs")
        out.percent(f"{key}:likeliest:p", f"{name} · chance of finishing {place + 1}", team["probs"][place] / 100, "probs")
        out.fact(f"{key}:range", f"{name} · final points range (10th to 90th percentile)", team["p10"], "p10",
                 display=f"{team['p10']}–{team['p90']}")


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


Competition = Literal["premier-league", "la-liga", "bundesliga", "serie-a", "ligue-1", "champions-league"]


@read_tool("Read a league table: position, points and, for a named club and its nearest rivals, games played, goal difference, "
           "expected points, finishing position and title, zone and relegation chances. Without a club, read the whole table with "
           "the four likeliest clubs for the title and each zone. Use cl_overview or cl_club for Champions League knockout chances.")
async def league_table(ctx: RunContextWrapper[Registry], competition: Competition, club: str | None):
    r = ctx.context
    r.status("Reading the league table and season projections…")
    league = await r.data.competition(competition)
    path = f"{competition}.json"
    data = await r.data.read(path)
    teams = sorted(data["teams"], key=lambda row: row["position"])
    if club is None:
        found = None
        rows = [(team, "brief") for team in teams]
    else:
        found, ambiguous = await find_club(r, club)
        if ambiguous:
            return ambiguous
        index = next((i for i, team in enumerate(teams) if team["id"] == found["id"]), None)
        if index is None:
            return {"available": False, "reason": f"{found['name']} is not in the {league['name']} table.",
                    "club_league": LEAGUES.get(found["league"])}
        rows = [(team, "club" if team is teams[index] else "rival") for team in teams[max(0, min(index - 2, len(teams) - 5)):][:5]]
    out = r.read(f"table:{competition}", path)
    out.fact("as_of", "Season forecast origin", data["as_of"], "as_of")
    out.fact("cutoff", "Results cut-off", data.get("data_cutoff"), "data_cutoff")
    out.fact("n", "Season simulations", data["n_sim"], "n_sim", display=f"{data['n_sim']:,}")
    zones = data.get("zones", [])
    for team, level in rows:
        table_row(out, team, zones, level)
    if found is not None:
        team = teams[index]
        places = [(i + 1, p) for i, p in enumerate(team["probs"]) if p >= 1]
        out.chart("positions", "bar", f"{team['name']} · finishing position", [ordinal(n) for n, _ in places],
                  [bar_series("Chance", [p / 100 for _, p in places])], "Places with at least a 1% chance.")
    if club is None:
        # The likeliest clubs for each race, ranked by chance rather than by current position.
        races = [("title", "title chance"), *((zone["key"], f"{zone['label']} zone chance (places {zone['from']}–{zone['to']})")
                                              for zone in zones)]
        listed = set()
        for key, label in races:
            likeliest = sorted((team for team in teams if team.get(key, 0) >= 1), key=lambda team: -team[key])[:4]
            if likeliest:
                out.chart(key, "bar", f"{league['name']} · {label}", [team["name"] for team in likeliest],
                          [bar_series(label[0].upper() + label[1:], [team[key] / 100 for team in likeliest],
                                      tone="red" if key == "releg" else None)])
            for team in likeliest:
                out.percent(f"{team['id']}:{key}", f"{team['name']} · {label}", team[key] / 100, key)
                if team["id"] in listed:
                    continue
                listed.add(team["id"])
                out.fact(f"{team['id']}:xpts", f"{team['name']} · expected final points", team["xpts"], "xpts",
                         display=f"{team['xpts']:.1f}")
    return out.result(competition=league["name"], season=league["season"], teams=len(teams),
                      club=found and found["name"])


@read_tool("List a club's upcoming fixtures with saved win, draw and loss chances from its side, or its recent results with its score first, "
           "across the domestic leagues and the Champions League. Use get_match with a listed competition and fixture_id for details.")
async def club_fixtures(ctx: RunContextWrapper[Registry], club: str, when: Literal["upcoming", "recent"], limit: int = 5):
    r = ctx.context
    r.status("Reading the club’s fixtures across competitions…")
    found, ambiguous = await find_club(r, club)
    if ambiguous:
        return ambiguous
    identifier, name = found["id"], found["name"]
    upcoming = when == "upcoming"
    rows = []
    for competition in await r.data.read("index.json"):
        payload = await r.data.read(f"matches/{competition['slug']}.json", optional=True)
        for row in (payload or {}).get("matches", []):
            finished = row["status"] == "FINISHED" and row.get("score") is not None
            if identifier in (row.get("home_id"), row.get("away_id")) and finished != upcoming:
                rows.append((competition, row))
    rows.sort(key=lambda pair: pair[1]["kickoff"], reverse=not upcoming)
    now = datetime.now(UTC)
    # Games that kicked off after the last refresh have no published result yet.
    awaiting = [f"{row['home']} v {row['away']} ({row['kickoff'][:10]})" for _, row in rows
                if upcoming and datetime.fromisoformat(row["kickoff"]) <= now]
    rows = [pair for pair in rows if not upcoming or datetime.fromisoformat(pair[1]["kickoff"]) > now]
    fixtures = []
    for competition, row in rows[:max(1, min(limit, 10))]:
        slug = competition["slug"]
        home = row["home_id"] == identifier
        opponent = row["away" if home else "home"]
        teams = f"{row['home']} v {row['away']}"
        out = r.read(f"fixtures:{identifier}:{slug}:{row['id']}", f"matches/{slug}.json · fixture {row['id']}",
                     "exact" if upcoming else "evidence")
        where = f"{name} at home" if home else f"{name} away"
        kickoff = datetime.fromisoformat(row["kickoff"])
        out.fact("day", f"{teams} · {competition['name']} · {where} · date", row["kickoff"][:10], "kickoff",
                 display=f"{kickoff:%a} {kickoff.day} {kickoff:%b}")
        if upcoming:
            labels = (f"{name} win", "Draw", f"{opponent} win")
            for key, label, value in zip(("win", "draw", "loss"), labels, (row.get("p") or [])[::1 if home else -1]):
                out.percent(key, f"{teams} · {label} · forecast", value, "p")
            extra = {"status": row["status"], "origin": forecast_origin(row) if row.get("p") else None}
        else:
            goals, against = row["score"] if home else row["score"][::-1]
            out.fact("score", f"{teams} · final score, {name} first", score_text((goals, against)), "score")
            extra = {"result": "win" if goals > against else "draw" if goals == against else "loss"}
        fixtures.append(out.result(competition=slug, competition_name=competition["name"], fixture_id=row["id"],
                                   opponent=opponent, venue="home" if home else "away",
                                   kickoff=row["kickoff"], **extra))
    return {"club": name, "when": when, "fixtures": fixtures, "available": True,
            **({"played_awaiting_result": awaiting} if awaiting else {}),
            "tag": "exact" if upcoming else "evidence"}


@read_tool("Quote the top three Champions League title chances and simulation count. For bracket questions compare its champion to today's favourite "
           "and use the Champions League method section to explain one permitted draw versus all simulated paths.")
async def cl_overview(ctx: RunContextWrapper[Registry]):
    r = ctx.context
    r.status("Reading the Champions League title chances and bracket…")
    path = "champions-league.json"
    data = await r.data.read(path)
    out = r.read("cl", path)
    out.fact("n", "Tournament simulations", data["n_sim"], "n_sim", display=f"{data['n_sim']:,}")
    out.fact("as_of", "Tournament forecast origin", data["as_of"], "as_of")
    out.fact("cutoff", "Results cut-off", data.get("data_cutoff"), "data_cutoff")
    leaders = sorted(data["teams"], key=lambda row: row["title"], reverse=True)
    bracket = data["bracket"]
    shown = leaders[:5]
    champion = next((team for team in leaders if team["name"] == bracket.get("champion")), None)
    if champion is not None and champion not in shown:
        shown.append(champion)
    for team in shown:
        out.percent(f"title:{team['key']}", f"{team['name']} · title chance", team["title"] / 100, "title")
    out.chart("title", "bar", "Champions League · title chance", [team["name"] for team in shown],
              [bar_series("Title chance", [team["title"] / 100 for team in shown])])
    return out.result(leaders=[team["name"] for team in leaders[:5]], champion=bracket.get("champion"),
                      bracket_note=bracket["note"])


@read_tool("Read a Champions League club's current stage and title chances, expected league-phase points and place, plus movement since the prior frozen Monday.")
async def cl_club(ctx: RunContextWrapper[Registry], club_id: int):
    r = ctx.context
    r.status("Reading the club’s Champions League forecast and weekly changes…")
    team = await r.data.cl_club(club_id)
    data = await r.data.read("champions-league.json")
    out = r.read(f"cl-club:{club_id}", "champions-league.json")
    name = team["name"]
    out.fact("xpts", f"{name} · expected league-phase points", team.get("xpts"), "xpts")
    out.fact("xpos", f"{name} · expected league-phase position", team.get("xpos"), "xpos")
    metrics = {"top8": ("Direct entry to the round of 16", team["r16"], "r16"),
               "top24": ("Top 24 in the league phase", sum((team["r16"], team["playoff"])), "derived"),
               "playoff": ("Knockout play-off place", team["playoff"], "playoff"),
               "out": ("Eliminated in the league phase", team["out"], "out"),
               "title": ("Wins the Champions League", team["title"], "title")}
    stage_keys = {"round16": "last16", "quarterfinal": "qf", "semifinal": "sf", "final": "final"}
    for stage, probability in team["stages"].items():
        metrics[stage_keys[stage]] = (f"Reaches the {STAGES[stage].lower()}", probability, "stages")
    for key, (label, probability, field) in metrics.items():
        out.percent(key, f"{name} · {label}", probability / 100, field)

    season = season_year(data["season"])
    path = f"history/{season}/champions-league.json"
    history = await r.data.read(path, optional=True)
    past_mondays = [week["date"] for week in (await r.data.weeks())["weeks"]
                    if week["date"] < monday(data["generated_at"])]
    baseline = past_mondays[-1] if past_mondays else None
    changes = r.read(f"cl-club:{club_id}:weekly", f"champions-league.json · {path}")
    if history and baseline:
        indices = [i for i, date in enumerate(history["dates"]) if date < baseline]
        old = next((row for row in history["teams"] if row.get("id") == club_id), {})
        steps = []
        for key, (label, probability, _) in metrics.items():
            if not indices or key not in old or old[key][indices[-1]] is None:
                continue
            prior = old[key][indices[-1]]
            current = int(probability + 0.5)  # The page compares with whole-point history.
            delta, step = calc.change(prior, current)
            changes.percent(f"{key}:before", f"{name} · {label} at baseline", prior / 100, key)
            changes.fact(key, f"{name} · {label} change", delta, "derived",
                         display=f"{delta:+g} percentage points")
            steps.append(f"{label}. {step}")
        changes.working(steps)
    return out.result(club=name, weekly=changes.result(baseline=baseline))


@read_tool("Read the two clubs, projected or observed winner, and saved advancement chance for a named Champions League bracket tie. Team order can be reversed.")
async def cl_tie(ctx: RunContextWrapper[Registry], stage: str, team1_id: int, team2_id: int):
    r = ctx.context
    r.status("Reading the Champions League bracket tie…")
    tie, note = await r.data.cl_tie(stage, team1_id, team2_id)
    out = r.read(f"cl-tie:{stage}:{tie['team1_id']}:{tie['team2_id']}", "champions-league.json · bracket")
    if tie.get("advance") is not None:
        out.percent("advance", f"{tie['winner']} · chance of advancing", tie["advance"] / 100, "advance")
    return out.result(teams=(tie["team1"], tie["team2"]), stage=STAGES.get(stage, stage),
                      winner=tie["winner"], observed=tie["observed"], bracket_note=note)


HistoryMetric = Literal["title", "ucl", "releg", "top8", "top24", "last16", "qf", "sf", "final"]
HISTORY_LABELS = {"title": "title chance", "ucl": "Champions League places chance", "releg": "relegation chance",
                  "top8": "top 8 chance", "top24": "top 24 chance", "last16": "chance of reaching the last 16",
                  "qf": "chance of reaching the quarter-finals", "sf": "chance of reaching the semi-finals",
                  "final": "chance of reaching the final"}


def short_day(iso):
    day = datetime.fromisoformat(iso)
    return f"{day.day} {day:%b}"


def saved(values, indices):
    return next(((i, values[i]) for i in indices if values[i] is not None), (None, None))


@read_tool("Read how a saved season or tournament chance moved day by day, from the season's first saved forecast or a since date "
           "(YYYY-MM-DD), for up to five named clubs or else the five likeliest today, with a line chart. Domestic metrics: title, "
           "ucl (Champions League places), releg. Champions League metrics: title, top8, top24, last16, qf, sf, final. "
           "History values are whole percentages, so they can differ slightly from today's table.")
async def forecast_history(ctx: RunContextWrapper[Registry], competition: Competition, metric: HistoryMetric,
                           clubs: list[str] | None, since: str | None):
    r = ctx.context
    r.status("Reading how the chances moved through the season…")
    league = await r.data.competition(competition)
    path = f"history/{season_year(league['season'])}/{competition}.json"
    history = await r.data.read(path, optional=True)
    if not history or metric not in history["metrics"]:
        return {"available": False, "reason": f"No saved {metric} history for the {league['name']}.",
                "metrics": (history or {}).get("metrics", [])}
    dates = history["dates"]
    first = next((i for i, day in enumerate(dates) if since is None or day >= since[:10]), None)
    if first is None:
        return {"available": False, "reason": "No saved forecast on or after that date.", "last_saved": dates[-1]}
    span = range(first, len(dates))
    if clubs:
        rows = []
        for name in clubs[:5]:
            found, ambiguous = await find_club(r, name)
            if ambiguous:
                return ambiguous
            row = next((team for team in history["teams"] if team.get("id") == found["id"]), None)
            if row is None:
                return {"available": False, "reason": f"{found['name']} has no saved {league['name']} history."}
            rows.append(row)
    else:
        latest = {team["name"]: saved(team[metric], reversed(span))[1] or 0 for team in history["teams"]}
        rows = sorted((team for team in history["teams"] if latest[team["name"]] >= 1),
                      key=lambda team: -latest[team["name"]])[:5]
    label = "title chance" if competition == "champions-league" and metric == "title" else HISTORY_LABELS[metric]
    out = r.read(f"history:{competition}:{metric}:{dates[first]}", path, "evidence")
    shown = lambda value: f"{round(value, 1):g}%"
    for team in rows:
        values, name, key = team[metric], team["name"], team.get("id")
        start, then = saved(values, span)
        end, now = saved(values, reversed(span))
        if start is None:
            continue
        out.fact(f"{key}:start", f"{name} · {label} on {short_day(dates[start])}", then, metric, display=shown(then))
        out.fact(f"{key}:now", f"{name} · {label} on {short_day(dates[end])}", now, metric, display=shown(now))
        change = round(now - then, 1)
        out.fact(f"{key}:change", f"{name} · {label} change since {short_day(dates[start])}", change, "derived",
                 display=f"{change:+g} percentage points")
        for kind, pick in (("high", max), ("low", min)):
            value = pick(values[i] for i in span if values[i] is not None)
            day = next(dates[i] for i in span if values[i] == value)
            out.fact(f"{key}:{kind}", f"{name} · {'highest' if kind == 'high' else 'lowest'} {label}, first on {short_day(day)}",
                     value, metric, display=shown(value))
    if not out.facts:
        return {"available": False, "reason": "Those clubs have no saved values in that period."}
    out.chart(metric, "line", f"{league['name']} · {label}", dates[first:],
              [{"label": team["name"], "id": team.get("id"), "values": team[metric][first:]} for team in rows],
              "Each point is that day's saved forecast, rounded to whole percentages.")
    return out.result(competition=league["name"], metric=label, first=dates[first], last=dates[-1],
                      saved_days=len(span), clubs=[team["name"] for team in rows])


RANKING_TOOLS = [club_rating_change, club_games]
CL_TOOLS = [cl_overview, cl_club, cl_tie]
TABLE_TOOLS = [league_table, club_fixtures, forecast_history]
