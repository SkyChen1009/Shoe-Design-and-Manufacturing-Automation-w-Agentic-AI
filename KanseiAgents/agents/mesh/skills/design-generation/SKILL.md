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
7. **Tongue lifted, not cut** (admin 2026-10-29): wherever the design covers
   the last's top — a tongue over the instep, a collar curling in — the foot
   slides in *under* it, so the way in does not cut that column
   (`covered_top`, report `way_in_columns_under_the_design`); the lattice
   lifts the tongue off the instep instead. (Pushing the tongue forward out
   of the way in was tried first: it stacked the tongue 30 mm onto the vamp.)
8. **FFD**: where the last lacks `WALL_MM` (5) of skin outside the opening,
   the whole shoe bends by a Bernstein lattice (coarse to fine, best round
   kept; 6 mm clearance; ≤ 6 mm per round; nothing moves at the ground). The
   collar is **stretched over the last's cone, never cut**; the texture
   stretches, never breaks.
9. **Eyelets with a hole in the mesh**: small clusters (≤ 8 mm) of last
   points with no skin over them, away from the rim, are the design's
   through-holes. A cylinder is cut through each so they stay open (admin
   2026-10-29: the wall had sealed them).
10. **Thin sheets thickened**: design sheets under `MIN_SHEET_MM` (2) — tops
    of tongue and eyelet panels — get thicker, half on each side, before the
    voxel rebuild (it shredded them into ragged edges).
    - **Moulded eyelets punched through** (admin 2026-10-29: the laces must
      pass). Meshy makes eyelets as cups with a floor, so step 9 finds none,
      and the wall sealed them. `eyelet_recesses` runs on the thickened skin;
      on the thin skin, one cup floor scored under the limit and the lateral
      row broke. It works like this:
      - A **cup** is a vertex 35 mm above the ground whose surface rises
        `EYELET_DIMPLE_MM` (0.6) all round, in 8 sectors 2.5–5.5 mm out.
        The cup must be seen from outside (one ray of a 25° cone escapes) and
        have the last under it within 30 mm.
      - Cups alone include the slit beside the tongue, sole grooves and collar
        ribs. The **eyelets** are each side's best **row**: ≥ 3 cups,
        `EYELET_STEP_MM` (12–30 mm) apart, turning < 30°. Uneven spacing costs
        0.1 per mm: without that cost, a cup between two eyelets outscored the
        real one.
      - Each eyelet gets a hole of radius `EYELET_HOLE_MM` (2, for a 4 mm lace),
        **straight from its floor to the nearest point of the last**, 3 mm
        past the floor. Along the cup's own axis, the front cup ran 27 mm
        through the wall and left 0.6 mm sides. At 1 mm past the floor, two
        floors stayed shut, because the voxel rebuild and the snap move it.
11. **Wall guarantee**: the last grown 5.6 mm, clipped at the collar's own rim
    and **never above the design's own top** (ahead of the opening it once
    stood round the last's ankle as a 30 mm untextured fin), is united with
    the shoe. Every point round the cavity gets ≥ 5 mm, and thin collars and
    the lifted tongue are backed instead of cut (admin 2026-10-29).
12. **Cut**: the shoe is rebuilt as one voxel solid (0.7 mm), united with the
    wall, minus the last **and its way in** (the last's tip above the rim swept
    straight up — a prism, it cannot fold) and the eyelet channels. Manifold
    solver; a result that is not one clean solid is re-voxeled, never patched.
13. **Finish**: slits between the design's lining and the wall are closed
    (only faces looking at the last move — outward features never do); the
    outside is snapped back onto the design's surface (≤ 1.5 mm) so its
    reliefs survive the voxels; the collar's top edge is relaxed smooth,
    including where it dips below the rim; vertex colours are taken from the
    design's texture (cavity grey).

### Expected result (the `.json` report)

- `ok: true` = one closed piece (`result_health`: 0 open / 0 non-manifold
  edges, 1 piece) **and** `body_breach` 0 **and** `body_thin` 0.
- Walls are measured on the finished shoe along the last's normal
  (horizontally within 15 mm of the rim). A breach must be seen by four more
  rays 0.3 mm round it (one ray slips through along a mesh edge;
  `breach_rays_rechecked`).
- Reported apart, not in the verdict: `collar_edge_failing` — within 6 mm of
  where the opening is cut: under the rim surface, under the collar's own top
  where it dips below the rim, and round the back edge of a tongue — and
  `eyelet_points` (inside the holes).
- Also reported: `footbed_lift_mm`, `heel_pulled_back_mm`,
  `way_in_columns_under_the_design`, `sheets_thickened`, `eyelet_holes`,
  `eyelets_moulded`,
  `shoe_mm_before/after`, `wall_histogram_mm`, `failing_cells`, `coloured`.
- Reference runs (US M 9, 2026-10-29):
  - first design (no tongue, `--seat sole`): ok, 289 × 117 × 119 mm.
  - third design (`TONGUE` + `FOOT_ROOM`, footbed seat, last lifted 17.9 mm):
    ok, body 0/0, 283 × 109 × 147 → 304 × 121 × 147 mm; tongue intact and
    lifted; no ragged edges; 8 moulded eyelets (4 a side) punched through.
- Files: `<stem>.cavity_US<size>_<collar>.{glb,stl,json,blend}`.

### Checking — measured, then looked at

- **360°, not three-quarter views** (admin 2026-10-28): `render_views.py`
  renders 12 azimuths + top + bottom into one sheet. Look at every tile, and
  at the design's own 360° sheet: a feature already in the design (the ribbed
  heel lining of the third design) is not a defect.
- When a part looks wrong, **cut sections** (bisect the `.blend` objects at a
  plane) and compare *shoe as generated / after FFD / wall ring / last /
  result* before changing code — e.g. the tongue tip was 16 mm deep in the
  last, and the "spike" behind a tongue was the wall, not the tongue.
- **Eyelets**: cut a section through each hole along the last's normal, and
  render each hole from inside the cavity against a coloured background. The
  colour must show through every hole.
- Show the admin the result in Blender (`open_scene.py <blend> side|top|…`),
  interactive, not only renders.

### Rules learnt (admin decisions)

- Design features are **moved, never cut**: collar stretched by FFD, heel tab
  pulled back, tongue lifted along the instep, thin edges thickened, eyelets
  kept open. A cut that removes part of the design is a failure, not a fix.
- Keep the original mesh's outside features; the 5 mm wall stays inside.
- No untextured material may show on the outside except the cavity and the
  collar's top edge.
- Every fix that moves geometry fades smoothly and locks the ground: the sole
  must not cave in, the heel must not bulge.
- The last stands on the design's footbed; if the design has no room above
  it for a foot, fix the design (`FOOT_ROOM`), not the fit.

### Tried and dropped

- Tongue pushed forward out of the way in — stacked it onto the vamp.
- A finer (14, 7, 7) lattice — moved the breach and bent a flap out.
- A local push round failing points — raised the deficit at every step size.
- Footbed seat on a platform design (second design) — Meshy's footbed was a
  shallow pocket; the shoe blew up to 309 × 162 × 135 mm and tore.

### Known limits

- The `.blend` keeps the *shoe as generated* after the heel pull-back.
- Eyelet detection can miss a hole whose skinless cluster is under 2 points;
  check the side tiles.
- A moulded eyelet must be a cup at least 0.6 mm deep, in a row of at least 3.
  Shallower printed-on eyelets, or a design with only two a side, get no
  holes. The hole reaches the cavity, not the tongue's underside: the lace
  runs inside, between the foot and the wall.
- `open_scene.py`'s `back34` view looks from below; use `side` or `top`.

## Rules

- Millimetres come **only** from the user's foot (`resolve_size.py`) — never
  from a photo, Meshy or a default.
- Every value records where it came from: exemplar, repair or default.
- Image generation and Meshy cost money: only on an explicit request. Before
  regenerating, move the old design's files to the `_removed_*` folder, do
  not delete them.
