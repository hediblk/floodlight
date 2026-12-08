# Open every view of the static site in headless Chromium and fail on a script error or an empty view.
#
# Usage: python scripts/check_site.py [--site site] [--backtest-data out/backtest]
# Backtest preset summaries are checked against a synthetic Python fixture and optional local season files.
#
# The What if engine must reproduce the reference cases exported with matchups.json to 1e-9.
#
# Serves the directory on a local port with the data it ships, stops the browser clock at the newest forecast so
# "today" is the forecast day, and loads each competition table, two match days, the clubs ranking, two club pages,
# an upcoming match page, finished ones in After and Before mode (one with a shot report), club Squad views (with a squad file, with season usage and
# without one), and the model page, at desktop and phone widths, expanding a match (which must
# link its match page) and a table row. It clicks every "Download card" chip (match preview, full time, the day's
# round, the race), which must save a PNG of the chip's size. With the scorecard's miss breakdown it opens "How we miss"
# for every competition and checks each finished match page's verdict tag and on-chances row. Any console error, uncaught
# exception, failed same-origin request or missing content fails the check. Other origins (web fonts) get empty
# responses, so the check runs offline and the cards are drawn with the wider fallback fonts. Needs `pip install playwright` and `python -m playwright install chromium`.

import argparse
import json
import threading
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

COMPETITIONS = ["la-liga", "premier-league", "bundesliga", "ligue-1", "serie-a", "champions-league"]
ROOT = Path(__file__).resolve().parents[1]
TABLE = ["#hero-in h1", "#table tbody tr.row", "#table th.vsm", "#table tbody tr.row td.vsm",
         # Race movers: a mover or the "no change" line; hidden without a frozen Monday before this week to compare with.
         "#race-moves li, #race-moves[hidden]", "#race-card [data-card=race], #race-frame[hidden]"]
CARD = "#view-match .mp-hero [data-card=match]"
MATCH = ["#view-match .mp-hero h1", "#view-match .mp-hero .numeral", "#view-match .mp-fc .scores li", "#view-match .mp-sides tbody tr", CARD]
# A finished fixture opens in After mode; pressing Before must bring back the pre-game forecast.
AFTER = ["#view-match .mp-hero h1", "#view-match .mp-modes [data-mode=after][aria-pressed=true]", "#view-match .mp-said", "#view-match .mp-vs tbody tr", CARD]
# A finished league game with Understat shots adds "Chances": the shot map, the xG timeline and an openable shot list.
CHANCES = AFTER + ["#view-match .mp-shots .mp-pitch circle.shot", "#view-match .mp-xgline svg path.xh"]
# A club's Squad view: the ideal XI on its pitch, its text list and the squad table; without a squad file, one note.
SQUAD = ["#p-hero h1", "#p-overview[hidden]", "#p-views [data-club-view=squad][aria-current=page]"]
SQUAD_FILE = ["#p-squad .sq-pitch .sq-dot", "#p-squad .sq-list li", "#p-squad .sq-table tbody tr"]
# With season usage: competition chips with covered-game counts, minutes rings and the XI history.
SQUAD_USAGE = ["#p-squad .sq-ctl [data-sq-comp][aria-pressed=true]", "#p-squad .sq-dot.used", "#p-squad .sq-hist tbody tr"]
VIEWPORTS = {"desktop": {"width": 1280, "height": 900}, "phone": {"width": 375, "height": 844}}
CARD_SIZES = {"portrait": (1080, 1350), "landscape": (1200, 675)}
BROKEN = ["No signal", "could not be loaded", "unavailable right now"]


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    # A page loads about a hundred crests at once; the default backlog of 5 resets some connections.
    request_queue_size = 256

    def handle_error(self, request, client_address):
        pass  # a closed page cut off a download; the browser reports any failure that matters


def has_points_data(data, slug, club_id=None):
    path = data / f"matches/{slug}.json"
    if not path.exists():
        return False
    matches = json.loads(path.read_text()).get("matches", [])
    return any(match.get("status") == "FINISHED"
               and isinstance(match.get("score"), list) and len(match["score"]) == 2
               and isinstance(match.get("p"), list) and len(match["p"]) == 3
               and (club_id is None or club_id in (match.get("home_id"), match.get("away_id")))
               and (slug != "champions-league" or match.get("stage") == "LEAGUE_STAGE")
               for match in matches)


def has_xg_data(data, slug, club_id):
    path = data / f"matches/{slug}.json"
    if not path.exists():
        return False
    matches = json.loads(path.read_text()).get("matches", [])
    return any(match.get("status") == "FINISHED"
               and isinstance(match.get("score"), list) and len(match["score"]) == 2
               and isinstance(match.get("xg"), list) and len(match["xg"]) == 2
               and club_id in (match.get("home_id"), match.get("away_id"))
               for match in matches)


def routes(data):
    # (hash, selectors that must each match something, rows to try opening in turn, what an opened row shows)
    index = json.loads((data / "index.json").read_text())
    clubs = json.loads((data / "clubs.json").read_text())["clubs"]
    origin = max(entry["generated_at"] for entry in index)
    found = []
    for slug in COMPETITIONS:
        selectors = TABLE + (["#rounds .mrow", "#bracket .tie", "#ko-table tbody tr"] if slug == "champions-league" else [])
        if has_points_data(data, slug):
            selectors.append('#table tbody tr.row td.vsm[title*="finished games with a forecast"]')
        found.append((f"#{slug}", selectors, ["#table tr.row"], "#table tr.detail"))
    # "Games that matter" is hidden when no fixture in the next seven days passes the stakes bar; open a row if shown.
    scorecard = json.loads((data / "scorecard.json").read_text()) if (data / "scorecard.json").exists() else None
    missed = bool(scorecard and scorecard["all"]["n"] and scorecard["all"].get("misses"))
    found += [("#matches", ["#m-day .day-head", "#m-record-table tbody tr"] + (["#m-misses a[href='#model/misses']"] if missed else []),
               ["#m-matter:not([hidden]) .mrow"],
               "#m-matter .panel a[href^='#match/']"),
              ("#clubs", ["#c-hero h1", "#c-rank tbody tr", "#c-scatter svg"], [], None),
              ("#model/ratings", ["#c-factors b"], [], None)]
    # The first day from the forecast on with fixtures, opening a game with something at stake if there is one.
    fixtures = [(slug, match) for slug in COMPETITIONS if (data / f"matches/{slug}.json").exists()
                for match in json.loads((data / f"matches/{slug}.json").read_text())["matches"]]
    days = sorted({match["kickoff"][:10] for _, match in fixtures})
    if days:
        day = next((d for d in days if d >= origin[:10]), days[-1])
        found.append((f"#matches/{day}", ["#m-day .mrow"], ["#m-day .mrow:has(.m-stake)", "#m-day .mrow"], "#m-day .panel a[href^='#match/']"))
    # A finished game with a reconstructed forecast and one with a published receipt, checking the origin label.
    for published in (False, True):
        played = next(((slug, match) for slug, match in fixtures
                       if match.get("score") and match.get("p") and bool(match.get("published")) == published), None)
        if played:
            slug, match = played
            label = "Published before kickoff" if published else "Reconstructed:"
            found.append((f"#matches/{match['kickoff'][:10]}", ["#m-day .mrow", "#m-day .day-head [data-card=round]"],
                          [f'#m-day .mrow[data-c="{slug}"][data-id="{match["id"]}"]'],
                          f'#m-day .panel .call .dim:has-text("{label}")'))
    def note_entry(slug, match):
        path = data / f"notes/{slug}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text()).get("fixtures", {}).get(str(match["id"]))

    # Match pages: the next forecast fixture (one with stakes if there is one), then in After mode the latest finished
    # league game, Champions League game and published fixture. When notes are published, check their rendered frame.
    ahead = sorted((f for f in fixtures if "p" in f[1] and "score" not in f[1] and f[1]["kickoff"] >= origin), key=lambda f: f[1]["kickoff"])
    upcoming = next((f for f in ahead if f[1].get("stakes")), ahead[0] if ahead else None)
    if upcoming:
        slug, match = upcoming
        notes = note_entry(slug, match)
        selectors = MATCH + (["#view-match .mp-notes h4:has-text('On the line')"]
                             if notes and (notes.get("pre") or notes.get("meetings")) else [])
        found.append((f"#match/{slug}/{match['id']}", selectors, [], None))
    done = sorted((f for f in fixtures if "p" in f[1] and "score" in f[1]), key=lambda f: f[1]["kickoff"])
    finished = [next((f for f in reversed(done) if test(f)), None) for test in
                (lambda f: f[0] != "champions-league", lambda f: f[0] == "champions-league", lambda f: f[1].get("published"))]
    for slug, fixture_id in dict.fromkeys((f[0], f[1]["id"]) for f in finished if f):
        match = next(row for c, row in fixtures if c == slug and row["id"] == fixture_id)
        notes = note_entry(slug, match)
        selectors = AFTER + (["#view-match .mp-notes h4:has-text('What it meant')"] if notes and notes.get("post") else [])
        if match.get("miss"):
            # Task 4: the verdict tag, and the on-chances bulbs (or the no-xG line) beside the forecast
            selectors += ["#view-match .mp-verdict .m-verdict",
                          "#view-match .mp-rows .m-probs" + (":not(.none)" if match.get("xg_p") else ".none")]
        before_checks = ["#view-match .mp-fc .scores li"]
        if notes and (notes.get("pre") or notes.get("meetings")):
            before_checks.append("#view-match .mp-notes h4:has-text('On the line')")
        if notes and notes.get("meetings"):
            before_checks.append("#view-match .mp-meeting-chips .mp-meeting")
        found.append((f"#match/{slug}/{fixture_id}", selectors, ["#view-match .mp-modes [data-mode=before]"], before_checks))
    # The latest finished league game with a shot file, opening its shot list.
    def detail(slug, match):
        path = data / f"match/{json.loads((data / f'{slug}.json').read_text())['season'][:4]}/{slug}/{match['id']}.json"
        return json.loads(path.read_text()) if path.exists() else {}
    charted = next((f for f in reversed(done) if f[0] != "champions-league" and detail(*f).get("shots")), None)
    if charted:
        found.append((f"#match/{charted[0]}/{charted[1]['id']}", CHANCES, ["#view-match .mp-list summary"], "#view-match .mp-list[open] tbody tr"))
    # ESPN adds the paired board in both competitions, marks on the xG line or a no-shots ruler,
    # and the event feed with substitutions.
    for ucl in (False, True):
        game = next((f for f in reversed(done) if (f[0] == "champions-league") == ucl and detail(*f).get("box")), None)
        if not game:
            continue
        slug, match = game
        extra = detail(*game)
        selectors = AFTER + ["#view-match .mp-stats .mp-stat-row"]
        if extra.get("events"):
            selectors.append("#view-match .mp-feed .mp-feed-row")
            if not extra.get("shots"):
                selectors.append("#view-match .mp-ruler")
            elif any(e["type"] == "red" for e in extra["events"]):
                selectors.append("#view-match .mp-xgline rect.card")
        found.append((f"#match/{slug}/{match['id']}", selectors, [], None))
    # UEFA: a finished Champions League page with physical rows, continuous heatmap and numbered starters.
    mapped = [f for f in reversed(done) if f[0] == "champions-league" and detail(*f).get("heat")]
    game = next((f for f in mapped if f[1]["id"] == 575327), mapped[0] if mapped else None)
    if game:
        slug, match = game
        found.append((f"#match/{slug}/{match['id']}", AFTER + [
            "#view-match .mp-running .mp-stat-row:has-text('Distance')",
            "#view-match .mp-running .mp-stat-row:has-text('Sprints')",
            "#view-match .mp-running .mp-stat-row:has-text('Top speed')",
            "#view-match .mp-where .heat-surface", "#view-match .mp-where .heat-starter",
            "#view-match #mp-heat-player option", "#view-match #mp-heat-positions[aria-pressed=true]", "#view-match .mp-where .mp-dir"],
            ["#view-match [data-heat-side=a]"], "#view-match [data-heat-side=a][aria-pressed=true]"))
    # The top club, and a Champions League club from outside the five leagues if one is ranked.
    for club in [clubs[0], next((c for c in clubs if c.get("league") is None), None)]:
        if club:
            slug = club.get("league") or "champions-league"
            selectors = ["#p-hero h1", "#p-strength .gauge", "#p-tiles .tile", "#p-finish .det", "#club-profile .c-go",
                         "#p-rating-chart svg", "#p-rating-caption", "#p-goals .pm-xg-table"]
            if has_points_data(data, slug, club["id"]):
                selectors.append("#p-results .pm-chart svg")
            if has_xg_data(data, slug, club["id"]):
                selectors.append("#p-goals .pm-spark svg")
            interactions = []
            if club.get("league") and club.get("ucl"):
                league_selector = f'#p-results [data-pcomp="{club["league"]}"]'
                ucl_selector = '#p-results [data-pcomp="champions-league"]'
                selectors += [league_selector, ucl_selector, f'{league_selector}[aria-pressed="true"]']
                for comp_slug, button in (("champions-league", ucl_selector), (club["league"], league_selector)):
                    content = "#p-results .pm-chart svg" if has_points_data(data, comp_slug, club["id"]) else None
                    interactions.append((button, f'{button}[aria-pressed="true"]', content))
            found.append((f"#clubs/{club['slug']}", selectors, [], None, interactions))
    # The top club's Squad view, the highest-ranked club with a squad file and the highest-ranked one with season usage.
    season = json.loads((data / "clubs.json").read_text())["season"][:4]
    has_squad = lambda club: (data / f"squads/{season}/{club['slug']}.json").exists()
    usage = lambda club: has_squad(club) and json.loads((data / f"squads/{season}/{club['slug']}.json").read_text()).get("usage")
    filed = next((c for c in clubs if has_squad(c)), None)
    used = next((c for c in clubs if usage(c)), None)
    for club in [c for i, c in enumerate([clubs[0], filed, used]) if c and c not in [clubs[0], filed, used][:i]]:
        if not usage(club):
            found.append((f"#clubs/{club['slug']}/squad", SQUAD + (SQUAD_FILE if has_squad(club) else ["#p-squad .sq-none"]), [], None))
            continue
        # The Ideal chip swaps the most-used XI for the ideal one; each competition chip keeps its own cohort.
        interactions = [("#p-squad [data-sq-mode=ideal]", "#p-squad [data-sq-mode=ideal][aria-pressed=true]", "#p-squad .sq-pitch .sq-dot")]
        interactions += [(f"#p-squad [data-sq-comp={slug}]", f"#p-squad [data-sq-comp={slug}][aria-pressed=true]", "#p-squad .sq-hist tbody tr")
                         for slug in usage(club)]
        found.append((f"#clubs/{club['slug']}/squad", SQUAD + SQUAD_FILE + SQUAD_USAGE, [], None, interactions))
    # Observed players must remain visible when switching between most-used and ideal XIs.
    observed = next((c for c in sorted(clubs, key=lambda c: c["slug"] != "angers") if has_squad(c) and
                     any(p["status"] == "observed" for p in json.loads(
                         (data / f"squads/{season}/{c['slug']}.json").read_text())["players"])), None)
    if observed:
        found.append((f"#clubs/{observed['slug']}/squad", SQUAD + SQUAD_FILE + SQUAD_USAGE + ["#p-squad .sq-table .sq-seen"],
                      [], None, [("#p-squad [data-sq-mode=ideal]", "#p-squad [data-sq-mode=ideal][aria-pressed=true]", "#p-squad .sq-table .sq-seen"),
                                 ("#p-squad [data-sq-mode=used]", "#p-squad [data-sq-mode=used][aria-pressed=true]", "#p-squad .sq-table .sq-seen")]))
    angers = next((c for c in clubs if c["slug"] == "angers" and usage(c)), None)
    if angers:
        found.append(("#clubs/angers/squad", SQUAD + SQUAD_FILE + SQUAD_USAGE + [
            '#p-squad .sq-table .sq-player[title="Ousman Camara"]'], [], None))
    if len(clubs) > 1:
        found.append((f"#clubs/{clubs[0]['slug']}/vs/{clubs[1]['slug']}", [
            "#p-hero h1", "#p-compare optgroup", "#p-compare option:checked", "#p-rating-chart .rating-series.comparison path",
            "#p-strength .rating-compare-tick", "#p-rating-caption"], [], None))
    # What if: the pick screen cycles a side; results for a single game (Play it draws a score), a two-leg tie after a
    # first-leg score and a final.
    if (data / "matchups.json").exists():
        a, b = clubs[0]["slug"], clubs[1]["slug"]
        found += [("#whatif", ["#wi-side-home .wi-stats b", "#wi-side-away .wi-crest img", "#wi-kick[href^='#whatif/']"], [], None,
                   [("#wi-side-home [data-cycle='home:club:1']", "#wi-side-home .wi-club .wi-lbl", None)]),
                  (f"#whatif/{a}/{b}/single", [".wi-hero .numeral", ".wi-ob i", ".wi-grid i", ".scores li", "#wi-h-att"], [], None,
                   [("#wi-roll", "#wi-rolled .wi-board", None)]),
                  (f"#whatif/{a}/{b}/legs/1-0", [".wi-hero .numeral", ".wi-split i", ".wi-agg div", "#wi-played[aria-pressed=true]",
                                                  "[data-leg='1'][aria-pressed=true]", "#wi-pens"], [], None),
                  (f"#whatif/{b}/{a}/final", [".wi-hero .numeral", ".wi-split i", ".wi-grid i"], [], None)]
    # Task 8: scorecard route, with calibration and cumulative record on both widths.
    if scorecard and scorecard["all"]["n"]:
        selectors, choices = ["#sc-summary tbody tr", "#sc-charts svg", "#sc-cohorts button"], []
        if missed:
            # "How we miss" for each competition
            selectors += ["#misses .sc-confusion tbody tr", "#misses .sc-split-row"]
            choices = [(("#sc-competition", slug), f'#sc-competition option[value="{slug}"]:checked', "#misses .sc-confusion tbody tr")
                       for slug in COMPETITIONS if scorecard["competitions"].get(slug, {}).get("n")]
        found.append(("#model/scorecard", selectors, ["#sc-cohorts [data-cohort=published]"], "#sc-summary tbody tr", choices))
    return origin, found


def download_cards(page):
    # Each chip must save a PNG of its size; a tainted canvas or a drawing error never downloads.
    problems = []
    for chip in page.locator("button[data-card]").all():
        label = chip.get_attribute("aria-label")
        try:
            with page.expect_download(timeout=15000) as info:
                chip.click()
            head = Path(info.value.path()).read_bytes()[:24]
        except PlaywrightTimeout:
            problems.append(f"{label}: no file downloaded")
            continue
        size = (int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big"))
        if head[:8] != b"\x89PNG\r\n\x1a\n" or size != CARD_SIZES[chip.get_attribute("data-size")]:
            problems.append(f"{label}: saved {size[0]}×{size[1]} instead of a PNG of that size")
    return problems


def visit(context, url, origin, selectors, rows, opened, interactions=()):
    problems = []
    page = context.new_page()
    # A missing per-match, notes, rating-month or squad file is a documented state (no data), so its 404 is not a failure.
    optional = lambda url: "/data/match/" in url or "/data/notes/" in url or "/ratings/" in url or "/data/squads/" in url
    page.on("console", lambda msg: msg.type == "error" and not optional(msg.location.get("url", ""))
            and problems.append(f"console: {msg.text}"))
    page.on("pageerror", lambda exc: problems.append(f"exception: {exc}"))
    page.on("requestfailed", lambda req: problems.append(f"request failed: {req.url}"))
    page.on("response", lambda res: res.status >= 400 and not (res.status == 404 and optional(res.url))
            and problems.append(f"HTTP {res.status}: {res.url}"))
    page.clock.set_fixed_time(datetime.fromisoformat(origin))
    page.goto(url, wait_until="networkidle")
    for selector in selectors:
        if not page.locator(selector).count():
            problems.append(f"empty: nothing matches {selector}")
    for button, selected, content in interactions:
        # a (select, value) pair picks that option; anything else is a button to click
        button, value = button if isinstance(button, tuple) else (button, None)
        if not page.locator(button).count():
            problems.append(f"empty: nothing matches {button}")
            continue
        if value is None:
            page.locator(button).click()
        else:
            page.locator(button).select_option(value)
        if not page.locator(selected).count():
            problems.append(f"clicking {button} did not select {selected}")
        if content and not page.locator(content).count():
            problems.append(f"clicking {button} did not render {content}")
    problems += download_cards(page)
    text = page.locator("main").inner_text()
    problems += [f"shows {phrase!r}" for phrase in BROKEN if phrase in text]
    limit = 13 if page.locator(".mp-running").count() else 10
    if page.locator(".mp-stat-row").count() > limit:
        problems.append(f"Match stats has more than {limit} rows")
    if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
        problems.append("page scrolls horizontally")
    row = next((page.locator(selector).first for selector in rows if page.locator(selector).count()), None)
    if row:
        row.click()
        page.wait_for_load_state("networkidle")
        opened_checks = opened if isinstance(opened, list) else [opened]
        for selector in opened_checks:
            if not page.locator(selector).count():
                problems.append(f"clicking a row did not open {selector}")
        if page.locator(".mp-modes [data-mode=before][aria-pressed=true]").count():
            if page.locator(".mp-stats, .mp-where").count():
                problems.append("Post-match stats are visible in Before mode")
            # Before mode swaps the full-time card for the preview card.
            problems += download_cards(page)
    page.close()
    return problems


def check_backtest(context, base, site, extra_data=None):
    if not (site / "assets/backtest-engine.js").exists():
        return []
    paths = [ROOT / "tests/fixtures/backtest.json"]
    directory = Path(extra_data) if extra_data else site / "data/backtest"
    paths += sorted(path for path in directory.glob("*.json") if path.stem.isdigit()) if directory.is_dir() else [directory] if extra_data else []
    files = [{"name": str(path), "file": json.loads(path.read_text())} for path in paths]
    page = context.new_page()
    page.goto(base, wait_until="domcontentloaded")
    failures = page.evaluate("""async ({files, base}) => {
        const {runBacktest} = await import(base + 'assets/backtest-engine.js');
        const failures = [];
        const counts = new Set(['bets', 'clusters', 'clv_bets', 'longest_losing_run']);
        for (const {name, file} of files) {
            for (const [index, entry] of file.parity.entries()) {
                try {
                    const {summary} = runBacktest(file, entry.strategy, {...entry.options, breakdowns: false});
                    for (const [key, expected] of Object.entries(entry.summary)) {
                        const actual = summary[key];
                        const equal = expected === null ? actual === null : counts.has(key) ? actual === expected
                            : typeof actual === 'number' && Number.isFinite(actual) && Math.abs(actual - expected) <= 1e-8;
                        if (!equal) failures.push(`${name} preset ${index} ${key}: ${actual} != ${expected}`);
                    }
                } catch (error) { failures.push(`${name} preset ${index}: ${error.message}`); }
            }
        }
        return failures;
    }""", {"files": files, "base": base})
    page.close()
    print(f"Checked {sum(len(item['file']['parity']) for item in files)} browser backtest parity cases")
    return failures


def check_backtest_ui(context, base, fixture_path):
    fixture = json.loads(fixture_path.read_text())
    current_fixture = json.loads(json.dumps(fixture))
    current_fixture["season"] = 2026
    current_fixture["generated_at"] = "2026-10-25T00:00:00Z"
    current_fixture["columns"]["kickoff"] = [value.replace("2025-", "2026-") for value in current_fixture["columns"]["kickoff"]]
    current_fixture["columns"]["at"] = [value.replace("2025-", "2026-") for value in current_fixture["columns"]["at"]]
    for index, probabilities in enumerate(current_fixture["columns"]["p"]):
        favourite = max(range(3), key=probabilities.__getitem__)
        losing_outcome = (favourite + 1) % 3
        current_fixture["columns"]["score"][index] = [(2, 0), (0, 0), (0, 2)][losing_outcome]
    published = json.loads(json.dumps(current_fixture["columns"]))
    published["forecast"] = ["published"] * len(published["forecast"])
    for key in current_fixture["columns"]:
        current_fixture["columns"][key] += published[key]
    current_fixture["provenance"] = {"forecast_label": "Synthetic replayed forecasts and published receipts"}
    failures = []
    page = context.new_page()
    page.route("**/assets/features.js*", lambda route: route.fulfill(
        status=200, content_type="text/javascript", body="export const BACKTEST_ENABLED = false;"))
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    for hash_value in ("#backtest", "#backtest/not-json"):
        page.goto(base + hash_value, wait_until="networkidle")
        page.locator("#view-tables").wait_for(state="visible")
        if page.locator('[data-view="backtest"]').is_visible() or page.locator("#bt-form").count():
            failures.append("disabled Backtest still exposes its tab or form")
        if page.evaluate("location.hash.startsWith('#backtest')"):
            failures.append("disabled Backtest does not redirect saved links to Tables")
    if any("/assets/backtest" in url or "/data/backtest/" in url for url in requests):
        failures.append("disabled Backtest loads its code or data")
    page.close()

    page = context.new_page()
    page.route("**/assets/features.js*", lambda route: route.fulfill(
        status=200, content_type="text/javascript", body="export const BACKTEST_ENABLED = true;"))
    page.route("**/data/backtest/index.json", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps({"version": 1, "seasons": []})))
    page.on("pageerror", lambda exc: failures.append(f"backtest exception: {exc}"))
    page.on("console", lambda msg: msg.type == "error" and failures.append(f"backtest console: {msg.text}"))
    page.on("requestfailed", lambda req: failures.append(f"backtest request failed: {req.url}"))
    page.on("response", lambda res: res.status >= 400 and failures.append(f"backtest HTTP {res.status}: {res.url}"))
    page.goto(base + "#backtest", wait_until="networkidle")
    page.locator("#bt-status[data-state=unavailable]").wait_for(timeout=10000)
    page.close()

    page = context.new_page()
    page.route("**/assets/features.js*", lambda route: route.fulfill(
        status=200, content_type="text/javascript", body="export const BACKTEST_ENABLED = true;"))
    page.route("**/data/backtest/index.json", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps({"version": 1, "seasons": [fixture["season"], 2026]})))
    page.route(f"**/data/backtest/{fixture['season']}.json", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(fixture)))
    page.route("**/data/backtest/2026.json", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(current_fixture)))
    page.on("pageerror", lambda exc: failures.append(f"backtest exception: {exc}"))
    page.on("console", lambda msg: msg.type == "error" and failures.append(f"backtest console: {msg.text}"))
    page.on("requestfailed", lambda req: failures.append(f"backtest request failed: {req.url}"))
    page.on("response", lambda res: res.status >= 400 and failures.append(f"backtest HTTP {res.status}: {res.url}"))
    page.clock.set_fixed_time(datetime(2026, 10, 25))
    page.goto(base + "#backtest", wait_until="networkidle")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    if "2015/16–2025/26 · replayed" not in page.locator("#bt-period-table").inner_text():
        failures.append("backtest does not report calibration-season results separately")
    if "2026/27 · replayed" not in page.locator("#bt-period-table").inner_text():
        failures.append("backtest does not report 2026/27 replayed results")
    if "2026/27 · published receipts" not in page.locator("#bt-period-table").inner_text():
        failures.append("backtest does not keep published receipts separate")
    if "Edge found in-sample" not in page.locator("#bt-overfit").inner_text():
        failures.append("backtest does not flag calibration-only profitability")
    if "not an untouched strategy holdout" not in page.locator("#bt-results").inner_text():
        failures.append("backtest describes 2026/27 as an untouched strategy holdout")
    if page.locator("#bt-session-count").inner_text() != "Distinct strategies evaluated this session: 1.":
        failures.append("backtest session count does not start with its one completed strategy")
    if not page.locator('[data-view="backtest"]').is_visible():
        failures.append("enabled Backtest hides its tab")
    for selector in ("#bt-form", "#bt-run", "#bt-summary", "#bt-bets tbody tr", "#bt-season", "#bt-comp",
                     "#bt-book", "#bt-timing", "#bt-pick", "#bt-method", "#bt-forecast"):
        if not page.locator(selector).count():
            failures.append(f"backtest synthetic view is missing {selector}")
    if page.locator("#bt-bets tbody tr").count() == 0:
        failures.append("backtest synthetic results have no bet rows")
    if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
        failures.append("backtest page scrolls horizontally at desktop width")

    page.locator("#bt-advanced").evaluate("element => element.open = true")

    # A keyboard user can reach the form and trigger a run from the button.
    page.locator("#bt-season").focus()
    page.keyboard.press("Tab")
    if not page.evaluate("document.activeElement && document.activeElement.matches('#bt-comp, #bt-book, #bt-timing, #bt-pick, #bt-method, #bt-forecast, #bt-run')"):
        failures.append("backtest form cannot be traversed by keyboard")
    page.locator("#bt-run").focus()
    page.keyboard.press("Enter")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    if page.locator("#bt-session-count").inner_text() != "Distinct strategies evaluated this session: 1.":
        failures.append("repeating an evaluated strategy increments the distinct-strategy count")

    page.locator("#bt-season").select_option([str(fixture["season"])])
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    if "Season range not selected in this strategy." not in page.locator("#bt-period-table").inner_text():
        failures.append("backtest does not explain when 2026/27 is absent from the selected universe")
    page.locator("#bt-season").select_option([str(fixture["season"]), "2026"])
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)

    # A competition without fixture coverage yields the explicit empty state.
    page.locator("#bt-comp").select_option("FL1")
    page.locator("#bt-status[data-state=empty]").wait_for(timeout=30000)
    page.locator("#bt-comp").select_option("PL")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)

    page.locator("#bt-timing").select_option("close")
    page.locator("#bt-forecast").select_option("published")
    if not page.locator('#bt-timing option[value="pre"]:disabled').count():
        failures.append("published forecasts do not disable pre-closing execution")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    if "No published receipts match this universe" in page.locator("#bt-period-table").inner_text():
        failures.append("published receipt rows were not kept separate and evaluated for 2026/27")
    page.locator("#bt-forecast").select_option("replayed")
    page.locator("#bt-timing").select_option("pre")
    if page.locator("#bt-forecast").input_value() == "published":
        failures.append("switching to pre-closing execution retained published forecasts")

    page.locator("#bt-save-name").fill("Model baseline")
    page.locator("#bt-save").click()
    if page.locator("#bt-saved option").count() != 1:
        failures.append("backtest did not save the current strategy")
    page.locator("#bt-pick").select_option("home")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    page.locator("#bt-save-name").fill("Home picks")
    page.locator("#bt-save").click()
    if page.locator("#bt-saved option").count() != 2:
        failures.append("backtest did not keep both named strategies")
    page.reload(wait_until="networkidle")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    if page.locator("#bt-saved option").count() != 2 or page.locator("#bt-pick").input_value() != "home":
        failures.append("saved strategies or URL state did not survive a reload")
    page.locator("#bt-compare-a").select_option("0")
    page.locator("#bt-compare-b").select_option("1")
    page.locator("#bt-compare").click()
    page.locator("#bt-comparison").wait_for(state="visible", timeout=30000)
    if page.locator("#bt-compare-summary tbody tr").count() != 2 or page.locator("#bt-compare-chart path.bt-line").count() != 4:
        failures.append("comparison does not render two labeled strategies across both season resets")
    if not page.locator("#bt-compare-table table").count():
        failures.append("comparison chart has no text-equivalent daily table")
    if "95% interval" not in page.locator("#bt-compare-summary").inner_text():
        failures.append("comparison does not report strategy-specific ROI intervals")
    page.locator("#bt-saved").select_option("1")
    page.locator("#bt-delete-saved").click()
    if page.locator("#bt-saved option").count() != 1:
        failures.append("backtest did not delete a saved strategy")
    page.evaluate("""() => localStorage.setItem(
        'floodlight.backtest.saved-strategies.v1',
        JSON.stringify({version: 1, strategies: [{name: 'Broken', strategy: {v: 999}}]})
    )""")
    saved_hash = page.evaluate("location.hash")
    page.reload(wait_until="networkidle")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    if "malformed saved strategy was skipped" not in page.locator("#bt-saved-status").inner_text():
        failures.append("malformed localStorage strategy is not handled gracefully")
    if page.evaluate("location.hash") != saved_hash or page.locator("#bt-pick").input_value() != "home":
        failures.append("malformed saved data broke URL strategy sharing")
    page.locator("#bt-advanced").evaluate("element => element.open = true")

    # All supported stake methods remain selectable; changing them together debounces to one calculation.
    for method in ("flat", "fraction", "probability", "edge", "kelly", "to_win"):
        page.locator("#bt-method").select_option(method)
        page.wait_for_function("""method => {
            if (document.querySelector('#bt-status').dataset.state !== 'results' || !location.hash.startsWith('#backtest/')) return false;
            return JSON.parse(decodeURIComponent(location.hash.slice('#backtest/'.length))).stake.method === method;
        }""", arg=method, timeout=30000)
        if page.locator("#bt-method").input_value() != method:
            failures.append(f"backtest could not select {method} staking")

    # Invalid numeric bounds are reported inline as an invalid strategy.
    count_before_invalid = page.locator("#bt-session-count").inner_text()
    page.locator("#bt-unit").fill("0")
    page.locator("#bt-status[data-state=invalid]").wait_for(timeout=10000)
    if page.locator("#bt-session-count").inner_text() != count_before_invalid:
        failures.append("an invalid form state was counted as an evaluated strategy")
    page.locator("#bt-unit").fill("1")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    if page.locator("#bt-session-count").inner_text() != count_before_invalid:
        failures.append("re-evaluating the same normalized strategy increments the distinct-strategy count")

    # Strategy changes are serialized into the URL and restored on reload.
    page.locator("#bt-pick").select_option("home")
    page.locator("#bt-comp").select_option(["PL"])
    page.locator("#bt-season").select_option([str(fixture["season"])])
    page.locator("#bt-rounds").fill("1, 38")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    saved_hash = page.evaluate("location.hash")
    if not saved_hash.startswith("#backtest/"):
        failures.append("backtest strategy was not serialized into the URL")
    page.reload(wait_until="networkidle")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    if page.locator("#bt-pick").input_value() != "home":
        failures.append("backtest URL state did not restore the selected pick")
    if page.locator("#bt-comp").input_value() != "PL" or page.locator("#bt-season").input_value() != str(fixture["season"]):
        failures.append("backtest URL state did not restore competition and season filters")
    if page.locator("#bt-rounds").input_value() != "1, 38":
        failures.append("backtest URL state did not restore round constraints")
    if page.evaluate("location.hash") != saved_hash:
        failures.append("backtest URL changed while restoring saved state")

    # Malformed and unsupported strategy URLs are surfaced as an invalid state.
    page.goto(base + "#backtest/not-json", wait_until="networkidle")
    page.locator("#bt-status[data-state=invalid]").wait_for(timeout=10000)
    if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
        failures.append("backtest page scrolls horizontally at desktop width")
    page.close()
    return failures


def check_matchups(context, base, site):
    # The browser engine must reproduce every reference case the Python models exported with their parameters.
    if not (site / "data/matchups.json").exists():
        return []
    page = context.new_page()
    page.goto(base, wait_until="networkidle")
    failures = page.evaluate("""async () => {
        const E = await import('./assets/matchup-engine.js');
        const data = await (await fetch('data/matchups.json')).json();
        const out = [];
        for (const [name, engine] of Object.entries(data.engines)) for (const c of engine.reference) {
            let got, want;
            if (c.kind === 'single') {
                const g = E.game(engine, c.home, c.away, { neutral: c.neutral });
                got = [...g.p, ...g.rates, g.grid[1][1]]; want = [...c.p, ...c.rates, c.score_1_1];
                if ('over_2_5' in c) {
                    const raked = E.rake(g.grid, data.goal_calibration), m = E.markets(raked);
                    got.push(m.over, m.btts); want.push(c.over_2_5, c.btts);
                    if ('raked_1_1' in c) {
                        got.push(raked[1][1], ...m.exp, ...m.clean); want.push(c.raked_1_1, ...c.exp_goals, ...c.clean_sheets);
                    }
                }
            } else {
                got = [E.tie(engine, c.team1, c.team2, { final: c.kind === 'final', secondHome: c.second_home, firstLeg: c.first_leg }).p];
                want = [c.p];
            }
            const error = Math.max(...got.map((x, k) => Math.abs(x - want[k])));
            if (!(error <= 1e-9)) out.push(`${name} ${c.kind} ${c.home || c.team1}–${c.away || c.team2}: off by ${error}`);
        }
        return out;
    }""")
    page.close()
    return [f"matchup engine: {failure}" for failure in failures]


def check(site, backtest_data=None):
    site = Path(site).resolve()
    origin, pages = routes(site / "data")
    server = Server(("127.0.0.1", 0), partial(Quiet, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/"
    failures = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(timezone_id="UTC")
        context.route(lambda url: not url.startswith(base), lambda route: route.fulfill(status=200, body=""))
        failures += check_backtest(context, base, site, backtest_data)
        failures += check_matchups(context, base, site)
        context.close()
        for width, viewport in VIEWPORTS.items():
            context = browser.new_context(viewport=viewport, timezone_id="UTC", locale="en-GB")
            context.route(lambda url: not url.startswith(base), lambda route: route.fulfill(status=200, body=""))
            if width == "desktop":
                failures += [f"{width} #backtest: {problem}" for problem in check_backtest_ui(
                    context, base, ROOT / "tests/fixtures/backtest.json")]
            else:
                page = context.new_page()
                page.route("**/assets/features.js*", lambda route: route.fulfill(
                    status=200, content_type="text/javascript", body="export const BACKTEST_ENABLED = true;"))
                fixture = json.loads((ROOT / "tests/fixtures/backtest.json").read_text())
                page.route("**/data/backtest/index.json", lambda route: route.fulfill(
                    status=200, content_type="application/json", body=json.dumps({"version": 1, "seasons": [fixture["season"]]})))
                page.route(f"**/data/backtest/{fixture['season']}.json", lambda route: route.fulfill(
                    status=200, content_type="application/json", body=json.dumps(fixture)))
                page.goto(base + "#backtest", wait_until="networkidle")
                page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
                if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                    failures.append(f"{width} #backtest: page scrolls horizontally")
                if page.locator("#bt-bets tbody tr").count() == 0:
                    failures.append(f"{width} #backtest: synthetic results have no bet rows")
                page.close()
            for route, *checks in pages:
                failures += [f"{width} {route}: {problem}" for problem in visit(context, base + route, origin, *checks)]
            context.close()
        browser.close()
    server.shutdown()
    return len(pages) * len(VIEWPORTS), failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Load every view of the static site in headless Chromium.")
    parser.add_argument("--site", type=Path, default=Path("site"))
    parser.add_argument("--backtest-data", type=Path, help="Also compare Python summaries in local backtest files without publishing them")
    args = parser.parse_args(argv)
    count, failures = check(args.site, args.backtest_data)
    if failures:
        parser.exit(1, "\n".join(failures) + "\n")
    print(f"Checked {count} page loads without errors")


if __name__ == "__main__":
    main()
