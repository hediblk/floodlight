import os
import subprocess
from pathlib import Path
from shutil import copy2

import pytest


@pytest.fixture
def deployment(tmp_path, monkeypatch):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    import build_tennis_data as exporter
    from rehearse_tennis import sample

    # Run the real archive and staging scripts against a local bucket.
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    for name, body in {
        "npx": 'mkdir -p "$BUCKET_ROOT/$(dirname "$6")"; cp "$8" "$BUCKET_ROOT/$6"',
        "curl": """
            if [[ $1 == -sS ]]; then
                file="$BUCKET_ROOT/floodlight-state/tennis/published.tar.gz"
                if [[ -f "$file" ]]; then cp "$file" "${@: -2:1}"; echo 200; else echo 404; fi
            else
                cp "$BUCKET_ROOT/floodlight-state/${4#https://state.floodlightstats.com/}" "$6"
            fi
        """,
        "date": 'echo "2027-01-15T00:10:00Z"',
    }.items():
        tool = tmp_path / name
        tool.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
        tool.chmod(0o755)

    def run(root, *args):
        if not (root / "scripts").exists():
            (root / "scripts").mkdir(parents=True)
            for name in ("state.sh", "tennis_state.py", "tennis_publication.sh",
                         "validate_site_data.py", "validate_tennis_data.py"):
                copy2(scripts / name, root / "scripts" / name)
        return subprocess.check_output(
            [root / "scripts" / args[0], *args[1:]], cwd=root, text=True,
            env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "BUCKET_ROOT": str(bucket),
                 "ENABLE_TENNIS": "live", "PYTHONDONTWRITEBYTECODE": "1"},
        )

    football, tennis = tmp_path / "football", tmp_path / "tennis"
    for path in ("site/data/tennis", "data/odds", "data/results", "data/players/rosters", "data/players/baselines"):
        (football / path).mkdir(parents=True)
    (football / "site/data/index.json").write_text("new football")
    (football / "site/data/tennis/index.json").write_text("stale tennis")
    monkeypatch.setattr(exporter, "MODE", "published")
    exporter.refresh(tennis / "out/tennis", sample(), "2027-01-15T00:00:00Z")
    run(tennis, "state.sh", "push", "tennis")
    run(football, "state.sh", "push")
    return run, bucket / "floodlight-state/tennis"


def test_football_refresh_preserves_latest_tennis(deployment, tmp_path):
    run, bucket = deployment
    site = tmp_path / "deploy"
    run(site, "state.sh", "pull")
    assert "source=latest" in run(site, "tennis_publication.sh", "stage")
    assert (site / "site/data/index.json").read_text() == "new football"
    assert (site / "site/data/tennis/index.json").read_bytes() == (bucket / "index.json").read_bytes()


def test_bad_archive_restores_only_acknowledged_tennis(deployment, tmp_path):
    run, bucket = deployment
    site, retry = tmp_path / "deploy", tmp_path / "retry"
    run(site, "state.sh", "pull")
    run(site, "tennis_publication.sh", "stage")
    run(site, "tennis_publication.sh", "acknowledge")
    (bucket / "latest.tar.gz").write_bytes(b"truncated")
    run(retry, "state.sh", "pull")
    assert "source=acknowledged" in run(retry, "tennis_publication.sh", "stage")
    assert (retry / "site/data/tennis/index.json").read_bytes() == (site / "site/data/tennis/index.json").read_bytes()
