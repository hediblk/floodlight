import os
import subprocess
import tarfile
from pathlib import Path
from shutil import copy2

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def runners(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import build_tennis_data as exporter
    from rehearse_tennis import sample

    monkeypatch.setattr(exporter, "MODE", "published")
    # Each checkout starts clean; only the mock bucket is shared between runners.
    bucket = tmp_path / "bucket"
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, body in {
        "npx": """
            [[ $3 == r2 && $4 == object && $5 == put && $6 == floodlight-state/* ]]
            target="$MOCK_R2/${6#floodlight-state/}"
            mkdir -p "$(dirname "$target")"
            cp "$8" "$target"
        """,
        "curl": """
            if [[ $1 == -sS ]]; then
              [[ ${!#} == https://state.floodlightstats.com/tennis/published.tar.gz ]]
              if [[ -f "$MOCK_R2/tennis/published.tar.gz" ]]; then
                cp "$MOCK_R2/tennis/published.tar.gz" "${@: -2:1}"
                echo 200
              else echo 404; fi
            else
              [[ $4 == https://state.floodlightstats.com/* ]]
              cp "$MOCK_R2/${4#https://state.floodlightstats.com/}" "$6"
            fi
        """,
        "date": 'if [[ $2 == +%FT%TZ ]]; then echo 2027-01-15T00:10:00Z; else /bin/date "$@"; fi',
    }.items():
        script = tools / name
        script.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
        script.chmod(0o755)

    def checkout(name):
        root = tmp_path / name
        (root / "scripts").mkdir(parents=True)
        for file in ("state.sh", "tennis_state.py", "tennis_publication.sh",
                     "validate_site_data.py", "validate_tennis_data.py"):
            copy2(ROOT / "scripts" / file, root / "scripts" / file)

        def run(*args, mode="live", ok=True):
            result = subprocess.run(
                [root / "scripts" / args[0], *args[1:]], cwd=root, text=True, capture_output=True,
                env={"PATH": f"{tools}:{os.environ['PATH']}", "MOCK_R2": str(bucket),
                     "ENABLE_TENNIS": mode, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            assert (result.returncode == 0) == ok, (result.stdout, result.stderr)
            return result.stdout

        return root, run

    football, push_football = checkout("football")
    for name in ("site/data/tennis", "site/data/.tennis-staging", "site/data/tennis-demo",
                 "data/odds", "data/results", "data/players/rosters", "data/players/baselines"):
        (football / name).mkdir(parents=True)
        (football / name / "obsolete").touch()
    (football / "site/data/index.json").write_text("old football")
    push_football("state.sh", "push")
    tennis, push_tennis = checkout("tennis")
    exporter.refresh(tennis / "out/tennis", sample(), "2027-01-15T00:00:00Z")
    push_tennis("state.sh", "push", "tennis")
    return bucket, checkout


@pytest.mark.parametrize("first", ["football", "tennis"])
def test_interleaved_refreshes_ship_both_latest_versions(runners, first):
    from build_tennis_data import refresh
    from rehearse_tennis import sample

    bucket, checkout = runners
    football, f = checkout("next-football")
    tennis, t = checkout("next-tennis")
    f("state.sh", "pull")
    t("state.sh", "pull", "tennis")
    assert not (football / "out/tennis").exists() and not (tennis / "site/data").exists()
    (football / "site/data/index.json").write_text("next football")
    refresh(tennis / "out/tennis", sample(), "2027-01-15T00:05:00Z")
    pushes = {"football": lambda: f("state.sh", "push"), "tennis": lambda: t("state.sh", "push", "tennis")}
    for sport in (first, "tennis" if first == "football" else "football"):
        pushes[sport]()
        site, deploy = checkout(f"after-{sport}")
        deploy("state.sh", "pull")
        assert "source=latest" in deploy("tennis_publication.sh", "stage")
        expected = "old football" if sport == first == "tennis" else "next football"
        assert (site / "site/data/index.json").read_text() == expected
        index = (site / "site/data/tennis/index.json").read_bytes()
        assert index == (bucket / "tennis/index.json").read_bytes()
        assert (b"00:00:00Z" if sport == first == "football" else b"00:05:00Z") in index
    with tarfile.open(bucket / "latest.tar.gz") as archive:
        assert not any("tennis" in name for name in archive.getnames())


def test_football_pull_ignores_legacy_tennis_files(runners):
    bucket, checkout = runners
    old = bucket.parent / "football/site/data"
    with tarfile.open(bucket / "latest.tar.gz", "w:gz") as archive:
        archive.add(old, arcname="site/data")
    site, deploy = checkout("legacy")
    deploy("state.sh", "pull")
    assert list((site / "site/data").iterdir()) == [site / "site/data/index.json"]


def test_live_deploy_recovers_only_valid_acknowledged_tree(runners):
    bucket, checkout = runners
    site, deploy = checkout("original")
    deploy("state.sh", "pull")
    deploy("tennis_publication.sh", "stage")
    deploy("tennis_publication.sh", "acknowledge")
    published = bucket / "tennis/published.tar.gz"
    before = published.read_bytes()
    (bucket / "tennis/latest.tar.gz").write_bytes(b"truncated")
    restored, recover = checkout("retained")
    recover("state.sh", "pull")
    assert "source=acknowledged" in recover("tennis_publication.sh", "stage")

    def files(root):
        return {f.relative_to(root): f.read_bytes() for f in (root / "site/data").rglob("*.json")}

    assert files(site) == files(restored)
    assert published.read_bytes() == before
    assert not (restored / "out/tennis").exists()

    preview, hidden = checkout("preview")
    hidden("state.sh", "pull")
    hidden("tennis_publication.sh", "stage", mode="preview", ok=False)
    assert not (preview / "site/data/tennis").exists()
    # A readable archive with a valid-looking export but no valid timestamp also fails closed.
    time = site / "deployed-at.txt"
    time.write_text("2027-01-14T00:00:00Z")
    with tarfile.open(published, "w:gz") as archive:
        archive.add(time, arcname=time.name)
        archive.add(site / "site/data/tennis", arcname="tennis")
    fallback, football_only = checkout("failed")
    football_only("state.sh", "pull")
    football_only("tennis_publication.sh", "stage", ok=False)
    assert (fallback / "site/data/index.json").read_text() == "old football"
    assert not (fallback / "site/data/tennis").exists()
