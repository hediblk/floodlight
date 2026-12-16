import os
import subprocess
from pathlib import Path
from shutil import copy2


def test_live_tennis_falls_back_to_last_acknowledged_export(tmp_path, monkeypatch):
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
            (root / "site/data").mkdir(parents=True)
            for name in ("state.sh", "tennis_state.py", "tennis_publication.sh",
                         "validate_site_data.py", "validate_tennis_data.py"):
                copy2(scripts / name, root / "scripts" / name)
        return subprocess.check_output(
            [root / "scripts" / args[0], *args[1:]], cwd=root, text=True,
            env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "BUCKET_ROOT": str(bucket),
                 "ENABLE_TENNIS": "live", "PYTHONDONTWRITEBYTECODE": "1"},
        )

    tennis = tmp_path / "tennis"
    monkeypatch.setattr(exporter, "MODE", "published")
    exporter.refresh(tennis / "out/tennis", sample(), "2027-01-15T00:00:00Z")
    run(tennis, "state.sh", "push", "tennis")
    site, retry = tmp_path / "deploy", tmp_path / "retry"
    assert "source=latest" in run(site, "tennis_publication.sh", "stage")
    run(site, "tennis_publication.sh", "acknowledge")

    (bucket / "floodlight-state/tennis/latest.tar.gz").write_bytes(b"truncated")
    assert "source=acknowledged" in run(retry, "tennis_publication.sh", "stage")
    assert (retry / "site/data/tennis/index.json").read_bytes() == (tennis / "out/tennis/index.json").read_bytes()
