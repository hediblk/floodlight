import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from forecast_calibration.calibrate import feature_code_hash
from forecast_calibration.replay import MARGINS, _load_content, replay_season
from standing_prediction import defaults
from standing_prediction.odds import FOOTBALL_DATA_UK_BASE, _football_data_uk_season_code
from standing_prediction.utils import digest, normalize_team

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = Path(defaults.__file__).with_name("calibrated_weights.json")
sys.path.insert(0, str(ROOT / "scripts"))
from validate_site_data import validate_payload

LEAGUES = {"E0": "premier-league", "SP1": "la-liga", "D1": "bundesliga", "I1": "serie-a", "F1": "ligue-1"}
COMP = {"E0": "PL", "SP1": "PD", "D1": "BL1", "I1": "SA", "F1": "FL1"}
PICKS = ("market_favourite", "model_favourite", "edge_0", "edge_5", "edge_10", "disagreement")
KEYS = ["league", "season", "homeTeam", "awayTeam"]
BOOKS = {"avg": ("Avg", "BbAv"), "max": ("Max", "BbMx"), "bet365": ("B365",),
         "pinnacle": ("PS", "P"), "betfair": ("BF",), "betfair_exchange": ("BFE",),
         "betfred": ("BFD",), "betvictor": ("BV", "VC"), "bwin": ("BW",),
         "paddypower": ("PP",), "skybet": ("SKB", "SK"), "williamhill": ("WH",),
         "ladbrokes": ("LB",), "interwetten": ("IW",), "1xbet": ("1XB",), "betmgm": ("BMGM",)}
SIDES = {"1x2": "HDA", "ou25": (">2.5", "<2.5"), "ah": ("AHH", "AHA")}
GOAL_BOOKS = ("avg", "max", "bet365", "pinnacle", "betfair_exchange")  # The only ones with goals and handicap prices.


def _bootstrap_indices(seed, start, count, clusters):
    counter = np.arange(start * clusters + 1, (start + count) * clusters + 1, dtype=np.uint64)
    state = (seed + counter * 0x6D2B79F5).astype(np.uint32)
    bits = (state ^ (state >> 15)) * (state | 1)
    bits ^= bits + ((bits ^ (bits >> 7)) * (bits | 61))
    bits ^= bits >> 14
    return ((bits.astype(np.uint64) * clusters) >> 32).astype(np.intp).reshape(count, clusters)


def offer(row, market, timing):
    # Market-average prices, model chances, share of the stake at risk, handicap line.
    if market == "1x2":
        return row["prices"].get("avg", {}).get(timing), np.array(row["p"]) / sum(row["p"]), 1, None
    prices = row.get(f"{market}_avg_{timing}")
    if market == "ou25":
        return prices, np.array([row["o25"], 1 - row["o25"]]), 1, None
    line, home, risk = row[f"ah_line_{timing}"] or [np.nan] * 3
    return prices, np.array([home, 1 - home]), risk, line


def bet_frame(rows, season, market):
    leagues, recs = {c: lg for lg, c in COMP.items()}, []
    for row in rows:
        if row["forecast"] != "replayed":
            continue
        blank = [np.nan] * len(SIDES[market])
        prices, probs, risk, line = offer(row, market, "pre")
        closing, _, _, closing_line = offer(row, market, "close")
        prices, (home, away) = prices or blank, row["score"]
        if market == "1x2":
            share = [1 if side == np.sign(away - home) + 1 else -1 for side in range(3)]
        else:
            over = np.clip(2 * (home - away + line), -1, 1) if market == "ah" else 1 if home + away > 2.5 else -1
            share = [over, -over]
        recs.append({"league": leagues[row["comp"]], "season": season, "homeTeam": row["home_key"], "awayTeam": row["away_key"],
                     "utcDate": row["kickoff"], "day": row["kickoff"][:10], "bet_day": row["at"][:10], "risk": risk,
                     "favourite": (0 if line < 0 else 1) if market == "ah" and line else int(np.argmin(prices)),
                     "p": probs, "price": prices, "share": share, "close": closing if closing and line == closing_line else blank})
    return pd.DataFrame(recs).sort_values(["utcDate", "league", "homeTeam"]).reset_index(drop=True)


def select_bets(frame, pick):
    probs, prices, share, closing = (np.array(frame[name].tolist(), dtype=float) for name in ("p", "price", "share", "close"))
    valid = np.isfinite(prices).all(axis=1) & (prices > 1).all(axis=1)
    model, market = probs.argmax(axis=1), frame.favourite.to_numpy()
    edge = frame[["risk"]].to_numpy(float) * (probs * prices - 1)
    sel = np.where(np.isfinite(edge), edge, -np.inf).argmax(axis=1) if pick.startswith("edge_") else market if pick == "market_favourite" else model
    sel_edge = edge[np.arange(len(frame)), sel]
    if pick.startswith("edge_"):
        valid &= sel_edge >= int(pick.split("_")[1]) / 100
    elif pick == "disagreement":
        valid &= model != market
    rows = np.flatnonzero(valid)
    bets, chosen = frame.iloc[rows][KEYS + ["utcDate", "day", "bet_day"]].copy(), (rows, sel[rows])
    bets["price"], bets["probability"], bets["edge"] = prices[chosen], probs[chosen], sel_edge[rows]
    bets["closing_price"], bets["share"] = closing[chosen], share[chosen]
    bets["return"] = np.where(bets.share > 0, bets.share * (bets.price - 1), bets.share)
    return bets.reset_index(drop=True)


def stake_bets(bets, method="flat", bankroll=100, fraction=0.25, cap=0.03):
    bets = bets.sort_values(["utcDate", "league", "homeTeam"]).reset_index(drop=True).copy()
    stakes = np.ones(len(bets))
    if method == "quarter_kelly":
        fractions = np.clip(fraction * ((bets.probability * bets.price - 1) / (bets.price - 1)).to_numpy(), 0, cap)
        cur_season, balance, settled_at = None, bankroll, None
        returns = bets["return"].to_numpy()
        for (season, day), idx in bets.groupby(["season", "bet_day"], sort=True).indices.items():
            if season != cur_season:
                cur_season, balance, settled_at = season, bankroll, None
            if settled_at is not None and settled_at > pd.Timestamp(day, tz="UTC"):
                raise ValueError("Overlapping betting batches need explicit reserved-cash settlement")
            sizes = fractions[idx]
            stakes[idx] = balance * sizes / max(1, sizes.sum())
            balance += float(stakes[idx] @ returns[idx])
            settled_at = pd.to_datetime(bets.iloc[idx].utcDate, utc=True).max().normalize() + pd.Timedelta(days=1)
    bets["stake"], bets["profit"] = stakes, stakes * bets["return"].to_numpy()
    return bets[bets.stake > 0].reset_index(drop=True)


def summarize(bets, *, bootstrap=2000, seed=7):
    staked, profit = float(bets.stake.sum()), float(bets.profit.sum())
    daily = bets.groupby("day")[["stake", "profit"]].sum().to_numpy()
    interval = [None, None]
    if len(daily) > 1 and staked > 0:
        reps = []
        for start in range(0, bootstrap, 200):
            sampled = daily[_bootstrap_indices(seed, start, min(200, bootstrap - start), len(daily))].sum(axis=1)
            reps.extend((sampled[:, 1] / sampled[:, 0]).tolist())
        interval = np.quantile(reps, [0.025, 0.975]).tolist()
    closing, decided = bets.closing_price.notna(), bets.share.abs()
    drawdown, losing_run = 0.0, 0
    for _, group in bets.groupby("season", sort=True):
        path = np.r_[0, group.groupby("day", sort=True).profit.sum().cumsum().to_numpy()]
        drawdown = max(drawdown, float((np.maximum.accumulate(path) - path).max()))
        run = 0
        for share in group.share:
            run = 0 if share > 0 else run + (share < 0)
            losing_run = max(losing_run, int(run))
    return {"bets": len(bets), "staked": staked, "profit": profit,
            "roi": profit / staked if staked else None, "roi_low": interval[0], "roi_high": interval[1],
            "clusters": len(daily), "strike_rate": float(bets.share.clip(lower=0).sum() / decided.sum()) if decided.any() else None,
            "implied_strike_rate": float((decided / bets.price).sum() / decided.sum()) if decided.any() else None,
            "average_price": float(bets.price.mean()) if len(bets) else None,
            "mean_edge": float(bets.edge.mean()) if len(bets) else None,
            "clv_bets": int(closing.sum()),
            "clv": float((bets.loc[closing, "price"] / bets.loc[closing, "closing_price"] - 1).mean()) if closing.any() else None,
            "max_drawdown_units": drawdown, "longest_losing_run": losing_run}


def quote(row, book, timing, sides="HDA"):
    # One book's prices imply a little over 100%. Outside this range one of them is a typing error.
    low, high = 0.9 if book == "max" else 0.97, 1.25
    for prefix in BOOKS[book]:
        names = [f"{prefix}{'C' if timing == 'close' else ''}{side}" for side in sides]
        values = pd.to_numeric(pd.Series([row.get(name) for name in names]), errors="coerce").to_numpy(float)
        if np.isfinite(values).all() and (values > 1).all() and low <= (1 / values).sum() <= high:
            return values.tolist()
    return None


def handicap(row, margins, timing):
    # [home line, chance the home side covers it, share of the stake not returned], leaving returned stakes out of the chance.
    lines = pd.to_numeric(pd.Series([row.get(name) for name in (["AHCh"] if timing == "close" else ["AHh", "BbAHh"])]), errors="coerce").dropna()
    if lines.empty or lines.iloc[0] % 0.25 or abs(lines.iloc[0]) > MARGINS[-1] - 0.5:
        return None
    share = np.clip(2 * (np.array(MARGINS) + lines.iloc[0]), -1, 1)
    won, lost = margins @ share.clip(0), margins @ (-share).clip(0)
    return [float(lines.iloc[0]), round(won / (won + lost), 6), round(won + lost, 6)]


def valid_pair(values):
    return [float(v) for v in values] if all(pd.notna(v) and np.isfinite(v) and v >= 0 for v in values) else None


def stakes_tag(receipt):
    evidence = receipt.get("stakes")
    if evidence is None:
        return None
    for team in evidence["teams"]:
        for metric, threshold in (("title", 8), ("ucl", 15), ("releg", 15)):
            vals = [v for v in team.get(metric, []) if v is not None]
            if vals and max(vals) - min(vals) >= threshold:
                return True
    return False


def identities(site_data, cache_dir):
    clubs, fixtures, receipts, inputs = {}, {}, {}, {}

    def club(name, number):
        key = normalize_team(name) if name else ""
        if key and isinstance(number, int) and number > 0:
            clubs.setdefault(key, set()).add(number)

    def identity_key(name, number):
        key = normalize_team(name)
        if key:
            return key
        aliases = sorted(k for k, nums in clubs.items() if number in nums)
        return aliases[0] if len(aliases) == 1 else f"provider:{number}"

    for path in sorted((cache_dir / "football-data").glob("*.json")):
        try:
            data = json.loads(json.loads(path.read_text())["content"])
            for m in data.get("matches", []):
                for side in ("homeTeam", "awayTeam"):
                    t = m.get(side) or {}
                    club(t.get("name"), t.get("id"))
            for t in data.get("teams", []):
                club(t.get("name"), t.get("id"))
        except (OSError, ValueError, TypeError, KeyError):
            continue
    for league, slug in LEAGUES.items():
        path = site_data / "matches" / f"{slug}.json"
        if not path.exists():
            continue
        inputs[f"site-data/{path.relative_to(site_data)}"] = digest(path)
        for m in json.loads(path.read_text())["matches"]:
            for side in ("home", "away"):
                club(m[side], m[f"{side}_id"])
            fixtures[(COMP[league], pd.Timestamp(m["kickoff"]).date().isoformat(),
                      identity_key(m["home"], m["home_id"]), identity_key(m["away"], m["away_id"]))] = m
        for p in sorted((site_data / "history").glob(f"*/forecasts/{slug}.json")):
            inputs[f"site-data/{p.relative_to(site_data)}"] = digest(p)
            for fix, receipt in json.loads(p.read_text())["fixtures"].items():
                receipts[(COMP[league], int(fix))] = receipt
    return {n: next(iter(ids)) for n, ids in clubs.items() if len(ids) == 1}, fixtures, receipts, inputs


def enrich(frame, raw, clubs, fixtures, receipts):
    raw = raw.assign(home_key=raw.HomeTeam.map(normalize_team), away_key=raw.AwayTeam.map(normalize_team))
    if raw.duplicated(["home_key", "away_key"]).any():
        raise ValueError("Duplicate source fixture identities")
    sources = raw.set_index(["home_key", "away_key"]).to_dict("index")
    rows, missing, excluded = [], [], 0
    for match in frame.to_dict("records"):
        home, away = match["homeTeam"], match["awayTeam"]
        source = sources.get((home, away))
        if source is None:
            missing.append([home, away])
            continue
        kickoff = pd.to_datetime(match["utcDate"], utc=True)
        fixture = fixtures.get((COMP[match["league"]], kickoff.date().isoformat(), home, away))
        score = [int(match["homeGoals"]), int(match["awayGoals"])]
        if fixture and fixture.get("score") != score:
            fixture = None
        prices = {book: {t: quote(source, book, t) for t in ("pre", "close")}
                  for book, pfx in BOOKS.items() if any(f"{p}H" in raw or f"{p}CH" in raw for p in pfx)}
        margins = np.array([match[f"margin_{m}"] for m in MARGINS])
        lines = {t: handicap(source, margins, t) for t in ("pre", "close")}
        row = {"id": fixture["id"] if fixture else None, "comp": COMP[match["league"]],
               "kickoff": kickoff.isoformat(), "home": source["HomeTeam"], "away": source["AwayTeam"],
               "home_key": home, "away_key": away, "home_id": clubs.get(home), "away_id": clubs.get(away),
               "matchday": fixture.get("md") if fixture else None, "forecast": "replayed",
               "at": pd.to_datetime(match["forecast_at"], utc=True).isoformat(), "score": score,
               "xg": valid_pair([match["home_xg"], match["away_xg"]]),
               "p": [float(match[f"p_{s}"]) for s in "hda"],
               "elo": [float(match[f"elo_{s}"]) for s in "hda"],
               "exp": valid_pair([match["exp_home"], match["exp_away"]]),
               "stakes": None, "rating_gap": None, "prices": prices, "o25": round(match["o25"], 6),
               **{f"ou25_{book}_{t}": quote(source, book, t, SIDES["ou25"]) for book in GOAL_BOOKS for t in lines},
               **{f"ah_{book}_{t}": lines[t] and quote(source, book, t, SIDES["ah"]) for book in GOAL_BOOKS for t in lines},
               **{f"ah_line_{t}": line for t, line in lines.items()}}
        rows.append(row)
        receipt = receipts.get((row["comp"], row["id"]))
        if receipt:
            if pd.Timestamp(receipt["kickoff"]) != kickoff or pd.Timestamp(receipt["generated_at"]) >= kickoff:
                excluded += 1
                continue
            # Receipts hold no winning margins, so published rows have no handicap chances to bet on.
            rows.append({**{k: None if k.startswith("ah_") or k.endswith("_pre") else v for k, v in row.items()},
                         "forecast": "published", "at": receipt["generated_at"], "o25": receipt["o25"],
                         "p": receipt["p"], "elo": receipt.get("elo"), "exp": receipt.get("exp"),
                         "stakes": stakes_tag(receipt),
                         "prices": {b: {"pre": None, "close": v["close"]} for b, v in prices.items()}})
    if missing:
        raise ValueError(f"Unmatched source fixtures: {missing[:5]} ({len(missing)} total)")
    return rows, excluded


def add_published(rows, season, fixtures, receipts):
    seen = {(r["comp"], r["id"]) for r in rows if r["id"] is not None}
    excluded = 0
    for (comp, _, home, away), f in fixtures.items():
        kickoff = pd.Timestamp(f["kickoff"])
        receipt = receipts.get((comp, f["id"]))
        if kickoff.year - (kickoff.month < 7) != season or f.get("status") != "FINISHED" or not receipt or (comp, f["id"]) in seen:
            continue
        if pd.Timestamp(receipt["kickoff"]) != kickoff or pd.Timestamp(receipt["generated_at"]) >= kickoff:
            excluded += 1
            continue
        rows.append({"id": f["id"], "comp": comp, "kickoff": kickoff.isoformat(), "home": f["home"], "away": f["away"],
                     "home_key": home, "away_key": away, "home_id": f["home_id"], "away_id": f["away_id"],
                     "matchday": f.get("md"), "forecast": "published", "at": receipt["generated_at"], "score": f["score"],
                     "xg": f.get("xg"), "p": receipt["p"], "elo": receipt.get("elo"), "exp": receipt.get("exp"),
                     "stakes": stakes_tag(receipt), "rating_gap": None, "o25": receipt["o25"],
                     "prices": {book: {"pre": None, "close": None} for book in BOOKS}})
    return excluded


def coverage(rows):
    res = {"rows": len(rows), "replayed": 0, "published": 0, "by_comp": {}, "prices": {}}
    fields = {"missing_ids": lambda r: r["id"] is None or r["home_id"] is None or r["away_id"] is None,
              "missing_xg": lambda r: r["xg"] is None, "missing_exp": lambda r: r["exp"] is None,
              "missing_stakes": lambda r: r["stakes"] is None, "missing_matchday": lambda r: r["matchday"] is None,
              "missing_rating": lambda r: r["rating_gap"] is None}
    for row in rows:
        kind = row["forecast"]
        res[kind] += 1
        comp = res["by_comp"].setdefault(row["comp"], {"replayed": 0, "published": 0, **{f: 0 for f in fields}})
        comp[kind] += 1
        for f, fn in fields.items():
            comp[f] += int(fn(row))
        for book, quotes in row["prices"].items():
            counts = res["prices"].setdefault(book, {"pre": 0, "close": 0})
            for t in ("pre", "close"):
                counts[t] += int(quotes[t] is not None)
    return res


def parity(rows, season, bootstrap):
    results = []
    for market in SIDES:
        frame = bet_frame(rows, season, market)
        for pick in PICKS:
            for method in ("flat", "quarter_kelly"):
                strategy = {"v": 1, "universe": {"comps": [], "seasons": [season], "include": [], "exclude": [],
                                                 "venue": "any", "forecast": "replayed"}, "market": market,
                            "rule": {"pick": "edge" if pick.startswith("edge_") else pick,
                                     "conditions": [{"field": "edge", "op": ">=", "value": int(pick.split("_")[1]) / 100}]
                                     if pick.startswith("edge_") else []},
                            "stake": {"method": "kelly" if method == "quarter_kelly" else "flat", "fraction": 0.25,
                                      "cap": 0.03, "unit": 1, "daily_cap": 1, "trust": 1, "base": "start_of_day"},
                            "execution": {"book": "avg", "timing": "pre", "commission": 0}, "bankroll": 100}
                results.append({"strategy": strategy, "options": {"bootstrap": bootstrap, "seed": 7},
                                "summary": summarize(stake_bets(select_bets(frame, pick), method), bootstrap=bootstrap)})
    return results


def columns(rows):
    out = {k: [r.get(k) for r in rows] for k in max(rows, key=len)}
    return {k: v for k, v in out.items() if not k.startswith(("ou25_", "ah_")) or any(x is not None for x in v)}


def write_json(path, payload, family):
    if path.exists():
        prev = json.loads(path.read_text())
        if {k: v for k, v in prev.items() if k != "generated_at"} == {k: v for k, v in payload.items() if k != "generated_at"}:
            return False
    validate_payload(payload, family)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
    tmp.replace(path)
    return True


def write_index(dest):
    write_json(dest / "index.json", {"version": 1, "seasons": sorted(int(p.stem) for p in dest.glob("*.json") if p.stem.isdigit())}, "backtest_index")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build domestic backtest season files and their availability manifest")
    parser.add_argument("--dataset", type=Path, default=ROOT / "out/global-calibration/features/dataset.csv")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache")
    parser.add_argument("--work-dir", type=Path, default=ROOT / "out/backtest-build")
    parser.add_argument("--site-data", type=Path, default=ROOT / "site/data")
    parser.add_argument("--dest", type=Path)
    parser.add_argument("--seasons", type=int, nargs="+")
    parser.add_argument("--current-only", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--bootstrap", type=int, default=2000)
    args = parser.parse_args(argv)
    if args.workers < 1 or args.bootstrap < 1:
        parser.error("workers and bootstrap must be positive")
    artifact = json.loads(ARTIFACT.read_text())
    current = datetime.now(timezone.utc).year - (datetime.now(timezone.utc).month < 7)
    seasons = sorted(set(args.seasons or ([current] if args.current_only else [*artifact["dataset"]["seasons"], current])))
    dest = (args.dest or ROOT / "out/backtest").resolve()
    pending = []
    for season in seasons:
        path = dest / f"{season}.json"
        if season < current and path.exists() and not args.rebuild:
            prev = json.loads(path.read_text())
            if prev.get("provenance", {}).get("calibration_sha256") == digest(ARTIFACT):
                validate_payload(prev, "backtest")
                print(f"Retained frozen {path}", flush=True)
                continue
        pending.append(season)
    if not pending:
        write_index(dest)
        return
    features = None
    if any(s in artifact["dataset"]["seasons"] for s in pending):
        if digest(args.dataset) != artifact["dataset"]["sha256"]:
            raise ValueError("Dataset differs from the saved calibration artifact")
        features = pd.read_csv(args.dataset)
    if not set(pending) <= set(artifact["dataset"]["seasons"] + [current]):
        parser.error("Only calibration seasons and the current independent season are supported")
    clubs, fixtures, receipts, id_hashes = identities(args.site_data, args.cache_dir)
    parts = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs = {pool.submit(replay_season, lg, s, args.cache_dir, args.work_dir,
                            features[(features.league == lg) & (features.season == s)]
                            if features is not None and s in artifact["dataset"]["seasons"] else None,
                            args.offline): (lg, s) for s in pending for lg in LEAGUES}
        for fut in as_completed(jobs):
            lg, s = jobs[fut]
            parts[(lg, s)] = fut.result()
            print(f"Replayed {lg}/{s}: {len(parts[(lg, s)])} matches", flush=True)
    for season in pending:
        rows, inputs, excluded = [], {}, 0
        for lg in LEAGUES:
            url = f"{FOOTBALL_DATA_UK_BASE}/{_football_data_uk_season_code(season)}/{lg}.csv"
            content = _load_content(args.cache_dir, url, args.offline)
            inputs[url] = hashlib.sha256(content.encode()).hexdigest()
            enriched, miss = enrich(parts[(lg, season)], pd.read_csv(io.StringIO(content)), clubs, fixtures, receipts)
            rows.extend(enriched)
            excluded += miss
            stamp = args.work_dir / "parts" / f"{lg}_{season}.json"
            inputs[str(stamp)] = digest(stamp)
            meta = json.loads(stamp.read_text())
            inputs.update(meta.get("signature", meta)["inputs"])
        excluded += add_published(rows, season, fixtures, receipts)
        rows.sort(key=lambda r: (r["kickoff"], r["comp"], r["home_key"], r["forecast"]))
        if not rows:
            raise ValueError(f"No covered matches for {season}")
        payload = {"version": 1, "season": season, "generated_at": datetime.now(timezone.utc).isoformat(),
                   "calibration_version": artifact["version"],
                   "columns": columns(rows), "coverage": coverage(rows),
                   "provenance": {"input_sha256": {**inputs, **id_hashes}, "calibration_sha256": digest(ARTIFACT),
                                  "model_code_sha256": feature_code_hash(), "exporter_sha256": digest(Path(__file__)),
                                  "dataset_sha256": artifact["dataset"]["sha256"] if season in artifact["dataset"]["seasons"] else None,
                                  "receipt_exclusions": excluded,
                                  "display_identity_sha256": hashlib.sha256(json.dumps(clubs, sort_keys=True).encode()).hexdigest(),
                                  "forecast_label": "replayed, in-sample for calibration" if season in artifact["dataset"]["seasons"]
                                  else "current season, unseen by calibration; later strategy choices may use these results",
                                  "timing": "Tuesday/Friday 00:00 UTC origins, later pre-closing/closing collection approximated; old kickoffs anchored at noon UTC",
                                  "availability": {"stakes": "published receipts only", "rating_gap": "unavailable",
                                                   "provider_ids": "retrospective display/link enrichment"},
                                  "results_cutoff_by_comp": {COMP[lg]: pd.to_datetime(parts[(lg, season)].utcDate, utc=True).max().isoformat()
                                                             for lg in LEAGUES},
                                  "offline": args.offline, "publication": "authorized"},
                   "parity": parity(rows, season, args.bootstrap)}
        changed = write_json(dest / f"{season}.json", payload, "backtest")
        print(f"{'Wrote' if changed else 'Retained unchanged'} {dest / f'{season}.json'} ({len(rows)} forecast rows)", flush=True)
    write_index(dest)


if __name__ == "__main__":
    main()
