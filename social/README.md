# Floodlight Instagram templates

Render local HTML previews and 1080×1350 PNG carousels (plus optional silent 4:5 MP4 for the Champions League table scenario) from published `site/data/` JSON for the [editorial plan](EDITORIAL.md).

## Quick start

```sh
scripts/state.sh pull
PYTHONDONTWRITEBYTECODE=1 uv run --no-project --python 3.12 --with playwright==1.57.0 python -m playwright install chromium
PYTHONDONTWRITEBYTECODE=1 uv run --no-project --python 3.12 --with playwright==1.57.0 python social/render.py
```

Add `--with imageio-ffmpeg==0.6.0` and `--video` to also export `out/social/champions-league/table-animation.mp4`. Outputs write under `out/social/{power-ranking,weekend-preview,champions-league}/` with offline `index.html` and numbered PNGs.

## New edition

Copy [edition.json](edition.json), update the keys for the carousel you want, and run `python social/render.py --edition path/to/edition.json --out out/social-new`:

- **`ranking_week`:** Monday from `site/data/history/<season>/clubs.json` compared to the previous snapshot (top 10 + fixed attack 80–100 / defence 70–100 chart highlighting top 3 movers).
- **`fixtures`:** Up to 5 `competition-slug:fixture-id` entries; optional `forecast_revision` (Git SHA or post-2026-12-10 R2 archive date `YYYY-MM-DD`; omit for current local data) and `stakes` (`[club_id, metric]`).
- **`ucl`:** League-phase `matchday` (1–7) and up to 5 numeric fixture IDs from a pre-round snapshot (`ucl.forecast_revision`, optional `ucl.stakes` by fixture ID). Applies each saved `call` scoreline using UEFA interim tie-breakers.

Layout lives in [carousel.html](carousel.html); typefaces are bundled under [fonts/](fonts/) (OFL); crests use `site/assets/crests/`.
