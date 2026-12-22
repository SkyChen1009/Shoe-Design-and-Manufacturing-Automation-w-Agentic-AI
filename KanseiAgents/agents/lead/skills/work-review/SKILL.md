---
name: work-review
description: Check every image the agents committed with measured tests rather than a model's opinion, repair what fails, and turn each new mistake into a lesson and, where measurable, a new check. Use after every fill, before a poll set is chosen, and whenever an image that should not have passed is found.
---

# Work review

**Agent:** Lead · **Code:** `agents/lead/review.py` · **Lessons:** `agents/lead/lessons.md`

## The principle

Do not let a single vision model's yes/no stand alone. Choose each check's
method -- a measurement, the two-judge panel, or an agent's judgement -- on
its evidence, and write down what it rests on (admin 2026-12-17: the old
"measure whatever can be measured" rule is removed). A check runs outside the
agent whose work it checks (`runtime/selfcheck.py`). Gate only on what breaks
the downstream job (extracting the shoe's parameters); record everything else.

## The checks (`review.CHECKS` measured on the original photo by `prune.py`; `one_model_per_root` over the table)

| check | rule | lesson |
|---|---|---|
| `whole_shoe_in_frame` | outline touches the **left or right** edge **and** is squarer than a whole shoe (width/height < 1.8) → toe or heel cut off. Not judged when all four edges are touched (the mask leaked into the background) | L1 |
| `is_a_shoe_shape` | outline fills > 0.88 of its bounding box → a solid background panel, not a shoe (shoes measure 0.60–0.76) | L2 |
| `one_model_per_root` | a root's generic five, or one reading's five, show two shoes of one model line (from the titles, `acquire.model_line`) → the later one is **dropped, not banned** (the photo is fine) and refilled. Nothing is downloaded | L4 |

## The loop

    python agents/lead/review.py <root>            # report only
    python agents/lead/review.py <root> --repair   # ban + drop failures,
                                                   # refill, review again

`--repair` repeats review → ban the URL in `kansei_image_exclusions.txt` and
drop the row → refill → review, up to 3 rounds, because the next candidate can
fail the same way. Still failing after 3 rounds → stop and tell the admin.
`poll.fill_and_review` (the admin's batch fill) runs the same loop after a
reading's fill; live, the Translator applies `review.CHECKS` to every
candidate before it can be committed (`vet_pool`). When a
repair refilled something, the scope's SD scores are recomputed.

## When something gets through

1. Show the admin the image and say which rule should have caught it.
2. Write it into `lessons.md`: what happened, why it matters downstream, what
   is checked now, and the measurements that set the threshold.
3. Add a check to `review.CHECKS` with the method the evidence supports (a
   measurement or a judges' call) — validate it on real candidates (both the
   bad ones and normal ones) before trusting it, and add cases to
   `agents/translator/selftest.py`.
4. If no check can be validated yet (L3, poll diversity), keep it as an
   explicit instruction plus a manual check by the admin.
