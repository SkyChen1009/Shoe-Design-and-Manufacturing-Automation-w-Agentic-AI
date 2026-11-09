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
- Do not judge whether an image belongs on a path (that is `image-vetting`
  and `work-review`), and do not scale anything to a foot.

## Appearance required, numbers optional (admin decision, 2026-11-04)

The admin's rule: "visual extractor agent 如果無法抽取圖片的參數，需要呼叫translator agent
再使用該關鍵字進行類似的查詢，直到可以把每個部件的形狀、顏色、材質都提取出來為止，其餘數值的參數非必要提取".

**Why.** On 2026-11-04 the user picked black on Your take. The reading's black-leather photo was dropped because it was a pair, which makes the proportions measure wrong. Yet all 18 of its appearance fields had been read (black, smooth leather), and the design took another user's light-blue shoe instead.

**Required: the appearance, 18 fields.**
- They are `extract_2d.APPEARANCE`: the six components × `shape`, `texture` (the material) and `color`.
- `appearance_gaps(params)` counts the missing ones. A field is missing when it is empty, or when its value says it could not be seen ("not visible", "hidden", "unknown"...). "none", as for the eyelets on a slip-on, is a description, not a gap.
- The descriptor call is repeated up to 3 times while a field is missing.

**Optional: the numbers.**
- A landmark failure no longer ends the extraction. The result carries `numbers_failed` and the appearance only, and it is cached like any other.
- Visual's `verdict` records `usable`, the appearance check (counted in the tool), and `numbers_usable`, Visual's judgement.
- The Mesh agent sends every photo with `usable` as a reference. Only photos with `numbers_usable` feed the proportions; when there are none, the corpus' averages are used.

**A photo Visual cannot read is replaced by one like it.** The admin: "translator agent 會得到和剛剛拒絕的圖類似，但這次是可以提取出參數的參考圖".
- Appearance incomplete → there is no limit on the rounds.
- Numbers not usable → **one round** ("數值失敗只試一輪"). If it fails, the photo stays and the corpus' averages are used.

The steps:
1. `verdict` returns the Translator's job: the photo's own root, feature and query; **this user's reading**; and what could not be read. It passes the photo as `like`, so `look_picks(..., like)` shows it after the picks, and `new_pool(..., like)` makes vetting judge closeness to it as one more pick.
2. Visual sends it with `ask_agent("translator", ...)`.
3. The Translator calls `look_picks`: the user's Your take picks are the few-shot examples for the search, not the keyword alone.
4. It searches like the query, with the missing parts in view, vets the results against the picks, and returns one through `hand_exemplar`.
5. That photo is recorded in the session only (`exemplar_extras`). It never goes into the image table and never appears on the user's screen. Trend will not find it again.
6. Visual extracts it and records `verdict(..., replaces=old)`. A replacement that can be read takes the old photo's place (`replaced_by`). After a failed numbers round, the replacement is marked not usable and the old photo stays.
7. For the appearance, repeat until it is complete.

This replaces the 2026-11-03 route, in which Visual reported to the Lead and the Lead dispatched the Translator for a generic photo.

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
