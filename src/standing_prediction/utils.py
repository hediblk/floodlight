from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import requests


def digest(value):
    if isinstance(value, Path):
        data = value.read_bytes()
    elif isinstance(value, str):
        data = value.encode()
    else:
        data = value
    return hashlib.sha256(data).hexdigest()


def cache_max_age(season):
    today = datetime.now(timezone.utc)
    current_season = today.year if today.month >= 7 else today.year - 1
    return None if season is not None and int(season) < current_season else 3600


def cached_get(url, *, params=None, session=None, timeout=30, cache_dir=None, max_age=3600,
               on_response_headers=None, stale_if_error=False):
    cache_path = stale = None
    if cache_dir is not None:
        public_params = {k: v for k, v in (params or {}).items() if k.lower() not in {"apikey", "api_key", "token"}}
        cache_path = Path(cache_dir) / f"{digest(json.dumps([url, public_params], sort_keys=True))}.json"
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if max_age is None or time.time() - cached["fetched_at"] < max_age:
                return cached["content"]
            if stale_if_error and isinstance(cached["content"], str):
                stale = cached
        except (OSError, ValueError, KeyError, TypeError):
            pass

    getter = session.get if session is not None else requests.get
    failure = "Data request failed after 3 attempts."
    for attempt in range(3):
        try:
            response = getter(url, params=params, timeout=timeout)
        except requests.RequestException:
            if attempt == 2:
                break
            time.sleep(attempt + 1)
            continue
        if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
            try:
                delay = min(5, max(1, float(response.headers.get("Retry-After", attempt + 1))))
            except ValueError:
                delay = attempt + 1
            time.sleep(delay)
            continue
        if not 200 <= response.status_code < 300:
            failure = f"Data request failed (HTTP {response.status_code})."
            break
        if on_response_headers is not None:
            on_response_headers({n: response.headers[n] for n in (
                "x-requests-last", "x-requests-used", "x-requests-remaining",
            ) if n in response.headers})
        content = response.content.decode("utf-8-sig", errors="replace")
        if cache_path is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps({"fetched_at": time.time(), "content": content}), encoding="utf-8")
        return content
    if stale is not None:
        observed = datetime.fromtimestamp(stale["fetched_at"], timezone.utc).isoformat()
        logging.getLogger(__name__).warning("%s Using stale cached response from %s (%s).", failure, observed, cache_path)
        return stale["content"]
    raise RuntimeError(failure) from None


def pair_lookup(frame, home_col="homeTeam", away_col="awayTeam"):
    indexed = frame.assign(home_norm=frame[home_col].map(normalize_team), away_norm=frame[away_col].map(normalize_team))
    return indexed.drop_duplicates(["home_norm", "away_norm"], keep=False).set_index(["home_norm", "away_norm"])


_STOP_TOKENS = {
    "afc", "fc", "cf", "cd", "ud", "sd", "rc", "rcd", "ca", "ac", "sc",
    "club", "de", "del", "la", "el", "the", "balompie", "futbol", "football", "deportivo",
}
_TEAM_ALIASES = {
    "man city": "manchester city", "man united": "manchester united",
    "man utd": "manchester united", "manchester utd": "manchester united",
    "wolves": "wolverhampton wanderers", "wolverhampton": "wolverhampton wanderers",
    "nott m forest": "nottingham forest", "nottm forest": "nottingham forest",
    "newcastle": "newcastle united", "tottenham": "tottenham hotspur",
    "west ham": "west ham united", "brighton": "brighton and hove albion",
    "leeds": "leeds united", "leicester": "leicester city",
    "sheffield utd": "sheffield united", "paris sg": "paris saint germain",
    "psg": "paris saint germain", "inter": "internazionale milano",
    "internazionale": "internazionale milano", "inter milan": "internazionale milano",
    "bayern munich": "bayern munchen", "ipswich": "ipswich town", "norwich": "norwich city",
    "west brom": "west bromwich albion", "stoke": "stoke city",
    "hull": "hull city", "huddersfield": "huddersfield town",
    "cardiff": "cardiff city", "swansea": "swansea city",
    "qpr": "queens park rangers", "blackburn": "blackburn rovers", "coventry": "coventry city",
    "bolton": "bolton wanderers", "wigan": "wigan athletic",
    "birmingham": "birmingham city", "charlton": "charlton athletic",
    "dortmund": "borussia dortmund", "leverkusen": "bayer leverkusen", "bayer 04 leverkusen": "bayer leverkusen",
    "vfb stuttgart": "stuttgart", "vfl wolfsburg": "wolfsburg",
    "vfl bochum": "bochum", "vfl bochum 1848": "bochum",
    "ein frankfurt": "eintracht frankfurt", "frankfurt": "eintracht frankfurt",
    "mainz 05": "mainz", "mainz05": "mainz", "fsv mainz 05": "mainz",
    "fsv mainz05": "mainz", "1 fsv mainz 05": "mainz", "1 fsv mainz05": "mainz",
    "m gladbach": "borussia monchengladbach", "mgladbach": "borussia monchengladbach",
    "monchengladbach": "borussia monchengladbach", "moenchengladbach": "borussia monchengladbach",
    "borussia moenchengladbach": "borussia monchengladbach", "gladbach": "borussia monchengladbach",
    "hertha": "hertha berlin", "hertha bsc": "hertha berlin",
    "bremen": "werder bremen", "sv werder bremen": "werder bremen",
    "1899 hoffenheim": "hoffenheim", "tsg hoffenheim": "hoffenheim",
    "tsg 1899 hoffenheim": "hoffenheim", "leipzig": "rb leipzig",
    "1 union berlin": "union berlin", "1 heidenheim 1846": "heidenheim",
    "heidenheim 1846": "heidenheim", "1 koln": "koln", "cologne": "koln",
    "st pauli 1910": "st pauli", "ksv holstein 1900": "holstein kiel",
    "sv 07 elversberg": "elversberg", "sv elversberg": "elversberg",
    "ksv holstein kiel": "holstein kiel", "sv darmstadt 98": "darmstadt", "darmstadt 98": "darmstadt",
    "hamburg": "hamburger sv", "hannover": "hannover 96",
    "spvgg greuther furth": "greuther furth", "paderborn 07": "paderborn",
    "dusseldorf": "fortuna dusseldorf", "1 nurnberg": "nurnberg",
    "ingolstadt 04": "ingolstadt", "braunschweig": "eintracht braunschweig",
    "acf fiorentina": "fiorentina", "atalanta bc": "atalanta",
    "bologna 1909": "bologna", "cagliari calcio": "cagliari",
    "como 1907": "como", "genoa cfc": "genoa", "verona": "hellas verona",
    "ss lazio": "lazio", "us lecce": "lecce", "ssc napoli": "napoli",
    "parma calcio 1913": "parma", "parma calcio": "parma", "as roma": "roma",
    "udinese calcio": "udinese", "us sassuolo calcio": "sassuolo", "sassuolo calcio": "sassuolo",
    "frosinone calcio": "frosinone", "uc sampdoria": "sampdoria",
    "us salernitana 1919": "salernitana", "salernitana 1919": "salernitana",
    "spezia calcio": "spezia", "brescia calcio": "brescia", "spal 2013": "spal",
    "us cremonese": "cremonese", "pisa 1909": "pisa", "benevento calcio": "benevento",
    "us citta di palermo": "palermo", "chievo verona": "chievo",
    "as monaco": "monaco", "olympique marseille": "marseille", "olympique lyonnais": "lyon",
    "stade rennais": "rennes", "stade rennais 1901": "rennes", "stade reims": "reims",
    "ogc nice": "nice", "losc lille": "lille", "lille osc": "lille", "racing lens": "lens",
    "montpellier hsc": "montpellier", "stade brestois 29": "brest", "stade brestois": "brest",
    "strasbourg alsace": "strasbourg", "racing strasbourg alsace": "strasbourg",
    "aj auxerre": "auxerre", "angers sco": "angers",
    "as saint etienne": "saint etienne", "st etienne": "saint etienne",
    "clermont foot 63": "clermont", "clermont foot": "clermont",
    "estac troyes": "troyes", "es troyes": "troyes", "dijon fco": "dijon",
    "nimes olympique": "nimes", "girondins bordeaux": "bordeaux",
    "sp gijon": "sporting gijon", "santander": "racing santander",
    "borussia m gladbach": "borussia monchengladbach", "rasenballsport leipzig": "rb leipzig",
    "fortuna duesseldorf": "fortuna dusseldorf", "nuernberg": "nurnberg",
    "bielefeld": "arminia bielefeld", "greuther fuerth": "greuther furth", "ajaccio gfco": "gfc ajaccio",
}


def normalize_team(name):
    name = str(name).lower().strip().replace("&", "and")
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    tokens = [t for t in re.sub(r"[^a-z0-9\s]", " ", name).split() if t and t not in _STOP_TOKENS]
    if tokens[:1] == ["ath"] and "madrid" in tokens:
        tokens[0] = "atletico"
    elif tokens[:1] == ["ath"] and "bilbao" in tokens:
        tokens[0] = "athletic"
    if len(tokens) >= 2 and tokens[0] == "real" and tokens[1] != "madrid":
        tokens = tokens[1:]
    if len(tokens) >= 2 and (tokens[0], tokens[1]) in {("celta", "vigo"), ("espanyol", "barcelona"), ("athletic", "bilbao")}:
        tokens = tokens[:1]
    tokens = ["espanol" if t == "espanyol" else t for t in tokens]
    if "vallecano" in tokens and "rayo" in tokens:
        tokens = [t for t in tokens if t != "rayo"]
    if tokens == ["vallecano", "madrid"]:
        tokens = ["vallecano"]
    normalized = " ".join(tokens).strip()
    return _TEAM_ALIASES.get(normalized, normalized)


ALIASES = {
    "maccabi tel aviv fc": "maccabi tel aviv", "sport lisboa e benfica": "benfica",
    "vitoria guimaraes": "guimaraes", "kaa gent": "gent", "st gilloise": "union st gilloise",
    "buyuksehyr": "istanbul basaksehir", "pae olympiakos sfp": "olympiakos", "paok saloniki": "paok",
    "sk rapid": "rapid wien", "molde fk": "molde", "dinamo kiev": "dynamo kyiv", "dynamo kiev": "dynamo kyiv",
    "qarabag agdam fk": "qarabag", "qarabag fk": "qarabag",
    "sp lisbon": "sporting cp", "sporting": "sporting cp", "sporting lisbon": "sporting cp",
    "sporting clube portugal": "sporting cp", "sporting portugal": "sporting cp",
    "brugge": "club brugge", "brugge kv": "club brugge", "club brugge kv": "club brugge",
    "sk slavia praha": "slavia praha", "slavia prague": "slavia praha",
    "sk slovan bratislava": "slovan bratislava", "slovan": "slovan bratislava",
    "fk shakhtar donetsk": "shakhtar donetsk", "shakhtar": "shakhtar donetsk",
    "shakhtar donets'k": "shakhtar donetsk", "shakhtar donets k": "shakhtar donetsk",
    "pae aek": "aek athens", "aek": "aek athens", "lask linz": "lask",
    "fk bodo glimt": "bodo glimt", "viking fk": "viking",
    "fenerbahce sk": "fenerbahce", "galatasaray sk": "galatasaray",
    "feyenoord rotterdam": "feyenoord", "psv eindhoven": "psv",
    "fk sabah": "sabah", "sabah fk": "sabah", "ajax amsterdam": "ajax",
    "sporting braga": "braga", "sporting clube braga": "braga", "sp braga": "braga",
    "benfica lisbon": "benfica", "sl benfica": "benfica", "sl benfica lisbon": "benfica",
    "olympiakos piraeus": "olympiakos", "olympiacos": "olympiakos", "olympiacos piraeus": "olympiakos",
    "glasgow rangers": "rangers", "celtic glasgow": "celtic", "gnk dinamo zagreb": "dinamo zagreb",
    "nec nijmegen": "nijmegen", "twente enschede": "twente", "sk brann": "brann", "sint truiden": "st truiden",
    "copenhagen": "kobenhavn", "kairat": "fk kairat", "omonoia": "omonia nikosia",
    "fk borac banja luka": "borac banja luka", "crvena zvezda": "red star belgrade",
    "fk crvena zvezda": "red star belgrade", "red bull salzburg": "salzburg", "rb salzburg": "salzburg",
    "rb salzburg salzburg": "salzburg", "sk sturm graz": "sturm graz",
    "stade brestois 29": "brest", "brest 29": "brest", "lazio roma": "lazio",
    "fk viktoria plzen": "viktoria plzen", "ac sparta praha": "sparta praha", "sparta prague": "sparta praha",
    "fk dynamo kyiv": "dynamo kyiv", "dynamo": "dynamo kyiv",
    "fk qarabag": "qarabag", "qarabag agdam": "qarabag",
    "ferencvarosi tc": "ferencvaros", "ferencvaros tc": "ferencvaros", "ferencvarosi": "ferencvaros",
    "az alkmaar": "az", "union saint gilloise": "union st gilloise", "union sg": "union st gilloise",
    "royale union saint gilloise": "union st gilloise", "rsc anderlecht": "anderlecht",
    "besiktas jk": "besiktas", "athletic bilbao athletic": "athletic",
    "fk zorya luhansk": "zorya", "polissya zhytomyr": "polissya",
    "fk teplice": "teplice", "fk jablonec": "jablonec", "fk mlada boleslav": "mlada boleslav",
    "fk pardubice": "pardubice", "1 slovacko": "slovacko", "1fc slovacko": "slovacko",
    "1 fc slovacko": "slovacko", "fastav zlin": "zlin", "tescoma zlin": "zlin",
    "fk dukla praha": "dukla praha", "dynamo ceske budejovice": "ceske budejovice",
    "sk dynamo ceske budejovice": "ceske budejovice", "bohemians praha 1905": "bohemians 1905",
    "fk hradec kralove": "hradec kralove", "sk sigma olomouc": "sigma olomouc",
    "fk banik ostrava": "banik ostrava", "fk zbrojovka brno": "zbrojovka brno",
    "sk slovan liberec": "slovan liberec", "fk slovan liberec": "slovan liberec",
    "mfk skalica": "skalica", "mfk zemplin michalovce": "michalovce", "msk zilina": "zilina",
    "fk zeleziarne podbrezova": "podbrezova", "zeleziarne podbrezova": "podbrezova",
    "kfc komarno": "komarno", "mfk ruzomberok": "ruzomberok", "as trencin": "trencin",
    "dac 1904 dunajska streda": "dunajska streda", "dac dunajska streda": "dunajska streda",
    "mfk dukla banska bystrica": "banska bystrica", "dukla banska bystrica": "banska bystrica",
    "vi on zlate moravce": "zlate moravce", "vi on zlate moravce vrable": "zlate moravce",
    "tatran presov": "presov", "tatran liptovsky mikulas": "liptovsky mikulas",
    "nec": "nijmegen", "twente 65": "twente", "fortuna sittard": "for sittard", "pec zwolle": "zwolle",
    "sbv excelsior": "excelsior", "telstar 1963": "telstar", "willem ii tilburg": "willem ii",
    "cambuur leeuwarden": "cambuur", "ado den haag": "den haag", "vitoria": "guimaraes",
    "gd estoril praia": "estoril", "estrela da amadora": "estrela", "cs maritimo": "maritimo",
    "heracles almelo": "heracles", "rkc waalwijk": "waalwijk", "heart of midlothian": "hearts",
    "racing genk": "genk", "rapid vienna": "rapid wien", "sint truidense": "st truiden",
}

_LEAGUE_COUNTRIES = [
    ("England", "ENG", "PL"), ("Spain", "ESP", "PD"), ("Germany", "GER", "BL1"), ("Italy", "ITA", "SA"),
    ("France", "FRA", "FL1"), ("Portugal", "POR", "P1"), ("Netherlands", "NED", "N1"), ("Belgium", "BEL", "B1"),
    ("Turkey", "TUR", "T1"), ("Greece", "GRE", "G1"), ("Austria", "AUT", "AUT"), ("Norway", "NOR", "NOR"),
    ("Czech Republic", "CZE", "CZ1"), ("Slovakia", "SVK", "SK1"), ("Ukraine", "UKR", "UA1"),
    ("Azerbaijan", "AZE", "AZ1"), ("Scotland", "SCO", "SC0"), ("Switzerland", "SUI", "CH1"),
    ("Croatia", "CRO", "HR1"), ("Serbia", "SRB", "RS1"), ("Hungary", "HUN", "HU1"), ("Romania", "ROU", "RO1"),
    ("Poland", "POL", "PO1"), ("Denmark", "DEN", "DK1"), ("Sweden", "SWE", "SE1"), ("Cyprus", "CYP", "CY1"),
    ("Slovenia", "SVN", "SI1"), ("Finland", "FIN", "FI1"), ("Ireland", "IRL", "IE1"),
    ("Northern Ireland", "NIR", "NI1"), ("Iceland", "ISL", "IS1"), ("Wales", "WAL", "WA1"),
    ("Kazakhstan", "KAZ", "KZ1"), ("Bosnia and Herzegovina", "BIH", "BA1"), ("Armenia", "ARM", "AM1"),
    ("Belarus", "BLR", "BY1"), ("Moldova", "MDA", "MD1"), ("Latvia", "LVA", "LV1"),
    ("Lithuania", "LTU", "LT1"), ("Estonia", "EST", "EE1"), ("Albania", "ALB", "AL1"),
    # Keep the UEFA code used by European results when there is no domestic feed.
    ("Andorra", "AND", "AND"), ("Bulgaria", "BUL", "BUL"), ("Faroe Islands", "FRO", "FRO"),
    ("Georgia", "GEO", "GEO"), ("Gibraltar", "GIB", "GIB"), ("Israel", "ISR", "ISR"), ("Kosovo", "KOS", "KOS"),
    ("Liechtenstein", "LIE", "LIE"), ("Luxembourg", "LUX", "LUX"), ("Malta", "MLT", "MLT"),
    ("Montenegro", "MNE", "MNE"), ("North Macedonia", "MKD", "MKD"), ("Russia", "RUS", "RUS"), ("San Marino", "SMR", "SMR"),
]
AREA_LEAGUES = {area: code for area, _, code in _LEAGUE_COUNTRIES}
COUNTRY_LEAGUES = {iso: code for _, iso, code in _LEAGUE_COUNTRIES}
_CANON_TRANS = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "Ae", "ł": "l", "Ł": "L", "ð": "d", "đ": "d", "ə": "e", "ı": "i", "ß": "ss"})


def canonical_team(name):
    normalized = normalize_team(str(name).translate(_CANON_TRANS))
    return ALIASES.get(normalized, normalized)
