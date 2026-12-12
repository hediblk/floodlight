import argparse
import csv
from datetime import datetime, timezone
import os
from pathlib import Path

from dotenv import load_dotenv

from standing_prediction.odds import the_odds_api_archive_snapshots
from standing_prediction.predict_positions import COMPETITION_TO_THE_ODDS_API_SPORT

SPORTS = {**COMPETITION_TO_THE_ODDS_API_SPORT, "CL": "soccer_uefa_champs_league",
          "EL": "soccer_uefa_europa_league", "ECL": "soccer_uefa_europa_conference_league"}
DOMESTIC = set(COMPETITION_TO_THE_ODDS_API_SPORT)


def _archived_today(path, day):
    if not path.exists():
        return False
    with path.open(newline="", encoding="utf-8") as handle:
        return any(datetime.fromisoformat(row["fetched_at"].replace("Z", "+00:00")).astimezone(timezone.utc).date() == day
                   for row in csv.DictReader(handle) if row.get("fetched_at"))


def _append_csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, mode="a", header=not path.exists(), index=False, float_format="%.5f")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Append today's bookmaker 1X2 odds for the site competitions and European cups.")
    parser.add_argument("--out", type=Path, default=Path("data/odds"))
    parser.add_argument("--regions", default="eu")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    load_dotenv()
    if not (os.getenv("ODDS_API_KEY") or os.getenv("ODDS_DATA_API_KEY")):
        print("ODDS_API_KEY is not set; skipping the odds archive.")
        return 0
    now = datetime.now(timezone.utc)
    season = now.year - (now.month < 7)
    failed = []
    for code, sport in SPORTS.items():
        path = args.out / str(season) / f"{code}.csv"
        price_path = path.with_name(f"{code}_prices.csv")
        need_prices = code in DOMESTIC
        has_today = _archived_today(path, now.date())
        if not args.force and has_today and (not need_prices or _archived_today(price_path, now.date())):
            print(f"{code}: already archived today")
            continue
        quota = {}
        try:
            snapshot, prices = the_odds_api_archive_snapshots(
                sport_key=sport, competition=code, regions=args.regions, fetched_at=now,
                markets="h2h,totals" if need_prices else "h2h", on_response_headers=quota.update,
            )
        except (ValueError, OSError, RuntimeError) as exc:
            failed.append(code)
            print(f"{code}: odds unavailable ({type(exc).__name__})")
            continue
        usage = " ".join(f"{k.removeprefix('x-requests-')}={quota[k]}"
                         for k in ("x-requests-last", "x-requests-used", "x-requests-remaining") if quota.get(k) is not None)
        if usage:
            print(f"{code}: The Odds API quota {usage}")
        if need_prices and not prices.empty:
            _append_csv(prices, price_path)
        if snapshot.empty:
            print(f"{code}: {'no 1X2 quotes; archived ' + str(len(prices)) + ' raw price rows' if need_prices and not prices.empty else 'no fixtures quoted'}")
            continue
        if args.force or not has_today:
            _append_csv(snapshot, path)
        print(f"{code}: {len(snapshot)} fixtures, median {snapshot['books'].median():.0f} bookmakers")
    return 1 if len(failed) == len(SPORTS) else 0


if __name__ == "__main__":
    raise SystemExit(main())
