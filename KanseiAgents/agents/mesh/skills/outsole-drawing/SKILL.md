---
name: outsole-drawing
description: Give a design a real outsole -- search the web with the user's kansei words + "sneaker outsole" for soles seen from below, choose the closest, generate the design's front, back and bottom views (the bottom with that tread) for Meshy's multi-image-to-3D, then carve the bottom view's tread into the mesh. The views are for Meshy only, never shown to the user. Use on every accepted design, before make_mesh.
---

# Outsole drawing

**Agent:** 3D Mesh Generation · **Code:** `agents/mesh/outsole.py`
(`prepare`), `agents/mesh/synthesize_image.py` (`generate_view`, `VIEWS`),
`agents/visual/meshy_client.py` (`submit_multi`), `agents/mesh/tread.py`
(Blender), tools `find_outsoles`, `make_views`, `make_mesh`, `carve_tread` in
`agents/mesh/tools.py` · search:
`agents/trend/acquire.py` (Serper) · **Data:**
`data/generated/outsoles/<design>/`, `data/generated/designs/views/`

## Why (admin, 2026-11-03)

"目前的外鞋底都過於單調": from one side view Meshy invents the ground face.
Meshy's **multi-image-to-3D** takes up to 4 views of one object, so the
design goes with its front, back and bottom views; the bottom view carries a
real outsole's tread. The admin's rules:

- **No reverse image search** ("不要使用以圖搜圖，將輸入的感性語彙+運動鞋進行搜索…
  使用其他的方式太不安全了"): the design image never leaves the machine for a
  search. Meshy receives the views as data URIs, not public links.
- **The closest outsole** is used even when none matches well.
- **The user's page does not change** ("切記不要讓使用者看到的UI看到這些，UI維持現狀
  就好"): the views and outsole photos are never shown -- no `_ui`, no
  `tell_user` about them; the page shows the design and the 3D model as before.

(A first version drew the outsole onto the finished mesh's texture; replaced
the same day by the views. The texture never shaped the sole; the views do.)

## Steps

1. **Search** -- `find_outsoles(design)`, after `generate_design` passed its
   photo check: two Serper image queries on the user's words,
   `"{features} {root} sneaker outsole"` and
   `"{features} {root} sneaker sole bottom view"` ("view" matters: without it
   the second query brought mostly side views), every result downloaded.
2. **Measure** (`outsole.prepare`): each photo cut from its background
   (`prune`'s mask), turned so its length runs left to right, put on white.
   `usable` when the subject is `SOLE_ASPECT` (1.8–5) times as long as wide.
   A low side view can pass this measure: the contact sheet shows it.
3. **Choose** on the contact sheet (`candidates.png`): drop any with a
   **brand logo or lettering** (a heel flag, a name in the arch) and any that
   is not a sole from below; of the rest, the one whose kind of sole suits
   the design (a lugged platform for chunky, a gum cupsole for a court shoe).
   Nothing clean → the closest anyway (admin), and the prompt leaves logos out.
4. **Views** -- `make_views(design, outsole)` (PAID, 3 image generations):
   `generate_view` sends the design (image 1) -- and for the bottom view the
   outsole (image 2) -- with `input_fidelity` high: the same shoe seen from
   the front, from behind, and from below with image 2's tread fitted to its
   own sole outline in its own sole colours. Each is cut out (`prune`).
5. **Check** the views it returns: the same shoe in every view (shape,
   colours, details), each whole on white, the tread from below. Not the same
   shoe → `make_views` again with `extra` naming what differs (at most
   `MAX_VIEW_SETS` = 2 per design).
6. **Mesh** -- `make_mesh(design)`: the design first (Meshy builds the mesh
   facing its first image, as the single-image mesh did), then the views
   that cut out cleanly, to `multi-image-to-3d` (`MULTI_MODEL` meshy-7.1).
   Without views it falls back to the single image.
7. **Tread** -- `carve_tread(design)` (free, ~1 min), before `fit_cavity`.
   Meshy keeps the bottom view's outline but leaves the sole's face flat
   (measured on 141950, 2026-11-03: one height under the whole sole). The
   admin: "把紋路刻上去". `tread.py`:
   - the lugs from the bottom view: the closed outlines of its shading edges
     (white on white: brightness alone fails), filled;
   - the view fitted onto the mesh's footprint, sampled from below, box to
     box; heel/toe and sides by the best overlap (`outline_iou`, at least
     `MIN_IOU` 0.80);
   - inside a 4 mm rim, the ground between the lugs sinks 1.2 mm along the
     underside (one boolean difference). The lugs and the rim stay on the
     ground: length, width, height and footprint do not change
     (`size_change_mm` 0), and the last (15 mm above the bottom) is never
     reached. The shading normals are kept as they were.
   Look at the two images it returns (the lugs found over the view; the
   carved underside). `ok` False (no tread found, the outline does not
   match, the cut did not close) → the mesh stays as Meshy made it; go on.
8. Then `fit_cavity` as usual: it cuts the carved mesh (`tread_carved`).
   The first carve (141950): 37 lugs, overlap 0.92, 36 % of the sole still
   on the ground; the fit and every delivery check unchanged.

## Rules

- Two Serper queries per design (cached by query: the same words cost once).
- Outsole photos serve this design only; they are not added to the image
  table (the Translator's photo check rejects a bottom view: `view:other`).
- The mesh as Meshy made it is kept (`glb_meshy` in the design book); the
  carved one is `<design>.tread.glb`, and the user's 3D view shows it.
- Views and their prompts are kept beside the designs
  (`designs/views/<design>.<view>.png`, `.prompt.txt`) for the admin to audit.
