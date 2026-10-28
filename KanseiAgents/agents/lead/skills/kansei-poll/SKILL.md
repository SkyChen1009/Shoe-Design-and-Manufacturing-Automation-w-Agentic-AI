---
name: kansei-poll
description: Learn what a kansei root means to THIS user from five-image poll sets shown in one fixed order, turn the picks into a reading, and have the root's five paths filled with images that match it. Use when a user picks a root, answers a poll set, picks none of it, or a poll set has to be built.
---

# Kansei poll

**Agent:** Lead · **Code:** `agents/lead/poll.py` · **Data:** `data/poll/<root>/`
(`manifest.json`, `set<n>/p1..p5.png`, `readings/`)

## Poll sets — several per root, one order for everyone (admin, 2026-10-28)

- A root has up to `MAX_SETS` (5) sets of five images, kept in a fixed order.
  Every user starts at set 1; a user who picks **none** is shown the next set.
  The order never depends on who answered before, so all users see the same
  sets in the same order.
- After the last set the poll stops and the features show general images.
- Set 1 is built by the admin and approved before users see it
  (`approved: {by: "admin", date, version}`; retro's was approved 2026-10-28).
- Later sets are built **automatically** and may spend money (~US$0.2 each):
  the server builds set n+1 in the background while set n is on screen, so a
  user who picks none does not wait. They are served without waiting for
  approval; the admin reviews them with `poll.py show <root>`.
- A set is written to `set<n>.tmp/` and entered in the manifest only when
  complete — a failed build leaves nothing half-done (on 2026-10-28 the old
  in-place refresh moved the approved set away, then failed).

## Building a set (`poll.py build <root> [n]`)

1. Queries — set 1: `{root} sneaker`, `{root} shoe`, `{root} sneaker product photo`.
   Later sets: Claude writes 3 queries for kinds of the root the earlier sets
   did **not** show (always "sneaker", no brands).
2. Vet candidates in one call each (photo checks + root shown + a ≤12-word
   style line) until a pool of 20, excluding every image and every model line
   an earlier set showed; run the `work-review` checks on the pool.
3. Claude picks 5, seeing each candidate's **style line and product title**,
   and — from set 2 on — the earlier sets, with the rule that this set must
   look **clearly different** from all of them (other eras, silhouettes,
   materials, colours, moods). Hard rules (lesson L3):
   - every shoe is a sneaker (no heels, loafers, boots — `image-search`);
   - never two of one model line, even in different colours — measured
     from the titles after Claude picks (`acquire.model_line`), so a second
     one is passed over even if Claude chose it (lesson L4). The only
     exception is one the admin records in `approved.exception`: retro set 1
     keeps its two Jordans (2026-10-28);
   - at most one shoe per silhouette family (basketball, runner, court…);
   - judge by the look, not the name — "Retro" in a product name is usually
     a re-release.

## A user's answer → a reading

- Picks are positives, the rest of that set negatives. Claude writes a short
  reading (what the user means / does not mean) and 3 image-search queries per
  feature word (`poll.py read <root> <set> p1 p3`).
- **The reading is internal — never shown to the user.**
- The reading id is a hash of root + set number + picks, so users who answer
  alike share one reading and one search.

## Filling the paths under a reading

- `poll.fill_and_review(root, reading)`: per path not yet filled under this
  reading, Trend searches with the reading's queries, Translator judges with
  that set's five images as references (`image-vetting`, closeness ≥ 4, one
  shoe model per root), rows go to the **shared** image table tagged
  `Reading`, then `work-review` runs and anything it rejects is refilled;
  finally the five found images get their SD score (reference only).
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
from cache. A new reading: 1 Claude call; its fill ~US$0.1–0.5; its SD ~15–20
calls. A known reading costs nothing more. All of these run without asking
(`cost-and-consent`).
