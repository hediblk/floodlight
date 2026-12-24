# Tennis refresh

The cron Worker starts the [tennis workflow](../.github/workflows/tennis.yml) when a tournament is due. It fetches ESPN data, stores the updated forecasts and calls the [deploy workflow](../.github/workflows/deploy.yml) shared with football.

## The switch

The repository variable `ENABLE_TENNIS` controls the refreshing tennis views (it does not control the static design demo):

| Value | Refresh | Site | Files and receipts |
| --- | --- | --- | --- |
| unset | skipped | no tennis files, views off | none |
| `preview` | runs | files ship under `data/tennis/`; views open only with `?tennis=1` | `mode: "rehearsal"` |
| `live` | runs | views open for everyone | `mode: "published"`; the market scorecard counts these receipts |

Tennis is not in the default navigation while off. Open `/?tennis=demo#tennis` to see a static, clearly labeled design demo. It does not fetch live data, use the state bucket, or start the cron Worker. The `preview` query link is unlisted, not private.

A published receipt must reference a forecast in the exact tree acknowledged after a successful live deployment, with acknowledgment before the scheduled and observed start. A staged or preview forecast alone never counts. If acknowledgment fails, keep the last acknowledged tree; undercount rather than call an unpublished forecast public.

## First run

Before creating state, rehearse locally against [rating history through 2026](tennis-model-evaluation.md#rating-history-for-live-forecasts):

```sh
python scripts/rehearse_tennis_bootstrap.py --history out/tennis-history.json --fetch
```

This uses the refresh's UTC date window on both tours, observes the capture, builds with the frozen calibration, validates, then packs and restores the archive into a second empty directory and compares the JSON files. All writes are temporary. Replace `--fetch` with `--capture path/to/raw-ingest.json` for an offline check. Neither path checks R2, deploys, nor creates real publication receipts.

A calendar listing alone is not enough. Wait for at least one valid singles pairing with two named players after the rating history; placeholders cannot populate the first index. A missing bracket can still leave usable scoreboard data. A successful archive rehearsal does **not** mean Auckland has a draw or that title odds are ready. Run the hosted bootstrap only after the local check succeeds on fresh data.

1. Set the variable: `gh variable set ENABLE_TENNIS --body preview`.
2. Start the first refresh: `gh workflow run tennis.yml -f bootstrap=true`. It fetches every ESPN season (ATP since 2010, WTA since 2012) and the pinned mirror, builds `out/tennis-history.json`, then runs a normal refresh and stores the first tennis state. Bootstrap requires an explicit HTTP 404 for the current state archive. A redirect, timeout, access problem or existing archive aborts rather than risking the observation ledger.
3. Deploy the cron Worker: `npx wrangler@4 deploy -c workers/cron/wrangler.jsonc`. Every half hour it reads `tennis/index.json` from the state bucket and dispatches `tennis.yml` when a tournament is due. It dispatches nothing until the first run has stored that index.

To rebuild the rating history later, run `gh workflow run tennis.yml -f rebuild_history=true`. To run only the offline rehearsal and the cadence check, use `-f rehearse=true` (add `-f replay_ao=true` for the 2026 Australian Open replay). Rehearsals have a separate queue so they can run during a refresh.

## Each run

The refresh uses Python 3.12 with `PYTHONPATH=src` and the standard library. History rebuilds download the pinned mirror while ESPN season requests run at their usual pace. The workflow records capture and forecast times in UTC with microsecond precision. The exporter requires the capture to precede the forecast.

| Step | What it does | On failure |
| --- | --- | --- |
| Pull | Unpacks `tennis/latest.tar.gz`: `out/tennis` (the exporter's tree), `out/tennis-observations` (the ledger) and `out/tennis-history.json` | The run stops |
| History | Only with `bootstrap` or `rebuild_history`; see [model evaluation](tennis-model-evaluation.md#rating-history-for-live-forecasts) | The run stops |
| Fetch | ESPN scoreboards from 14 days back to 7 days ahead, with each event's bracket, bypassing the cache. The window never starts before the day after the rating history ends | The run stops; nothing is stored or deployed, and the site keeps its files |
| Record | The [observation ledger](tennis-observations.md) stamps starts and results at the capture time | The run stops |
| Build | `build_tennis_data.py` with the rating history and the frozen calibration, then the validator | A tournament that fails keeps its previous file and timestamp; if all fail, the previous tree stays |
| Market | Manual, private use only for now; the refresh neither downloads market workbooks nor adds them to public storage. See the [scorecard CLI](tennis-market.md) | No impact on the run |
| Store | After a recorded capture on `main`, push the validated state to `tennis/latest.tar.gz`, `daily/tennis-<day>.tar.gz` (90 days), `weekly/tennis-<day>.tar.gz` (Mondays, kept) and `tennis/index.json` for the Worker. If the build failed, validate the retained export first so the ledger keeps the capture | The deploy doesn't run |
| Deploy | The shared deploy workflow; only after a successful main/live deploy, acknowledge the served tennis tree in `tennis/published.tar.gz` with UTC deployment completion time | Keep the last acknowledged tree; do not infer publication from staged state |

## Deploys

After a flag change, `gh workflow run site.yml --ref main -f deploy_only=true` redeploys both sports from stored data without fetching scores or rebuilding forecasts. A live tennis deploy still requires a published snapshot with valid publication proof.

Football and tennis share one site, so both call `deploy.yml`, which runs one deploy at a time (concurrency group `site-deploy`). Each deploy takes the lock, then pulls football state and, when tennis is on, tennis state. It validates `out/tennis`, copies it to `site/data/tennis`, and runs the browser checks before deploying. In live mode, a missing or invalid tennis archive falls back to the last acknowledged deployment (`tennis/published.tar.gz`) if it still validates. The workflow logs a warning, keeps its original timestamps and skips acknowledgment; the old export never replaces the observation ledger. Without a valid fallback, or in preview with no valid archive, the deploy omits tennis files rather than blocking football. A newer waiting deploy may replace an older waiting one; it ships the same or newer state.

Football's push excludes `site/data/tennis`, and tennis has its own archive, so neither sport's refresh can overwrite the other's files.

## Cadence

[`workers/cron/tennis.mjs`](../workers/cron/tennis.mjs) checks each half-hour tick against the stored index. In each active tournament's local time, from 08:00 to 23:00, a Slam or 1000 is due every hour and other events every three hours. When nothing is on, one run at 06:00 UTC. Football's 01:00 UTC dispatch is unchanged.

ESPN can list both ASB Classic tours from Jan 4, after women's qualifying starts. Once the first index exists, the Worker also polls on the [2027 Auckland qualifying weekends](https://www.asbclassic.co.nz/en/information/frequently-asked-questions) (Jan 2–3 WTA, Jan 9–10 ATP), even if the index omits Auckland. The first 08:00 local tick is **Jan 1 at 19:00 UTC**. These windows do not bootstrap missing state, set match times or guarantee ESPN coverage. Rehearse offline with `node --test workers/cron/tennis.test.mjs`.

## Stopping

Unset `ENABLE_TENNIS`. Dispatched runs then skip at once, and the next deploy (football's daily one at the latest) drops the tennis files and views. The Worker keeps dispatching skipped runs until its `*/30` trigger is removed and it is redeployed.

## Rehearsal week

Check Auckland WTA qualifying before the first scheduled Jan 2 local match and again after positive start evidence; use the published order of play. Jan 4 is the main-draw rehearsal, not the opening qualifying capture. Test Auckland ATP separately (Jan 9–10 qualifying). Treat Jan 14 in Melbourne as the Australian Open feed verification window; if either bracket lags, continue checking scoreboard match receipts and defer title odds.

The plan asks for trigger-to-start delays and run times from the rehearsal. Take them from the Actions run list (`gh run list -w tennis.yml --json createdAt,startedAt,updatedAt,conclusion`).

| Date | Runs | Median delay to start | Median run time, refresh and deploy | Notes |
| --- | --- | --- | --- | --- |
| Pending: first runs from 4 January 2027 | | | | |
