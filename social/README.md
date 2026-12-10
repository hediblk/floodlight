# Floodlight Instagram templates

The templates produce local previews and upload files for the [editorial plan](EDITORIAL.md). They read the published Floodlight JSON, so you can use them with Codex, Claude or directly from a terminal without rerunning the forecasts.

## Quick start

Use a checkout with Git history, Python 3.12 and [uv](https://docs.astral.sh/uv/). Install Playwright's Chromium build once on a new machine. Run the commands from the repository root; the first fetches the published data, which is kept in R2 rather than Git.

```sh
scripts/state.sh pull
PYTHONDONTWRITEBYTECODE=1 uv run --no-project --python 3.12 --with playwright==1.57.0 python -m playwright install chromium
PYTHONDONTWRITEBYTECODE=1 uv run --no-project --python 3.12 --with playwright==1.57.0 python social/render.py
```

Open `index.html` in one of the output folders. Each folder contains the slides in posting order as numbered 1080 × 1350 PNGs. The HTML embeds its fonts, assets and data for offline review.

| Folder under `out/social/` | Included sample |
| --- | --- |
| `power-ranking/` | The 30 November 2026 top 10 and an attack–defence chart against the previous week. |
| `weekend-preview/` | A cover and five fixtures using forecasts published on 4 December 2026. |
| `champions-league/` | A cover, four featured matches and a table scenario using all 18 Matchday 6 picks from 6 December 2026. |

The preview and export folders under `out/` are ignored by Git. If Git cannot find a sample revision in a shallow checkout, fetch the missing history before rendering that sample.

## Champions League table animation

The Champions League gallery has a **Play table scenario** button below the last slide. Add the video encoder and `--video` to export the same slide as a silent 4:5 MP4 alongside the PNGs.

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --no-project --python 3.12 --with playwright==1.57.0 --with imageio-ffmpeg==0.6.0 python social/render.py --video
```

Use `table-animation.mp4` in place of the last PNG for a mixed-media carousel. Both show the same scenario. The browser version can replay the motion. The HTML and PNGs need only Playwright with Chromium.

## Make a new edition

1. Open the current `site/data/` exports and check each relevant competition's forecast timestamp and fixture status. Preview posts use a saved forecast from before kickoff. For a historical post, record a Git revision from the intended forecast date.
2. Copy [edition.json](edition.json) and keep the keys for the carousel you want. Replace the sample values with your dates, fixture IDs and optional stakes choices.
3. Run the renderer with `--edition path/to/edition.json --out out/social-new`. Use a new output folder for the week so the draft and its input file can be kept together.
4. Review the HTML and numbered exports on a phone. Compare the displayed fixture, kickoff in UTC, forecast date, probabilities and stakes against the saved data. Verify the last video frame when exporting MP4. Prepare the caption and send the draft for review.

For repeat work, give Codex or Claude the output you want and the source date. For example, "Draft the Friday weekend preview for [date] using the saved forecasts. Pick four or five fixtures, include [clubs], use the social template, and save the caption and exports under `out/social-[date]/` for review."

### Edition fields

- **Power ranking.** Set `ranking_week` to a Monday listed in `site/data/history/<season>/clubs.json`. The carousel compares that week's frozen snapshot with the previous available snapshot. The table displays the top ten, with ties sharing a rank. The chart magnifies the same region every week (attack 80–100, defence 70–100) and highlights up to three top-ten clubs with the largest combined movement on the two axes in that window. Its labels show changes in rating points.
- **Weekend preview.** List up to five `fixtures` as `competition-slug:fixture-id` in slide order. Find them in `site/data/matches/<competition-slug>.json`. `forecast_revision` pins the data to an archived Git commit, as with the Friday 4 December 2026 example. For data after 10 December 2026, which is no longer in Git, use the date of a stored archive instead, such as `2026-12-14`. Each day keeps its last refresh for 90 days, and Mondays are kept indefinitely. Omit it to use the current local exports. The optional `stakes` object picks a saved stake for a particular fixture by `[club_id, metric]` (`title`, `ucl`, or `releg`). The default picks the largest percentage-point swing for either side when all three scenarios are present. A fixture with no eligible saved stake still has a forecast card.
- **Champions League.** In `ucl`, provide a league-phase `matchday` from 1 to 7 and up to five numeric fixture IDs in slide order. The renderer needs the published standings and all 18 saved picks from a snapshot before the round's first kickoff. Set `ucl.forecast_revision` to replay an archive, or omit it to use the local exports. The example uses Matchday 6 and the 6 December 2026 snapshot. The calculation applies each forecast's saved `call` scoreline, which comes from its most likely outcome. It applies [UEFA's interim tiebreakers](https://www.uefa.com/uefachampionsleague/news/0291-1bd88ae04870-e1e038c319e3-1000--champions-league-league-phase-standings-how-t/) and gives teams still level a shared rank. Tied clubs are displayed alphabetically by the names in Floodlight. Matchday 8 uses final-round tiebreakers and needs a separate implementation. The optional `ucl.stakes` object selects a saved `top8`, `top24` or `title` stake by fixture ID.

The editable layout is [carousel.html](carousel.html). The typefaces are Big Shoulders Display and JetBrains Mono, distributed under the OFL notices in [fonts/](fonts/). Crests are the local Floodlight site assets for these mockups.
