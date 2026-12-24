#!/usr/bin/env bash
# Rerun every forecast shown on the website in-process, then validate and publish site/data.
# Requires FOOTBALL_DATA_API_KEY in .env (or the environment) and the root package installed (`pip install -e .`).
# A failed competition keeps its last published data; all-fail or invalid exports fail the refresh.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
N_SIM=${N_SIM:-10000}

warn() {
  if [[ -n "${GITHUB_ACTIONS:-}" ]]; then echo "::warning::$1"; else echo "WARNING: $1" >&2; fi
}

mkdir -p out || exit 1
candidate=$(mktemp -d "$PWD/out/refresh.XXXXXX") || exit 1
cleanup() {
  if [[ -d "$candidate/previous" && ! -e site/data ]]; then
    mv "$candidate/previous" site/data || return 1
  fi
  rm -rf "$candidate"
}
trap cleanup EXIT
data=$candidate/data
export FOOTBALL_DATA_REQUEST_LOG=$candidate/requests.json
cp -R site/data "$data" || exit 1

python scripts/build_site_data.py --refresh --n-sim "$N_SIM" --dest "$data" --fresh-out "$candidate/fresh.txt" || exit 1

# Calendars and Backtest read the forecasts but do not use match detail.
python scripts/build_schedule.py --data "$data" &
schedule=$!
backtest=
if [[ "${ENABLE_BACKTEST:-0}" == 1 ]]; then
  python scripts/build_backtest_data.py --current-only --site-data "$data" --dest "$data/backtest" &
  backtest=$!
fi

fresh=$(cat "$candidate/fresh.txt" 2>/dev/null || true)
if [[ -n "$fresh" ]]; then
  # shellcheck disable=SC2086
  python scripts/fetch_events.py --data "$data" --competitions $fresh || warn "Match event ingestion failed; forecasts are still published."
fi
# Both consumers now see the complete match sheets and write separate files.
python scripts/build_insights.py --data "$data" &
insights=$!
python scripts/build_squads.py --download-players --publish --usage \
  --players .cache/players/ea/fc27-2026-09-12.csv --roster-cache .cache/players/rosters --site-data "$data" &
squads=$!

wait "$schedule" || warn "Extra competition schedule refresh failed; keeping previous schedule file."
if [[ -n "$backtest" ]]; then
  wait "$backtest" || warn "Backtest refresh failed; keeping the previous backtest file and timestamp."
fi
wait "$insights" || warn "Club profiles and highlights failed; keeping previous files."
if ! wait "$squads" || ! python scripts/validate_site_data.py --data "$data" --site site; then
  warn "Squad build or site validation failed. Retrying with previous squad files and timestamps."
  rm -rf "$data/squads" || exit 1
  if [[ -d site/data/squads ]]; then cp -R site/data/squads "$data/" || exit 1; fi
  python scripts/validate_site_data.py --data "$data" --site site || exit 1
fi

mv site/data "$candidate/previous" && mv "$data" site/data || exit 1
