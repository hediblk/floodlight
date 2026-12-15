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

case "${1:-}" in
  pull) read_archive out/tennis-publication ;;
  acknowledge)
    test -s site/data/tennis/index.json
    # Capture the deploy's completion time before fetching the previous acknowledgment.
    date -u +%FT%TZ > "$tmp/deployed-at.txt"
    read_archive "$tmp/previous"
    if [[ -d "$tmp/previous/tennis" ]] && diff -qr "$tmp/previous/tennis" site/data/tennis >/dev/null; then
      echo "This exact tennis export was already acknowledged"; exit 0
    fi
    tar -czf "$tmp/publication.tar.gz" -C "$tmp" deployed-at.txt -C "$PWD/site/data" tennis
    npx --yes wrangler@4 r2 object put "floodlight-state/$key" --file "$tmp/publication.tar.gz" --remote \
      --content-type application/gzip --cache-control no-store
    ;;
  *) echo "usage: $0 pull|acknowledge" >&2; exit 2 ;;
esac
