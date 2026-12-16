import asyncio
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3
from typing import Literal

from agents import RunContextWrapper
from pydantic import BaseModel

from .store import D1Client
from .tools import CalculationUnavailable, Registry, _find_club, read_tool

Dataset = Literal["receipts", "odds_quotes", "european_results", "history", "rating_runs"]
COLUMNS = {
    "receipts": "competition season fixture_id kickoff generated_at home_id away_id home away p_home p_draw p_away",
    "odds_quotes": "competition season match_id fetched_at commence_time home_team away_team",
    "european_results": "competition season espn_id kickoff stage home_team away_team home_goals away_goals status shootout_winner fetched_at",
    "history": "competition season club_id club metric date value",
    "rating_runs": "season club_id as_of cutoff rating attack defense",
}
FIELDS = {name: {col: col for col in cols.split()} for name, cols in COLUMNS.items()}
FIELDS["receipts"].update({
    "btts": "json_extract(body,'$.btts')", "o25": "json_extract(body,'$.o25')",
    "home_xg": "json_extract(body,'$.exp[0]')", "away_xg": "json_extract(body,'$.exp[1]')",
})
FIELDS["european_results"].update({
    "total_goals": "(home_goals + away_goals)",
    "score": "(home_goals || '–' || away_goals)",
})
MARKET = {"p_home_book", "p_draw_book", "p_away_book", "pinnacle_home", "pinnacle_draw", "pinnacle_away"}
PRICES = {f"{book}_{side}" for book in ("average", "best", "pinnacle_price") for side in ("home", "draw", "away")}
PRICES.update(f"{book}_{side}_2_5" for book in ("average", "best", "pinnacle") for side in ("over", "under"))
FIELDS["odds_quotes"].update({k: f"json_extract(body,'$.{k}')" for k in sorted(MARKET | PRICES | {"books", "last_update"})})
PROBABILITIES = MARKET | {"p_home", "p_draw", "p_away", "btts", "o25"}
NUMERIC = PROBABILITIES | PRICES | {"books", "home_xg", "away_xg", "home_goals", "away_goals", "total_goals",
                                    "value", "rating", "attack", "defense"}
TIMES = {"kickoff", "as_of", "generated_at", "fetched_at", "commence_time", "cutoff", "last_update"}
SOURCES = {"receipts": "match forecasts", "history": "season forecasts", "rating_runs": "club ratings",
           "european_results": "European results", "odds_quotes": "market observations"}


class Filter(BaseModel):
    field: str
    op: Literal["=", "!=", ">", ">=", "<", "<=", "contains"]
    value: str | int | float


def football_reader(account, database, chat_token):
    token = os.getenv("ASK_FOOTBALL_D1_TOKEN")
    if token:
        if not account or not database or token == chat_token:
            raise RuntimeError("Football queries require a database, account and a separate D1 Read token.")
        client = D1Client(account, database, token)

        async def remote(sql, params):
            [rows] = await client.query((sql, params))
            return rows

        return remote

    path = os.getenv("ASK_FOOTBALL_SQLITE")
    if path and "RENDER" not in os.environ:
        uri = Path(path).resolve(strict=True).as_uri() + "?mode=ro"

        def read(sql, params):
            with closing(sqlite3.connect(uri, uri=True)) as db:
                db.row_factory = sqlite3.Row
                return [dict(row) for row in db.execute(sql, params)]

        async def local(sql, params):
            return await asyncio.to_thread(read, sql, params)

        return local


def statement(dataset, columns, filters, order_by, descending, limit):
    # Only server-owned expressions enter the statement. Values are always bound.
    if dataset not in FIELDS:
        raise CalculationUnavailable("Choose a football dataset.")
    fields = FIELDS[dataset]
    if not 1 <= len(columns) <= 10 or len(set(columns)) != len(columns) or len(filters) > 10:
        raise CalculationUnavailable("Choose 1–10 distinct columns and at most 10 filters.")

    def column(key):
        if key not in fields:
            raise CalculationUnavailable(f"Available fields for {dataset}: {', '.join(fields)}.")
        return fields[key]

    select, groups, where, params = [], [], [], []
    for i, key in enumerate(columns):
        if key == "count":
            expr = "count(*)"
        elif ":" in key:
            fn, field = key.split(":", 1)
            if fn not in ("min", "max", "avg", "sum") or (fn in ("avg", "sum") and field not in NUMERIC):
                raise CalculationUnavailable("Use min:field, max:field, avg:number or sum:number.")
            expr = f"{fn}({column(field)})"
        else:
            expr = column(key)
            groups.append(str(i + 1))
        select.append(f"{expr} AS c{i}")

    if dataset == "odds_quotes":
        where.append("julianday(fetched_at) < julianday(commence_time)")
    if dataset == "receipts":
        where.append("julianday(generated_at) < julianday(kickoff)")
    for f in filters:
        if f.field == "team" and dataset in ("receipts", "odds_quotes", "european_results"):
            sides = ("home", "away") if dataset == "receipts" else ("home_team", "away_team")
            if f.op not in ("=", "contains"):
                raise CalculationUnavailable("Use = or contains for team.")
        else:
            sides = (f.field,)
        conditions = []
        for key in sides:
            expr = column(key)
            if f.op == "contains":
                conditions.append(f"instr(lower({expr}), lower(?)) > 0")
            elif key in TIMES or key == "date":
                # History stores calendar days. Other archives use both Z and +00:00.
                unit = "date" if len(str(f.value)) == 10 else "julianday"
                conditions.append(f"{unit}({expr}) {f.op} {unit}(?)")
            else:
                conditions.append(f"{expr} {f.op} ?")
            if key in NUMERIC and isinstance(f.value, str):
                raise CalculationUnavailable(f"Use a numeric filter value for {key}.")
            params.append(f.value)
        where.append("(" + " OR ".join(conditions) + ")")

    sql = f"SELECT {', '.join(select)} FROM football_{dataset}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    if 0 < len(groups) < len(select):
        sql += " GROUP BY " + ", ".join(groups)
    if order_by:
        if order_by not in columns:
            raise CalculationUnavailable("Include the order_by field in columns.")
        sql += f" ORDER BY c{columns.index(order_by)} {'DESC' if descending else 'ASC'}"
    return sql + " LIMIT ?", [*params, limit + 1]


def display(key, value):
    field = key.split(":")[-1]
    if field in TIMES:
        return datetime.fromisoformat(value).strftime("%d %b %Y, %H:%M UTC")
    if field in PROBABILITIES:
        return f"{value:.1%}"
    if field == "value":
        return f"{round(value, 2):g}%"
    if field in PRICES:
        return f"{value:.4f}".rstrip("0").rstrip(".")
    if isinstance(value, float):
        return f"{round(value, 2):g}"
    return str(value)


@read_tool(
    "Query Floodlight's football archive. Use season start year, UTC ISO dates (>= day, < next day). "
    "Select columns, optionally count (rows), min:field, max:field, avg:field or sum:field; other selected columns group aggregates. "
    "Filters are ANDed. order_by must be a selected column. Include dates and teams for individual records, score for results. "
    "Use JSON numbers for numeric filters and exact ISO timestamps from row context for time filters. "
    "Filter team with contains for either side of a match. For rating_runs or history filter club = name to resolve club_id. "
    "Receipts and history use site slugs, odds use PL/PD/BL1/SA/FL1/CL/EL/ECL, European results use EL/ECL. "
    "History value is percent; metrics title/ucl/releg/top8/top24/last16/qf/sf/final. Rating runs use as_of for origin and cutoff for results. "
    "Receipt generated_at is forecast origin. Odds are observations, one per match per fetched_at, before commence_time. "
    "p_* and pinnacle_home/draw/away are fractions, prices decimal. For historical comparisons filter fetched_at strictly before "
    "the forecast origin too. Never claim a quote was used in a forecast. Fields by dataset: "
    + "; ".join(f"{name}: {', '.join(fields)}" for name, fields in FIELDS.items()))
async def query_football(ctx: RunContextWrapper[Registry], dataset: Dataset, columns: list[str], filters: list[Filter],
                         order_by: str | None, descending: bool, limit: int):
    r = ctx.context
    if r.football_reads >= 5:
        raise CalculationUnavailable("Football query limit reached. Use the facts already returned.")
    r.football_reads += 1
    scope = f"archive{r.football_reads}"
    r.status(f"Reading archived {SOURCES[dataset]}…")
    for f in filters:
        if dataset in ("history", "rating_runs") and f.field == "club" and f.op == "=":
            club, ambiguous = await _find_club(r, str(f.value))
            if ambiguous:
                return ambiguous
            f.field, f.value = "club_id", club["id"]
    limit = max(1, min(limit, 10))
    sql, params = statement(dataset, columns, filters, order_by, descending, limit)
    rows = await r.football(sql, params)
    names = {}
    if "club_id" in columns:
        names = {c["id"]: c["name"] for c in (await r.data.read("clubs.json"))["clubs"]}
    out = r.read(scope, f"D1 football_{dataset}", "evidence" if dataset == "european_results" else "exact")
    records = []
    for i, row in enumerate(rows[:limit]):
        record = {key: row[f"c{j}"] for j, key in enumerate(columns)}
        context = {k: v for k, v in record.items() if k not in NUMERIC and k != "count" and ":" not in k}
        if name := names.get(record.get("club_id")):
            context["club"] = name
        records.append(context)
        labels = [str(v) for k, v in context.items() if v is not None and k != "score" and not k.endswith("_id")]
        for j, (key, value) in enumerate(record.items()):
            if value is None or key.endswith("_id"):
                continue
            label = " · ".join([*labels, key]) if key not in context or key == "score" else key
            out.fact(f"{i}:{j}", label, value, key, display=display(key, value))
    return out.result(dataset=dataset, records=records, available=bool(rows), truncated=len(rows) > limit)
