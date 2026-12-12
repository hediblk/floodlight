import argparse
import base64
import csv
import gzip
import json
import sys
from math import comb
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from render_reel import encode, narration

OUT = ROOT / "out/social/four-goals"
OUT.mkdir(parents=True, exist_ok=True)

clubs = {
    "Espanyol": (80, "Espanyol"), "Sevilla": (559, "Sevilla"),
    "Crystal Palace": (354, "Palace"), "Swansea": (72, "Swansea"),
    "Inter": (108, "Inter"), "Fiorentina": (99, "Fiorentina"),
    "RasenBallsport Leipzig": (721, "Leipzig"), "Bayern Munich": (5, "Bayern"),
    "Leicester": (338, "Leicester"), "Tottenham": (73, "Spurs"),
    "Barcelona": (81, "Barcelona"), "Levante": (88, "Levante"),
    "Montpellier": (518, "Montpellier"), "Lyon": (523, "Lyon"),
    "Rennes": (529, "Rennes"), "Brest": (512, "Brest"),
    "Borussia M.Gladbach": (18, "Gladbach"), "Eintracht Frankfurt": (19, "Frankfurt"),
    "Fulham": (63, "Fulham"), "Manchester City": (65, "Man City"),
    "Monaco": (548, "Monaco"), "Strasbourg": (576, "Strasbourg"),
}


def embed(path, mime):
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def crest(team):
    path = ROOT / "site/assets/crests" / f"{team}.svg"
    if team == 108:
        return embed(path.with_suffix(".png"), "image/png")
    if team in {338, 72, 518}:
        path = OUT / path.name
        if not path.exists():
            with urlopen(f"https://crests.football-data.org/{path.name}", timeout=20) as response:
                path.write_bytes(response.read())
    return embed(path, "image/svg+xml")


def results():
    matches, fours, losses = [], [], []
    sunday = []
    five_fours = 0
    totals, wins = [0] * 6, [0] * 6
    for year in range(2016, 2026):
        for path in sorted((ROOT / "data/xg").glob(f"*/{year}.csv.gz")):
            with gzip.open(path, "rt") as file:
                for row in csv.DictReader(file):
                    h, a = int(row["homeGoals"]), int(row["awayGoals"])
                    matches.append([year - 2016, h + a])
                    five_fours += {h, a} == {4, 5}
                    if row["utcDate"].startswith("2018-05-13"):
                        sunday.append(f"{h}–{a}")
                    for gf, ga, side, other in [(h, a, "home", "away"), (a, h, "away", "home")]:
                        n = min(5, gf)
                        totals[n] += 1
                        wins[n] += gf > ga
                        if gf == 4:
                            fours.append((row["utcDate"], ga))
                            if ga > 4:
                                losses.append([row["utcDate"], clubs[row[side + "Team"]],
                                               clubs[row[other + "Team"]], ga])
    assert len(matches) == 17937 and totals[4:] == [1512, 751] and wins[4:] == [1459, 751]
    assert len(losses) == 11 and [r[0][:10] for r in sorted(losses)[3:6]] == ["2017-05-13", "2018-05-13", "2018-05-13"]
    # Shuffle the nine 5–4s without replacement. Count two or more on a fixed 20-game date.
    n, m, k = len(matches), len(sunday), five_fours
    hits = sum(comb(m, i) * comb(n - m, k - i) for i in range(2, k + 1))
    one_in = round(comb(n, k) / hits, -3)
    assert (m, k, one_in) == (20, 9, 24000)
    return dict(matches=matches, sunday=sunday, oneIn=one_in, rates=[round(100*w/n) for w, n in zip(wins, totals)],
                fours=[ga for _, ga in sorted(fours)], losses=sorted(losses),
                crests={key: crest(key) for key, _ in clubs.values()})


def build():
    html = (HERE / "reel.html").read_text().replace("/*DATA*/null", json.dumps(results(), separators=(",", ":")))
    for font in ["big-shoulders-display", "jetbrains-mono"]:
        html = html.replace(f"{font}.woff2", embed(HERE.parent / "fonts" / f"{font}.woff2", "font/woff2"))
    path = OUT / "index.html"
    path.write_text(html)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--voice", action="store_true", help="Sync to Hartley’s take and export a separate narrated MP4.")
    parser.add_argument("--sunday", action="store_true", help="Include the 13 May odds and Hartley’s extra line.")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(build().as_uri())
        page.evaluate("ready")
        (OUT / "narration.txt").write_text(page.evaluate("cues.map(c => c[1]).join(' ')") + "\n")
        name = "four-goals"
        audio = []
        if args.voice or args.sunday:
            name += "-sunday" if args.sunday else "-voiced"
            track = OUT / "voice/four-goals-narration.mp3"
            pickup = (track.with_name("sunday.mp3"), 34.94, 5.6) if args.sunday else None
            audio = narration(track, pickup)
            page.evaluate("syncVoice", pickup[2] if pickup else 0)
        encode(page, OUT / f"{name}.mp4", audio)
        browser.close()
