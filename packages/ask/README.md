# Floodlight Ask

Invite-only FastAPI service (`packages/ask/`) and browser panel (`site/assets/ask.js`) answering football questions from Floodlight's published JSON and D1 archive. Answers highlight numbers inline and can include a chart. See [ADR 0005](../../docs/adr/0005-ask-service.md), [ADR 0008](../../docs/adr/0008-clerk-sign-in.md), [ADR 0009](../../docs/adr/0009-ask-chats-in-d1.md) and [ADR 0010](../../docs/adr/0010-consolidated-architecture.md).

## Architecture

- **Backend (`packages/ask/src/floodlight_ask/`):** `app.py` (`GET /health`, `POST /ask` SSE with 15 s keep-alives, `GET /conversations/{id}`), `auth.py` (Clerk JWKS RS256 verification or local `ASK_DEV_TOKEN`), `store.py` (Cloudflare D1 HTTP batch client + local SQLite fallback via `D1Store.local()`), `data.py` (shared `httpx.AsyncClient` reader with 5-minute TTL cache and `index.json`+`clubs.json` revision tracking), `tools.py` (read-only `@function_tool`s, inlined method `CORPUS`, Dixon–Coles/blend arithmetic, chart/fact registry), `agent.py` (OpenAI Agents SDK `Draft` output validated against the turn registry; follow-up filter), `tracing.py` (optional PostHog LLM analytics). Zero dependency on root `standing_prediction` (keeps Render's 512 MB free instance light; reads `src/standing_prediction/calibrated_weights.json` directly).
- **D1 storage (`src/floodlight_ask/d1-schema.sql`):** Two tables in the shared `floodlight` D1 database alongside `migrations/0001_football.sql`:
  - `ask_conversations (id, user_id, created_at, revision, items, registry)` — holds conversation metadata plus the agent's serialized session items and fact/chart registry.
  - `ask_turns (conversation_id, n, question, subject, answer, revision, created_at)` — atomic batch save enforces the per-UTC-day limit and `(conversation_id, n)` uniqueness.
  - Existing deployments migrate from the three-table schema in two stages: run [`migrations/0002_ask_merge_sessions.sql`](../../migrations/0002_ask_merge_sessions.sql) once before deploying Ask on Render (additive columns + backfill; rollback stays safe until stage 2), deploy and verify Render, wait ~2 minutes and take a D1 Time Travel bookmark, then run [`migrations/0003_ask_drop_legacy_sessions.sql`](../../migrations/0003_ask_drop_legacy_sessions.sql) (guarded resync + drop).
- **Browser UI (`site/assets/ask.js` + `charts.js`):** Lazy-loaded only when signed in, `?ask=1`, or `#ask-launch` is clicked. Public Render endpoint and Clerk publishable keys live at the top of `ask.js`. Docked 420 px panel (≥1200 px), overlay (768–1199 px), full-screen dialog (<768 px). Entry points: header `Sign in`/`Ask`, frame `Ask` tags, `⌖ Point` mode (reads `data-ask` JSON attributes), and match-row links. Renders `{{numbers}}` in amber, `charts.js` line/bar charts, provenance tag (`exact`, `method`, `evidence`), follow-ups, and 5 question-budget bulbs.

The five-minute cache shares one read per file, including when two requests need it at once. Independent files load in parallel. A missing optional competition file contributes no games. A temporary server error fails the read and leaves it available for retry. Upcoming fixtures exclude cancelled, postponed and suspended matches. Games already under way never receive an upcoming forecast.

## Football archive

The agent can use [query_football](src/floodlight_ask/football.py) with any attachment or in a new chat. It searches saved match forecasts, market observations, Europa and Conference League results, dated season probabilities and club rating runs. Ask uses the published JSON for current tables, match details and charts. The D1 load can lag the site, so archive answers use the dates saved with the records.

The service constructs a single SELECT using allowlisted fields on one of the [five football tables](../../migrations/0001_football.sql). It binds filter values and supports sorting, grouping, counts, sums, averages and extrema. The model gets up to five calls per turn and ten rows per call. It has no SQL input, access to chat tables through the tool, or tennis data. The backend keeps the evidence IDs for validation and conversation history. The panel shows the answer once.

For hosted queries, set `ASK_FOOTBALL_D1_TOKEN` to a separate Cloudflare token scoped to **D1 Read**. The service rejects reuse of the chat token. With no archive reader configured, Ask keeps its existing JSON tools. For local D1 reads with in-memory chats, set the account ID, database ID and read token only.

## Run locally

```bash
# From the repository root, build a local copy using the same loader as D1.
scripts/state.sh pull
mkdir -p out
PYTHONDONTWRITEBYTECODE=1 python3.12 scripts/d1_sql.py | sqlite3 out/football.sqlite
export ASK_FOOTBALL_SQLITE="$PWD/out/football.sqlite"
cd packages/ask
python3.12 -m venv .venv && source .venv/bin/activate
PYTHONDONTWRITEBYTECODE=1 pip install -e .
export ASK_DATA_URL=../../site/data OPENAI_API_KEY=... ASK_DEV_TOKEN=...
PYTHONDONTWRITEBYTECODE=1 uvicorn floodlight_ask.app:app --host localhost --port 8787
```

Serve `site/` on `http://localhost:8000`, open `/?ask=1`, and enter `ASK_DEV_TOKEN`. Without D1 env vars, chats run on an in-memory SQLite store. To test real Clerk sign-in locally, set `CLERK_ISSUER=https://fast-gannet-2856.clerk.accounts.dev` and open `/?ask=1&askClerk=1`. Run tests with `pip install pytest && PYTHONDONTWRITEBYTECODE=1 python -m pytest -q tests`.

## Environment

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY`, `ASK_MODEL` | OpenAI key (separate project with spend limit); default model `gpt-6-luna`. |
| `CLERK_ISSUER` | Clerk Frontend API URL (`https://clerk.floodlightstats.com` hosted); JWKS verifies RS256 tokens. |
| `CLOUDFLARE_ACCOUNT_ID`, `ASK_D1_DATABASE_ID`, `ASK_D1_TOKEN` | Shared Cloudflare D1 `floodlight` database and D1-Edit-only API token. |
| `ASK_FOOTBALL_D1_TOKEN` | Separate D1 Read token for the football archive. Uses the same account and database IDs as chat storage. |
| `ASK_FOOTBALL_SQLITE` | Local read-only archive path when no read token is configured. Ignored on Render. |
| `ASK_DATA_URL` | Published data root (`https://floodlightstats.com/data` hosted; local default `../../site/data`). |
| `ASK_ALLOWED_ORIGINS` | Comma-separated CORS + `azp` origins (defaults to `https://floodlightstats.com` + localhost dev ports). |
| `ASK_DEV_TOKEN` | Local dev bearer token; rejected at startup when `RENDER` is set. |
| `ASK_CHAT_LIMIT`, `ASK_DAY_LIMIT` | Defaults: `5` per conversation, `40` per account per UTC day. |
| `POSTHOG_API_KEY`, `POSTHOG_HOST`, `POSTHOG_PRIVACY_MODE` | Optional PostHog LLM tracing (`pip install '.[tracing]'`; replaces OpenAI SDK export). Traces include questions and answers unless `POSTHOG_PRIVACY_MODE=1`. |

## Hosted setup (Render + Clerk + D1)

On Render, Ask skips the Uvicorn access log entry for `GET /health` only when the response is `200` and the URL has no query string. Local runs still log these requests.

1. **Clerk:** Invite-only email-code app "Floodlight" (`floodlightstats.com` DNS-only records in Cloudflare); add invited users under **Users → Create user**.
2. **D1:** Create a Cloudflare Account API token limited to **D1 Edit** for `ASK_D1_TOKEN`. Initialize a fresh DB with `npx wrangler d1 execute floodlight --remote --file packages/ask/src/floodlight_ask/d1-schema.sql` (for existing DBs, run `migrations/0002_ask_merge_sessions.sql` once before Render deploy, then take a Time Travel bookmark and run `migrations/0003_ask_drop_legacy_sessions.sql` ~2 minutes after Render is live and verified). Set a separate D1 Read token for the football archive as described above. D1 has no per-table permissions, so the service also enforces the football allowlist.
3. **OpenAI & Render:** Use a dedicated OpenAI project with a $10 monthly hard spend limit and auto-recharge off. Create a free Python 3.12.13 Render Web Service with root `packages/ask`, build `pip install '.[tracing]'` (or `pip install .`), start `uvicorn floodlight_ask.app:app --host 0.0.0.0 --port $PORT`, health check `/health`, and the production env vars above. Include `src/standing_prediction/calibrated_weights.json` in build filters if using autodeploy.
