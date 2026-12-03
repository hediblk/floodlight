# Ask panel plan (2 December 2026)

Decisions settled with the owner on 2 December 2026; ready for implementation. Point at something in Floodlight, open a panel on the right, and ask why it shows that number. The page stays visible beside the answer.

The work is split in two, built in parallel against the contract below:

| Part | Builds | Document |
| --- | --- | --- |
| Backend | The Python service in `packages/ask/`: sign-in check, limits, storage, the agent and its tools, the test set, the Render deploy | [Ask backend](ask-panel-backend.md) |
| UI | The panel in `site/`: sign-in screen, entry points, Point mode, the thread, every state, phone layout | [Ask UI](ask-panel-ui.md) |

This document holds what both sides share: the experience, the evidence each question can use, the API contract, the decisions and the stages. The [mockup](ask-panel-mock.html) shows two scenes of the panel over the real site.

The reference is the Ask page of the SCS hackathon project (Chrome & Oak): an attached-context chip above the input, suggestions that change with the context, and an inspectable "Show the query that ran". Floodlight keeps those three ideas and adds what Chrome & Oak lacked: each request there carried only the current question and alert id, so follow-ups like "How closely?" had nothing to resolve against.

## Decisions

| Question | Decision |
| --- | --- |
| Who it's for | A small circle of invited football fans; at first the owner is the only account. Answers are plain English; field names appear only under Show the math. |
| Accounts | Supabase Auth, emailed one-time code, sign-ups disabled, accounts created by the owner. |
| Changing subject | One chat continues with a "Now about · …" divider; earlier answers stay usable for follow-ups. |
| Service | Python 3.12 in `packages/ask/`, on Render's free tier. |
| Agent | OpenAI Agents SDK (`Agent`, `@function_tool`, `Runner`, a custom `Session`, `output_type`). |
| Memory | Stored by the service in Supabase Postgres, not in the browser. |
| Phones | In the first version: the chat goes full screen with ✕ to close. Nothing fancier. |
| Test set | About 12 scripted conversations, built in stage 0; also used to choose the model. |
| Limits | 5 questions a chat, 40 a day per account (UTC day), $10 a month at OpenAI. |
| Daily refresh mid-chat | Always read the latest data; draw a "Data refreshed" divider when it changes. No timestamps on answers. |
| Where the code lives | This repository: `packages/ask/` and `site/assets/ask.js` (plus its CSS). |
| Model | A small OpenAI model, chosen by running the test set on two or three candidates. |

## The experience

### Who sees it

The public site is unchanged for visitors without an account. Ask appears only after signing in; a quiet "Sign in" link sits in the footer's Project column. Nothing on the forecast pages advertises a feature visitors can't use.

### Opening the panel

Three ways in, all landing in the same panel:

1. **Ask** in the header utility row, between the status and the theme toggle. It attaches the page's main subject: the match on a match page, the tournament on Champions League, nothing elsewhere in the first version.
2. **Ask tags on frames.** Askable frames get a small "Ask" tag cut into the right end of their top border, mirroring the legend on the left. Dim until hover or focus, then amber. First version: the match page hero, the power ranking, the Champions League hero and the projected bracket.
3. **⌖ Point.** A button in the panel turns on pointing: askable items get a dashed amber outline on hover with a one-line label ("Liverpool · Defence · ▲1 since Mon"), click attaches, Esc cancels. First version: match rows, power-ranking cells (rating, attack, defence), Champions League table rows and bracket ties. Not offered on phones.

An expanded match row also gets "Ask about this match →" beside "Match page →".

### The panel

A full-height frame docked on the right, 420 px, with "Ask" as its legend. The page reflows to the remaining width. It survives hash navigation.

- **Top row:** five bulbs for the questions left in this chat, ⌖ Point, New chat, close.
- **The About ticket:** an amber-ruled box with "About", the subject in signage caps with a crest, and one dim line saying exactly which object this is ("Pre-match forecast · published 1 Nov, 07:31 UTC · result 0–1", "Power ranking · since Monday 23 Nov · ▲1", "Champions League · 10,000 simulations"). ↗ returns to it; ✕ detaches it. The source element keeps a thin amber outline while attached.
- **Thread:** questions are `›` prompt lines, answers plain mono with quoted numbers in amber. No chat bubbles.
- **Input:** a ruled box that grows as you type, placeholder naming the subject; a small ↑ send button inside the box's bottom-right corner. Enter sends, Shift+Enter adds a line. One dim line under it: "Numbers come from Floodlight's saved data, not from the language model."
- **Working state:** the status lamp and a line naming each read as it happens ("Reading fixture 560631…"), streamed from the service.
- **Motion:** slides in from the right, 260 ms ease-out, off under reduced motion.
- **Sizes:** 1200 px and up docks; 768–1199 px overlays the right of the page; below 768 px the chat is full screen with ✕.

Exact values, markup and every state are in [Ask UI](ask-panel-ui.md).

### One answer: short first, math on demand

Every answer has four parts:

1. **The lead:** two or three plain sentences that answer the question, quoting saved values.
2. **Evidence board:** a small ruled table of every number the lead used, with readable labels ("Arsenal win · published", "Elo alone", "Expected goals · forecast"). Built from tool results, not from the model's text.
3. **Show the math:** a collapsed disclosure with numbered steps and the files read. Opening it costs no question. Arithmetic comes from calculation tools, never from the language model.
4. **A provenance tag:** **Exact from saved values**, **Method, not this game's numbers** (the method explained, but the saved forecast doesn't hold the breakdown) or **Evidence, not cause** (facts near the change, with no model comparison that attributes it).

A check compares every number in the lead with the tool results (within rounding); an unmatched number fails the answer rather than reaching the reader.

### Suggestions

- **On opening:** three fixed questions per subject kind, filled from the data the page already has (listed in [Ask UI](ask-panel-ui.md)). Cheap, always answerable, no model call.
- **After each answer:** two or three follow-ups the model returns with the answer, drawn from what it just said ("How do 1.40 expected goals become 43%?"). The service drops any the attached subject's tools can't answer. Stacked `↳` buttons; pressing one sends it.

### Changing what's attached

- **Navigating doesn't change it.** The ticket and thread stay; ↗ leads back.
- **Attaching something new** replaces the ticket and draws a dashed divider, "Now about · Liverpool · Defence". Earlier turns stay in the conversation, so "compare that with the Arsenal game" still works.
- **✕ on the ticket** leaves general questions about the method ("Now about · nothing attached").
- **New chat** clears the thread and the ticket and starts a new five-question chat.
- **The daily refresh mid-chat** draws a "Data refreshed" divider before the next answer.
- A tab keeps its chat through reloads (the conversation id is in `sessionStorage`; the thread is fetched back from the service); closing the tab ends it.

## Conversation memory

Each request carries the conversation id, the current subject and the question. The service keeps the turns: question, subject, the answer's lead, and the evidence it used. A short follow-up resolves against the last answer's evidence: after "Elo agreed with the goal model", "How closely?" has the fixture (subject) and the two numbers compared (previous evidence). Tools are read-only and can be called again when the question moves on ("Who did Liverpool play?").

## Evidence by kind of question

What Floodlight publishes today, what each question can use, and where an answer has to stop.

### 1. Why did we favour a side? (match, before kickoff)

Uses the fixture row in `site/data/matches/<competition>.json`: `p` (published blend), `exp` (expected goals of the published forecast), `top` and `p_score` (likeliest scores), `call`, `btts`, `o25`, `elo`, `published`, `at`; plus the ratings run before kickoff (`site/data/history/<season>/ratings/<YYYY-MM>.json`) and the fixture's notes (`site/data/notes/<competition>.json`).

The goal model's outcome shares are recoverable to the precision of the saved probabilities. For individual domestic and Champions League match forecasts, the site uses no direct bookmaker prices. The published blend normalizes `goal_model^w_goal × Elo^w_elo` over home win, draw and away win. To reverse it, normalize `(published ÷ Elo^w_elo)^(1/w_goal)` over those same outcomes using the saved `no_odds_weights`. For Liverpool–Arsenal this gives Arsenal 43.5% from the goal model, 42.7% from Elo and 43.4% from the blend. The two displayed estimates differ by 0.8 percentage points. Only use this artifact for forecasts made on or after its `created_at`.

`exp`, `top` and `p_score` are **after** the blend: `describe_match` (`src/standing_prediction/match_forecasts.py`) rescales the Dixon–Coles score grid so its home/draw/away mass equals the blended `p`, then reads expected goals and scorelines from that grid. Answers say "the forecast expected 1.40 goals for Arsenal", never "the goal model expected 1.40". The goal model's own expected goals aren't published.

"How do 1.40 goals become 43%?" can be shown with real numbers: a Dixon–Coles grid with the league's `rho` (from `site/data/matchups.json`) on 1.07 and 1.40 gives 27.7 / 28.9 / 43.4%, the published forecast to within 0.1 point. It's a consistency check, not the model's own route, so it's tagged **Method, not this game's numbers**. Why Arsenal were expected to score 1.40 isn't saved per match; it would need an `--as-of` rerun, which is out of the first version.

### 2. Why did they lose? (match, after full time)

Adds `score`, observed `xg` with `xg_source`, `miss` (called/drew/upset and who had the better chances), `xg_p` (on-chances shares, not a forecast), the detail file `site/data/match/<season>/<competition>/<id>.json` (stats, events, shots where available), and ratings either side of the game.

Liverpool–Arsenal has ESPN xG of 1.15–0.96, and `miss` reads "called, level on chances". The answer can say Arsenal won a game whose chances were roughly even. It can't say why: there are no injuries, tactics or team news in the data, and the answer must say so. Before and after stay labelled: the forecast is "published before kickoff" or "reconstructed", exactly as the match page says.

### 3. Why did a club move in the ranking? (club × metric × week)

Uses `site/data/clubs.json` (live ratings, ranks, `window`, `league_averages`) and `site/data/history/<season>/clubs.json`, whose `weeks` each have `date` (a Monday), `cutoff` and every club's `[rating, attack, defence]`. The baseline is the last Monday frozen before the week holding `clubs.json`'s `generated_at` (`baseWeek` in `site/assets/clubs.js`), the Monday the ranking's ▲▼ arrows count from.

A good answer compares four things: the club's change, the change of the club(s) it passed, and both leagues' average change. A league-wide shift can reorder clubs who played no differently, so it has to be ruled out before a club's own games are discussed. "Who did Liverpool play?" lists the games between the baseline's `cutoff` and today, with scores and xG. Saying a game caused a share of the change needs a model fit with and without it, which nothing saves; those answers are tagged **Evidence, not cause**.

### 4. What are our Champions League predictions?

Uses `site/data/champions-league.json`: `teams` (stage chances, `title`, expected points and positions), `bracket` (`stages`, `champion`, `seeds` and its note "Illustrative permitted draw and match favorites; future pairings are hypothetical"), `n_sim`, `as_of` and `data_cutoff`; and `site/data/history/<season>/champions-league.json` for movement.

"Why does the bracket show one winner when another club has the highest title chance?": the bracket follows one permitted draw and picks each tie's favourite, while the title chance counts every simulated path. It must be answered from live data. On 2 December the bracket's champion, Arsenal, also had the highest title chance (19.3% against Barcelona's 19.1%), so the answer should say when the gap isn't there and still explain why the two can differ.

### Method questions

"How does the simulation work?", "What is Elo here?". Answered from a small method corpus taken from the Model page text, the README and the relevant PLAN.md sections, not from the model's general knowledge. Each answer names the section it used.

## API contract

The only interface between the two parts. Change it in this document first, then on both sides.

**Base URL.** `http://localhost:8787` in development; the Render URL when hosted. The site reads it, the Supabase project URL and its publishable key from `site/assets/ask-config.js` (public values only).

**Auth.** Every route except `/health` needs `Authorization: Bearer <token>`: a Supabase access token when hosted, or `ASK_DEV_TOKEN` when the service runs locally with that variable set. The service verifies it before doing anything else.

**CORS.** Allowed origins: `https://hediblk.github.io` and, in development, `http://localhost:8000` and `http://localhost:8765`.

### `GET /health`

`200 {"ok": true}`. No auth, no database or model call. The site calls it on sign-in and when the panel opens, to wake the free Render service.

### `POST /ask`

Request body:

```json
{
  "conversation_id": null,
  "subject": { "kind": "match", "competition": "premier-league", "fixture_id": 560631, "label": "Liverpool v Arsenal", "detail": "Pre-match forecast · published 1 Nov, 07:31 UTC · result 0–1" },
  "question": "Why did we favour Arsenal?"
}
```

`conversation_id` is null for a new chat; the service creates one and returns its id in the answer. `subject` may be null (nothing attached). `question` is 1–500 characters after trimming.

Checks (auth, body, conversation, subject, limits) run before any model call and fail as plain JSON errors (below). Once they pass, the response is `text/event-stream`:

- `event: status`, `data: {"text": "Reading fixture 560631…"}`: zero or more, one per tool call, in plain English.
- `event: answer`, `data: <Answer>`: exactly one, last.
- or `event: error`, `data: {"error": "<code>", "message": "<plain sentence>"}`: last, instead of an answer.

A question counts against the limits only when an `answer` event is sent.

### `GET /conversations/{id}`

Restores a chat after a reload: `200 {"conversation_id", "turns": [{"question", "subject", "answer"}], "remaining": {"chat", "day"}}`, where each `answer` is an Answer without `remaining`. `404 unknown_conversation` if the id doesn't exist or belongs to another account.

### Subject

`label` and `detail` are what the ticket showed; the service stores them for the thread's dividers but never trusts them as facts. Ids are authoritative.

| `kind` | Fields | Ticket example |
| --- | --- | --- |
| `match` | `competition` (site slug), `fixture_id` | Liverpool v Arsenal · Pre-match forecast · published 1 Nov, 07:31 UTC · result 0–1 |
| `ranking` | `club_id`, `metric` (`rating`, `attack` or `defense`), `baseline` (the Monday shown, `YYYY-MM-DD`, or null when the ranking shows no arrows) | Liverpool · Defence · Power ranking · since Monday 23 Nov · ▲1 |
| `cl` | none | Champions League · 10,000 simulations |
| `cl_club` | `club_id` | Arsenal · Champions League |
| `cl_tie` | `stage` (a key of `bracket.stages`), `team1_id`, `team2_id` | Aston Villa v Porto · Knockout play-offs |

Every subject also has `label` and `detail`.

### Answer

```json
{
  "conversation_id": "3f0c8a52-…",
  "turn": 1,
  "data_refreshed": false,
  "lead": "Both of our models leaned the same way. The goal model on its own gave Arsenal {{43.5%}} and Elo {{42.7%}}, so the forecast settled at {{43.4%}}, expecting {{1.40}} Arsenal goals to Liverpool's {{1.07}}.",
  "evidence": [
    { "label": "Arsenal win · published", "value": "43.4%", "source": "p" },
    { "label": "Goal model alone", "value": "43.5%", "source": "derived" },
    { "label": "Elo alone", "value": "42.7%", "source": "elo" },
    { "label": "Expected goals · forecast", "value": "1.07 – 1.40", "source": "exp" }
  ],
  "math": {
    "steps": [
      "For each outcome, undo Elo's contribution: `q = (p ÷ Elo^0.155832)^(1/0.844168)`",
      "Normalize the three recovered shares: `q_away ÷ (q_home + q_draw + q_away) = 0.435216`",
      "The away-win share rounds to 43.5%."
    ],
    "sources": "Premier League matches · fixture 560631 (p, elo, exp, at) · calibrated weights of 13 Oct"
  },
  "tag": "exact",
  "follow_ups": ["How do 1.40 expected goals become 43%?", "How likely was the 0–1 that happened?"],
  "remaining": { "chat": 4, "day": 39 }
}
```

- `turn`: 1-based number of this question in the chat.
- `data_refreshed`: true when the published data changed since the chat's previous answer. The revision is the `generated_at` values of `index.json` and `clubs.json`. Always false on turn 1.
- `lead`: plain text. Every quoted number is wrapped in `{{ }}`; the UI shows those amber. No other markup.
- `evidence`: 0 to 8 rows; `value` is display-ready text; `source` is the field name, shown only under Show the math.
- `math`: null when there's nothing to show (a method question). In `steps`, text in backticks is a formula.
- `tag`: `exact`, `method` or `evidence`.
- `follow_ups`: 0 to 3; none when `remaining.chat` is 0.

### Errors

Plain JSON `{"error": "<code>", "message": "<plain sentence>"}`, before the stream starts:

| Status | `error` | When |
| --- | --- | --- |
| 400 | `bad_request` | Malformed body, unknown subject kind, question empty or over 500 characters |
| 401 | `signed_out` | Missing, invalid or expired token |
| 404 | `unknown_conversation` | The id isn't this account's |
| 404 | `unknown_subject` | The ids don't match published data (a fixture or club that isn't there) |
| 429 | `chat_limit` | Five questions already answered in this chat |
| 429 | `day_limit` | 40 questions answered today (UTC) by this account |

As a stream `error` event, none of them counted:

| `error` | When |
| --- | --- |
| `ungrounded` | The answer failed the number check twice |
| `unavailable` | The model provider, the database or a data read failed |
| `spend_limit` | The provider refused for billing or quota |

## Stages

0. **Local prototype.** Service on localhost with `ASK_DEV_TOKEN` and no accounts; the panel behind `?ask=1`; match subjects only; first tools and the test set.
1. **All four subjects,** Point, follow-ups, the number check, the phone layout and every UI state, still local.
2. **Hosted.** Supabase sign-in, Render deploy, limits, spending ceiling, CORS. Record it in [ADR 0005](adr/0005-ask-service.md): [ADR 0001](adr/0001-site-model-boundary.md) assumes the browser only reads JSON, and the assistant adds a runtime service that reads the same JSON and runs no forecast model.

Both parts reach each stage together. The UI can work ahead against a stub that returns the example Answer above.

## Owner steps

Things only the owner can do, needed by stage 2:

1. Create a Supabase project. In Auth: turn off sign-ups, keep email sign-in on, and edit the sign-in email template so it sends the six-digit code (`{{ .Token }}`). Create your own user.
2. Create an OpenAI project used only by this service, with prepaid auto-recharge off and a $10 monthly project spend limit. Enable hard enforcement and allow for the provider's enforcement delay.
3. Create the Render web service from this repository, root `packages/ask`, and set the environment variables listed in `packages/ask/.env.example`.
4. Put the Render URL, Supabase URL and Supabase publishable key in `site/assets/ask-config.js`.

## Later

- Subjects on Tables (race chart, stakes), club pages, What if, Backtest and Model.
- Charts inside answers; the first version uses ruled boards only.
- Model reruns for causes (`--as-of` comparisons, with and without one match).
- Streaming the lead as it's written.
- Other sports.
