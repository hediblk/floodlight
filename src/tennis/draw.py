from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from math import fsum, isclose, isfinite

Slot = str | Mapping[str, float] | None
Chance = Callable[[str, str], float]


def _entry(slot: Slot) -> dict[str, float]:
    if slot is None:  # An explicit bye, never an unknown player.
        return {}
    if not isinstance(slot, (Mapping, str)):
        raise ValueError("Unresolved entrant")
    entry = {slot: 1.0} if isinstance(slot, str) else dict(slot)
    if (not all(isinstance(k, str) and k and isinstance(v, (int, float))
                and isfinite(v) and 0 < v <= 1 for k, v in entry.items())
            or not isclose(fsum(entry.values()), 1.0, rel_tol=0, abs_tol=1e-10)):
        raise ValueError("A qualifier slot must be a probability distribution")
    return entry


def _play(left, right, chance, winner):
    if winner is not None:
        if winner not in left and winner not in right:
            raise ValueError(f"Winner {winner} cannot come from this section")
        if len(left) > 1 or len(right) > 1:
            raise ValueError("Resolve earlier matches before entering their winner")
        return {winner: 1.0}
    if not left or not right:
        return left or right
    probabilities = defaultdict(float)
    for a, pa in left.items():
        for b, pb in right.items():
            p = chance(a, b)
            if not 0 <= p <= 1:
                raise ValueError("Match probabilities must be finite and in [0, 1]")
            probabilities[a] += pa * pb * p
            probabilities[b] += pa * pb * (1 - p)
    if not isclose(fsum(probabilities.values()), 1.0, rel_tol=0, abs_tol=1e-10):
        raise ValueError("Draw section lost probability mass")
    return {player: p for player, p in probabilities.items() if p > 0}


def forecast_draw(slots: Sequence[Slot], chance: Chance,
                  winners: Mapping[tuple[int, int], str] | None = None) -> dict[str, list[float]]:
    size = len(slots)
    if size < 2 or size & (size - 1):
        raise ValueError("Supply the complete power-of-two bracket including explicit byes")
    rounds = size.bit_length() - 1
    remaining = dict(winners or {})
    if any(not isinstance(w, str) or not w for w in remaining.values()):
        raise ValueError("An observed winner needs a player ID")
    sections = [_entry(slot) for slot in slots]
    if any(not left and not right for left, right in zip(sections[::2], sections[1::2])):
        raise ValueError("Both first-round seats are empty")
    reach = {}
    for section in sections:
        for player in section:
            if player in reach:
                raise ValueError(f"Player {player} appears in two draw slots")
            reach[player] = [0.0] * rounds
    for r in range(1, rounds + 1):
        next_round = []
        for i in range(0, len(sections), 2):
            result = _play(sections[i], sections[i + 1], chance, remaining.pop((r, i // 2), None))
            for player, p in result.items():
                reach[player][r - 1] = p
            next_round.append(result)
        sections = next_round
    if remaining:
        raise ValueError("Result outside the draw")
    return reach
