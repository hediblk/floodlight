---
status: accepted
date: 2026-12-11
supersedes: "ADR 0005's chat storage in Supabase Postgres, and the platform plan's move of Ask to a Worker"
---

# Keep Ask on Render and store its chats in D1

[ADR 0005](0005-ask-service.md) kept Ask's chats in Supabase Postgres. The [platform plan](../platform-plan-2026-12-10.md#task-3-ask-on-render-with-chats-in-d1) meant to move Ask to a Python Worker with chats in D1, and that move needs Workers Paid. Sign-in already moved to Clerk ([ADR 0008](0008-clerk-sign-in.md)), so Supabase only held chats.

## Decision

- **Ask stays a FastAPI app on Render's free tier.** The Worker port is parked. It costs about five days of work and $5 a month. For an invite-only group, Render's cold starts are acceptable. Revisit the port if Ask goes public or Render's free tier changes.
- **Chats live in the shared D1 database `floodlight`,** in `ask_conversations`, `ask_turns` and `ask_agent_sessions` ([schema](../../packages/ask/src/floodlight_ask/d1-schema.sql), later consolidated per [ADR 0010](0010-consolidated-architecture.md)). The refresh's `football_` tables share the database. JSON is stored as text.
- **The service calls D1's HTTP query API** with `httpx` and a token limited to D1 edit on the account. Each request sends one batch of bound statements, and D1 runs a batch as one transaction. A turn makes two calls: one load before the agent runs and one save after it.
- **Limits without open transactions.** The service checks both limits before the turn. The save batch writes the turn only while the user is under the day limit, and the `(conversation_id, n)` key rejects a duplicate turn from a concurrent request.
- **No data moved.** The chats in Supabase were test runs. D1 started empty.

## Consequences

Supabase leaves the stack once its project is deleted. A rare concurrent turn can spend tokens on an answer that isn't saved.
