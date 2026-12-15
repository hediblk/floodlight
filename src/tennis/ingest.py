"""Normalize ESPN ATP/WTA singles scoreboard and bracket observations."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from zoneinfo import ZoneInfo

from .espn import Client, DrawUnavailable, GROUPS, ROUND_LABELS, TOURS

MATCH_ROUNDS = ("R1", "R2", "R3", "R4", "QF", "SF", "F")
TERMINAL = {"completed", "retired", "walkover", "defaulted"}
STATUS = {
    "STATUS_FINAL": "completed", "STATUS_FULL_TIME": "completed", "STATUS_RETIRED": "retired",
    "STATUS_WALKOVER": "walkover", "STATUS_DEFAULTED": "defaulted", "STATUS_DEFAULT": "defaulted",
    "STATUS_SUSPENDED": "suspended", "STATUS_POSTPONED": "postponed", "STATUS_DELAYED": "delayed",
    "STATUS_SCHEDULED": "scheduled", "STATUS_IN_PROGRESS": "in_progress",
    "STATUS_CANCELLED": "cancelled", "STATUS_CANCELED": "cancelled",
}


def tournament_metadata(path: Path | None = None) -> dict:
    with (path or Path(__file__).with_name("tournaments.csv")).open(encoding="utf-8", newline="") as handle:
        rows = {}
        for row in csv.DictReader(handle):
            key = (row["tour"], row["espn_id"])
            if key in rows or key[0] not in TOURS or not key[1].isdigit():
                raise ValueError(f"Invalid or duplicate tournament metadata key: {key}")
            if row["surface"] and row["surface"] not in {"hard", "clay", "grass"}:
                raise ValueError(f"Invalid surface for {key}")
            converted = {k: row[k] or None for k in ("level", "surface", "tz")}
            for k in ("draw_size", "best_of"):
                converted[k] = int(row[k]) if row[k] else None
            qualifying_final = row.get("qualifying_final_best_of")
            converted["qualifying_final_best_of"] = int(qualifying_final) if qualifying_final else None
            if any(converted[key] not in (None, 3, 5) for key in ("best_of", "qualifying_final_best_of")):
                raise ValueError(f"Invalid best-of for {key}")
            if converted["draw_size"] is not None and converted["draw_size"] < 2:
                raise ValueError(f"Invalid draw size for {key}")
            if converted["tz"]:
                ZoneInfo(converted["tz"])
            rows[key] = converted
    return rows


def utc_stamp(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc).isoformat() if dt.tzinfo is not None else None


def _local_date(value: str | None, tz: str | None) -> str | None:
    dt = utc_stamp(value)
    if dt and tz:
        return datetime.fromisoformat(dt).astimezone(ZoneInfo(tz)).date().isoformat()
    if dt:
        return dt[:10]
    try:
        return datetime.strptime(value or "", "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def _round(raw: dict) -> tuple[str | None, bool]:
    label = str(raw.get("displayName", "")).strip().lower()
    if "qualif" in label:
        return ROUND_LABELS.get(label, "QR"), True
    if label in ROUND_LABELS:
        return ROUND_LABELS[label], False
    # Published main draw IDs are stable across the verified ESPN fixtures.
    return dict(zip(map(str, range(1, 8)), MATCH_ROUNDS)).get(str(raw.get("id", ""))), False


def normalize_scoreboard(tour: str, payload: dict, *, metadata: dict | None = None,
                         tournaments: set[str] | None = None) -> dict:
    if tour not in TOURS:
        raise ValueError(f"Unknown tour {tour!r}")
    metadata = tournament_metadata() if metadata is None else metadata
    events, players, matches, issues = [], [], [], []
    for event in payload["events"]:
        raw_event_id = str(event.get("id", ""))
        series_id, _, season_suffix = raw_event_id.partition("-")
        if tournaments is not None and series_id not in tournaments:
            continue
        groups = [g for g in event.get("groupings", []) if g.get("grouping", {}).get("slug") == GROUPS[tour]]
        if not groups:
            continue
        season = event.get("season", {}).get("year") or season_suffix
        if not str(season).isdigit() or not series_id.isdigit() or not raw_event_id:
            issues.append({"kind": "invalid_event", "id": raw_event_id})
            continue
        season = int(season)
        event_id = f"{tour}:{series_id}-{season}"
        config = metadata.get((tour, series_id))
        if config is None:
            issues.append({"kind": "missing_tournament_metadata", "id": event_id})
            config = {
                "surface": None, "best_of": None, "draw_size": None, "tz": None,
                "level": "grand_slam" if event.get("major") else None,
            }
        events.append({
            "id": event_id, "tour": tour, "espn_id": series_id, "season": season,
            "name": event.get("shortName") or event.get("name"),
            "start": _local_date(event.get("date"), config.get("tz")),
            "end": _local_date(event.get("endDate"), config.get("tz")),
            **{k: v for k, v in config.items() if k != "qualifying_final_best_of"},
        })
        eligible = (m for group in groups for m in group.get("competitions", []))
        for match in eligible:
            raw_match_id = str(match.get("id", ""))
            if not raw_match_id.isdigit():
                issues.append({"kind": "invalid_match_id", "id": event_id})
                continue
            mid = f"{tour}:{raw_match_id}"
            rd, qualifying = _round(match.get("round") or {})
            if rd is None:
                issues.append({"kind": "unknown_round", "id": mid})
            info = match.get("status", {}).get("type", {})
            status = STATUS.get(info.get("name"), "unknown")
            if status == "unknown":
                issues.append({"kind": "unknown_status", "id": mid, "value": info.get("name")})
            if status == "in_progress" and match.get("wasSuspended") and "suspend" in str(info.get("detail", "")).lower():
                status = "suspended"
            sides = sorted(match.get("competitors", []), key=lambda c: (c.get("order") or 0, str(c.get("id", ""))))
            sides = [s for s in sides if s.get("type", "athlete") == "athlete"]
            if len(sides) > 2:
                issues.append({"kind": "invalid_singles_competitors", "id": mid})
                continue
            player_ids, winners, lines = [], [], []
            for s in sides:
                aid = str(s.get("id", ""))
                pid = f"{tour}:{aid}" if aid.isdecimal() and int(aid) > 0 else None
                player_ids.append(pid)
                if pid and s.get("winner") and status in TERMINAL:
                    winners.append(pid)
                if pid:
                    bio = s.get("athlete") or {}
                    players.append({
                        "id": pid, "tour": tour, "espn_id": aid,
                        "name": bio.get("displayName") or bio.get("fullName"),
                        "country": (bio.get("flag") or {}).get("alt"),
                    })
                lines.append([(sl.get("value"), sl.get("tiebreak")) for sl in s.get("linescores", [])])
            while len(player_ids) < 2:
                player_ids.append(None)
                lines.append([])
            if status in TERMINAL and len(winners) != 1:
                issues.append({"kind": "invalid_winner", "id": mid, "value": winners})
            scheduled_at = utc_stamp(match.get("startDate") or match.get("date")) if match.get("timeValid", True) else None
            best_of = config.get("best_of")
            if qualifying:
                override = config.get("qualifying_final_best_of") if rd == "Q3" else None
                best_of = override or 3
            matches.append({
                "id": mid, "event_id": event_id, "tour": tour, "round": rd, "qualifying": qualifying,
                "slot": None, "scheduled_at": scheduled_at, "court": (match.get("venue") or {}).get("court"),
                "surface": config.get("surface"), "best_of": best_of,
                "status": status, "player_ids": player_ids, "winner_id": winners[0] if len(winners) == 1 else None,
                "score": [[int(a), int(b)] for (a, _), (b, _) in zip(*lines) if a is not None and b is not None],
                "tiebreak": [[ta, tb] for (a, ta), (b, tb) in zip(*lines) if a is not None and b is not None],
                # An archive snapshot never proves when we first saw a final in real time.
                "final_seen_at": None,
            })
    return {"events": events, "players": players, "matches": matches, "issues": issues}


def merge_observations(parts: list[dict]) -> dict:
    merged = {k: {} for k in ("events", "players", "matches")}
    issues = []
    for part in parts:
        issues.extend(part["issues"])
        for kind, index in merged.items():
            for row in part[kind]:
                prior = index.get(row["id"])
                if prior is not None:
                    if kind == "players":
                        # Prefer observed identity metadata over a field missing from a different match.
                        index[row["id"]] = {k: prior[k] or row[k] for k in row}
                        continue
                    if kind == "matches":
                        # Later/overlapping date windows may repeat a match or carry a revision.
                        issues.append({"kind": "duplicate_match", "id": row["id"], "changed": row != prior})
                        if prior["status"] in TERMINAL and row["status"] not in TERMINAL:
                            continue
                index[row["id"]] = row
    return {
        "schema_version": 1, "source": "espn",
        **{k: [v for _, v in sorted(i.items())] for k, i in merged.items()},
        "draws": {}, "issues": _sort_issues(issues),
    }


def _sort_issues(issues: list[dict]) -> list[dict]:
    return [json.loads(v) for v in sorted({json.dumps(row, sort_keys=True) for row in issues})]


def attach_draws(dataset: dict, client: Client) -> None:
    by_event = {}
    for match in dataset["matches"]:
        by_event.setdefault(match["event_id"], {})[match["id"]] = match
    for event in dataset["events"]:
        eid = event["id"]
        try:
            draw = client.bracket(event["tour"], event["espn_id"], event["season"])
        except (DrawUnavailable, URLError, TimeoutError, FileNotFoundError) as exc:
            # HTTP error/timeouts intentionally do not drop the scoreboard's matches.
            dataset["draws"][eid] = {"available": False, "reason": str(exc), "rows": []}
            dataset["issues"].append({"kind": "draw_unavailable", "id": eid, "message": str(exc)})
            continue
        dataset["draws"][eid] = draw
        # A 28-player or 48-player knockout bracket has 32 or 64 seats;
        # ESPN's legacy pages leave first-round positions with byes blank.
        draw_size = event.get("draw_size")
        draw["seat_count"] = 1 << (draw_size - 1).bit_length() if draw_size else None
        matches = by_event.get(eid, {})
        joined, positioned = set(), {}
        pairs = {}
        for candidate in matches.values():
            if not candidate["qualifying"] and all(candidate["player_ids"]):
                key = (candidate["round"], frozenset(candidate["player_ids"]))
                pairs.setdefault(key, []).append(candidate)
        for spot in draw["rows"]:
            row = matches.get(spot["match_id"])
            # ESPN's legacy pages supply only round, order and athlete IDs.
            if spot["match_id"] is None and all(player["id"] for player in spot["players"]):
                key = (spot["round"], frozenset(player["id"] for player in spot["players"]))
                candidates = pairs.get(key, [])
                if len(candidates) == 1:
                    row = candidates[0]
                    spot["match_id"] = row["id"]
                else:
                    dataset["issues"].append({"kind": "legacy_draw_unmatched_pair", "id": eid,
                                              "round": spot["round"], "slot": spot["slot"]})
            if row is None:
                if spot["match_id"] is not None:
                    dataset["issues"].append({"kind": "draw_match_not_in_scoreboard", "id": spot["match_id"]})
                continue
            big = {p["id"] for p in spot["players"] if p["id"] is not None}
            small = {i for i in row["player_ids"] if i is not None}
            if spot["round"] != row["round"] or row["qualifying"] or (big and small and big != small):
                dataset["issues"].append({"kind": "draw_scoreboard_conflict", "id": row["id"]})
                continue
            row["slot"] = spot["slot"]
            joined.add(row["id"])
            positioned[(row["round"], row["slot"])] = row
        for mid, row in matches.items():
            if not row["qualifying"] and row["round"] in MATCH_ROUNDS and mid not in joined:
                dataset["issues"].append({"kind": "scoreboard_match_not_in_draw", "id": mid})
        checks = Counter()
        mismatches = []
        present_rounds = {spot["round"] for spot in draw["rows"]}
        ordered_rounds = [rd for rd in MATCH_ROUNDS if rd in present_rounds]
        previous = dict(zip(ordered_rounds[1:], ordered_rounds))
        for (rd, slot), row in sorted(positioned.items()):
            if rd not in previous:
                continue
            earlier = previous[rd]
            left, right = (positioned.get((earlier, 2 * slot + j)) for j in (0, 1))
            if not (left and right and left["winner_id"] and right["winner_id"] and all(row["player_ids"])):
                continue
            checks[rd] += 1
            if set(row["player_ids"]) != {left["winner_id"], right["winner_id"]}:
                mismatches.append(row["id"])
                dataset["issues"].append({"kind": "draw_progression_mismatch", "id": row["id"]})
        draw["progression_checks"] = dict(checks)
        draw["progression_mismatches"] = mismatches
        if mismatches:
            draw["available"] = False
            draw["reason"] = "ESPN draw disagrees with the observed round progression."
    dataset["issues"] = _sort_issues(dataset["issues"])


def coverage(dataset: dict) -> dict:
    counts = Counter((m["tour"], m["event_id"], "qualifying" if m["qualifying"] else "main", m["status"])
                     for m in dataset["matches"])
    return {
        "matches": [{"tour": t, "event_id": e, "stage": q, "status": s, "count": n}
                    for (t, e, q, s), n in sorted(counts.items())],
        "issues": dict(sorted(Counter(row["kind"] for row in dataset["issues"]).items())),
        "draws": {k: {
            "available": v["available"], "slots": len(v["rows"]),
            "progression_checks": v.get("progression_checks", {}),
            "progression_mismatches": v.get("progression_mismatches", []),
        } for k, v in sorted(dataset["draws"].items())},
    }


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dates", action="append", required=True, help="YYYY, YYYYMMDD or YYYYMMDD-YYYYMMDD; repeat to backfill")
    p.add_argument("--tour", choices=TOURS, action="append", help="Default: both tours")
    p.add_argument("--tournament", action="append", help="ESPN series ID, e.g. 154, repeat to filter several")
    p.add_argument("--draws", action="store_true", help="Read ESPN's bracket for each selected event")
    p.add_argument("--offline", action="store_true", help="Use cached responses only")
    p.add_argument("--max-age", type=int, help="Refresh cache entries at this age in seconds; 0 always refreshes")
    p.add_argument("--cache", type=Path, default=Path(".cache/tennis/espn"))
    p.add_argument("--metadata", type=Path, help="Optional complete replacement for the bundled tournament CSV")
    p.add_argument("--output", type=Path, required=True, help="Normalized JSON destination, outside published football data")
    p.add_argument("--coverage", type=Path, help="Optional separate JSON coverage report")
    opts = p.parse_args(argv)

    client = Client(opts.cache, offline=opts.offline, max_age=opts.max_age)
    meta = tournament_metadata(opts.metadata)
    selected = set(opts.tournament) if opts.tournament else None
    try:
        dataset = merge_observations([
            normalize_scoreboard(t, client.scoreboard(t, dates), metadata=meta, tournaments=selected)
            for dates in sorted(set(opts.dates)) for t in sorted(set(opts.tour or TOURS))
        ])
    except (ValueError, OSError) as exc:
        print(f"ESPN ingest failed; no output replaced: {exc}", file=sys.stderr)
        return 1
    if not dataset["events"]:
        print("No matching ESPN singles events; no output replaced", file=sys.stderr)
        return 1
    if opts.draws:
        attach_draws(dataset, client)
    _write(opts.output, dataset)
    if opts.coverage:
        _write(opts.coverage, coverage(dataset))
    print(f"{len(dataset['events'])} events, {len(dataset['players'])} players, "
          f"{len(dataset['matches'])} matches, {len(dataset['issues'])} issues")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
