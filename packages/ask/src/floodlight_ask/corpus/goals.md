# Goals and scorelines

The goal model fits attack and defence strengths with more weight on recent games. It combines strengths fitted to goals and expected goals. The two teams' goal rates are pulled part of the way toward an average match, so the model does not expect extreme totals too often, and each side's goals vary a little less than a Poisson count, with a Dixon–Coles correction for the lowest scores. For the published forecast, the score grid is rescaled to match the final home-win, draw and away-win chances, then adjusted as little as possible so its over 2.5 goals and both-teams-score chances match their saved recalibration. The likeliest scores, predicted score and displayed expected goals all come from this final grid.

Sources: Floodlight Model page, “How it works”, and the repository README, “How it works”.
