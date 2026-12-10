---
status: accepted
date: 2026-12-10
deployed: 2026-12-10
supersedes: "ADR 0005: GitHub Pages serves the static site"
---

# Serve the site from Cloudflare at floodlightstats.com

The site moves from `hediblk.github.io/floodlight` to `floodlightstats.com`. The domain names no sport because tennis is planned next to football. Everything else in [ADR 0005](0005-ask-service.md) still applies: the Ask service reads the same published JSON, now from `https://floodlightstats.com/data`.

## Decision

- Cloudflare Registrar holds the domain. Cloudflare DNS serves it, and an assets-only Worker named in [wrangler.jsonc](../../wrangler.jsonc) serves `site/`. Static asset requests are free and unlimited.
- After the initial deploy, the [site workflow](../../.github/workflows/site.yml) handles production updates. It runs `wrangler deploy` after validation, asset stamping and the browser check. Cloudflare's Git integration is disabled.
- Deploys happen on three triggers: the daily refresh, a manual run, and a push to `main` that changes `site/**`, `wrangler.jsonc` or the workflow itself. Pull requests and other merges never deploy. Other workflows, such as the planned Instagram and X posting, live in this repository with their own triggers. They redeploy the site only when they commit under `site/`.
- A one-off workflow published a redirect page to GitHub Pages after cutover, as both the index and the 404 page. Old links, including hash routes and data paths, forward to the same path on the new domain. The deployed page stays live; the workflow and page were then removed and can be restored from commit 7830f6e. Keep GitHub Pages turned on, or old links break.
- Site analytics use the EU PostHog project that already holds Ask traces. The snippet in `site/index.html` reports only on `floodlightstats.com` and keeps state in memory without cookies. Every page load counts as a new visitor.

## Consequences

- GitHub uses the repository secrets `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`. The token can edit Workers scripts in the site account and routes in the `floodlightstats.com` zone.
- On Render, set `ASK_ALLOWED_ORIGINS=https://floodlightstats.com,https://hediblk.github.io` and `ASK_DATA_URL=https://floodlightstats.com/data`. In Supabase Auth, use `https://floodlightstats.com` as the Site URL.
- The free Workers plan allows 20,000 files per deploy; `site/` has about 1,050. Tennis exports should group matches into per-tournament files rather than one file per match. If the count nears the limit, the $5 monthly plan raises it to 100,000.
- Cloudflare serves assets with revalidating cache headers. Daily data stays fresh without a `_headers` file, and stamped asset URLs already change whenever code changes.

## Cutover

The first deploy used a validated, stamped copy of `site/`. The apex served the homepage, the published JSON and a match deep link before the merge. GitHub Actions takes over deployments on merge.

The cutover procedure verifies the first GitHub Actions deploy and its data, updates Ask's hosting settings, then ran the one-off redirect workflow and checked the old homepage and match links.
