import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path

from standing_prediction.utils import normalize_team
from validate_site_data import COMPETITIONS, validate_payload

ROOT = Path(__file__).resolve().parents[1]
UNDERSTAT = {"premier-league": "EPL", "la-liga": "La_liga", "bundesliga": "Bundesliga", "serie-a": "Serie_A", "ligue-1": "Ligue_1"}
WINDOW, FORM, MIN_GAMES, LATE, SCORERS = 38, 6, 5, 85, 10
STRONG, VERY, BOX_EDGE = 0.8, 1.5, 0.843
SET_PIECES = {"FromCorner", "SetPiece", "DirectFreekick"}
METRICS = {
    "chances": 1, "chances_against": -1, "finishing": 1, "saving": -1,
    "set_pieces": 1, "set_pieces_against": -1, "headers": 1, "headers_against": -1,
    "long_shots": 1, "crosses": 1, "crosses_against": -1, "through_balls": 1,
    "through_balls_against": -1, "dribbles": 1, "dribbles_against": -1,
    "cards": -1, "offsides": -1, "possession": 0, "fouls": 0, "offside_trap": 0,
    "long_shot_share": 0, "cross_share": 0,
}


def pts(diff):
    return 3 if diff > 0 else 1 if diff == 0 else 0


def score_pts(h, a):
    return (3, 0) if h > a else (1, 1) if h == a else (0, 3)


def event_goals(events, before=None):
    score = {"h": 0, "a": 0}
    for e in events:
        if before is not None and e["minute"] >= before:
            continue
        if e["type"] in ("goal", "penalty_goal"):
            score[e["side"]] += 1
        elif e["type"] == "own_goal":
            score["a" if e["side"] == "h" else "h"] += 1
    return [score["h"], score["a"]]


def game_values(shots, side, box):
    other = "a" if side == "h" else "h"
    xg = lambda team, keep: sum(s[4] for s in shots if s[0] == team and s[5] != "OwnGoal" and keep(s))
    cnt = lambda team, keep: sum(1 for s in shots if s[0] == team and s[5] != "OwnGoal" and keep(s))
    open_play = lambda s: s[6] == "OpenPlay"
    after = lambda act: lambda s: open_play(s) and s[8] == act
    np_goals = lambda team: cnt(team, lambda s: s[5] == "Goal" and s[6] != "Penalty")
    vals = {
        "chances": xg(side, lambda s: s[6] != "Penalty"), "chances_against": xg(other, lambda s: s[6] != "Penalty"),
        "set_pieces": xg(side, lambda s: s[6] in SET_PIECES), "set_pieces_against": xg(other, lambda s: s[6] in SET_PIECES),
        "headers": xg(side, lambda s: s[7] == "Head"), "headers_against": xg(other, lambda s: s[7] == "Head"),
        "long_shots": xg(side, lambda s: s[2] < BOX_EDGE and s[6] != "Penalty"),
    }
    vals["finishing"] = np_goals(side) - vals["chances"]
    vals["saving"] = np_goals(other) - vals["chances_against"]
    vals = {k: (v, 1) for k, v in vals.items()}
    vals["long_shot_share"] = (cnt(side, lambda s: s[2] < BOX_EDGE and s[6] != "Penalty"), cnt(side, lambda s: s[6] != "Penalty"))
    actions = all(s[8] is not None for s in shots)
    for k, act in (("crosses", "Cross"), ("through_balls", "Throughball"), ("dribbles", "TakeOn")):
        vals[k] = (xg(side, after(act)), 1) if actions else None
        vals[f"{k}_against"] = (xg(other, after(act)), 1) if actions else None
    vals["cross_share"] = (cnt(side, after("Cross")), cnt(side, open_play)) if actions else None
    i, j = (0, 1) if side == "h" else (1, 0)
    for k, (stat, idx) in (("possession", ("possession", i)), ("fouls", ("fouls", i)),
                           ("offsides", ("offsides", i)), ("offside_trap", ("offsides", j))):
        vals[k] = (box[stat][idx], 1) if box and stat in box else None
    vals["cards"] = (box["yellow"][i] + box["red"][i], 1) if box and "yellow" in box and "red" in box else None
    return vals


def game_state(shots, side):
    goals = sorted((s[1], 1 if (s[0] == side) == (s[5] == "Goal") else -1) for s in shots if s[5] in ("Goal", "OwnGoal"))
    end = max([90] + [s[1] + 1 for s in shots])
    minutes, diff, last = [0, 0, 0], 0, 0
    led = trailed = False
    for minute, sign in goals:
        minutes[0 if diff > 0 else 1 if diff == 0 else 2] += minute - last
        diff, last = diff + sign, minute
        led, trailed = led or diff > 0, trailed or diff < 0
    minutes[0 if diff > 0 else 1 if diff == 0 else 2] += end - last
    return {"minutes": minutes, "end": end, "diff": diff, "at75": sum(s for m, s in goals if m < 75),
            "led": led, "trailed": trailed, "first": goals[0][1] if goals else 0}


def make_record(club, day, season, shots, side, box):
    state = game_state(shots, side)
    vals = game_values(shots, side, box)
    return {"club": club, "date": day, "season": season, "values": vals, "state": state,
            "xgd": vals["chances"][0] - vals["chances_against"][0], "points": pts(state["diff"])}


def archived_games(path, season, names):
    if not path.exists():
        return []
    matches = {}
    with gzip.open(path, "rt", newline="") as handle:
        for row in csv.DictReader(handle):
            m = matches.setdefault(row["match_id"], {"row": row, "shots": []})
            m["shots"].append((row["side"], int(row["minute"]), float(row["x"]), float(row["y"]), float(row["xg"]),
                               row["result"], row["situation"], row["body"], row["last_action"]))
    return [make_record(club, m["row"]["date"][:10], season, m["shots"], side, None)
            for m in matches.values() for side, team in (("h", m["row"]["home"]), ("a", m["row"]["away"]))
            if (club := names.get(normalize_team(team))) is not None]


def estimate(windows, league_of, key):
    sums = {}
    for club, games in windows.items():
        cov = [g["values"][key] for g in games if g["values"][key] is not None and g["values"][key][1] > 0]
        num, den = sum(v[0] for v in cov), sum(v[1] for v in cov)
        if den > 0:
            sums[club] = (num, den, cov)
    league_mean = {lg: sum(sums[c][0] for c in sums if league_of[c] == lg) / sum(sums[c][1] for c in sums if league_of[c] == lg)
                   for lg in set(league_of.values())}
    residual = sum((v[0] - num / den * v[1]) ** 2 for num, den, cov in sums.values() for v in cov)
    dof = sum(den * (len(cov) - 1) / len(cov) for num, den, cov in sums.values())
    within = residual / dof
    spread = sum((num / den - league_mean[league_of[c]]) ** 2 for c, (num, den, _) in sums.items()) / len(sums)
    between = max(spread - within * sum(1 / den for _, den, _ in sums.values()) / len(sums), within * 1e-6)
    k, tau = within / between, between ** 0.5
    out = {}
    for club, (num, den, cov) in sums.items():
        mean = league_mean[league_of[club]]
        shrunk = (num + k * mean) / (den + k)
        out[club] = (num / den, shrunk, (shrunk - mean) / tau, len(cov))
    return out, league_mean


def build_all(data_dir, archive_dir):
    clubs_data = json.loads((data_dir / "clubs.json").read_text())
    season_str = clubs_data["season"]
    season = season_str[:4]
    rating = {c["id"]: c["rating"] for c in clubs_data["clubs"]}
    league_of, windows, run_ins = {}, {}, {}
    scorers = defaultdict(lambda: {"league": 0, "ucl": 0, "pens": 0})
    late_points, late_games, names_by_id = defaultdict(int), [], {}
    ucl_season = json.loads((data_dir / "champions-league.json").read_text())["season"]

    for slug in COMPETITIONS:
        table = json.loads((data_dir / f"{slug}.json").read_text())
        year = table["season"].split("/")[0]
        fixtures = json.loads((data_dir / "matches" / f"{slug}.json").read_text())["matches"]
        by_id = {m["id"]: m for m in fixtures}
        for m in fixtures:
            names_by_id[m["home_id"]], names_by_id[m["away_id"]] = m["home"], m["away"]
        is_league = slug in UNDERSTAT
        members = [c for c in clubs_data["clubs"] if c["league"] == slug] if is_league else []
        ids = {c["id"] for c in members}
        games = []
        for path in sorted((data_dir / "match" / year / slug).glob("*.json")):
            detail = json.loads(path.read_text())
            m = by_id.get(detail["id"])
            if not m or "score" not in m:
                continue
            events = detail.get("events")
            if events and event_goals(events) == m["score"]:
                sids = {"h": m["home_id"], "a": m["away_id"]}
                for e in events:
                    if e["type"] in ("goal", "penalty_goal") and e["players"]:
                        row = scorers[(e["players"][0], sids[e["side"]])]
                        row["ucl" if slug == "champions-league" else "league"] += 1
                        row["pens"] += e["type"] == "penalty_goal"
                before = event_goals(events, LATE)
                if score_pts(*before) != score_pts(*m["score"]):
                    for side, chg in zip("ha", (a - b for a, b in zip(score_pts(*m["score"]), score_pts(*before)))):
                        late_points[sids[side]] += chg
                    last = [e for e in events if e["minute"] >= LATE and e["type"] in ("goal", "penalty_goal", "own_goal")][-1]
                    late_games.append({"competition": slug, "id": m["id"], "kickoff": m["kickoff"], "clock": last["clock"],
                                       "player": last["players"][0] if last["players"] else None,
                                       "own_goal": last["type"] == "own_goal", "at_85": before, "score": m["score"]})
            if is_league and year == season and "shots" in detail and m["status"] == "FINISHED":
                shots = [(s[1], s[0], s[2], s[3], s[4], s[5], s[6], s[7], s[10] if len(s) > 10 else None) for s in detail["shots"]]
                for side, cid in (("h", m["home_id"]), ("a", m["away_id"])):
                    if cid in ids:
                        games.append(make_record(cid, m["kickoff"][:10], int(season), shots, side, detail.get("box")))
        if is_league:
            names = {normalize_team(n): c["id"] for c in members for n in (c["name"], c["full"])}
            games += archived_games(archive_dir / UNDERSTAT[slug] / f"{int(season) - 1}.csv.gz", int(season) - 1, names)
            for cid in ids:
                mine = sorted((g for g in games if g["club"] == cid), key=lambda g: g["date"], reverse=True)[:WINDOW]
                if mine:
                    league_of[cid], windows[cid] = slug, mine
                played, left = [], []
                for m in fixtures:
                    if cid in (m["home_id"], m["away_id"]):
                        opp = m["away_id"] if m["home_id"] == cid else m["home_id"]
                        (played if m["status"] == "FINISHED" else left).append(rating[opp])
                mean = lambda vals: sum(vals) / len(vals) if vals else None
                run_ins[cid] = {"played": mean(played), "left": mean(left), "games": len(left)}
            hardest = sorted((c for c in ids if run_ins[c]["left"] is not None), key=lambda c: -run_ins[c]["left"])
            for cid in ids:
                run_ins[cid]["rank"] = hardest.index(cid) + 1 if cid in hardest else None

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    estimates, league_means = {}, {}
    for key in METRICS:
        estimates[key], league_means[key] = estimate(windows, league_of, key)
    profiles_clubs = {}
    for cid, games in windows.items():
        metrics = {}
        for key, direction in METRICS.items():
            if cid not in estimates[key]:
                continue
            raw, shrunk, z, n = estimates[key][cid]
            rivals = [estimates[key][c][1] for c in estimates[key] if league_of[c] == league_of[cid]]
            sign = direction or 1
            rank = 1 + sum(sign * other > sign * shrunk for other in rivals)
            score = direction * z if direction else z
            level = 0 if n < MIN_GAMES else (2 if score >= VERY else 1 if score >= STRONG else
                                             -2 if score <= -VERY else -1 if score <= -STRONG else 0)
            metrics[key] = [round(raw, 4), rank, max(-1, min(1, level)) if not direction else level, n]
        states = [g["state"] for g in games]
        late = [pts(s["diff"]) - pts(s["at75"]) for s in states]
        mins = [sum(s["minutes"][i] for s in states) for i in range(3)]
        recent = games[:FORM]
        avg = lambda rows, k: round(sum(g[k] for g in rows) / len(rows), 3)
        profiles_clubs[str(cid)] = {
            "league": league_of[cid], "games": len(games), "seasons": sorted({g["season"] for g in games}),
            "from": games[-1]["date"], "to": games[0]["date"], "metrics": metrics,
            "form": {"games": [len(recent), len(games)], "xgd": [avg(recent, "xgd"), avg(games, "xgd")],
                     "ppg": [avg(recent, "points"), avg(games, "points")]},
            "state": {
                "minutes": [round(m / sum(mins), 4) for m in mins],
                "late": [sum(x for x in late if x > 0), -sum(x for x in late if x < 0)],
                "led": [sum(s["led"] for s in states), sum(s["led"] and s["diff"] > 0 for s in states)],
                "trailed": [sum(s["trailed"] for s in states), sum(s["trailed"] and s["diff"] >= 0 for s in states)],
                "first": [sum(s["first"] > 0 for s in states), sum(s["first"] > 0 and s["diff"] > 0 for s in states)],
            },
            "run_in": {k: round(v, 2) if isinstance(v, float) else v for k, v in run_ins[cid].items()},
        }
    profiles = {
        "generated_at": now, "season": season_str, "window": WINDOW, "form": FORM,
        "leagues": {slug: {k: round(league_means[k][slug], 4) for k in METRICS if slug in league_means[k]} for slug in UNDERSTAT},
        "clubs": profiles_clubs,
    }
    top = sorted(scorers.items(), key=lambda kv: (-(kv[1]["league"] + kv[1]["ucl"]), kv[1]["pens"], kv[0][0]))[:SCORERS]
    highlights = {
        "generated_at": now, "season": ucl_season, "late_from": LATE,
        "scorers": [{"player": p, "club_id": c, "club": names_by_id.get(c, ""), **row} for (p, c), row in top],
        "late_points": sorted(({"club_id": c, "club": names_by_id.get(c, ""), "points": chg}
                               for c, chg in late_points.items() if chg), key=lambda r: (-r["points"], r["club"])),
        "late_games": sorted(late_games, key=lambda r: r["kickoff"]),
    }
    return profiles, highlights


def _write(path, payload, family):
    validate_payload(payload, family)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    tmp.replace(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build club profiles and season highlights in one pass over match files.")
    parser.add_argument("--data", type=Path, default=ROOT / "site/data")
    parser.add_argument("--archive", type=Path, default=ROOT / "data/shots")
    args = parser.parse_args(argv)
    profiles, highlights = build_all(args.data, args.archive)
    _write(args.data / "profiles.json", profiles, "profiles")
    _write(args.data / "highlights.json", highlights, "highlights")
    print(f"Insights: {len(profiles['clubs'])} club profiles, {len(highlights['scorers'])} scorers, {len(highlights['late_games'])} late swings")


if __name__ == "__main__":
    main()
