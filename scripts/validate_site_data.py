import argparse
from datetime import date, datetime
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
COMPETITIONS = {
    "premier-league": "PL", "la-liga": "PD", "bundesliga": "BL1",
    "serie-a": "SA", "ligue-1": "FL1", "champions-league": "CL",
}
LEAGUE_SLUGS = tuple(s for s in COMPETITIONS if s != "champions-league")
EUROPE_ROUNDS = {"europa-league": 8, "conference-league": 6}
DOMESTIC_CUPS = ("fa-cup", "carabao-cup", "copa-del-rey", "dfb-pokal", "coppa-italia", "coupe-de-france")
COMP_CODES = ("PL", "PD", "BL1", "SA", "FL1")
INDEX_FIELDS = ("slug", "code", "name", "country", "season", "generated_at")
PROFILE_METRICS = frozenset({
    "chances", "chances_against", "finishing", "saving", "set_pieces", "set_pieces_against",
    "headers", "headers_against", "long_shots", "crosses", "crosses_against", "through_balls",
    "through_balls_against", "dribbles", "dribbles_against", "cards", "offsides", "possession",
    "fouls", "offside_trap", "long_shot_share", "cross_share",
})
ROLES = frozenset({"GK", "LB", "CB", "RB", "CDM", "CM", "CAM", "LW", "LM", "RW", "RM", "ST"})
FORMATIONS = frozenset({"4-3-3", "4-2-3-1", "4-4-2"})
RE_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RE_SEASON = re.compile(r"^\d{4}/\d{2}$")
RE_DT = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$")
RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_POS_INT = re.compile(r"^[1-9]\d*$")
RE_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
RE_HEX16 = re.compile(r"^[0-9a-f]{16}$")
RE_HEX64 = re.compile(r"^[0-9a-f]{64}$")
RE_OBS_ID = re.compile(r"^observed:(understat|uefa):[1-9]\d*$")
RE_CREST = re.compile(r"^assets/crests/[a-zA-Z0-9_-]+\.(svg|png)$")
RE_ROSTER = re.compile(r"^data/players/rosters/\d{4}-\d{2}-\d{2}/(PL|PD|BL1|SA|FL1|CL)\.json$")
RE_CLOCK = re.compile(r"^\d+(?:\+\d+)?$")
RE_USAGE_KEY = re.compile(r"^(\d+|observed:(understat|uefa):[1-9]\d*)$")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def close(actual, expected, tolerance, message):
    require(abs(actual - expected) <= tolerance + 1e-9, f"{message}: expected {expected}, got {actual}")


def rounding(count):
    return count * 0.0051


def unique(rows, key):
    values = [row[key] for row in rows if row[key] is not None]
    require(len(values) == len(set(values)), f"duplicate {key}")


def finite(value):
    if isinstance(value, float):
        require(math.isfinite(value), "nonfinite number")
    elif isinstance(value, dict):
        for item in value.values():
            finite(item)
    elif isinstance(value, list):
        for item in value:
            finite(item)


def opt(check):
    return lambda v, c: None if v is None else check(v, c)


def is_bool(v, c):
    require(isinstance(v, bool), f"{c}: expected boolean")


def num(lo=None, hi=None, gt=None, integer=False, mul=None):
    def check(v, c):
        ok = (isinstance(v, int) or (isinstance(v, float) and v.is_integer())) if integer else isinstance(v, (int, float))
        require(ok and not isinstance(v, bool), f"{c}: expected {'integer' if integer else 'number'}")
        if lo is not None:
            require(v >= lo, f"{c}: {v} is less than {lo}")
        if gt is not None:
            require(v > gt, f"{c}: {v} is not greater than {gt}")
        if hi is not None:
            require(v <= hi, f"{c}: {v} is greater than {hi}")
        if mul is not None:
            require(v % mul == 0, f"{c}: {v} is not a multiple of {mul}")
    return check


def text(pat=None, min_len=1):
    def check(v, c):
        require(isinstance(v, str) and len(v) >= min_len, f"{c}: expected string")
        if pat is not None:
            require(pat.fullmatch(v), f"{c}: string {v!r} failed pattern")
    return check


def enum(*vals):
    allowed = set(vals)
    allow_bool = any(isinstance(x, bool) for x in allowed)
    def check(v, c):
        ok = not isinstance(v, (dict, list)) and (v in allowed) and (allow_bool or not isinstance(v, bool))
        require(ok, f"{c}: unexpected value {v!r}")
    return check


def const(val):
    def check(v, c):
        require(v == val and type(v) is type(val), f"{c}: expected {val!r}")
    return check


def ts(v, c):
    require(isinstance(v, str) and RE_DT.fullmatch(v), f"{c}: invalid date-time {v!r}")
    try:
        datetime.fromisoformat(v)
    except ValueError as exc:
        raise ValueError(f"{c}: invalid date-time {v!r}") from exc


def day(v, c):
    require(isinstance(v, str) and RE_DATE.fullmatch(v), f"{c}: invalid date {v!r}")
    try:
        date.fromisoformat(v)
    except ValueError as exc:
        raise ValueError(f"{c}: invalid date {v!r}") from exc


def uri(v, c):
    require(isinstance(v, str) and bool(v), f"{c}: invalid uri")
    parts = urlsplit(v)
    require(bool(parts.scheme and (parts.netloc or parts.path)), f"{c}: invalid uri {v!r}")


def arr(item, lo=0, hi=None, uniq=False):
    def check(v, c):
        require(isinstance(v, list), f"{c}: expected array")
        require(len(v) >= lo and (hi is None or len(v) <= hi), f"{c}: invalid array length {len(v)}")
        for i, el in enumerate(v):
            item(el, f"{c}.{i}")
        if uniq:
            require(len(v) == len(set(v)), f"{c}: duplicate array items")
    return check


def tup(*items, lo=None):
    lo = len(items) if lo is None else lo
    def check(v, c):
        require(isinstance(v, list) and lo <= len(v) <= len(items), f"{c}: invalid tuple length")
        for i, (el, fn) in enumerate(zip(v, items)):
            fn(el, f"{c}.{i}")
    return check


def mapping(key_check, val_check, lo=0):
    def check(v, c):
        require(isinstance(v, dict) and len(v) >= lo, f"{c}: expected object")
        for k, val in v.items():
            key_check(k, f"{c}.{k}")
            val_check(val, f"{c}.{k}")
    return check


def obj(req=None, opt_fields=None, strict=False, extra=None):
    req = req or {}
    opt_fields = opt_fields or {}
    known = set(req) | set(opt_fields)
    def check(v, c):
        require(isinstance(v, dict), f"{c}: expected object")
        for k, fn in req.items():
            require(k in v, f"{c}: missing required property '{k}'")
            fn(v[k], f"{c}.{k}")
        for k, fn in opt_fields.items():
            if k in v:
                fn(v[k], f"{c}.{k}")
        if strict:
            bad = set(v) - known
            require(not bad, f"{c}: unexpected properties {sorted(bad)}")
        if extra:
            extra(v, c)
    return check


ANY = lambda v, c: None
ANY_DICT = lambda v, c: require(isinstance(v, dict), f"{c}: expected object")
STR = text()
OPT_STR = opt(STR)
SLUG = text(RE_SLUG)
COMP_SLUG = enum(*COMPETITIONS)
LEAGUE_SLUG = enum(*LEAGUE_SLUGS)
SEASON = text(RE_SEASON)
OPT_TS = opt(ts)
POS_INT = num(lo=1, integer=True)
NONNEG_INT = num(lo=0, integer=True)
INT = num(integer=True)
NUM = num()
NONNEG = num(lo=0)
OPT_NONNEG = opt(NONNEG)
ID = opt(POS_INT)
PROB = num(lo=0, hi=1)
OPT_PROB = opt(PROB)
PCT = num(lo=0, hi=100)
OPT_PCT = opt(PCT)
PROB3 = tup(PROB, PROB, PROB)
SCORE = tup(NONNEG_INT, NONNEG_INT)
GOAL2 = tup(NONNEG, NONNEG)
SCORE_P = tup(NONNEG_INT, NONNEG_INT, PROB)
STAKES3 = tup(OPT_PCT, OPT_PCT, OPT_PCT)
COUNT2 = tup(NONNEG_INT, NONNEG_INT)
COUNT3 = tup(NONNEG_INT, NONNEG_INT, NONNEG_INT)
PCT_PAIR = tup(PCT, PCT)
HEAT_GRID = arr(NONNEG_INT, 294, 294)
POS_KEY = text(RE_POS_INT)
RATING = opt(num(lo=0, hi=99, integer=True))
SQUAD_PID = lambda v, c: (None if v is None else POS_INT(v, c) if isinstance(v, int) else text(RE_OBS_ID)(v, c))
CLUB_MAP = mapping(POS_KEY, STAKES3)

SCORE_METRICS = obj({"n": NONNEG_INT, "log_loss": OPT_NONNEG, "brier": OPT_NONNEG, "rps": OPT_NONNEG})
SCORE_BASE = obj({"n": NONNEG_INT, "log_loss": OPT_NONNEG, "brier": OPT_NONNEG, "rps": OPT_NONNEG, "model": SCORE_METRICS})
FREQ_BASE = obj({"seasons": arr(INT, 0, 5, uniq=True), "requested_seasons": arr(INT, 5, 5), "n": NONNEG_INT, "p": opt(PROB3)})
CAL_BIN = obj({"lo": PROB, "hi": PROB, "n": NONNEG_INT, "probability": OPT_PROB, "observed": OPT_PROB})
SCORE_WEEK = obj({"week": day, "model": SCORE_METRICS, "frequency": SCORE_METRICS, "elo": SCORE_METRICS})
XG_COUNTS = obj({"xg": obj({k: NONNEG_INT for k in ("won", "level", "lost", "unknown")}, strict=True)})
XG_SCORE = obj({"n": NONNEG_INT, "log_loss": OPT_NONNEG, "real_log_loss": OPT_NONNEG})
MISSES = obj({
    "confusion": arr(COUNT3, 3, 3),
    "outcomes": obj({"actual": COUNT3, "expected": tup(NONNEG, NONNEG, NONNEG)}),
    "kinds": obj({k: XG_COUNTS for k in ("draw", "upset", "called", "missed_draw_call")}, strict=True),
    "goals": obj({"team_games": num(lo=0, integer=True, mul=2), "predicted": OPT_NONNEG,
                  "goals": OPT_NONNEG, "xg": OPT_NONNEG, "mae_goals": OPT_NONNEG, "mae_xg": OPT_NONNEG}),
    "xg_scored": obj({"model": XG_SCORE, "elo": XG_SCORE, "frequency": XG_SCORE}),
})
SCORE_REC_FIELDS = {
    "n": NONNEG_INT, "n_published": NONNEG_INT, "model": SCORE_METRICS,
    "baselines": obj({"frequency": SCORE_BASE, "elo": SCORE_BASE}),
    "called": NONNEG_INT, "exact": NONNEG_INT, "avg_chance_given": OPT_PROB,
    "calibration": arr(CAL_BIN, 10, 10), "weekly": arr(SCORE_WEEK),
    "market": opt(SCORE_BASE), "misses": MISSES,
}
SCORE_REC = obj(SCORE_REC_FIELDS)
SCORE_ENTRY_FIELDS = {**SCORE_REC_FIELDS, "published": SCORE_REC, "reconstructed": SCORE_REC}
SCORE_ENTRY = obj(SCORE_ENTRY_FIELDS)

IDENTITY = {"id": ID, "slug": SLUG, "name": STR, "full": STR}
COMP_BASE = {
    "slug": COMP_SLUG, "kind": enum("league", "ucl"), "code": STR, "name": STR, "country": STR,
    "season": SEASON, "generated_at": ts, "as_of": ts, "data_cutoff": OPT_TS, "n_sim": POS_INT,
    "played_fixtures": NONNEG_INT, "remaining_fixtures": NONNEG_INT,
    "zones": arr(obj({"key": SLUG, "label": STR, "from": POS_INT, "to": POS_INT}), 1),
}
TEAM_BASE = {
    **IDENTITY, "position": POS_INT, "played": NONNEG_INT, "points": INT, "gd": INT,
    "xpts": NUM, "p10": INT, "p90": INT, "xpos": num(lo=1), "title": PCT, "probs": arr(PCT, 1),
}
LEAGUE_TEAM = obj({**TEAM_BASE, "ucl": PCT, "europe": PCT, "releg": PCT})
EUROPE_PROBS = {
    "r16": PCT, "playoff": PCT, "out": PCT, "title": PCT,
    "stages": obj({k: PCT for k in ("round16", "quarterfinal", "semifinal", "final")}),
}
UCL_TEAM = obj({**TEAM_BASE, "key": STR, **EUROPE_PROBS})
FIXTURE_NOTE = obj({"home": STR, "away": STR, "kickoff": OPT_TS, "reported_status": STR,
                    "used_status": STR, "score": OPT_STR, "reason": STR})
TIE = obj({"team1": STR, "team2": STR, "winner": STR, "team1_id": ID, "team2_id": ID, "winner_id": ID,
           "advance": num(lo=50, hi=100), "observed": is_bool})
BRACKET = obj({
    "stages": obj({k: arr(TIE, n, n) for k, n in (("playoffs", 8), ("round16", 8), ("quarterfinal", 4), ("semifinal", 2), ("final", 1))}),
    "champion": STR, "champion_id": ID, "note": STR,
}, {"seeds": arr(STR)})
STAKES_OBJ = obj({
    "n": COUNT3,
    "teams": arr(obj({"id": ID, "name": STR}, {k: STAKES3 for k in ("title", "ucl", "releg", "top8", "top24")}), 1),
})
MISS_OBJ = obj({"kind": enum("called", "draw", "upset", "missed_draw_call"), "xg": enum("won", "level", "lost", "unknown")})


def check_match_conds(v, c):
    if "p" in v:
        for k in ("exp", "top", "btts", "o25", "at"):
            require(k in v, f"{c}: missing required property '{k}'")
    if v["status"] == "FINISHED":
        require("score" in v, f"{c}: missing required property 'score'")
        if "p" in v:
            require("miss" in v, f"{c}: missing required property 'miss'")
        if "xg" in v:
            require("xg_p" in v, f"{c}: missing required property 'xg_p'")


SCHEDULE_COMP = obj({"slug": SLUG, "label": STR, "short": STR}, strict=True)


def check_schedule_match(v, c):
    require(v["home_id"] is None or v["home_id"] != v["away_id"], f"{c}: home_id equals away_id")
    if v["status"] == "FINISHED":
        require("score" in v, f"{c}: missing required property 'score'")
    else:
        require("score" not in v and "ended" not in v and "pens" not in v, f"{c}: unfinished match cannot have result fields")
    if "pens" in v:
        require(v.get("ended") == "PEN", f"{c}: pens requires ended == 'PEN'")
    if v.get("ended") == "PEN":
        require("pens" in v, f"{c}: ended == 'PEN' requires pens")


FIXTURE = {
    "id": POS_INT, "comp": SLUG, "kickoff": ts, "status": enum("FINISHED", "TIMED", "POSTPONED", "SUSPENDED", "CANCELLED", "IN_PLAY"),
    "home": STR, "away": STR, "home_id": ID, "away_id": ID,
}
FIXTURE_OPTIONS = {"score": SCORE, "neutral": is_bool, "ended": enum("AET", "PEN"), "pens": SCORE}
SCHEDULE_MATCH = obj(FIXTURE, {**FIXTURE_OPTIONS, "stage": STR}, strict=True, extra=check_schedule_match)
CUP_MATCH = obj({**FIXTURE, "stage": STR}, {**FIXTURE_OPTIONS, "provisional": is_bool}, strict=True, extra=check_schedule_match)


MATCH_OBJ = obj(
    {"id": POS_INT, "kickoff": ts, "status": STR, "md": ID, "home": STR, "away": STR, "home_id": ID, "away_id": ID},
    {"elo": PROB3, "score": SCORE, "xg": GOAL2, "xg_source": const("espn"), "miss": MISS_OBJ, "xg_p": PROB3,
     "p": PROB3, "exp": GOAL2, "top": arr(SCORE_P, 1), "btts": PROB, "o25": PROB, "at": ts, "call": SCORE_P,
     "p_score": PROB, "reported": STR, "stage": STR, "neutral": is_bool, "published": is_bool, "stakes": STAKES_OBJ},
    extra=check_match_conds,
)
MATCH_SRC = obj({"id": POS_INT, "fetched_at": ts, "score": GOAL2})
PHYS_TEAM = obj({"distance": NONNEG, "sprints": NONNEG_INT, "top_speed": NONNEG,
                 "players": arr(obj({"id": POS_INT, "player": STR, "minutes": num(gt=0, hi=150),
                                     "distance": NONNEG, "top_speed": NONNEG}), 1)})
HEAT_TEAM = obj({"team": HEAT_GRID, "players": arr(obj({"id": POS_INT, "grid": HEAT_GRID}))})
AVG_POS = obj({"id": POS_INT, "player": STR, "number": num(lo=1, hi=99, integer=True), "x": PROB, "y": PROB})
MATCH_EVENT = obj({"minute": NONNEG_INT, "clock": text(RE_CLOCK),
                   "type": enum("goal", "own_goal", "penalty_goal", "missed_penalty", "yellow", "red", "substitution"),
                   "side": enum("h", "a"), "players": arr(STR, 1)})
SHOT = tup(NONNEG_INT, enum("h", "a"), PROB, PROB, PROB, STR, STR, STR, STR, OPT_STR, OPT_STR, lo=10)
MATCH_PLAYER = obj({"id": POS_INT, "player": STR, "minutes": NONNEG_INT, "position": STR, "shots": NONNEG_INT,
                    "goals": NONNEG_INT, "own_goals": NONNEG_INT, "xg": NONNEG, "xa": NONNEG,
                    "key_passes": NONNEG_INT, "yellow": NONNEG_INT, "red": NONNEG_INT})
GOAL_CAL = mapping(enum("over_2_5", "btts"), obj({"intercept": NUM, "slope": num(gt=0)}, strict=True))


def check_club_conds(v, c):
    if v["league"] is None:
        for k in ("country", "country_code"):
            require(k in v, f"{c}: missing required property '{k}'")
        require(v["league_rank"] is None and v["ucl"] is True, f"{c}: non-league club must be in UCL with null league_rank")
    else:
        POS_INT(v["league_rank"], f"{c}.league_rank")


CLUB_OBJ = obj(
    {**IDENTITY, "rating": PCT, "attack": PCT, "defense": PCT, "home": PCT, "away": PCT, "league_rating": PCT,
     "rating_rank": POS_INT, "attack_rank": POS_INT, "defense_rank": POS_INT, "league_rank": ID,
     "league": opt(LEAGUE_SLUG), "ucl": is_bool, "gf": NONNEG, "ga": NONNEG},
    {"country": STR, "country_code": STR}, extra=check_club_conds,
)


def check_crest_conds(v, c):
    if v["path"].endswith(".png"):
        for k in ("width", "height"):
            require(k in v, f"{c}: missing required property '{k}'")


PROFILE_METRIC = tup(NUM, POS_INT, num(lo=-2, hi=2, integer=True), POS_INT)
PROFILE_OBJ = obj({
    "league": LEAGUE_SLUG, "games": POS_INT, "seasons": arr(num(lo=2000, integer=True), 1), "from": day, "to": day,
    "metrics": mapping(enum(*PROFILE_METRICS), PROFILE_METRIC),
    "form": obj({"games": COUNT2, "xgd": tup(NUM, NUM), "ppg": tup(num(lo=0, hi=3), num(lo=0, hi=3))}),
    "state": obj({"minutes": PROB3, "late": COUNT2, "led": COUNT2, "trailed": COUNT2, "first": COUNT2}),
    "run_in": obj({"played": OPT_PCT, "left": OPT_PCT, "games": NONNEG_INT, "rank": ID}),
})
PROV_ID = obj({"ids": arr(ID, 1, uniq=True), "names": arr(STR, 1, uniq=True)}, strict=True)
SQUAD_EA = obj({"id": POS_INT, "overall": opt(num(lo=1, hi=99, integer=True)), "positions": arr(STR),
                **{k: RATING for k in ("pace", "shooting", "passing", "dribbling", "defending", "physical")}})
SQUAD_SLOT = obj({"role": enum(*ROLES), "player": SQUAD_PID})


def check_squad_player(v, c):
    if v["status"] == "observed":
        for k in ("source", "providers", "first_seen", "last_seen"):
            require(k in v, f"{c}: missing required property '{k}'")
        require(isinstance(v["id"], str) and v["dob"] is None and v["provider_position"] is None, f"{c}: invalid observed player")
        require(v["method"] in ("name_and_club", "unique_name", None), f"{c}: invalid observed method")
    else:
        ID(v["id"], f"{c}.id")
        require(v["method"] in ("verified_override", "name_and_birth_date", None), f"{c}: invalid squad method")


SQUAD_PLAYER = obj(
    {"id": SQUAD_PID, "name": STR, "dob": opt(day), "provider_position": OPT_STR,
     "status": enum("matched", "unmatched", "ambiguous", "observed"),
     "method": enum("verified_override", "name_and_birth_date", "name_and_club", "unique_name", None),
     "ea": opt(SQUAD_EA)},
    {"reason": STR, "source": const("match_sheet"),
     "providers": obj(opt_fields={"understat": PROV_ID, "uefa": PROV_ID}, strict=True,
                      extra=lambda d, p: require(len(d) >= 1, f"{p}: empty providers")),
     "first_seen": day, "last_seen": day},
    extra=check_squad_player,
)
SQUAD_USAGE = obj({
    "source": enum("understat", "uefa"), "games": NONNEG_INT, "covered": NONNEG_INT, "fully_mapped": NONNEG_INT,
    "players": mapping(text(RE_USAGE_KEY), obj({
        "starts": opt(NONNEG_INT), "sub": opt(NONNEG_INT), "minutes": OPT_NONNEG, "share": OPT_NONNEG,
        "known_games": NONNEG_INT, "unknown_games": NONNEG_INT, "provider_ids": arr(POS_INT, uniq=True),
    }, {"xg": OPT_NONNEG, "xa": OPT_NONNEG, "avg_x": OPT_PROB, "avg_y": OPT_PROB}, strict=True)),
    "most_used_xi": obj({"formation": enum(*FORMATIONS), "status": enum("complete", "provisional", "insufficient_coverage"),
                         "slots": arr(SQUAD_SLOT, 11, 11)}, strict=True),
    "games_list": arr(obj({
        "fixture_id": POS_INT, "kickoff": ts, "opponent_id": POS_INT,
        "status": enum("complete", "partial", "missing"),
        "reason": enum(None, "missing_match_sheet", "invalid_match_sheet", "unmapped_appearances"),
        "sheet_sha256": opt(text(RE_HEX64)),
        "appearances": arr(obj({"source_id": POS_INT, "name": STR, "player": SQUAD_PID,
                                "minutes": num(lo=0, hi=130), "starter": is_bool},
                               {"avg_x": PROB, "avg_y": PROB, "xg": NONNEG, "xa": NONNEG}, strict=True)),
        "starters": arr(SQUAD_PID, uniq=True), "subs": arr(SQUAD_PID, uniq=True),
        "ideal_started": opt(num(lo=0, hi=11, integer=True)),
    }, strict=True)),
}, strict=True)


def check_matchup_ref(v, c):
    require(isinstance(v, dict) and "kind" in v, f"{c}: missing required property 'kind'")
    if v["kind"] == "single":
        obj({"kind": const("single"), "home": SLUG, "away": SLUG, "neutral": is_bool,
             "p": PROB3, "rates": GOAL2, "score_1_1": PROB},
            {"over_2_5": PROB, "btts": PROB, "raked_1_1": PROB, "exp_goals": GOAL2, "clean_sheets": tup(PROB, PROB)},
            strict=True, extra=lambda d, p: require(
                ("over_2_5" in d) == ("btts" in d) and
                (not ({"raked_1_1", "exp_goals", "clean_sheets"} & d.keys()) or
                 {"raked_1_1", "exp_goals", "clean_sheets", "over_2_5"} <= d.keys()),
                f"{p}: incomplete raked reference"))(v, c)
    elif v["kind"] == "two_legs":
        obj({"kind": const("two_legs"), "team1": SLUG, "team2": SLUG, "second_home": SLUG,
             "first_leg": opt(SCORE), "p": PROB}, strict=True)(v, c)
    elif v["kind"] == "final":
        obj({"kind": const("final"), "team1": SLUG, "team2": SLUG, "p": PROB}, strict=True)(v, c)
    else:
        raise ValueError(f"{c}: unknown reference kind {v['kind']!r}")


MATCHUP_ENGINE = obj({
    "generated_at": ts, "as_of": ts, "max_goals": num(lo=1, hi=20, integer=True),
    "rate_bounds": opt(GOAL2), "intercept": NUM, "home_advantage": NUM, "rho": NUM,
    "elo": obj({"home_advantage": NUM, "draw_base": NONNEG, "draw_scale": num(gt=0)}, strict=True),
    "weights": obj({"main": PROB, "elo": PROB}, strict=True),
    "clubs": mapping(SLUG, obj({"attack": NUM, "defense": NUM, "elo": NUM}, strict=True), lo=2),
    "reference": arr(check_matchup_ref),
}, {"goal_shape": obj({"shrink": num(gt=0, hi=1), "trials": opt(num(lo=11, integer=True))}, strict=True),
    "goal_calibration": GOAL_CAL}, strict=True)

PRICE2 = tup(num(gt=1), num(gt=1))
PRICE3 = tup(num(gt=1), num(gt=1), num(gt=1))
BT_GOAL_QUOTES = [f"{book}_{timing}" for book in ("avg", "max", "bet365", "pinnacle", "betfair_exchange") for timing in ("pre", "close")]


def check_bt_cols(v, c):
    require(len({len(col) for col in v.values()}) == 1, f"{c}: columns differ in length")
    for name in v:
        if name.startswith("ah_") and not name.startswith("ah_line_"):
            lines = v.get(f"ah_line_{name.rsplit('_', 1)[1]}") or [None] * len(v[name])
            require(not any(quote and not line for quote, line in zip(v[name], lines)), f"{c}.{name}: prices without a handicap")


BT_COLS = obj({
    "id": arr(ID), "comp": arr(enum(*COMP_CODES)), "kickoff": arr(ts), "home": arr(STR), "away": arr(STR),
    "home_key": arr(STR), "away_key": arr(STR), "home_id": arr(ID), "away_id": arr(ID), "matchday": arr(ID),
    "forecast": arr(enum("replayed", "published")), "at": arr(ts), "score": arr(SCORE),
    "xg": arr(opt(GOAL2)), "p": arr(PROB3), "elo": arr(opt(PROB3)), "exp": arr(opt(GOAL2)),
    "stakes": arr(opt(is_bool)), "rating_gap": arr(opt(NUM)),
    "prices": arr(mapping(STR, obj({"pre": opt(PRICE3), "close": opt(PRICE3)}))),
}, {"o25": arr(PROB), **{f"{market}_{quote}": arr(opt(PRICE2)) for market in ("ou25", "ah") for quote in BT_GOAL_QUOTES},
    **{f"ah_line_{timing}": arr(opt(tup(num(lo=-4.5, hi=4.5, mul=0.25), PROB, num(gt=0, hi=1)))) for timing in ("pre", "close")}},
    extra=check_bt_cols)

FAMILIES = {
    "index": arr(obj({"slug": COMP_SLUG, "code": STR, "name": STR, "country": STR, "season": SEASON, "generated_at": ts}), 1),
    "league": obj({**COMP_BASE, "kind": const("league"), "teams": arr(LEAGUE_TEAM, 1)}, {"fixture_notes": arr(FIXTURE_NOTE)}),
    "ucl": obj({**COMP_BASE, "kind": const("ucl"), "slug": const("champions-league"), "data_cutoff": ts,
                "teams": arr(UCL_TEAM, 36, 36), "bracket": BRACKET}),
    "matches": obj({"slug": COMP_SLUG, "generated_at": ts, "rule": OPT_STR, "matches": arr(MATCH_OBJ)},
                   extra=lambda d, c: require(d["slug"] != "champions-league" or len(d["matches"]) >= 1, f"{c}: empty UCL matches")),
    "match_events": obj(
        {"id": POS_INT, "competition": COMP_SLUG, "kickoff": ts,
         "sources": obj(opt_fields={"uefa": MATCH_SRC, "espn": MATCH_SRC, "understat": obj({"id": POS_INT, "fetched_at": ts})})},
        {"physical": obj({"h": PHYS_TEAM, "a": PHYS_TEAM}), "heat": obj({"h": HEAT_TEAM, "a": HEAT_TEAM}),
         "positions": obj({"h": arr(AVG_POS, 0, 11), "a": arr(AVG_POS, 0, 11)}),
         "box": obj(opt_fields={"possession": PCT_PAIR, "pass_accuracy": PCT_PAIR,
                                **{k: COUNT2 for k in ("shots", "shots_on_target", "corners", "fouls", "offsides", "saves", "yellow", "red")}},
                    extra=lambda d, c: require(len(d) >= 1, f"{c}: empty box")),
         "events": arr(MATCH_EVENT), "shots": arr(SHOT),
         "players": obj({"h": arr(MATCH_PLAYER), "a": arr(MATCH_PLAYER)}), "retro": PROB3},
    ),
    "forecast_receipts": obj({
        "slug": COMP_SLUG, "season": SEASON,
        "fixtures": mapping(POS_KEY, obj({"kickoff": ts, "generated_at": ts, "p": PROB3, "exp": GOAL2,
                                          "top": arr(SCORE_P, 1), "call": SCORE_P, "btts": PROB, "o25": PROB},
                                         {"elo": PROB3, "stakes": STAKES_OBJ})),
    }),
    "notes": obj({
        "generated_at": ts, "as_of": ts, "first_season": SEASON, "seasons": arr(SEASON, 1, uniq=True),
        "fixtures": mapping(POS_KEY, obj({
            "pre": arr(obj({"kind": enum("winning", "unbeaten", "winless", "scoring", "clean_sheet", "head_to_head", "record", "upset"), "text": STR}), 0, 8),
            "post": arr(obj({"kind": enum("winning", "unbeaten", "winless", "scoring", "clean_sheet", "head_to_head", "record", "upset"), "text": STR}), 0, 8),
            "meetings": arr(obj({"date": day, "venue": STR, "home": STR, "away": STR, "score": GOAL2}), 0, 6),
        })),
    }),
    "clubs": obj({
        "generated_at": ts, "season": SEASON,
        "scale": obj({"reference": STR, "clubs": POS_INT, "leagues": POS_INT}),
        "league_averages": obj({k: PCT for k in LEAGUE_SLUGS}),
        "featured": arr(POS_INT), "clubs": arr(CLUB_OBJ, 1),
    }, {"window": obj({"from": day, "to": day}, strict=True)}),
    "crests": mapping(POS_KEY, obj({"name": STR, "source": uri, "path": text(RE_CREST)},
                                   {"width": POS_INT, "height": POS_INT}, extra=check_crest_conds)),
    "scorecard": obj({
        "generated_at": ts, "all": SCORE_ENTRY,
        "competitions": mapping(COMP_SLUG, obj({**SCORE_ENTRY_FIELDS,
                                                "season": SEASON, "generated_at": ts, "frequency_baseline": opt(FREQ_BASE)})),
    }),
    "profiles": obj({
        "generated_at": ts, "season": SEASON, "window": POS_INT, "form": POS_INT,
        "leagues": mapping(LEAGUE_SLUG, mapping(enum(*PROFILE_METRICS), NUM)),
        "clubs": mapping(POS_KEY, PROFILE_OBJ),
    }),
    "highlights": obj({
        "generated_at": ts, "season": SEASON, "late_from": POS_INT,
        "scorers": arr(obj({"player": STR, "club_id": POS_INT, "club": text(min_len=0),
                            "league": NONNEG_INT, "ucl": NONNEG_INT, "pens": NONNEG_INT}, strict=True)),
        "late_points": arr(obj({"club_id": POS_INT, "club": text(min_len=0), "points": INT}, strict=True)),
        "late_games": arr(obj({"competition": COMP_SLUG, "id": POS_INT, "kickoff": ts, "clock": STR,
                               "player": OPT_STR, "own_goal": is_bool, "at_85": GOAL2, "score": GOAL2}, strict=True)),
    }),
    "history": obj({
        "slug": COMP_SLUG, "season": SEASON, "metrics": lambda v, c: require(isinstance(v, list), f"{c}: expected array"),
        "dates": arr(day), "cutoff": OPT_TS,
        "teams": arr(obj({"id": lambda v, c: POS_INT(v, c) if isinstance(v, int) else SLUG(v, c), "name": STR},
                         {k: arr(OPT_PCT) for k in ("title", "ucl", "releg", "top8", "top24", "last16", "qf", "sf", "final")})),
    }, extra=lambda d, c: require(
        d["metrics"] == (["top8", "top24", "last16", "qf", "sf", "final", "title"] if d["slug"] == "champions-league" else ["title", "ucl", "releg"]),
        f"{c}: unexpected history metrics")),
    "club_history": obj({
        "season": SEASON, "fields": const(["rating", "attack", "defense"]),
        "weeks": arr(obj({"date": day, "cutoff": OPT_TS, "clubs": CLUB_MAP})),
    }),
    "rating_runs": obj({
        "season": SEASON, "month": text(RE_MONTH), "fields": const(["rating", "attack", "defense"]),
        "runs": arr(obj({"as_of": ts, "cutoff": OPT_TS, "leagues": mapping(LEAGUE_SLUG, PCT), "clubs": CLUB_MAP}), 1),
    }),
    "squad": obj({
        "slug": SLUG, "club_id": POS_INT, "name": STR, "season": text(re.compile(r"^\d{4}$")),
        "baseline_id": text(RE_HEX16), "generated_at": ts, "method": const("ea-position-assignment-v1"),
        "identity_overrides_sha256": text(RE_HEX64),
        "ratings": obj({"source": const("EA SPORTS FC"), "edition": STR, "snapshot_date": day, "url": uri,
                        "sha256": text(RE_HEX64), "file": STR, "rows": POS_INT}),
        "roster": obj({"source": const("football-data.org"), "status": enum("available", "unavailable"),
                       "observed_at": ts, "url": uri, "sha256": text(RE_HEX64), "snapshot": text(RE_ROSTER)}),
        "coverage": obj({"players": NONNEG_INT, "matched": NONNEG_INT}),
        "ideal_xi": obj({"formation": enum(*FORMATIONS), "status": enum("complete", "provisional", "insufficient_coverage"),
                         "mean_overall": opt(num(lo=1, hi=99)), "slots": arr(SQUAD_SLOT, 11, 11)}),
        "players": arr(SQUAD_PLAYER),
    }, {"usage": obj(opt_fields={s: SQUAD_USAGE for s in COMPETITIONS}, strict=True), "usage_generated_at": ts}),
    "matchups": obj({
        "generated_at": ts,
        "engines": obj({"europe": MATCHUP_ENGINE}, {s: MATCHUP_ENGINE for s in LEAGUE_SLUGS}, strict=True),
    }, {"goal_calibration": GOAL_CAL}, strict=True),
    "schedule": obj({
        "generated_at": ts, "season": SEASON,
        "competitions": arr(SCHEDULE_COMP),
        "matches": arr(SCHEDULE_MATCH),
    }, strict=True),
    "cup": obj({
        "slug": enum(*DOMESTIC_CUPS), "season": SEASON, "generated_at": ts, "matches": arr(CUP_MATCH, 1),
    }, strict=True),
    "standings": obj({
        "slug": enum(*EUROPE_ROUNDS), "season": SEASON, "generated_at": ts,
        "teams": arr(obj({
            "uefa_id": POS_INT, "club_id": ID, "name": STR, "country": STR, "rank": POS_INT,
            "played": NONNEG_INT, "points": INT, "won": NONNEG_INT, "drawn": NONNEG_INT,
            "lost": NONNEG_INT, "gf": NONNEG_INT, "ga": NONNEG_INT,
        }), 36, 36),
        "matches": arr(obj({"md": POS_INT, "kickoff": ts, "home": POS_INT, "away": POS_INT}, {"score": SCORE})),
    }, {"forecast": obj({
        "as_of": ts, "n_sim": POS_INT, "knockout_ids": arr(POS_INT, 0, 45, uniq=True), "bracket": BRACKET,
        "teams": arr(obj({"uefa_id": POS_INT, "domestic_games": NONNEG_INT, "xpts": num(lo=0, hi=24), **EUROPE_PROBS}), 36, 36),
    })}),
    "backtest": obj({
        "version": const(1), "season": num(lo=1900, hi=2200, integer=True), "generated_at": ts,
        "calibration_version": STR, "columns": BT_COLS,
        "coverage": obj({
            "rows": NONNEG_INT, "replayed": NONNEG_INT, "published": NONNEG_INT,
            "by_comp": mapping(enum(*COMP_CODES), obj({k: NONNEG_INT for k in (
                "replayed", "published", "missing_ids", "missing_xg", "missing_exp",
                "missing_stakes", "missing_matchday", "missing_rating")})),
            "prices": mapping(STR, obj({"pre": NONNEG_INT, "close": NONNEG_INT})),
        }),
        "provenance": ANY_DICT,
        "parity": arr(obj({"strategy": ANY_DICT, "options": ANY_DICT, "summary": opt(ANY_DICT)})),
    }),
    "backtest_index": obj({"version": const(1), "seasons": arr(num(lo=1900, hi=2200, integer=True), uniq=True)}, strict=True),
}


def validate_competition(data):
    teams, size = data["teams"], len(data["teams"])
    for key in ("id", "slug"):
        unique(teams, key)
    for team in teams:
        require(len(team["probs"]) == size, f"{team['slug']}: position vector length differs from team count")
        close(sum(team["probs"]), 100, rounding(size), f"{team['slug']}: position probability sum")
    for column in zip(*(team["probs"] for team in teams)):
        close(sum(column), 100, rounding(size), "position column probability sum")
    if data["kind"] == "ucl":
        validate_european_forecast(data)


def validate_european_forecast(data):
    teams = data["teams"]
    for key, places in {"r16": 8, "playoff": 16, "out": 12, "title": 1}.items():
        close(sum(team[key] for team in teams), places * 100, rounding(len(teams)), f"{key} place total")
    final = data["bracket"]["stages"]["final"][0]
    require(data["bracket"]["champion"] == final["winner"], "bracket champion differs from final winner")


def validate_forecast(match, label):
    if "p" in match:
        close(sum(match["p"]), 1, 0.0002, f"{label}: outcome probability sum")


def validate_matches(data):
    unique(data["matches"], "id")
    for match in data["matches"]:
        validate_forecast(match, f"match {match['id']}")
        if match.get("published"):
            require("at" in match, f"match {match['id']}: published forecast requires at")
            require(datetime.fromisoformat(match["at"]) < datetime.fromisoformat(match["kickoff"]),
                    f"match {match['id']}: published forecast must precede kickoff")


def validate_forecast_receipts(data):
    for fixture_id, receipt in data["fixtures"].items():
        validate_forecast(receipt, f"receipt {fixture_id}")
        require(datetime.fromisoformat(receipt["generated_at"]) < datetime.fromisoformat(receipt["kickoff"]),
                f"receipt {fixture_id}: generated_at must precede kickoff")


def validate_match_events(data, fixture=None, *, consistency=True):
    require(len((json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()) < 60_000,
            "match file must be under 60 KB")
    for source in data["sources"].values():
        if "fetched_at" in source:
            require(datetime.fromisoformat(source["fetched_at"]) >= datetime.fromisoformat(data["kickoff"]),
                    "match data fetched before kickoff")
    if fixture is None:
        return
    require(data["id"] == fixture["id"] and data["kickoff"] == fixture["kickoff"],
            "match event identity differs from fixture")
    require(fixture["status"] == "FINISHED", "match events require a finished fixture")
    if consistency:
        for name in ("uefa", "espn"):
            if name in data["sources"]:
                require(data["sources"][name]["score"] == fixture["score"], f"{name.upper()} final score differs from fixture")


def validate_history(data):
    unique(data["teams"], "id")
    require(data["dates"] == sorted(set(data["dates"])), "history dates must strictly increase")
    for team in data["teams"]:
        for metric in data["metrics"]:
            require(metric in team and len(team[metric]) == len(data["dates"]),
                    f"history team {team['id']}: {metric} series length differs from dates")


def validate_standings(data):
    teams = data["teams"]
    unique(teams, "uefa_id")
    unique(teams, "club_id")
    require([t["rank"] for t in teams] == list(range(1, 37)), "expected UEFA ranks 1 to 36 in order")
    rounds = EUROPE_ROUNDS[data["slug"]]
    if "forecast" in data:
        forecast = data["forecast"]
        require(data["slug"] == "europa-league", "unexpected forecast outside Europa League")
        require({t["uefa_id"] for t in forecast["teams"]} == {t["uefa_id"] for t in teams}, "forecast clubs differ from standings")
        require(datetime.fromisoformat(forecast["as_of"]) <= datetime.fromisoformat(data["generated_at"]), "forecast postdates table")
        validate_european_forecast(forecast)
        for stage, size in {"round16": 16, "quarterfinal": 8, "semifinal": 4, "final": 2}.items():
            close(sum(t["stages"][stage] for t in forecast["teams"]), size * 100, rounding(36), f"{stage} place total")
        for team in forecast["teams"]:
            close(team["r16"] + team["playoff"] + team["out"], 100, rounding(3), "league phase chances")
            stages = team["stages"]
            require(team["r16"] <= stages["round16"] <= 100 - team["out"] + 0.01 and
                    team["title"] <= stages["final"] <= stages["semifinal"] <= stages["quarterfinal"] <= stages["round16"],
                    "inconsistent Europa League progression")
    slots = {(t["uefa_id"], md) for t in teams for md in range(1, rounds + 1)}
    results = {t["uefa_id"]: [] for t in teams}
    for m in data["matches"]:
        for side in ("home", "away"):
            slot = (m[side], m["md"])
            require(slot in slots, f"unknown or duplicate team/matchday {slot}")
            slots.remove(slot)
        if "score" in m:
            results[m["home"]].append(m["score"])
            results[m["away"]].append(m["score"][::-1])
    require(not slots, "incomplete league phase schedule")
    for t in teams:
        scores = results[t["uefa_id"]]
        won = sum(a > b for a, b in scores)
        drawn = sum(a == b for a, b in scores)
        require((t["played"], t["won"], t["drawn"], t["lost"], t["gf"], t["ga"]) ==
                (len(scores), won, drawn, len(scores) - won - drawn,
                 sum(a for a, b in scores), sum(b for a, b in scores)), f"results disagree with table for {t['name']}")


def validate_schedule(data):
    unique(data["competitions"], "slug")
    comp_slugs = {c["slug"] for c in data["competitions"]}
    overlap = comp_slugs & set(COMPETITIONS)
    require(not overlap, f"schedule duplicates core competitions {sorted(overlap)}")
    unique(data["matches"], "id")
    for match in data["matches"]:
        require(match["home_id"] is not None or match["away_id"] is not None, "schedule: at least one club ID is required")
        require(match["comp"] in comp_slugs, f"schedule match {match['id']}: unknown competition {match['comp']!r}")


CHECKS = {"matches": validate_matches, "standings": validate_standings, "forecast_receipts": validate_forecast_receipts,
          "match_events": validate_match_events, "history": validate_history, "schedule": validate_schedule}


def validate_payload(data, family):
    finite(data)
    require(family in FAMILIES, f"unknown schema family {family}")
    FAMILIES[family](data, "root")
    if family in ("league", "ucl"):
        validate_competition(data)
    elif family == "index":
        unique(data, "slug")
    elif family == "cup":
        unique(data["matches"], "id")
        for match in data["matches"]:
            require(match["comp"] == data["slug"], f"wrong cup for match {match['id']}")
    elif family == "clubs":
        unique(data["clubs"], "id")
    elif family in CHECKS:
        CHECKS[family](data)


def file_family(path):
    parts = path.parts
    if len(parts) == 2 and parts == ("backtest", "index.json"):
        return "backtest_index"
    if len(parts) == 1:
        if path.stem in ("index", "clubs", "crests", "scorecard", "profiles", "matchups", "highlights", "schedule"):
            return path.stem
        if path.stem in COMPETITIONS:
            return "ucl" if path.stem == "champions-league" else "league"
    if len(parts) == 2 and parts[0] == "backtest" and path.stem.isdigit():
        return "backtest"
    if len(parts) == 2 and parts[0] == "standings" and path.stem in EUROPE_ROUNDS:
        return "standings"
    if len(parts) == 2 and parts[0] == "cups" and path.stem in DOMESTIC_CUPS:
        return "cup"
    if len(parts) == 2 and parts[0] in ("matches", "notes") and path.stem in COMPETITIONS:
        return parts[0]
    if (len(parts) == 4 and parts[0] == "match" and parts[1].isdigit()
            and parts[2] in COMPETITIONS and path.stem.isdigit() and int(path.stem) > 0):
        return "match_events"
    if len(parts) == 3 and parts[0] == "squads" and parts[1].isdigit():
        return "squad"
    if len(parts) == 3 and parts[0] == "history" and parts[1].isdigit():
        if path.stem == "clubs":
            return "club_history"
        if path.stem in COMPETITIONS:
            return "history"
    if len(parts) == 4 and parts[0] == "history" and parts[1].isdigit():
        if parts[2] == "forecasts" and path.stem in COMPETITIONS:
            return "forecast_receipts"
        if parts[2] == "ratings":
            return "rating_runs"
    raise ValueError("unknown JSON file family")


def reject_constant(value):
    raise ValueError(f"nonfinite JSON number {value}")


def validate_site_data(data_dir, *, site_dir=None):
    data_dir = Path(data_dir)
    site_dir = Path(site_dir) if site_dir is not None else data_dir.parent
    files, errors = {}, []
    for path in sorted(data_dir.rglob("*.json")):
        relative = path.relative_to(data_dir)
        try:
            family = file_family(relative)
            data = json.loads(path.read_text(), parse_constant=reject_constant)
            validate_payload(data, family)
            if family in ("league", "ucl", "matches", "history", "forecast_receipts", "standings", "cup"):
                require(data["slug"] == path.stem, "slug differs from filename")
            if family in ("league", "ucl"):
                require(data["code"] == COMPETITIONS[path.stem], "competition code differs from slug")
            if relative.parts[0] == "history":
                require(data["season"].split("/")[0] == relative.parts[1], "history season differs from directory")
            if family == "squad":
                require(data["slug"] == path.stem, "squad slug differs from filename")
                require(data["season"] == relative.parts[1], "squad season differs from directory")
            if family == "rating_runs":
                require(data["month"] == path.stem, "rating month differs from filename")
            if family == "backtest":
                require(data["season"] == int(path.stem), "backtest season differs from filename")
            if family == "match_events":
                require(data["id"] == int(path.stem), "match event id differs from filename")
                require(data["competition"] == relative.parts[2], "match event competition differs from directory")
            files[relative.as_posix()] = data
        except (OSError, ValueError) as exc:
            errors.append(f"{relative}: {exc}")
    required = {"index.json", "clubs.json", *(f"{slug}.json" for slug in COMPETITIONS)}
    errors.extend(f"{name}: required valid file missing" for name in sorted(required - files.keys()))
    for season in files.get("backtest/index.json", {}).get("seasons", []):
        if f"backtest/{season}.json" not in files:
            errors.append(f"backtest/index.json: listed season file missing ({season})")
    for entry in files.get("index.json", []):
        table = files.get(f"{entry['slug']}.json")
        if table is not None and any(entry[key] != table[key] for key in INDEX_FIELDS):
            errors.append(f"index.json: {entry['slug']} metadata differs from table")
    if "index.json" in files and {entry["slug"] for entry in files["index.json"]} != set(COMPETITIONS):
        errors.append("index.json: competition set differs from required tables")
    for name, data in files.items():
        if Path(name).parts[0] != "notes":
            continue
        slug = Path(name).stem
        matches, table = files.get(f"matches/{slug}.json"), files.get(f"{slug}.json")
        if table is not None:
            if data["as_of"] != table["as_of"]:
                errors.append(f"{name}: forecast origin differs from competition")
            if data["generated_at"] != table["generated_at"]:
                errors.append(f"{name}: generation time differs from competition")
        if matches is not None and not set(data["fixtures"]) <= {str(row["id"]) for row in matches["matches"]}:
            errors.append(f"{name}: note references an unknown fixture")
    for club in files.get("clubs.json", {}).get("clubs", []):
        if club["league"] is not None and f"{club['league']}.json" not in files:
            errors.append(f"clubs.json: unresolved league {club['league']}")
    matchups = files.get("matchups.json")
    if matchups and "clubs.json" in files:
        engines = matchups["engines"]
        for club in files["clubs.json"]["clubs"]:
            if club["slug"] not in engines["europe"]["clubs"]:
                errors.append(f"matchups.json: {club['slug']} missing from the European model")
            elif club["league"] in engines and club["slug"] not in engines[club["league"]]["clubs"]:
                errors.append(f"matchups.json: {club['slug']} missing from the {club['league']} model")
    for name, data in files.items():
        parts = Path(name).parts
        if parts[0] != "match":
            continue
        table = files.get(f"{data['competition']}.json", {})
        if table.get("season", "").split("/")[0] != parts[1]:
            continue
        matches = files.get(f"matches/{data['competition']}.json")
        if matches is None:
            continue
        fixture = next((row for row in matches["matches"] if row["id"] == data["id"]), None)
        try:
            require(fixture is not None, "match events have no current-season fixture")
            validate_match_events(data, fixture, consistency=False)
        except ValueError as exc:
            errors.append(f"{name}: {exc}")
    clubs = {club["slug"]: club for club in files.get("clubs.json", {}).get("clubs", [])}
    current_season = files.get("clubs.json", {}).get("season", "")[:4]
    for name, data in files.items():
        if Path(name).parts[0] == "squads" and data["season"] == current_season:
            club = clubs.get(data["slug"])
            if club is None or club["id"] != data["club_id"]:
                errors.append(f"{name}: squad identity differs from clubs.json")
    clubs_by_id = {club["id"]: club for club in files.get("clubs.json", {}).get("clubs", [])}
    for name in ["schedule.json", *(f"cups/{slug}.json" for slug in DOMESTIC_CUPS)]:
        if name not in files or not clubs_by_id or files[name]["season"] != files["clubs.json"]["season"]:
            continue
        for match in files[name]["matches"]:
            for side in ("home_id", "away_id"):
                cid = match[side]
                if cid is not None and cid not in clubs_by_id:
                    errors.append(f"{name}: match {match['id']} references unknown {side} {cid}")
    for crest in files.get("crests.json", {}).values():
        if not (site_dir / crest["path"]).is_file():
            errors.append(f"crests.json: missing asset {crest['path']}")
    if errors:
        raise ValueError("\n".join(errors))
    return len(files)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate the published site JSON and local crest references.")
    parser.add_argument("--data", type=Path, default=ROOT / "site/data")
    parser.add_argument("--site", type=Path)
    args = parser.parse_args(argv)
    try:
        count = validate_site_data(args.data, site_dir=args.site)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Validated {count} site data files")


if __name__ == "__main__":
    main()
