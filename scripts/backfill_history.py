import argparse
from datetime import date, datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import sys

import pandas as pd
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_site_data as site  # noqa: E402

from standing_prediction import site_history  # noqa: E402
from standing_prediction.data import RESULT_DELAY, FootballDataClient, fetch_matches  # noqa: E402

REFRESH = "05:30"
CLUBS = "clubs"


def origin(day):
    return pd.Timestamp(f"{day} {REFRESH}", tz="UTC")


def days_between(first, last):
    d, end, out = date.fromisoformat(first), date.fromisoformat(last), []
    while d <= end:
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def result_days(kickoffs, end):
    kickoffs = pd.to_datetime(pd.Series(kickoffs), utc=True).dropna().sort_values()
    if kickoffs.empty:
        return []
    days = {kickoffs.iloc[0].date().isoformat()}
    for avail in kickoffs + RESULT_DELAY:
        d = avail.normalize() if avail <= avail.normalize() + pd.Timedelta(REFRESH + ":00") else avail.normalize() + pd.Timedelta(days=1)
        days.add(d.date().isoformat())
    return sorted(d for d in days if d <= end)


def mondays(first, last):
    return [d for d in days_between(first, last) if date.fromisoformat(d).weekday() == 0]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Backfill the website's history files by rerunning forecasts at past dates.")
    parser.add_argument("--season", type=int, default=2026)
    parser.add_argument("--end", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--dest", type=Path, default=Path("site/data"))
    parser.add_argument("--work", type=Path, default=Path("out/backfill"))
    parser.add_argument("--only", nargs="+", default=[lg[1] for lg in site.LEAGUES] + ["CL", CLUBS])
    parser.add_argument("--n-sim", type=int, default=10000)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    load_dotenv()
    from champions_league.cli import run_forecast
    from standing_prediction.predict_positions import run_prediction

    if origin(args.end) > pd.Timestamp.now(tz="UTC"):
        parser.error(f"The {REFRESH} UTC refresh of {args.end} has not happened yet.")
    client = FootballDataClient(max_age=12 * 3600)
    leagues = [lg for lg in site.LEAGUES if lg[1] in args.only]
    current = {lg[0]: site.read_json(args.dest / f"{lg[0]}.json") for lg in site.LEAGUES}
    season_label = f"{args.season}/{str(args.season + 1)[-2:]}"
    history_dir = args.work / "history" / str(args.season)

    schedule, first_league_day = {}, None
    for slug, code, *_ in site.LEAGUES:
        matches = fetch_matches(client, competition=code, season=args.season, status=None)
        kickoffs = matches.loc[matches["status"].eq("FINISHED"), "utcDate"]
        first = matches["utcDate"].min().date().isoformat()
        first_league_day = min(first_league_day or first, first)
        if code in args.only:
            schedule[slug] = result_days(pd.concat([kickoffs, pd.Series([matches["utcDate"].min()])]), args.end)
    cl_matches = fetch_matches(client, competition="CL", season=args.season, status=None)
    cl_first = (cl_matches["utcDate"].min() - pd.Timedelta(days=7)).date().isoformat()
    if "CL" in args.only:
        schedule["champions-league"] = days_between(cl_first, args.end)
    if CLUBS in args.only:
        schedule[CLUBS] = mondays(first_league_day, args.end)

    histories = {slug: site.read_json(history_dir / f"{slug}.json") for slug in schedule}
    done = {slug: (h or {}).get("dates", [""])[-1] if slug != CLUBS else ((h or {}).get("weeks") or [{"date": ""}])[-1]["date"]
            for slug, h in histories.items()}
    days = sorted({d for slug, ds in schedule.items() for d in ds if d > done[slug]})
    print(f"Backfilling {len(days)} days: " + ", ".join(f"{s} {sum(d > done[s] for d in schedule[s])}" for s in schedule))

    def save(slug, history):
        histories[slug] = history
        site.write_json(history_dir / f"{slug}.json", history)

    for day in days:
        when = origin(day)
        for slug, code, *rest in leagues:
            if day in schedule[slug] and day > done[slug]:
                res = run_prediction(competition=code, season=args.season, n_sim=args.n_sim, use_odds=False,
                                     match_forecasts=False, as_of=when, client=client, write_files=False)
                save(slug, site_history.add_point(histories[slug], site.export_league({code.lower(): res}, slug, code, *rest), day))
        ucl_day = day in schedule.get("champions-league", []) and day > done["champions-league"]
        club_day = day in schedule.get(CLUBS, []) and day > done[CLUBS]
        if ucl_day or club_day:
            res = run_forecast(season=args.season, as_of=when, n_sim=args.n_sim, sensitivity=False,
                               match_forecasts=False, client=client, write_files=False)
            ucl = site.export_ucl({"cl": res})
            if ucl_day:
                save("champions-league", site_history.add_point(histories["champions-league"], ucl, day))
            if club_day:
                ratings = site.rated_clubs({"cl": res}, [d for d in current.values() if d], ucl)
                history, _ = site_history.freeze_week(histories[CLUBS], ratings, as_of=when, season=season_label, cutoff=ucl["data_cutoff"])
                save(CLUBS, history)
        print(f"{day} done", flush=True)

    for slug, history in histories.items():
        if not history:
            continue
        path = args.dest / "history" / str(args.season) / f"{slug}.json"
        existing = site.read_json(path)
        merged = site_history.merge_weeks(history, existing) if slug == CLUBS else site_history.merge_points(history, existing)
        site.write_json(path, merged)
        print(f"Wrote {path} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
