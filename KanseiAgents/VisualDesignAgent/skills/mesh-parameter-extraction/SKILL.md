---
name: mesh-parameter-extraction
description: Turn a vetted per-path image asset into a 3D mesh (Meshy image-to-3D), segment it into the 6 shoe components, and extract the 33 design parameters as PROPORTIONS. This is the Visual Design agent's whole job — the bridge from kansei words to manufacturable geometry. Use after the Kansei Translator's kansei-image-vetting has produced an asset, not before.
---

# Mesh Parameter Extraction

**Agent:** [Visual Design](../../visual_design_agent.md)
**Input:** `KanseiTranslatorAgent/skills/kansei-image-vetting/assets/<sha1>.png` — a pruned,
square, single-shoe, clean-background asset that already passed rules 1–6.
**Output:** one row per (image, node) in `kansei_mesh_features.tsv`, plus the
mesh itself and the expert-annotation package.
**Schema:** `feature_schema.csv` — all 33 parameters, machine-readable.

## Why this skill exists

Everything upstream of here produces *words with pictures*. The project's actual
goal is design and manufacturing automation, which needs *numbers*. This is the
only step that crosses that gap: kansei word → vetted image → mesh → parameters
→ (downstream) the feature↔kansei mapping and the printable model.

It was specified from the start and was the one step never built — the previous
state of the repo said only "assets/*.png are the inputs for Meshy image-to-3D.
That step is not yet wired."

## The 6 components

`sole`, `toe_box`, `eyelet`, `counter`, `upper`, `vamp`. **`global` is not a
component** — it holds the whole-shoe constraints, which is why the schema has 7
groups but the segmentation has 6 targets.

## THE CENTRAL RULE: proportions, not measurements

A mesh reconstructed from a single photograph **has no absolute scale.** Meshy
returns a shape, not a size — nothing in one image says whether the shoe is a
US 6 or a US 13. So:

- Every geometric parameter is stored as a **ratio**, normalised by
  `shoe_length` or `shoe_width` (see the `normalised_by` column). Angles and
  counts are scale-free and stored directly.
- **Absolute size comes from the user, not the mesh.** The interface's three
  bioparameters — length (cm / size grading), width (cm / forefoot max), height
  (high/mid/low-top) — are the only absolute anchors in the system.
  `global_scale_factor` is what multiplies the proportional model up to that
  requested size.

This is the whole reason the upstream framing rules are strict. A badly framed
input yields a mesh with wrong *proportions*, and a wrong proportion is
unrecoverable — it survives every downstream step as a confidently wrong number.
(Camera angle is a different matter and is no longer gated; Meshy infers depth.
Framing it cannot infer.)

## Pipeline

Ordering follows the project's standing principle — **cheap gates first,
expensive judgement last** (`reference/scoring_workflow.md`). This deliberately
differs from the order the parameters were originally listed in: `clip_review`
appears there after the Meshy call, but it is a cheap filter and a Meshy
generation is the single most expensive operation in the pipeline. Filtering
after paying is the wrong way round.

```
asset PNG  (single shoe, clean background, structure legible)
   |
   1. clip_review(image, node_word)          CHEAP GATE, runs first
   |     CLIP-ViT image/text cosine similarity against the node's kansei word
   |     below threshold -> DROP, never generate a mesh for it
   v
   2. meshy_generate(image)                  THE EXPENSIVE STEP
   |     image-to-3D -> mesh (glb/obj) + texture
   |     needs MESHY_API_KEY
   v
   3. segment_components(mesh)               6 components
   |     part segmentation over the mesh
   v
   4. measure_mesh(components)               the ratio parameters
   |     everything with source=mesh_measure in feature_schema.csv
   v
   5. ground_regions(image, 6_components)    2D cross-check
   |     Grounding DINO / OWL-ViT / Gemini bbox on the ORIGINAL image
   |     -> EXPERT ANNOTATION REQUIRED (see below)
   v
   6. extract_direct_params(crops)           the non-geometric parameters
   |     multimodal LLM on the component crops
   |     everything with source=vlm_direct: counts, lacing pattern, perforation
   v
   kansei_mesh_features.tsv  +  mesh file  +  expert sheet
```

## Expert annotation is required, not optional

`feature_schema.csv` marks 22 of the 33 parameters `expert_annotation=yes`.
Those are the ones read off geometry, and **no automated measurement of them has
been validated yet.** The same logic that governs the image scoring applies
here: an unvalidated automatic number is more dangerous than a missing one,
because everything downstream treats it as real.

The annotation package mirrors `make_expert_sheet.py`: a stratified sample with
a double-rated overlap slice, so human–human agreement is computable and the
automatic extractor can be held to a measured ceiling rather than an assumed one.

Per the project brief this covers the **50 shoe 3D models** deliverable.

## Status — what is and is not built

| Stage | State |
|---|---|
| Asset production (upstream) | **Working** — `kansei-image-vetting` |
| `feature_schema.csv` | **Written** — all 33 parameters, grouped, normalised, sourced |
| 1. `clip_review` | Not built. Needs the same CLIP text encoder as `kansei-lookup-word` |
| 2. `meshy_generate` | Not built. **Blocked on `MESHY_API_KEY`** |
| 3–4. segment + measure | Not built. Depends on 2 |
| 5. `ground_regions` | Not built |
| 6. `extract_direct_params` | Not built |

**This file is the specification, not a working implementation.** It is written
down because the step was previously absent from the repo entirely — no skill,
no schema, no parameter list — which made it invisible to planning. The schema
is real and usable now; the pipeline needs the Meshy key to begin.

## Cancelled scope

The interface was once to let users link subnodes to the 6 design features
manually before handing off to the mesh agent. **That is withdrawn.** The
features are extracted from the reconstructed geometry here instead, which is
both more precise and does not ask the user to do the system's job.
