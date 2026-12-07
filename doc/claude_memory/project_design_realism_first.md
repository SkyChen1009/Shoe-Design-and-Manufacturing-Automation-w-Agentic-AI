---
name: project-design-realism-first
description: "2026-11-01: the 2D design brief puts realism first; TPU/print rules removed, materials and colours come from the reference shoes, the floor is \"reasonable\"; also the cavity height-50% finding"
metadata:
  node_type: memory
  type: project
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-01T15:41:33.978Z
---

On 2026-11-01 the admin decided that the design image puts realism first, to show both design and reality. The 2D brief changed as follows:
- **Removed:**
  - the `MATERIAL` block (one printed TPU, at most 5 flat colours, moulded laces);
  - the `PRINTABLE` block (the 3D-printing sentence).
- **Added:** materials and colours are taken from the reference shoes again (`REAL_SHOE` in `agents/mesh/synthesize_image.py`).
- **The one floor:** the shoe must be *reasonable*, meaning a believable, wearable sneaker that a shoemaker could make, with no accessories or fantasy parts.

**Why:** the admin wants the design to show how real the shoe can be before printing narrows it.

**How to apply:**
- Do not bring printing constraints back into the 2D brief unless the admin asks.
- Real laces, mesh or perforations may make the cavity cut fail more often (a lattice upper already failed Blender on 2026-10-30). Report such failures; do not re-tighten the brief on your own.

**Cavity finding (2026-11-01, diagnosed on retro slim 152532 and 152918):**
- The "height 50%" in every fit is real, not a measurement bug. The height sits at its floor (`FIT_MIN_SCALE`).
- The last's instep, at 40–50% of its length, hits the underside of the vamp and tongue, just in front of where the shoe's opening ends (about 38% of the length).
- The heel is not the cause.
- Even with width at 50%, height 90% fits at no length.
- The length-first greedy order also spends all the slack at height 0.5.
- Regenerating with "roomier" did not change it.
- Fix options were proposed to the admin and not yet chosen.

**Throat-slot experiment (2026-11-01, scratch only, not yet in cavity.py):**
- Design: realism mesh 231521. The experiment opened a 40 mm slot from the collar's front to THROAT and counted it as opening.
- Effect on the trade-off: at height 0.9, length 0.67 fits, where before nothing fit; at height 0.8, length 0.72 fits, where before 0.51 fit.
- Problems with the slot as built:
  - it left fins of the tongue standing up;
  - the length-first order still reports height 51%.
- **The admin rejected it on 2026-11-01:** "這個改動不好". The cavity method stays as committed on 2026-10-30, with no slot, the tongue kept, and length first. Do not propose cutting the throat open again unless the admin brings it up. See [[project-cavity-fit-by-stretch]] and [[project-agentic-rollout]].
