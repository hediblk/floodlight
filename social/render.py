import argparse
import base64
import functools
import io
import json
import re
import subprocess
import tarfile
from datetime import date, datetime
from html import escape
from pathlib import Path
from urllib.request import Request, urlopen

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SITE = ROOT / "site"
WIDTH, HEIGHT = 1080, 1350
RACES = {"title": "Title", "ucl": "Top four", "releg": "Relegation", "top8": "Top eight", "top24": "Top 24"}
STATUS = {"SCHEDULED", "TIMED"}
ATTACK_MIN, DEFENCE_MIN = 80, 70
TITLES = {"rankings": "Europe's power rankings", "weekend": "Weekend preview", "ucl": "Champions League preview"}


@functools.cache
def archive(day):
    # Data after 10 December 2026 lives in R2 (ADR 0007); dailies are kept for 90 days, Mondays indefinitely.
    for folder in ("daily", "weekly"):
        try:
            url = f"https://state.floodlightstats.com/{folder}/{day}.tar.gz"
            # Cloudflare refuses Python's default User-Agent.
            with urlopen(Request(url, headers={"User-Agent": "floodlight-social"})) as response:
                return tarfile.open(fileobj=io.BytesIO(response.read()))
        except OSError:
            continue
    raise ValueError(f"No stored archive for {day}.")


def data(path, revision=None):
    if revision and re.fullmatch(r"\d{4}-\d{2}-\d{2}", revision):
        return json.loads(archive(revision).extractfile(f"site/data/{path}").read())
    if revision:
        if not re.fullmatch(r"[0-9a-f]{7,40}", revision):
            raise ValueError("Use a Git commit hash or a YYYY-MM-DD date for forecast_revision.")
        return json.loads(subprocess.check_output(
            ["git", "show", f"{revision}:site/data/{path}"], cwd=ROOT
        ))
    return json.loads((SITE / "data" / path).read_text())


def fmt_day(text):
    return date.fromisoformat(text[:10]).strftime("%d %b %Y").lstrip("0")


def crest(club_id, crests):
    if str(club_id) not in crests:
        return ""
    path = SITE / crests[str(club_id)]["path"]
    content_type = "image/svg+xml" if path.suffix == ".svg" else f"image/{path.suffix[1:]}"
    return f"data:{content_type};base64," + base64.b64encode(path.read_bytes()).decode()


def rank_map(clubs):
    scores = sorted({v[0] for v in clubs.values()}, reverse=True)
    ranks = {}
    position = 1
    for score in scores:
        ranks[score] = position
        position += sum(v[0] == score for v in clubs.values())
    return {key: ranks[v[0]] for key, v in clubs.items()}


def rankings(week, crests):
    day = date.fromisoformat(week)
    season = day.year - (day.month < 7)
    history = data(f"history/{season}/clubs.json")
    names = {str(c["id"]): c["name"] for c in data("clubs.json")["clubs"]}
    current = next((w for w in history["weeks"] if w["date"] == week), None)
    previous = next((w for w in reversed(history["weeks"]) if w["date"] < week), None)
    if not current or not previous:
        raise ValueError(f"Need a frozen ranking for {week} and an earlier snapshot.")
    before, after = previous["clubs"], current["clubs"]
    old_rank, new_rank = rank_map(before), rank_map(after)
    order = sorted(after, key=lambda key: (new_rank[key], names.get(key, key)))[:10]
    table = [
        {"name": names.get(key, f"Club {key}"), "crest": crest(key, crests), "rank": new_rank[key],
         "change": old_rank[key] - new_rank[key] if key in old_rank else None,
         "score": after[key][0]}
        for key in order
    ]
    visible = [key for key in order if ATTACK_MIN <= after[key][1] <= 100 and DEFENCE_MIN <= after[key][2] <= 100]
    focus = sorted(
        (key for key in visible if key in before and ATTACK_MIN <= before[key][1] <= 100
         and DEFENCE_MIN <= before[key][2] <= 100),
        key=lambda key: (-sum((a - b) ** 2 for a, b in zip(before[key][1:], after[key][1:])), new_rank[key]),
    )[:3]
    return {
        "kind": "rankings", "date": fmt_day(week), "previous": fmt_day(previous["date"]),
        "table": table, "dots": [after[key][1:] for key in visible], "outside": len(order) - len(visible),
        "attackMin": ATTACK_MIN, "defenceMin": DEFENCE_MIN,
        "movers": [
            {"name": names.get(key, f"Club {key}"), "before": before[key][1:], "after": after[key][1:]}
            for key in focus
        ],
    }


def stake_for(match, requested=None):
    candidates = [
        (team["id"], metric, team["name"], RACES[metric], team[metric])
        for team in match.get("stakes", {}).get("teams", [])
        if team["id"] in (match["home_id"], match["away_id"])
        for metric in RACES if metric in team and all(value is not None for value in team[metric])
    ]
    if requested is not None:
        result = next((item for item in candidates if list(item[:2]) == requested), None)
        if result is None:
            raise ValueError(f"Fixture {match['id']} has no saved stakes for {requested}.")
    else:
        result = max(candidates, key=lambda item: max(item[-1]) - min(item[-1]), default=None)
    return result[2:] if result else None


def fixture_card(game, competition, crests, stakes):
    kickoff = datetime.fromisoformat(game["kickoff"])
    if game["status"] not in STATUS or "p" not in game or datetime.fromisoformat(game["at"]) >= kickoff:
        raise ValueError(f"No pre-kickoff forecast for fixture {game['id']} in this snapshot.")
    return {
        "home": game["home"], "away": game["away"], "homeCrest": crest(game["home_id"], crests),
        "awayCrest": crest(game["away_id"], crests), "competition": competition,
        "kickoff": f"{kickoff:%a} {fmt_day(game['kickoff'])}, {kickoff:%H:%M} UTC",
        "shortKickoff": f"{kickoff:%a} {kickoff.day:02d} · {kickoff:%H:%M} UTC",
        "at": fmt_day(game["at"]), "p": game["p"], "stakes": stake_for(game, stakes),
    }


def weekend(fixtures, revision, crests, stakes):
    if not 1 <= len(fixtures) <= 5 or len(set(fixtures)) != len(fixtures):
        raise ValueError("Choose one to five distinct fixtures.")
    meta = {c["slug"]: c["name"] for c in data("index.json", revision)}
    rounds = {}
    games = []
    for fixture in fixtures:
        slug, fixture_id = fixture.split(":")
        league_label = meta[slug]
        if slug == "champions-league":
            raise ValueError("The weekend template is for domestic league fixtures.")
        if slug not in rounds:
            rounds[slug] = {m["id"]: m for m in data(f"matches/{slug}.json", revision)["matches"]}
        game = rounds[slug][int(fixture_id)]
        games.append(fixture_card(game, league_label, crests, stakes.get(fixture)))
    dates = sorted({game["at"] for game in games}, key=lambda value: datetime.strptime(value, "%d %b %Y"))
    return {"kind": "weekend", "edition": " · ".join(dates), "games": games}


def _ucl_standings(teams, results):
    totals = {t["id"]: [0, 0, 0, 0, 0, 0] for t in teams}
    for game, (home, away) in results:
        for idx, gf, ga in ((0, home, away), (1, away, home)):
            c = totals[game["home_id" if idx == 0 else "away_id"]]
            c[0] += 3 if gf > ga else int(gf == ga)
            c[1] += gf - ga
            c[2] += gf
            c[3] += idx * gf
            c[4] += int(gf > ga)
            c[5] += idx * int(gf > ga)
    ordered = sorted(teams, key=lambda t: (*(-v for v in totals[t["id"]]), t["name"].casefold()))
    rows, prev = [], None
    for place, t in enumerate(ordered, 1):
        line = totals[t["id"]]
        rows.append({"id": t["id"], "name": t["name"], "rank": rows[-1]["rank"] if line == prev else place, "points": line[0], "gd": line[1]})
        prev = line
    return rows


def round_scenario(teams, matches, matchday):
    if matchday not in range(1, 8):
        raise ValueError("Use league-phase matchday 1–7 for the interim table scenario.")
    league = [g for g in matches if g["stage"] in ("LEAGUE_PHASE", "LEAGUE_STAGE")]
    prev, rg = [g for g in league if g["md"] < matchday], [g for g in league if g["md"] == matchday]
    ids, rids = {t["id"] for t in teams}, {g[k] for g in rg for k in ("home_id", "away_id")}
    if len(teams) != 36 or len(rg) != 18 or len(ids) != 36 or rids != ids:
        raise ValueError("The scenario needs all 36 teams and all 18 fixtures.")
    if len(prev) != 18 * (matchday - 1) or any(g["status"] not in ("FINISHED", "AWARDED") or "score" not in g for g in prev):
        raise ValueError("Earlier matchdays must be complete in the saved snapshot.")
    first_ko = min(datetime.fromisoformat(g["kickoff"]) for g in rg)
    if any(g["status"] not in ("SCHEDULED", "TIMED") or not g.get("call") or not g.get("p") or datetime.fromisoformat(g["at"]) >= first_ko for g in rg):
        raise ValueError("Use a snapshot with a pick for every match before the round's first kickoff.")
    played = [(g, g["score"]) for g in prev]
    before = _ucl_standings(teams, played)
    pub = {t["id"]: (t["points"], t["gd"], t["played"]) for t in teams}
    if any(pub[r["id"]] != (r["points"], r["gd"], matchday - 1) for r in before):
        raise ValueError("Earlier results disagree with the published starting table.")
    return rg, before, _ucl_standings(teams, played + [(g, g["call"][:2]) for g in rg])


def champions_league(config, crests):
    revision, matchday = config.get("forecast_revision"), config["matchday"]
    selected = config["fixtures"]
    if not 1 <= len(selected) <= 5 or len(set(selected)) != len(selected):
        raise ValueError("Choose one to five distinct Champions League fixtures.")
    source = data("matches/champions-league.json", revision)
    teams = data("champions-league.json", revision)["teams"]
    round_games, before, after = round_scenario(teams, source["matches"], matchday)
    by_id = {game["id"]: game for game in round_games}
    if set(selected) - by_id.keys():
        raise ValueError("Featured fixtures must be from the selected matchday.")
    stakes = config.get("stakes", {})
    cards = []
    for fixture_id in selected:
        game = by_id[fixture_id]
        card = fixture_card(game, f"Matchday {matchday}", crests, stakes.get(str(fixture_id)))
        card["pick"] = game["call"][:2]
        cards.append(card)
    badges = {row["id"]: crest(row["id"], crests) for row in before}
    return {"kind": "ucl", "edition": fmt_day(source["generated_at"]), "matchday": matchday,
            "games": cards, "before": before, "after": after, "badges": badges}


def write_html(output, edition):
    fonts = {
        name.replace("-", "_"): base64.b64encode((HERE / "fonts" / f"{name}.woff2").read_bytes()).decode()
        for name in ("big-shoulders-display", "jetbrains-mono")
    }
    html = (HERE / "carousel.html").read_text()
    values = dict(
        title=escape(TITLES[edition["kind"]]),
        payload=json.dumps(edition, ensure_ascii=False).replace("<", "\\u003c"), **fonts
    )
    for name, value in values.items():
        html = html.replace(f"${name}", value)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html)


def table_video(page, slide, output):
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
    except ImportError as error:
        raise ValueError("Add imageio-ffmpeg==0.6.0 to the render environment to export MP4.") from error

    frames = []
    for index in range(33):
        page.evaluate("setTableProgress", index / 32)
        frames.append(slide.screenshot())
    frames = [frames[0]] * 45 + frames + [frames[-1]] * 66
    subprocess.run([
        get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe", "-framerate", "24", "-c:v", "png", "-i", "-",
        "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output),
    ], input=b"".join(frames), check=True)


def screenshots(browser, html, count, video=False):
    page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    page.goto(html.resolve().as_uri() + "?export")
    page.evaluate("document.fonts.ready")
    slides = page.locator(".slide")
    if errors or slides.count() != count:
        raise ValueError(f"Expected {count} slides in {html.name}. {errors}")
    for index, slide in enumerate(slides.all(), 1):
        size = slide.bounding_box()
        if (size["width"], size["height"]) != (WIDTH, HEIGHT):
            raise ValueError(f"Wrong slide dimensions in {html.name} slide {index}: {size}.")
        overflow = slide.evaluate("""slide => {
            const body = slide.querySelector('.content');
            return body.scrollHeight > body.clientHeight + 1 || body.scrollWidth > body.clientWidth + 1;
        }""")
        if overflow:
            raise ValueError(f"Content overflows in {html.name} slide {index}.")
        slide.screenshot(path=html.parent / f"{index:02d}.png", animations="disabled")
    for path in html.parent.glob("[0-9][0-9].png"):
        if int(path.stem) > count:
            path.unlink()
    if video:
        table_video(page, slides.last, html.parent / "table-animation.mp4")
    page.close()


def main():
    parser = argparse.ArgumentParser(description="Render Floodlight Instagram carousel mockups.")
    parser.add_argument("--edition", type=Path, default=HERE / "edition.json")
    parser.add_argument("--out", type=Path, default=ROOT / "out/social")
    parser.add_argument("--video", action="store_true", help="Export an MP4 of the Champions League table slide.")
    args = parser.parse_args()
    config = json.loads(args.edition.read_text())
    crests = data("crests.json")
    editions = []
    if week := config.get("ranking_week"):
        editions.append(("power-ranking", rankings(week, crests), 2))
    if fixtures := config.get("fixtures"):
        preview = weekend(fixtures, config.get("forecast_revision"), crests, config.get("stakes", {}))
        editions.append(("weekend-preview", preview, len(fixtures) + 1))
    if ucl := config.get("ucl"):
        scenario = champions_league(ucl, crests)
        editions.append(("champions-league", scenario, len(scenario["games"]) + 2))
    if not editions:
        parser.error("Provide a ranking_week, fixtures, or ucl in the edition file.")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for folder, edition, count in editions:
            html = args.out / folder / "index.html"
            write_html(html, edition)
            screenshots(browser, html, count, video=args.video and edition["kind"] == "ucl")
            print(f"{html} · {count} PNG slides")
        browser.close()


if __name__ == "__main__":
    main()
