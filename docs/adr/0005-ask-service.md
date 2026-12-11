---
status: accepted
superseded_in_part_by: "ADR 0008 (sign-in), ADR 0009 (chat storage)"
date: 2026-12-02
---

# Explain published forecasts through a separate Ask service

The Ask panel needs a signed-in chat, short follow-ups and evidence for quoted numbers. The [Ask panel plan](../ask-panel-plan-2026-12-02.md) defines that experience and the API. Extend the boundary in [ADR 0001](0001-site-model-boundary.md) with a separate runtime reader of the same published JSON.

GitHub Pages continues to serve the static site and the forecast artifacts. Scheduled refresh still builds and validates those artifacts. The Ask service reads the published files, identifies their revision and does small deterministic calculations on saved values. It runs no forecasts and writes no model or site data. Tool output supplies the evidence board and working. The agent copies displayed values into its answer and labels the limits of the underlying evidence.

Render runs the Python service independently of publishing. Its free tier is sized for the invited group and can take time to wake. Supabase handles invited email-code sign-in and durable Postgres storage. [ADR 0008](0008-clerk-sign-in.md) moves sign-in to Clerk, and [ADR 0009](0009-ask-chats-in-d1.md) moves chats to Cloudflare D1. The service verifies Supabase signing keys, then checks conversation ownership and records answers and agent history together. The `ask` schema stays private to the backend's database role. Limits count successful turns. The browser receives the Supabase publishable key. Render holds the only OpenAI project key used by Ask and keeps the database credentials in its environment.

The [service README](../../packages/ask/README.md) covers local development and deployment.
