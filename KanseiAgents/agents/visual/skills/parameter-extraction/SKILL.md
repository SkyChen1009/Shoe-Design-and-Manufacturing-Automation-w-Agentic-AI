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

## Three-quarter views first (admin decision, 2026-10-28)

Exemplars are chosen in the order `full` → `near` → `lateral` (vetting's view
grade, after the user's reading). `extract(asset, client, view=...)` names the
view in the landmark prompt and, for a 3/4 shot, has every height read on the
**near-side profile** — the top of the upper sits higher than the profile and
read high under the old side-view prompt (`EXTRACT_VERSION` 6; the view is in
the cache key). Widths stay null: a 3/4 view shows them foreshortened by an
angle nobody measured.

## Meshy

Image → 3D mesh costs 30 credits per reconstruction. It runs **only on an
explicit click** (a user's or the admin's), never from a loop. The task id is recorded before
waiting, so a crash never pays twice.

## Known issue

Heights read high on three-quarter views under v5 (the prompt assumed a side
view); v6 addresses it, and `agents/mesh/repair_params.py` still caps what is
impossible for the chosen collar. Check the overlays of the first v6 designs.
