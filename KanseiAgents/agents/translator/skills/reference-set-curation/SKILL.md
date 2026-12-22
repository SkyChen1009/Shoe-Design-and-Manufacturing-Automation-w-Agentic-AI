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
  shows whether a judge is consistent. gpt-4o-mini often answers by position
  (always the first, or always the second photo), so its probabilities in the
  two orders are averaged, which removes that preference (admin 2026-12-21).
  A judge with no clear answer over both orders makes the photo **unstable**,
  and it is out. Scores are written for debugging only.
- **The anchors are questioned too** (admin 2026-12-21). "fashionable" once
  got a borderline anchor that was itself very fashionable: 6 of 143 photos
  passed, and 160 runs in a row changed nothing. When something stands still,
  ask what is wrong with the setup before searching more or giving up.
- **Typicality is a floor.** A photo must look more `<root>` than the
  agreed **borderline** anchor to both judges; beyond that, typicality never
  ranks anything.
- **Debate is bounded.** At most 3 rounds; a changed answer counts only when
  the judge names a visible feature (a flip without one is conformity, not
  evidence). Still split → out.
- **Colour by colour naming** (van de Weijer et al. 2009: 11 colour names
  learned from real-world photos, stable from photo to photo; sole band
  excluded); the judges are not asked for it. The cut ratio is recorded too,
  but only as a check on the judges' cut (it is not yet calibrated).
- **You hand over only finished work** (admin 2026-12-17). You do not decide
  that the set is done: `self_review` runs a checklist outside you (tools and
  the two judges) and `commit_set` is refused until it passed on exactly the
  set you commit. Revising on outside feedback works; revising on your own
  opinion of your own work does not (Huang et al. 2024), so never argue with
  a check -- fix what it names.
- **Unattended** (admin 2026-12-17): nothing is shown to anyone while it
  runs, and new categories are added without asking. When a run ends: see
  "When a run ends" below.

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
2. **Anchors**: `choose_anchors(root)`. Unresolved or refused kinds → call
   again (another sheet). Strong and borderline are this root's own photos,
   and the three must stand in order for both judges. When nearly nothing
   passes (`pass_rate` in `curation_status`), `look_anchors(root)`: if the
   borderline anchor is itself strongly `<root>`, `reset_anchors(root,
   reason)` and choose again; if the anchors look right, the searches were
   wrong: search other kinds. Then `judge` compares every photo again.
3. **Judge**: `judge(root)` until nothing is left, then `debate(root)` until
   no split is left. `judge` checks the side view first (admin 2026-12-18,
   hard): every photo must show the whole shoe with the side of its upper
   clearly visible — a heel-on, top-down, toe-on or cropped photo is out and
   is never a member. It also checks earlier photos that have no side-view
   verdict yet; a group can lose members this way: top it up and pick again.
   After new anchors it compares the earlier photos again (`typicality_left`).
4. **Outside the categories**: when `outside_shape` or `outside_material`
   reaches 8, `outside_descriptions(root, attr)` and look. If one kind
   recurs, `expand_taxonomy` with its name, how to recognise it, and the
   photos you believe belong. The judges decide; you only propose.
5. **Groups**: `propose_groups(root, [...])` — five combos from
   `available_combos`. Your judgement: combos with enough photos (or easy to
   find more of), clearly different from each other, kinds a shopper would
   recognise as `<root>`, not five of one brand or one shop. You may propose
   again while you work; it resets the picks. When no five full combos keep
   the 2-difference rule and three more pools did not help,
   `group_difference_may_relax` is true: `relax_check("refset", root,
   "group_difference", reason)` lets ONE pair differ in a single attribute,
   and `full_combos_that_fit` shows a set that then works. Yours to use; no
   approval needed.
6. **Top up** a short group: `look_group` to see what it holds, then a new
   `refset_pool(root, aim="<colour> <cut> <shape> <material>")`, queries
   written for exactly that combo (e.g. "white leather low top court sneaker
   retro"), Trend, `vet_and_measure`, `judge`, `debate`. **Until it has
   five** — there is no round limit, only the budget. Never relax a group's
   combo to fill it; change the combo with `propose_groups` only if the
   photos for it clearly do not exist (several targeted pools gave none).
   Aim for 10 reference photos per group (for comparing designs later; admin
   2026-12-18, was 20): the five shown plus five more under the same group
   rules -- 10 different models, no near duplicates, at most 4 from one
   site. 5 are enough to commit; the reference photos are chosen at commit.
7. `pick_diverse(root)`.
8. **Self-review loop** -- `self_review("refset", root)`. For every check
   that fails, do what its `fix` says, then review again:
   - `complete` (hard): top up short groups (`refset_pool(root, group=k)`),
     then `pick_diverse`. Two photos of one model in a five fail here: both
     judges compare every pair by eye, whatever the titles say. `pick_diverse`
     avoids such pairs; "no five" means the group needs other models.
     A photo "not fit to show" (a stock image, a watermark, a worn or used
     shoe, a broken cut-out, an upper not in the group's colour) fails here
     too; `pick_diverse` leaves it out. Search shops and brands, never stock
     photo sites.
   - `near_duplicates`, `separation`, `holistic`: `pick_diverse(root,
     exclude=[the photos named])`; a group left short is topped up.
   - `sources`: top the group up from other sites; `pick_diverse` keeps the cap.
   - `intruder`: the group does not read as one look -- `look_group`,
     exclude the members least like the rest, pick again; or change the combo.
   - `group_difference`: `propose_groups` again.
   Repeat until it passes; there is no round limit, only the budget. The
   paid checks (intruder, holistic) run only once the others pass.
9. **Relax only when stuck.** A check listed in `may_relax` (three fixes in
   a row without progress, or its group's top-ups keep finding nothing) may
   step down ONE level: `relax_check("refset", root, check, reason)`. Prefer
   fixing to relaxing; the hard check never relaxes, and every relaxation is
   shown on the result page.
10. **Lessons.** When a fix worked or failed in a way the next run should
    know, `add_lesson("refset", root, "...")` (one or two sentences: what
    failed, what fixed it). `curation_status` shows earlier lessons -- read
    them first.
11. `commit_set(root)` once `self_review` passed on this exact set.
12. Your final note (for the admin's log): what was done this run and what
    is next.

## When a run ends

Only an actual refusal from a tool ends a run, never your own guess about
money: the budget (US$10 per root, raised by the admin whenever a tool
refuses), "out of credit", or the Claude usage limit → end the run with a
short note (`request_approval` with what is left, for the budget); the job
waits and goes on, no photo is lost. Never hold back a step because the
budget is nearly spent (classic 2026-12-22 waited 30 runs on a budget no tool
had refused). `vlm_failed` is a failed call, not a missing shoe: vet the same
pool again before searching for more. A run that changed nothing counts: 4 in
a row stop the job, so search, reset the anchors, change a combo, or
`request_approval` with what blocks you. Under 4 minutes left
(`minutes_left`): start nothing long.

## Never

- Judge a photo yourself, or argue with a judges' verdict — the tools hold it.
- Fill a group with a photo that did not pass, or use an anchor as a member.
- Keep a photo that does not show the whole shoe with the side of its upper
  clearly visible (from the heel, from above, at the toe, cut off by the
  frame): the user cannot tell what it is for (Lead lessons L5).
- Commit before `self_review` passed, relax a check that is not in
  `may_relax`, or relax to dodge a fix you have not tried.
- Show anything to a user (`tell_user`) — nobody is waiting on this job.

## Numbers (reference_set.py)

Anchors: questioned from 30 judged photos when under 10% or over 90% passed
(provisional), at most 3 resets per root; gpt's mean log-odds under 1.0 = no
clear answer. 5 groups x 5 photos; groups differ in ≥ 2 attributes; ≤ 3 debate rounds; a
new category needs ≥ 8 photos confirmed by both judges; 10 reference photos
per group (target, never required; the group rules, ≤ 4 per site); US$10 per root; second colour recorded
from 10% of the upper; the lowest 22% of the shoe left out of the colour.
Side view: outline width / height < 0.75 fails unmeasured by judges; else both
judges must see side or three-quarter, whole, side of the upper visible; hard,
never relaxed. Self-review levels (planned → relaxed, provisional thresholds): every pair of
groups ≥ 2 differences → one pair may differ in 1; near duplicates cosine
< 0.95 → < 0.97; silhouette > 0 for 5 of 5 → 4 of 5 per group; ≤ 2 → ≤ 3 per
site; intruder: each judge 2 of 3 → together 4 of 6; holistic: no agreed
issue → at most 1. Stuck = 3 fixes without progress.
