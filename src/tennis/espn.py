"""Read ESPN scoreboards and draw slots without executing the bracket page."""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from urllib.request import Request, urlopen

TOURS = ("atp", "wta")
GROUPS = {"atp": "mens-singles", "wta": "womens-singles"}
BRACKET_TYPES = {"atp": 1, "wta": 2}
ROUND_LABELS = {
    "round 1": "R1", "first round": "R1", "round 2": "R2", "second round": "R2",
    "round 3": "R3", "round 4": "R4", "quarterfinal": "QF", "quarterfinals": "QF",
    "semifinal": "SF", "semifinals": "SF", "final": "F",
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
            content = response.read().decode("utf-8")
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
        raise DrawUnavailable("ESPN bracket bootstrap not found")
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
            }

        rows.append({
            "match_id": f"{tour}:{raw_id}" if raw_id else None,
            "round": round_name,
            "slot": location - 1,
            "players": [player("competitorOne"), player("competitorTwo")],
        })
    return {"available": True, "reason": None, "rows": sorted(rows, key=lambda x: (x["round"], x["slot"]))}
