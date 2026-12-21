import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from build_europe import europa_games, europa_seasons
from champions_league.data import load_inputs
from champions_league.europa import fit_europa
from standing_prediction.defaults import DEFAULT_WEIGHTS
from standing_prediction.dixon_coles import blend_probabilities


def replay(history, fixtures, cutoff):
    season = fixtures.season.max()
    finished = fixtures.loc[fixtures.season.eq(season) & fixtures.status.eq("FINISHED") & fixtures.available_at.lt(cutoff)]
    for (stage, md), games in finished.groupby(["stage", "matchday"], sort=False):
        if stage == "league" and md == 1:
            continue  # Every entrant needs a result before we can rate the whole field.
        origin = games.utcDate.min().normalize()
        model, counts = fit_europa(history, fixtures, as_of=origin)
        past = fixtures.loc[fixtures.status.eq("FINISHED") & fixtures.available_at.lt(origin)]
        frequency = np.bincount(np.sign(past.awayGoals - past.homeGoals).astype(int) + 1, minlength=3) / len(past)
        for game in games.itertuples():
            y = int(np.sign(game.awayGoals - game.homeGoals) + 1)
            home, away = game.homeTeam, game.awayTeam
            elo = model.elo_probs(home, away, neutral=game.neutral)
            p = blend_probabilities(model.match_outcome_probs(home, away, neutral=game.neutral), p_elo=elo, weights=DEFAULT_WEIGHTS)
            row = {"season": season, "stage": stage, "md": md, "as_of": origin, "id": game.id, "home": home, "away": away,
                   "missing_domestic": not (counts[home] and counts[away]), "confidence": max(p), "hit": int(np.argmax(p) == y)}
            for label, probs in (("model", p), ("elo", elo), ("frequency", frequency)):
                row[label + "_loss"] = -np.log(max(probs[y], 1e-12))
                row[label + "_brier"] = np.square(np.eye(3)[y] - probs).sum()
            yield row


def main():
    parser = argparse.ArgumentParser(description="Replay Europa League 90-minute forecasts before each matchday or knockout leg.")
    parser.add_argument("--seasons", type=int, nargs="+", required=True, help="Season start years from 2025 onwards")
    parser.add_argument("--as-of", help="Only score results available before this UTC timestamp")
    parser.add_argument("--out", type=Path, default=Path("out/europa-replay.csv"))
    args = parser.parse_args()
    if min(args.seasons) < 2025:
        parser.error("The replay needs a prior season in the 36-team format.")
    cutoff = pd.to_datetime(args.as_of, utc=True) if args.as_of else pd.Timestamp.now(tz="UTC")
    rows = []
    for year in args.seasons:
        history = load_inputs(season=year, as_of=cutoff).history
        fixtures = europa_seasons(year, europa_games(year))
        rows.extend(replay(history, fixtures, cutoff))
    if not rows:
        parser.error("No eligible games before the cutoff.")
    results = pd.DataFrame(rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(args.out, index=False)
    metrics = ["confidence", "hit", "model_loss", "model_brier", "elo_loss", "elo_brier", "frequency_loss", "frequency_brier"]
    for key in ("season", "missing_domestic"):
        groups = results.groupby(key)
        print(groups[metrics].mean().assign(games=groups.size()).round(4).to_string())
    print(f"All {len(results)} matches\n{results[metrics].mean().round(4).to_string()}")


if __name__ == "__main__":
    main()
