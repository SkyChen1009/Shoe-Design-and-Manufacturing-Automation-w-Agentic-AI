---
name: parameter-extraction
description: Turn one vetted shoe image into the design parameters of its six components, as proportions of the shoe, and optionally into a 3D mesh. Use when exemplars are needed for a design, or a user asks for a mesh of an image.
---

# Parameter extraction

**Agent:** Visual Design · **Code:** `agents/visual/extract_2d.py`,
`meshy_client.py`, `feature_schema.csv` · **Data:** `data/cache/extract_2d/`,
`data/generated/meshes/`, `data/generated/overlays/`

## Rules

- Parameters are **proportions** of the shoe's own bounding form, never
  millimetres — they must survive rescaling onto any foot. Millimetres come
  only from the user's foot (`design-generation`).
- `extract(asset)`: three landmark readings per image, median taken; component
  boxes; descriptors. Cached by asset + `EXTRACT_VERSION`; bump the version
  when a prompt changes so stale readings are not reused.
- The 61 parameters are of different kinds (ratio, angle, count, enum,
  descriptor) — see `feature_schema.csv`; never average across kinds.
- Do not judge whether an image is usable (that is `image-vetting` and
  `work-review`), and do not scale anything to a foot.

## Meshy

Image → 3D mesh costs 30 credits per reconstruction. It runs **only on an
explicit user click**, never from a loop. The task id is recorded before
waiting, so a crash never pays twice.

## Known issue

Heights read high on three-quarter views (the extractor assumes a side view).
`agents/mesh/repair_params.py` caps what is impossible for the chosen collar.
