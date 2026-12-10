---
status: accepted
date: 2026-12-10
supersedes: "ADR 0005: GitHub Pages serves the static site"
---

# Serve the site from Cloudflare at floodlightstats.com

The site moves from `hediblk.github.io/floodlight` to `floodlightstats.com`. The domain names no sport because tennis is planned next to football. Everything else in [ADR 0005](0005-ask-service.md) still applies: the Ask service reads the same published JSON, now from `https://floodlightstats.com/data`.

## Decision

- Cloudflare Registrar holds the domain. Cloudflare DNS serves it, and an assets-only Worker named in [wrangler.jsonc](../../wrangler.jsonc) serves `site/`. Static asset requests are free and unlimited.
- Only the [site workflow](../../.github/workflows/site.yml) deploys, with `wrangler deploy` after the existing validation, asset stamping and browser check. It never uses Cloudflare's Git integration. That integration would redeploy on every push to `main`, including data commits and unrelated workflows.
- Deploys happen on three triggers: the daily refresh, a manual run, and a push to `main` that changes `site/**`, `wrangler.jsonc` or the workflow itself. Pull requests and other merges never deploy. Other workflows, such as the planned Instagram and X posting, live in this repository with their own triggers. They redeploy the site only when they commit under `site/`.
- [pages-redirect.yml](../../.github/workflows/pages-redirect.yml) runs once after cutover. It publishes [redirect/index.html](../../redirect/index.html) to GitHub Pages as both the index and the 404 page. Old links, including hash routes and data paths, then forward to the same path on the new domain.
- Site analytics use the PostHog project that already holds Ask traces. The snippet in `site/index.html` reports only on `floodlightstats.com` and keeps state in memory, so it stores no cookies and needs no consent banner. Every page load counts as a new visitor.

## Consequences

- GitHub needs the repository secrets `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`. Scope the token to editing Workers scripts and routes in the one account and zone.
- Render's `ASK_ALLOWED_ORIGINS` must list `https://floodlightstats.com`. Keep `https://hediblk.github.io` until the redirect is live. `ASK_DATA_URL` switches to `https://floodlightstats.com/data` once the first Cloudflare deploy succeeds.
- The free Workers plan allows 20,000 files per deploy; `site/` has about 1,050. Tennis exports should group matches into per-tournament files rather than one file per match. If the count nears the limit, the $5 monthly plan raises it to 100,000.
- Cloudflare serves assets with revalidating cache headers. Daily data stays fresh without a `_headers` file, and stamped asset URLs already change whenever code changes.

## Cutover

1. Register `floodlightstats.com` in the Cloudflare account that will own the site.
2. Add the two GitHub secrets, then merge this change. The push run deploys and attaches the domain.
3. Check the live site, then update both Render variables.
4. Run **Redirect old Pages URL** once from the Actions tab.
