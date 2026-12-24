import argparse
import re
import tarfile
from pathlib import Path

INDEX = "out/tennis/index.json"
EXACT = {
    INDEX,
    "out/tennis/players-atp.json",
    "out/tennis/players-wta.json",
    "out/tennis-observations/ledger.json",
    "out/tennis-observations/normalized.json",
    "out/tennis-history.json",
}
PATTERNS = (
    r"out/tennis/events/[0-9]{4}/(?:atp|wta)-[a-z0-9-]+\.json",
    r"out/tennis/history/[0-9]{4}/tennis-forecasts/(?:atp|wta)\.json",
)


def allowed(path):
    return path in EXACT or any(re.fullmatch(pattern, path) for pattern in PATTERNS)


def check_path(path):
    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
        raise ValueError(f"Tennis state must not use symlinks: {path}")


def push(archive):
    # R2 exposes the tennis state archive. No scorecard, raw market snapshot,
    # or other private market working file is eligible for public export.
    if not Path(INDEX).is_file():
        raise ValueError("No tennis export to store")
    files = set(Path("out/tennis").rglob("*"))
    files.update(Path(exact) for exact in EXACT)
    with tarfile.open(archive, "w:gz", compresslevel=6) as target:
        for path in sorted(files):
            if not allowed(path.as_posix()):
                continue
            check_path(path)
            if path.is_file():
                target.add(path, recursive=False)
            elif path.exists():
                raise ValueError(f"Not a tennis state file: {path}")


def pull(archive):
    with tarfile.open(archive, "r:gz") as source:
        selected = {}
        for entry in source.getmembers():
            name = entry.name.removeprefix("./")
            if not allowed(name):
                continue  # Also ignore any private files in a legacy archive.
            if not entry.isfile() or name in selected:
                raise ValueError(f"Invalid or duplicate tennis state member: {name}")
            check_path(Path(name))
            selected[name] = entry
        if INDEX not in selected:
            raise ValueError("Tennis state archive is missing its index")
        source.extractall(members=selected.values(), filter="data")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("pull", "push"))
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        (pull if args.command == "pull" else push)(args.archive)
    except (OSError, ValueError, tarfile.TarError) as exc:
        parser.exit(1, f"Tennis state: {exc}\n")
