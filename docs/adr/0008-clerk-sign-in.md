---
status: accepted
date: 2026-12-11
supersedes: "ADR 0005's sign-in: Supabase email codes and Supabase JWT checks"
---

# Sign in to Ask with Clerk

[ADR 0005](0005-ask-service.md) gave Ask invited email-code sign-in through Supabase Auth, and the service checked Supabase JWTs. The [platform plan](../platform-plan-2026-12-10.md#task-3-ask-on-render-with-chats-in-d1) moves Ask to Cloudflare, where Clerk handles sign-in and Supabase goes. Moving Ask to a Worker waits on Workers Paid. Sign-in does not depend on that move, so it switches first and the move later changes only the server.

## Decision

- **Clerk application "Floodlight".** Email verification codes only, with no passwords and no social logins. Access mode is invite-only. The owner adds each account in the Clerk dashboard under **Users**. The production instance runs on `clerk.floodlightstats.com`. The development instance (`fast-gannet-2856.clerk.accounts.dev`) serves local testing.
- **DNS.** Cloudflare holds Clerk's six records, all DNS only: `clerk` and `accounts` (Frontend API and account portal), plus `clkmail`, `clk._domainkey`, `clk2._domainkey` and `_dmarc` for email. Clerk sends the sign-in emails from `floodlightstats.com` on its free plan.
- **Browser.** `ask-client.js` loads Clerk's browser script, pinned in `ask-config.js`, from a script tag only when a stored session or a sign-in needs it. Ask's own form calls `signIn.create`, `prepareFirstFactor` and `attemptFirstFactor`, so the panel looks the same as before. Requests carry `Clerk.session.getToken()`, which Clerk refreshes itself. The site keeps no build step.
- **Service.** `auth.py` checks Clerk session tokens with `pyjwt` against `<CLERK_ISSUER>/.well-known/jwks.json`. It requires RS256 and checks the signature, `exp`, `nbf`, the issuer, `azp` against `ASK_ALLOWED_ORIGINS`, and a `user_` subject. Public keys are enough to verify tokens, so the service holds no Clerk secret key.
- **Chats.** They stayed in Supabase Postgres at first. [ADR 0009](0009-ask-chats-in-d1.md) later moved them to D1, with Ask kept on Render. Clerk user IDs are strings, so `ask.conversations.user_id` becomes `text`. The migration, now only in git history, kept each Supabase owner in `supabase_user_id`, so it can be reversed. The chats from before the switch were test runs and stay with their Supabase owner, unread.
- **Traces.** PostHog now attributes traces to the Clerk user ID.

## Consequences

Sign-in looks unchanged for users. Supabase Auth can be switched off once Clerk works live. The Supabase database stays until the port. The Worker port reuses the same Clerk instance and token check.

Clerk's script is about 330 KB. It loads only for visitors who sign in or are already signed in.
