import io
import os
import subprocess
import tarfile
from pathlib import Path
from shutil import copy2

import pytest

ROOT = Path(__file__).resolve().parents[1]
INDEX = "out/tennis/index.json"
COMPANIONS = (
    "out/tennis/players-atp.json",
    "out/tennis/events/2027/atp-australian-open.json",
    "out/tennis/history/2027/tennis-forecasts/wta.json",
    "out/tennis-observations/ledger.json",
    "out/tennis-observations/normalized.json",
    "out/tennis-history.json",
)
PRIVATE = (
    "out/tennis-market/seasons/atp/vendor.xlsx",
    "out/tennis-market/market-p1.json",
    "out/tennis-market/tennis-scorecard.json",
    "out/tennis/tennis-scorecard.json",
    "out/tennis/unknown-price-dump.json",
    "out/tennis-observations/.lock",
)


@pytest.fixture
def workspace(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ("state.sh", "tennis_state.py"):
        copy2(ROOT / "scripts" / name, scripts / name)
    tools = tmp_path / "bin"
    tools.mkdir()
    commands = {
        "curl": """#!/usr/bin/env bash
        if [[ $1 == --silent ]]; then
          [[ $3 == --head ]] || exit 2
          for a in "$@"; do [[ $a = -L || $a = --location ]] && exit 2; done
          printf '%s' "$MOCK_HTTP"
          exit "$MOCK_RC"
        fi
        cp "$MOCK_DOWNLOAD" "${@: -1}"
        """,
        "npx": """#!/usr/bin/env bash
        key=$6
        file=$8
        mkdir -p "mock-uploads/$(dirname "$key")"
        cp "$file" "mock-uploads/$key"
        """,
    }
    for name, script in commands.items():
        target = tools / name
        target.write_text(script, encoding="utf-8")
        target.chmod(0o755)

    def state(command, **overrides):
        env = {
            **os.environ,
            "PATH": f"{tools}:{os.environ['PATH']}",
            "STATE_URL": "https://state.example/tennis/latest.tar.gz",
            **overrides,
        }
        return subprocess.run(
            [scripts / "state.sh", command, "tennis"], cwd=tmp_path, env=env,
            capture_output=True, text=True,
        )

    return tmp_path, state


@pytest.mark.parametrize(("status", "rc", "permitted"), [
    ("404", "0", True),
    ("404", "6", False),
    ("000", "28", False),
    ("200", "0", False),
    ("301", "0", False),
    ("403", "0", False),
    ("405", "0", False),
    ("429", "0", False),
    ("503", "0", False),
    ("", "0", False),
])
def test_bootstrap_requires_successful_exact_404(workspace, status, rc, permitted):
    _, state = workspace
    run = state("check-bootstrap", MOCK_HTTP=status, MOCK_RC=rc)
    assert (run.returncode == 0) == permitted, run.stderr


def test_all_archive_uploads_exclude_market_files(workspace):
    root, state = workspace
    allowed = (INDEX, *COMPANIONS)
    for name in (*allowed, *PRIVATE):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("sentinel")
    run = state("push")
    assert run.returncode == 0, run.stderr
    stored = root / "mock-uploads/floodlight-state"
    assert (stored / "tennis/index.json").read_text() == "sentinel"
    assert (stored / "tennis/latest.tar.gz").is_file()
    assert len(list((stored / "daily").glob("*.tar.gz"))) == 1
    for archive in stored.rglob("*.tar.gz"):
        with tarfile.open(archive) as entries:
            assert set(entries.getnames()) == set(allowed)


def fixture_archive(path, files, linked_name=None):
    with tarfile.open(path, "w:gz") as contents:
        for name in files:
            info = tarfile.TarInfo(name)
            if name == linked_name:
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/passwd"
                contents.addfile(info)
            else:
                info.size = 4
                contents.addfile(info, io.BytesIO(b"test"))


def test_pull_ignores_legacy_market_members(workspace):
    root, state = workspace
    archive = root / "legacy.tar.gz"
    fixture_archive(archive, (INDEX, *COMPANIONS, *PRIVATE, "../escape"))
    run = state("pull", MOCK_DOWNLOAD=str(archive))
    assert run.returncode == 0, run.stderr
    for name in (INDEX, *COMPANIONS):
        assert (root / name).read_text() == "test"
    assert not any((root / name).exists() for name in PRIVATE)


@pytest.mark.parametrize(("files", "link"), [
    ((INDEX, INDEX), None),
    ((INDEX,), INDEX),
    ((COMPANIONS[-1],), None),
])
def test_invalid_archive_does_not_restore_state(workspace, files, link):
    root, state = workspace
    archive = root / "invalid.tar.gz"
    fixture_archive(archive, files, link)
    assert state("pull", MOCK_DOWNLOAD=str(archive)).returncode != 0
    assert not (root / INDEX).exists()


def test_public_archive_cannot_upload_a_symlink(workspace):
    root, state = workspace
    safe = root / "sensitive.txt"
    safe.write_text("private")
    match = root / INDEX
    match.parent.mkdir(parents=True)
    match.symlink_to(safe)
    run = state("push")
    assert run.returncode != 0
    assert not (root / "mock-uploads").exists()
