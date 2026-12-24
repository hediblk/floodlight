#!/usr/bin/env bash
# A single acknowledgment archive of the exact public Tennis tree, only written after deploy.
# This contains already-public site JSON, never model inputs or source market spreadsheets.
set -euo pipefail
cd "$(dirname "$0")/.."
key=tennis/published.tar.gz
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
read_archive() {
  local dest=$1 code
  code=$(curl -sS --retry 2 --max-time 60 -w '%{http_code}' -o "$tmp/stored.tar.gz" \
    "${TENNIS_PUBLICATION_URL:-https://state.floodlightstats.com/$key}") || return 1
  case "$code" in
    404) echo "No acknowledged tennis deployment yet"; return 0 ;;
    200) ;;
    *) echo "Tennis publication acknowledgment returned HTTP $code" >&2; return 1 ;;
  esac
  mkdir -p "$dest"
  tar -xzf "$tmp/stored.tar.gz" -C "$dest" || return 1
  test -s "$dest/deployed-at.txt" && test -s "$dest/tennis/index.json"
}

validate_tree() {
  PYTHONPATH=scripts python3 - "$ENABLE_TENNIS" "$@" <<'PY'
from pathlib import Path
import sys
from tennis_state import allowed
from validate_tennis_data import require, utc, validate

live = sys.argv[1] == "live"
root = Path(sys.argv[2])
require(not root.is_symlink() and not any(p.is_symlink() for p in root.rglob("*")), "linked tennis files")
index = validate(root, require_publication_proof=live)
if live:
    require(index["mode"] == "published" and index["source"] == "snapshot", "not a live snapshot")
if len(sys.argv) == 4:
    for path in root.rglob("*"):
        require(path.is_dir() or (path.is_file() and allowed("out/tennis/" + path.relative_to(root).as_posix())),
                "unexpected file in acknowledged archive")
    deployed = utc(Path(sys.argv[3]).read_text().strip())
    require(utc(index["generated_at"]) <= deployed, "acknowledgment predates export")
PY
}

case "${1:-}" in
  pull) read_archive out/tennis-publication ;;
  stage)
    [[ ${ENABLE_TENNIS:-} == live || ${ENABLE_TENNIS:-} == preview ]] || exit 2
    # Do not restore a publication into the refresh workspace: it has no observation ledger.
    tree=out/tennis
    source=latest
    if ! scripts/state.sh pull tennis || ! validate_tree "$tree"; then
      [[ $ENABLE_TENNIS == live ]] || exit 1
      read_archive "$tmp/previous"
      tree=$tmp/previous/tennis
      test -s "$tree/index.json"
      validate_tree "$tree" "$tmp/previous/deployed-at.txt"
      source=acknowledged
      echo "::warning::Using the last acknowledged tennis deployment with its original timestamps."
    fi
    rm -rf site/data/.tennis-staging
    cp -R "$tree" site/data/.tennis-staging
    test ! -e site/data/tennis
    mv site/data/.tennis-staging site/data/tennis
    echo "source=$source" >> "${GITHUB_OUTPUT:-/dev/stdout}"
    ;;
  acknowledge)
    test -s site/data/tennis/index.json
    # Capture the deploy's completion time before fetching the previous acknowledgment.
    date -u +%FT%TZ > "$tmp/deployed-at.txt"
    read_archive "$tmp/previous"
    if [[ -d "$tmp/previous/tennis" ]] && diff -qr "$tmp/previous/tennis" site/data/tennis >/dev/null; then
      echo "This exact tennis export was already acknowledged"; exit 0
    fi
    COPYFILE_DISABLE=1 tar -czf "$tmp/publication.tar.gz" -C "$tmp" deployed-at.txt -C "$PWD/site/data" tennis
    wrangler=(npx --yes wrangler@4)
    if [[ ${GITHUB_ACTIONS:-} == true && -x node_modules/.bin/wrangler ]]; then wrangler=(node_modules/.bin/wrangler); fi
    "${wrangler[@]}" r2 object put "floodlight-state/$key" --file "$tmp/publication.tar.gz" --remote \
      --content-type application/gzip --cache-control no-store
    ;;
  *) echo "usage: $0 pull|stage|acknowledge" >&2; exit 2 ;;
esac
