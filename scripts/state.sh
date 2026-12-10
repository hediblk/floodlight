#!/usr/bin/env bash
# The refresh's data files live in R2, not git (ADR 0007).
#   scripts/state.sh pull   download the public latest archive and unpack it over the working tree
#   scripts/state.sh push   upload these files as latest, plus a dated copy (needs CLOUDFLARE_API_TOKEN)
#   scripts/state.sh d1     load the D1 query tables from these files; pull first to rebuild D1
set -euo pipefail
cd "$(dirname "$0")/.."
PATHS=(site/data data/odds data/results data/players/rosters data/players/baselines)
BUCKET=floodlight-state
URL=${STATE_URL:-https://state.floodlightstats.com/latest.tar.gz}
export CLOUDFLARE_ACCOUNT_ID=${CLOUDFLARE_ACCOUNT_ID:-05b56d3fe81e582ec27b5531d046d098}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

put() {
  npx --yes wrangler@4 r2 object put "$BUCKET/$1" --file "$tmp/state.tar.gz" --remote \
    --content-type application/gzip --cache-control no-cache
}

case ${1:-} in
  pull)
    curl -fsSL --retry 3 "$URL" -o "$tmp/state.tar.gz"
    tar -xzf "$tmp/state.tar.gz"
    ;;
  push)
    # READMEs stay in git; COPYFILE_DISABLE keeps macOS metadata out of the archive.
    COPYFILE_DISABLE=1 tar -czf "$tmp/state.tar.gz" --exclude README.md "${PATHS[@]}"
    day=$(date -u +%F)
    put "daily/$day.tar.gz"  # expires after 90 days (bucket lifecycle rule)
    if [[ $(date -u +%u) == 1 ]]; then put "weekly/$day.tar.gz"; fi  # kept indefinitely
    put latest.tar.gz
    ;;
  d1)
    python scripts/d1_sql.py > "$tmp/load.sql"
    npx --yes wrangler@4 d1 execute floodlight --remote --yes --file "$tmp/load.sql"
    ;;
  *)
    echo "usage: $0 pull|push|d1" >&2
    exit 2
    ;;
esac
