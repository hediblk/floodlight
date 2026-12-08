import math


class CalculationUnavailable(ValueError):
    pass


def invert_blend(p, elo, weights):
    if any(value <= 0 for value in (*p, *elo)):
        raise CalculationUnavailable("The saved probabilities are too rounded to reverse the blend.")
    main, elo_weight = weights["main"], weights["elo"]
    total_weight = main + elo_weight
    main, elo_weight = main / total_weight, elo_weight / total_weight
    terms = [math.exp((math.log(value) - elo_weight * math.log(e)) / main)
             for value, e in zip(p, elo)]
    total = sum(terms)
    probs = [value / total for value in terms]
    steps = [
        f"For each outcome, undo Elo's contribution: `q = (p ÷ Elo^{elo_weight:.6f})^(1/{main:.6f})`.",
        f"Normalize the three terms: `[{', '.join(f'{n:.6f}' for n in terms)}] ÷ {total:.6f}`.",
        f"Home, draw and away, as percentages: `{', '.join(f'{n:.1%}' for n in probs)}`.",
    ]
    return probs, steps


def display_gap(goal, elo):
    high, low = sorted((float(f"{100 * p:.1f}") for p in (goal, elo)), reverse=True)
    gap = round(high - low, 1)
    return gap, f"Difference between displayed estimates: `{high:.1f} − {low:.1f} = {gap:.1f}` percentage points."


def score_grid(home, away, rho, max_goals=10):
    if not all(math.isfinite(n) and 0 < n <= 10 for n in (home, away)):
        raise CalculationUnavailable("Use goal estimates above zero and at most ten.")
    corrections = {(0, 0): 1 - home * away * rho, (0, 1): 1 + home * rho,
                   (1, 0): 1 + away * rho, (1, 1): 1 - rho}
    h_mass = [math.exp(-home) * home**g / math.factorial(g) for g in range(max_goals + 1)]
    a_mass = [math.exp(-away) * away**g / math.factorial(g) for g in range(max_goals + 1)]
    # The model clips negative low-score mass.
    return [[h * a * max(corrections.get((i, j), 1), 0.0)
             for j, a in enumerate(a_mass)] for i, h in enumerate(h_mass)]


def outcome_chances(grid):
    shares = [0.0, 0.0, 0.0]
    for i, row in enumerate(grid):
        for j, value in enumerate(row):
            shares[0 if i > j else 1 if i == j else 2] += value
    total = sum(shares)
    return [share / total for share in shares]


def goal_chances(home, away, rho, max_goals):
    probs = outcome_chances(score_grid(home, away, rho, max_goals))
    return probs, [
        f"Build a score grid from `{home:g}` home goals and `{away:g}` away goals.",
        f"Apply the league's low-score correction `ρ = {rho:.6f}` and normalize the grid.",
        f"Sum home wins, draws and away wins: `{', '.join(f'{n:.1%}' for n in probs)}`.",
    ]


def ranks(values):
    return {club: 1 + sum(other > value for other in values.values())
            for club, value in values.items()}


def change(before, after, *, places=False):
    delta = before - after if places else after - before
    return delta, f"Subtract {'current rank from the baseline rank' if places else 'the baseline from the current value'}: `{(before if places else after):g} − {(after if places else before):g} = {delta:.4g}`."
