---
name: image-vetting
description: Judge each downloaded candidate image for a path with one vision call and decide by rules that only reject what breaks parameter extraction; keep one shoe model per root; optionally judge closeness to a user's poll picks; score the found images' SD as a reference. Use when filling a path, replacing an image, or building a poll pool.
---

# Image vetting

**Agent:** Kansei Translator · **Code:** `agents/translator/image_vetting.py`
(`fill_path`, `vet_candidate`, `decide`, `v_verdict`, `word_gate`,
`root_lines`), `prune.py`, `sd_rank.py` · **Data:** `data/images/`, `data/cache/vlm/`

## One call per candidate

gpt-4o-mini, temperature 0, the candidate at default detail. The same call
answers the photo questions, the two style words, and — with a reading —
closeness to the user's picks (the five poll images go in first as low-detail
thumbnails; the admin's "keep the detail" decision covers the candidates). A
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

**Recorded, never rejecting** (admin decision, 2026-10-28): background
cleanliness, text overlays, the model's confidence, brand logos.

Accepted views rank three-quarter first — `full`, `near`, then `lateral`
(`VIEW_RANK`, admin decision 2026-10-28) — and exemplars are chosen in that
order.

## The style rule (`word_gate`) — the search is the main evidence

The search already asked for these exact words. Pass when the model confirms
the root **or** the feature word, **or** the result's title contains either;
reject only when the model denies **both**, or there is no evidence at all.
A vision model's reading of style words is weak: it called new vintage-style
shoes "not vintage" and plain retro sneakers "not retro".

The title is evidence only when the word describes the shoe: in a title that
names a model line, the release words `retro`, `classic`, `og`, `original`,
`vintage` are part of the name ("Air Jordan 4 Retro") and do not count
(`acquire.RELEASE_WORDS`).

With a user reading, also require **closeness ≥ 4 / 5** to the picked images.

## One shoe model per root (lesson L4)

The same consistency rules `image-search` and `kansei-poll` follow apply to
every fill: a root's images — its generic five, or one reading's five — show
at most one shoe of any model line. Callers pass `used_lines` (from
`root_lines`); a second Jordan is skipped **before** it is downloaded or
judged, so the cap costs nothing. The poll pool uses the same cap.

## The fill loop (`fill_path`)

Up to 3 search rounds (`image-search`); candidates judged 4 at a time; global
URL, perceptual-hash and model-line uniqueness; **the first candidate that
passes wins**. Five failed calls in a row stop the run (usually an empty API
account). `fill_path` serves the batch run, the UI's replace button and the
poll alike, so every door into the image table applies the same rules.

## SD after the search — a reference, never a filter

When a scope's five images are found (a reading's fill, or a repair of the
generic paths), `sd_rank.score_scope(root, reading)` ranks them on each
path's own axis ("not chunky" ↔ "chunky") and writes `SD_Score` (percentile)
and `SD_Rank`: how strongly each image carries its path's word, relative to
its siblings. Nothing is dropped, filtered or re-ordered by it; the Mesh agent
reads it beside each exemplar. ~15–20 rating calls per scope. The experts' SD
ratings join later.

## The cache keeps raw answers

The cache stores the model's raw answer; `decide()` re-applies today's rules on
every read. A rule change therefore costs nothing for candidates already
judged. A field the model omitted is stored empty so it is not re-bought. Keep
the cache key stable: `url::words[::r=<reading>][::style]::v<n>`.

## Not here

Measured post-checks (cut-off shoes, panels, duplicate models already
committed) belong to the Lead's `work-review`.
