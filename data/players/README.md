# Player references

`ea.sha256` is the checksum of the cached EA FC ratings CSV that `scripts/build_squads.py` downloads. The CSV itself stays in `.cache/`. Changing the checksum means reviewing a new source explicitly.

`identity_overrides.json` holds manual player and club identity overrides. Each entry records the expected names and dates, the EA ID, the evidence URL, the observation date and the reason. Apply an override only to the player it names.
