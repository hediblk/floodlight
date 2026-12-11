# Floodlight Ask

A FastAPI service that answers questions about Floodlight's published forecasts. It streams tool status lines and sends one answer with evidence and working. See the [API contract](../../docs/ask-panel-plan-2026-12-02.md#api-contract), [ADR 0005](../../docs/adr/0005-ask-service.md), [ADR 0008](../../docs/adr/0008-clerk-sign-in.md) for sign-in and [ADR 0009](../../docs/adr/0009-ask-chats-in-d1.md) for chat storage.

## Run locally

From `packages/ask`, with Python 3.12:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
PYTHONDONTWRITEBYTECODE=1 pip install -e .
export ASK_DATA_URL=../../site/data
PYTHONDONTWRITEBYTECODE=1 uvicorn floodlight_ask.app:app --host localhost --port 8787
```

Set `OPENAI_API_KEY` and a random `ASK_DEV_TOKEN` in the environment before starting. Use an environment or secret manager that keeps values out of shell history. Serve the site on `http://localhost:8000` or `http://localhost:8765` and open `?ask=1`, then enter the development token. Without the three D1 variables below, chats live in memory and reset on restart.

To test real sign-in locally, also set `CLERK_ISSUER=https://fast-gannet-2856.clerk.accounts.dev` (Clerk's development instance) and open `?ask=1&askClerk=1`. Sign in with an account added to that instance.

The token and store tests run from `packages/ask` with `pip install -e . pytest` and `python -m pytest -q tests`.

## Environment

| Variable | Use |
| --- | --- |
| `OPENAI_API_KEY` | Key of the separate Floodlight OpenAI project |
| `ASK_MODEL` | Overrides the default OpenAI Responses model, `gpt-6-luna`. |
| `CLERK_ISSUER` | Clerk Frontend API URL, the token issuer: `https://clerk.floodlightstats.com` hosted. Its public signing keys verify tokens, so no Clerk secret key is needed. |
| `CLOUDFLARE_ACCOUNT_ID`, `ASK_D1_DATABASE_ID` | The Cloudflare account and the shared D1 database `floodlight` that hold the chats |
| `ASK_D1_TOKEN` | Cloudflare API token "Floodlight Ask D1", limited to D1 edit on that account |
| `ASK_DATA_URL` | Published HTTPS JSON root or a local data path. Local default is the checkout's `site/data`. |
| `ASK_ALLOWED_ORIGINS` | Comma-separated browser origins, for CORS and for the token's `azp` claim. Defaults to `https://floodlightstats.com`, plus `http://localhost:8000` and `http://localhost:8765` in development. |
| `ASK_DEV_TOKEN` | Local bearer token for the fixed development user. Render startup rejects this variable when it has a value. |
| `ASK_CHAT_LIMIT`, `ASK_DAY_LIMIT` | Defaults of 5 per conversation and 40 per account in a UTC day. |
| `POSTHOG_API_KEY` | Optional PostHog project API key (`phc_…`). When set, each answered or failed turn is sent to PostHog LLM analytics. Unset, tracing stays off. |
| `POSTHOG_HOST` | PostHog ingestion host. Defaults to `https://us.i.posthog.com`; use `https://eu.i.posthog.com` for an EU project. |
| `POSTHOG_PRIVACY_MODE` | Set to `1` to send timings, tokens and costs without questions, tool output or answers. |

## Trace answers with PostHog

Install the tracing extra with `pip install -e '.[tracing]'` locally, or use `pip install '.[tracing]'` as Render's build command. Set `POSTHOG_API_KEY` from the PostHog project settings, then ask a question and open **LLM analytics** in PostHog. Each turn becomes one trace named after its subject ("Ask · Barcelona v Celta Vigo"), or its question when nothing is attached. The trace's input is the question and attachment, and its output is the answer, evidence and follow-ups, or the error. Model calls appear as chat messages (system prompt, question, tool calls and JSON tool results) with tokens, cost and latency. Encrypted reasoning and the SDK's turn and task wrappers are left out. Traces are grouped into sessions by conversation and attributed to the Clerk user ID. `tracing.py` holds this formatting. Tracing replaces the Agents SDK's own OpenAI trace export, so nothing goes to OpenAI's trace dashboard.

Unless privacy mode is on, traces include users' questions and answers. PostHog's free tier covers 100,000 LLM events a month, and one turn sends about eight. Set a PostHog billing limit to keep it free.

## Hosted setup

1. In Clerk, the application "Floodlight" allows email verification codes only and is invite-only. Add accounts under **Users → All users → Create user** in the production instance, and in the development instance for local testing. Clerk's DNS records for `floodlightstats.com` are in Cloudflare, set to DNS only. See [ADR 0008](../../docs/adr/0008-clerk-sign-in.md).
2. Create the chat tables once with `npx wrangler d1 execute floodlight --remote --file packages/ask/sql/d1-schema.sql` from the repository root. In the Cloudflare dashboard, under **Manage account → Account API tokens**, create a token with only the **D1 Edit** permission on this account for `ASK_D1_TOKEN`.
3. Create the dedicated OpenAI project. Set a $10 monthly project spend limit with hard enforcement enabled, and turn prepaid auto-recharge off if using prepaid billing. OpenAI's tracked spending can overshoot during its enforcement delay. [OpenAI spend settings](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform)
4. Create a free native Python Render Web Service. Set the root directory to `packages/ask`, `PYTHON_VERSION` to `3.12.13`, build command to `pip install .`, start command to `uvicorn floodlight_ask.app:app --host 0.0.0.0 --port $PORT` and health-check path to `/health`. If enabling autodeploy, include `src/standing_prediction/calibrated_weights.json` in Render's build filters or redeploy manually when it changes. The native runtime can read the calibration artifact from the checkout. [Render monorepo settings](https://render.com/docs/monorepo-support)
5. Set the server variables in Render as above. Use `ASK_DATA_URL=https://floodlightstats.com/data` and `ASK_ALLOWED_ORIGINS=https://floodlightstats.com`. Set `CLERK_ISSUER=https://clerk.floodlightstats.com`, and the three D1 variables. The service refuses to start on Render without them. `site/assets/ask-config.js` holds the Render URL and Clerk's publishable keys.

Keep the D1 token, OpenAI key and PostHog key in Render's environment.
