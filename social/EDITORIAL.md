# Floodlight's Instagram plan

Give fans one football question worth arguing about, then show the evidence. Before kickoff, explain what a result could change. Afterward, show what happened against the forecast Floodlight actually published. The timestamped forecasts, season simulations and attack–defence ratings give the account material for both.

## Weekly schedule

| When | Format | What goes in it |
| --- | --- | --- |
| Monday on Champions League weeks | Matchday carousel | Feature three to five games with win, draw and loss probabilities, one line on the stakes and the score pick. Close with the table animation around the top-eight and top-24 lines. The scenario uses all 18 picks across Tuesday and Wednesday. |
| Weekly, after the Monday ranking snapshot | Power ranking carousel | Show the top 10 and rank changes since the previous snapshot. On slide two, highlight up to three movers on the fixed attack–defence chart. Lead the caption with the change that tells the best story. When the Champions League preview takes Monday, run the ranking later in the week or use Stories. |
| Friday morning | Weekend preview carousel | Pick four or five fixtures across the domestic leagues. Lead with clubs people already follow, such as Barcelona, Real Madrid, PSG, Arsenal, Manchester City, Liverpool and Bayern. Leave a slot for a strong story or an unusually large stakes swing, such as a Como match. |
| Once a week | Deep dive | Ask one question and use the smallest comparison that answers it. A carousel works for a few static charts. Use a Reel when the order of the reveal, the movement or the narration helps explain the finding. |

Start with three feed posts in a normal week and four on Champions League weeks. Use Stories for extra fixture stakes or a single post-match receipt. If a round falls on a different day, keep the preview before its first kickoff. Check the latest successful refresh before preparing matchday posts.

## Stories to make

- **What can change?** Give the match forecast and the club's conditional season chances. A top-four chance after a win and after a loss gives a fixture context. Report the actual finishing band the model uses. A pre-match scenario and a later refresh answer different questions, especially when other fixtures also changed the race.
- **Show the receipt.** Take a notable result or miss, show the published pre-kickoff probabilities, then add the final score and observed xG if available. Use the archived forecast when it exists and label any reconstruction. A 54% favourite drawing is an ordinary outcome for a probabilistic forecast. Over a run of matches, the scorecard's log loss, Brier score and calibration give more context than the count of favourites that won.
- **Explain a mover.** A rank can rise because another club dropped. Check the size and direction of the club's own rating change and its attack and defence scores. Use nearby saved rating runs, the results in between and the league average when available. Say the change followed a result when the evidence supports the timing. Attributing the entire change to a 5–0 win or a heavy defeat requires more evidence.
- **One question about a club.** For Barça, compare chance volume, chance quality and finishing over the same league window. For Como, look at what changed in attack or defence and use the handful of games that explain the question best. Put the window in the caption and keep the competitions comparable.
- **Race over time.** Animate one club's title, top-four, relegation or Champions League stage chance with dated points and identify the relevant results. Label early points reconstructed by the history backfill. A What if? episode can use the same matchup at home, away and on neutral ground, or vary a first-leg score to show what changes in a two-leg tie.
- **Occasional myth test.** Use the [Understat match-sheet archive](../data/players/understat/README.md) for retrospective questions about players or game state. Event-level studies need the relevant event records. See the [shot archive](../data/shots/README.md), [StatsBomb Open Data](https://github.com/hudl/open-data) and [Wyscout's public event dataset](https://figshare.com/collections/Soccer_match_event_dataset/4415000). Define the sample and comparison before counting. Recent team xG is available for more matches than shot coordinates, so use shot maps only where the source has them. Fresh league-wide shot maps or live forecasts would need additional data.

## Visual direction and references

Use the [Floodlight scoreboard design](../DESIGN.md). Keep the near-black background, amber highlights, condensed headings and monospaced numbers. Use word labels and signed arrows alongside colour. Give each slide one job and keep the full-screen chart readable on a phone. The export leaves the footer clear of page numbers and source captions. Put data credits and context in the Instagram caption when needed.

| Reference | Takeaway |
| --- | --- |
| [Off The Charts FC](https://www.instagram.com/offthechartsfc/) | Start with a familiar argument. Make the sample and comparison visible, then let the chart answer it. [2–0 lead Reel](https://www.instagram.com/offthechartsfc/reel/DgqHQT7vz50/) |
| [Gradient Sports](https://www.instagram.com/gradient_sports/) | Lead the cover with the player or claim and use each swipe to add evidence. Floodlight can do this with its own dated forecasts and ratings. [Raphinha carousel](https://www.instagram.com/gradient_sports/p/Dgpzpi_DUTO/) |
| [Statbolt](https://www.instagram.com/statbolthq/) | Make the action explain the number. For Floodlight, a row can move across a cutoff as the result lands. Keyframes documents the motion workflow for this specific example. [Kane Reel](https://www.instagram.com/statbolthq/reel/De_p0sPOYlH/) · [Breakdown](https://getkeyframes.com/blogs/guides/statbolt-football-reel-2m-views) |
| [Opta Power Rankings](https://theanalyst.com/articles/power-rankings-your-club-ranked) | A ranked list is easy to scan. Floodlight can add its weekly movement and show the attack and defence scores behind it. |

For a narrated Reel, try 20–35 seconds. Open with the question in the first two seconds and time the reveal to the narration. Use captions so the video works with sound off. The silent Champions League table clip is already part of the carousel template.

## Tools, effort and publishing

Use the [render guide](README.md) for the repeatable workflow. Either Codex or Claude can help select fixtures, prepare the edition file, draft captions and run the same command. The renderer reads checked Floodlight exports and draws the numbers. A person chooses the headline and reviews the draft.

| Tool | When to use it |
| --- | --- |
| Python, uv, Playwright and Chromium | Use for the local HTML previews and 1080 × 1350 PNG exports. The layout is plain HTML, CSS and JavaScript. |
| FFmpeg via `imageio-ffmpeg` | Add for the optional 4:5 Champions League table MP4. |
| [Remotion](https://www.remotion.dev/docs/agents/skills) | Consider for longer 9:16 videos with repeatable scenes, transitions and captions. Reuse the same input data. |
| Your voice or [ElevenLabs with timestamps](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps) | Record narration or use time-aligned speech when the chart needs to move on a particular word. |
| [Figma MCP](https://developers.figma.com/docs/figma-mcp-server/) or ImageGen | Use Figma for editable design review if needed. Use an image generator for occasional original cover artwork. Keep charts, tables and numbers drawn from the data. The template workflow runs independently of those tools. |
| [Meta Business Suite](https://business-auth.facebook.com/business/learn/lessons/introduction-meta-business-suite) | Preview and schedule drafts manually. Consider [Instagram's publishing API](https://developers.facebook.com/documentation/instagram-platform/content-publishing) only if uploading becomes a recurring bottleneck. |

Plan for about 15–30 minutes to choose, check and caption a templated carousel. Budget 35–75 minutes for a narrated Reel once the scenes are stable and longer at first. A researched piece with custom scenes may take 3–8 hours or more. These are planning estimates. One feed post a day may be practical in season if most are templated. Two original feed posts every day would take sustained editorial time.

Before scheduling a draft, compare its dates and fixture IDs with the saved exports, check the actual post on a phone, and check the permissions and credits for any third-party data, crests, images or audio used. The [crest inventory](../site/assets/crests/README.md) records provenance for the mockup assets. Drafts can link to the match, competition or club page for the full numbers.

After four weeks, compare saves and shares per reach, Reel watch time, profile visits and time spent producing each format. Use that to decide whether to add a post on busy matchdays or invest in more motion.
