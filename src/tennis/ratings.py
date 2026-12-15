from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

SURFACES = ("hard", "clay", "grass")
LOG_SCALE = math.log(10) / 400
PLAYED = {"completed", "retired"}
FORMATS = ("atp3", "atp5", "wta3")


def utc(value: str | datetime) -> datetime:
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(dt, datetime) or dt.utcoffset() is None:
        raise ValueError(f"Expected an offset-aware time, got {value!r}")
    return dt.astimezone(UTC)


def canonical_surface(surface: str) -> str:
    if surface in ("carpet", "indoor"):
        return "hard"
    if surface not in SURFACES:
        raise ValueError(f"Unknown surface: {surface!r}")
    return surface


def match_format(a: str, b: str, best_of: int) -> str:
    if not isinstance(a, str) or not isinstance(b, str):
        raise ValueError("Missing player IDs")
    tour, sep, player = a.partition(":")
    if not sep or not player or not b.startswith(tour + ":") or not b.split(":", 1)[1] or a == b:
        raise ValueError("Expected two distinct player IDs on the same tour")
    key = f"{tour}{best_of}"
    if key not in FORMATS:
        raise ValueError(f"Unknown match format: {key}")
    return key


def logistic(x: float) -> float:
    z = math.exp(-abs(x))
    return 1 / (1 + z) if x >= 0 else z / (1 + z)


def digest(data) -> str:
    payload = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class Parameters:
    k: float = 250.0
    start: float = 1500.0
    qualifying_start: float = 1500.0
    surface_weight: float = 0.5
    update_retirements: bool = True
    use_challengers: bool = False

    def __post_init__(self):
        if not all(math.isfinite(v) and v > 0 for v in (self.k, self.start, self.qualifying_start)):
            raise ValueError("Invalid K or initial ratings")
        if not 0 <= self.surface_weight <= 1:
            raise ValueError("surface_weight must be in [0, 1]")


@dataclass(frozen=True)
class Calibration:
    parameters: Parameters
    slopes: dict[str, float]
    sample_sizes: dict[str, int]
    training_sha256: str
    ranking_slopes: dict[str, float]

    def __post_init__(self):
        if (set(self.slopes) != set(FORMATS) or set(self.sample_sizes) != set(FORMATS)
                or any(n < 1 for n in self.sample_sizes.values())
                or any(not math.isfinite(x) or x <= 0
                       for x in [*self.slopes.values(), *self.ranking_slopes.values()])):
            raise ValueError("Invalid calibration parameters or missing format")

    @property
    def model_id(self):
        return "tennis-v1-" + digest(asdict(self))[:12]

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text())
        version = data.pop("id")
        if data.pop("training_years") != [2012, 2019]:
            raise ValueError("Unexpected calibration window")
        data["parameters"] = Parameters(**data["parameters"])
        model = cls(**data)
        if version != model.model_id:
            raise ValueError("Calibration fingerprint mismatch")
        return model

    def save(self, path):
        data = {"id": self.model_id, "training_years": [2012, 2019], **asdict(self)}
        with Path(path).open("x") as file:
            file.write(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n")


class Ratings:
    def __init__(self, calibration: Calibration | None = None, *, parameters: Parameters | None = None):
        if parameters and calibration:
            raise ValueError("A fitted calibration owns its rating parameters")
        self.config = calibration.parameters if calibration else parameters or Parameters()
        self.model_id = calibration.model_id if calibration else "elo-unfitted-v1"
        self.slopes = dict(calibration.slopes) if calibration else dict.fromkeys(FORMATS, 1.0)
        self._players = {}
        self._seen = set()

    def _initial(self, player, qualifying):
        start = self.config.qualifying_start if qualifying else self.config.start
        return {"id": player, "tour": player.split(":")[0], "n": 0, "last_match": None,
                **dict.fromkeys(("overall", *SURFACES), start)}

    def rows(self):
        return [self._players[p].copy() for p in sorted(self._players)]

    def features(self, a, b, surface, best_of, *, qualifying=False):
        key = match_format(a, b, best_of)
        surface = canonical_surface(surface)
        left = self._players.get(a) or self._initial(a, qualifying)
        right = self._players.get(b) or self._initial(b, qualifying)
        overall = (left["overall"] - right["overall"]) * LOG_SCALE
        specific = (left[surface] - right[surface]) * LOG_SCALE
        w = self.config.surface_weight
        blend = (1 - w) * overall + w * specific
        return overall, specific, blend, self.slopes[key] * blend, min(left["n"], right["n"])

    def probability(self, a, b, surface, best_of, *, qualifying=False):
        return logistic(self.features(a, b, surface, best_of, qualifying=qualifying)[3])

    def _update(self, row, scheduled):
        if row["status"] == "retired" and not self.config.update_retirements:
            return
        if row.get("level") == "challenger" and not self.config.use_challengers:
            return
        a, b = row["player_ids"]
        if a == b or row["winner_id"] not in (a, b):
            raise ValueError(f"Invalid result: {row['id']}")
        surface = canonical_surface(row["surface"])
        match_format(a, b, row["best_of"])
        if row["id"] in self._seen:
            raise ValueError(f"Duplicate result: {row['id']}")
        self._seen.add(row["id"])
        left, right = [self._players.setdefault(p, self._initial(p, row.get("qualifying")))
                       for p in (a, b)]
        for axis in ("overall", surface):
            error = int(a == row["winner_id"]) - logistic((left[axis] - right[axis]) * LOG_SCALE)
            for player, delta in ((left, error), (right, -error)):
                previous = player["n"] if axis == "overall" else player.get("n_" + axis, 0)
                player[axis] += (self.config.k / (previous + 5) ** 0.4) * delta
        for player in (left, right):
            player["n"] += 1
            count = "n_" + surface
            player[count] = player.get(count, 0) + 1
            player["last_match"] = max(player["last_match"] or "", scheduled.date().isoformat())

    def fit(self, matches, *, as_of: str | datetime, live: bool = True):
        origin = utc(as_of)
        eligible = []
        for row in matches:
            if row["status"] not in PLAYED or not row.get("scheduled_at"):
                continue
            scheduled = utc(row["scheduled_at"])
            if scheduled >= origin:
                continue
            if live:
                if not row.get("final_seen_at"):
                    continue
                seen = utc(row["final_seen_at"])
                if seen >= origin or seen < scheduled:
                    continue
            elif scheduled.date() >= origin.date():
                continue
            eligible.append((scheduled, row))
        for scheduled, row in sorted(eligible, key=lambda item: (item[0], item[1]["id"])):
            self._update(row, scheduled)
        return self
