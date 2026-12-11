# Ask UI

Part two of the [Ask panel plan](ask-panel-plan-2026-12-02.md): the panel in the static site. The [backend part](ask-panel-backend.md) is built at the same time, against the plan's API contract. The [mockup](ask-panel-mock.html) shows the docked panel in two scenes; serve the repository root (`python3 -m http.server 8766`) and open `http://localhost:8766/docs/ask-panel-mock.html`.

Follow [DESIGN.md](../DESIGN.md) throughout: existing tokens only, no new colours, no filled amber plate (Kick off on What if stays the only one), state-only motion.

## Scope

**Owns:** `site/assets/ask.js`, `site/assets/ask-config.js`, `site/assets/ask-stub.js`, an "Ask" section at the end of `site/assets/style.css`, small hooks in `site/index.html`, `main.js` and the renderers that hold askable items (`match.js`, `matches.js`, `clubs.js`, `tables.js` or wherever the Champions League table and bracket are drawn), the DESIGN.md entries, and the browser check.

**Doesn't touch:** `packages/`, `src/`, published data, model outputs.

## Loading

- Visitors who aren't signed in load nothing new except the header button and a few lines in `main.js`.
- `main.js` imports `./ask.js` when a session is stored, when the URL has `?ask=1`, or when the header button is clicked. Use `import("./ask.js")` with double quotes so `scripts/stamp_assets.py` versions it.
- The CSS goes in `style.css` (stamped with everything else), under a `/* Ask */` heading. All selectors start with `.ask` or `.ask-`.
- `ask-config.js` exports the hosted `API` URL, Clerk's publishable keys (`CLERK_KEY` for production, `CLERK_DEV_KEY` for local tests) and the pinned `CLERK_SCRIPT` URL. Public values only.
- `?ask=1&askStub=1` loads `ask-stub.js` instead of calling the service: canned answers, status lines and every error state, so the UI and the browser check don't depend on the backend.

## Sign-in

Clerk's browser script ([ADR 0008](adr/0008-clerk-sign-in.md)), added as a script tag by `ask-client.js` only when a stored session or a sign-in needs it. The panel keeps its own form and uses none of Clerk's UI.

| Step | Call |
| --- | --- |
| Send code | `Clerk.client.signIn.create({ identifier })`, then `prepareFirstFactor({ strategy: "email_code" })` |
| Verify | `signIn.attemptFirstFactor({ strategy: "email_code", code })`, then `Clerk.setActive` |
| Token | `Clerk.session.getToken()` on each request, which Clerk refreshes. On a `401`, fetch a fresh token once before showing the expired state. |
| Sign out | `Clerk.signOut` with a callback, so the page stays put, then clear storage |

`localStorage` keeps only a marker under `floodlight.ask.session` (`{ clerk: true, user: { id } }`), so `main.js` knows to load Ask. Clerk holds the session itself. On localhost, `?ask=1` without the stub uses the development token and sends questions to the local service at port 8787. `?ask=1&askClerk=1` signs in through Clerk's development instance instead.

**Header:** one button beside the theme toggle. It reads "Sign in" when signed out and "Ask" when signed in, and opens the panel either way. "Sign out" is a dim text button at the bottom of the chat.

**Sign-in screen:** the panel itself, legend "Sign in", no ticket.

1. Email: a ruled input like the Ask box, placeholder "Email", and an outline button "Send code" (signage caps, `--rule` border, amber border on hover). Below, dim: "Accounts are by invitation."
2. Code: "Code sent to h…@…" in dim mono, a numeric input for Clerk's 6-digit email codes (`inputmode="numeric"`, `autocomplete="one-time-code"`), "Sign in", and a dim "Use a different email" link.

Errors appear as one line under the input in `--red`, plain English:

| Case | Line |
| --- | --- |
| Email isn't an account (Clerk refuses because access is invite-only) | That email has no Floodlight account. |
| Wrong code | That code doesn't match. Check the latest email. |
| Expired code | That code has expired. Send a new one. |
| Too many tries (429) | Too many tries. Wait a minute and send a new code. |
| Network | Couldn't reach sign-in. Check your connection. |

After signing in, the panel switches to the empty Ask state and pings `/health`.

## Entry points

| Entry | Where | Attaches |
| --- | --- | --- |
| Header **Ask** | `.utility`, between the status and the theme toggle; signage caps 13 px, `--dim`, amber on hover; `aria-expanded` follows the panel | The match on `#match/…`, the tournament on `#champions-league`, nothing elsewhere |
| Frame **Ask** tag | Match page hero (`.mp-hero`), Power ranking frame, Champions League hero (`#hero` on `#champions-league`), `#bracket-frame` | The frame's subject: the match, nothing (opens Point on the ranking), the tournament, the tournament |
| ⌖ Point | Panel top row | One item: a match row, a power-ranking rating, attack or defence cell, a Champions League table row, a bracket tie |
| "Ask about this match →" | Expanded match row, before "Match page →" | That match |

**Frame tag:** a `<button class="ask-tag">Ask</button>` placed like the legend but at the right end of the top border: `position: absolute; top: -0.65em; right: 12px; padding: 0 8px; background: var(--bg)`, signage caps 11 px, letter-spacing .18em, `--dim`, `--amber-t` on hover or focus. Present only when signed in.

**Askable items** carry `data-ask` with the subject's JSON (kind, ids, label, detail), written by their renderers. Point mode and the tags read only `data-ask`, never scrape text.

## The panel

### Layout

| Width | Behaviour |
| --- | --- |
| ≥ 1200 px | Docked: `position: fixed; top: 0; right: 0; bottom: 0; width: 420px`. `body.ask-open .page` gets `margin-right: 420px`; charts redraw at their measured width (trigger the existing resize path). |
| 768–1199 px | Overlay: same box with a `box-shadow` on its left edge, the page doesn't reflow. Point collapses the panel to its controls until a target is picked or Point is canceled. |
| < 768 px | Full screen: `inset: 0`, above the header, page scroll locked. ✕ at top right is the only way out (plus browser back, see below). No ⌖ Point. |

It survives hash navigation. On phones, opening the panel pushes a history entry so the back button closes it.
Returning to an attached item closes the panel on tablets and phones so the source is visible. The conversation stays available when Ask is reopened.

### Anatomy and values

From the mockup's CSS, which is the reference:

```css
.ask { background: var(--bg); border-left: 1px solid var(--rule); display: flex; flex-direction: column; padding: 14px 16px 12px; }
.ask-frame { border: 1px solid var(--rule); flex: 1; min-height: 0; display: flex; flex-direction: column; padding: 0 14px 12px; margin: 0; }
.ask-frame > legend { font: 800 13px/1 var(--sign); letter-spacing: .2em; text-transform: uppercase; color: var(--ink-2); padding: 0 10px; margin-left: -4px; }

/* top row */
.ask-top { display: flex; align-items: center; gap: 10px; margin: 6px 0 12px; }
.ask-budget i { width: 8px; height: 8px; border-radius: 50%; background: var(--bulb-off); }   /* five, gap 4px */
.ask-budget i.on { background: var(--amber); box-shadow: 0 0 6px var(--amber); }
.ask-budget span { color: var(--dim); font-size: 11px; margin-left: 6px; }                      /* "4 left" */
.ask-btn { font: 700 13px/1 var(--sign); letter-spacing: .12em; text-transform: uppercase; color: var(--dim); background: none; border: 1px solid var(--rule); height: 28px; padding: 0 10px; }
.ask-x { color: var(--dim); background: none; border: 0; font-size: 16px; }

/* ticket */
.ask-ticket { border: 1px solid var(--amber); padding: 10px 12px; display: grid; grid-template-columns: 1fr auto; gap: 2px 10px; }
.ask-ticket .lbl { font: 700 11px/1 var(--sign); letter-spacing: .18em; text-transform: uppercase; color: var(--amber-t); }
.ask-ticket .who { font: 800 18px/1.1 var(--sign); letter-spacing: .06em; text-transform: uppercase; color: var(--ink); display: flex; align-items: center; gap: 8px; }  /* crest 18px */
.ask-ticket .sub { color: var(--dim); font-size: 11px; grid-column: 1 / -1; }
.ask-ticket .acts a { color: var(--dim); font-size: 12px; }                                     /* ↗ and ✕ */

/* thread */
.ask-thread { flex: 1; overflow: auto; margin: 12px -4px 0; padding: 0 4px; }
.ask-q { color: var(--ink-2); margin: 14px 0 8px; }
.ask-q::before { content: "› "; color: var(--amber); }
.ask-a { color: var(--ink); font-size: 12.5px; line-height: 1.6; }
.ask-a .n { color: var(--amber-t); font-weight: 700; }
.ask-ev { width: 100%; border-collapse: collapse; margin: 10px 0 0; font-size: 11.5px; }
.ask-ev td { border-top: 1px solid var(--rule-2); padding: 6px 0; color: var(--ink-2); }
.ask-ev td.v { text-align: right; color: var(--ink); font-variant-numeric: tabular-nums; }
.ask-tag-v { display: inline-block; font: 700 11px/1 var(--sign); letter-spacing: .14em; text-transform: uppercase; color: var(--green-t); border: 1px solid var(--rule); padding: 4px 6px; margin-top: 8px; }  /* exact */
.ask-tag-v.part { color: var(--amber-t); }                                                       /* method, evidence */
.ask-fu { display: flex; flex-direction: column; gap: 6px; margin: 12px 0 4px; }
.ask-fu button { text-align: left; font: 400 12px/1.3 var(--mono); color: var(--ink-2); background: none; border: 1px solid var(--rule); padding: 8px 10px; }
.ask-fu button::before { content: "↳ "; color: var(--dim); }
.ask-divider { display: flex; align-items: center; gap: 8px; margin: 18px 0 6px; color: var(--dim); font: 700 11px/1 var(--sign); letter-spacing: .16em; text-transform: uppercase; }
.ask-divider::before, .ask-divider::after { content: ""; flex: 1; border-top: 1px dashed var(--rule); }
.ask-working { color: var(--dim); font-size: 11.5px; margin-top: 8px; }                         /* .lamp before the text */

/* input */
.ask-in { margin-top: 8px; }
.ask-in .box { position: relative; border: 1px solid var(--rule); background: var(--panel); }
.ask-in .box:focus-within { border-color: var(--amber); }
.ask-in textarea { display: block; width: 100%; box-sizing: border-box; background: none; border: 0; outline: 0; color: var(--ink); font: 400 12.5px/1.5 var(--mono); padding: 8px 40px 8px 10px; resize: none; min-height: 40px; max-height: 120px; }
.ask-in .send { position: absolute; right: 6px; bottom: 6px; width: 26px; height: 26px; display: grid; place-items: center; background: none; border: 1px solid var(--rule); color: var(--dim); font-size: 13px; padding: 0; }
.ask-in .send.ready { border-color: var(--amber); color: var(--amber-t); }
.ask-in .fine { display: block; color: var(--dim); font-size: 10.5px; line-height: 1.4; margin-top: 6px; }
```

Light mode needs nothing extra: every value is a token.

### Rendering an answer

- **Lead:** escape the text, then turn each `{{…}}` into `<span class="n">…</span>`. No other markup is honoured.
- **Chart:** between the lead and the board when the answer has one (`ask-chart.js`). A `line` chart is drawn at the thread's measured width in the race chart's style: club colours, a keyed legend whose entries fade the other lines, and a tooltip with each saved day's values. A `bar` chart is a list of chance meters with the display value at the right, red for relegation. Both redraw on resize and theme change.
- **Evidence board:** one row per item, label and value; `source` isn't shown here.
- **Tag:** under the board. The earlier Show the math disclosure was removed on 7 Dec 2026: its file paths and field names meant nothing to readers.
- **Tag text:** `exact` → "Exact from saved values"; `method` → "Method, not this game's numbers"; `evidence` → "Evidence, not cause".
- **Follow-ups:** under the newest answer only; earlier ones are removed when a new question is sent.
- **Attached element:** while the ticket's subject is on screen, its element gets `outline: 1px solid var(--amber); outline-offset: 2px`.

### Opening suggestions

Three per subject, filled from data the page already has, shown as `↳` buttons in the empty thread. They disappear once the first question is sent.

| Subject | Suggestions |
| --- | --- |
| Match, not played | Why do we favour {favourite}? (Why is this so close? when no outcome is above 40%) · How did Elo see it? · What's the likeliest score? |
| Match, finished | Why did we favour {favourite}? · How likely was the {score} that happened? · Did {winner} deserve it on chances? (Who had the better chances? after a draw) |
| Ranking cell, moved | Why did {club} move {up/down} on {metric}? · Who did they pass? (Who passed them? when down) · Which games are in this change? |
| Ranking cell, no move | Why is {club} {rank} on {metric}? · Who's just above them? · Which games are in this week? |
| Champions League | Who are the favourites and why? · Why does the bracket show {champion} winning? · What changed since last week? |
| Champions League club | What are {club}'s title chances built on? · How likely are they to reach the last 16? · What changed since last week? |
| Bracket tie | Why are {winner} favourites here? · How close is this tie? · How was this pairing chosen? |
| Nothing attached | How does the simulation work? · What is Elo here? · Where does the xG come from? |

## States

Use the local stub to exercise these states without calling the Ask service.

| State | What shows |
| --- | --- |
| Signed out | The header button reads "Sign in". No frame tags. |
| Signing in | The sign-in screen and its errors (above). |
| Waking | If `/health` hasn't answered in 1.5 s: working line "Waking the service · up to a minute". The input works; a question sent meanwhile waits and goes once the service answers. After 90 s: "The service didn't wake. Try again in a minute." with Retry. |
| Empty, nothing attached | A dashed `--rule` ticket: "Nothing attached" and the dim line "⌖ Point at a number, or ask about the method". Three method suggestions. |
| Empty, subject attached | The ticket and three opening suggestions. Placeholder "Ask about this match…", "Ask about Liverpool's defence…", "Ask about the Champions League…". |
| Working | The question appears at once. Status lines replace each other in one working line with the lamp lit. Send is disabled; typing still works. |
| Answer | Lead, board, tag, follow-ups. Bulbs update from `remaining.chat`. |
| Subject changed | Divider "Now about · {label}" before the next question. |
| Ticket detached | Divider "Now about · nothing attached". |
| Data refreshed | When an answer has `data_refreshed`, a "Data refreshed" divider goes above it. |
| Chat used up | All bulbs dark, no follow-ups. The input is replaced by "That's five questions for this chat." and an outline "New chat" button. |
| Day used up | Input disabled with "You've used today's 40 questions. Ask opens again at 00:00 UTC." |
| Few left today | When `remaining.day` ≤ 5, the fine line reads "{n} questions left today". |
| Expired sign-in | After a failed refresh: "Your sign-in expired." with "Sign in", which opens the sign-in screen in place. The typed question is kept and sent after signing in. |
| `ungrounded` | Under the question, dim: "Couldn't attach the supporting evidence for that answer. Not counted." and Retry. |
| `unavailable` or network | "The service didn't answer. Not counted." and Retry. |
| `spend_limit` | Input disabled: "Ask is paused until next month." |
| `unknown_subject` | "That item isn't in today's data any more." The ticket detaches. |
| Restoring after reload | Working line "Loading this chat…", then the thread from `GET /conversations/{id}`, dividers rebuilt from each turn's subject and `data_refreshed`. On 404, start empty without a message. |
| Point mode | ⌖ Point outlined amber with `aria-pressed="true"`; the page cursor is a crosshair; askable items get `outline: 1px dashed var(--amber); outline-offset: 2px` on hover with a one-line label chip (signage caps 11 px on `--panel`, `--rule` border) above the item. Click attaches and leaves Point mode; Esc or ⌖ again cancels. Clicks on anything else do nothing. |

Questions over 500 characters can't be sent; a dim counter appears in the fine line from 400.

## Interaction

- **Keyboard:** Enter sends, Shift+Enter adds a line. Esc leaves Point mode; on phones Esc closes the panel. Tab order: top row, ticket actions, thread buttons, input, send.
- **Focus:** opening the panel focuses the input (the email field when signing in). Closing returns focus to whatever opened it.
- **Screen readers:** the panel is `<aside aria-label="Ask">` (`role="dialog" aria-modal="true"` when full screen on phones). New answers are announced through a visually hidden `aria-live="polite"` region holding the lead only. Bulbs have `aria-label="4 of 5 questions left"`.
- **Motion:** slides in from the right with `transform`, 260 ms ease-out, the day strip's existing curve; none under `prefers-reduced-motion`. Nothing else animates.
- **New chat** clears the thread, the ticket and `sessionStorage`, and resets the bulbs to five. It doesn't ask for confirmation.
- **Closing** the panel keeps the chat; reopening shows it as it was.

## Documentation

- DESIGN.md: the Ask panel, the frame Ask tag (the right-hand twin of the legend), the About ticket, the dashed thread divider, Point mode's dashed outline, and the panel slide in the motion list.
- `docs/site-data-contract.md` is unaffected: Ask reads no new site files.

## Checks

- Run `scripts/check_site.py --site site` and `scripts/validate_site_data.py --data site/data` for the public site. Signed-out pages load the chat module only when the header button is used.
- Serve `site/` on localhost and open `?ask=1&askStub=1#match/premier-league/560631` for the sample evidence board. Check the docked, overlay and full-screen layouts in both themes.
- Add `&askGuest=1` to preview email-code sign-in. Any sample email works except those starting with `uninvited`. Use `12345678` to sign in or `00000000` to show an expired code.
- With nothing attached, a question containing "moved", "since" or "over the season" returns the sample line chart; the fixture 560631 answer carries the sample bar chart.
- Add `&askCase=refreshed` to show a refresh divider on the second answer. Set `askCase` to `wake`, `wake_timeout`, `few`, or an API error such as `ungrounded` to exercise those states. The stub clears retryable failures after the first attempt.
- For a real local run, serve the site on `http://localhost:8000` or `http://localhost:8765`. Start the Ask service on port 8787 and open `?ask=1` without the stub. Enter the development token and ask a question from a match page.
