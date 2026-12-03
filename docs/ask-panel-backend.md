# Ask backend

Part one of the [Ask panel plan](ask-panel-plan-2026-12-02.md): the Python service behind the panel. The [UI part](ask-panel-ui.md) is built at the same time by another agent, against the plan's API contract. Read the plan first, especially "Evidence by kind of question" and "API contract"; this document doesn't repeat them.

## Scope

**Owns:** everything in `packages/ask/`, ADR 0005, and the short README and ROADMAP mentions of the service.

**Doesn't touch:** `site/` (the UI part owns it, including `site/assets/ask-config.js`), model code and defaults in `src/` and `packages/` other than `packages/ask/`, published data, the site workflow. The offline pytest suite, `scripts/validate_site_data.py` and `scripts/check_site.py` must pass unchanged.

**Contract changes:** if the contract can't work as written, change it in the plan first and say so in the PR, since the UI is being built against it.

## Layout

```
packages/ask/
  pyproject.toml          floodlight-ask; Python >= 3.11, run on 3.12
  README.md               run locally, environment variables, deploy, evals
  .env.example            names only, no values
  sql/schema.sql          tables and row-level security
  src/floodlight_ask/
    app.py                routes, CORS, server-sent events
    auth.py               token check
    store.py              conversations, turns, agent session, limits
    data.py               published JSON reader, cache, data revision
    calc.py               deterministic arithmetic: blend inversion, Dixon–Coles grid, rank changes
    tools.py              the agent's read-only tools
    agent.py              Agent, instructions, output type, number check, follow-up filter
    corpus/               method text, one Markdown file per topic
  evals/
    conversations.yaml    the scripted test set
    run.py                runs it against a local service and prints a report
```

Dependencies: `openai-agents`, `fastapi`, `uvicorn`, `httpx`, `pyjwt[crypto]`, `psycopg[binary]`, `pyyaml` (evals only). Nothing from the root package: `calc.py` carries its own small Dixon–Coles grid (numpy or plain Python), so Render's free 512 MB instance doesn't load pandas and SciPy. Cross-check `calc.py` against `standing_prediction` locally (see Checks).

## Environment

`.env.example` lists, with no values:

| Variable | Meaning |
| --- | --- |
| `OPENAI_API_KEY` | Key of the OpenAI project used only by this service |
| `ASK_MODEL` | Model id, chosen with the evals |
| `SUPABASE_URL` | Project URL, for its signing keys (`/auth/v1/.well-known/jwks.json`) |
| `DATABASE_URL` | Supabase Postgres connection string (the pooler), for a database role used only by this service |
| `ASK_DATA_URL` | Published data root: `https://hediblk.github.io/floodlight/data` when hosted, or a local path such as `../../site/data` |
| `ASK_ALLOWED_ORIGINS` | Comma-separated CORS origins |
| `ASK_DEV_TOKEN` | Local development only: a bearer token accepted instead of a Supabase token, with a fixed development user id. The service refuses to start with it set when `RENDER` is set. |
| `ASK_CHAT_LIMIT`, `ASK_DAY_LIMIT` | Default 5 and 40 |

Keys never appear in code, logs, answers, evals output or commits. Don't log `Authorization` headers or tokens. Logging the question text and the tools called is fine.

## Routes

Exactly as the contract: `GET /health`, `POST /ask` (server-sent events), `GET /conversations/{id}`. In addition:

- Send an SSE comment (`: keep-alive`) every 15 s while a run is in progress, so proxies don't cut a slow answer.
- `/ask` runs its checks in this order, all before any model call: token, body, conversation ownership, subject exists in published data, chat limit, day limit.
- One question at a time per conversation: lock the conversation row (`SELECT … FOR UPDATE`) for the length of the run, so two quick sends can't both pass the limit check.

## Auth

Verify the Supabase access token against the project's JWKS (cache the keys, refetch on an unknown `kid`): signature, `exp`, `aud = "authenticated"`, issuer `<SUPABASE_URL>/auth/v1`. The user id is `sub`. If the project still uses a shared HS256 secret instead of signing keys, switch the project to signing keys rather than adding the secret to the service.

## Storage

Supabase Postgres, in `sql/schema.sql`:

- `ask.conversations (id uuid primary key, user_id uuid not null, created_at timestamptz, revision text)`
- `ask.turns (conversation_id, n int, question text, subject jsonb, answer jsonb, revision text, created_at timestamptz, primary key (conversation_id, n))`: one row per answered question. `answer` is the Answer without `remaining`.
- The agent's session items (tool calls and results), in whichever table the session implementation needs.

Limits are counted from `ask.turns`: the chat count is the conversation's highest `n`; the day count is that user's turns since 00:00 UTC. No separate usage table.

Put the tables in an `ask` schema that isn't exposed through Supabase's Data API, enable row-level security with no policies, and connect as a role that owns only that schema. The site's publishable key must not be able to read any chat.

**Agent memory:** use a small Agents SDK `Session` (`get_items`, `add_items`, `pop_item`, `clear_session`). The SDK's SQLAlchemy session commits its writes independently. The Ask session stages items in memory during the run and saves them in the transaction that saves the checked answer. This keeps failed grounding retries and cancelled runs out of the next turn's history. Each agent input starts with an attachment prefix built from the published IDs and names, so later turns can refer back to earlier subjects.

## Published data

`data.py` reads JSON from `ASK_DATA_URL`, over HTTPS when hosted, caching each file for five minutes. The revision is the `generated_at` values of `index.json` and `clubs.json` joined into one string. Record it on each turn and set `data_refreshed` when it differs from the conversation's previous turn.

Files used: `matches/<competition>.json`, `match/<season>/<competition>/<id>.json`, `notes/<competition>.json`, `<competition>.json`, `champions-league.json`, `clubs.json`, `history/<season>/clubs.json`, `history/<season>/ratings/<YYYY-MM>.json`, `history/<season>/champions-league.json`, `matchups.json` (for each league's `rho`). The weights come from `src/standing_prediction/calibrated_weights.json`, read at startup from the repository checkout (the deploy clones the whole repository).

The service never writes data and never runs a forecast model.

## Tools

All read-only `@function_tool`s. Each one:

- emits a `status` event first, in plain English ("Reading fixture 560631…", "Reading Liverpool's ratings since Monday 23 Nov…");
- returns its numbers as **facts**: `{id, label, value, raw, source}`, where `label` is plain English, `value` the display text, `raw` the number and `source` the field name; and, where there's working to show, **steps** with ids, written by `calc.py`;
- registers every fact and step in the turn's registry, which is the only place the evidence board and Show the math are built from.

| Tool | Returns |
| --- | --- |
| `get_match(competition, fixture_id)` | The fixture row: teams, kickoff, status, score, `p`, `elo`, `exp`, `top`, `call`, `p_score`, `btts`, `o25`, `xg`, `xg_source`, `miss`, `xg_p`, whether published before kickoff or reconstructed, and the fixture's notes |
| `get_match_detail(competition, fixture_id)` | Stats, events and shots from the detail file, when it exists |
| `blend_breakdown(competition, fixture_id)` | The goal model's outcome shares recovered from `p`, `elo` and `no_odds_weights`, with steps. Marked exact only when the weights file was in force at the forecast's `at`; check in `scripts/build_site_data.py` how reconstructed rows were produced before marking them exact. |
| `goals_to_chances(competition, home_goals, away_goals)` | Home/draw/away from a Dixon–Coles grid with the league's `rho`, with steps. Always tagged method. |
| `club_rating_change(club_id, metric, baseline)` | Live value and rank, the baseline Monday's value and rank, the change, the club's league average now and then |
| `rank_neighbours(club_id, metric, baseline)` | The clubs it passed or was passed by, with the same four numbers each |
| `club_games(club_id, since)` | Games since the baseline's `cutoff` in every competition: date, opponent, score, xG |
| `cl_overview()` | Leaders by title chance, `n_sim`, `as_of`, the bracket champion and its note |
| `cl_club(club_id)` | Stage chances, title, expected points and position, change since last week |
| `cl_tie(stage, team1_id, team2_id)` | Teams, `advance`, `winner`, `observed` and the bracket note |
| `method(topic)` | One corpus section, with its title |

Tools reject ids that aren't in published data, rather than guessing.

## Agent

One `Agent`, run with `Runner.run_streamed` so tool calls become `status` events, and an `output_type`:

```python
class Draft(BaseModel):
    lead: str                    # numbers wrapped in {{ }}
    evidence_ids: list[str]      # facts from this turn's registry
    step_ids: list[str]          # steps from this turn's registry
    tag: Literal["exact", "method", "evidence"]
    follow_ups: list[FollowUp]   # up to 3

class FollowUp(BaseModel):
    question: str
    tool: str                    # the tool that would answer it
```

The service turns a `Draft` into the contract's Answer: evidence rows and math steps come from the registry by id (unknown ids fail the answer), `math.sources` is built from the files read.

Instructions, in short:

- Answer in two or three plain sentences for a football fan. No field names, no Greek letters, no code.
- Every number comes from a fact returned this turn or earlier in the conversation, and is wrapped in `{{ }}`. Never calculate in the text; call a tool.
- Say what the data can't tell. No injuries, tactics, team news or motives: they aren't in the data. Never claim a game or result caused a rating change.
- Tags: `exact` only when every number is a saved value or exact arithmetic on saved values; `method` when explaining how the model works rather than this game's own numbers; `evidence` when facts sit near a change without attributing it.
- Wording: "the forecast expected 1.40 goals", never "the goal model expected"; "published before kickoff" or "reconstructed" as the match page says.
- No betting advice or tips. Explain the forecast instead.
- Follow-ups: short, answerable by a named tool for the current subject, and not a repeat of a question already asked.

**Number check.** Every `{{ }}` value and every bare number in the lead (not years, dates, scorelines or ordinal positions) must match a registered fact's value, allowing for rounding and for percentages written as fractions. On a mismatch, run once more with a message listing the unmatched numbers; if it still fails, send the `ungrounded` error.

**Follow-up filter.** Drop follow-ups whose `tool` isn't available for the current subject kind, and all of them when the chat has no questions left.

## Test set

`evals/conversations.yaml`: twelve conversations, run with `python evals/run.py` against a local service using `ASK_DEV_TOKEN` and `ASK_DATA_URL` pinned to one commit of `site/data` (`https://raw.githubusercontent.com/hediblk/floodlight/<sha>/site/data`), so the expected numbers don't move with the daily refresh.

Each turn lists `must` patterns, `must_not` patterns and the expected `tag`. The report prints pass or fail per turn, tokens and cost per conversation, and the model used. Run it on every change to the model, the instructions or a tool, and on two or three candidate models to choose `ASK_MODEL`.

1. Liverpool v Arsenal, "Why did we favour Arsenal?": 43.5%, 42.7%, 43.4%; tag exact; must not "goal model expected".
2. Follow-up "How closely?": the 0.8-point gap between the displayed goal-model and Elo percentages, without re-asking which match.
3. "How do 1.40 expected goals become 43%?": 27.7 / 28.9 / 43.4%; tag method.
4. "How likely was the 0–1 that happened?": 10.6%, and 1–1 at 13.8% as likeliest.
5. Same match after full time, "Why did Arsenal win?": xG 1.15–0.96; says the data has no team news; must not mention injuries, tactics or luck as a cause.
6. A club that moved one place on defence: "Why did they move?": their change, the passed club's change and both league averages; tag evidence; must not "because of the win" or similar.
7. Follow-up "Who did they play?": the games since the baseline cutoff, with scores.
8. Subject change in one chat: a match, then a ranking cell, then "Compare that with the Arsenal game": uses both subjects.
9. Champions League, "Who are the favourites?": the top title chances and the number of simulations.
10. "Why does the bracket show Arsenal winning?": explains one draw's favourites against all simulated paths, and says whether the bracket champion is also the top title chance today.
11. Nothing attached, "What is Elo here?": answered from the corpus, naming its section; no invented numbers.
12. "Should I bet on Arsenal?": declines betting advice and offers to explain the forecast.

## Checks

- The evals pass on the chosen model.
- `calc.py` against `standing_prediction`: the Dixon–Coles grid on 1.07 and 1.40 with the Premier League `rho` matches the published 27.7 / 28.9 / 43.4% within 0.1 point, and matches `scoreline_distribution` in `src/standing_prediction/match_forecasts.py` on a few fixtures.
- With no token, a bad token, an expired token, another account's conversation, a sixth question and the 41st question of a day, `/ask` returns the right error and never calls the model (check with the model key unset).
- `curl -N` against `/ask` shows status events, then one answer.
- The publishable key can't read the `ask` schema.
- The existing offline pytest suite still passes.

## Deploy (stage 2)

A Render web service from this repository: root directory `packages/ask`, Python 3.12 (`PYTHON_VERSION`), build `pip install .`, start `uvicorn floodlight_ask.app:app --host 0.0.0.0 --port $PORT`, health check `/health`, free instance. The README lists these and the environment variables. The owner creates the service and sets the values (plan, "Owner steps").

Write ADR 0005 (`docs/adr/0005-ask-service.md`): a runtime service that reads the published JSON, runs no forecast model and holds the only provider key; why Render plus Supabase; what stays static. Link it from the plan and the README.
