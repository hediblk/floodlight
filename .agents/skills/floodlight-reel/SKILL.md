---
name: floodlight-reel
description: Brainstorm, fact-check, script, animate or revise Floodlight football Reels. Use for football myths, what-if scenarios and statistical oddities, including narrated vertical videos, ElevenLabs voiceovers and caption sync. Static match previews and power ranking carousels use the separate social templates.
---

# Floodlight Reel

Work from the Floodlight repository root. Read its agent guide, `social/EDITORIAL.md` and `social/README.md`. Use the four-goal Reel as a working example. Its data, dates, scene timings and extra Sunday line belong to that episode.

## Start where the user is

- **Discuss or pitch.** Investigate the question before writing the hook. Offer up to three short, speakable scripts with a visual reveal for each. Recommend the strongest finding. For a discussion, stop there without rendering or using voice credits.
- **Produce.** Given a script or a chosen idea and a request to make it, proceed through verification, animation, narration and export. Preserve supplied wording and the user's preferred order. Resolve any factual conflict before voicing it. If asked for a silent cut, leave the audio separate.
- **Revise.** Locate the existing scene source, MP4, audio and timestamps. Change only the requested part. Reuse the recording for visual edits. For a new sentence, record only that line and preserve the earlier cut.

## Find the reveal

Start with a question a fan can answer before the first chart moves. Let the evidence change the viewer's guess. A second discovery in the exceptions often makes a better ending than a generic request to follow.

- **Myth.** Define the claim and comparison. Distinguish the final score from a lead held during a game. A perfect historical record is still a sample.
- **What if.** State what changes and what stays fixed. For a score edit, update both sides' points and apply the competition's tie-breakers. Label the result hypothetical. For a forecast, use a dated export and its original cutoff.
- **Oddity.** Check the original fixtures, dates and names. When quoting odds, explain what is random, which outcomes count, and whether the date was specified in advance or found by searching.

Use `data/xg/` for historical scores, `data/shots/` for covered shot locations and minutes, and `site/data/` for dated forecasts or tables. Check each source's coverage and exclusions. Count unique fixtures separately from team appearances. Compute the claims and chart marks from the same rows. Keep a short record of the window, denominator and calculation with the episode.

## Animate the story

Keep editable source under `social/<slug>/` and local renders, narration, timestamps and downloaded assets under `out/social/<slug>/`. Use a distinct name for each revision. Inspect `social/four-goals/reel.html` for drawing and timing and `social/four-goals/render.py` for embedding assets. Reuse the parts that fit the new story.

1. Split the script into short phrases. Pair each with a visual change and the word that triggers it. Write a clean narration file without delivery tags. Use a conversational British read, roughly 140–155 words a minute, as a first timing estimate.
2. Draw a 1080 × 1920 Canvas frame at a specified time with JavaScript. Make every frame seekable. Use deterministic positions, a shared animation clock and small eased transitions. Wait for fonts and crest images to decode before drawing.
3. Keep the dark Floodlight scoreboard, amber emphasis, warm white text, red exceptions, Big Shoulders Display headlines and JetBrains Mono figures. Use the local fonts and crest inventory. Keep the action clear of the right edge and the bottom quarter, and show source and seasons above the captions.
4. Give the viewer one thing to follow. For example, keep each dot attached to its match as the exceptions turn into scorelines. For a what-if, change the score tiles first and then move the affected clubs in the table. Hold the answer through the spoken pause.
5. Preview a phone-sized frame from each scene and its transitions. Check text widths, crest contrast and whether the story makes sense muted. Keep generated media outside Git.

## Narrate and sync

Use existing narration if supplied. For a requested new voiceover, prefer the connected ElevenLabs speech tool. Use Hartley, Curious British Explainer (`mwQAr9Sf3hyS0e4rIpYV`), with `eleven_v4` if available. Verify the voice against the connected library. Estimate first and request one take within the available free credits. Do not upgrade, enable overages or retry a submitted generation blindly. If blocked, finish the silent version and report what remains.

Send only the words to speak and sparse delivery tags. Spell out numbers, dates and scores. Keep numerals, en dashes and correct club names in the captions. For example:

> [conversational] [curious] How many goals guarantee a win?
> [amused] Surely four is enough.
> How many lost? [pause] Eleven. [short pause] [intrigued] Now look at the dates.

Save the actual audio and word timings. If alignments are unavailable, use the waveform and listening to locate phrases. Check names, dates, numbers and quiet words by ear. Keep pronunciation experiments out of the visible copy.

Match each caption to its phrase onset. Move the highlight to the stressed word. Interpolate the animation clock between recorded cue starts so one long pause doesn't shift the rest of the video. Keep the voice at natural speed. For a pickup, cut at silence, match loudness, insert its scene and audio together, and shift subsequent cues by the inserted duration.

## Deliver

Expose `canvas`, `ready` (a promise), `duration` (seconds) and `draw(seconds)` in a classic script. The shared exporter captures those frames, so the HTML must already use the final cue times and allow the last line to finish. Use the commands in `social/README.md` for `social/render_reel.py`. Omit `--audio` for silent review. For a pickup, see the `narration` and `encode` calls in the four-goal example.

Export 9:16 H.264 MP4 at 60 fps with AAC audio for narrated cuts. Decode the whole file, check levels and inspect the rendered picture and sound together at the hook, reveals, edits and last line. Verify no clipped words or lingering captions. Give the user the finished MP4 and any requested review files. Preserve prior versions, verify any Desktop copy and leave posting to a separate request.
