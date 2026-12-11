# Ask backend

Part one of the [Ask panel plan](ask-panel-plan-2026-12-02.md): the Python service behind the panel. The [UI part](ask-panel-ui.md) is built at the same time by another agent, against the plan's API contract. Read the plan first, especially "Evidence by kind of question" and "API contract"; this document doesn't repeat them.

## Scope

**Owns:** everything in `packages/ask/`, ADR 0005, and the short README and ROADMAP mentions of the service.

**Doesn't touch:** `site/` (the UI part owns it, including `site/assets/ask-config.js`), model code and defaults in `src/` and `packages/` other than `packages/ask/`, published data, the site workflow.

**Contract changes:** if the contract can't work as written, change it in the plan first and say so in the PR, since the UI is being built against it.

## Layout

```
packages/ask/
  pyproject.toml          floodlight-ask; Python >= 3.11, run on 3.12
  README.md               run locally, environment variables, deploy
  .env.example            names only, no values
  sql/d1-schema.sql       D1 tables
  src/floodlight_ask/
    app.py                routes, CORS, server-sent events
    auth.py               token check
    store.py              conversations, turns, agent session, limits
    data.py               published JSON reader, cache, data revision
    calc.py               deterministic arithmetic: blend inversion, Dixon–Coles grid, rank changes
    tools.py              the agent's read-only tools
    agent.py              Agent, instructions, output type, evidence selection, follow-up filter
    corpus/               method text, one Markdown file per topic
```

Dependencies: `openai-agents`, `fastapi`, `uvicorn`, `httpx`, `pyjwt[crypto]`. Nothing from the root package: `calc.py` carries its own small Dixon–Coles grid (numpy or plain Python), so Render's free 512 MB instance doesn't load pandas and SciPy.

## Environment

`.env.example` lists, with no values:

| Variable | Meaning |
| --- | --- |
| `OPENAI_API_KEY` | Key of the OpenAI project used only by this service |
| `ASK_MODEL` | Model override. Defaults to `gpt-6-luna`. |
| `CLERK_ISSUER` | Clerk Frontend API URL, for its signing keys (`/.well-known/jwks.json`) |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account that holds the D1 database |
| `ASK_D1_DATABASE_ID` | ID of the shared D1 database `floodlight` |
| `ASK_D1_TOKEN` | API token limited to D1 edit on that account, used only by this service |
| `ASK_DATA_URL` | Published data root: `https://floodlightstats.com/data` when hosted, or a local path such as `../../site/data` |
| `ASK_ALLOWED_ORIGINS` | Comma-separated CORS origins |
| `ASK_DEV_TOKEN` | Local development only: a bearer token accepted instead of a Clerk token, with a fixed development user id. The service refuses to start with it set when `RENDER` is set. |
| `ASK_CHAT_LIMIT`, `ASK_DAY_LIMIT` | Default 5 and 40 |

Keys never appear in code, logs, answers or commits. Don't log `Authorization` headers or tokens. Logging the question text and the tools called is fine.

## Routes

Exactly as the contract: `GET /health`, `POST /ask` (server-sent events), `GET /conversations/{id}`. In addition:

- Send an SSE comment (`: keep-alive`) every 15 s while a run is in progress, so proxies don't cut a slow answer.
- `/ask` runs its checks in this order, all before any model call: token, body, conversation ownership, subject exists in published data, chat limit, day limit.
- One question at a time per conversation: lock the conversation row (`SELECT … FOR UPDATE`) for the length of the run, so two quick sends can't both pass the limit check.

## Auth

Verify the Clerk session token against the instance's JWKS (cache the keys, refetch on an unknown `kid`): RS256 signature, `exp` and `nbf` with 5 s of leeway, issuer `<CLERK_ISSUER>`, and `azp` in the allowed origins. The user id is `sub`, a string starting `user_`. [ADR 0008](adr/0008-clerk-sign-in.md) replaced the Supabase check.

## Storage

Cloudflare D1, in `sql/d1-schema.sql` ([ADR 0009](adr/0009-ask-chats-in-d1.md)):

- `ask_conversations (id text primary key, user_id text, created_at text, revision text)`: `created_at` is ISO UTC.
- `ask_turns (conversation_id text, n integer, question text, subject text JSON, answer text JSON, revision text, created_at text, primary key (conversation_id, n))`: one row per answered question. `answer` is the Answer without `remaining`.
- `ask_agent_sessions (conversation_id text primary key, items text JSON, registry text JSON)`: the agent's session items (tool calls and results) and its registry.

Each turn's save is one atomic D1 batch. The INSERT into `ask_turns` re-checks the day limit, and the `(conversation_id, n)` key rejects a concurrent duplicate turn.

Limits are counted from `ask_turns`: the chat count is the conversation's highest `n`; the day count is that user's turns since 00:00 UTC. No separate usage table.

Only the service's D1 token can reach the tables, and the browser never talks to D1.

**Agent memory:** use a small Agents SDK `Session` (`get_items`, `add_items`, `pop_item`, `clear_session`). The SDK's SQLAlchemy session commits its writes independently. The Ask session stages items in memory during the run and saves them in the same D1 batch that saves the answer. This keeps failed and cancelled runs out of the next turn's history. Each agent input starts with an attachment prefix built from the published IDs and names, so later turns can refer back to earlier subjects.

## Published data

`data.py` reads JSON from `ASK_DATA_URL`, over HTTPS when hosted, caching each file for five minutes. The revision is the `generated_at` values of `index.json` and `clubs.json` joined into one string. Record it on each turn and set `data_refreshed` when it differs from the conversation's previous turn.

Files used: `matches/<competition>.json`, `match/<season>/<competition>/<id>.json`, `notes/<competition>.json`, `<competition>.json`, `champions-league.json`, `clubs.json`, `history/<season>/clubs.json`, `history/<season>/ratings/<YYYY-MM>.json`, `history/<season>/champions-league.json`, `matchups.json` (for each league's `rho`). The weights come from `src/standing_prediction/calibrated_weights.json`, read at startup from the repository checkout (the deploy clones the whole repository).

The service never writes data and never runs a forecast model.

## Tools

All read-only `@function_tool`s. Each one:

- emits a `status` event first, in plain English ("Reading fixture 560631…", "Reading Liverpool's ratings since Monday 23 Nov…");
- returns its numbers as **facts**: `{id, label, value, source}`, where `label` is plain English, `value` the display text, `source` the field name; and, where there's working to show, **steps** with ids, written by `calc.py`;
- registers every fact and step in the turn's registry, which is the only place the evidence board is built from.

| Tool | Returns |
| --- | --- |
| `get_match(competition, fixture_id)` | The fixture row: teams, kickoff, status, score, `p`, `elo`, `exp`, `top`, `call`, `p_score`, `btts`, `o25`, `xg`, `xg_source`, `miss`, `xg_p`, whether published before kickoff or reconstructed, and the fixture's notes |
| `get_match_detail(competition, fixture_id)` | Stats, events and shots from the detail file, when it exists |
| `blend_breakdown(competition, fixture_id)` | The goal model's outcome shares recovered from `p`, `elo` and `no_odds_weights`, with steps. Marked exact only when the weights file was in force at the forecast's `at`; check in `scripts/build_site_data.py` how reconstructed rows were produced before marking them exact. |
| `goals_to_chances(competition, fixture_id)` | Home/draw/away from a Dixon–Coles grid using the fixture's saved `exp` pair and the league's `rho`, with steps. Always tagged method. |
| `club_rating_change(club_id, metric, baseline)` | Live value and rank, the baseline Monday's value and rank, the change, the club's league average now and then, and the same comparison for each club it passed or was passed by |
| `club_games(club_id, since)` | Games since the baseline's `cutoff` in every competition: date, opponent, score, xG |
| `cl_overview()` | Leaders by title chance, `n_sim`, `as_of`, the bracket champion and its note |
| `cl_club(club_id)` | Stage chances, title, expected points and position, change since last week |
| `cl_tie(stage, team1_id, team2_id)` | Teams, `advance`, `winner`, `observed` and the bracket note |
| `league_table(competition, club)` | `as_of`, cut-off and `n_sim`; with a club, its row and the four nearest rows (position, played, points, goal difference, expected points, title and zone chances; the club also gets expected and likeliest finish and its points range); without one, every team's position and points, plus the four likeliest clubs (at least 1%) for the title and for each zone, ranked by chance, with their expected points |
| `club_fixtures(club, when, limit)` | A club's next or latest 1–10 games across `index.json`'s competitions: competition slug and `fixture_id` for `get_match`, opponent, venue, date, and either the saved win/draw/loss chances from the club's side or the score with the club first. Upcoming games that kicked off after the last refresh are listed apart as awaiting a result |
| `forecast_history(competition, metric, clubs, since)` | A saved chance (domestic `title`, `ucl`, `releg`; Champions League `title`, `top8`, `top24`, `last16`, `qf`, `sf`, `final`) day by day from `history/<season>/<competition>.json`, for up to five named clubs or the five likeliest today, from the first saved day or `since`: each club's first and latest value, the change, and its highest and lowest with the day first reached, plus a line chart. History values are whole percentages |
| `method(topic)` | One corpus section, with its title |

Tools reject ids and club names that aren't in published data, rather than guessing; an ambiguous club name returns the matching names instead.

Some tools also register **charts**, built by the tool from the same published values and listed in its result by id and title only: `forecast_history` a line per club; `get_match` the home/draw/away forecast; `league_table` the club's finishing positions (places with at least 1%) or, for the whole table, the four likeliest clubs for the title and each zone; `cl_overview` the leading title chances. The model picks one chart by id; it never supplies chart values, following the hackathon prototype's rule that code, not the model, decides what is drawn.

## Agent

One `Agent`, run with `Runner.run` while the tools emit their own `status` events, and an `output_type`:

```python
class Draft(BaseModel):
    lead: str                    # numbers wrapped in {{ }}
    evidence_ids: list[str]      # facts from this turn's registry
    step_ids: list[str]          # steps from this turn's registry
    tag: Literal["exact", "method", "evidence"]
    chart: str | None            # a chart id from this turn's registry
    follow_ups: list[FollowUp]   # up to 3

class FollowUp(BaseModel):
    question: str
    tool: str                    # the tool that would answer it
```

The service turns a `Draft` into the contract's Answer: evidence rows and working steps come from the registry by id (unknown ids fail the answer). The chart comes from the registry too; an unknown chart id is dropped rather than failing the answer, since the evidence already grounds it. Charts are kept with the chat's facts and steps, so a later turn can show an earlier chart. Steps only set the provenance tag; they aren't sent to the browser.

Instructions, in short:

- Answer in two or three plain sentences for a football fan. No field names, no Greek letters, no code.
- Copy the selected fact’s display value exactly, including units, sign and precision. Wrap it in `{{ }}`. Never calculate in the text; call a tool.
- Say what the data can't tell. No injuries, tactics, team news or motives: they aren't in the data. Never claim a game or result caused a rating change.
- Tags: `exact` only when every number is a saved value or exact arithmetic on saved values; `method` when explaining how the model works rather than this game's own numbers; `evidence` when facts sit near a change without attributing it.
- Wording: "the forecast expected 1.40 goals", never "the goal model expected"; "published before kickoff" or "reconstructed" as the match page says.
- No betting advice or tips. Explain the forecast instead.
- Follow-ups: short, answerable by a named tool for the current subject, and not a repeat of a question already asked.

**Follow-up filter.** Drop follow-ups whose `tool` isn't available for the current subject kind, and all of them when the chat has no questions left.

## Deploy (stage 2)

A Render web service from this repository: root directory `packages/ask`, Python 3.12 (`PYTHON_VERSION`), build `pip install .`, start `uvicorn floodlight_ask.app:app --host 0.0.0.0 --port $PORT`, health check `/health`, free instance. The README lists these and the environment variables. The owner creates the service and sets the values (plan, "Owner steps").

Write ADR 0005 (`docs/adr/0005-ask-service.md`): a runtime service that reads the published JSON, runs no forecast model and holds the only provider key; why Render plus Supabase; what stays static. Link it from the plan and the README.
