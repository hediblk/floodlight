"""Read ESPN scoreboards and draw slots without executing the bracket page."""
from __future__ import annotations

import hashlib
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

TOURS = ("atp", "wta")
GROUPS = {"atp": "mens-singles", "wta": "womens-singles"}
BRACKET_TYPES = {"atp": 1, "wta": 2}
ROUND_LABELS = {
    "round 1": "R1", "first round": "R1", "round 2": "R2", "second round": "R2",
    "round 3": "R3", "third round": "R3", "round 4": "R4", "fourth round": "R4", "quarterfinal": "QF", "quarterfinals": "QF",
    "semifinal": "SF", "semifinals": "SF", "final": "F", "finals": "F",
    "qualifying 1st round": "Q1", "qualifying 2nd round": "Q2",
    "qualifying 3rd round": "Q3", "qualifying final": "Q3",
    "qualifying round": "QR", "round robin": "RR",
}


class DrawUnavailable(ValueError):
    """Missing, misrouted, or changed draw payload; do not invent draw slots."""


class Client:
    def __init__(self, cache: Path, *, offline: bool = False, max_age: int | None = None):
        self.cache = cache
        self.offline = offline
        self.max_age = max_age
        self.last_request = float("-inf")

    def get(self, url: str) -> str:
        name = hashlib.sha256(url.encode()).hexdigest()
        path = self.cache / name
        if path.is_file() and (
            self.offline or self.max_age is None or time.time() - path.stat().st_mtime < self.max_age
        ):
            return path.read_text(encoding="utf-8")
        if self.offline:
            raise FileNotFoundError(f"No cached ESPN response: {url}")
        time.sleep(max(0, 1.0 - (time.monotonic() - self.last_request)))
        self.last_request = time.monotonic()
        request = Request(url, headers={"User-Agent": "FloodlightStats/1.0"})
        with urlopen(request, timeout=30) as response:
            body = response.read()
        try:
            content = body.decode("utf-8")
        except UnicodeDecodeError:
            # Some legacy brackets (Angers 2026) contradict the HTTP UTF-8 header.
            # Never guess a scoreboard's encoding or repair bytes in player IDs.
            if not url.startswith("https://www.espn.com/tennis/bracket/"):
                raise
            if not re.search(br"""<meta\s+charset=["']iso-8859-1["']""", body[:1024], re.I):
                raise DrawUnavailable("Unreadable ESPN bracket encoding") from None
            content = body.decode("iso-8859-1")
        self.cache.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(content, encoding="utf-8")
        temp.replace(path)
        return content

    def scoreboard(self, tour: str, dates: str) -> dict:
        if tour not in TOURS or not re.fullmatch(r"\d{4}|\d{8}(?:-\d{8})?", dates):
            raise ValueError("Use atp/wta and YYYY, YYYYMMDD or YYYYMMDD-YYYYMMDD.")
        data = json.loads(self.get(f"https://site.api.espn.com/apis/site/v2/sports/tennis/{tour}/scoreboard?dates={dates}"))
        if not isinstance(data.get("events"), list):
            raise ValueError(f"ESPN {tour} scoreboard has no events array")
        return data

    def bracket(self, tour: str, tournament_id: str, season: int) -> dict:
        if not str(tournament_id).isdigit() or not 1900 <= season <= 2100:
            raise ValueError("Expected a numeric ESPN tournament ID and a valid year.")
        url = (
            f"https://www.espn.com/tennis/bracket/_/year/{season}"
            f"/tournamentId/{tournament_id}/type/{BRACKET_TYPES[tour]}"
        )
        return parse_bracket(self.get(url), tour=tour, tournament_id=tournament_id, season=season)


def parse_bracket(html: str, *, tour: str, tournament_id: str, season: int) -> dict:
    start = re.search(r"""window\s*\[\s*['"]__espnfitt__['"]\s*\]\s*=\s*""", html)
    if not start:
        return _parse_legacy_bracket(html, tour, tournament_id, season)
    try:
        payload, _ = json.JSONDecoder().raw_decode(html, start.end())
        bracket = payload["page"]["content"]["bracket"]
        matchups = bracket["matchups"]
    except (KeyError, ValueError, TypeError) as exc:
        raise DrawUnavailable("ESPN bracket schema changed") from exc
    if (
        str(bracket.get("id")) != str(tournament_id)
        or str(bracket.get("season")) != str(season)
        or bracket.get("analyticsLeague", "").lower() != tour
    ):
        raise DrawUnavailable("ESPN bracket returned a different tour, tournament or season")
    if not isinstance(matchups, list) or not matchups:
        raise DrawUnavailable("No matchups in ESPN bracket")
    rounds = {
        str(row["id"]): ROUND_LABELS.get(str(row.get("name", "")).strip().lower())
        for row in bracket.get("rounds", []) if isinstance(row, dict) and "id" in row
    }
    rows = []
    positions = set()
    ids = set()
    for m in matchups:
        rid = str(m.get("roundId", ""))
        # ESPN AO main-draw rounds use 1–7. Keep the ID as fallback.
        round_name = rounds.get(rid) or {"1": "R1", "2": "R2", "3": "R3", "4": "R4", "5": "QF", "6": "SF", "7": "F"}.get(rid)
        raw_id = m.get("matchupId") or m.get("id")
        location = m.get("bracketLocation")
        if not round_name or type(location) is not int or location < 1:
            raise DrawUnavailable(f"Invalid ESPN draw slot in round {rid}")
        if (round_name, location) in positions or (raw_id and str(raw_id) in ids):
            raise DrawUnavailable(f"Duplicate ESPN bracket position or matchup: {round_name}/{location}")
        positions.add((round_name, location))
        if raw_id:
            ids.add(str(raw_id))

        def player(side: str) -> dict:
            raw = m.get(side) or {}
            pid = raw.get("id")
            seed = raw.get("seed")
            return {
                "id": f"{tour}:{pid}" if str(pid).isdecimal() and int(pid) > 0 else None,
                "seed": int(seed) if str(seed).isdecimal() and int(seed) > 0 else None,
                "entry": raw.get("entryCode"),
                # Shown for players the scoreboard hasn't listed yet ("J. Sinner").
                "name": raw.get("name") or None,
            }

        rows.append({
            "match_id": f"{tour}:{raw_id}" if raw_id else None,
            "round": round_name,
            "slot": location - 1,
            "players": [player("competitorOne"), player("competitorTwo")],
        })
    return {"available": True, "reason": None, "rows": sorted(rows, key=lambda x: (x["round"], x["slot"]))}


class _LegacyBracket(HTMLParser):
    """Retain only the provider's own round, draw order and player links."""

    def __init__(self, tour: str):
        super().__init__(convert_charrefs=True)
        self.tour = tour
        self.depth = 0
        self.bracket = self.game = self.team = self.text_depth = None
        self.active_text = self.round = None
        self.text_fragments = []
        self.identity = []
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(attrs.get("class", "").split())
        if tag == "option" and "selected" in attrs:
            query = parse_qs(urlparse(attrs.get("value") or "").query)
            expected_keys = ("matchType", "id", "year")
            if all(len(query.get(k, [])) == 1 for k in expected_keys):
                self.identity.append(tuple(query[k][0] for k in expected_keys))
        if self.team and tag == "a":
            m = re.match(r"^/tennis/player/_/id/(\d+)(?:/|$)", urlparse(attrs.get("href") or "").path)
            if m and int(m[1]) > 0:
                self.team[1]["id"] = f"{self.tour}:{m[1]}"
        if tag != "div":
            return
        self.depth += 1
        if "bracket" in classes:
            self.bracket = self.depth
        elif self.bracket is not None and "round-text" in classes:
            self._capture("round")
        elif self.bracket is not None and "game" in classes and attrs.get("data-draw-order", "").isdigit():
            order = int(attrs["data-draw-order"])
            self.game = (self.depth, {"match_id": None, "round": self.round, "slot": order - 1, "players": []})
        elif self.game and "team" in classes:
            self.team = (self.depth, {"id": None, "seed": None, "entry": None})
        elif self.team and "seed" in classes:
            self._capture("seed")

    def _capture(self, name):
        self.active_text = name
        self.text_depth = self.depth
        self.text_fragments = []

    def handle_data(self, text):
        if self.active_text is not None:
            self.text_fragments.append(text)

    def handle_endtag(self, tag):
        if tag != "div":
            return
        if self.text_depth == self.depth:
            value = "".join(self.text_fragments).strip().lower()
            if self.active_text == "round":
                self.round = ROUND_LABELS.get(value)
            elif value.isdecimal():
                self.team[1]["seed"] = int(value)
            self.active_text = self.text_depth = None
        if self.team and self.team[0] == self.depth:
            self.game[1]["players"].append(self.team[1])
            self.team = None
        if self.game and self.game[0] == self.depth:
            self.rows.append(self.game[1])
            self.game = None
        if self.bracket == self.depth:
            self.bracket = None
        self.depth = max(0, self.depth - 1)


def _parse_legacy_bracket(html: str, tour: str, tournament_id: str, season: int) -> dict:
    parser = _LegacyBracket(tour)
    parser.feed(html)
    expected = (str(BRACKET_TYPES[tour]), str(tournament_id), str(season))
    if expected not in parser.identity or not parser.rows:
        raise DrawUnavailable("No matching ESPN bracket payload or legacy draw")
    seen = set()
    for row in parser.rows:
        key = (row["round"], row["slot"])
        if row["round"] is None or row["slot"] < 0 or len(row["players"]) != 2 or key in seen:
            raise DrawUnavailable("Invalid or duplicate ESPN legacy draw position")
        seen.add(key)
    return {"available": True, "reason": None, "rows": sorted(parser.rows, key=lambda x: (x["round"], x["slot"]))}
