---
name: mesh-design-spec
description: The final design step before manufacturing. Turns selected kansei words plus their SD-scored exemplar images into a concrete, manufacturable parameter set, scaled onto a last derived from the user's foot dimensions. Use after the user has confirmed a path and entered their three bioparameters.
---

# Mesh Design Spec — words to a printable parameter set

**Agent:** [3D Mesh Generation](../../mesh_generation_agent.md)
**Consumes:** selected kansei path(s) · `kansei_target_images.tsv` (SD scores) ·
`VisualDesignAgent/skills/mesh-parameter-extraction/feature_schema.csv` (61 parameters) · the user's
three bioparameters
**Produces:** `kansei_design_spec.json` — a typed parameter document, plus a
provenance record for every value in it

---

## 1. The direction problem

Everything upstream is **analysis**: image → parameters. This step is
**synthesis**: kansei words → parameters. They are not the same operation and
the inversion is the whole of Kansei Engineering.

Two ways to invert, and only one is available yet:

| | method | needs | status |
|---|---|---|---|
| **A** | **exemplar aggregation** — take the images attached to the chosen words, combine their parameter vectors | ≥1 image per node | **usable now** |
| **B** | regression — fit parameters → SD across the corpus, then solve for the target | many images per node, PPI-calibrated scores | not yet |

**Start with A.** `TARGET_PER_PATH = 1`, so a user choosing 1 L1 + 2 L2 + 3 L3
has a sample of at most 6 images. That is far too few to fit anything, and
pretending otherwise would manufacture false precision. B replaces A's averaging
step later without changing the interface.

---

## 2. What kind of thing is a "design parameter"

The 61 are **four different kinds**, and averaging across the kinds is the
failure mode this schema exists to prevent.

| kind | n | example | may be averaged? | consumer |
|---|---|---|---|---|
| **ratio** | 24 | `heel_stack_height` = 0.14 × shoe_length | yes — weighted mean | geometry |
| **angle** | 6 | `toe_spring_angle` = 18° | yes — circular mean | geometry |
| **count** | 4 | `eyelet.pair_count` = 6 | **no** — mode, then round | topology |
| **enum** | 2 | `lacing_pattern` = criss_cross | **no** — weighted mode | topology |
| **descriptor** | 21 | `sole.texture` = "open knit" | **never** — carried, not combined | finish |
| **artifact** | 7 | `image_segment` | not a parameter at all | provenance |
| **constraint** | 2 | `minimum_wall_thickness` | from the printer, not the shoe | manufacturing |
| **absolute** | 3+1 | `shoe_length` | from the **user**, not from images | last |

So the answer to *"descriptive, numeric, or something else?"* is **all three at
once, kept apart**:

- **Numeric** (ratios, angles) drives the solid model directly. This is the only
  kind that can be interpolated between exemplars.
- **Discrete** (counts, enums) is chosen, not averaged. Six eyelets and eight
  eyelets do not average to seven-point-three.
- **Descriptive** (shape/texture/colour) is **not geometry at all**. For a 3D
  print it resolves one of two ways:
  - into a printable surface parameter — `perforation_density` is already
    numeric and prints as hole spacing;
  - or into a **finishing specification** — material and colour, which leave the
    mesh pipeline entirely and go to manufacturing.

**`minimum_wall_thickness` and `max_overhang_angle` are not design parameters.**
They come from the printer profile and act as *constraints on the others*. They
are in the `global` group for convenience, but a kansei word must never set them.

---

## 3. Aggregation, and the conflict it must not hide

For each parameter, over the exemplar images of the selected words:

```
weight(image) = w_sd × w_gate × w_round
    w_sd    = max(0, SD_Score) / SD_MAX      strength on its own axis
    w_gate  = Gate_Margin                    fraction of words confirmed
    w_round = 1 / Attach_Round               round-1 images outrank round-5
```

Then by kind: ratios and angles → weighted mean; counts and enums → weighted
mode; descriptors → collected as a list, never merged.

**The part that matters more than the averaging.** A user may select words whose
exemplars disagree — `light` + `chunky`, or `minimal` + `abundant`. The naive
result is a mean that describes *neither* word: a midsole halfway between thin
and thick is not a compromise, it is a shoe nobody asked for.

So before emitting anything:

```
for each numeric parameter:
    spread = max(exemplar values) - min(exemplar values)
    if spread > CONFLICT_TOLERANCE (0.25 of the corpus range):
        FLAG conflict, name the two words and their values, and
        DO NOT silently average
```

A flagged conflict is returned to the interface for the user to resolve — keep
one word, drop the other, or accept a stated compromise. This is R8
(no contradiction between parent and child) enforced at synthesis time instead
of at build time.

---

## 4. Foot → last → scale

**A foot is not a shoe is not a last.** See `last_grading.csv`.

```
user gives      foot_length_mm, foot_width_mm, high|mid|low
                        |
                        v
last_length  = foot_length + toe_allowance      10-13mm casual, 13-18mm athletic
ball_girth   = f(foot_width)                    fitting allowance applied
heel_to_ball = graded, NOT length × constant    this sets the flex point
collar_height= from high|mid|low                relative to ankle, not to length
                        |
                        v
global_scale_factor = last_length / reference_last_length
                        |
                        v
absolute_mm(param) = ratio(param) × last_length      (or × ball width)
```

**This is why the parameters were stored as proportions.** A mesh reconstructed
from one photograph has no absolute scale; the user's foot is the only absolute
anchor in the system. Ratios ride onto any last; millimetres would not.

Two footwear facts the grading table encodes, both easy to get wrong:

- **Toe allowance is functional, not slack.** The foot lengthens under load and
  the toes splay forward in late stance. A last cut to bare foot length fits
  standing and hurts walking.
- **`heel_to_ball` grades more slowly than total length.** Uniformly scaling a
  small last to a large one puts the flex point behind the wearer's MTP joints,
  and the shoe creases in the wrong place. This is the single most common defect
  in naively scaled footwear.

**Ball girth here is estimated from width and is the weakest number in the
chain.** Girth is a circumference; width under-specifies it. When the foot-scan
database supplies a measured girth, it must replace the estimate — the table is
built so that swap is one column.

---

## 5. Order of operations, and why

```
1. aggregate exemplars        -> proportional parameter vector
2. detect conflicts           -> stop and ask, or proceed with a stated compromise
3. build the last             -> absolute mm from the user's foot
4. scale                      -> proportions × last = absolute geometry
5. VALIDATE MANUFACTURABILITY -> against the printer profile
6. if violated                -> adjust the offending parameter, re-validate,
                                 and RECORD that the value is manufacturing-
                                 driven rather than kansei-driven
7. emit spec + provenance
```

**Step 5 must come after step 4, and this is not arbitrary.** Printability is
absolute. A 0.04 × length wall is 11 mm at size 46 and 8.8 mm at size 36 — the
same design is printable at one size and not at another. Validating in ratio
space would pass both or fail both, and be wrong once.

**Step 6's bookkeeping is the honest part.** When a wall is thickened to meet a
printer minimum, that value no longer expresses the kansei word — it expresses
the printer. If that is not recorded, a later analysis will read manufacturing
noise as design intent.

---

## 6. Output

```jsonc
{
  "request":  { "l1": "light", "l2": ["airy"], "l3": ["breezy","effortless"],
                "foot_length_mm": 265, "foot_width_mm": 98, "collar": "low" },
  "last":     { "last_length_mm": 277, "ball_girth_mm": 237,
                "heel_to_ball_mm": 190, "toe_allowance_mm": 12,
                "us_men": 8.5, "eu": 42.0 },
  "geometry": { "sole.heel_stack_height_mm": 21.6, ... },      // numeric, printable
  "topology": { "eyelet.pair_count": 6, "eyelet.lacing_pattern": "criss_cross" },
  "surface":  { "upper.perforation_density_per_cm2": 3.1 },
  "finish":   { "upper.texture": ["open knit","engineered mesh"],
                "sole.color": ["off-white"] },                 // NOT geometry
  "constraints": { "minimum_wall_thickness_mm": 1.2,
                   "max_overhang_angle_deg": 45,
                   "violations": [] },
  "conflicts": [],
  "provenance": {
    "sole.heel_stack_height_mm": {
      "value_ratio": 0.078, "from": ["light|airy|breezy"],
      "images": ["<sha1>.png"], "weight": 0.71,
      "driver": "kansei"                                       // or "manufacturing"
    }
  }
}
```

`provenance` is not optional decoration. The user must be able to ask *why is
the heel this high* and get *because you chose `breezy`, whose exemplar measures
0.078 × length*. A parameter set nobody can interrogate cannot be defended, and
cannot be debugged when a print comes out wrong.

---

## 7. Status

| stage | state |
|---|---|
| `feature_schema.csv` — 61 parameters, typed by kind and consumer | **written** |
| `last_grading.csv` — foot → last, 18 sizes | **written** |
| aggregation + conflict detection | specified, not built |
| foot → last → scale | specified, not built |
| manufacturability validation | specified, needs a printer profile |
| **parameter extraction from meshes** | **blocked on `MESHY_API_KEY`** |

The blocking dependency is upstream: without extracted parameter vectors there
is nothing to aggregate. Everything in this file is buildable and testable the
moment the first mesh yields its 61 values.

## 8. Known weaknesses, stated rather than discovered later

- **n = 1 per node.** Aggregation over a handful of exemplars is retrieval, not
  modelling. Do not report a parameter as "the value for `light`" — it is the
  value of the one image that happened to win that path.
- **The SD score is currently a near-constant.** Gating attachment at +1 leaves
  usable variance; gating at +2 left none at all and made the regression in
  method B impossible. Any tightening of `SD_MIN_KEEP` trades directly against
  the feasibility of B.
- **Ball girth is estimated, not measured.** The weakest link in the fit chain.
- **Descriptors do not survive to geometry.** "Open knit" changes what a shoe
  *is*, but a printed single-material shell cannot express it. Either the print
  process gains multi-material capability, or texture stays a finishing note and
  the kansei word is only partly realised. Do not let the spec imply otherwise.
