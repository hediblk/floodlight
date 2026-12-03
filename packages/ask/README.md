# Floodlight Ask

A FastAPI service that answers questions about Floodlight's published forecasts. It streams tool status lines and sends one checked answer with evidence and working. See the [API contract](../../docs/ask-panel-plan-2026-12-02.md#api-contract) and [ADR 0005](../../docs/adr/0005-ask-service.md).

## Run locally

From `packages/ask`, with Python 3.12:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
PYTHONDONTWRITEBYTECODE=1 pip install -e '.[eval]'
export ASK_DATA_URL=../../site/data
export ASK_MODEL=gpt-6-luna
PYTHONDONTWRITEBYTECODE=1 uvicorn floodlight_ask.app:app --host localhost --port 8787
```

Set `OPENAI_API_KEY` and a random `ASK_DEV_TOKEN` in the environment before starting. Use an environment or secret manager that keeps values out of shell history. The local site can run on either contracted localhost origin. Point its local Ask client to port 8787 and use that development bearer token. Without `DATABASE_URL`, chats live in memory and reset on restart.

```sh
curl -fsS http://localhost:8787/health
curl -N http://localhost:8787/ask \
  -H "Authorization: Bearer ${ASK_DEV_TOKEN}" \
  -H 'Content-Type: application/json' \
  --data '{"conversation_id":null,"subject":{"kind":"match","competition":"premier-league","fixture_id":560631,"label":"Liverpool v Arsenal","detail":"Published before kickoff"},"question":"Why did we favour Arsenal?"}'
```

## Environment

| Variable | Use |
| --- | --- |
| `OPENAI_API_KEY` | Key of the separate Floodlight OpenAI project |
| `ASK_MODEL` | Use `gpt-6-luna` for the first deployment. It passed all 16 turns in the pinned live eval. |
| `SUPABASE_URL` | Supabase project URL and issuer base. Uses asymmetric JWT signing keys. |
| `DATABASE_URL` | Direct Postgres connection string through the Supabase session pooler, with TLS, for `ask_service` |
| `ASK_DATA_URL` | Published HTTPS JSON root or a local data path. Local default is the checkout's `site/data`. |
| `ASK_ALLOWED_ORIGINS` | Comma-separated browser origins. Defaults to `https://hediblk.github.io`, plus `http://localhost:8000` and `http://localhost:8765` in development. |
| `ASK_DEV_TOKEN` | Local bearer token for the fixed development user. Render startup rejects this variable when it has a value. |
| `ASK_CHAT_LIMIT`, `ASK_DAY_LIMIT` | Defaults of 5 per conversation and 40 per account in a UTC day. |

## Evals

From `packages/ask`, install the `eval` extra and set `OPENAI_API_KEY` and `ASK_DEV_TOKEN` in the environment. Run:

```sh
PYTHONDONTWRITEBYTECODE=1 python evals/run.py --stage 0 --models gpt-6-luna gpt-5.4-mini
PYTHONDONTWRITEBYTECODE=1 python evals/run.py --models gpt-6-luna gpt-5.4-mini
```

The first command runs conversations 1–5. The second runs all 12. The runner sends HTTP requests into a fresh in-process FastAPI service per model, with the same auth, tools, grounding and SSE responses as the local server. It uses the data commit in [conversations.yaml](evals/conversations.yaml) by default. If `ASK_DATA_URL` is set, point it at the same snapshot. It prints pass/fail per turn and input, cached, output and estimated standard API cost per conversation, including retries. The report prints pattern failures and omits model-generated text and request headers.

## Hosted setup

1. In Supabase, enable asymmetric Auth signing keys (ES256 or RS256), keep email sign-in on, disable sign-ups, and use `{{ .Token }}` in the email template for the six-digit code. Create the invited accounts.
2. As the project Postgres administrator, apply [schema.sql](sql/schema.sql) and set the dedicated `ask_service` password using `psql`'s interactive `\password ask_service` command. Use that role's Supavisor **session** pooler URL in `DATABASE_URL` with `sslmode=require`. Keep `ask` out of the Data API's exposed schemas. The database owner role is used by the backend. The browser uses the publishable key.
3. Create the dedicated OpenAI project. Set a $10 monthly project spend limit with hard enforcement enabled, and turn prepaid auto-recharge off if using prepaid billing. OpenAI's tracked spending can overshoot during its enforcement delay. [OpenAI spend settings](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform)
4. Create a free native Python Render Web Service. Set the root directory to `packages/ask`, `PYTHON_VERSION` to `3.12.13`, build command to `pip install .`, start command to `uvicorn floodlight_ask.app:app --host 0.0.0.0 --port $PORT` and health-check path to `/health`. If enabling autodeploy, include `src/standing_prediction/calibrated_weights.json` in Render's build filters or redeploy manually when it changes. The native runtime can read the calibration artifact from the checkout. [Render monorepo settings](https://render.com/docs/monorepo-support)
5. Set the server variables in Render as above. Use `ASK_DATA_URL=https://hediblk.github.io/floodlight/data` and `ASK_ALLOWED_ORIGINS=https://hediblk.github.io`. Give the UI the Render URL, Supabase URL and Supabase publishable key.

After setup, sign in with the invited account and check a streamed answer. With the publishable key in an environment variable, a Data API read using `Accept-Profile: ask` must fail. Repeat with the signed-in account's access token. Browser clients should never receive the database password or OpenAI key.
