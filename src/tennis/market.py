import argparse
import csv
import hashlib
import io
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import fmean
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


MIN_PUBLISHED = 300
TOURS = ("atp", "wta")
SITE = "https://tennis-data.co.uk/"


def download(year, folder):
    # The season links sit under a token path that changes; read it from the data page.
    get = lambda url: urlopen(Request(url, headers={"User-Agent": "FloodlightStats/1.0"}), timeout=60).read()
    page = get(SITE + "data.php").decode("latin-1")
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for tour, suffix in (("atp", ""), ("wta", "w")):
        link = re.search(rf'href="([^"]*/{year}{suffix}/{year}\.xlsx)"', page, re.I)
        if not link:
            raise ValueError(f"No {tour.upper()} {year} season file on tennis-data.co.uk")
        target = folder / f"{tour}-{year}.xlsx"
        target.write_bytes(get(SITE + link[1]))
        files.append((tour, datetime.now(timezone.utc).isoformat(), target))
    return files


def _utc(value):
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError(f"Missing timezone: {value}")
    return instant.astimezone(timezone.utc)


def _day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    return datetime.strptime(text, "%d/%m/%Y").date() if "/" in text else date.fromisoformat(text)


def _normal(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if c.isalnum())


def _short_name(value):
    # tennis-data.co.uk: surname first, followed by one or more initials.
    surname, _, initials = str(value).strip().rpartition(" ")
    return _normal(surname), _normal(initials)[:1]


def _player_key(player, aliases):
    if player["id"] in aliases:
        return _short_name(aliases[player["id"]])
    given, _, surname = player["name"].strip().partition(" ")
    return _normal(surname), _normal(given)[:1]


def _price(row):
    for book, prefix in (("pinnacle", "PS"), ("average", "Avg")):
        try:
            pair = [float(row[prefix + side]) for side in ("W", "L")]
        except (KeyError, TypeError, ValueError):
            continue
        if all(math.isfinite(v) and v > 1 for v in pair):
            return book, pair
    return None


def _by_id(rows):
    records = {row["id"]: row for row in rows}
    if len(records) != len(rows):
        raise ValueError("Duplicate normalized id")
    return records


def join_prices(data, prices, aliases=None):
    # Identify the match by its unordered pair, independent of who won. Never
    # resolve same-name or same-week ambiguity using results or model output.
    events, players = _by_id(data["events"]), _by_id(data["players"])
    matches = _by_id(data["matches"])
    aliases = aliases or {}
    index = defaultdict(list)
    audit = []
    for mid, match in matches.items():
        if match["status"] != "completed":
            continue
        if not match["scheduled_at"]:
            audit.append({"id": mid, "reason": "missing_schedule"})
            continue
        event = events[match["event_id"]]
        participants = [players[p] for p in match["player_ids"]]
        if match["tour"] not in TOURS or any(item["tour"] != match["tour"] for item in [event, *participants]):
            raise ValueError(f"Inconsistent tour for {mid}")
        names = [_player_key(player, aliases.get("players", {})) for player in participants]
        if len(names) != 2 or names[0] == names[1] or not all(a and b for a, b in names):
            audit.append({"id": mid, "reason": "ambiguous_players"})
            continue
        tournament = aliases.get("events", {}).get(event["id"], event["name"])
        day = _utc(match["scheduled_at"]).astimezone(ZoneInfo(event.get("tz") or "UTC")).date()
        key = match["tour"], _normal(tournament), tuple(sorted(names))
        index[key, day].append((mid, names))

    joined = defaultdict(list)
    for tour, observed_at, source, rows in prices:
        if tour not in TOURS:
            raise ValueError(f"Unknown tour: {tour}")
        observed = _utc(observed_at)
        for number, row in enumerate(rows, 2):
            ref = {"source": source, "row": number, "tour": tour}
            if str(row.get("Comment", "")).strip().casefold() != "completed":
                audit.append({**ref, "reason": "not_completed"})
                continue
            try:
                day = _day(row["Date"])
            except ValueError:
                audit.append({**ref, "reason": "invalid_date"})
                continue
            names = [_short_name(row[k]) for k in ("Winner", "Loser")]
            key = tour, _normal(str(row["Tournament"])), tuple(sorted(names))
            hits = [hit for delta in (-1, 0, 1)
                    for hit in index.get((key, day + timedelta(days=delta)), ())]
            if len(hits) != 1:
                audit.append({**ref, "reason": "ambiguous_match" if hits else "no_match",
                              "candidates": [mid for mid, _ in hits]})
                continue
            mid, order = hits[0]
            joined[mid].append(({**ref, "id": mid}, observed, order.index(names[0]), _price(row)))

    odds = {}
    for mid, candidates in joined.items():
        if len(candidates) != 1:
            audit.extend({**ref, "reason": "duplicate_price_rows"} for ref, *_ in candidates)
            continue
        ref, observed, winner, pair = candidates[0]
        match = matches[mid]
        if match["player_ids"][winner] != match["winner_id"]:
            audit.append({**ref, "reason": "result_conflict"})
        elif observed <= _utc(match["scheduled_at"]):
            audit.append({**ref, "reason": "premature_file"})
        elif pair is None:
            audit.append({**ref, "reason": "missing_price"})
        else:
            book, decimals = pair
            price1, price2 = decimals if winner == 0 else reversed(decimals)
            odds[mid] = {"match_id": mid, "book": book, "observed_at": observed.isoformat(),
                         "price1": price1, "price2": price2}
            audit.append({**ref, "reason": "matched"})
    return odds, audit


def market_p1(odds):
    return {mid: (1 / q["price1"]) / (1 / q["price1"] + 1 / q["price2"])
            for mid, q in odds.items()}


def _metrics(pairs):
    if not pairs:
        return None
    # The same binary Brier convention and calibration bins for both models.
    bins = [[] for _ in range(10)]
    for p, y in pairs:
        bins[min(9, int(10 * p))].append((p, y))
    return {
        "n": len(pairs),
        "log_loss": fmean(-math.log(max(1e-15, p if y else 1 - p)) for p, y in pairs),
        "brier": fmean((p - y) ** 2 for p, y in pairs),
        "calibration": [
            {"n": len(bucket), "p": fmean(p for p, _ in bucket), "actual": fmean(y for _, y in bucket)}
            if bucket else None for bucket in bins
        ],
    }


def _sample(matches, receipts, mode, market, audit):
    rows = []
    for mid, receipt in receipts.items():
        match = matches.get(mid)
        if not match or match["status"] != "completed":
            audit.append({"id": mid, "mode": mode, "reason": "not_completed_or_missing"})
            continue
        if receipt.get("mode", "replay") != mode:
            audit.append({"id": mid, "mode": mode, "reason": "wrong_mode"})
            continue
        if mode == "published":
            origin, scheduled, ids = receipt["generated_at"], receipt["scheduled"], receipt["players"]
            if not receipt.get("published_at"):
                audit.append({"id": mid, "mode": mode, "reason": "missing_publication_acknowledgment"})
                continue
        else:
            origin, scheduled, ids = receipt["origin"], receipt["scheduled_at"], receipt["player_ids"]
        if (receipt["event_id"] != match["event_id"] or ids != match["player_ids"]
                or len(ids) != 2 or len(set(ids)) != 2):
            audit.append({"id": mid, "mode": mode, "reason": "identity_mismatch"})
            continue
        if not scheduled or not match["scheduled_at"] or _utc(origin) >= min(
            _utc(scheduled), _utc(match["scheduled_at"])
        ):
            audit.append({"id": mid, "mode": mode, "reason": "not_pre_match"})
            continue
        if mode == "published" and not _utc(origin) <= _utc(receipt["published_at"]) < min(
            _utc(scheduled), _utc(match["scheduled_at"])
        ):
            audit.append({"id": mid, "mode": mode, "reason": "not_published_pre_match"})
            continue
        p = receipt["p"]
        if (len(p) != 2 or not all(type(v) in (int, float) and 0 <= v <= 1 for v in p)
                or abs(sum(p) - 1) > 0.0002 or match["winner_id"] not in ids):
            raise ValueError(f"Invalid forecast or outcome for {mid}")
        # The feed may list winners first. Calibrate a stable player, not a
        # position potentially affected by knowledge of the match result.
        i = int(ids[0] > ids[1])
        q = market.get(mid)
        if i and q is not None:
            q = 1 - q
        rows.append((match["tour"], p[i], int(match["winner_id"] == ids[i]), q))
        if mid not in market:
            audit.append({"id": mid, "mode": mode, "reason": "no_eligible_price"})
    return rows


def scorecard(data, odds, published, replay):
    matches, market = _by_id(data["matches"]), market_p1(odds)
    audit = []
    samples = {mode: _sample(matches, receipts, mode, market, audit)
               for mode, receipts in (("published", published), ("replay", replay))}
    eligible = sum(q is not None for *_, q in samples["published"])
    ready = eligible >= MIN_PUBLISHED

    def summary(rows):
        paired = [(p, y, q) for _, p, y, q in rows if q is not None]
        return {
            "model": _metrics([(p, y) for _, p, y, _ in rows]),
            "n_paired": len(paired),
            "comparison": {
                "model": _metrics([(p, y) for p, y, _ in paired]),
                "market": _metrics([(q, y) for _, y, q in paired]),
            } if ready and paired else None,
        }

    card = {"source": "tennis-data.co.uk", "prices": "closing; Pinnacle, else market average",
            "min_published": MIN_PUBLISHED, "n_published_paired": eligible, "ready": ready}
    for mode, rows in samples.items():
        card[mode] = {"all": summary(rows), **{
            tour: summary([row for row in rows if row[0] == tour]) for tour in TOURS
        }}
    return card, audit


def _season(path, raw):
    if path.suffix.lower() == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise ValueError("Install openpyxl for XLSX or supply a UTF-8 CSV") from exc
        workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        try:
            sheet = workbook.active.values
            header = [str(key).strip() for key in next(sheet)]
            rows = [dict(zip(header, row)) for row in sheet if any(row)]
        finally:
            workbook.close()
    elif path.suffix.lower() == ".csv":
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        header = reader.fieldnames or []
        rows = list(reader)
    else:
        raise ValueError("Expected a .csv or .xlsx season file")
    if (not rows or not {"Date", "Winner", "Loser", "Tournament", "Comment"}.issubset(header)
            or not ({"PSW", "PSL"}.issubset(header) or {"AvgW", "AvgL"}.issubset(header))):
        raise ValueError("Empty season or missing tennis-data.co.uk columns")
    return rows


def _archive(root, tour, observed, price_file):
    # The import time is not a quote timestamp. Keep source bytes out of site/.
    path = Path(price_file)
    raw = path.read_bytes()
    rows = _season(path, raw)
    fingerprint = hashlib.sha256(raw).hexdigest()
    folder = root / tour
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (fingerprint + path.suffix.lower())
    if not target.exists():
        with target.open("xb") as output:
            output.write(raw)
    elif target.read_bytes() != raw:
        raise ValueError("Stored season checksum mismatch")
    metadata = folder / (fingerprint + ".json")
    if not metadata.exists():
        with metadata.open("x", encoding="utf-8") as output:
            json.dump({"observed_at": observed.isoformat()}, output)
    first_seen = _utc(json.loads(metadata.read_text())["observed_at"])
    return tour, first_seen.isoformat(), fingerprint, rows


def _load(path):
    def unique(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError(f"Duplicate JSON key in {path}")
        return result
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline tennis closing-price comparison")
    parser.add_argument("--matches", required=True, type=Path, help="normalized ingestion JSON")
    parser.add_argument("--prices", nargs=3, action="append", default=[],
                        metavar=("TOUR", "OBSERVED_AT", "FILE"),
                        help="one local snapshot per season and tour; ISO download time with zone")
    parser.add_argument("--fetch", type=int, action="append", default=[], metavar="YEAR",
                        help="download both tours' season files from tennis-data.co.uk now")
    parser.add_argument("--published", type=Path, action="append", default=[], help="frozen receipt map")
    parser.add_argument("--replay", type=Path, help="walk-forward JSON with predictions")
    parser.add_argument("--aliases", type=Path, help="event/player name overrides")
    parser.add_argument("--out", type=Path, default=Path("out/tennis-market"), help="private working directory")
    args = parser.parse_args(argv)
    if "site" in args.out.resolve().parts:
        parser.error("Use a private output directory, not site/")
    if not args.prices and not args.fetch:
        parser.error("Supply --prices or --fetch")
    downloads = [f for year in args.fetch for f in download(year, args.out / "downloads")]
    generated = datetime.now(timezone.utc)
    prices = []
    for tour, observed, path in args.prices + downloads:
        if tour not in TOURS or _utc(observed) > generated:
            parser.error("Supply atp or wta and the actual download time, not a future date")
        prices.append(_archive(args.out / "seasons", tour, _utc(observed), path))
    data = _load(args.matches)
    odds, joins = join_prices(data, prices, _load(args.aliases) if args.aliases else None)
    published = {}
    for path in args.published:
        batch = _load(path)
        if published.keys() & batch.keys():
            parser.error("Duplicate published receipt id")
        published.update(batch)
    replay = _by_id(_load(args.replay)["predictions"]) if args.replay else {}
    card, exclusions = scorecard(data, odds, published, replay)
    card["generated_at"] = generated.isoformat()
    audit = {"sources": [{"tour": tour, "observed_at": seen, "sha256": digest, "rows": len(rows)}
                         for tour, seen, digest, rows in prices],
             "joins": joins, "exclusions": exclusions}
    for name, payload in (("audit", audit), ("tennis_odds", list(odds.values())),
                          ("market-p1", market_p1(odds)), ("tennis-scorecard", card)):
        target = args.out / (name + ".json")
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, allow_nan=False, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(target)
    print(dict(Counter(row["reason"] for row in joins)))
    print(f"Published matches with closing prices: {card['n_published_paired']}/{MIN_PUBLISHED}")


if __name__ == "__main__":
    main()
