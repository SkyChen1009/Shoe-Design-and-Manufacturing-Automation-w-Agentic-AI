# Lead agent — lessons

Each lesson is a mistake that got past an agent, and the check the Lead agent
now runs because of it. A lesson becomes a check in `review.py` (`CHECKS`) when
one can be validated on real cases, by whichever method the evidence supports;
otherwise it stays here as a manual check.

## L1 · A close-up is not a whole shoe (2026-10-28)

**What happened.** `retro/vintage` was filled with a heel close-up (Simple
Shoes "OS Retro Sneaker"): the toe and most of the upper were outside the
frame. The vision model had answered `structure_clear: true` ("whole shoe in
frame"), so every rule passed.

**Why it matters.** The parameters of a part that is not in the photo cannot be
extracted; the image is useless downstream however well it shows the style.

**What the Lead agent checks now** — `review.whole_shoe_in_frame`, measured on
the original photo by `prune.py`, not asked of a model:

- the shoe's outline reaches the **left or right** edge of the frame, **and**
- the outline is squarer than a whole shoe (width / height < 1.8).

Two conditions, because each alone misfires: a product shot on a full-width
colour band touches both edges with the shoe whole (`retro/chunky`, aspect
2.18), and a 3/4 view of a whole shoe can be fairly square. When the outline
touches **all four** edges the mask has leaked into the background, so the
check does not judge (a whole black shoe on a shaded backdrop, `retro/chic`).

Validated on 28 real candidates: the 3 close-ups flagged, nothing else.

**General rule taken from it.** The principle in `skills/work-review/SKILL.md`
(a single vision model's yes/no never stands alone; here the outline's
geometry is the other check).

## L2 · A cutout can be a background panel, not the shoe (2026-10-28)

**What happened.** In the first retro poll set, p2 (an Air Jordan 3 on a grey
studio panel) was cut out as a plain grey rectangle: the mask followed the
panel, not the white shoe.

**What the Lead agent checks now** — `review.is_a_shoe_shape`: the share of its
bounding box the outline fills. Measured on 10 real images: shoes 0.60–0.76,
the panel 0.95; an outline filling more than 0.88 is rejected.

## L3 · Five poll images must be five different kinds (2026-10-28)

**What happened.** For "retro" the poll picked three Air Jordans, two of them
the same model. In sneaker retail "Retro" mostly means a re-release (Air Jordan
"Retro"), so the search is flooded with them, and choosing from style
descriptions alone did not separate them.

**What the Lead agent does now.** The chooser sees each candidate's product
title as well as its style line, with hard rules: never two of one model line,
at most one shoe per silhouette family, judge by the look and not the name. The
set is still shown to the user before anyone answers it; this one is judgement,
not measurement, so it stays a manual check.

## L4 · A root must not fill up with one shoe model (2026-10-28)

**What happened.** Retro's generic paths ended up with an Air Jordan 5 Retro
(chic) and a Jordan 7 Retro (colorful). Vetting had been relaxed so the title
counts as style evidence — and "Retro" in "Air Jordan 4 Retro" names a
re-release, not a look. The admin: candidates must never all be Air Jordans or
one model that happens to carry the word.

**What is checked now** — measured from the result's title, nothing downloaded:
- `acquire.model_line(title)`: a family-level list of known lines (every Jordan
  is one line). `fill_path(used_lines=)` skips a second shoe of a line already
  on the root, before it is downloaded or judged.
- Release words (`retro`, `classic`, `og`, `original`, `vintage`) in a title
  that names a model line are no longer style evidence (`_in_title`).
- `review.one_model_per_root`: the Lead's check over what is committed —
  generic rows and each reading's rows separately. A duplicate is dropped (not
  banned: the photo is fine) and refilled by the repair loop.
- **Poll sets too** (admin, 2026-10-28): a set never shows two shoes of one
  line. `poll.build` passes over a second one, both in Claude's picks and in
  the top-up; `selftest` checks every built set with `poll.duplicate_lines`.
  Retro set 1 (Air Jordan 4 + Air Jordan 1) was approved before this rule and
  is kept by the admin as an exception (`approved.exception` in the
  manifest); a rebuild of it follows the rule.

A model missing from `MODEL_LINES` is not caught: when one floods a root, add it.

## L5 · Every photo shows the whole shoe, the side of its upper clearly visible (2026-12-18)

**What happened.** The provisional retro Your-take set had an Onitsuka Tiger
Mexico 66 Deluxe seen from the heel (group 5) and a Reebok Classic Leather cut
off by the frame, only part of its side showing (group 2). The vetting model,
asked for one view label among ten questions, had called the heel-on photo
"lateral" and the close-up "near"; nothing checked it another way. Two
top-down Reeboks had passed the same way.

**Why it matters.** The side of the upper carries most of what a user reacts
to — overlays, stripes, panels, materials. From the heel, from above, or in a
close-up, the user cannot tell what the photo is meant to show, so their
choice says nothing about the design.

**What is checked now** (`reference_set.judge_view`, before any other
question; a photo that fails is never a member and is asked nothing more):

- the measure first: the cut-out's width / height below 0.75 fails with no
  model asked (on 274 retro photos, all 16 below 0.75 were top-down, toe-on or
  heel-on; side and three-quarter views, high-tops included, measured ≥ 0.75);
- then both judges, one focused question: the view (side / three-quarter /
  front / back / top / bottom / detail), whether the whole shoe is inside the
  frame, and whether the side of the upper is clearly visible along its
  length. Pass only if both say side or three-quarter, whole and visible;
  a split is debated, and still split is out.
- the self-review's hard check `side_view`: every picked photo passed this.
  It never relaxes.

Validated on 20 retro photos with known answers: all 13 heel-on, top-down,
toe-on or cropped photos failed (both of the cases above among them), 6 of 7
whole side or three-quarter views passed, 1 high-top went to the debate.

**General rule taken from it.** A requirement the user states about what a
photo must show is a hard check on every photo, run by the measure and both
judges — never left to one label inside a long vetting prompt.

## L6 · One shoe twice in a group: a name list never knows every shoe (2026-12-18, 2026-12-21)

**What happened.** The committed retro reference set had three Nike
Terminators in group 3, two Diadora B.Elites in group 2 and two New Balance
574s in group 1 ("574 Junior" names no brand): `acquire.MODEL_LINES` knew
none of them, and the one-per-model rule was checked only when picking. After
the list was extended, five more groups still showed one shoe twice (New
Balance 550, Common Projects Achilles, a Rare Rabbit suede shoe, a Lugz
slip-on, Vans Authentic): their titles named no brand, or a model the list
did not have.

**What is checked now.** Both judges look at every pair of a group's five,
when picking and again in the self-review (the hard `complete` check); a
split is argued out, and one that stays split counts as the same shoe.
`MODEL_LINES` stays as the cheap first filter: add a model when one floods a
root (L4); `reference_set.py reopen` reads every title again when it grows.

**General rule taken from it.** When a rule is about what a photo shows,
check the photo, and check it again on the finished set, not only where the
choice is made.

## L7 · A build that stands still has a wrong setup, not too few photos (2026-12-21)

**What happened.** "fashionable" ran 160 Translator runs without a change. Its
borderline anchor was itself strongly fashionable (and another root's photo),
so nearly nothing beat it: 6 of 143 passed. The anchors were fixed for good, so
the agent could only report it. At the same time gpt-4o-mini's "contradictions"
were all positions (77 of 132 always the second photo), not doubts about a shoe.

**What is checked now.** The anchors must stand in order for both judges before
they are used (on four roots this refused exactly the two failing ones); the
Translator can reset them on evidence; gpt's two orders are averaged; 4 runs
without a change stop the job.

**General rule taken from it.** An agent must be able to question every fixed
choice its work rests on, with evidence and a bound; and a judge's
inconsistency is measured for a pattern before its verdicts are thrown away.

## L8 · A failed call is not a bad photo, and an approved way out must be reachable (2026-12-21)

**What happened.** The OpenAI account ran empty while "sporty" was built. 321
downloaded photos were dropped as `vlm_failed`, and the Translator concluded
that the web had no more such shoes. "minimal" had four groups and needed the
approved relaxation (one pair may differ in one attribute), but the relaxation
needed five groups first and the groups tool refused such a five.

**What is checked now.** An empty account stops the run and the job waits for
credit; failed calls leave the photo open; photos lost earlier are opened
again. Before any groups exist, the relaxation is decided on the combos: no
five fit, and the last three pools did not help.

**General rule taken from it.** Before you say the supply is used up, check
that the tools worked. And walk every approved exception from start to end
once: a rule nobody can reach is not a rule.
