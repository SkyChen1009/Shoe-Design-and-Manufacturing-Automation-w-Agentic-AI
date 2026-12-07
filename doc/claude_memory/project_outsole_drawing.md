---
name: project-outsole-drawing
description: "2026-11-03: Mesh agent text-searches an outsole (never by image), makes hidden front/back/bottom views, Meshy builds from all 4 (multi-image), then carve_tread cuts the bottom view's tread 1.2 mm into the flat sole; UI unchanged"
metadata:
  node_type: memory
  type: project
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-02T17:11:27.934Z
---

On 2026-11-03 the admin asked for a new step after `make_mesh`, because Meshy's outsoles are too plain: draw a real outsole on the mesh.

**Admin decisions (2026-11-03):**
- Colour only, no relief.
- Draw the closest outsole even when none matches well.
- **NO reverse image search.** The admin said "不要使用以圖搜圖，將輸入的感性語彙+運動鞋進行搜索…使用其他的方式太不安全了". The search is text only: the user's kansei words + "sneaker outsole" / "sneaker sole bottom view" through Serper. The design image never leaves the machine.

**Replaced the same day: multi-image views** (the admin chose Meshy multi-image-to-3D):
- `find_outsoles` runs right after `generate_design`, with no mesh needed.
- `make_views` is PAID: 3 gpt-image-2 edits make the front, back and bottom views. The bottom view uses the chosen outsole photo as image 2, in the design's sole colours.
- `make_mesh` sends the design first plus the cut-out views to `multi-image-to-3d` (meshy-7.1, data URIs).
- **The UI must not show the views or the outsoles** ("UI維持現狀"): no `_ui`, no `tell_user`. They are stored in `designs/views/`.
- The texture-drawing version (`draw_outsole`) was removed. A copy is in the session scratch.

**Trial on chunky 001327:**
- The three views were consistent.
- The mesh had a lugged pod outsole.
- Fit was 62/72/51 and all delivery checks passed.
- Trial cost: 3 images + 30 credits.

**Tread carved (2026-11-03, later):**
- Meshy multi-image kept the bottom view's OUTLINE but left the sole face flat. Measured on minimal 141950: one height under the whole sole, no texture either.
- The admin chose "把紋路刻上去" (relief, not colour) and approved.
- New `agents/mesh/tread.py` plus the tool `carve_tread` run after `make_mesh` and before `fit_cavity`.
  - Lugs are found from the bottom view's shading-edge outlines. Brightness, ridge and shading integration all failed on white-on-white.
  - The view is fitted onto the mesh footprint, box to box, with the flip chosen by best IoU (MIN_IOU 0.80).
  - Inside a 4 mm rim, the ground between lugs sinks 1.2 mm by one EXACT boolean. Size is unchanged.
  - Shading normals are stored as vectors and restored. Merging the seams otherwise bends Blender's relative custom normals into white patches.
- Test on a session copy:
  - IoU 0.915, 37 lugs, 36% of the sole on the ground;
  - the fit is unchanged at 75/79/50 and all delivery checks pass;
  - the tread survives into the cavity STL.
- The Meshy mesh is kept as `glb_meshy`.

**Caveat:** reusing a design id overwrites its mesh and cavity files. In normal flow each design gets one mesh, so this does not happen.

See [[project-cavity-fit-last-inside]].
