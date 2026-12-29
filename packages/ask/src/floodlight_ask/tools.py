from dataclasses import dataclass, field as dataclass_field
from datetime import UTC, datetime, timedelta
import functools
import json
import math
from typing import Literal

from agents import RunContextWrapper, function_tool

from .data import UnknownSubject, monday, season_year

METRIC_NAMES = {"rating": "overall rating", "attack": "attack rating", "defense": "defence rating"}
STAGES = {"playoffs": "Knockout play-offs", "round16": "Round of 16", "quarterfinal": "Quarter-finals",
          "semifinal": "Semi-finals", "final": "Final"}
HISTORY_LABELS = {"title": "title chance", "ucl": "Champions League places chance", "releg": "relegation chance",
                  "top8": "top 8 chance", "top24": "top 24 chance", "last16": "chance of reaching the last 16",
                  "qf": "chance of reaching the quarter-finals", "sf": "chance of reaching the semi-finals",
                  "final": "chance of reaching the final"}
CORPUS = {
    "blend": ("The blend",
              "Floodlight combines the goal model and Elo by weighting each estimate in log space, then normalizing the home-win, draw and away-win shares to sum to the whole. Weights are fitted in an explicit calibration run and loaded unchanged in daily forecasts. The published domestic forecasts omit direct bookmaker quotes. In Europe, earlier archived market evidence helps estimate relative league strengths.\n\nSources: Floodlight Model page, “The blend”, and PLAN.md, “One-time global weight calibration” and “Market-informed league levels”."),
    "champions-league": ("Champions League bracket and title chances",
                         "The representative bracket follows one permitted draw and picks the favourite in each tie. Future pairings are hypothetical. The overall title chance counts how often a club wins across all simulated paths, including different draws and scorelines. The representative champion can also be the overall favourite, but the two are free to differ.\n\nSources: Floodlight Model page, “Champions League”, and PLAN.md, “Tournament simulation”."),
    "elo": ("Elo",
            "Elo is Floodlight's results-only view of team strength. A result against a strong opponent changes the rating more when it is better or worse than expected. The model adjusts for home advantage and moves ratings toward average between seasons. Elo contributes a second estimate of home-win, draw and away-win chances alongside the goal model.\n\nSources: Floodlight Model page, “Elo” and “The blend”, and the repository README, “How it works”."),
    "forecast-origins": ("Forecast origins",
                         "A published pre-match forecast is a saved receipt from before kickoff. If no receipt is available for a played match, Floodlight may reconstruct it from a fit using results available at the start of the match day. Post-match scores, stats and shot data describe what happened.\n\nSources: Floodlight Model page, “Reading the numbers”, and the repository README, “Website”."),
    "goals": ("Goals and scorelines",
              "The goal model fits attack and defence strengths with more weight on recent games. It combines strengths fitted to goals and expected goals. The two teams' goal rates are pulled part of the way toward an average match, so the model does not expect extreme totals too often, and each side's goals vary a little less than a Poisson count, with a Dixon–Coles correction for the lowest scores. For the published forecast, the score grid is rescaled to match the final home-win, draw and away-win chances, then adjusted as little as possible so its over 2.5 goals and both-teams-score chances match their saved recalibration. The likeliest scores, predicted score and displayed expected goals all come from this final grid.\n\nSources: Floodlight Model page, “How it works”, and the repository README, “How it works”."),
    "ratings": ("Club strength ratings",
                "A club's overall rating is its expected share of points against an average European top-flight side at a neutral venue. The attack and defence columns compare those parts of team strength on the same scale. The Clubs page compares live ranks with a frozen Monday. The league averages show the overall level of the clubs in each league. Changes in that level or other clubs' ratings can move a club's rank. Results around a change are context and cannot isolate its cause.\n\nSources: the repository README, “Website”, and PLAN.md, “Champions League league offsets and a European club scale”."),
    "simulation": ("Season simulation",
                   "Floodlight plays out the remaining schedule many times. Each match starts with a home-win, draw or away-win draw from the blended probabilities, then takes a score from that outcome's goal grid. A simulation calculates the final points and table with the competition's tie-breakers. The share of runs in which a club finishes in a given place estimates its chance of that finish. The Champions League simulation also draws permitted knockout pairings and plays the ties.\n\nSources: Floodlight Model page, “How it works”, the repository README, “How it works”, and PLAN.md, “Tournament simulation”."),
    "xg": ("Expected goals",
           "Observed expected goals estimate the quality of the shots a team actually took. A close pair tells you the chances were roughly even. Shot totals and xG alone cannot explain the result. The forecast's expected goals are computed before the match from its final score distribution.\n\nSources: Floodlight Model page, “Expected goals”, and the repository README, “Website”."),
}

Topic = Literal["elo", "goals", "blend", "simulation", "xg", "ratings", "champions-league", "forecast-origins"]
Metric = Literal["rating", "attack", "defense"]
Competition = Literal["premier-league", "la-liga", "bundesliga", "serie-a", "ligue-1", "champions-league"]
HistoryMetric = Literal["title", "ucl", "releg", "top8", "top24", "last16", "qf", "sf", "final"]


class CalculationUnavailable(ValueError):
    pass


def invert_blend(p, elo, weights):
    if any(v <= 0 for v in (*p, *elo)):
        raise CalculationUnavailable("The saved probabilities are too rounded to reverse the blend.")
    main, ew = weights["main"], weights["elo"]
    tot = main + ew
    main, ew = main / tot, ew / tot
    terms = [math.exp((math.log(v) - ew * math.log(e)) / main) for v, e in zip(p, elo)]
    s = sum(terms)
    return [v / s for v in terms]


def display_gap(goal, elo):
    hi, lo = sorted((float(f"{100 * p:.1f}") for p in (goal, elo)), reverse=True)
    return round(hi - lo, 1)


def goal_chances(home, away, rho, max_goals=10):
    if not all(math.isfinite(n) and 0 < n <= 10 for n in (home, away)):
        raise CalculationUnavailable("Use goal estimates above zero and at most ten.")
    corr = {(0, 0): 1 - home * away * rho, (0, 1): 1 + home * rho, (1, 0): 1 + away * rho, (1, 1): 1 - rho}
    hm = [math.exp(-home) * home**g / math.factorial(g) for g in range(max_goals + 1)]
    am = [math.exp(-away) * away**g / math.factorial(g) for g in range(max_goals + 1)]
    shares = [0.0, 0.0, 0.0]
    for i, h in enumerate(hm):
        for j, a in enumerate(am):
            shares[0 if i > j else 1 if i == j else 2] += h * a * max(corr.get((i, j), 1), 0.0)
    tot = sum(shares)
    return [v / tot for v in shares]


def compute_ranks(values):
    ranks = {}
    for place, rating in enumerate(sorted(values.values(), reverse=True), 1):
        ranks.setdefault(rating, place)
    return {club: ranks[rating] for club, rating in values.items()}


@dataclass
class Registry:
    data: object
    weights: dict
    status: object
    namespace: str = "turn"
    facts: dict = dataclass_field(default_factory=dict)
    charts: dict = dataclass_field(default_factory=dict)
    failed: bool = False
    football: object = None
    football_reads: int = 0

    def read(self, scope, source, tag="exact"):
        return Reading(self, scope, source, tag)


class Reading:
    def __init__(self, registry, scope, source, tag):
        self.registry, self.scope, self.source, self.tag = registry, scope, source, tag
        self.facts, self.charts = [], []

    def fact(self, key, label, value, source, *, display=None):
        if value is None:
            return
        fid = f"{self.registry.namespace}:{self.scope}:{key}"
        fact = {"id": fid, "label": label, "value": str(value) if display is None else display, "source": source}
        self.registry.facts[fid] = {**fact, "file": self.source, "tag": self.tag}
        self.facts.append(fact)

    def percent(self, key, label, value, source):
        if value is not None:
            self.fact(key, label, value, source, display=f"{value:.1%}")

    def delta(self, prefix, label, before, after):
        d = after - before
        self.fact(prefix, f"{label} change", d, "derived", display=f"{d:+.1f}")
        if d < 0:
            self.fact(f"{prefix}:decrease" if prefix != "change" else "decrease", f"{label} decrease", -d, "derived", display=f"{-d:.1f}")

    def chart(self, key, kind, title, x, series, note=None):
        cid = f"{self.registry.namespace}:{self.scope}:chart:{key}"
        self.registry.charts[cid] = {"type": kind, "title": title, "unit": "%", "x": list(x), "series": series,
                                     **({"note": note} if note else {})}
        self.charts.append({"id": cid, "title": title})

    def result(self, **context):
        return {**context, "tag": self.tag, "facts": self.facts, **({"charts": self.charts} if self.charts else {})}


def tool_error(ctx, error):
    if isinstance(error, UnknownSubject):
        return "That fixture, club or baseline is absent from the published data."
    if isinstance(error, CalculationUnavailable):
        return str(error)
    ctx.context.failed = True
    return "The published data read failed."


def read_tool(description):
    def decorate(fn):
        @functools.wraps(fn)
        async def as_json(*args, **kwargs):
            return json.dumps(await fn(*args, **kwargs), ensure_ascii=False, default=str)
        return function_tool(as_json, description_override=description, use_docstring_info=False, failure_error_function=tool_error)
    return decorate


def bar_series(label, chances, **extra):
    return {"label": label, "values": [round(p * 100, 2) for p in chances], "display": [f"{p:.1%}" for p in chances],
            **{k: v for k, v in extra.items() if v}}


score_text = lambda s: "–".join(map(str, s))
outcome_labels = lambda r: (f"{r['home']} win", "Draw", f"{r['away']} win")
forecast_origin = lambda r: "Published before kickoff" if r.get("published") else ("Reconstructed" if r.get("status") == "FINISHED" else "Current forecast")
short_day = lambda iso: f"{(d := datetime.fromisoformat(iso)).day} {d:%b}"
ordinal = lambda n: f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


async def _rating_runs(data, season, months):
    runs = []
    for month in sorted(months):
        path = f"history/{season}/ratings/{month}.json"
        hist = await data.read(path, optional=True)
        runs.extend((run, path, hist["fields"]) for run in (hist or {}).get("runs", []))
    return runs


@read_tool("Read forecast, result, notes and ratings. For score questions quote the actual score's saved chance and the likeliest score and chance. "
           "For a win or loss compare both sides' observed xG and explain the limits of that evidence.")
async def get_match(ctx: RunContextWrapper[Registry], competition: str, fixture_id: int):
    r = ctx.context
    r.status(f"Reading fixture {fixture_id}…")
    row = await r.data.match(competition, fixture_id)
    prefix = f"match:{competition}:{fixture_id}"
    out = r.read(prefix, f"matches/{competition}.json · fixture {fixture_id}")
    sides = (row["home"], row["away"])
    for k, lbl in (("kickoff", "Kickoff"), ("at", "Forecast origin")):
        out.fact(k, lbl, row.get(k), k)
    if row.get("score") is not None:
        out.fact("score", "Final score", score_text(row["score"]), "score")
    for field, desc in (("p", "forecast"), ("elo", "Elo alone"), ("xg_p", "on observed chances")):
        for i, (lbl, val) in enumerate(zip(outcome_labels(row), row.get(field, []))):
            out.percent(f"{field}:{i}", f"{lbl} · {desc}", val, field)
    if row.get("p"):
        out.chart("p", "bar", f"{sides[0]} v {sides[1]} · forecast", outcome_labels(row), [bar_series("Forecast", row["p"])])
    for field, desc in (("exp", "expected goals · forecast"), ("xg", "observed xG")):
        for i, (side, val) in enumerate(zip(sides, row.get(field, []))):
            out.fact(f"{field}:{i}", f"{side} · {desc}", val, field, display=f"{val:.2f}")
    for i, (h, a, p) in enumerate(row.get("top", [])):
        sc = score_text((h, a))
        out.fact(f"top:{i}:score", "Likeliest score" if i == 0 else "Likely score", sc, "top")
        out.percent(f"top:{i}", f"{sc} · {'likeliest score' if i == 0 else 'forecast chance'}", p, "top")
    if row.get("call"):
        h, a, p = row["call"]
        sc = score_text((h, a))
        out.fact("call:score", "Predicted score within the likeliest outcome", sc, "call")
        out.percent("call", f"{sc} · predicted score", p, "call")
    for field, lbl in (("btts", "Both teams score"), ("o25", "Over 2.5 goals"), ("p_score", "Chance of the score that happened")):
        out.percent(field, lbl, row.get(field), field)
    notes_file = f"notes/{competition}.json"
    notes = ((await r.data.read(notes_file, optional=True)) or {}).get("fixtures", {}).get(str(fixture_id), {})
    notes_read = r.read(f"{prefix}:notes", notes_file)
    for i, m in enumerate(notes.get("meetings", [])):
        notes_read.fact(f"meeting:{i}", f"{m['home']} v {m['away']} · {m['date']}", score_text(m["score"]), "meetings")
    return out.result(teams=sides, status=row["status"], origin=forecast_origin(row),
                      xg_source=(row.get("xg_source") or "understat") if "xg" in row else None,
                      diagnosis=row.get("miss"), notes=notes_read.result(pre=notes.get("pre", []), post=notes.get("post", [])),
                      ratings=await match_ratings(r, row, competition, prefix))


async def match_ratings(r, row, competition, prefix):
    ko = datetime.fromisoformat(row["kickoff"]).astimezone(UTC)
    season = season_year((await r.data.competition(competition))["season"])

    async def load_month(day):
        return await _rating_runs(r.data, season, {day.strftime("%Y-%m")})

    def before_kickoff(runs):
        return [x for x in runs if datetime.fromisoformat(x[0]["as_of"]) < ko]

    def includes_result(runs):
        return [x for x in runs if x[0]["cutoff"] and datetime.fromisoformat(x[0]["cutoff"]) >= ko]

    first = ko.replace(day=1)
    runs = await load_month(ko)
    before = before_kickoff(runs) or before_kickoff(await load_month(first - timedelta(days=1)))
    after = []
    if row.get("score"):
        after = includes_result(runs) or includes_result(await load_month(first + timedelta(days=32)))
    result = []
    for choices, name in ((before[-1:], "before"), (after[:1], "after")):
        for run, path, fields in choices:
            out = r.read(f"{prefix}:ratings:{name}", path, "evidence")
            for side in ("home", "away"):
                for metric, val in zip(fields, run["clubs"].get(str(row[f"{side}_id"]), [])):
                    out.fact(f"{side}:{metric}", f"{row[side]} · {METRIC_NAMES[metric]} {name} kickoff", val, "clubs", display=f"{val:.1f}")
            out.fact("league", f"League average overall rating {name} kickoff", run["leagues"].get(competition), "leagues")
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
        for team, val in zip(("home", "away"), pair):
            lbl = f"{row[team]} · {stat.replace('_', ' ')}"
            out.percent(f"{stat}:{team}", lbl, val / 100, "box") if stat in {"possession", "pass_accuracy"} else out.fact(f"{stat}:{team}", lbl, val, "box", display=f"{val:g}")
    events, shots = [], []
    for i, e in enumerate(detail.get("events", [])):
        side = row["home" if e["side"] == "h" else "away"]
        out.fact(f"event:{i}", f"{side} · {e['type'].replace('_', ' ')} · {', '.join(e['players'])}", e["minute"], "events", display=e["clock"])
        events.append({"team": side, **e})
    for i, s in enumerate(detail.get("shots", [])):
        minute, side, x, y, xg, result, sit, body, player, *_ = s
        out.fact(f"shot:{i}:minute", f"{player} · shot minute", minute, "shots")
        out.fact(f"shot:{i}:xg", f"{player} · shot xG", xg, "shots", display=f"{xg:.2f}")
        for axis, loc in (("x", x), ("y", y)):
            out.fact(f"shot:{i}:{axis}", f"{player} · shot location ({axis})", loc, "shots", display=f"{loc:.2f}")
        shots.append({"team": row["home" if side == "h" else "away"], "player": player, "minute": minute,
                      "xg": xg, "result": result, "situation": sit, "body": body})
    for i, (lbl, val) in enumerate(zip(outcome_labels(row), detail.get("retro", []))):
        out.percent(f"retro:{i}", f"{lbl} · chances from observed shots", val, "retro")
    return out.result(available=True, providers=list(detail["sources"]), events=events, shots=shots)


@read_tool("Explain a favourite using that side's goal-model, Elo and combined win shares. For agreement quote the displayed gap in percentage points. "
           "If the split is unavailable, explain why and use the saved forecast from get_match.")
async def blend_breakdown(ctx: RunContextWrapper[Registry], competition: str, fixture_id: int):
    r = ctx.context
    r.status(f"Checking how the models combined for fixture {fixture_id}…")
    row = await r.data.match(competition, fixture_id)
    at = row.get("at")
    if not (row.get("p") and row.get("elo") and at):
        return {"available": False, "reason": "The fixture lacks saved forecast or Elo probabilities."}
    if datetime.fromisoformat(at) < datetime.fromisoformat(r.weights["created_at"]):
        return {"available": False, "reason": "The forecast predates the available calibration."}
    probs = invert_blend(row["p"], row["elo"], r.weights["no_odds_weights"])
    out = r.read(f"blend:{competition}:{fixture_id}", f"matches/{competition}.json · fixture {fixture_id}; calibrated_weights.json")
    for i, lbl in enumerate(outcome_labels(row)):
        for k, q, v in (("goal", "goal model alone", probs[i]), ("elo", "Elo alone", row["elo"][i]), ("p", "forecast", row["p"][i])):
            out.percent(f"{k}:{i}", f"{lbl} · {q}", v, k if k != "goal" else "derived")
        gap = display_gap(probs[i], row["elo"][i])
        out.fact(f"gap:{i}", f"{lbl} · gap between displayed model estimates", gap, "derived", display=f"{gap:.1f} percentage points")
    return out.result(available=True, origin=forecast_origin(row))


@read_tool("Illustrate how the forecast's expected goals map to chances. Quote home win, draw and away win; the unblended goal estimates are unavailable.")
async def goals_to_chances(ctx: RunContextWrapper[Registry], competition: str, fixture_id: int):
    r = ctx.context
    r.status("Building a score grid from the expected goals…")
    row = await r.data.match(competition, fixture_id)
    if not row.get("exp"):
        return {"available": False, "reason": "The fixture has no saved expected goals."}
    engines = (await r.data.read("matchups.json"))["engines"]
    eng = engines["europe" if competition == "champions-league" else competition]
    probs = goal_chances(*row["exp"], eng["rho"], eng["max_goals"])
    out = r.read(f"grid:{competition}:{fixture_id}", f"matches/{competition}.json · fixture {fixture_id}; matchups.json", "method")
    for i, (lbl, val) in enumerate(zip(("Home win", "Draw", "Away win"), probs)):
        out.percent(str(i), f"{lbl} · illustrative score grid", val, "derived")
    return out.result()


@read_tool("Read a Floodlight method section and name it in the answer. Corpus-only answers have empty evidence IDs.")
async def method(ctx: RunContextWrapper[Registry], topic: Topic):
    ctx.context.status("Reading Floodlight’s model notes…")
    title, text = CORPUS[topic]
    return {"title": title, "text": text, "tag": "method"}


async def _weekly_ranks(data, clubs, metric, baseline):
    if baseline is None:
        return {}, {}
    week = await data.week(baseline)
    field = (await data.weeks())["fields"].index(metric)
    values = {c["id"]: week["clubs"][str(c["id"])][field] for c in clubs["clubs"] if str(c["id"]) in week["clubs"]}
    return values, compute_ranks(values)


async def _league_baseline(data, season, week):
    day = datetime.fromisoformat(week["date"])
    for run, path, _ in await _rating_runs(data, season, {day.strftime("%Y-%m"), (day + timedelta(days=1)).strftime("%Y-%m")}):
        if monday(run["as_of"]) == week["date"] and run["cutoff"] == week["cutoff"]:
            return run["leagues"], path
    return {}, None


async def _rating_report(r, clubs, club, metric, baseline, values, ranks, **context):
    season, cid, name = season_year(clubs["season"]), club["id"], club["name"]
    scope = f"ranking:{cid}:{metric}:{baseline}"
    week = await r.data.week(baseline) if baseline else None
    out = r.read(scope, f"clubs.json · history/{season}/clubs.json · {baseline}" if week else "clubs.json", "evidence")
    rank, val = club[f"{metric}_rank"], club[metric]
    out.fact("now", f"{name} · {METRIC_NAMES[metric]} today", val, metric, display=f"{val:.1f}")
    out.fact("rank", f"{name} · rank today", rank, f"{metric}_rank")
    if cid in values:
        prev, prev_rank = values[cid], ranks[cid]
        out.fact("before", f"{name} · {METRIC_NAMES[metric]} at baseline", prev, "clubs", display=f"{prev:.1f}")
        out.fact("old_rank", f"{name} · rank at baseline", prev_rank, "derived")
        out.delta("change", f"{name} · rating", prev, val)
        out.fact("places", f"{name} · places gained or lost", prev_rank - rank, "derived", display=f"{prev_rank - rank:+d}")
    avg_report = None
    if league := club["league"]:
        vals_then, path = await _league_baseline(r.data, season, week) if week else ({}, None)
        avg = r.read(f"{scope}:league", f"clubs.json · {path}" if path else "clubs.json", "evidence")
        cur, prior = clubs["league_averages"].get(league), vals_then.get(league)
        lname = (await r.data.competition(league))["name"]
        avg.fact("now", f"{lname} · average overall rating today", cur, "league_averages")
        avg.fact("before", f"{lname} · average overall rating at baseline", prior, "leagues")
        if cur is not None and prior is not None:
            avg.delta("change", f"{lname} · average overall rating", prior, cur)
        avg_report = avg.result(league=lname)
    return out.result(club=name, metric=METRIC_NAMES[metric], baseline=baseline,
                      cutoff=week["cutoff"] if week else None, league_average=avg_report, **context)


@read_tool("Explain ranking movement since the attached Monday (null without a baseline). Compare the club and the neighbours it crossed, "
           "including both named leagues’ average changes. A ranking and a match forecast measure different things.")
async def club_rating_change(ctx: RunContextWrapper[Registry], club_id: int, metric: Metric, baseline: str | None):
    r = ctx.context
    r.status("Reading the club’s current and weekly ratings…")
    clubs, club = await r.data.read("clubs.json"), await r.data.club(club_id)
    values, ranks = await _weekly_ranks(r.data, clubs, metric, baseline)
    neighbours = []
    if club_id in values:
        cur, prev = club[metric], values[club_id]
        for other in clubs["clubs"]:
            oid = other["id"]
            if oid == club_id or oid not in values:
                continue
            was, now = values[oid], other[metric]
            rel = "passed" if prev <= was and cur > now else ("was passed by" if prev >= was and cur < now else None)
            if rel:
                neighbours.append(await _rating_report(r, clubs, other, metric, baseline, values, ranks, relation=rel))
    return await _rating_report(r, clubs, club, metric, baseline, values, ranks, neighbours=neighbours)


@read_tool("List games since the ranking baseline or its cutoff when asked about results. Name each opponent and score with the queried club first.")
async def club_games(ctx: RunContextWrapper[Registry], club_id: int, since: str):
    r = ctx.context
    r.status("Reading the club’s recent results across competitions…")
    club, week = await r.data.club(club_id), await r.data.week(since)
    if week["cutoff"] is None:
        return {"available": False, "reason": "That week's results cut-off was not saved."}
    cutoff, results = datetime.fromisoformat(week["cutoff"]), []
    for comp, matches in await r.data.match_files():
        slug, path = comp["slug"], f"matches/{comp['slug']}.json"
        for row in matches:
            if row["status"] != "FINISHED" or row.get("score") is None:
                continue
            if club_id not in (row.get("home_id"), row.get("away_id")) or datetime.fromisoformat(row["kickoff"]) <= cutoff:
                continue
            out = r.read(f"games:{slug}:{row['id']}", path, "evidence")
            teams, day = f"{row['home']} v {row['away']}", row["kickoff"][:10]
            out.fact("day", f"{teams} · date", day, "kickoff")
            out.fact("score", f"{teams} · final score", score_text(row["score"]), "score")
            home = row["home_id"] == club_id
            opp = row["away" if home else "home"]
            if not home and row["score"][0] != row["score"][1]:
                out.fact("club_score", f"{club['name']} v {opp} · club score first", score_text(row["score"][::-1]), "score")
            for side, val in zip(("home", "away"), row.get("xg", [])):
                out.fact(f"xg:{side}", f"{row[side]} · observed xG", val, "xg", display=f"{val:.2f}")
            results.append((row["kickoff"], out.result(competition=comp["name"], teams=teams, opponent=opp, date=day, fixture_id=row["id"])))
    return {"club": club["name"], "cutoff": week["cutoff"], "games": [x for _, x in sorted(results, key=lambda p: p[0])],
            "available": True, "tag": "evidence"}


async def _find_club(r, name):
    clubs = await r.data.clubs_named(name)
    if len(clubs) > 1:
        return None, {"available": False, "reason": "Several published clubs match that name.", "candidates": [c["name"] for c in clubs[:6]]}
    return clubs[0], None


def _table_row(out, team, zones, level):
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
    for z in {"top": zones[:1], "bottom": zones[-1:]}.get(level, zones):
        if z["key"] in team:
            out.percent(f"{key}:{z['key']}", f"{name} · {z['label']} zone chance (places {z['from']}–{z['to']})", team[z["key"]] / 100, z["key"])
    if level == "club":
        out.fact(f"{key}:xpos", f"{name} · expected finishing position", team["xpos"], "xpos", display=f"{team['xpos']:.1f}")
        place = max(range(len(team["probs"])), key=team["probs"].__getitem__)
        out.fact(f"{key}:likeliest", f"{name} · likeliest finishing position", place + 1, "probs")
        out.percent(f"{key}:likeliest:p", f"{name} · chance of finishing {place + 1}", team["probs"][place] / 100, "probs")
        out.fact(f"{key}:range", f"{name} · final points range (10th to 90th percentile)", team["p10"], "p10", display=f"{team['p10']}–{team['p90']}")


@read_tool("Read a league table: position, points and, for a named club and its nearest rivals, games played, goal difference, "
           "expected points, finishing position and title, zone and relegation chances. Without a club, read the whole table with "
           "the four likeliest clubs for the title and each zone. Use cl_overview or cl_club for Champions League knockout chances.")
async def league_table(ctx: RunContextWrapper[Registry], competition: Competition, club: str | None):
    r = ctx.context
    r.status("Reading the league table and season projections…")
    league, path = await r.data.competition(competition), f"{competition}.json"
    data = await r.data.read(path)
    teams = sorted(data["teams"], key=lambda x: x["position"])
    found = None
    if club is None:
        rows = [(t, "brief") for t in teams]
    else:
        found, ambig = await _find_club(r, club)
        if ambig:
            return ambig
        idx = next((i for i, t in enumerate(teams) if t["id"] == found["id"]), None)
        if idx is None:
            club_lg = (await r.data.competition(found["league"]))["name"] if found.get("league") else None
            return {"available": False, "reason": f"{found['name']} is not in the {league['name']} table.", "club_league": club_lg}
        rows = [(t, "club" if t is teams[idx] else "rival") for t in teams[max(0, min(idx - 2, len(teams) - 5)):][:5]]
    out = r.read(f"table:{competition}", path)
    out.fact("as_of", "Season forecast origin", data["as_of"], "as_of")
    out.fact("cutoff", "Results cut-off", data.get("data_cutoff"), "data_cutoff")
    out.fact("n", "Season simulations", data["n_sim"], "n_sim", display=f"{data['n_sim']:,}")
    zones = data.get("zones", [])
    for t, lvl in rows:
        _table_row(out, t, zones, lvl)
    if found is not None:
        team = teams[idx]
        places = [(i + 1, p) for i, p in enumerate(team["probs"]) if p >= 1]
        out.chart("positions", "bar", f"{team['name']} · finishing position", [ordinal(n) for n, _ in places],
                  [bar_series("Chance", [p / 100 for _, p in places])], "Places with at least a 1% chance.")
    else:
        races = [("title", "title chance"), *((z["key"], f"{z['label']} zone chance (places {z['from']}–{z['to']})") for z in zones)]
        listed = set()
        for key, lbl in races:
            top = sorted((t for t in teams if t.get(key, 0) >= 1), key=lambda t: -t[key])[:4]
            if top:
                out.chart(key, "bar", f"{league['name']} · {lbl}", [t["name"] for t in top],
                          [bar_series(lbl[0].upper() + lbl[1:], [t[key] / 100 for t in top], tone="red" if key == "releg" else None)])
            for t in top:
                out.percent(f"{t['id']}:{key}", f"{t['name']} · {lbl}", t[key] / 100, key)
                if t["id"] not in listed:
                    listed.add(t["id"])
                    out.fact(f"{t['id']}:xpts", f"{t['name']} · expected final points", t["xpts"], "xpts", display=f"{t['xpts']:.1f}")
    return out.result(competition=league["name"], season=league["season"], teams=len(teams), club=found and found["name"])


@read_tool("List a club's upcoming fixtures with saved win, draw and loss chances from its side, or its recent results with its score first, "
           "across the domestic leagues and the Champions League. Use get_match with a listed competition and fixture_id for details.")
async def club_fixtures(ctx: RunContextWrapper[Registry], club: str, when: Literal["upcoming", "recent"], limit: int = 5):
    r = ctx.context
    r.status("Reading the club’s fixtures across competitions…")
    found, ambig = await _find_club(r, club)
    if ambig:
        return ambig
    cid, name, upcoming = found["id"], found["name"], when == "upcoming"
    files = await r.data.match_files()
    now, rows, awaiting = datetime.now(UTC), [], []
    for comp, matches in files:
        for row in matches:
            if cid not in (row.get("home_id"), row.get("away_id")):
                continue
            if upcoming:
                if (row.get("reported") or row["status"]) not in ("TIMED", "SCHEDULED", "IN_PLAY"):
                    continue
                if datetime.fromisoformat(row["kickoff"]) <= now:
                    awaiting.append((row["kickoff"], f"{row['home']} v {row['away']} ({row['kickoff'][:10]})"))
                    continue
                if row["status"] == "IN_PLAY":
                    continue
            elif row["status"] != "FINISHED" or row.get("score") is None:
                continue
            rows.append((comp, row))
    rows.sort(key=lambda p: p[1]["kickoff"], reverse=not upcoming)
    fixtures = []
    for comp, row in rows[:max(1, min(limit, 10))]:
        slug, home = comp["slug"], row["home_id"] == cid
        opp, teams = row["away" if home else "home"], f"{row['home']} v {row['away']}"
        out = r.read(f"fixtures:{cid}:{slug}:{row['id']}", f"matches/{slug}.json · fixture {row['id']}", "exact" if upcoming else "evidence")
        ko = datetime.fromisoformat(row["kickoff"])
        out.fact("day", f"{teams} · {comp['name']} · {name} {'at home' if home else 'away'} · date",
                 row["kickoff"][:10], "kickoff", display=f"{ko:%a} {ko.day} {ko:%b}")
        if upcoming:
            for k, lbl, v in zip(("win", "draw", "loss"), (f"{name} win", "Draw", f"{opp} win"), (row.get("p") or [])[::1 if home else -1]):
                out.percent(k, f"{teams} · {lbl} · forecast", v, "p")
            extra = {"status": row["status"], "origin": forecast_origin(row) if row.get("p") else None}
        else:
            gf, ga = row["score"] if home else row["score"][::-1]
            out.fact("score", f"{teams} · final score, {name} first", score_text((gf, ga)), "score")
            extra = {"result": "win" if gf > ga else "draw" if gf == ga else "loss"}
        fixtures.append(out.result(competition=slug, competition_name=comp["name"], fixture_id=row["id"],
                                   opponent=opp, venue="home" if home else "away", kickoff=row["kickoff"], **extra))
    return {"club": name, "when": when, "fixtures": fixtures, "available": True,
            **({"played_awaiting_result": [label for _, label in sorted(awaiting)]} if awaiting else {}),
            "tag": "exact" if upcoming else "evidence"}


@read_tool("Quote the top three Champions League title chances and simulation count. For bracket questions compare its champion to today's favourite "
           "and use the Champions League method section to explain one permitted draw versus all simulated paths.")
async def cl_overview(ctx: RunContextWrapper[Registry]):
    r = ctx.context
    r.status("Reading the Champions League title chances and bracket…")
    data = await r.data.read("champions-league.json")
    out = r.read("cl", "champions-league.json")
    out.fact("n", "Tournament simulations", data["n_sim"], "n_sim", display=f"{data['n_sim']:,}")
    out.fact("as_of", "Tournament forecast origin", data["as_of"], "as_of")
    out.fact("cutoff", "Results cut-off", data.get("data_cutoff"), "data_cutoff")
    leaders = sorted(data["teams"], key=lambda x: x["title"], reverse=True)
    bracket, shown = data["bracket"], leaders[:5]
    champ = next((t for t in leaders if t["name"] == bracket.get("champion")), None)
    if champ and champ not in shown:
        shown.append(champ)
    for t in shown:
        out.percent(f"title:{t['key']}", f"{t['name']} · title chance", t["title"] / 100, "title")
    out.chart("title", "bar", "Champions League · title chance", [t["name"] for t in shown],
              [bar_series("Title chance", [t["title"] / 100 for t in shown])])
    return out.result(leaders=[t["name"] for t in leaders[:5]], champion=bracket.get("champion"), bracket_note=bracket["note"])


@read_tool("Read a Champions League club's current stage and title chances, expected league-phase points and place, plus movement since the prior frozen Monday.")
async def cl_club(ctx: RunContextWrapper[Registry], club_id: int):
    r = ctx.context
    r.status("Reading the club’s Champions League forecast and weekly changes…")
    team, data = await r.data.cl_club(club_id), await r.data.read("champions-league.json")
    out, name = r.read(f"cl-club:{club_id}", "champions-league.json"), team["name"]
    out.fact("xpts", f"{name} · expected league-phase points", team.get("xpts"), "xpts")
    out.fact("xpos", f"{name} · expected league-phase position", team.get("xpos"), "xpos")
    metrics = {"top8": ("Direct entry to the round of 16", team["r16"], "r16"),
               "top24": ("Top 24 in the league phase", team["r16"] + team["playoff"], "derived"),
               "playoff": ("Knockout play-off place", team["playoff"], "playoff"),
               "out": ("Eliminated in the league phase", team["out"], "out"),
               "title": ("Wins the Champions League", team["title"], "title")}
    for stage, key in (("round16", "last16"), ("quarterfinal", "qf"), ("semifinal", "sf"), ("final", "final")):
        metrics[key] = (f"Reaches the {STAGES[stage].lower()}", team["stages"][stage], "stages")
    for k, (lbl, p, fld) in metrics.items():
        out.percent(k, f"{name} · {lbl}", p / 100, fld)
    path = f"history/{season_year(data['season'])}/champions-league.json"
    history = await r.data.read(path, optional=True)
    past = [w["date"] for w in (await r.data.weeks())["weeks"] if w["date"] < monday(data["generated_at"])]
    baseline = past[-1] if past else None
    changes = r.read(f"cl-club:{club_id}:weekly", f"champions-league.json · {path}")
    if history and baseline:
        indices = [i for i, d in enumerate(history["dates"]) if d < baseline]
        old = next((x for x in history["teams"] if x.get("id") == club_id), {})
        for k, (lbl, p, _) in metrics.items():
            if indices and k in old and old[k][indices[-1]] is not None:
                prior = old[k][indices[-1]]
                changes.percent(f"{k}:before", f"{name} · {lbl} at baseline", prior / 100, k)
                changes.fact(k, f"{name} · {lbl} change", int(p + 0.5) - prior, "derived",
                             display=f"{int(p + 0.5) - prior:+g} percentage points")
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
        return {"available": False, "reason": f"No saved {metric} history for the {league['name']}.", "metrics": (history or {}).get("metrics", [])}
    dates = history["dates"]
    first = next((i for i, d in enumerate(dates) if since is None or d >= since[:10]), None)
    if first is None:
        return {"available": False, "reason": "No saved forecast on or after that date.", "last_saved": dates[-1]}
    span = range(first, len(dates))
    saved = lambda vals, idxs: next(((i, vals[i]) for i in idxs if vals[i] is not None), (None, None))
    if clubs:
        rows = []
        for name in clubs[:5]:
            found, ambig = await _find_club(r, name)
            if ambig:
                return ambig
            row = next((t for t in history["teams"] if t.get("id") == found["id"]), None)
            if row is None:
                return {"available": False, "reason": f"{found['name']} has no saved {league['name']} history."}
            rows.append(row)
    else:
        latest = {t["name"]: saved(t[metric], reversed(span))[1] or 0 for t in history["teams"]}
        rows = sorted((t for t in history["teams"] if latest[t["name"]] >= 1), key=lambda t: -latest[t["name"]])[:5]
    lbl = "title chance" if competition == "champions-league" and metric == "title" else HISTORY_LABELS[metric]
    out = r.read(f"history:{competition}:{metric}:{dates[first]}", path, "evidence")
    shown = lambda v: f"{round(v, 1):g}%"
    for team in rows:
        vals, name, key = team[metric], team["name"], team.get("id")
        start, then = saved(vals, span)
        end, now = saved(vals, reversed(span))
        if start is None:
            continue
        out.fact(f"{key}:start", f"{name} · {lbl} on {short_day(dates[start])}", then, metric, display=shown(then))
        out.fact(f"{key}:now", f"{name} · {lbl} on {short_day(dates[end])}", now, metric, display=shown(now))
        chg = round(now - then, 1)
        out.fact(f"{key}:change", f"{name} · {lbl} change since {short_day(dates[start])}", chg, "derived", display=f"{chg:+g} percentage points")
        for kind, pick in (("high", max), ("low", min)):
            v = pick(vals[i] for i in span if vals[i] is not None)
            d = next(dates[i] for i in span if vals[i] == v)
            out.fact(f"{key}:{kind}", f"{name} · {'highest' if kind == 'high' else 'lowest'} {lbl}, first on {short_day(d)}", v, metric, display=shown(v))
    if not out.facts:
        return {"available": False, "reason": "Those clubs have no saved values in that period."}
    out.chart(metric, "line", f"{league['name']} · {lbl}", dates[first:],
              [{"label": t["name"], "id": t.get("id"), "values": t[metric][first:]} for t in rows],
              "Each point is that day's saved forecast, rounded to whole percentages.")
    return out.result(competition=league["name"], metric=lbl, first=dates[first], last=dates[-1],
                      saved_days=len(span), clubs=[t["name"] for t in rows])


MATCH_TOOLS = [get_match, get_match_detail, blend_breakdown, goals_to_chances]
RANKING_TOOLS = [club_rating_change, club_games]
CL_TOOLS = [cl_overview, cl_club, cl_tie]
TABLE_TOOLS = [league_table, club_fixtures, forecast_history]
