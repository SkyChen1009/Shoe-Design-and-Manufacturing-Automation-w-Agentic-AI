# Lead agent — lessons

Each lesson is a mistake that got past an agent, and the check the Lead agent
now runs because of it. A lesson becomes code in `review.py` (`CHECKS`) when it
can be measured; otherwise it stays here as a manual check.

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

**General rule taken from it.** Do not let a vision model's yes/no stand alone
on anything that can be measured from pixels. Measure it, and keep the model's
answer as a secondary signal.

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
