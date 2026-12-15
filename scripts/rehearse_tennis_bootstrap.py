import argparse
from datetime import UTC, datetime, timedelta
from filecmp import cmp
import json
import os
from pathlib import Path
from shutil import copyfile
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from time import sleep

ROOT = Path(__file__).resolve().parents[1]


def rehearse(work, history, capture):
    first, restored = work / "first", work / "restored"
    (first / "out").mkdir(parents=True)
    restored.mkdir()
    env = dict(os.environ, ENABLE_TENNIS="1", PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1")

    def invoke(*args, cwd=first):
        result = run([sys.executable, *args], cwd=cwd, env=env)
        if result.returncode:
            sys.exit("Bootstrap rehearsal stopped. Resolve the error above before starting the first refresh.")

    copyfile(history, first / "out/tennis-history.json")
    if capture is None:
        matches = json.loads((first / "out/tennis-history.json").read_text())["matches"]
        last = max((m["scheduled_at"] for m in matches if m["scheduled_at"]), default=None)
        if not last:
            sys.exit("Missing dated rating history; rebuild it before bootstrapping.")
        today = datetime.now(UTC).date()
        start = max(today - timedelta(days=14), datetime.fromisoformat(last).date() + timedelta(days=1))
        end = today + timedelta(days=7)
        if start > end:
            sys.exit("No dates after rating history in this refresh window; wait before bootstrapping.")
        print(f"ESPN refresh window: {start} through {end} UTC.", flush=True)
        capture = first / "capture.json"
        invoke("-m", "tennis.ingest", "--dates", f"{start:%Y%m%d}-{end:%Y%m%d}",
               "--draws", "--max-age", "0", "--output", capture)
    if not any(len(row["player_ids"]) == 2 and all(row["player_ids"])
               for row in json.loads(capture.read_text())["matches"]):
        sys.exit("No named singles pairing. Wait for a fresh scoreboard; do not bootstrap from placeholders.")

    invoke("-m", "tennis.observations", "--capture", capture.resolve(),
           "--captured-at", datetime.now(UTC).isoformat())
    sleep(1)
    scripts = ROOT / "scripts"
    invoke(scripts / "build_tennis_data.py", "--data", "out/tennis-observations/normalized.json",
           "--as-of", datetime.now(UTC).isoformat(), "--mode", "rehearsal", "--history", "out/tennis-history.json",
           "--calibration", ROOT / "src/tennis/tennis_calibration.json")
    invoke(scripts / "validate_tennis_data.py", "--data", "out/tennis")
    archive = work / "state.tar.gz"
    invoke(scripts / "tennis_state.py", "push", archive)
    invoke(scripts / "tennis_state.py", "pull", archive, cwd=restored)
    invoke(scripts / "validate_tennis_data.py", "--data", "out/tennis", cwd=restored)
    for path in (first / "out").rglob("*.json"):
        key = path.relative_to(first)
        if not (restored / key).is_file() or not cmp(path, restored / key, shallow=False):
            sys.exit(f"Missing or changed after local archive restore: {key}")
    print("Restored all rehearsal JSON files byte-for-byte. No R2 operation, deployment or publication.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Exercise the first refresh and restore in throwaway directories.")
    parser.add_argument("--history", required=True, type=Path, help="Normalized rating history before the capture")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--fetch", action="store_true", help="Fetch both tours from ESPN in the workflow's UTC window")
    source.add_argument("--capture", type=Path, help="Offline: raw normalized tennis.ingest output, not a ledger")
    args = parser.parse_args()
    try:
        with TemporaryDirectory() as tmp:
            rehearse(Path(tmp).resolve(), args.history, args.capture)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        parser.exit(1, f"Bootstrap rehearsal failed: {exc}\n")
