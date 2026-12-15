"""Record time of first live result evidence; historical replay must not use this ledger."""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import sys
import tempfile

TERMINAL = frozenset({"completed", "retired", "walkover", "defaulted"})
STARTED = frozenset({"in_progress", "suspended", "completed", "retired"})
STATUSES = TERMINAL | STARTED | {"scheduled", "unknown", "delayed", "postponed", "cancelled"}
TOURS = frozenset({"atp", "wta"})
OBSERVATION_FIELDS = ("started_seen_at", "final_seen_at", "last_seen_at")


class ObservationConflict(ValueError):
    """The entire capture is rejected; do not overwrite the last usable ledger."""


def require(condition, message: str) -> None:
    if not condition:
        raise ObservationConflict(message)


def utc(value: datetime | str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    require(isinstance(dt, datetime) and dt.utcoffset() == timezone.utc.utcoffset(None),
            "Observation times and normalized schedules must be explicit UTC")
    return dt


def _index(rows: list[dict], name: str) -> dict[str, dict]:
    result = {}
    for row in rows:
        rid = row["id"]
        tour = row["tour"]
        require(tour in TOURS and rid.partition(":")[0] == tour and rid.partition(":")[2],
                f"Invalid {name} identity: {rid}")
        require(rid not in result, f"Duplicate {name} ID: {rid}")
        result[rid] = row
    return result


def _entities(before: dict[str, dict], incoming: dict[str, dict], fields: tuple[str, ...]) -> dict:
    result = deepcopy(before)
    for rid, row in incoming.items():
        prior = before.get(rid)
        if prior is not None:
            require(all(prior.get(k) == row.get(k) for k in fields), f"Changed source identity: {rid}")
        if prior is None:
            result[rid] = deepcopy(row)
        else:
            result[rid].update({k: deepcopy(v) for k, v in row.items() if v is not None})
    return result


def _schedule(row: dict) -> datetime | None:
    return utc(row["scheduled_at"]) if row.get("scheduled_at") else None


def _match(row: dict, prior: dict | None, at: datetime) -> dict:
    mid = row["id"]
    status = row["status"]
    pair = row["player_ids"]
    require(status in STATUSES, f"Unknown match status for {mid}: {status}")
    require(isinstance(pair, list) and len(pair) == 2 and
            (None in pair or len(set(pair)) == 2), f"Malformed player pair for {mid}")
    require(all(pid is None or pid.startswith(row["tour"] + ":") for pid in pair),
            f"Changed player tour for {mid}")
    winner = row.get("winner_id")
    if status in TERMINAL:
        require(winner is not None and None not in pair and winner in pair, f"Invalid terminal result: {mid}")
    else:
        require(winner is None, f"Winner without terminal result: {mid}")
    scheduled = _schedule(row)
    if status in STARTED:
        require(scheduled is None or scheduled <= at, f"Started evidence precedes source schedule: {mid}")
    for field in OBSERVATION_FIELDS:
        require(not row.get(field), f"Source must not supply observation timestamps ({mid}: {field})")
    prior = prior or {}
    started = prior.get("started_seen_at")
    final = prior.get("final_seen_at")
    if prior:
        require(all(prior.get(k) == row.get(k) for k in ("tour", "event_id", "qualifying")),
                f"Changed match identity: {mid}")
        if started or final:
            require(prior["player_ids"] == pair and _schedule(prior) == scheduled,
                    f"Reschedule or player change after observed play/result: {mid}")
        if started:
            require(status in STARTED | TERMINAL, f"Match regressed after observed play: {mid}")
        if final:
            require(all(prior.get(k) == row.get(k) for k in ("status", "winner_id", "score", "tiebreak")),
                    f"Terminal result corrected or regressed: {mid}")
    return {
        **deepcopy(row),
        "started_seen_at": started or (at.isoformat() if status in STARTED else None),
        "final_seen_at": final or (at.isoformat() if status in TERMINAL else None),
        "last_seen_at": at.isoformat(),
    }


def apply_observation(ledger: dict | None, capture: dict, captured_at: datetime | str) -> dict:
    """Return a fresh ledger and enriched cumulative normalized snapshot. Never mutate inputs."""
    at = utc(captured_at)
    require(capture.get("schema_version") == 1 and capture.get("source") == "espn",
            "Expected a raw, normalized ESPN v1 snapshot")
    require(capture.get("observed_at") is None, "Input is already an observed snapshot")
    if ledger is not None:
        require(ledger.get("ledger_version") == 1 and isinstance(ledger.get("snapshot"), dict), "Invalid ledger version")
        require(at > utc(ledger["captured_at"]), "Observation timestamp must advance")
    old = ledger["snapshot"] if ledger else {"events": [], "players": [], "matches": [], "draws": {}}
    events = _entities(_index(old["events"], "event"), _index(capture["events"], "event"),
                       ("tour", "espn_id", "season"))
    players = _entities(_index(old["players"], "player"), _index(capture["players"], "player"), ("tour", "espn_id"))
    matches = _index(deepcopy(old["matches"]), "match")
    incoming = _index(capture["matches"], "match")
    require(incoming, "Capture contains no matches")
    for mid, row in incoming.items():
        event = events.get(row["event_id"])
        require(event is not None and event["tour"] == row["tour"], f"Foreign or missing event for {mid}")
        match = _match(row, matches.get(mid), at)
        require(all(pid is None or pid in players for pid in match["player_ids"]), f"Missing player for {mid}")
        matches[mid] = match
    # A fresh scoreboard without a draw is not fresh evidence for old slots.
    touched = {row["event_id"] for row in incoming.values()}
    draws = {eid: deepcopy(draw) for eid, draw in old.get("draws", {}).items() if eid not in touched}
    for eid, draw in capture.get("draws", {}).items():
        require(eid in events, f"Foreign or missing draw event: {eid}")
        draws[eid] = deepcopy(draw)
    snapshot = {
        "schema_version": 1, "source": "espn", "observed_at": at.isoformat(),
        "events": [events[k] for k in sorted(events)],
        "players": [players[k] for k in sorted(players)],
        "matches": [matches[k] for k in sorted(matches)], "draws": draws,
        "issues": deepcopy(capture.get("issues", [])),
    }
    return {"ledger_version": 1, "captured_at": at.isoformat(), "snapshot": snapshot}


def _write(path: Path, data: dict) -> None:
    # The previous file survives failed validation or a partial write.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        staged = Path(handle.name)
        try:
            json.dump(data, handle, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            handle.write("\n")
            handle.flush()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def _owned_directory(path: Path) -> Path:
    resolved = path.absolute().resolve()
    repo = Path(__file__).resolve().parents[2]
    require(path.name == resolved.name == "tennis-observations" and not path.is_symlink(),
            "Use a private directory named tennis-observations")
    require(not any(k in {"site", "site-data"} for k in resolved.parts),
            "Observation state must not be written into a site tree")
    require(not resolved.is_relative_to(repo) or resolved.is_relative_to(repo / "out"),
            "Write observations under the repository's out directory or a separate private directory")
    return resolved


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--state-dir", type=Path, default=Path("out/tennis-observations"),
                   help="Private directory for the canonical ledger and normalized output")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--capture", type=Path, help="A freshly captured normalized ESPN v1 snapshot")
    mode.add_argument("--export", action="store_true", help="Regenerate normalized.json from the current private ledger")
    p.add_argument("--captured-at", help="Actual observation time, with a UTC offset or Z")
    opts = p.parse_args(argv)
    if bool(opts.capture) != bool(opts.captured_at):
        p.error("--capture and --captured-at must be supplied together")
    try:
        path = _owned_directory(opts.state_dir)
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        state, output, lock = (path / name for name in ("ledger.json", "normalized.json", ".lock"))
        require(not any(f.is_symlink() for f in (state, output, lock)), "No symlinks allowed in observation state")
        with lock.open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            previous = _read(state) if state.exists() else None
            if opts.capture:
                when = utc(opts.captured_at)
                require(when <= datetime.now(timezone.utc), "Capture timestamp cannot be in the future")
                ledger = apply_observation(previous, _read(opts.capture), when)
                _write(state, ledger)
            else:
                require(previous is not None and previous.get("ledger_version") == 1, "No observation ledger to export")
                ledger = previous
            _write(output, ledger["snapshot"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"Observation ledger error: {exc}", file=sys.stderr)
        return 1
    print(f'{len(ledger["snapshot"]["matches"])} cumulative observed matches; normalized snapshot: {output}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
