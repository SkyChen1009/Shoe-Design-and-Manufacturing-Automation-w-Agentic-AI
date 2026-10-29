---
name: design-generation
description: Turn the user's chosen kansei paths and foot size into a new design image, a mesh scaled to that foot, and a printable shoe with the last's cavity cut in it, keeping designs for different words visibly different. Use when the user asks for a design at the Spec step, or for a shoe's cavity / print model.
---

# Design generation

**Agent:** 3D Mesh Generation · **Code:** `agents/mesh/aggregate.py`,
`repair_params.py`, `synthesize_image.py`, `diversity.py`, `resolve_size.py`,
`scale_mesh.py`, `verify_mesh.py`, `cavity.py`, `render_views.py`,
`open_scene.py` · **Data:** `data/generated/designs/`, `data/generated/meshes/`

## Steps

1. **Exemplars** — the images on the chosen paths; images found under the
   user's poll reading come first (`/api/design` sends `reading`), then
   three-quarter views (`full`, `near`, `lateral`). Each exemplar's SD score
   (`sd_rank.score_scope`) is reported beside it in the response
   (`exemplars`) as a reference for this agent — it does not weight, filter
   or order anything.
2. **Aggregate** (`aggregate.py`) per parameter kind, pushed **away from the
   corpus average** (`CONTRAST = 0.6`, kept inside the corpus range) — a plain
   mean converges every design on the average shoe.
3. **Repair** (`repair_params.py`) only what is physically impossible (negative
   drop, heights above the collar). Never clamp merely unusual values: that
   deletes the differences between designs. Every change is logged.
4. **Design image** (`synthesize_image.py`) — see *The design image* below.
5. **Diversity** (`diversity.py`): distance from designs made for **other**
   words; below `MIN_DISTANCE` (0.08) the design is a near-duplicate. It is
   reported in the `/api/design` response (`diversity.too_similar`) and acts
   on nothing. On 2026-10-28 the admin cleared every earlier design and its
   history (kept outside the project in `_removed_20261022/designs_20261028/`)
   and will set out a new approach to differentiation; until then, do not
   regenerate on it.
6. **Mesh and size**: Meshy (30 credits, click-only, `parameter-extraction`),
   then `scale_mesh` onto the last from `resolve_size`, then `verify_mesh`.
7. **Cavity** (`cavity.py`, Blender headless) — see *The cavity* below.
8. **Check and show**: `render_views.py` (360°), sections where in doubt, then
   `open_scene.py` opens the `.blend` in Blender's window for the admin.

## The design image

ONE generated image per design (the seven-image component route was dropped
to save cost). The brief leads with the design intent; the only fixed framing
is what reconstruction needs — one shoe, side profile, plain background, no
text or logos — plus three fixed blocks, because **whatever the image shows,
Meshy reconstructs and the printer must make**:

| block | says | why (admin) |
|---|---|---|
| `PRINTABLE` | the admin's own sentence on 3D printing; a simplified one-piece moulded shoe; **≤ 5 flat colours**; no fabric / knit / mesh / suede / leather texture (exemplar materials are read as colours only); no laces, toggles, pull loops or other separate parts — lacing and panels are shallow relief | 2026-10-28 |
| `FOOT_OPENING` | a wide collar opening from the heel to about mid-shoe, a thick smooth rim all round | 2026-10-28: a collar narrower than the last's ankle was destroyed by the cut |
| `FOOT_ROOM` | above the midsole the upper holds a whole foot (toe-box height, high instep, heel counter well above the heel); a moderate midsole, not a platform | 2026-10-29: the last stands on the footbed, and a platform design had too little room above it |
| `TONGUE` | a visible tongue, moulded in one piece, lying **forward** along the instep and ending at the front of the opening — never leaning back into it | 2026-10-29: the first printable design was a slip-on with no tongue in the image, so the mesh had none; a printed tongue cannot be pushed aside by the foot |

Before Meshy, look at the image: if the tongue, the opening or the colours are
not as the blocks ask, say so — fixing them later in the mesh costs more.

## The cavity

`python agents/mesh/cavity.py <shoe.glb> --size 9 --collar low` (≈ 10 min).
The last is subtracted from the shoe so a foot fits. Sizes are US men's 7–15
in half sizes (`resolve_size.US_SIZES`); the last fixes the size — one last
per size from the last set; the template `shoe-last-template.obj` is US M 9.
**The shoe is enlarged to fit the last, never the last shrunk: the last is the
fit.** Every stage is saved to the `.blend` in its own collection.

### Pipeline, in order

1. **Last**: largest piece, holes fan-filled, voxel-remeshed (1 mm, cached);
   turned upright (the template is stored upside down) and levelled to a heel
   drop of `DROP_RATIO` × length.
2. **Shoe**: merge the glTF's UV-seam splits, fill the few holes, remove fins
   and twisted (flipped) faces, drop loose bits.
3. **Align**: scaled to the last's length plus two walls; heel to heel,
   centred. **Seat** (`--seat`, admin 2026-10-29: `footbed`): the last
   stands on the design's own footbed (found by rays up through the heel
   seat), and never lower than `SOLE_MM` (15) above the shoe's bottom;
   `--seat sole` puts it at `SOLE_MM` only. Left and right
   are both tried; the one needing less enlarging wins. Long edges are split
   (≤ 4 mm) so constraints have vertices to hold.
4. **Ball width**: if the forefoot is narrower than the last + 2 × (wall +
   2 mm), widened uniformly (cleaner than bulging the sides).
5. **Heel pull-back**: a tab leaning over the last's back is **sheared back**
   (≥ 6 mm behind the last at every height), heel only, fading 40 mm forward,
   locked at the ground — never cut off (admin 2026-10-29).
6. **Opening, measured once**: the shoe's own collar — last points above the
   rim of its side walls, not covered by skin, behind the throat (0.62 ×
   last length). From it the rim surface `z_top` (where the foot comes in).
   Kept fixed from here: measured again on a moved shoe it drifted.
7. **Tongue forward**: a tongue leaning back into the opening is **sheared
   forward** (centre strip only, fading 70 mm ahead and at its edges) until it
   clears the way in — never cut (admin 2026-10-29). With the `TONGUE` block
   this should be ~0; the report says how much (`tongue_moved_forward_mm`).
8. **FFD**: where the last lacks `WALL_MM` (5) of skin outside the opening,
   the whole shoe bends by a Bernstein lattice (coarse to fine, best round
   kept; 6 mm clearance; ≤ 6 mm per round; nothing moves at the ground). The
   collar is **stretched over the last's cone, never cut**; the texture
   stretches, never breaks.
9. **Eyelets**: small clusters (≤ 8 mm) of last points with no skin over them,
   away from the rim, are the design's through-holes; a cylinder is cut
   through each so they stay open (admin 2026-10-29: the wall had sealed them).
10. **Wall guarantee**: the last grown 5.6 mm, clipped at the collar's own rim
    (never above the design's top), is united with the shoe. It makes every
    point round the cavity ≥ 5 mm whatever the design does there, and backs the
    thin collar instead of cutting it (admin 2026-10-29).
11. **Cut**: the shoe is rebuilt as one voxel solid (0.7 mm), united with the
    wall, minus the last **and its way in** (the last's tip above the rim swept
    straight up — a prism, it cannot fold) and the eyelet channels. Manifold
    solver; a result that is not one clean solid is re-voxeled, never patched.
12. **Finish**: slits between the design's lining and the wall are closed
    (only faces looking at the last move — outward features never do); the
    outside is snapped back onto the design's surface (≤ 1.5 mm) so its
    reliefs survive the voxels; the collar's top edge is relaxed smooth;
    vertex colours are taken from the design's texture (cavity grey).

### Expected result (the `.json` report)

- `ok: true` = one closed piece (`result_health`: 0 open / 0 non-manifold
  edges, 1 piece) **and** `body_breach` 0 **and** `body_thin` 0.
- Walls are measured on the finished shoe along the last's normal
  (horizontally within 15 mm of the rim). Reported apart, not in the verdict:
  `collar_edge_failing` (within 6 mm of the rim, where the opening is cut) and
  `eyelet_points` (inside the holes).
- Also reported: `heel_pulled_back_mm`, `tongue_moved_forward_mm`,
  `eyelet_holes`, `shoe_mm_before/after`, `wall_histogram_mm`,
  `failing_cells`, `coloured`.
- Reference run (US M 9, 2026-10-29): ok, body 0/0, collar edge 0, dims
  289 × 117 × 119 mm.
- Files: `<stem>.cavity_US<size>_<collar>.{glb,stl,json,blend}`.

### Checking — measured, then looked at

- **360°, not three-quarter views** (admin 2026-10-28): `render_views.py`
  renders 12 azimuths + top + bottom into one sheet. Look at every tile.
- When a part looks wrong, **cut sections** (bisect the `.blend` objects at a
  plane) and compare *shoe as generated / after FFD / last / result* before
  changing code — e.g. the tongue tip was 16 mm deep in the last, which is why
  the first tongue fix left it behind.
- Show the admin the result in Blender (`open_scene.py <blend> side|top|…`),
  interactive, not only renders.

### Rules learnt (admin decisions)

- Design features are **moved, never cut**: collar stretched by FFD, heel tab
  pulled back, tongue pushed forward, thin collar edge thickened, eyelets kept
  open. A cut that removes part of the design is a failure, not a fix.
- Keep the original mesh's outside features; the 5 mm wall stays inside.
- No untextured material may show on the outside except the cavity and the
  collar's top edge.
- Every fix that moves geometry fades smoothly and locks the ground: the sole
  must not cave in, the heel must not bulge.

### Known limits

- The `.blend` keeps the *shoe as generated* after the heel and tongue moves.
- Eyelet detection can miss a hole whose skinless cluster is under 2 points;
  check the side tiles.
- `open_scene.py`'s `back34` view looks from below; use `side` or `top`.
- The wall never rises above the design's own top (`wall_top`): ahead of the
  opening it once stood round the last's ankle as a 30 mm untextured fin.
  Where the design does not cover the last, that now shows as a breach in
  the report instead of being hidden by plain wall.
- Second design with a tongue (2026-10-29, open — none of these is usable):
  - `--seat sole`: the last's ankle front breaks through the lateral collar
    corner beside the tongue (x ≈ 90, z 80–90 mm), body breach 161.
  - `--seat footbed`: Meshy's "footbed" is a shallow pocket 36 mm above
    the sole level, with far less room above it than a foot needs; the FFD
    blew the shoe up to 309 × 162 × 135 mm and tore the tongue and collar.
  - A finer (14, 7, 7) lattice moved the breach to the heel collar and bent
    a flap out of it; removed.
  The mesh's inside does not hold a real foot.
- Third design, with `FOOT_ROOM` (2026-10-29, open): footbed seat lifts the
  last 17.9 mm and the shoe keeps its shape (283 × 109 × 147 → 304 × 125 ×
  150 mm), but `ok: false`: body breach 44 / thin 82 at the front corners
  of the opening (x ≈ 90, z ≈ 90, both sides); the tongue is pushed the full
  30 mm (`TONGUE_MAX_MM`) and the tops of the tongue and eyelet panels are
  thin, ragged flaps.

## Rules

- Millimetres come **only** from the user's foot (`resolve_size.py`) — never
  from a photo, Meshy or a default.
- Every value records where it came from: exemplar, repair or default.
- Image generation and Meshy cost money: only on an explicit request. Before
  regenerating, move the old design's files to the `_removed_*` folder, do
  not delete them.
