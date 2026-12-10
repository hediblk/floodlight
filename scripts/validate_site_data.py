import argparse
import json
import math
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]
COMPETITIONS = {
    "premier-league": "PL", "la-liga": "PD", "bundesliga": "BL1",
    "serie-a": "SA", "ligue-1": "FL1", "champions-league": "CL",
}
INDEX_FIELDS = ("slug", "code", "name", "country", "season", "generated_at")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def close(actual, expected, tolerance, message):
    require(abs(actual - expected) <= tolerance + 1e-9,
            f"{message}: expected {expected}, got {actual}")


def rounding(count):
    # Published cells lose 0.005 pp; intermediate domestic CSV cells lose 0.00005 pp.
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


@lru_cache
def validator(family):
    schema = json.loads((ROOT / "schemas/site/data.schema.json").read_text())
    require(family in schema["$defs"], f"unknown schema family {family}")
    formats = FormatChecker()
    require({"date", "date-time", "uri"} <= formats.checkers.keys(),
            "date/URI validators unavailable; install requirements-lock.txt")
    return Draft202012Validator({"$ref": f"#/$defs/{family}", "$defs": schema["$defs"]},
                               format_checker=formats)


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
        for key, places in {"r16": 8, "playoff": 16, "out": 12, "title": 1}.items():
            close(sum(team[key] for team in teams), places * 100, rounding(size), f"{key} place total")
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


def validate_payload(data, family):
    finite(data)
    errors = list(validator(family).iter_errors(data))
    if errors:
        error = errors[0]
        location = ".".join(str(part) for part in error.absolute_path) or "root"
        raise ValueError(f"{location}: {error.message}")
    if family in ("league", "ucl"):
        validate_competition(data)
    elif family == "index":
        unique(data, "slug")
    elif family == "clubs":
        unique(data["clubs"], "id")
    elif family in CHECKS:
        CHECKS[family](data)


CHECKS = {"matches": validate_matches, "forecast_receipts": validate_forecast_receipts,
          "match_events": validate_match_events, "history": validate_history}


def file_family(path):
    parts = path.parts
    if len(parts) == 2 and parts == ("backtest", "index.json"):
        return "backtest_index"
    if len(parts) == 1:
        if path.stem in ("index", "clubs", "crests", "scorecard", "profiles", "matchups", "highlights"):
            return path.stem
        if path.stem in COMPETITIONS:
            return "ucl" if path.stem == "champions-league" else "league"
    if len(parts) == 2 and parts[0] == "backtest" and path.stem.isdigit():
        return "backtest"
    if len(parts) == 2 and parts[0] == "matches" and path.stem in COMPETITIONS:
        return "matches"
    if len(parts) == 2 and parts[0] == "notes" and path.stem in COMPETITIONS:
        return "notes"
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
    if (len(parts) == 4 and parts[0] == "history" and parts[1].isdigit()
            and parts[2] == "forecasts" and path.stem in COMPETITIONS):
        return "forecast_receipts"
    if len(parts) == 4 and parts[0] == "history" and parts[1].isdigit() and parts[2] == "ratings":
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
            if family in ("league", "ucl", "matches", "history", "forecast_receipts"):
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
    required = {"index.json", "clubs.json",
                *(f"{slug}.json" for slug in COMPETITIONS)}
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
        matches = files.get(f"matches/{slug}.json")
        table = files.get(f"{slug}.json")
        if table is not None:
            if data["as_of"] != table["as_of"]:
                errors.append(f"{name}: forecast origin differs from competition")
            if data["generated_at"] != table["generated_at"]:
                errors.append(f"{name}: generation time differs from competition")
        if matches is not None:
            fixture_ids = {str(row["id"]) for row in matches["matches"]}
            if not set(data["fixtures"]) <= fixture_ids:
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
