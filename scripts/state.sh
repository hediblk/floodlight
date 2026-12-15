#!/usr/bin/env bash
# The refresh's data files live in R2, not git (ADR 0007).
#   scripts/state.sh pull [tennis]   download the public latest archive and unpack it over the working tree
#   scripts/state.sh push [tennis]   upload these files as latest, plus a dated copy (needs CLOUDFLARE_API_TOKEN)
#   scripts/state.sh d1              load the D1 query tables from these files; pull first to rebuild D1
# Tennis keeps its own archive under tennis/, so neither sport's refresh can overwrite the other's files.
set -euo pipefail
cd "$(dirname "$0")/.."
BUCKET=floodlight-state
case ${2:-football} in
  football)
    PATHS=(site/data data/odds data/results data/players/rosters data/players/baselines)
    prefix= dated= ;;
  tennis)
    # The exporter's tree, the observation ledger (observation times can't be fetched again),
    # tennis-data.co.uk versions with the scorecard, and the rating history behind live forecasts.
    PATHS=(out/tennis out/tennis-observations out/tennis-market out/tennis-history.json)
    prefix=tennis/ dated=tennis- ;;
  *) echo "unknown state set: $2" >&2; exit 2 ;;
esac
URL=${STATE_URL:-https://state.floodlightstats.com/${prefix}latest.tar.gz}
export CLOUDFLARE_ACCOUNT_ID=${CLOUDFLARE_ACCOUNT_ID:-05b56d3fe81e582ec27b5531d046d098}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

put() {
  npx --yes wrangler@4 r2 object put "$BUCKET/$1" --file "${2:-$tmp/state.tar.gz}" --remote \
    --content-type "${3:-application/gzip}" --cache-control no-cache
}

case ${1:-} in
  pull)
    curl -fsSL --retry 3 "$URL" -o "$tmp/state.tar.gz"
    tar -xzf "$tmp/state.tar.gz"
    ;;
  push)
    if [[ $prefix ]]; then
      [[ -f out/tennis/index.json ]] || { echo "no tennis export to store" >&2; exit 1; }
      have=(); for p in "${PATHS[@]}"; do [[ -e $p ]] && have+=("$p"); done
      PATHS=("${have[@]}")
    fi
    # READMEs stay in git; COPYFILE_DISABLE keeps macOS metadata out of the archive.
    # site/data/tennis is a deploy-time copy of tennis state, never football state.
    COPYFILE_DISABLE=1 tar -czf "$tmp/state.tar.gz" --exclude README.md --exclude site/data/tennis "${PATHS[@]}"
    day=$(date -u +%F)
    put "daily/$dated$day.tar.gz"  # expires after 90 days (bucket lifecycle rule)
    if [[ $(date -u +%u) == 1 ]]; then put "weekly/$dated$day.tar.gz"; fi  # kept indefinitely
    put "${prefix}latest.tar.gz"
    # The cron Worker reads this to decide when tennis is due.
    if [[ $prefix ]]; then put tennis/index.json out/tennis/index.json application/json; fi
    ;;
  d1)
    [[ -z $prefix ]] || { echo "d1 loads football state only" >&2; exit 2; }
    python scripts/d1_sql.py > "$tmp/load.sql"
    npx --yes wrangler@4 d1 execute floodlight --remote --yes --file "$tmp/load.sql"
    ;;
  *)
    echo "usage: $0 pull|push [tennis] | d1" >&2
    exit 2
    ;;
esac
