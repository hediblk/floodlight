# Expansion review, 2 December 2026

Evidence behind the [consolidated plan](README.md). The plan records the agreed coverage, refresh cadence, interface and release sequence.

## What looks feasible

| Deliverable | Assessment | Evidence still needed |
| --- | --- | --- |
| Historical match probabilities | Several focused days for a first replay is plausible once match identities, rounds and statuses are usable. Fit overall Elo first, then test whether surface history improves predictions on the same matches. | Audit both tours. Freeze the model choice before scoring a later period. Report calibration, log loss and coverage per tour. |
| Daily public match forecasts | One forecast per tournament day is plausible with a verified free source for draws, results and the order of play. | Follow upcoming pairings through schedule changes, replacements and results. Verify timely coverage, repeatable free access and permitted use of the fields the site would expose. |
| Tournament progression and title chances | A fixed singles draw can be calculated from pairwise win probabilities. The draw history is the extra dependency. | Obtain official draw snapshots, preserve the time of changes and decide how to represent unfilled slots and withdrawals. |

## What changed since October

- I read the 2025 Valuebetennis CSV. Its 80,412 rows had 80,412 distinct match IDs, with 45,643 ATP and 34,769 WTA rows across levels. This measures file contents. It does not establish main-draw completeness. The publisher lists six seasons under CC BY 4.0 and includes only settled matches it imported. The file includes player IDs, dates, surfaces, rounds and scores. It lacks an explicit status column, fixture first-seen time and result availability time. Some scores contain retirement markers. Check these against an independent event record before defining the training sample. [Dataset and field definitions](https://www.valuebetennis.com/en/donnees.htm)
- For Doha 2026, the WTA publishes a singles draw PDF with bracket slots, byes and a release timestamp, plus a separate dated order-of-play PDF. These are the first sources to try for Doha in 2027. [Main draw PDF](https://wtafiles.wtatennis.com/pdf/draws/2026/1003/MDS.pdf) · [Order of play PDF](https://wtafiles.wtatennis.com/pdf/draws/2026/1003/OP.pdf)
- Indian Wells also offers a PDF on both its draw and order-of-play pages. Its schedule page includes completed match results. These examples establish publication formats. The delay between a late change on court and its appearance online still needs checking during an event. [Official draw](https://bnpparibasopen.com/scores/draws/2026) · [Order of play and results](https://bnpparibasopen.com/order-of-play/2026)
- Tennis API documents upcoming pairings and a link to live records. Drawn pairings can have an unknown start time. A documented route makes a trial practical. We still need to observe an event end to end. [Upcoming matches](https://docs.tennis-api.com/upcoming-and-predictions) · [Fixture identities and missing times](https://docs.tennis-api.com/fixtures)
- TennisData.App expressly permits model training and original analytical outputs from lawfully obtained data. It directs systematic automated access through its official API and restricts public hosting of underlying data. Review those terms against the intended site output if selected. [Provider terms, sections 18–20](https://tennisdata.app/terms/)
- Floodlight now runs model tests in CI and validates published JSON before deployment. A tennis exporter can follow the existing site contract pattern. [Model workflow](../.github/workflows/model.yml) · [Site workflow](../.github/workflows/site.yml) · [Site data contract](../docs/site-data-contract.md)
