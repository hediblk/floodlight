#!/usr/bin/env python3
# Print SQL that loads the D1 query tables from the files the refresh writes (ADR 0007).
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def q(value):
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def num(text):
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return text


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def insert(table, columns, rows, conflict):
    # Keep wider rows in smaller batches to stay under D1's 100 KB statement limit.
    chunk = 500 if table in ("football_history", "football_rating_runs") else 50
    for start in range(0, len(rows), chunk):
        values = ",\n".join("(" + ",".join(q(v) for v in row) + ")" for row in rows[start:start + chunk])
        print(f"INSERT INTO {table} ({','.join(columns)}) VALUES\n{values}\n{conflict};")


def upsert(key, columns, changed):
    updates = ",".join(f"{c}=excluded.{c}" for c in columns if c not in key)
    return f"ON CONFLICT({','.join(key)}) DO UPDATE SET {updates} WHERE {changed}"


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def receipts(data):
    columns = ["competition", "fixture_id", "season", "kickoff", "generated_at", "home_id", "away_id",
               "home", "away", "p_home", "p_draw", "p_away", "body"]
    rows = []
    for path in sorted(data.glob("history/*/forecasts/*.json")):
        slug, season = path.stem, int(path.parent.parent.name)
        # shortcut: teams come from the current matches file, so a rebuild after a season rollover leaves
        # past seasons' teams NULL (a normal load keeps them); keep a per-season fixture map before July 2027.
        matches_path = data / "matches" / f"{slug}.json"
        matches = {str(m["id"]): m for m in json.loads(matches_path.read_text())["matches"]} if matches_path.exists() else {}
        for fixture, receipt in json.loads(path.read_text())["fixtures"].items():
            match = matches.get(fixture, {})
            rows.append([slug, int(fixture), season, receipt["kickoff"], receipt["generated_at"],
                         match.get("home_id"), match.get("away_id"), match.get("home"), match.get("away"),
                         *receipt["p"], dumps(receipt)])
    insert("football_receipts", columns, rows, upsert(columns[:2], columns, "body IS NOT excluded.body"))


def odds(root):
    quotes = {}
    for path in sorted(root.glob("data/odds/*/*.csv")):
        for row in read_csv(path):
            key = (row["competition"], row["match_id"], row["fetched_at"])
            quote = quotes.setdefault(key, {"season": int(path.parent.name)})
            for k, v in row.items():
                if v != "":
                    # Prices files repeat pinnacle_home/draw/away as decimal prices, not probabilities.
                    if path.stem.endswith("_prices") and k in ("pinnacle_home", "pinnacle_draw", "pinnacle_away"):
                        k = k.replace("pinnacle_", "pinnacle_price_")
                    quote[k] = v if k == "match_id" else num(v)
    rows = [[*key, quote.pop("season"), quote["commence_time"], quote["home_team"], quote["away_team"], dumps(quote)]
            for key, quote in sorted(quotes.items())]
    columns = ["competition", "match_id", "fetched_at", "season", "commence_time", "home_team", "away_team", "body"]
    insert("football_odds_quotes", columns, rows, upsert(columns[:3], columns, "body IS NOT excluded.body"))


def results(root):
    columns = ["espn_id", "competition", "season", "kickoff", "stage", "home_team", "away_team",
               "home_goals", "away_goals", "status", "shootout_winner", "fetched_at"]
    rows = []
    for path in sorted(root.glob("data/results/*/*.csv")):
        for row in read_csv(path):
            row["season"] = int(path.parent.name)
            row["home_goals"], row["away_goals"] = int(row["home_goals"]), int(row["away_goals"])
            rows.append([None if row[c] == "" else row[c] for c in columns])
    insert("football_european_results", columns, rows, "ON CONFLICT DO NOTHING")


def history(data):
    columns = ["competition", "season", "club_id", "metric", "date", "club", "value"]
    rows = []
    for path in sorted(data.glob("history/*/*.json")):
        series = json.loads(path.read_text())
        if "teams" not in series:  # clubs.json holds weekly ratings, not chances
            continue
        for team in series["teams"]:
            for metric in series["metrics"]:
                rows += [[series["slug"], int(path.parent.name), team["id"], metric, date, team["name"], value]
                         for date, value in zip(series["dates"], team[metric]) if value is not None]
    insert("football_history", columns, rows,
           upsert(columns[:5], columns, "value IS NOT excluded.value OR club IS NOT excluded.club"))


def ratings(data):
    rows = []
    for path in sorted(data.glob("history/*/ratings/*.json")):
        month = json.loads(path.read_text())
        assert month["fields"] == ["rating", "attack", "defense"], path
        for run in month["runs"]:
            rows += [[run["as_of"], int(club), int(path.parent.parent.name), run["cutoff"], *values]
                     for club, values in run["clubs"].items()]
    insert("football_rating_runs", ["as_of", "club_id", "season", "cutoff", "rating", "attack", "defense"],
           rows, "ON CONFLICT DO NOTHING")


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    print((ROOT / "migrations/0001_football.sql").read_text())
    receipts(root / "site/data")
    odds(root)
    results(root)
    history(root / "site/data")
    ratings(root / "site/data")
