import os
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.parametrize("mode", ["publish", "reject", "all-fail"])
def test_refresh_publishes_only_a_valid_candidate(tmp_path, mode):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(Path(__file__).resolve().parents[1] / "scripts/refresh_site.sh", scripts)
    data = tmp_path / "site/data"
    data.mkdir(parents=True)
    (data / "updated.txt").write_text("old")
    (data / "retained.txt").write_text("previous competition")
    (data / "stale.txt").write_text("removed in candidate")
    commands = tmp_path / "bin"
    commands.mkdir()
    python_stub = commands / "python"
    python_stub.write_text('''#!/bin/sh
case "$1" in
  scripts/build_site_data.py)
    [ "$MODE" != all-fail ] || exit 1
    dest=""
    while [ $# -gt 0 ]; do
      if [ "$1" = --dest ]; then dest="$2"; shift 2
      elif [ "$1" = --fresh-out ]; then printf "la-liga\\n" > "$2"; shift 2
      else shift
      fi
    done
    printf fresh > "$dest/updated.txt"
    rm -f "$dest/stale.txt"
    printf build >> calls
    ;;
  scripts/validate_site_data.py)
    [ "$(cat "$3/updated.txt")" = fresh ] || exit 2
    [ ! -e "$3/stale.txt" ] || exit 2
    printf validate >> calls
    [ "$MODE" != reject ]
    ;;
  *) exit 2 ;;
esac
''')
    python_stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{commands}:{os.environ['PATH']}", "MODE": mode}
    result = subprocess.run(["bash", str(scripts / "refresh_site.sh")], env=env, capture_output=True, text=True)
    assert result.returncode == (0 if mode == "publish" else 1), result.stderr
    assert (data / "updated.txt").read_text() == ("fresh" if mode == "publish" else "old")
    assert (data / "retained.txt").read_text() == "previous competition"
    assert (data / "stale.txt").exists() == (mode != "publish")
    if mode == "all-fail":
        assert not (tmp_path / "calls").exists()
    else:
        assert (tmp_path / "calls").read_text() == "buildvalidate"
