---
status: accepted
date: 2026-12-10
supersedes: "The daily refresh commits its data to git (site.yml before this record); ADR 0006 on other workflows committing under site/"
---

# Keep refresh data in R2, query it in D1, start the refresh from a Cloudflare cron

Until this record, the daily refresh committed its data to `main`: 2,160 files and 47 MB under `site/data`, `data/odds`, `data/results`, `data/players/rosters` and `data/players/baselines`. Each refresh added 35 to 118 changed files, bot commits raced with merges, and the packed repository grew to 56 MiB. GitHub's `schedule` trigger was also unreliable. Over the 30 scheduled runs to 10 December 2026, the 01:17 UTC run started between 41 minutes and 21 hours late, and 3 December never ran.

## Decision

- **R2 is the store of record for these files.** They live as one archive, `latest.tar.gz`, in the bucket `floodlight-state`, with a dated copy each run at `daily/YYYY-MM-DD.tar.gz`. A lifecycle rule deletes dailies after 90 days. Monday's copy is also written to `weekly/` and kept indefinitely. The archive is public at `https://state.floodlightstats.com/latest.tar.gz`, because everything in it was already public in git.
- **[scripts/state.sh](../../scripts/state.sh) moves the data.** `pull` downloads and unpacks the archive with `curl` and needs no token. `push` uploads it and needs a token with R2 edit rights. `d1` loads the query tables.
- **D1 is a query copy, not a store of record.** The database `floodlight` has five tables, all prefixed `football_`: receipts, odds quotes, European results, history and rating runs ([schema](../../migrations/0001_football.sql)). [scripts/d1_sql.py](../../scripts/d1_sql.py) builds them from the files the pipeline already writes. Exporters and model code are unchanged. Loads are idempotent: append-only sources use `ON CONFLICT DO NOTHING`, and receipts and history points upsert only when a value changed. To rebuild D1 from the archive, run `scripts/state.sh pull && scripts/state.sh d1`. Tennis gets `tennis_` tables in later migrations.
- **The refresh job** in [site.yml](../../.github/workflows/site.yml) pulls the archive, archives odds and results, and runs the forecasts. It then validates `site/data` and pushes to R2. The push runs even when forecasts fail, just as the old commit step did, because archived odds and results can't be fetched again later. It never runs when the pull failed. The D1 load comes next, and a failed load doesn't block the deploy. The build job pulls the archive and validates, stamps, checks and deploys it. R2 is written before the deploy, so a failed deploy never leaves the live site ahead of stored state. A failed competition still keeps its previous files and timestamps.
- **A Cloudflare cron starts the refresh.** The Worker `floodlight-cron` ([workers/cron](../../workers/cron/)) calls GitHub's `workflow_dispatch` for `site.yml` at 01:00 UTC with a fine-grained token, `GITHUB_TOKEN`, stored as a Worker secret. The token has Actions read and write on this repository only. The `schedule` trigger stays at 01:17 UTC as a free fallback, since GitHub delays runs scheduled at :00. It is commented out from 11 December 2026 while the Worker is tried alone. A duplicate run is harmless: `archive_odds.py` skips a competition already archived that day, and the `site` concurrency group serialises runs.
- **Git stops tracking the moved paths** through `.gitignore`. Git history before 10 December 2026 remains the archive of everything published until then. The two archive READMEs stay in git.

## Consequences

- Every reader of these paths needs a pull first. CI's `site.yml`, `site-check.yml`, `data-check.yml` and `model.yml` pull before reading, and local development runs `scripts/state.sh pull` after cloning.
- PR checks validate the latest published data, not data in the PR. A PR that changes an exporter and the schema together can't regenerate published data in the PR. Make such schema changes backward compatible, then let the next refresh write the new fields.
- Hand-edited files under `site/data`, such as `crests.json`, now change through a push to R2, not a PR. That needs the R2 token, so in practice it means a refresh run.
- Audit trail: git no longer proves that a receipt or quote wasn't edited later. The dated R2 copies do that job, with 90 days of dailies and weekly copies kept indefinitely. Receipts and odds stay append-only in code.
- GitHub holds the repository secret `CLOUDFLARE_STATE_TOKEN`, a user API token with R2 edit and D1 edit rights. `CLOUDFLARE_API_TOKEN` still deploys the site.
- D1's free plan allows 100,000 rows written a day. The first load wrote 46,808 rows. Replaying the last 14 refreshes gave 144 to 2,044 changed rows a run, median about 1,850. Most of those are receipts for unplayed fixtures, which every run regenerates.
- The archive was 5.8 MB at the move and grows as odds and history accumulate. At that size, R2 holds about 0.5 GB of dailies plus 0.3 GB of weeklies a year, inside the 10 GB free tier.
- GitHub disables `schedule` triggers after 60 days without repository activity. That's now possible because bot commits have stopped. The dispatch path isn't affected.
