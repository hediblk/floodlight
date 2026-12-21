#!/usr/bin/env bash
# Rerun every forecast shown on the website in-process, then validate and publish site/data.
# Requires FOOTBALL_DATA_API_KEY in .env (or the environment) and the root package installed (`pip install -e .`).
# A failed competition keeps its last published data; all-fail or invalid exports fail the refresh.
set -uo pipefail
cd "$(dirname "$0")/.."
N_SIM=${N_SIM:-10000}

warn() {
  if [[ -n "${GITHUB_ACTIONS:-}" ]]; then echo "::warning::$1"; else echo "WARNING: $1" >&2; fi
}

candidate=$(mktemp -d) || exit 1
trap 'rm -rf "$candidate" site/data.next' EXIT
cp -R site/data "$candidate/data" || exit 1

python scripts/build_site_data.py --refresh --n-sim "$N_SIM" --dest "$candidate/data" --fresh-out "$candidate/fresh.txt" || exit 1
fresh=$(cat "$candidate/fresh.txt" 2>/dev/null || true)
if [[ -n "$fresh" ]]; then
  # shellcheck disable=SC2086
  python scripts/fetch_events.py --data "$candidate/data" --competitions $fresh || warn "Match event ingestion failed; forecasts are still published."
fi
python scripts/build_insights.py --data "$candidate/data" || warn "Club profiles and highlights failed; keeping previous files."
python scripts/build_schedule.py --data "$candidate/data" || warn "Extra competition schedule refresh failed; keeping previous schedule file."
python scripts/build_europe.py --data "$candidate/data" || warn "UEFA standings refresh incomplete; keeping prior tables for failed competitions."

if [[ "${ENABLE_BACKTEST:-0}" == 1 ]]; then
  python scripts/build_backtest_data.py --current-only --site-data "$candidate/data" \
    --dest "$candidate/data/backtest" || warn "Backtest refresh failed; keeping the previous backtest file and timestamp."
fi

squad_candidate=$(mktemp -d) || exit 1
cp -R "$candidate/data" "$squad_candidate/data" || exit 1
if python scripts/build_squads.py --download-players --publish --usage \
    --players .cache/players/ea/fc27-2026-09-12.csv --roster-cache .cache/players/rosters \
    --site-data "$squad_candidate/data" && \
    python scripts/validate_site_data.py --data "$squad_candidate/data" --site site; then
  cp -R "$squad_candidate/data/squads" "$candidate/data/" || exit 1
else
  warn "Squad refresh failed; keeping previous squad files and timestamps."
fi
rm -rf "$squad_candidate"

python scripts/validate_site_data.py --data "$candidate/data" --site site || exit 1
rm -rf site/data.next && cp -R "$candidate/data" site/data.next && rm -rf site/data && mv site/data.next site/data || exit 1
