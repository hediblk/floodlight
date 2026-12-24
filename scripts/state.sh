#!/usr/bin/env bash
# The refresh's data files live in R2, not git (ADR 0007).
#   scripts/state.sh pull [tennis]   download the public latest archive and unpack it over the working tree
#   scripts/state.sh push [tennis]   upload these files as latest, plus a dated copy (needs CLOUDFLARE_API_TOKEN)
#   scripts/state.sh check-bootstrap tennis   require an explicit HTTP 404 before a first run
#   scripts/state.sh d1              load the D1 query tables from these files; pull first to rebuild D1
# Tennis keeps its own archive under tennis/, so neither sport's refresh can overwrite the other's files.
set -euo pipefail
cd "$(dirname "$0")/.."
BUCKET=floodlight-state
case ${2:-football} in
  football)
    PATHS=(site/data data/odds data/results data/players/rosters data/players/baselines)
    prefix='' dated='' ;;
  tennis)
    prefix=tennis/ dated=tennis- ;;
  *) echo "unknown state set: $2" >&2; exit 2 ;;
esac
URL=${STATE_URL:-https://state.floodlightstats.com/${prefix}latest.tar.gz}
export CLOUDFLARE_ACCOUNT_ID=${CLOUDFLARE_ACCOUNT_ID:-05b56d3fe81e582ec27b5531d046d098}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# Use the pinned CLI from setup-wrangler without starting npm for each upload.
wrangler=(npx --yes wrangler@4)
if [[ ${GITHUB_ACTIONS:-} == true && -x node_modules/.bin/wrangler ]]; then wrangler=(node_modules/.bin/wrangler); fi

put() {
  "${wrangler[@]}" r2 object put "$BUCKET/$1" --file "${2:-$tmp/state.tar.gz}" --remote \
    --content-type "${3:-application/gzip}" --cache-control no-cache
}

case ${1:-} in
  pull)
    curl -fsSL --retry 3 "$URL" -o "$tmp/state.tar.gz"
    if [[ $prefix ]]; then python3 scripts/tennis_state.py pull "$tmp/state.tar.gz"
    else tar -xzf "$tmp/state.tar.gz"; fi
    ;;
  check-bootstrap)
    [[ $prefix ]] || { echo "check-bootstrap requires tennis state" >&2; exit 2; }
    # Do not use --fail: 404 is the single status that proves absence.
    # Do not follow redirects: a redirect's target could be missing while state exists.
    if ! status=$(curl --silent --show-error --head --output /dev/null --write-out '%{http_code}' \
      --connect-timeout 10 --max-time 30 --retry 2 --retry-max-time 75 "$URL"); then
      echo "Cannot verify tennis state is absent: HEAD failed. Refusing bootstrap." >&2
      exit 1
    fi
    if [[ $status != 404 ]]; then
      echo "Cannot bootstrap tennis state (HTTP $status; expected 404). If state exists, use rebuild_history." >&2
      exit 1
    fi
    ;;
  push)
    if [[ $prefix ]]; then
      python3 scripts/tennis_state.py push "$tmp/state.tar.gz"
    else
      # READMEs stay in git; COPYFILE_DISABLE keeps macOS metadata out of the archive.
      # site/data/tennis is a deploy-time copy of tennis state, never football state.
      COPYFILE_DISABLE=1 tar -czf "$tmp/state.tar.gz" --exclude README.md --exclude site/data/tennis --exclude site/data/tennis-demo "${PATHS[@]}"
    fi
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
    "${wrangler[@]}" d1 execute floodlight --remote --yes --file "$tmp/load.sql"
    ;;
  *)
    echo "usage: $0 pull|push [tennis] | check-bootstrap tennis | d1" >&2
    exit 2
    ;;
esac
