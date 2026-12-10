import html

from standing_prediction.squads import name_score


def aliases(player):
    ea = player.get("ea") or {}
    verified = (player.get("identity_override") or {}).get("aliases", [])
    return [player["name"], ea.get("name", ""), ea.get("common_name", ""), *verified]


def identify_appearance(name, players):
    name = html.unescape(name)  # Understat names arrive HTML-escaped (N&#039;Guessan)
    candidates = [(name_score(name, aliases(player), appearance=True), player["id"]) for player in players]
    candidates = [(score, pid) for score, pid in candidates if score is not None]
    if not candidates:
        return None
    best = min(score for score, _ in candidates)
    found = {pid for score, pid in candidates if score == best}
    return next(iter(found)) if len(found) == 1 else None
