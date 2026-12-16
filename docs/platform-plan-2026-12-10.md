# Platform plan, 10 December 2026

This plan moves Floodlight off GitHub Pages, Render and Supabase and onto Cloudflare, stops the daily refresh from committing data to git, and makes refresh timing reliable. All of that has to be in place before tennis, which refreshes several times a day during big tournaments. There are four tasks, each sized for one or a few agent sessions and its own PR.

Nothing here changes forecasts, `calibrated_weights.json` or the published data contract. The same JSON files reach the same site. What changes is where they are stored between runs, who triggers the run and who serves the result.

## Before the migration

| Part | Starting point | Problem |
| --- | --- | --- |
| Site hosting | GitHub Pages at `hediblk.github.io/floodlight` | No custom domain, no header control |
| Refresh trigger | GitHub `schedule` at 01:17 UTC | Over the 30 runs from 10 November to 10 December, one started within the hour (41 minutes late). Most started 6 to 10 hours late, the worst about 21 hours late, and 3 December never ran. |
| Data between runs | Committed to git by the refresh job | Each refresh commits 35 to 118 files. The packed repository is 56 MiB after 73 bot commits. Bot commits race with merges. |
| Ask service | Render free tier, Python and FastAPI | 30 to 60 second cold starts |
| Ask storage and sign-in | Supabase Postgres (three tables) and Supabase email codes | One more vendor for a small invited group |
| Analytics | PostHog for Ask's LLM traces only | No site analytics |

The refresh job itself is fine: about 10 minutes a run, and 29 of the last 30 runs succeeded.

## Target

| Part | Target |
| --- | --- |
| Domain | `floodlightstats.com`, at Cloudflare Registrar ($10.46 a year). Neutral about the sport, because of tennis. |
| Site | An assets-only Cloudflare Worker, deployed from GitHub Actions after validation and browser checks ([ADR 0006](adr/0006-cloudflare-hosting.md)) |
| Data between runs | One archive in Cloudflare R2, with a query copy in D1 (managed SQLite) |
| Refresh trigger | A Cloudflare Worker cron trigger that calls GitHub's `workflow_dispatch` API. The job still runs on GitHub Actions, which is free for a public repository. |
| Ask | Render's free tier, as now, with chats in D1 ([ADR 0009](adr/0009-ask-chats-in-d1.md)). The Worker port is parked. |
| Sign-in | Clerk, invite-only |
| Analytics | PostHog for the site and Ask, in the existing EU project |

Vendors after the move: Cloudflare, GitHub, Clerk, OpenAI, PostHog and Render, for Ask only. Supabase goes.

**Costs.** The domain costs $10.46 a year. Workers Paid at $5 a month is not needed while Ask stays on Render (see Task 3). D1, Clerk's free tier and PostHog's free tier cover the expected usage. The OpenAI project keeps its $10 monthly limit.

## Order and blockers

1. **Task 1, domain and hosting** is live on Cloudflare ([PR #117](https://github.com/hediblk/floodlight/pull/117)).
2. **Task 2, data state and scheduling**, and **Task 3, Ask's chats in D1**, can run in parallel once the Cloudflare account exists. They share one D1 database.
3. **Task 4, tennis**, builds on both. Its data-source research can start now.

| Blocker | Blocks | Who |
| --- | --- | --- |
| Turn on Workers Paid | Tennis's file count, and the parked Ask Worker port | User |
| A fine-grained GitHub token that can trigger Actions on this repository | Task 2's cron trigger | User |
| A Clerk application | Task 3 | User |

## Task 1: domain and hosting

**Status:** The domain is registered and the site is live on Cloudflare. The first deployment used a validated, stamped build. The GitHub repository has both Cloudflare deployment secrets.

The PR replaces the GitHub Pages deploy with `wrangler deploy` after validation, asset stamping and the browser check. It adds a one-off workflow that redirects old Pages links, including hash routes, to the new domain. It adds PostHog web analytics on the live domain only, with no cookies, and moves the share cards, Ask's default origin and the docs to the new domain. ADR 0006 records the decision and the deploy triggers. Pushes to `main` deploy only when they touch `site/**`, `wrangler.jsonc` or the site workflow, so posting workflows and other merges never redeploy the site.

The [cutover procedure](adr/0006-cloudflare-hosting.md#cutover) covers the first GitHub Actions deploy, Ask's hosted settings and the legacy Pages redirect.

**Out of scope:** custom PostHog events, `identify` for Ask users, linking site sessions to LLM traces, and refresh-pipeline events. These come in a later telemetry task.

## Task 2: data state in R2 and D1, and reliable scheduling

Decided after a review on 10 December 2026, and recorded in [ADR 0007](adr/0007-r2-state-and-cron-dispatch.md). It replaces the earlier idea of one D1 table holding every file.

### Storage

- **R2 is the store of record for files.** The 2,160 files the refresh used to commit, 47 MB or 5.8 MB compressed, live as one archive, `latest.tar.gz`, in the bucket `floodlight-state`. A dated copy goes to `daily/YYYY-MM-DD.tar.gz` and is kept for 90 days, and Monday's copy also goes to `weekly/`, kept indefinitely. The archive is public at `https://state.floodlightstats.com/latest.tar.gz`, so PR checks and local development download it with `curl` and need no token.
- **`scripts/state.sh pull|push|d1`** is the one script for both directions and for the D1 load.
- **D1 is a query copy.** The database `floodlight` (western Europe) holds `football_receipts`, `football_odds_quotes`, `football_european_results`, `football_history` and `football_rating_runs`, loaded by `scripts/d1_sql.py` from the files the pipeline already writes. Exporters and model code are unchanged. To rebuild D1 from the archive, run `scripts/state.sh pull && scripts/state.sh d1`. Tennis adds `tennis_` tables through later migrations, and Task 3's Ask tables use `ask_`.
- **Git** stops tracking the moved paths. Its history before the move stays as the archive of everything published until then.

### Refresh order

1. Pull the archive.
2. Archive odds and results, then run the forecasts. These steps are unchanged, so retained data and timestamps on a failed competition, receipts, history appends and odds appends all behave as before.
3. Validate `site/data` and push to R2, even when forecasts failed, but never when the pull failed.
4. Load D1. A failure here doesn't block the deploy.
5. The build job pulls the archive, validates, stamps, runs the browser check and deploys.

### Scheduling

The Worker `floodlight-cron` calls `workflow_dispatch` for `site.yml` at 01:00 UTC with a fine-grained token, stored as a Worker secret. The GitHub `schedule` stays at 01:17 UTC as a free fallback (paused from 11 December 2026 to try the Worker alone), and a duplicate run is harmless. Measure the delay between trigger and start for two weeks after the switch, and record it here. Give each sport its own workflow and concurrency group, so tennis never waits behind football.

### Measured at the switch

| Check | Result |
| --- | --- |
| Pulled archive against `origin/main` | Byte-identical, 2,160 files |
| First D1 load | 46,808 rows written: 1,572 receipts, 6,637 odds quotes, 504 European results, 30,900 history points, 7,185 rating-run rows |
| No-change reload | 0 rows written |
| First CI refresh, run from the branch | 1,314 rows written, about 1,100 of them regenerated receipts for unplayed fixtures |
| Daily changes, replaying 14 refreshes | 144 to 2,044 rows, median about 1,850; D1's free plan allows 100,000 a day |

## Task 3: Ask on Render with chats in D1

**Status, 11 December 2026:** Ask stays a FastAPI app on Render's free tier. Its chats moved from Supabase to the D1 database `floodlight`, which it calls over Cloudflare's HTTP API ([ADR 0009](adr/0009-ask-chats-in-d1.md)). The Worker port below is parked, for three reasons:

- Render's free tier costs nothing now, while the port needs Workers Paid at $5 a month.
- Cold starts are acceptable for an invite-only group.
- Parking it saves about five days of porting work.

Revisit the port if Ask goes public or Render's free tier changes. The rest of this section is the original Worker plan, kept for that case.

Ask now supports [read-only football queries](../packages/ask/README.md#football-archive) over the D1 HTTP API. Enabling them on Render requires a separate D1 Read token.


Ask is about 1,750 lines of Python: FastAPI, the OpenAI Agents SDK, PostHog tracing, three Postgres tables (conversations, turns and agent sessions) and Supabase email-code sign-in called from `site/assets/ask-client.js`. It reads the published JSON and `calibrated_weights.json`.

### Target

A Worker on `floodlightstats.com/api/ask`:

- **No CORS.** The site and the API share an origin, so `ASK_ALLOWED_ORIGINS` goes.
- **No HTTP hop for data.** The Worker reads the site's JSON through its static-assets binding, and `calibrated_weights.json` ships with it.
- **Chats in D1** through the native binding.
- **No cold starts** of Render's size.

### Steps

1. **Spike, about half a day: does the current Python run in a Python Worker?**
   - Install with `pywrangler` and run one turn with one tool against the published JSON.
   - The risks are compiled dependencies (`jiter`, `pydantic-core`) and PostHog's background thread. Workers have no threads, so PostHog would need its synchronous mode.
   - Pass: the imports work, a turn completes, its trace reaches PostHog, and CPU time fits Workers Paid's limits.
   - On a pass, keep Python. On a fail, port to TypeScript with OpenAI's JS Agents SDK, which supports Workers. Wrangler compiles TypeScript itself, so the site gains no build step. The last resort is Cloudflare Containers running the current app unchanged, which keeps short cold starts.
2. **Storage.** Recreate the three tables in D1 with an `ask_` prefix. `jsonb` columns become text holding JSON. The daily turn limit currently takes a Postgres advisory lock. D1 applies writes one at a time per database, so one conditional `INSERT ... SELECT ... WHERE (count) < limit` does the same job. User IDs are Clerk strings, already `text` in Postgres.
3. **Clerk.** Done ahead of the port, on 11 December 2026 ([ADR 0008](adr/0008-clerk-sign-in.md)).
   - The application "Floodlight" is invite-only with email codes. Its production instance runs on `clerk.floodlightstats.com`, and its DNS records are in Cloudflare.
   - The site loads Clerk's browser script from a script tag, and the Python service on Render checks Clerk tokens against Clerk's published signing keys. The Worker reuses that check.
   - The one existing account was re-created in Clerk. Its chats were test runs and weren't moved. `ask.conversations.user_id` is now `text`.
4. **Secrets.** The OpenAI key and the PostHog key become Worker secrets. Clerk needs none, since its public keys verify tokens. Keep the $10 OpenAI project limit.
5. **Cutover.** Deploy beside Render. Point `ask-config.js` at `/api/ask`. Check a live turn end to end, including its PostHog trace and the daily limit. Then delete the Render service, export a Supabase backup and delete the Supabase project.
6. **Docs.** Write an ADR that supersedes [ADR 0005](adr/0005-ask-service.md)'s hosting and storage. [ADR 0008](adr/0008-clerk-sign-in.md) already covers sign-in. Rewrite the [service README](../packages/ask/README.md) setup.

### Spike result

Run on 2026-12-10 with `pywrangler` (Pyodide, Python 3.14) and a throwaway Worker deployed to `workers.dev`, now deleted. The spike used the unmodified `floodlight_ask` code plus the six changes below, the in-memory store, and the dev token. The account is on the Free plan, so the Paid CPU limit is untested.

**Verdict: pass on function, open on CPU.** Keep Python, subject to one re-test on Workers Paid (below).

| Criterion | Result |
|---|---|
| Installs | Pass. 40 packages resolve, including `pydantic-core`, `jiter`, `cryptography`, `mcp` and `posthog`. |
| Imports | Pass, after fixes 1 to 5. |
| A turn completes | Pass under `wrangler dev`, about a dozen turns. One real tool call against `floodlightstats.com/data` gave a grounded answer with evidence and follow-ups, and the SSE status line streamed. One turn failed on an OpenAI `AbortError` after 21 s and passed on retry. |
| Trace arrives | Pass. Traces reached the EU PostHog project with model, tokens, cost and a span per tool, a few minutes after the turn. |
| Size | Pass. 41.4 MiB uncompressed (limit 64 MiB), 9.1 MiB gzipped. |
| CPU | Not proven. Under `wrangler dev` a warm turn costs about 0.25 s of CPU (measured on the `workerd` process, so an approximation), the first turn after boot about 1 s, and a turn takes 6 to 7 s of wall time, mostly OpenAI. Deployed on the Free plan, the first request was cut off at about 2 s of CPU (error 1102) partway through a turn. Free allows no `cpu_ms` setting, so the Paid default of 30 s could not be tried. |

**Changes the current code needs**

1. `openai` 3.x calls `os.urandom` at import (`openai/lib/bedrock.py`), which Workers forbid at startup. Wrapping the imports in `_cloudflare.allow_entropy.allow_bad_entropy_calls(1)` lets the deploy snapshot capture them. Without it the imports run on the first request, 3.3 to 4.1 s locally.
2. Only `.py` files reach the bundle. `calibrated_weights.json` and `corpus/*.md` became generated `.py` modules. In production the weights could come from the assets binding instead.
3. `os.environ` is empty. Copy the bindings from `self.env` before importing the app.
4. `httpx` has no sockets. Use `httpx2`, which the OpenAI SDK already uses and which fetches through the runtime. Its response bodies came back still compressed, so the data reads sent `Accept-Encoding: identity`. This goes away once Ask reads through the assets binding.
5. `import posthog` fails on `urllib3.connection.HTTPConnection.default_socket_options`. Setting that attribute to `[]` first fixes it, and `Posthog(..., sync_mode=True)` then works. Each event is a blocking POST, five per turn, which adds about 1 s of wall time.
6. `psycopg` and `uvicorn` are dropped. The Postgres store moves to D1 in step 2.

**Still unverified.** Cold-start time and CPU on Paid, the Clerk JWT path inside a Worker (`PyJWKClient` fetches keys with `urllib`, which probably needs rewriting on `httpx2`), and D1 from Python.

**Recommendation, superseded.** The port is parked (see the status above). On 10 December the choice for a revived port was TypeScript, because of the five workarounds and the untested Clerk and D1 access from Python. The original recommendation follows. Port Ask as a Python Worker, with TypeScript as the fallback. Enable Workers Paid first, redeploy the spike with the same changes, and run three cold and three warm turns. If a cold turn needs more than about 5 s of CPU, or a cold start is over 3 s, port to TypeScript instead. The rest of Task 3 then takes about 3 days in Python (D1 store and daily limit, Clerk and the key fetch, secrets, cutover, ADR) against about 5 days in TypeScript, where the 740-line `tools.py`, the grounding checks and the PostHog formatting also move over. Containers stay the last resort.

### Checks

The Ask service has no test suite. Add focused tests for the storage port and the daily limit, since both change behavior. The local stub (`?ask=1&askStub=1`) still works. The browser check passes, and a live signed-in turn succeeds.

### Decisions

| Decision | Lean |
|---|---|
| Workers Paid at $5 a month | Yes. The free plan allows 10 ms of CPU per request, and an agent turn that parses forecast JSON will exceed it. The paid plan also raises the static file cap from 20,000 to 100,000, which tennis will need. |
| Existing conversations | Copy only chats made since the Clerk switch. Earlier ones were tests. |
| Python or TypeScript if the port is revived | TypeScript, decided 10 December after the spike |

## Task 4: tennis

This needs its own plan. The parts that affect Tasks 1 to 3 are already covered: a sport-neutral domain, deploys that only follow site changes, `tennis_` tables added later, separate refresh workflows and concurrency groups, and cron triggers that can fire more often during big tournaments.

**Before tennis planning:**

- **Data source and licence.** Jeff Sackmann's ATP and WTA files are the usual free history, but they are CC BY-NC-SA, which forbids commercial use. That matters if Floodlight is ever monetised. Live draws, orders of play and results need an API, and free ones are scarce.
- **Files.** Group published data per tournament, not per match. Tour-level ATP and WTA play is about 5,000 matches a season, which would reach the free plan's 20,000-file cap in about three seasons with per-match files.
- **Model.** Players instead of clubs, Elo by surface, and draw simulation for tournaments, which is closer to the Champions League bracket code than to league tables.
- **Timing.** The tour starts in early January, and the Australian Open in the second half of the month. Decide whether launch day is the first tour week or the Australian Open.
