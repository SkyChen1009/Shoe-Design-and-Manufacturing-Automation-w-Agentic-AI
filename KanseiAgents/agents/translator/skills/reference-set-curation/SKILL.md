---
name: reference-set-curation
description: Build a root's Your take reference set — 5 groups x 5 photos, each group one attribute combo (main colour x shape x material), every photo agreed on by two vision judges (gpt-4o-mini and Claude) against fixed anchors — in the background, until it is committed. Use when a job asks for a root's reference set, or a root has no poll.
---

# Reference-set curation

**Agent:** Translator · **Code:** `agents/translator/reference_set.py` (rules),
`diversity_embed.py` (in `.venv-eval`) · **Data:** `data/poll_v2/<root>/`
· **Plan:** `doc/eval/yourtake_consensus_plan.md` (admin approved 2026-12-17)

## Why it is built this way (the admin's decisions and their reasons)

- **Your take shapes every design.** Designs take their materials and colours
  from the reference shoes, so a group mixing colours, shapes and materials
  sends the 2D generation several ways at once. Hence one exact combo per
  group, groups that differ in at least 2 of colour / shape / material, and
  five photos per group that differ only in **detail and proportion**.
- **Two judges, never you.** The old set rested on one model's yes/no and a
  pick made from text. Two vision models from different companies judge each
  photo; you organise the work and make the choices below, you do not judge a
  photo's look yourself. Their agreement is still not proof of what people
  see (correlated errors, Kim et al. 2025) — the result page says so and an
  annotation package is written for a later human check.
- **Pairwise, both orders.** A judge choosing between two photos is closer
  to people than a 1-5 score; asking both orders cancels position bias and
  shows whether a judge is consistent. A judge that contradicts itself makes
  the photo **unstable**, and it is out. Scores are written for debugging only.
- **Typicality is a floor.** A photo must look more `<root>` than the
  agreed **borderline** anchor to both judges; beyond that, typicality never
  ranks anything.
- **Debate is bounded.** At most 3 rounds; a changed answer counts only when
  the judge names a visible feature (a flip without one is conformity, not
  evidence). Still split → out.
- **Colour is measured** (van de Weijer 11 colour names, sole band excluded);
  the judges are never asked for it. The cut ratio is measured too, but only
  as a check on the judges' cut (it is not yet calibrated).
- **Unattended** (admin 2026-12-17): nothing is shown to anyone while it
  runs, and new categories are added without asking. The only stop is the
  budget (US$10 per root).

## Steps — call `curation_status(root)` first in every run

Every run starts from the saved state; earlier runs' work is there. Follow
`next` unless you see a reason not to.

1. **Search.** `refset_pool(root)` gives a pool id and the two judges' own
   queries. `ask_agent("trend", ...)` with the pool id, your queries (kinds
   of `<root>` sneaker you expect: eras, silhouettes, materials, colours) and
   the judges' queries; tell Trend to search them as given and download.
   Then `vet_and_measure(pool)` until nothing is left. Aim for 30+ vetted
   photos before the anchors, and keep searching new kinds while combos are
   thin.
2. **Anchors**, once: `choose_anchors(root)`. Unresolved kinds → call again
   (another sheet). Fixed from then on.
3. **Judge**: `judge(root)` until nothing is left, then `debate(root)` until
   no split is left.
4. **Outside the categories**: when `outside_shape` or `outside_material`
   reaches 8, `outside_descriptions(root, attr)` and look. If one kind
   recurs, `expand_taxonomy` with its name, how to recognise it, and the
   photos you believe belong. The judges decide; you only propose.
5. **Groups**: `propose_groups(root, [...])` — five combos from
   `available_combos`. Your judgement: combos with enough photos (or easy to
   find more of), clearly different from each other, kinds a shopper would
   recognise as `<root>`, not five of one brand or one shop. You may propose
   again while you work; it resets the picks.
6. **Top up** a short group: `look_group` to see what it holds, then a new
   `refset_pool(root, aim="<colour> <cut> <shape> <material>")`, queries
   written for exactly that combo (e.g. "white leather low top court sneaker
   retro"), Trend, `vet_and_measure`, `judge`, `debate`. **Until it has
   five** — there is no round limit, only the budget. Never relax a group's
   combo to fill it; change the combo with `propose_groups` only if the
   photos for it clearly do not exist (several targeted pools gave none).
   Aim for 20 members per group (the reference photos for comparing designs
   later); 5 are enough to commit.
7. `pick_diverse(root)`, then `commit_set(root)`.
8. Your final note (for the admin's log): what was done this run and what
   is next.

## Never

- Judge a photo yourself, or argue with a judges' verdict — the tools hold it.
- Fill a group with a photo that did not pass, or use an anchor as a member.
- Spend past the budget: a tool refuses → `request_approval` with what is
  left to do, and end the run.
- Show anything to a user (`tell_user`) — nobody is waiting on this job.

## Numbers (reference_set.py)

5 groups x 5 photos; groups differ in ≥ 2 attributes; ≤ 3 debate rounds; a
new category needs ≥ 8 photos confirmed by both judges; 20 reference photos
per group (target); US$10 per root; second colour recorded from 10% of the
upper; the lowest 22% of the shoe left out of the colour.
