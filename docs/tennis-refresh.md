# Tennis refresh

How tennis data gets from ESPN to the site: [tennis.yml](../.github/workflows/tennis.yml), started by the cron Worker, then the shared [deploy workflow](../.github/workflows/deploy.yml). Football's refresh is unchanged, except that its deploy now runs through the same deploy workflow.

## The switch

The repository variable `ENABLE_TENNIS` controls everything:

| Value | Refresh | Site | Files and receipts |
| --- | --- | --- | --- |
| unset | skipped | no tennis files, views off | none |
| `preview` | runs | files ship under `data/tennis/`; views open only with `?tennis=1` | `mode: "rehearsal"` |
| `live` | runs | views open for everyone | `mode: "published"`; the market scorecard counts these receipts |

A receipt keeps the mode its forecast was shown under. A forecast made during the preview therefore never counts as published, even when the match starts after the switch.

## First run

1. Set the variable: `gh variable set ENABLE_TENNIS --body preview`.
2. Start the first refresh: `gh workflow run tennis.yml -f bootstrap=true`. It fetches every ESPN season (ATP since 2010, WTA since 2012) and the pinned mirror, builds `out/tennis-history.json`, then runs a normal refresh and stores the first tennis state. Bootstrap refuses to run once tennis state exists, because it would replace the observation ledger.
3. Deploy the cron Worker: `npx wrangler@4 deploy -c workers/cron/wrangler.jsonc`. Every half hour it reads `tennis/index.json` from the state bucket and dispatches `tennis.yml` when a tournament is due. It dispatches nothing until the first run has stored that index.

To rebuild the rating history later, run `gh workflow run tennis.yml -f rebuild_history=true`. To run only the offline rehearsal and the cadence check, use `-f rehearse=true` (add `-f replay_ao=true` for the 2026 Australian Open replay).

## Each run

| Step | What it does | On failure |
| --- | --- | --- |
| Pull | Unpacks `tennis/latest.tar.gz`: `out/tennis` (the exporter's tree), `out/tennis-observations` (the ledger), `out/tennis-market` and `out/tennis-history.json` | The run stops |
| History | Only with `bootstrap` or `rebuild_history`; see [model evaluation](tennis-model-evaluation.md#rating-history-for-live-forecasts) | The run stops |
| Fetch | ESPN scoreboards from 14 days back to 7 days ahead, with each event's bracket, bypassing the cache. The window never starts before the day after the rating history ends | The run stops; nothing is stored or deployed, and the site keeps its files |
| Record | The [observation ledger](tennis-observations.md) stamps starts and results at the capture time | The run stops |
| Build | `build_tennis_data.py` with the rating history and the frozen calibration, then the validator | A tournament that fails keeps its previous file and timestamp; if all fail, the previous tree stays |
| Market | Once a UTC day: downloads the current season from tennis-data.co.uk and updates the [scorecard](tennis-market.md), which stays in tennis state | Never blocks the run |
| Store | Validates and pushes `tennis/latest.tar.gz`, dated copies `daily/tennis-<day>.tar.gz` (90 days) and `weekly/tennis-<day>.tar.gz` (Mondays, kept), and `tennis/index.json` for the Worker. Only from `main`. Runs after any recorded capture, even when the build failed: observation times can't be fetched again | The deploy doesn't run |
| Deploy | The shared deploy workflow | The site keeps its previous deploy |

## Deploys

Football and tennis share one site, so both call `deploy.yml`, which runs one deploy at a time (concurrency group `site-deploy`). Each deploy takes the lock, then pulls football state and, when tennis is on, tennis state. It validates `out/tennis`, copies it to `site/data/tennis`, and runs the browser checks before deploying. A missing or invalid tennis archive leaves tennis out of that deploy but never blocks football. A newer waiting deploy may replace an older waiting one; it ships the same or newer state.

Football's push excludes `site/data/tennis`, and tennis has its own archive, so neither sport's refresh can overwrite the other's files.

## Cadence

[`workers/cron/tennis.mjs`](../workers/cron/tennis.mjs) checks each half-hour tick against the stored index. In each active tournament's local time, from 08:00 to 23:00, a Slam or 1000 is due every hour and other events every three hours. When nothing is on, one run at 06:00 UTC. Football's 01:00 UTC dispatch is unchanged.

## Stopping

Unset `ENABLE_TENNIS`. Dispatched runs then skip at once, and the next deploy (football's daily one at the latest) drops the tennis files and views. The Worker keeps dispatching skipped runs until its `*/30` trigger is removed and it is redeployed.

## Rehearsal week

The plan asks for trigger-to-start delays and run times from the rehearsal. Take them from the Actions run list (`gh run list -w tennis.yml --json createdAt,startedAt,updatedAt,conclusion`).

| Date | Runs | Median delay to start | Median run time, refresh and deploy | Notes |
| --- | --- | --- | --- | --- |
| Pending: first runs from 4 January 2027 | | | | |
