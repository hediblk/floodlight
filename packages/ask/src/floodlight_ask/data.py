import asyncio
import json
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import httpx


class UnknownSubject(LookupError):
    pass


def lookup(rows, identifier):
    for row in rows:
        if row.get("id") == identifier:
            return row
    raise UnknownSubject


CLUB_ALIASES = {"psg": "paris sg", "barca": "barcelona", "spurs": "tottenham", "man utd": "man united",
                "atleti": "atletico madrid", "bayern munich": "bayern munchen", "inter milan": "inter"}


def plain_name(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in text if not unicodedata.combining(c))))


def monday(iso):
    stamp = datetime.fromisoformat(iso)
    day = (stamp.astimezone(UTC) if stamp.tzinfo else stamp).date()
    return (day - timedelta(days=day.weekday())).isoformat()


def season_year(season):
    return int(season.split("/")[0])


def load_weights():
    for root in (Path.cwd(), *Path.cwd().parents, *Path(__file__).resolve().parents):
        path = root / "src/standing_prediction/calibrated_weights.json"
        if path.is_file():
            return json.loads(path.read_text())
    raise FileNotFoundError("Run Floodlight Ask from the repository checkout.")


class Published:
    def __init__(self, root):
        self.remote = bool(urlsplit(root).scheme)
        self.root = root.rstrip("/") if self.remote else root
        self.files = {}
        self.lock = asyncio.Lock()

    async def read(self, name, *, optional=False):
        async with self.lock:
            if name not in self.files:
                if self.remote:
                    async with httpx.AsyncClient(timeout=8) as client:
                        response = await client.get(f"{self.root}/{name}")
                    if response.status_code == 404:
                        self.files[name] = None
                    else:
                        response.raise_for_status()
                        self.files[name] = response.json()
                else:
                    try:
                        content = await asyncio.to_thread((Path(self.root) / name).read_text)
                    except FileNotFoundError:
                        self.files[name] = None
                    else:
                        self.files[name] = json.loads(content)
            result = self.files[name]
        if result is None and not optional:
            raise FileNotFoundError(name)
        return result

    async def competition(self, slug):
        for competition in await self.read("index.json"):
            if competition["slug"] == slug:
                return competition
        raise UnknownSubject

    async def match(self, competition, fixture_id):
        await self.competition(competition)
        data = await self.read(f"matches/{competition}.json")
        return lookup(data["matches"], fixture_id)

    async def club(self, club_id):
        return lookup((await self.read("clubs.json"))["clubs"], club_id)

    async def clubs_named(self, name):
        query = plain_name(name)
        query = CLUB_ALIASES.get(query, query)
        clubs = (await self.read("clubs.json"))["clubs"]
        keys = [(club, {plain_name(club[field]) for field in ("name", "full", "slug")}) for club in clubs]
        found = ([club for club, names in keys if query in names] or
                 [club for club, names in keys if any(re.search(rf"\b{re.escape(query)}", key) for key in names)])
        if not query or not found:
            raise UnknownSubject
        return found

    async def cl_club(self, club_id):
        return lookup((await self.read("champions-league.json"))["teams"], club_id)

    async def cl_tie(self, stage, team1_id, team2_id):
        bracket = (await self.read("champions-league.json"))["bracket"]
        for tie in bracket["stages"].get(stage, []):
            if {tie["team1_id"], tie["team2_id"]} == {team1_id, team2_id}:
                return tie, bracket["note"]
        raise UnknownSubject

    async def weeks(self):
        season = season_year((await self.read("clubs.json"))["season"])
        return await self.read(f"history/{season}/clubs.json", optional=True) or {"weeks": []}

    async def week(self, baseline):
        for week in (await self.weeks())["weeks"]:
            if baseline in (week["date"], week["cutoff"]):
                return week
        raise UnknownSubject


class Data:
    def __init__(self, root):
        scheme = urlsplit(root).scheme
        if scheme and scheme != "https":
            raise ValueError("ASK_DATA_URL must be a local path or an HTTPS URL.")
        self.root = root
        self.weights = load_weights()
        self.lock = asyncio.Lock()
        self.expires = 0

    async def snapshot(self):
        async with self.lock:
            if monotonic() >= self.expires:
                published = Published(self.root)
                index = await published.read("index.json")
                clubs = await published.read("clubs.json")
                revision = "|".join([*(row["generated_at"] for row in index), clubs["generated_at"]])
                self.current = published, revision
                self.expires = monotonic() + 300
            return self.current
