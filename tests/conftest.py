import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

from standing_prediction.dixon_coles import DixonColesModel

ROOT = Path(__file__).resolve().parents[1]
TEAMS = ["Alpha", "Bravo", "Charlie", "Delta"]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def round_robin(start, *, teams=TEAMS, seasons=1, seed=0, status="FINISHED", step_days=3, with_xg=False):
    rng = np.random.default_rng(seed)
    rows, day = [], pd.Timestamp(start, tz="UTC")
    for _ in range(seasons):
        for home in teams:
            for away in teams:
                if home != away:
                    gap = teams.index(away) - teams.index(home)
                    rows.append({"utcDate": day, "status": status, "homeTeam": home, "awayTeam": away,
                                 "homeGoals": int(rng.poisson(1.4 + 0.2 * gap)),
                                 "awayGoals": int(rng.poisson(1.1 - 0.1 * gap))})
                    day += pd.Timedelta(days=step_days)
    out = pd.DataFrame(rows)
    if with_xg:
        out["home_xg"] = out["homeGoals"] * 0.8 + 0.3
        out["away_xg"] = out["awayGoals"] * 0.8 + 0.3
    return out


def dc_model(attack, defense, *, teams=None, intercept=0.3, home_advantage=0.25, rho=-0.05):
    teams = tuple(teams or (f"T{i}" for i in range(len(attack))))
    return DixonColesModel(teams=teams, team_index={t: i for i, t in enumerate(teams)},
                           intercept=intercept, home_advantage=home_advantage,
                           attack=np.array(attack, float), defense=np.array(defense, float),
                           rho=rho, xi=0.003, fitted_at=pd.Timestamp("2026-01-01"))
