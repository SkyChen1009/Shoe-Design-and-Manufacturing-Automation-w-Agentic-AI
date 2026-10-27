---
name: image-vetting
description: Judge each downloaded candidate image for a path with one vision call and decide by rules that only reject what breaks parameter extraction; optionally judge closeness to a user's poll picks. Use when filling a path, replacing an image, or building a poll pool.
---

# Image vetting

**Agent:** Kansei Translator · **Code:** `agents/translator/image_vetting.py`
(`fill_path`, `vet_candidate`, `decide`, `v_verdict`, `word_gate`), `prune.py` ·
**Data:** `data/images/`, `data/cache/vlm/`

## One call per candidate

gpt-4o-mini, temperature 0, image at default detail. The same call answers the
photo questions, the two style words, and — with a reading — closeness to the
user's picks (the five poll images go in first as low-detail thumbnails). A
style line is added when building a poll pool.

## What rejects — only what breaks extracting the shoe's parameters

| rejects | why |
|---|---|
| not a real product photo | diagrams, renders, collages carry no real geometry |
| a person in the frame | a leg or foot merges with the shoe's outline |
| structure not legible | the parts cannot be located |
| no side profile (`other` view) | the profile is what is measured |
| a lineup (> 4 shoes) | no single subject |
| shoe not the main subject | too small to measure |
| prune cannot isolate one shoe | nothing clean to measure |

**Recorded, never rejecting** (user decision, 2026-10-28): background
cleanliness, text overlays, the model's confidence, brand logos.

## The style rule (`word_gate`) — the search is the main evidence

The search already asked for these exact words. Pass when the model confirms
the root **or** the feature word, **or** the result's title contains either;
reject only when the model denies **both**, or there is no evidence at all.
A vision model's reading of style words is weak: it called new vintage-style
shoes "not vintage" and plain retro sneakers "not retro".

With a user reading, also require **closeness ≥ 4 / 5** to the picked images.

## The fill loop (`fill_path`)

Up to 3 search rounds (`image-search`); candidates judged 4 at a time; global
URL and perceptual-hash uniqueness; **the first candidate that passes wins**.
Five failed calls in a row stop the run (usually an empty API account).
`fill_path` serves the batch run, the UI's replace button and the poll alike,
so every door into the image table applies the same rules.

## The cache keeps raw answers

The cache stores the model's raw answer; `decide()` re-applies today's rules on
every read. A rule change therefore costs nothing for candidates already
judged. A field the model omitted is stored empty so it is not re-bought. Keep
the cache key stable: `url::words[::r=<reading>][::style]::v<n>`.

## Not here

SD ranking (`sd_rank.py`) runs only on demand — the poll and the final pick —
never while filling. Measured post-checks (cut-off shoes, panels) belong to
the Lead's `work-review`.
