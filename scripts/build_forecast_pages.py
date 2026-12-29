# Run on the stamped deployment copy. The interactive views take over the same
# headings and tables once their data arrives.
from html import escape, unescape
import json
from pathlib import Path
import re
import sys

from validate_site_data import COMPETITIONS
from validate_tennis_data import event_file

ORIGIN = "https://floodlightstats.com"
# Match the competition tabs in core.js.
NAV = ("la-liga", "premier-league", "bundesliga", "ligue-1", "serie-a", "champions-league")


def metadata(table):
    competition = f"{table['name']} {table['season']}"
    if table["kind"] == "ucl":
        return {
            "title": f"{competition} forecast and bracket | Floodlight",
            "description": (f"See the projected {competition} league phase table and knockout bracket. "
                            "Compare each club's chances of reaching the final and winning the trophy."),
        }
    return {
        "title": f"{competition} projected table | Floodlight",
        "description": (f"See where each club could finish in the {competition} table. "
                        "Compare projected points, title chances and the risk of finishing in the bottom three."),
    }


def favourite(table):
    return max(table["teams"], key=lambda team: team["title"])


def percent(p):
    if p <= 0:
        return "0%"
    if p < 0.5:
        return "&lt;1%"
    return "&gt;99%" if p > 99.5 else f"{int(p + 0.5)}%"


def top_places(table):
    return next(z["to"] for z in table["zones"] if z["key"] == "ucl")


def home(tables):
    rows = []
    for slug, table in tables.items():
        team = favourite(table)
        rows.append(f'<tr><td class="l"><a href="/{slug}/">{escape(table["name"])}</a></td>'
                    f'<td class="l">{escape(team["name"])}</td><td class="lit">{percent(team["title"])}</td>'
                    f'<td>{table["generated_at"][:10]}</td></tr>')
    return f"""<fieldset class="frame"><legend><h1>European football forecasts</h1></legend>
    <p>Floodlight simulates the remaining fixtures to estimate each club's chance of winning the title.</p>
    <div class="scroll"><table class="board"><thead><tr><th class="l">Competition</th><th class="l">Favourite</th><th>Title</th><th>Updated (UTC)</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div></fieldset>"""


def standings(table):
    if table["kind"] == "ucl":
        zones = [("r16", "Top 8"), ("playoff", "Play-offs"), ("out", "Out")]
    else:
        zones = [("ucl", f'Top {top_places(table)}'), ("releg", "Bottom three")]
    headers = "".join(f"<th>{label}</th>" for _, label in zones)
    rows = []
    for team in table["teams"]:
        chances = "".join(f"<td>{percent(team[key])}</td>" for key, _ in zones)
        rows.append(f'<tr><td class="club l">{escape(team["name"])}</td><td>{team["points"]}</td>'
                    f'<td class="b">{team["xpts"]}</td><td class="lit">{percent(team["title"])}</td>{chances}</tr>')
    return f"""<thead><tr><th class="club l">Club</th><th>Pts</th><th>Projected pts</th><th>Title</th>{headers}</tr></thead>
    <tbody>{''.join(rows)}</tbody>"""


def hero_club(team, crests):
    name = team["name"]
    path = crests.get(str(team["id"]), {}).get("path")
    crest = (f'<span class="crest"><img class="club-crest" width="80" height="80" alt="" src="/{escape(path)}"></span>'
             if path else "")
    return (f'<span class="club-name club-name--hero" style="--ch:{max(map(len, name.split()))}">'
            f'{crest}<span class="club-label">{escape(name)}</span></span>')


def races(table):
    # Match renderRaces in tables.js so the standings stay in place on first load.
    if table["kind"] == "ucl":
        lines = [("Final", "final", 0, 100), ("Top 8", "r16", 15, 92), ("Out", "out", 10, 95)]
    else:
        lines = [("Title", "title", 0.5, 100), (f"Top {top_places(table)}", "ucl", 4, 97), ("Relegation", "releg", 4, 100)]
    rows = []
    for label, key, low, high in lines:
        chances = [(t["name"], t["stages"]["final"] if key == "final" else t[key]) for t in table["teams"]]
        picks = sorted((c for c in chances if low <= c[1] <= high), key=lambda c: -c[1])[:6]
        items = "".join(f'<li><span class="nm">{escape(name)}</span><span class="v">{percent(p)}</span></li>'
                        for name, p in picks)
        content = f"<ol>{items}</ol>" if items else '<span class="empty">No close calls right now.</span>'
        tone = " red" if key in ("out", "releg") else ""
        rows.append(f'<div class="race{tone}"><h2>{label}</h2>{content}</div>')
    return "".join(rows)


def fixtures(page, site):
    path = site / "data/matches/champions-league.json"
    if not path.exists():
        return page
    matches = sorted(json.loads(path.read_text())["matches"], key=lambda m: m["kickoff"])
    upcoming = [m for m in matches if not m.get("score")]
    rows = []
    for match in upcoming[:10] or matches[-10:]:
        score = " – ".join(map(str, match["score"])) if match.get("score") else "v"
        rows.append(f'<tr><td class="l">{match["kickoff"][:10]}</td><td>{escape(match["home"])}</td>'
                    f'<td>{score}</td><td class="l">{escape(match["away"])}</td></tr>')
    table = f'<div class="scroll"><table class="board"><tbody>{"".join(rows)}</tbody></table></div>'
    page = page.replace('id="rounds-frame" hidden', 'id="rounds-frame"')
    return page.replace('id="rounds"></div>', f'id="rounds">{table}</div>')


def competition_page(page, table, tables, crests, site):
    links = "".join(f'<a href="/{slug}/" aria-current="{str(slug == table["slug"]).lower()}">{escape(tables[slug]["name"])}</a>'
                    for slug in NAV)
    page = page.replace('id="nav"></div>', f'id="nav">{links}</div>')
    page = page.replace('id="view-tables" hidden', f'id="view-tables" data-slug="{table["slug"]}"').replace('id="subnav" hidden', 'id="subnav"')
    heading = f'{escape(table["name"])} {escape(table["season"])} · Title forecast'
    page = page.replace('id="hero-legend">', f'id="hero-legend"><h1>{heading}</h1>')
    team = favourite(table)
    if table["kind"] == "ucl":
        page = fixtures(page, site)
        page = page.replace('id="table-legend">Projected table', 'id="table-legend">Projected league phase table')
        caption = f'<b>{percent(team["stages"]["final"])}</b> to reach the final'
    else:
        caption = f'Projected <b>{int(team["xpts"] + 0.5)}</b> pts ({team["p10"]}–{team["p90"]})'
    updated = table["generated_at"][:16].replace("T", " ")
    chance = percent(team["title"])
    hero = (f'<div class="who"><h2>{hero_club(team, crests)}</h2>'
            f'<p class="caption">{caption}</p></div>'
            f'<div class="numeral" role="img" aria-label="{chance} to win the title">{chance[:-1]}<sup>%</sup></div>')
    page = page.replace('id="hero-in"></div>', f'id="hero-in">{hero}</div>')
    page = page.replace('aria-label="Races"></section>', f'aria-label="Races">{races(table)}</section>')
    page = page.replace('id="table-note"></p>', f'id="table-note">{table["n_sim"]:,} simulations · Updated {updated} UTC</p>')
    return page.replace('id="table"></table>', f'id="table">{standings(table)}</table>')


def club_page(page, clubs, crests):
    rows = "".join(f'<tr><td class="club l">{escape(c["name"])}</td><td class="lit">{c["rating"]}</td>'
                   f'<td>{c["attack"]}</td><td>{c["defense"]}</td></tr>' for c in clubs["clubs"][:25])
    header = '<thead><tr><th class="club l">Club</th><th>Rating</th><th>Attack</th><th>Defence</th></tr></thead>'
    best = clubs["clubs"][0]
    rating = int(best["rating"] + 0.5)
    hero = (f'<div class="who"><h1><span class="vh">European club ratings led by </span>{hero_club(best, crests)}</h1>'
            f'<p class="caption">Highest rated of <b>{len(clubs["clubs"])}</b> clubs<br>'
            f'Would take <b>{rating}%</b> of the points off an average top-flight side</p></div>'
            f'<div class="numeral" role="img" aria-label="Rating {best["rating"]}">{rating}</div>')
    page = page.replace('id="view-clubs" hidden', 'id="view-clubs"')
    page = page.replace('id="c-hero"></div>', f'id="c-hero">{hero}</div>')
    return page.replace('id="c-rank"></table>', f'id="c-rank">{header}<tbody>{rows}</tbody></table>')


def model_page(page, clubs, tables):
    page = page.replace('id="model-legend">The model', 'id="model-legend"><h1>How the model works</h1>')
    scale = clubs["scale"]
    factors = " · ".join(f'{escape(tables[slug]["name"])} <b>{rating}</b>'
                         for slug, rating in clubs["league_averages"].items() if slug in tables)
    page = page.replace('id="view-model" hidden', 'id="view-model"')
    page = page.replace("clubs with domestic results in the past year", f'{scale["clubs"]} clubs in {scale["leagues"]} European top flights')
    return page.replace('id="c-factors">loading', f'id="c-factors">{factors}')


def tennis_summary(root):
    index = json.loads((root / "index.json").read_text())
    if index["mode"] != "published" or index["source"] != "snapshot" or index.get("sample"):
        return None
    rows, dates = [], []
    for tour in ("atp", "wta"):
        for item in index["tours"][tour]:
            event = json.loads((root / event_file(item)).read_text())
            if event["mode"] != "published" or event["source"] != "snapshot" or event.get("sample"):
                return None
            winner = next((m["winner"] for m in event["matches"] if m["round"] == "F" and m["winner"]), None)
            dates.append(item["generated_at"])
            result = "Draw pending" if item["status"] == "upcoming" else "No title forecast"
            if winner:
                result = "Champion · " + escape(event["players"][winner]["name"])
            elif event["reach"]:
                player, reach = max(event["reach"].items(), key=lambda pair: pair[1][-1])
                result = f'{escape(event["players"][player]["name"])} · {reach[-1]:.1%} to win'
            rows.append(f'<h2>{tour.upper()} · {escape(item["name"])}</h2>'
                        f'<p>{result} · Updated {item["generated_at"][:10]}</p>')
    if not rows:
        return None
    return max(dates), f"""<fieldset class="frame tn-summary"><legend><h1>ATP and WTA tennis forecasts</h1></legend>
    {''.join(rows)}</fieldset>
    <p class="note tn-credit">Draws and results from ESPN. Surfaces and formats from tennis-data.co.uk.
    Ratings use <a href="https://github.com/JeffSackmann">Jeff Sackmann's data</a> and are shared under
    <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</a>.</p>"""


def build(site):
    index = site / "index.html"
    head, body = index.read_text().split("</head>")
    tables = {slug: json.loads((site / "data" / f"{slug}.json").read_text()) for slug in COMPETITIONS}
    clubs = json.loads((site / "data/clubs.json").read_text())
    crest_file = site / "data/crests.json"
    crests = json.loads(crest_file.read_text()) if crest_file.exists() else {}
    title = re.search(r'<title>(.*?)</title>', head)[1]
    description = re.search(r'<meta name="description" content="(.*?)">', head)[1]
    pages = {"home": {"title": unescape(title), "description": unescape(description)}}
    pages.update({slug: metadata(table) for slug, table in tables.items()})
    pages["clubs"] = {
        "title": "European football club power rankings | Floodlight",
        "description": "Compare European football clubs by overall strength, attack and defence. See how their ratings have changed this week and how each club ranks in its league.",
    }
    pages["model"] = {
        "title": "How Floodlight forecasts football matches and tables",
        "description": "Learn how Floodlight combines expected goals, Elo ratings and match results to simulate a season. Check the forecasts against results and bookmaker odds.",
    }
    # The deploy sets this switch to live only after validating the staged snapshot.
    tennis = None
    if 'TENNIS = "live"' in (site / "assets/features.js").read_text():
        try:
            tennis = tennis_summary(site / "data/tennis")
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            print(f"Skipping static tennis page: {error}", file=sys.stderr)
    if tennis:
        pages["tennis"] = {
            "title": "ATP and WTA tennis forecasts and draws | Floodlight",
            "description": "Follow ATP and WTA singles draws, match results and title chances. Compare player ratings on hard courts, clay and grass.",
        }
    payload = json.dumps(pages, ensure_ascii=False).replace("<", r"\u003c")
    # Replace the entire generated block so a repeat run cannot keep an old table or metadata.
    before, _, after = re.split(r"<!-- /?forecast pages -->", body)
    body = f'''</head>{before}<!-- forecast pages -->
  <script type="application/json" id="forecast-pages">{payload}</script>
  <div id="view-home" hidden></div>
  <!-- /forecast pages -->{after}'''
    for slug in pages.keys() - {"home"}:
        body = body.replace(f'href="#{slug}"', f'href="/{slug}/"')
    tennis_link = '<a href="/tennis/">ATP and WTA tennis</a>'
    sports = 'id="sports" aria-label="Sport"'
    body = body.replace(sports + " hidden", sports)
    if tennis:
        body = body.replace('<!-- tennis link -->', tennis_link)
    else:
        body = body.replace(sports, sports + " hidden")
        body = body.replace(tennis_link, '<!-- tennis link -->').replace('href="/tennis/"', 'href="#tennis"')
        previous = site / "tennis/index.html"
        if previous.exists() and '<!-- forecast pages -->' in previous.read_text():
            previous.unlink()
    index.write_text(head + body.replace('<div id="view-home" hidden></div>', f'<div id="view-home">{home(tables)}</div>'))

    head = re.sub(r'<script type="application/ld\+json">.*?</script>\n', '', head, flags=re.S)
    dates = {slug: table["generated_at"] for slug, table in tables.items()}
    locations = [f"<url><loc>{ORIGIN}/</loc><lastmod>{max(dates.values())[:10]}</lastmod></url>"]
    dates["clubs"] = clubs["generated_at"]
    if tennis:
        dates["tennis"] = tennis[0]
    for slug, info in pages.items():
        if slug == "home":
            continue
        url = f"{ORIGIN}/{slug}/"
        page = head.replace(f'"{ORIGIN}/"', f'"{url}"')
        page = page.replace(title, escape(info["title"])).replace(description, escape(info["description"])) + body
        if slug == "clubs":
            page = club_page(page, clubs, crests)
        elif slug == "model":
            page = model_page(page, clubs, tables)
        elif slug == "tennis":
            page = page.replace('<html lang="en">', '<html lang="en" data-sport="tennis">')
            page = page.replace('id="tabs" aria-label="Sections"', 'id="tabs" aria-label="Sections" hidden')
            page = page.replace('aria-label="Tennis sections" hidden', 'aria-label="Tennis sections"')
            page = page.replace('<div id="view-tennis" hidden></div>', f'<div id="view-tennis">{tennis[1]}</div>')
        else:
            page = competition_page(page, tables[slug], tables, crests, site)
        directory = site / slug
        directory.mkdir(exist_ok=True)
        if page.count("<h1>") != 1 or f'property="og:title" content="{escape(info["title"])}"' not in page:
            raise ValueError(f"Missing heading or metadata for {slug}")
        (directory / "index.html").write_text(page)
        lastmod = f"<lastmod>{dates[slug][:10]}</lastmod>" if slug in dates else ""
        locations.append(f"<url><loc>{url}</loc>{lastmod}</url>")

    (site / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "\n".join(locations) + "\n</urlset>\n")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "site"))
