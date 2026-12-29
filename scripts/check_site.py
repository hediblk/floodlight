import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
import time

from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

from validate_site_data import DOMESTIC_CUPS

COMPETITIONS = ["la-liga", "premier-league", "bundesliga", "ligue-1", "serie-a", "champions-league"]
ROOT = Path(__file__).resolve().parents[1]
TABLE = ["#hero-legend h1", "#hero-in h2 .club-name", "#table tbody tr.row", "#table th.vsm", "#table tbody tr.row td.vsm",
         "#race-moves li, #race-moves[hidden]", "#race-card [data-card=race], #race-frame[hidden]"]
CARD = "#view-match .mp-hero [data-card=match]"
MATCH = ["#view-match .mp-hero h1", "#view-match .mp-hero .mp-split .pc:nth-child(3)", "#view-match .mp-fc .scores li", "#view-match .mp-sides tbody tr", CARD]
AFTER = ["#view-match .mp-hero h1", "#view-match .mp-modes [data-mode=after][aria-pressed=true]", "#view-match .mp-said", "#view-match .mp-vs tbody tr", CARD]
CHANCES = AFTER + ["#view-match .mp-shots .mp-pitch circle.shot", "#view-match .mp-xgline .ln path"]
SQUAD = ["#p-hero h1", "#p-overview[hidden]", "#p-views [data-club-view=squad][aria-current=page]"]
SQUAD_FILE = ["#p-squad .sq-pitch .sq-dot", "#p-squad .sq-list li", "#p-squad .sq-table tbody tr"]
SQUAD_USAGE = ["#p-squad .sq-ctl [data-sq-comp][aria-pressed=true]", "#p-squad .sq-dot.used", "#p-squad .sq-hist tbody tr"]
VIEWPORTS = {"desktop": {"width": 1280, "height": 900}, "phone": {"width": 375, "height": 844}}
CARD_SIZES = {"portrait": (1080, 1350), "landscape": (1200, 675)}
HORIZONTAL_OVERFLOW = "document.documentElement.scrollWidth > document.documentElement.clientWidth"
BROKEN = ["No signal", "could not be loaded", "unavailable right now"]


class Quiet(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    request_queue_size = 256

    def handle_error(self, request, client_address):
        pass


def attach_listeners(page, problems, *, prefix="", optional=None):
    is_opt = optional or (lambda _url: False)
    page.on("console", lambda msg: msg.type == "error" and not is_opt(msg.location.get("url", ""))
            and problems.append(f"{prefix}console: {msg.text}"))
    page.on("pageerror", lambda exc: problems.append(f"{prefix}exception: {exc}"))
    page.on("requestfailed", lambda req: not is_opt(req.url)
            and problems.append(f"{prefix}request failed: {req.url}"))
    page.on("response", lambda res: res.status >= 400 and not (res.status == 404 and is_opt(res.url))
            and problems.append(f"{prefix}HTTP {res.status}: {res.url}"))


def track_render(page):
    # A view can request more data as it renders (race charts, stakes, crests).
    # Wait for those requests and the next paint without a fixed network-idle delay.
    pending = set()
    page.on("request", lambda req: pending.add(req))
    page.on("requestfinished", lambda req: pending.discard(req))
    page.on("requestfailed", lambda req: pending.discard(req))

    def ready():
        deadline = time.monotonic() + 10
        while True:
            page.evaluate("() => new Promise(requestAnimationFrame)")
            if not pending:
                return
            if time.monotonic() >= deadline:
                raise PlaywrightTimeout(f"{page.url}: still loading {next(iter(pending)).url}")

    return ready


def mock_features(page, *, backtest=False, tennis="off"):
    page.route("**/assets/features.js*", lambda r: r.fulfill(
        status=200, content_type="text/javascript",
        body=f"export const BACKTEST_ENABLED = {json.dumps(backtest)};\nexport const TENNIS = {json.dumps(tennis)};"))


def mock_backtest(page, enabled, seasons=None):
    mock_features(page, backtest=enabled)
    if seasons is not None:
        page.route("**/data/backtest/index.json", lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps({"version": 1, "seasons": list(seasons)})))
        for year, payload in seasons.items():
            page.route(f"**/data/backtest/{year}.json", (lambda b: lambda r: r.fulfill(
                status=200, content_type="application/json", body=b))(json.dumps(payload)))


def routes(data):
    cache = {}
    def load(rel):
        if rel not in cache:
            p = data / rel
            cache[rel] = json.loads(p.read_text()) if p.exists() else None
        return cache[rel]

    def has_finished(slug, club_id=None, field="p"):
        mf = load(f"matches/{slug}.json")
        return bool(mf) and any(
            m.get("status") == "FINISHED" and "score" in m and field in m
            and (club_id is None or club_id in (m.get("home_id"), m.get("away_id")))
            and (field != "p" or slug != "champions-league" or m.get("stage") == "LEAGUE_STAGE")
            for m in mf["matches"])

    index, clubs_data = load("index.json"), load("clubs.json")
    clubs, season, origin = clubs_data["clubs"], clubs_data["season"][:4], max(e["generated_at"] for e in index)
    static_pages = (data.parent / "sitemap.xml").exists()
    found = [("", ["#view-home .h-races-list li", "#view-home .h-power tbody tr", "#h-map .cp-club"], [], None)]
    if (data.parent / "tennis/index.html").exists():
        found.append(("tennis/", [".tn-hero legend h1", ".tn-hero h2", "#tn-event"], [], None))
    for slug in COMPETITIONS:
        sels = TABLE + (["#rounds .mrow", "#bracket .tie", "#ko-table tbody tr"] if slug == "champions-league" else [])
        if has_finished(slug):
            sels.append('#table tbody tr.row td.vsm[data-tip*="finished games with a forecast"]')
        found.append((f"{slug}/" if static_pages else f"#{slug}", sels, ["#table tr.row"], "#table tr.detail"))
    for slug, label in (("europa-league", "Europa League"), ("conference-league", "Conference League")):
        table = load(f"standings/{slug}.json")
        current = table and table["season"] == clubs_data["season"]
        selectors = [f'#others-toggle:has-text("{label}")',
                     '#europe tr[data-index="35"]' if current else '#europe [role=status] a:has-text("UEFA standings")']
        if current and table.get("forecast"):
            selectors += ["#eu-bracket .tie", "#eu-ko tbody tr:nth-child(36)"]
        menu = [("#others-toggle", "#others-toggle[aria-expanded=true]", f'#others-list a[href="#{slug}"][aria-current=true]:visible'),
                ("#others-toggle", "#others-list[hidden]", None)]
        found.append((f"#{slug}", selectors, ["#europe td.club"] if current else [], "#europe .eu-detail li", menu))
    schedule = load("schedule.json")
    extra = schedule["matches"] if schedule and schedule["season"] == clubs_data["season"] else []
    for slug in (*DOMESTIC_CUPS, "supercopa-de-espana", "supercoppa-italiana", "community-shield", "trophee-des-champions", "german-supercup", "uefa-super-cup"):
        tracked = {m["id"]: m for m in extra if m["comp"] == slug}
        draw = load(f"cups/{slug}.json")
        if draw and draw["season"] == clubs_data["season"]:
            # A retained draw can be a round behind the tracked schedule.
            newer = not schedule or draw["generated_at"] > schedule["generated_at"]
            for match in draw["matches"]:
                old = tracked.get(match["id"])
                if not old or match.get("score") or (newer and not old.get("score")):
                    tracked[match["id"]] = match
        games = [m for m in tracked.values() if m["status"] != "CANCELLED"]
        selectors = [f'#others-list a[href="#{slug}"][aria-current=true]']
        if not games:
            found.append((f"#{slug}", selectors + ['#cup-view [role=status]:not(:has-text("Loading"))'], [], None))
            continue
        tie = f'#cup-view a[href$="comp={slug}"]:visible'
        selectors.append("#cup-view .hero h1")
        semis = [m for m in games if "semi" in m.get("stage", "").lower()]
        final = any(m.get("stage", "").strip().lower() == "final" for m in games)
        pending = any(not m.get("score") and m not in semis and m.get("stage", "").lower() != "final" for m in games)
        if slug in DOMESTIC_CUPS and (pending or not (semis or final)):
            selectors.append("#cup-bracket .cup-grid .tie")
            if len({m.get("stage") for m in games}) > 1:
                selectors.append("#cup-rounds [aria-pressed=true]")
        else:
            selectors.append(tie if slug not in DOMESTIC_CUPS else "#cup-bracket .cup-layout .tie")
            if semis and not final:
                selectors += ["#cup-view .cup-feeders .tie", "#cup-view .tie.direct"]
            if len(semis) == 4:
                selectors.append("#cup-view .cup-feeders > .tie:nth-child(2):last-child .cup-date:last-child")
        if slug not in DOMESTIC_CUPS and any(m["status"] == "TIMED" and datetime.fromisoformat(m["kickoff"]) <= datetime.fromisoformat(origin) for m in games):
            selectors.append('#cup-view .tie:has-text("Result pending")')
        found.append((f"#{slug}", selectors, [tie], [f'#m-day .mrow[data-c="{slug}"]', f'#m-chips [data-comp="{slug}"][aria-pressed=true]']))
    scorecard = load("scorecard.json")
    missed = bool(scorecard and scorecard["all"]["n"] and scorecard["all"].get("misses"))
    found += [("#matches", ["#m-day .day-head", "#m-record-table tbody tr"] + (["#m-misses a[href='#model/misses']"] if missed else []),
               ["#m-matter:not([hidden]) .mrow"], "#m-matter .panel a[href^='#match/']"),
              ("#matches/scan", ["#s-chips .chip", "#m-day .day-head"], ["#s-chips [data-key=venue]"],
               "#s-chips [data-key=venue][aria-pressed=true]"),
              ("clubs/" if static_pages else "#clubs", ["#c-hero h1", "#c-rank tbody tr", "#c-scatter svg"], [], None),
              ("model/" if static_pages else "#model/ratings", ["#c-factors b"], [], None)]
    fixtures = [(slug, m) for slug in COMPETITIONS if (mf := load(f"matches/{slug}.json")) for m in mf["matches"]]
    days = sorted({m["kickoff"][:10] for _, m in fixtures})
    if days:
        day = next((d for d in days if d >= origin[:10]), days[-1])
        found.append((f"#matches/{day}", ["#m-day .mrow"], ["#m-day .mrow:has(.m-stake)", "#m-day .mrow"], "#m-day .panel a[href^='#match/']"))
    for published in (False, True):
        played = next(((s, m) for s, m in fixtures if m.get("score") and m.get("p") and bool(m.get("published")) == published), None)
        if played:
            slug, match = played
            label = "Published before kickoff" if published else "Reconstructed at 00:00 UTC on match day"
            found.append((f"#matches/{match['kickoff'][:10]}", ["#m-day .mrow", "#m-day .day-head [data-card=round]"],
                          [f'#m-day .mrow[data-c="{slug}"][data-id="{match["id"]}"]'],
                          f'#m-day .panel .call .dim:has-text("{label}")'))
    note_entry = lambda s, m: (load(f"notes/{s}.json") or {}).get("fixtures", {}).get(str(m["id"]))
    ahead = sorted((f for f in fixtures if "p" in f[1] and "score" not in f[1] and f[1]["kickoff"] >= origin), key=lambda f: f[1]["kickoff"])
    if upcoming := next((f for f in ahead if f[1].get("stakes")), ahead[0] if ahead else None):
        slug, match = upcoming
        notes = note_entry(slug, match)
        found.append((f"#match/{slug}/{match['id']}", MATCH + (["#view-match .mp-notes legend:has-text('Form and history')"] if notes and (notes.get("pre") or notes.get("meetings")) else []), [], None))
    done = sorted((f for f in fixtures if "p" in f[1] and "score" in f[1]), key=lambda f: f[1]["kickoff"])
    finished = [next((f for f in reversed(done) if test(f)), None) for test in
                (lambda f: f[0] != "champions-league", lambda f: f[0] == "champions-league", lambda f: f[1].get("published"))]
    for slug, fid in dict.fromkeys((f[0], f[1]["id"]) for f in finished if f):
        match = next(r for c, r in fixtures if c == slug and r["id"] == fid)
        notes = note_entry(slug, match)
        sels = AFTER + (["#view-match .mp-notes legend:has-text('What it meant')"] if notes and notes.get("post") else [])
        if match.get("miss"):
            sels += ["#view-match .mp-verdict .m-verdict", "#view-match .mp-rows .m-probs" + (":not(.none)" if match.get("xg_p") else ".none")]
        before = ["#view-match .mp-fc .scores li"]
        if notes and (notes.get("pre") or notes.get("meetings")):
            before.append("#view-match .mp-notes legend:has-text('Form and history')")
        if notes and notes.get("meetings"):
            before.append("#view-match .mp-meetings .mp-meeting time")
        found.append((f"#match/{slug}/{fid}", sels, ["#view-match .mp-modes [data-mode=before]"], before))
    detail = lambda s, m: load(f"match/{load(f'{s}.json')['season'][:4]}/{s}/{m['id']}.json") or {}
    if charted := next((f for f in reversed(done) if f[0] != "champions-league" and detail(*f).get("shots")), None):
        found.append((f"#match/{charted[0]}/{charted[1]['id']}", CHANCES, ["#view-match .mp-list summary"], "#view-match .mp-list[open] tbody tr"))
    for ucl in (False, True):
        if game := next((f for f in reversed(done) if (f[0] == "champions-league") == ucl and detail(*f).get("box")), None):
            extra = detail(*game)
            sels = AFTER + ["#view-match .mp-stats .mp-stat-row"]
            if extra.get("events"):
                sels.append("#view-match .mp-feed .mp-feed-row")
                if not extra.get("shots"):
                    sels.append("#view-match .mp-ruler")
                elif any(e["type"] == "red" for e in extra["events"]):
                    sels.append("#view-match .mp-xgline rect.card")
            found.append((f"#match/{game[0]}/{game[1]['id']}", sels, [], None))
    mapped = [f for f in reversed(done) if f[0] == "champions-league" and detail(*f).get("heat")]
    if game := next((f for f in mapped if f[1]["id"] == 575327), mapped[0] if mapped else None):
        found.append((f"#match/{game[0]}/{game[1]['id']}", AFTER + [
            "#view-match .mp-running .mp-stat-row:has-text('Distance')", "#view-match .mp-running .mp-stat-row:has-text('Sprints')",
            "#view-match .mp-running .mp-stat-row:has-text('Top speed')", "#view-match .mp-where .heat-surface",
            "#view-match .mp-where .heat-starter", "#view-match #mp-heat-player option",
            "#view-match #mp-heat-positions[aria-pressed=true]", "#view-match .mp-where .mp-dir"],
            ["#view-match [data-heat-side=a]"], "#view-match [data-heat-side=a][aria-pressed=true]"))
    for club in [clubs[0], next((c for c in clubs if c.get("league") is None), None)]:
        if club:
            slug = club.get("league") or "champions-league"
            sels = ["#p-hero h1", "#p-strength .gauge", "#p-tiles .tile", "#p-finish .det", "#club-profile .c-go",
                    "#p-rating-chart svg", "#p-rating-caption", "#p-xg .pm-xg-table"]
            if has_finished(slug, club["id"]):
                sels.append("#p-results .pm-chart svg")
            if has_finished(slug, club["id"], "xg"):
                sels.append("#p-xg .pm-spark svg")
            acts = []
            if club.get("league") and club.get("ucl"):
                lg_sel, ucl_sel = f'#p-results [data-pcomp="{club["league"]}"]', '#p-results [data-pcomp="champions-league"]'
                sels += [lg_sel, ucl_sel, f'{lg_sel}[aria-pressed="true"]']
                acts = [(btn, f'{btn}[aria-pressed="true"]', "#p-results .pm-chart svg" if has_finished(cs, club["id"]) else None)
                        for cs, btn in (("champions-league", ucl_sel), (club["league"], lg_sel))]
            found.append((f"#clubs/{club['slug']}", sels, [], None, acts))
    squad = lambda c: load(f"squads/{season}/{c['slug']}.json")
    filed, used = next((c for c in clubs if squad(c)), None), next((c for c in clubs if (sq := squad(c)) and sq.get("usage")), None)
    for club in dict.fromkeys(c["slug"] for c in (clubs[0], filed, used) if c):
        c = next(x for x in clubs if x["slug"] == club)
        sq = squad(c)
        if not (sq and sq.get("usage")):
            found.append((f"#clubs/{club}/squad", SQUAD + (SQUAD_FILE if sq else ["#p-squad .sq-none"]), [], None))
        else:
            acts = [("#p-squad [data-sq-mode=ideal]", "#p-squad [data-sq-mode=ideal][aria-pressed=true]", "#p-squad .sq-pitch .sq-dot")]
            acts += [(f"#p-squad [data-sq-comp={s}]", f"#p-squad [data-sq-comp={s}][aria-pressed=true]", "#p-squad .sq-hist tbody tr") for s in sq["usage"]]
            found.append((f"#clubs/{club}/squad", SQUAD + SQUAD_FILE + SQUAD_USAGE, [], None, acts))
    if obs := next((c for c in sorted(clubs, key=lambda c: c["slug"] != "angers")
                    if (sq := squad(c)) and any(p["status"] == "observed" for p in sq["players"])), None):
        found.append((f"#clubs/{obs['slug']}/squad", SQUAD + SQUAD_FILE + SQUAD_USAGE + ["#p-squad .sq-table .sq-seen"], [], None,
                      [("#p-squad [data-sq-mode=ideal]", "#p-squad [data-sq-mode=ideal][aria-pressed=true]", "#p-squad .sq-table .sq-seen"),
                       ("#p-squad [data-sq-mode=used]", "#p-squad [data-sq-mode=used][aria-pressed=true]", "#p-squad .sq-table .sq-seen")]))
    if len(clubs) > 1:
        found.append((f"#clubs/{clubs[0]['slug']}/vs/{clubs[1]['slug']}", [
            "#p-hero h1", "#p-compare optgroup", "#p-compare option:checked", "#p-rating-chart .ln:not(.first) path",
            "#p-strength .rating-compare-tick", "#p-rating-caption"], [], None))
    if load("matchups.json"):
        a, b = clubs[0]["slug"], clubs[1]["slug"]
        found += [("#whatif", ["#wi-side-home .wi-stats b", "#wi-side-away .wi-crest img", "#wi-kick[href^='#whatif/']"], [], None,
                   [("#wi-side-home [data-cycle='home:club:1']", "#wi-side-home .wi-club .wi-lbl", None)]),
                  (f"#whatif/{a}/{b}/single", [".wi-hero .numeral", ".wi-ob i", ".wi-grid i", ".scores li", "#wi-h-att"], [], None,
                   [("#wi-roll", "#wi-rolled .wi-board", None)]),
                  (f"#whatif/{a}/{b}/legs/1-0", [".wi-hero .numeral", ".wi-split i", ".wi-agg div", "#wi-played[aria-pressed=true]",
                                                  "[data-leg='1'][aria-pressed=true]", "#wi-pens"], [], None),
                  (f"#whatif/{b}/{a}/final", [".wi-hero .numeral", ".wi-split i", ".wi-grid i"], [], None)]
    if scorecard and scorecard["all"]["n"]:
        sels, choices = ["#sc-summary tbody tr", "#sc-charts svg", "#sc-cohorts button"], []
        if missed:
            sels += ["#misses .sc-confusion tbody tr", "#misses .sc-split-row"]
            choices = [(("#sc-competition", s), f'#sc-competition option[value="{s}"]:checked', "#misses .sc-confusion tbody tr")
                       for s in COMPETITIONS if scorecard["competitions"].get(s, {}).get("n")]
        found.append(("#model/scorecard", sels, ["#sc-cohorts [data-cohort=published]"], "#sc-summary tbody tr", choices))
    return origin, found


def activate(control, phone):
    if phone:
        control.tap()
    else:
        control.click()


def download_cards(page, phone):
    problems = []
    for chip in page.locator("button[data-card]").all():
        label = chip.get_attribute("aria-label")
        try:
            with page.expect_download(timeout=15000) as info:
                activate(chip, phone)
            head = Path(info.value.path()).read_bytes()[:24]
        except PlaywrightTimeout:
            problems.append(f"{label}: no file downloaded")
            continue
        size = (int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big"))
        if head[:8] != b"\x89PNG\r\n\x1a\n" or size != CARD_SIZES[chip.get_attribute("data-size")]:
            problems.append(f"{label}: saved {size[0]}×{size[1]} instead of a PNG of that size")
    return problems


def visit(context, url, origin, selectors, rows, opened, interactions=(), *, phone=False):
    problems = []
    page = context.new_page()
    optional = lambda u: ("/data/match/" in u or "/data/notes/" in u or "/ratings/" in u or "/data/squads/" in u or "/data/standings/" in u
                          or "/data/cups/" in u or u.split("?")[0].endswith(("/data/highlights.json", "/data/schedule.json")))
    attach_listeners(page, problems, optional=optional)
    page.clock.set_fixed_time(datetime.fromisoformat(origin))
    ready = track_render(page)
    page.goto(url)
    ready()
    for selector in selectors:
        target = page.locator(selector)
        if not target.count():
            try:
                target.first.wait_for(state="attached", timeout=8000)
            except PlaywrightTimeout:
                problems += [f"empty: nothing matches {s}" for s in selectors if not page.locator(s).count()]
                break
            ready()
    if page.locator("#cup-rounds").count():
        # Return to the active round before testing its links to Matches.
        current = page.locator("#cup-rounds [aria-pressed=true]").get_attribute("data-round")
        for index in ("1" if current == "0" else "0", current):
            button = f'#cup-rounds [data-round="{index}"]'
            interactions = [*interactions, (button, button + "[aria-pressed=true]", "#cup-bracket .tie")]
    for button, selected, content in interactions:
        button, value = button if isinstance(button, tuple) else (button, None)
        if not page.locator(button).count():
            problems.append(f"empty: nothing matches {button}")
            continue
        control = page.locator(button)
        if value is not None:
            control.select_option(value)
        else:
            activate(control, phone)
        if not page.locator(selected).count():
            problems.append(f"clicking {button} did not select {selected}")
        if content and not page.locator(content).count():
            problems.append(f"clicking {button} did not render {content}")
    problems += download_cards(page, phone)
    text = page.locator("main").inner_text()
    problems += [f"shows {phrase!r}" for phrase in BROKEN if phrase in text]
    limit = 13 if page.locator(".mp-running").count() else 10
    if page.locator(".mp-stat-row").count() > limit:
        problems.append(f"Match stats has more than {limit} rows")
    if page.evaluate(HORIZONTAL_OVERFLOW):
        problems.append("page scrolls horizontally")
    if row := next((page.locator(s).first for s in rows if page.locator(s).count()), None):
        board = None
        if page.locator("#cup-view:visible").count() and row.get_attribute("href"):
            board = page.locator("#cup-view .cup-board tbody tr").all_text_contents()
            toggle = page.locator("#others-toggle")
            if toggle.text_content() != page.locator("#others-list [aria-current=true]").text_content():
                problems.append("Others does not show the selected cup")
            activate(toggle, phone)
            activate(page.locator("#others-list h3").last, phone)
            page.keyboard.press("Escape")
            if page.locator("#others-list").is_visible():
                problems.append("Escape did not close Others")
        activate(row, phone)
        for s in (opened if isinstance(opened, list) else [opened]):
            try:
                page.locator(s).first.wait_for(state="attached", timeout=3000)
            except PlaywrightTimeout:
                problems.append(f"clicking a row did not open {s}")
        ready()
        # The bracket hides forecasts when a newer result invalidates the schedule.
        if board and board != page.locator("#m-cups .cup-board tbody tr").all_text_contents():
            problems.append("Cup trophy chances differ from Matches")
        if page.evaluate(HORIZONTAL_OVERFLOW):
            problems.append("page scrolls horizontally after opening a row or switching views")
        if page.locator(".mp-modes [data-mode=before][aria-pressed=true]").count():
            if page.locator(".mp-stats, .mp-where").count():
                problems.append("Post-match stats are visible in Before mode")
            problems += download_cards(page, phone)
    page.close()
    return problems


def check_backtest(context, base, site, extra_data=None):
    if not (site / "assets/backtest-engine.js").exists():
        return []
    paths = [ROOT / "tests/fixtures/backtest.json"]
    directory = Path(extra_data) if extra_data else site / "data/backtest"
    paths += sorted(p for p in directory.glob("*.json") if p.stem.isdigit()) if directory.is_dir() else [directory] if extra_data else []
    page = context.new_page()
    # Fetching the files is far quicker than passing them to evaluate().
    page.route("**/parity/*", lambda r: r.fulfill(path=paths[int(r.request.url.rsplit("/", 1)[1])]))
    page.goto(base, wait_until="domcontentloaded")
    count, failures = page.evaluate("""async ({names, base}) => {
        const {runBacktest} = await import(base + 'assets/backtest-engine.js');
        const failures = [], counts = new Set(['bets', 'clusters', 'clv_bets', 'longest_losing_run']);
        const files = await Promise.all(names.map((_, i) => fetch(`${base}parity/${i}`).then((r) => r.json())));
        for (const [i, file] of files.entries()) for (const [index, entry] of file.parity.entries()) {
            const name = names[i];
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
        return [files.reduce((n, f) => n + f.parity.length, 0), failures];
    }""", {"names": [str(p) for p in paths], "base": base})
    page.close()
    print(f"Checked {count} browser backtest parity cases")
    return failures


def check_backtest_ui(context, base, fixture_path):
    fixture = json.loads(fixture_path.read_text())
    current = json.loads(json.dumps(fixture))
    current.update(season=2026, generated_at="2026-10-25T00:00:00Z",
                   provenance={"forecast_label": "Synthetic replayed forecasts and published receipts"})
    for col in ("kickoff", "at"):
        current["columns"][col] = [v.replace("2025-", "2026-") for v in current["columns"][col]]
    for i, probs in enumerate(current["columns"]["p"]):
        current["columns"]["score"][i] = [(2, 0), (0, 0), (0, 2)][(max(range(3), key=probs.__getitem__) + 1) % 3]
    pub = json.loads(json.dumps(current["columns"]))
    pub["forecast"] = ["published"] * len(pub["forecast"])
    for k in current["columns"]:
        current["columns"][k] += pub[k]
    failures = []

    page = context.new_page()
    mock_backtest(page, False)
    reqs = []
    page.on("request", lambda r: reqs.append(r.url))
    ready = track_render(page)
    for h in ("#backtest", "#backtest/not-json"):
        page.goto(base + h)
        page.locator("#view-tables #table tr.row").first.wait_for(state="visible")
        ready()
        if page.locator('[data-view="backtest"]').is_visible() or page.locator("#bt-form").count():
            failures.append("disabled Backtest still exposes its tab or form")
        try:
            page.wait_for_function("!location.hash.startsWith('#backtest')", timeout=3000)
        except PlaywrightTimeout:
            failures.append("disabled Backtest does not redirect saved links to Tables")
    if any("/assets/backtest" in u or "/data/backtest/" in u for u in reqs):
        failures.append("disabled Backtest loads its code or data")
    page.close()

    page = context.new_page()
    mock_backtest(page, True, {})
    attach_listeners(page, failures, prefix="backtest ")
    page.goto(base + "#backtest")
    page.locator("#bt-status[data-state=unavailable]").wait_for(timeout=10000)
    if page.locator("#bt-market").is_visible():
        failures.append("backtest offers markets it has no odds for")
    page.close()

    page = context.new_page()
    mock_backtest(page, True, {fixture["season"]: fixture, 2026: current})
    attach_listeners(page, failures, prefix="backtest ")
    page.clock.set_fixed_time(datetime(2026, 10, 25))

    def while_loading(route):
        if page.locator(".bt-strategy button:enabled").count():
            failures.append("backtest settings can be changed before the seasons and the link's settings are in")
        route.fallback()
    page.route("**/data/backtest/2026.json", while_loading)
    page.goto(base + "#backtest")
    page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
    period_txt = page.locator("#bt-period-table").inner_text()
    for needle, msg in (("2015/16–2025/26 · replayed", "calibration-season results"), ("2026/27 · replayed", "2026/27 replayed results"),
                        ("2026/27 · published receipts", "published receipts")):
        if needle not in period_txt:
            failures.append(f"backtest does not report {msg} separately")
    if "Edge found in-sample" not in page.locator("#bt-overfit").inner_text():
        failures.append("backtest does not flag calibration-only profitability")
    if "2026/27 is a fair test only of a strategy chosen before seeing it" not in page.locator("#bt-results").inner_text():
        failures.append("backtest describes 2026/27 as an untouched strategy holdout")
    if page.locator("#bt-session-count").inner_text() != "1 strategy tested this session.":
        failures.append("backtest session count does not start with its one completed strategy")
    if not page.locator('[data-view="backtest"]').is_visible():
        failures.append("enabled Backtest hides its tab")
    for s in ("#bt-form", "#bt-run", "#bt-summary", "#bt-bets tbody tr", "#bt-season", "#bt-comp",
              "#bt-book", "#bt-timing", "#bt-pick", "#bt-method", "#bt-forecast"):
        if not page.locator(s).count():
            failures.append(f"backtest synthetic view is missing {s}")
    if page.locator("#bt-bets tbody tr").count() == 0:
        failures.append("backtest synthetic results have no bet rows")
    if page.evaluate(HORIZONTAL_OVERFLOW):
        failures.append("backtest page scrolls horizontally at desktop width")
    page.locator("[data-preset='1']").click()
    for market, name in (("ou25", r"(Over|Under) 2\.5"), ("ah", r"(Home|Away) (0|[+−]\d(\.\d+)?)")):
        page.locator(f"#bt-market [data-v={market}]").click()
        page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
        bets = page.locator("#bt-bets tbody tr").evaluate_all("rows => rows.map((r) => [r.cells[2].innerText, r.cells[8].innerText])")
        if not all(re.fullmatch(name, bet) for bet, _ in bets):
            failures.append(f"backtest {market} bets are misnamed: {bets[:3]}")
    settled = {re.split(r" [+−\d]", outcome)[0] for _, outcome in bets}
    if not {"Won", "Half won", "Stake back", "Half lost"} <= settled:
        failures.append(f"backtest handicaps settle only as {sorted(settled)}")
    page.close()
    return failures


def mock_tennis(page):
    fixture = ROOT / "tests/fixtures/tennis-ui"
    for path in fixture.rglob("*.json"):
        page.route(f"**/data/tennis/{path.relative_to(fixture)}", (lambda file: lambda route: route.fulfill(path=file))(path))


def check_tennis_abroad(context, base):
    page = context.new_page()
    mock_features(page)
    mock_tennis(page)
    try:
        # 23:30 UTC on 14 January is the next morning in Tokyo.
        page.goto(base + "?tennis=1#tennis/matches/atp/2027/999/2027-01-15")
        page.locator(".day-head h1", has_text="Friday 15 January").wait_for(timeout=8000)
        page.locator(".tie", has_text="08:30").wait_for(timeout=8000)
    except PlaywrightTimeout as exc:
        return [str(exc)]
    finally:
        page.close()
    return []


def check_tennis_ui(context, base, phone):
    page = context.new_page()
    # Pinned off, so this checks the gate the same way whatever ENABLE_TENNIS the deploy sets.
    mock_backtest(page, False)
    problems, requested = [], []
    page.set_default_timeout(8000)
    page.on("request", lambda req: requested.append(req.url) if "/tennis/" in req.url or "/tennis.js" in req.url else None)
    ready = track_render(page)
    page.goto(base + "#tennis")
    page.locator("#view-home .h-races-list li").first.wait_for()
    ready()
    if requested or page.locator("#sports").is_visible() or not page.locator("#view-home").is_visible():
        problems.append("off by default: unexpected tennis route, switch or request")

    mock_tennis(page)
    attach_listeners(page, problems)
    page.goto(base + "?tennis=1#la-liga")
    page.locator("#table tr.row").first.wait_for()
    ready()
    if requested:
        problems.append("loaded tennis before the switch was used")
    try:
        if phone:
            page.locator("#sport-tennis").tap()
        else:
            page.locator("#sport-tennis").press("Enter")
        page.locator("#tn-board tbody tr:first-child .lit", has_text="38").wait_for()
        if page.locator("#tn-chart .ln").count() != 3 or page.locator("#tn-draw .tm.win").count() != 1 or page.locator("#tn-draw .b-lines path").count() != 6:
            problems.append("missing title race, winner or draw line")
        if page.evaluate(HORIZONTAL_OVERFLOW):
            problems.append("tournament scrolls horizontally")
        activate(page.locator("#tn-matches"), phone)
        page.locator(".tie", has_text="11:00").wait_for()
        activate(page.locator(".tn-days a").first, phone)
        page.locator(".m-verdict.hit", has_text="Called").wait_for()
        activate(page.locator("#theme-toggle"), phone)
        activate(page.locator(".tn-controls a", has_text="WTA"), phone)
        page.locator(".tie", has_text="walkover").wait_for()
        if page.locator("#view-tennis :is(.tie em, .m-verdict)").count():
            problems.append("invented a forecast or verdict for a walkover")
        if page.evaluate(HORIZONTAL_OVERFLOW):
            problems.append("match day scrolls horizontally")
        activate(page.locator("#tn-tournaments"), phone)
        page.locator(".tn-hero", has_text="Title odds appear once the draw is complete").wait_for()
        if page.locator("#tn-board").count() or not page.locator(".tn-stamp", has_text="14 Jan").count():
            problems.append("incomplete draw reused odds or lost the event timestamp")
        activate(page.locator("#tn-players"), phone)
        page.locator("#tn-rank tbody tr", has_text="Nico Valenti").wait_for()
        if page.locator("#view-tennis", has_text="Retired Ace").count():
            problems.append("ranked a retired player")
        if page.evaluate(HORIZONTAL_OVERFLOW):
            problems.append("player list scrolls horizontally")
        activate(page.locator('#tn-rank [data-sort="grass"]'), phone)
        page.locator('#tn-rank th[aria-sort="descending"]', has_text="Grass").wait_for()
        if page.locator("#tn-rank tbody tr", has_text="Rafael Costa").count() or page.locator("#tn-rank tbody tr").count() != 2:
            problems.append("grass sort kept a player without grass matches")
        activate(page.locator("#tn-rank a", has_text="Nico Valenti"), phone)
        page.locator("#view-tennis h1", has_text="Nico Valenti").wait_for()
        page.locator(".m-verdict.hit", has_text="Called").wait_for()
        if not page.locator("#view-tennis .numeral", has_text="2000").count() or page.locator("#tn-chart .ln").count() != 1:
            problems.append("player page lacks rating or chart")
        if page.evaluate(HORIZONTAL_OVERFLOW):
            problems.append("player page scrolls horizontally")
        page.goto(base + "?tennis=1#tennis/players/atp/8")
        page.locator(".tie", has_text="23:30").wait_for()  # On since before midnight UTC.
        activate(page.locator("#tn-model"), phone)
        page.locator("#view-tennis .steps li").nth(2).wait_for()
        if page.evaluate(HORIZONTAL_OVERFLOW):
            problems.append("tennis model scrolls horizontally")
        activate(page.locator("#sport-football"), phone)
        page.locator('html[data-sport="football"][data-theme="light"] #view-tables').wait_for()
        if page.url not in (base + "?tennis=1#la-liga", base + "la-liga/?tennis=1") or page.locator("#tennis-tabs").is_visible():
            problems.append("did not restore football navigation")
        activate(page.locator("#theme-toggle"), phone)

        # A real Grand Slam draw, less two first-round matches to make byes. ESPN can also leave out a later
        # row or list a pair the other way round. And a finished tournament without a draw.
        demo = ROOT / "tests/fixtures/tennis-demo"
        slam, done = (json.loads((demo / f"events/2026/{tour}-154.json").read_text()) for tour in ("atp", "wta"))
        first = {m["slot"]: slam["players"][m["winner"]]["name"] for m in slam["matches"] if m["round"] == "R1"}
        slam["draw"] = [d for d in slam["draw"] if (d["round"], d["slot"]) not in {("R1", 0), ("R1", 7), ("F", 0)}]
        pair = next(m for m in slam["matches"] if (m["round"], m["slot"]) == ("R2", 0))
        pair.update(players=pair["players"][::-1], score=[games[::-1] for games in pair["score"]])
        won = "".join(str(games[pair["players"].index(pair["winner"])]) for games in pair["score"])
        final = next(m for m in done["matches"] if m["status"] == "completed")
        done.update(draw=[], reach={}, history=[], matches=[{**final, "round": "F"}])
        page.route("**/data/tennis-demo/index.json", lambda route: route.fulfill(path=demo / "index.json"))
        page.route("**/data/tennis-demo/events/2026/atp-154.json", lambda route: route.fulfill(json=slam))
        page.route("**/data/tennis-demo/events/2026/wta-154.json", lambda route: route.fulfill(json=done))
        page.goto(base + "?tennis=demo#tennis/tournaments/atp/2026/154")
        page.locator("#tn-sections [aria-pressed=true]", has_text="Last 8").wait_for()
        if page.locator("#tn-board tbody tr").count() != 6 or page.locator("#tn-board thead th").count() != 5:
            problems.append("title odds kept a settled round or a beaten player")
        if page.locator("#tn-draw .tie").count() != 7 or page.locator("#tn-draw .b-lines path").count() != 6:
            problems.append("last eight lost a match or a line")
        activate(page.locator("#tn-sections button").first, phone)
        page.locator("#tn-draw .direct").nth(1).wait_for()
        if page.locator("#tn-draw .tie").count() != 15 or page.locator("#tn-draw .b-lines path").count() != 14:
            problems.append("draw section lost a match or a line")
        if not all(page.locator("#tn-draw .direct", has_text=first[slot]).count() for slot in (0, 7)):
            problems.append("bye given to the wrong player")
        if page.locator("#tn-draw .b-col").nth(1).locator(".tm.win .tn-sets").first.text_content() != won:
            problems.append("scores given to the wrong player")
        activate(page.locator(".tn-controls a", has_text="WTA"), phone)
        page.locator(".tn-hero", has_text="Champion").wait_for()
        if page.locator(".tn-hero h2").text_content() != done["players"][final["winner"]]["name"]:
            problems.append("wrong champion")
        if page.evaluate(HORIZONTAL_OVERFLOW):
            problems.append("finished tournament scrolls horizontally")
    except PlaywrightTimeout as exc:
        problems.append(str(exc))
    finally:
        page.close()
    return problems


def check_tennis_modes(context, origin):
    direct = "#tennis/matches/wta/2027/998/2027-01-14"
    fixture = ROOT / "tests/fixtures/tennis-ui"
    cases = [
        ("off", "", "hidden"), ("off", "?tennis=1", "hidden"),
        ("preview", "", "hidden"), ("preview", "?tennis=1", "preview"),
        ("preview", "?tennis=1", "missing"), ("live", "", "live"),
        ("off", "?tennis=demo", "demo"), ("live", "?tennis=demo", "demo"),
        ("live", "", "retained-rehearsal"),
    ]
    failures = []
    for mode, query, expected in cases:
        page = context.new_page()
        problems, requested = [], []
        page.set_default_timeout(8000)
        mock_features(page, tennis=mode)
        page.on("request", lambda req: requested.append(req.url)
                if any(part in req.url for part in ("/tennis/", "/tennis-demo/", "/tennis.js")) else None)
        if expected == "missing":
            page.route("**/data/tennis/index.json", lambda r: r.fulfill(status=404, body="Not found"))
        else:
            data = "tennis-demo" if expected == "demo" else "tennis"
            for path in fixture.rglob("*.json"):
                payload = json.loads(path.read_text())
                payload.pop("sample", None)
                if expected == "live" or (expected == "retained-rehearsal" and path.name == "index.json"):
                    payload["mode"] = "published"
                elif expected == "demo":
                    payload["source"] = "replay"
                page.route(f"**/data/{data}/{path.relative_to(fixture)}",
                           (lambda body: lambda r: r.fulfill(json=body))(payload))
        attach_listeners(page, problems, optional=lambda url: expected == "missing" and url.endswith("/data/tennis/index.json"))
        ready = track_render(page)
        try:
            page.goto(origin + query + direct)
            ready()
            if expected == "hidden":
                page.locator("#view-home .h-races-list").wait_for()
                if requested or page.locator("#sports").is_visible() or page.locator("#view-tennis").is_visible():
                    problems.append("gated deep link exposed Tennis or fetched its data")
            else:
                if expected in ("missing", "retained-rehearsal"):
                    page.locator("#view-tennis [role=alert]", has_text="No tennis data available yet").wait_for()
                else:
                    page.locator(".tie", has_text="walkover").wait_for()
                    if page.locator(".tn-days a[aria-current=date]").count() != 1:
                        problems.append("deep link ignored requested match day")
                if expected == "demo":
                    page.locator("#tn-preview", has_text="Design demo · not live").wait_for()
                    page.locator(".tn-stamp", has_text="Historical replay").wait_for()
                    if not any("/data/tennis-demo/index.json" in url for url in requested) or any("/data/tennis/" in url for url in requested):
                        problems.append("demo did not use its isolated historical data namespace")
                elif expected == "live":
                    page.locator(".tn-stamp", has_text="Updated").wait_for()
                if page.locator("#tn-players").is_visible() == (expected == "demo"):
                    problems.append("wrong Players tab visibility")
                if page.locator("#tn-preview").is_visible() != (expected == "demo" or mode == "preview"):
                    problems.append("wrong preview badge")
                if page.locator("#tabs").is_visible() or not page.locator("#sports").is_visible():
                    problems.append("wrong sport navigation")
                page.locator("#sport-football").click()
                page.locator("#view-home .h-races-list").wait_for()
                if not page.locator("#tabs").is_visible() or page.locator("#view-tennis").is_visible():
                    problems.append("could not switch back to Football")
        except PlaywrightTimeout as exc:
            problems.append(str(exc))
        finally:
            page.close()
        failures += [f"{mode} {expected} {query or '(no query)'}: {problem}" for problem in problems]
    return failures


def check_matchups(context, base, site):
    if not (site / "data/matchups.json").exists():
        return []
    page = context.new_page()
    page.goto(base)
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
                    const raked = E.rake(g.grid, engine.goal_calibration || data.goal_calibration), m = E.markets(raked);
                    got.push(m.over, m.btts); want.push(c.over_2_5, c.btts);
                    if ('raked_1_1' in c) { got.push(raked[1][1], ...m.exp, ...m.clean); want.push(c.raked_1_1, ...c.exp_goals, ...c.clean_sheets); }
                }
            } else {
                got = [E.tie(engine, c.team1, c.team2, { final: c.kind === 'final', secondHome: c.second_home, firstLeg: c.first_leg }).p];
                want = [c.p];
            }
            const err = Math.max(...got.map((x, k) => Math.abs(x - want[k])));
            if (!(err <= 1e-9)) out.push(`${name} ${c.kind} ${c.home || c.team1}–${c.away || c.team2}: off by ${err}`);
        }
        return out;
    }""")
    page.close()
    return [f"matchup engine: {f}" for f in failures]


def check_bookmakers(context, base, site):
    path = site / "data/scorecard.json"
    if not path.exists() or not (card := json.loads(path.read_text()))["all"]["n"]:
        return []
    base_record = card["all"]["baselines"]["frequency"]
    card["all"]["market"] = {**base_record, "n": 300}
    page = context.new_page()
    page.route("**/data/scorecard.json*", lambda r: r.fulfill(
        status=200, content_type="application/json", body=json.dumps(card)))
    failures = []
    for route, header in (("#matches", "#m-record-table th:has-text('vs bookmakers')"),
                          ("#model/scorecard", "#sc-baselines th:text-is('Bookmakers')")):
        page.goto(base + route)
        try:
            page.locator(header).wait_for(state="attached", timeout=8000)
        except PlaywrightTimeout:
            failures.append(f"bookmakers {route}: no column")
    page.close()
    return failures


def check_viewport(width, base, site, origin, pages, backtest_data):
    failures = []
    viewport = VIEWPORTS[width]
    # Serve the same files at a non-loopback hostname to exercise the deployed Tennis gate.
    test_origin = base.replace("127.0.0.1", "floodlight.test")
    external = re.compile(f"^(?!{re.escape(base)}|{re.escape(test_origin)})")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--host-resolver-rules=MAP floodlight.test 127.0.0.1", "--no-proxy-server"])
        if width == "desktop":
            ctx = browser.new_context(timezone_id="UTC")
            ctx.route(external, lambda r: r.fulfill(status=200, body=""))
            failures += check_backtest(ctx, base, site, backtest_data) + check_matchups(ctx, base, site) + check_bookmakers(ctx, base, site)
            ctx.close()
            ctx = browser.new_context(timezone_id="Asia/Tokyo", locale="en-GB")
            ctx.route(external, lambda r: r.fulfill(status=200, body=""))
            failures += [f"#tennis in Tokyo: {p}" for p in check_tennis_abroad(ctx, base)]
            ctx.close()
        bt_fixture = ROOT / "tests/fixtures/backtest.json"
        phone = width == "phone"
        ctx = browser.new_context(viewport=viewport, is_mobile=phone, has_touch=phone, timezone_id="UTC", locale="en-GB")
        ctx.route(external, lambda r: r.fulfill(status=200, body=""))
        failures += [f"{width} #tennis: {p}" for p in check_tennis_ui(ctx, base, phone)]
        if width == "desktop":
            failures += [f"{width} #tennis modes: {p}" for p in check_tennis_modes(ctx, test_origin)]
            failures += [f"{width} #backtest: {p}" for p in check_backtest_ui(ctx, base, bt_fixture)]
        else:
            fx = json.loads(bt_fixture.read_text())
            page = ctx.new_page()
            mock_backtest(page, True, {fx["season"]: fx})
            page.goto(base + "#backtest")
            page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
            page.locator("#bt-market [data-v=ah]").tap()
            page.locator("#bt-status[data-state=results]").wait_for(timeout=30000)
            page.locator("#bt-editor > summary").tap()
            page.locator("#bt-advanced > summary").tap()
            if page.evaluate(HORIZONTAL_OVERFLOW):
                failures.append(f"{width} #backtest: page scrolls horizontally")
            if page.locator("#bt-bets tbody tr").count() == 0:
                failures.append(f"{width} #backtest: synthetic results have no bet rows")
            page.close()
        for route, *checks in pages:
            failures += [f"{width} {route}: {p}" for p in visit(ctx, base + route, origin, *checks, phone=phone)]
        ctx.close()
        browser.close()
    return failures


def check(site, backtest_data=None):
    site = Path(site).resolve()
    origin, pages = routes(site / "data")
    with Server(("127.0.0.1", 0), partial(Quiet, directory=str(site))) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}/"
        try:
            # Playwright's sync API needs a separate instance on each thread.
            run = partial(check_viewport, base=base, site=site, origin=origin, pages=pages, backtest_data=backtest_data)
            with ThreadPoolExecutor(max_workers=len(VIEWPORTS)) as pool:
                failures = [problem for result in pool.map(run, VIEWPORTS) for problem in result]
        finally:
            server.shutdown()
    return len(pages) * len(VIEWPORTS), failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Load every view of the static site in headless Chromium.")
    parser.add_argument("--site", type=Path, default=Path("site"))
    parser.add_argument("--backtest-data", type=Path)
    args = parser.parse_args(argv)
    count, failures = check(args.site, args.backtest_data)
    if failures:
        parser.exit(1, "\n".join(failures) + "\n")
    print(f"Checked {count} page loads without errors")


if __name__ == "__main__":
    main()
