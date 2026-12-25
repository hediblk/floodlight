# Floodlight terminology

| Term | Meaning | Avoid |
| --- | --- | --- |
| **Match forecast** | Home/draw/away probabilities plus goal and scoreline estimates for a fixture. | "Prediction" when implying a single picked winner |
| **Season forecast** | Final league-position or tournament-stage probabilities conditional on available data and fitted strengths. | Official table, guaranteed finish |
| **Forecast origin** | Timestamp at which a forecast is made or reconstructed; bounds eligible inputs. | Results cutoff |
| **Results cutoff** | Latest completed-match kickoff included in a forecast (may precede origin). | Forecast origin, refresh time |
| **Club strength rating** | Expected percentage of points against an average European top-flight club on a neutral pitch (0–100). | Title probability, win probability |
| **Forecast history point** | Dated season forecast saved for race charts; a refresh without new results updates the latest point. | — |
| **Weekly ranking snapshot** | Club ratings frozen once weekly (usually Monday) as the movement-arrow baseline; live ranking uses daily ratings. | Current ranking |
| **Rating run** | Club ratings and league averages saved per fresh Champions League fit, dated by `as_of`, for post-match strength diffs. | Weekly ranking snapshot |
| **Ideal XI** | Frozen EA-rated reference lineup maximizing overall within a formation assuming full availability. | Expected or confirmed XI |
| **Ideal XI usage** | Observed starts, subs and minutes for squad players; absence never proves injury, suspension or rest. | — |
| **Retained forecast** | Prior published forecast kept after a failed refresh, preserving its original timestamps. | Fresh or updated forecast |
| **Receipt** | The last forecast the site showed for a match before it started, frozen from then on. | Replay, reconstructed forecast |
| **Player rating** (tennis) | Elo from match results, one overall and one per surface, starting at 1500. | ATP or WTA ranking |
| **Draw** (tennis) | The bracket of a singles tournament, fixed before round one apart from open qualifying places. | A drawn match |
| **Reach chance** (tennis) | Chance that a player gets to a given round, or wins the title, from the draw and the ratings at the forecast origin. | Match win chance |
