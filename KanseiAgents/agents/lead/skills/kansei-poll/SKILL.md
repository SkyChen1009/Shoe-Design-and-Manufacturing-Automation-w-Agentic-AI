---
name: kansei-poll
description: Learn what a kansei root means to THIS user from a five-image poll, turn the picks into a reading, and have the root's five paths filled with images that match it. Use when a user picks a root, answers the poll, picks none of the images, or a poll set has to be built or approved.
---

# Kansei poll

**Agent:** Lead · **Code:** `agents/lead/poll.py` · **Data:** `data/poll/<root>/`

## The poll set — one per root, the same for every user

1. Build (`poll.py build <root>`): search `{root} sneaker`, `{root} shoe`,
   `{root} sneaker product photo`; vet candidates in one call each (photo
   checks + root shown + a ≤12-word style line) until a pool of 20; run the
   `work-review` checks on the pool; then Claude picks 5.
2. Choosing the five (lesson L3) — Claude sees each candidate's **style line
   and product title**, with hard rules:
   - never two of one model line, even in different colours;
   - at most one shoe per silhouette family (basketball, runner, court…);
   - judge by the look, not the name — in sneaker retail "Retro" mostly means a
     re-release (Air Jordan "Retro").
3. **Show the set to the user before anyone answers it.** Record approval in
   `manifest.json` → `approved: {by, date, version}`. Do not serve an
   unapproved set as final.
4. Every new user sees the **same** five images. Refresh (`poll.py refresh`)
   **only** when a user picks none: the old set moves to `history/<n>/` in the
   same folder, and the new set reuses none of the images shown before.

## A user's answer → a reading

- Picks are positives, the rest negatives. Claude writes a short reading (what
  the user means / does not mean) and 3 image-search queries per feature word
  (`poll.py read <root> p1 p3`).
- **The reading is internal — never shown to the user.**
- The reading id is a hash of root + set version + picks, so users who answer
  alike share one reading and one search.

## Filling the paths under a reading

- `poll.fill_and_review(root, reading)`: per path not yet filled under this
  reading, Trend searches with the reading's queries, Translator judges with
  the five poll images as references (`image-vetting`, closeness ≥ 4), rows go
  to the **shared** image table tagged `Reading`, then `work-review` runs and
  anything it rejects is refilled.
- **Fills take turns** — one at a time. A second answer waits ("queued"); it
  must never collide with a running fill (a collision once lost the user's real
  answer).

## What the user sees meanwhile (ui/template.html)

- From the moment a new answer is sent until its search ends, the features page
  shows **no image from an earlier answer and no general image** — only
  "finding images for your take" placeholders.
- Each feature switches to its own image when one is found. Only after the
  search ends does a feature with nothing found show its general image,
  labelled **general**.
- Continue is held while searching, so a design is never built from the wrong
  exemplars. The banner states the real state: queued, n of 5 found, done, error.

## Costs

Building a set ≈ 50 vision calls (~US$0.2) the first time, ~0 when rebuilt
from cache. A new reading: 1 Claude call; its fill ~US$0.1–0.5. A known reading
costs nothing more.
