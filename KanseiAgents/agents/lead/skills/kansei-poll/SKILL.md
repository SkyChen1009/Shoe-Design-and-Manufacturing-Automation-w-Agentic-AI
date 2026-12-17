---
name: kansei-poll
description: Learn what a kansei root means to THIS user from five-image poll sets shown in one fixed order behind a slider, turn the picks into a reading, and have the root's five paths filled with images that match it. Use when a user picks a root, answers the poll, or a poll set has to be built.
---

# Kansei poll

**Agent:** Lead · **Code:** `agents/lead/poll.py` · **Data:** `data/poll/<root>/`
(`manifest.json`, `set<n>/p1..p5.png`, `readings/`)

## Poll sets — several per root, one order for everyone (admin, 2026-10-28)

- A root has up to `MAX_SETS` (5) sets of five images, kept in a fixed order.
  The order never depends on who answered before, so all users see the same
  sets in the same order.
- **One page per set behind a slider** (admin 2026-11-06: "以拉桿的方式往右邊
  延伸讓使用者可以選擇"): every set built so far is on the page at once; the
  slider (or the arrows, or a swipe) turns one set at a time. The user picks
  across the sets; there is **no "None of these"** — at least one pick to
  continue. Pick ids are `set:image` (`2:p3`).
- All five roots had their five sets built on 2026-11-06, so nobody waits; a
  new root still builds them one by one, each added to the page when done.
- **A root with no poll gets a reference set, built by the Translator**
  (admin 2026-12-17; plan `doc/eval/yourtake_consensus_plan.md`): five
  groups of five, one attribute combo per group (main colour x shape x
  material), every photo agreed on by two vision judges. It is started when
  the vocabulary gains the root (`vocabulary-curation`) or by
  `start_reference_set`, runs in the background for hours, and **nothing is
  shown until it is complete** -- the root is locked in the UI ("preparing"),
  no general images meanwhile. Complete → its five groups are the root's
  five sets and the root unlocks. The old way of building set 1 here is
  retired (`build_poll_set` refuses n = 1). A root that already had a poll
  (retro's pilot) waits for the admin's `reference_set.py switch`; the old
  poll is moved aside, and the new generation keeps its readings apart.
- Later sets are built **automatically** and may spend money (~US$0.2 each):
  the Lead starts set n+1 (`build_poll_set`, a background job) while the
  sets before are on screen, and adds it to the page when it is done. They are served without
  waiting for approval; the admin reviews them with `poll.py show <root>`.
- A set is written to `set<n>.tmp/` and entered in the manifest only when
  complete — a failed build leaves nothing half-done (on 2026-10-28 the old
  in-place refresh moved the approved set away, then failed).

## Building a set (`poll.py build <root> [n]`)

1. Queries — set 1 covers the root's **kinds** (admin, 2026-10-30): one
   search per feature word, `{root} {feature} sneaker`, `PER_KIND` (4)
   candidates each, then `{root} sneaker`, `{root} shoe`, `{root} sneaker
   product photo` top the pool up to 20. Each candidate keeps its `kind`.
   Later sets: Claude writes 3 queries for kinds of the root the earlier sets
   did **not** show (always "sneaker", no brands).
2. Vet candidates in one call each (photo checks + root shown + a ≤12-word
   style line), excluding every image and every model line an earlier set
   showed; run the `work-review` checks on the pool. **A poll image must be
   one the vision call itself says shows the root** (`words_confirmed`); the
   title carrying the word, enough for a feature image, is not enough here —
   no one approves a set before users see it.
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
   - set 1: **one shoe per kind first**, measured after Claude picks — a
     second shoe of a kind already in the set is taken only when no other
     kind is left (`kinds` in the manifest records which were covered);
   - judge by the look, not the name — "Retro" in a product name is usually
     a re-release.

## A user's answer → a reading

- Picks are positives, from any of the sets. The negatives are at most
  **five** shoes the user saw and did not choose (admin 2026-11-06: "沒選的僅
  需挑選其中五個作為few-shot"): first from the sets they picked in, then from
  the other sets they paged through, one from each set in turn
  (`poll._negatives`). Claude writes a short reading (what the user means /
  does not mean) and 3 image-search queries per feature word
  (`poll.py read <root> <set> p1 p3` offline). Since 2026-11-04 Claude
  **sees the poll images**: the picks first, then the rest (`llm.ask(...,
  images=)`). The picks are the few-shot examples of what to search for, so
  the queries name the colours, materials and kind of shoe it sees; until
  then it had only each image's one-line text. Readings written before that
  stay cached under their id.
- In developer mode the user may write a few words on each pick (admin
  2026-11-05: "若使用者對圖片的理解有想要補充的，可以在選擇某張圖片之後進行文字
  的說明"). They go into the reading prompt as weighing most, are kept in the
  reading (`notes`) and change its id; `look_picks` gives them to the
  Translator (`user_words_on_picks`).
- Each feature's fill (a Translator job) starts with `look_picks`: the
  Translator looks at the same picks before it gives Trend the queries.
- **The reading is internal — never shown to the user.**
- The reading id is a hash of root + set number + picks, so users who answer
  alike share one reading and one search.

## Filling the paths under a reading

- Live (2026-10-30): `start_fill(root, reading)` starts one **Translator**
  job per path not yet filled under this reading. Each asks Trend to search
  (the reading's queries, or its own), judges the candidates with that set's
  five images as references (`image-vetting`, closeness ≥ 4), applies the
  `work-review` checks **before** committing, and commits one row to the
  **shared** image table tagged `Reading` (one shoe model per root, checked at
  commit). Then the five images get their SD score (reference only).
- Commits take turns on the image table's lock; at most `AGENT_SLOTS` (3)
  agent jobs run at once (`runtime/jobs.py`).
- A feature still missing gets **one** retry with the Lead's own guidance
  (`start_fill(root, reading, feature, hint)`), then its general image
  (`release_features`).
- Before releasing, the Lead **looks at the five together**
  (`look_features`; admin 2026-11-06): two that a shopper would see as the
  same shoe (another angle, or the same look) are too alike, and one of them
  is searched again, told to differ in colour or shape (`start_fill` with a
  hint; committed with `too_alike`, not banned). Judged by the Lead's eye,
  not by a rule; at most 3 looks, then released as it is.
- Offline, the admin's batch route is still `poll.py fill <root> <reading>`
  (`poll.fill_and_review`).

## What the user sees meanwhile (ui/template.html)

- From the moment a new answer is sent until its search ends, the features page
  shows **no image from an earlier answer and no general image** — only
  "finding images for your take" placeholders.
- Each feature switches to its own image when one is found (admin
  2026-11-06: "先顯示再檢查"); one the Lead has searched again for being too
  alike is swapped in place. Only when the Lead releases the set does a
  feature with nothing found show its general image, labelled **general**.
- Continue is held while searching AND while the Lead checks the five, so a
  design is never built from the wrong exemplars. The banner states the real
  state: n of 5 found, checking, done.
- The page keeps asking for events while the features wait (the last job's
  end reaches the Lead a moment after the job ends; `_busy` also counts a job
  ended but not yet reported).

## Costs

Building a set ≈ 50 vision calls (~US$0.2) the first time, ~0 when rebuilt
from cache. A new reading: 1 Claude call; its fill ~US$0.1–0.5; its SD ~15–20
calls. A known reading costs nothing more. All of these run without asking
(`cost-and-consent`).
