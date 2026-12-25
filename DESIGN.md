# Floodlight — design DNA

Dark scoreboard aesthetic by default with an optional light theme (`floodlight-theme` in `localStorage`, explicit header sun/moon toggle; never follows OS preference).

## Core system

- **Grounding:** 1980s stadium dot-matrix scoreboard + Bloomberg Terminal ruled tables. Section headings are `<fieldset><legend>` cuts into top borders; probabilities are lit bulbs.
- **Type:** `Big Shoulders Display` (600–900, uppercase, tracked) for names, signage labels and poster numerals; `JetBrains Mono` (400–700, tabular) for numbers and body copy.
- **Motion (state-only, off under `prefers-reduced-motion`):** hero numeral 4-step power-on (≤150 ms); match-day strip / fixtures slide & drag (260 ms ease-out); What-if crest slide (260 ms ease-out); Ask panel slide from right (260 ms ease-out). Nothing else moves.
- **Layout & copy:** Charts draw at measured container width via `charts.js` (never scaled `viewBox`) and redraw on resize/theme change. Full-width notes and boards. Opened rows use `contain: inline-size`. Low-ink labels always use `--dim` (≥4.5:1). Colour never stands alone: pair lamps/arrows/plates with words or signs.
- **Small text:** A box's title, headings and colour key should explain it. Add a note only for something a reader would otherwise get wrong: a unit, a comparison date, a sample size, or whether a forecast was published or reconstructed. Say each fact once per box. Formulas go on the Model page.

On phones, keep the full headline number and unit inside the frame. Wide boards scroll horizontally within their frames. Expanded standings rows keep their summary and finishing positions in view as the columns scroll. The header scrolls with the page on short landscape screens.

## Tokens

| Token | Dark (`:root`) | Light (`[data-theme="light"]`) | Use |
| --- | --- | --- | --- |
| `--bg` | `#131312` | `#F4F1EB` | Page ground |
| `--panel` | `#1a1919` | `#FCFAF6` | Frames, sticky cells |
| `--bulb-off` | `#221f1b` | `#E5DED3` | Unlit bulb |
| `--rule` / `--rule-2` | `#3f3b36` / `#262421` | `#B7AC9E` / `#E0D8CD` | Frame borders / row rules |
| `--ink` / `--ink-2` / `--dim` | `#ebe7e3` / `#bcb6b0` / `#8a837c` | `#24211D` / `#585149` / `#71685E` | Primary / secondary / label ink |
| `--amber` / `--amber-t` | `#eaa85e` / `#d7af86` | `#A45C16` / `#895019` | Lit accent / amber text |
| `--red` | `#e1524f` | `#B23632` | Relegation, elimination, missed call, rank drop |
| `--green` / `--green-t` | `#5ad664` / `#88cb8a` | `#287739` / `#287739` | Called result, rank gain |
| `--draw` | `#8a8f98` | `#626A75` | Drawn game dots/boxes |
| `--yellow` | `#f2c14e` | `#f2c14e` (`--yellow-outline: #332C1E`) | Yellow card icon only |
| `--series-2` / `--series-3` | `#4a8fe0` / `#d55fa0` | `#2466A6` / `#A43E78` | Non-club chart lines 2 & 3 |

Light mode also defines `--on-accent: #FCFAF6`, `--pitch-line: #817465`, removes bulb/lamp glows, and checks club chart colours to ≥3:1 against `--bg` (skipping whites/greys and preferring secondary club colours). UEFA activity maps are the sole colour-scale exception (`--heat-lo` green → `--heat-mid` yellow → `--heat-hi` red over bilinearly smoothed 21×14 grids).

## Line colours and crests

- **Line charts (`charts.js`):** All data lines are solid; dashes are for reference rules only (calibration diagonal, baseline Monday, bankroll start). Clubs pick from `charts.js` (`clubColors`) by football-data ID, enforcing ≥15 OKLab ΔE×100 separation in chart order (leader first). Non-club series use `--amber`, `--series-2`, `--series-3`. Every line has an end label or keyed legend; hover/focus dims other lines to 18%.
- **Crests:** Full-colour SVGs/PNGs on transparent backgrounds (`18px` inline, `24px` rows, `16px` bracket, `36px` cards/match header, `80px` heroes / `64px` phone, `120px` What-if / `84px` phone). Always keep club name visible.
- **Crest lookup:** Use `data/crests.json` for Floodlight IDs. For teams without an ID, `assets/extra-crests.js` maps exact UEFA and ESPN names to local PNGs in `assets/crests/extra/`. Point aliases at the same file. Check new badges against both themes at row and bracket sizes. Unknown opponents keep their text label alone.

## Views and components

- **Header & Footer:** 3×3 bulb logo mark + Floodlight wordmark, top tabs (`Home`, `Tables`, `Matches`, `Clubs`, optional `Backtest`, `What if`, `Model`), status lamp, `Sign in`/`Ask` button, theme toggle. Competition subnav appears only under `Tables`. Footer lists brand, links, provider credits (`football-data.org`, `Understat`, `ESPN`, `UEFA`, `EA SPORTS FC`, `The Odds API`) and model-run time.
- **Home (`#home`):** 12-column framed grid under chapter bands (`Upset of the week` + `Who wins it`, `Coming up`, `The week that was`, `The season`, `Champions League`, `Forecast accuracy`). Missing modules hide cleanly.
- **Tables (`#<comp>`):** Poster-bleed hero, race summaries, round navigator (UCL), sortable standings board (cut lines hide when sorted; `vs model` signed points column; 5-game form dots), "Points vs opponent strength" (completed league games and current opponent ratings, below the projected bracket in the Champions League), "The race so far" (movers ≥3 pts since baseline Monday + line chart + downloadable Race card), and mirrored 16-row Champions League projected bracket + knockout table.
- **Tables → Others** opens on hover, click, keyboard or tap. The trigger keeps the selected competition's name visible beside the six scrolling shortcuts. `#europa-league` and `#conference-league` show UEFA standings with cuts after 8 and 24, and each club's results by matchday. Open a row for its full league-phase schedule. Europa adds a trophy favourite, projected points, qualification chances, a bracket and round-by-round probabilities for all 36 clubs when a forecast is available. A dagger marks clubs with no domestic results in the model this season.
- **Domestic cups** open on the current round. Choose a round to see its ties and the previous results that sent each club through. Connect only confirmed winners to drawn fixtures. Leave unknown opponents open and mark provisional dates. An arrow opens the fixture in Matches. If the cup feed is missing, label the draw as limited to tracked clubs.
- **Cup and super cup forecasts** use the same chances as Matches. Rated ties show advancement chances and finals show the predicted 90-minute score. Show the aggregate across both legs of Carabao Cup, Copa del Rey and Coppa Italia semi-finals. Show penalties when available and fill dashed final slots only with confirmed winners. Display trophy chances beside the final rounds when available.
- **Matches (`#matches`):** 9-day draggable strip, competition chips (six core competitions plus any active extra cups/European competitions on that day), `Judge calls by` (`Score` / `xG`) lens, "Games that matter · next 7 days" (top 3 unplayed fixtures ranked by stakes swing relative to bars: 8 pts title/trophy, 15 pts domestic top-4/releg, 30 pts UCL top-8/top-24), day fixtures with outcome bulbs (including confirmed extra-competition fixtures from `schedule.json`, with 90-minute browser predictions plus distinct knockout progression and trophy chances for rated cup ties respecting each round's tie-break rules), stakes tags, "How we did" card, "Cup trophies" comparison boards for every fully forecastable cup draw, and season Scorecard table. `Fixtures` / `Scanner` toggle: Scanner (`#matches/scan?…`, filters in the hash) swaps the strip, chips, lens, Games-that-matter, Cup trophies and Scorecard for search, a sort select and stackable chip rows (When, Model, Form · last 5 with a home/away-only modifier, League multi-select) with live counts and removable active chips; upcoming fixtures only, rows tagged with the metric behind each active filter (model values marked `model`, form runs with their length).
- **Match page (`#match/<comp>/<id>`):** `After · Before` toggle on finished games. Hero (poster chance or score, Forecast + From match xG bulbs, verdict tag), forecast scores & goals, stakes table, "The two sides" comparison, "Notes" (≤4 fixed-template facts per side + ≤6 H2H chips), "Forecast against result", "Chances" (Understat shot map + xG timeline + independent-shot retro chances + standouts), "Match stats" (paired bars with amber-plate better figure + UEFA running rows) & collapsible "Timeline" (substitutions hidden behind chip), UEFA "Where they played" activity heatmap + starter average positions, and "What it changed" (race swings, saved stakes, pre/post strength runs + league averages).
- **Clubs (`#clubs[/<slug>[/vs/<other>|/squad]]`):** European power ranking with weekly ▲▼ arrows and baseline caption. A competition tag shows on a fixture row only when the list mixes competitions. Club profile (`Overview · Squad` route chips): strength gauges + weekly rating chart + club comparison select, outlook tiles (including trophy chances for fully forecastable cups), "Season so far" (domestic/UCL stats table + all-competition form strip), "Goals" (5/10-game rolling xG sparkline), "How they play" (strengths/weaknesses/style tags/run-in/form/game state from `profiles.json`), "Next up" (all-competition fixtures with opponent ranks, knockout progression/trophy lines on rated cup ties, expandable beyond the first 6), and "Results" (competition tabs including cups/Europa/Conference, with league/UCL cumulative actual vs model-expected points chart + call strip). `Squad` subtab: upright pitch (`Ideal · Most used` XI with clockwise minutes rings, per-competition chips never pooled), grouped EA ratings tables (sticky name + OVR, `observed` match-sheet rows labelled), and XI history board.
- **What if (`#whatif`):** Two-panel team picker (league/club cyclers, OVR/ATT/DEF dot numerals, datalist search), Mode (`Single match`, `Two legs`, `Final`), Venue, and the site's only filled amber button (`Kick off ▸`). Result page adds swap, First-leg score steppers, "Who goes through" breakdown, 6×6 score bulb grid, `Tweak` ±20% attack/defence + home advantage + shootout sliders (red `Modified · not a Floodlight forecast` badge when touched), and `Play it ▸` sampler.
- **Model (`#model`):** Methodology, benchmarks, terms, the formulas behind scores and labels (`#extras`), and Track record (`#model/scorecard`, `#model/misses`): competition & cohort (`Combined · Published · Reconstructed`) selectors, reliability & cumulative log-loss charts, confusion matrix, misses by xG chances, expected vs actual outcomes, goals MAE, xG-scored log loss diagnostic, and baselines table.
- **Backtest (`#backtest`, gated):** Strategy builder (presets, advanced disclosure), ROI hero, period breakdown (calibration 2015/16–2025/26 vs 2026/27 replays vs published receipts), season-reset bankroll charts, local saved strategy comparison and paginated bet ledger.
- **Download cards (`cards.js`):** Portrait `1080×1350` & Landscape `1200×675` canvas PNGs for Match preview, Full time, How we did, and The race, reading active theme CSS tokens.
- **Ask (`ask.js`):** 420 px docked panel (≥1200 px), overlay (768–1199 px), full-screen dialog (<768 px). Frame `Ask` tag opposite `<legend>`, amber/dashed About ticket, 5 remaining-question bulbs, Point mode (`outline: 1px dashed var(--amber)`), thread with amber `{{numbers}}`, inline `charts.js` line/bar charts, provenance tag and dashed subject/refresh dividers.

## Tennis

The **Football · Tennis** switch beside the wordmark remembers each sport's last hash on this page. `ENABLE_TENNIS` (a repository variable written into `features.js` at deploy) decides who sees it: unset, only a local checkout with `?tennis=1`; `preview`, the deployed site too with `?tennis=1` (the hidden rehearsal, with a Preview tag); `live`, everyone. With the switch hidden there is no tennis navigation, module or JSON request. The same 3×3 bulbs, condensed lettering, ruled frames and shared theme toggle carry across. Football keeps its orange bulbs, competition tabs, refresh status and Ask.

**Tennis palette (decision, 15 December 2026).** Tennis is the one exception to the single amber accent: on Tennis the lit accent becomes ball yellow (`#ddfb43`), the secondary ink sky blue (`#8ad6ff`) and the ground deep blue (`#081a30`), set by `:root[data-sport="tennis"]` in `style.css`; light mode uses dark olive and blue on ice for contrast. The swap gives each sport its own look while every component reads the same tokens (`--amber`, `--amber-t`, `--bg`, `--series-*`), so no component code is tennis-specific. Inside Tennis the other rules hold: one lit accent, red for misses, green for calls, no flags and no new motion.

- `#tennis` and the ATP/WTA switch open a current tournament, then the next upcoming event or the most recent one. An explicit tournament link takes priority. The tournament picker carries through to `#tennis/matches`. Detailed routes are `#tennis/{tournaments|matches}/<tour>/<season>/<slug>[/YYYY-MM-DD]`. The timestamp is the **event's** forecast origin. Omit missing levels, surfaces and round labels. If the surface, format or draw size is unknown, show title odds as unavailable.
- **Tournaments** shows the favourite, title odds and chances of reaching each round. Before qualifying ends, players still in qualifying appear in the board with `Q` in the seed column: each holds a share of the open seats. The daily title race uses the exported history when at least two origins exist. Phones keep the title column and scroll the draw inside its frame. A 128-player draw has eight sections of 16 and a closing eight. Without reach probabilities the hero shows the event instead; matches are still accessible.
- **Players** (`#tennis/players[/<tour>]`) is a sortable ranking like Clubs: overall and surface ratings of ranked players only (20 rated matches, one in the past year), 50 rows before "Show all". A surface with no rated matches is a dash and drops out of that sort.
- **Player pages** (`#tennis/players/<tour>/<number>`) show the overall rating and position, surface tiles, the weekly rating line (from two weeks of history; its axis does not start at zero), the next match and up to eight recent results from the player's last three tournaments. Unranked players say why. Names on Players and in Title odds link here.
- **Model** (`#tennis/model`) explains the forecasts with football's steps and definition lists. Demo mode has Model but no Players.
- **Matches** groups by UTC day, including qualifying. Each pair has two bulbs and numeric chances, a ruled winner and set scores. A dash is a missing forecast, not 0%. No verdict for an unforecast match, equal chances, a walkover or retirement. No client-side forecasting.

Preview from the repository root with football data already present (`scripts/state.sh pull`). Use an isolated mirror, not the published data directory:

```sh
preview=$(mktemp -d)
cp -R site/. "$preview/"
mkdir -p "$preview/data/tennis"
cp -R tests/fixtures/tennis-ui/. "$preview/data/tennis/"
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$preview"
```

Open [the local preview](http://127.0.0.1:8000/?tennis=1#tennis). The labelled sample is synthetic. To review a real rehearsal export, substitute the generated `out/tennis/.` for `tests/fixtures/tennis-ui/.` in a fresh mirror. `scripts/check_site.py` intercepts the local preview's tennis requests with the fixture on desktop and phone. A credit line under every tennis page names ESPN, tennis-data.co.uk (surfaces and formats) and Jeff Sackmann's data (CC BY-NC-SA 4.0); Model also credits tennis-data.co.uk for closing prices. There are no Ask routes for tennis yet.
