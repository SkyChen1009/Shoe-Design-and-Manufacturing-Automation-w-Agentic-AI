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

Run live by the Mesh agent with its tools (`agents/mesh/tools.py`; the order
and the decisions are in `agents/mesh/agent.md`, "Live"). **At most 3 design
images and 3 meshes per selection** (admin, 2026-10-30) — the paid tools
refuse more, not counting a design whose mesh failed the cavity's delivery
checks (admin, 2026-11-03: generate on until a 3D model passes).
`KANSEI_DRY_RUN=1` makes them refuse every paid step (admin tests).

1. **Exemplars** (`exemplars`) — the images on the chosen paths; images found
   under the user's poll reading come first, then three-quarter views
   (`full`, `near`, `lateral`). Each exemplar's SD score
   (`sd_rank.score_scope`) is shown beside it as a reference for this agent —
   it does not weight, filter or order anything. Visual measures the ones
   chosen (admin 2026-11-04):
   - `usable`: the appearance is complete, all six parts' shape, material and
     colour (18 fields, counted). Every usable photo is a reference;
   - `numbers_usable`: only these are aggregated. With none, the corpus'
     averages are used.

   A photo whose appearance is incomplete is replaced by Visual through the
   Translator (the user's Your take picks as the examples, no limit on the
   rounds). The replacement stays in the session (`exemplar_extras`), never
   in the table or on the screen.
2. **Aggregate** (`aggregate.py`) per parameter kind, pushed **away from the
   corpus average** (`CONTRAST = 0.6`, kept inside the corpus range) — a plain
   mean converges every design on the average shoe.
3. **Repair** (`repair_params.py`) only what is physically impossible (negative
   drop, heights above the collar). Never clamp merely unusual values: that
   deletes the differences between designs. Every change is logged.
4. **Design image** (`synthesize_image.py`) — see *The design image* below.
5. **Diversity** (`diversity.py`): distance from designs made for **other**
   words; below `MIN_DISTANCE` (0.08) the design is a near-duplicate. It is
   reported by `aggregate` (`vs_other_designs.too_similar`) for the agent to
   weigh. On 2026-10-28 the admin cleared every earlier design and its
   history (kept outside the project in `_removed_20261022/designs_20261028/`)
   and will set out a new approach to differentiation; until then, do not
   regenerate on it.
6. **Mesh and size** (`make_mesh`): Meshy (30 credits), then `scale_mesh`
   onto the last from `resolve_size`. Before it, the outsole and the hidden
   views (skill `outsole-drawing`, admin 2026-11-03): Meshy builds from the
   design plus its front, back and bottom views (multi-image-to-3D). After
   it, `carve_tread` (`tread.py`): the bottom view's tread carved 1.2 mm into
   the flat sole Meshy leaves, the size unchanged -- before the cavity.
7. **Cavity** (`fit_cavity`; `cavity.py`, Blender headless, ≈ 30 s) — see
   *The cavity* below. Admin checking (2026-11-03): with the server started
   with `KANSEI_ADMIN_BLENDER=1`, every cut also opens Blender's window on the
   finished shoe (`open_scene.py`); off for users. The agent reads the fit and decides: deliver, run
   again with `seat="sole"`, or a new design. `deliver` shows the user the
   last inside the see-through shoe beside the cut shoe — views only: the fit
   numbers and verdict stay in the report (admin 2026-10-30). Leaving the Fit
   step asks the Lead for the design (no button); it is made once per
   selection (words, reading, size, collar), and going back and forward
   shows the same result until the selection changes or Start over.
8. **Check and show**: `render_views.py` (360°), sections where in doubt, then
   `open_scene.py` opens the `.blend` in Blender's window for the admin.

## The design image

ONE generated image per design (the seven-image component route was dropped
to save cost). **The exemplars are seen, not only measured** (admin
2026-10-29): up to `MAX_REFS` (3) pruned exemplar images of the chosen paths
go to the generator with the brief (`images.edit`, `input_fidelity="high"`;
asked again without it should the model refuse the setting — gpt-image-2
did, 2026-10-30 — the `.prompt.txt` says which), and the `REFERENCE SHOES` block asks it to follow
their outline and proportion. Sent as numbers only, the references reached
the image as a few banded words and every design came out alike. **The brief
is the admin's**: it is saved as `<stem>.prompt.txt` beside the image and
never sent to the page (`/generated/` serves `.png` only). **Every generation
has its own stem** (`design_<words>_<YYYYMMDD-HHMMSS>`, admin 2026-10-30), so
image, mesh and cavity of an earlier design for the same words are kept.

**What each reference brings** (admin 2026-10-30: "combine what they have in
common" left only a sole and a colour). Measured on each exemplar's own
parameters as a deviation from the corpus — (value − corpus mean) / corpus
range (`synthesize_image.reference_features`):
- *Shared*: a parameter at least two references push the same way past
  `FEATURE_MIN` (0.15); the strongest `MAX_SHARED` (4) are listed, all are
  claimed, so no reference can contradict them.
- *From image n*: each reference's strongest unclaimed deviation, one per
  component across references so two never fight over one part; a reference
  with none passes on its upper and toe shape words.
- Eyelet parameters never: the closure is not fixed by a count. No eyelet
  count or lacing pattern in `PROPORTIONS` either.
- Materials and colours come from the references (admin 2026-11-01), seen in
  the attached images and combined into one colourway. From 2026-10-30 to
  11-01 they were left out: the TPU look allowed few colours.
- **Since 2026-11-04 they are also written down** (`appearance_block`):
  - what the user's reading means and does not mean;
  - each reference's six parts: colour, material and shape, as Visual read
    them;
  - where a photo disagrees with the user, the user wins.

  This was added because the user chose black and got light blue: the one
  reference left was another user's light-blue photo, and the brief only
  said "take them from the reference shoes". `REAL_SHOE` remains only when
  there is no reading and no appearance.

The only other fixed framing is what reconstruction needs — one shoe, side
profile, plain background, no text or logos — and three blocks. **A real
shoe first** (admin 2026-11-01): the image shows how real the design can be;
the one floor is that it is *reasonable* — a believable, wearable sneaker.

| block | says | why (admin) |
|---|---|---|
| `appearance_block` / `REAL_SHOE` | right after the words: the user's reading and each reference's part-by-part colour and material (2026-11-04); materials and colours from the references (leather, suede, mesh, knit, canvas, rubber…) in one coherent colourway, each where a real shoe uses it; **reasonable**: a believable, wearable sneaker, a construction a shoemaker could make, no extra accessories or fantasy parts | 2026-11-01: realism first. Replaced `MATERIAL` (one printed TPU, ≤ 5 flat colours, moulded laces; 2026-10-30) and `PRINTABLE` (the 3D-printing sentence, one moulded piece; 2026-10-28) |
| `NOT_A_TEMPLATE` | no stock shoe — not a laceless slip-on, an eyelet strip without laces, an extra-tall collar or a plain one-piece tongue — unless the references show it; closure, collar, tongue and toe come from the references | 2026-10-30: the fixed opening and tongue blocks made every design the same slip-on |
| `FOOT_ROOM` | above the midsole the upper holds a whole foot (toe-box height, high instep) | 2026-10-29; a platform allowed, and no tall heel counter or tongue asked for, since 2026-10-30 |

Dropped 2026-10-30: `FOOT_OPENING` (a wide laceless slip-in collar) and
`TONGUE` (a tongue between two eyelet panels) — they fixed the silhouette.

## The cavity

`python agents/mesh/cavity.py <shoe.glb> --size 9 --collar low` (≈ 30 s).
**The mesh is the size; the last is fitted inside it** (admin 2026-10-29):
the generated shoe is repaired once when it arrives and then never bent,
stretched, rebuilt or patched; the largest last it holds with a `WALL_MM` (5)
wall is cut out of it — 75% of the user's last is acceptable (admin). Sizes are US men's 7–15 in half sizes
(`resolve_size.US_SIZES`); the template `shoe-last-template.obj` is scaled to
the size's last length. Every stage is saved to the `.blend`.

### Pipeline, in order

1. **Last**: largest piece, holes fan-filled, voxel-remeshed (1 mm, cached);
   turned upright, levelled to a heel drop of `DROP_RATIO` × length, scaled to
   the user's last length.
2. **The one repair** of the shoe: merge the glTF's UV-seam splits, fill the
   holes, remove fins, twists and bowties; large pieces (≥ `WHOLE_PIECE`, 5% of
   the faces) are **united**, small ones dropped. Turned back, with the reason
   in the report, when more than `MAX_FIN_SHARE` (2%) of its faces are fins —
   the lining glued to the outside — or when it stays more than one large
   shell: such a mesh cannot be made whole by one repair.
3. **Place**: scaled to the last's length plus two walls, heel to heel; the
   last stands on the design's footbed (`--seat footbed`), at least `SOLE_MM`
   above the bottom. The heel is the design's heel **cup** (admin
   2026-11-02): over the heel seat (`HEEL_CUP_MM`) the shoe's back must be a
   wall behind the last's (`heel_offset_mm`) — a chunky sole flared behind a
   raked counter, and the least last found no place within `FIT_SHIFT_MM` of
   the sole's back (50/50/50; at the cup 83/72/50). Left and right are both
   tried; the larger last wins.
4. **Envelope** (1 mm voxels): *solid* by ray parity up each column; air the
   shoe encloses in its horizontal slice (the pocket under the collar, the
   hollow under a tongue; gaps up to `GAP_MM` closed for this test) counts as
   inside. *Room* = inside, eroded by the wall plus two voxels (with one, a
   last pressed to the room on every side left 4.3–4.9 mm walls). *Opening* =
   air over a pocket with no shoe above it; *edge* = within `EDGE_BAND_MM` of
   it, and never narrower than the room's margin — a band between them
   belonged to neither and no last could reach the opening through it.
5. **Fit**: the last scaled on each axis about its heel's bottom centre — it
   stays on the footbed, and under a tongue its height gives — and shifted
   along and across, until every point is in room, opening or edge
   (`FIT_SLACK` may miss). **Length first** (admin 2026-10-30): as long as
   it can be with width and height at their least, then the width, then the
   height, each over a grid of shifts, the first two `FIT_BACKOFF` (1%)
   short. One scale on all axes stopped at the height — the ankle against
   the heel counter, the instep under the tongue — and left 70 mm before the
   toe. However far it was scaled, the fit is no reason to refuse (admin
   2026-11-05); `last_fit.scale` reports it.
6. **Roof and way in** (admin 2026-11-02: no fill under the vamp). A Meshy
   shoe is often solid in front of its collar, so the last alone left a block
   between its top and the tongue: the cutter's upward-facing vertices
   (`ROOF_NORMAL_Z`) rise in their own column to the top of the room — the
   upper is a shell a wall thick (`roof` in the report). Only the cutter
   rises; fit and verdict stay on the last. Way in: the part of the last
   over the opening, swept straight up; none when the last is wholly under it.
   **Hollow** (admin 2026-11-02: "其餘的填充也要移除"): the roof left the fill
   beside the last (narrower than the shoe at the instep) and a wedge under
   the tongue, pink with the tongue's texture. Every room voxel above the
   last's bottom that connects to the last joins the cutter,
   `HOLLOW_MARGIN_MM` further in than the room (the smoothed surface came
   1–1.5 mm nearer the skin: 3.7 mm walls), smoothed `HOLLOW_SMOOTH` times;
   the sole under the footbed stays. The slit under a tongue — covered
   outside air over the last that the collar's pocket reaches, under at
   least `TONGUE_MIN_MM` (6) of material (a tongue, not a lace; at 10 the
   8 mm tail of a tongue left a plate) — counts as the
   shoe's inside, so the fill goes up to it and the tongue lies over the
   cavity (kept a wall from it, a 17 mm block stayed under it and an 8 mm
   strip at its edges; allowed below the last's top, it thinned the medial
   wall to 3.8 mm). `hollow` in the report.
7. **Eyelets**: through-holes in the mesh — a gap the envelope closes, yet no
   material along the ray; a point the fit left without room is no hole (one
   was cut through a toe) — and moulded cups in a row get a 2 mm hole from
   the floor to the nearest point of the last (see below).
8. **One cut**: the shoe as generated minus last (with its roof and hollow), way in and eyelet channels
   (Manifold). Its texture stays on every face the cut does not touch.

**Moulded eyelets** (admin 2026-10-29: the laces must pass). A cup is a vertex
35 mm above the ground whose surface rises `EYELET_DIMPLE_MM` (0.6) all round,
seen from outside, with the last under it within 30 mm; the eyelets are each
side's best row of at least 3 cups `EYELET_STEP_MM` (12–30 mm) apart, turning
under 30°, uneven spacing costing 0.1 per mm. Each hole runs straight to the
nearest point of the last, 3 mm past the floor.

### The user's feedback (developer mode, admin 2026-11-05)

On the Spec page in developer mode the user writes feedback on a design --
under its 2D image, and under its 3D model once cut -- with three buttons,
shape, colour and material. Sending it asks for the next design at once
(admin: "不管是否在生成3D mesh 都應該將使用者的feedback 進行分析並進行下一次2D
image 的生成"): the server keeps it in the session (`design_feedback`, with
`stage` "2d" / "3d"), stops the Mesh run going, gives the selection one more
design (`_limit`), and the Lead dispatches Mesh to `revise_design` it:

1. the feedback on that design (newest first) and the design image go to
   Claude, which writes concrete edits per component (`changes`) and what
   stays (`keep`) -- the analysis; if it fails, the user's words themselves;
2. `synthesize_image.revise`: the design is image 1 of an edit, drawn again
   with those changes only, the same output constraints;
3. the same photo check and cut-out; the outsole candidates of the revised
   design are copied, so make_views can reuse its outsole.

A design made from the references (`generate_design`, e.g. after a cavity
failure) still takes all the feedback in its brief (`feedback_block`), and the
user's words on the features they chose (`feature_block`). Each design
records how many feedback entries existed when it was made (`feedback_used`).

### The six parts (developer mode, admin 2026-11-05)

Every design image that passes its photo check starts a background job
(`runtime/jobs.py` kind "parts", `agents/mesh/parts.py`): six gpt-image-2
edits of the design, each one component on its own as it is before assembly
-- upper (quarters), vamp and tongue, toe box, heel counter and collar,
eyelet stay, sole unit. PAID: six images per design. They go to
`data/generated/designs/parts/<design>/` (not the session: the job runs beside
Mesh) and are shown, folded, before the design image in developer mode.

### Expected result (the `.json` report)

- `ok: true` = one closed piece (`result_health`) **and** `body_breach` 0
  **and** `body_thin` 0 — judged only where the last took the shoe's
  material away. Walls are measured on the cut shoe along the last's normal,
  through every layer up to open air (the shoe's own hollows are crossed, as
  the fit counted them), material told by **parity** — every crossing
  counted — never by the faces' normals, which a self-crossing Meshy surface
  cannot keep facing out; a breach must be seen by four rays 0.3 mm round it,
  and so must a thin point (admin 2026-11-03: one ray failed a design on 6
  lone points 0.2–1.6 mm in its sole; `thin_rays_rechecked` counts those
  the four rays cleared).
- `deliverable` = every **delivery check** passes (admin 2026-11-02: the low-
  and high-top requirements are checked before the Mesh agent delivers;
  `deliver` refuses otherwise), all measured on the finished shoe voxelised
  again (`delivery_checks`): `one_closed_piece`; `no_breach`; `no_fill` —
  material above the last's bottom more than `FILL_MM` (12) from the shoe's
  outside, at most `FILL_MAX_CM3` (`fill_left_cm3`, `fill_left_where`).
  **Relaxed** (admin 2026-11-05: "薄壁點已經不是重點了，只要是閉合的就可以"):
  thin points (`body_thin`, at most 5 until then) and the way in
  (`foot_reached_share`, the last's room reached from the air through a
  passage `FOOT_PASSAGE_MM` wide, 95 % until then) are reported, not judged.
- Reported, not judged: `design_wall_under_5mm` (the last stands in the
  design's own hollow; its wall is the design's), `collar_edge_failing`,
  `eyelet_points`; `reason` when the mesh was turned back.
- `last_fit`: `scale`, `shift_mm`, `last_mm_given` / `last_mm_fitted`,
  `points_without_room`.
- Reference runs (US M 9, 2026-10-29), last fitted (length / width /
  height): retro vintage slim 76 / 77 / 75%, ok; retro chic (second mesh)
  70 / 73 / 70%, ok; sporty modern 77 / 81 / 77%; retro vintage turned back
  (7% fins). Length first, two-voxel margin (2026-10-30): retro chic
  94 / 83 / 51% (268 × 79 × 70 mm); 4 thin points left (3 at the ball's
  medial sole, 3.6 mm; 1 at the toe, 1.6 mm) — not the slack (limiting it to
  the outer voxel changed nothing), not a groove (following outside air into
  closed gaps changed nothing); unexplained.
- Files: `<stem>.cavity_US<size>_<collar>.{glb,stl,json,blend}` and
  `.align.glb` (the shoe see-through, the fitted last orange).

### Checking — measured, then looked at

- **360°** (`render_views.py`) of the result and of the design.
- When the fit looks wrong, **cut sections** of shoe and fitted last, and plot
  the envelope's room and opening against the last's points without room: on
  2026-10-29 that showed a Meshy shoe hollow only from heel to mid-foot, a
  raked heel, and a pocket 60 mm wide.
- Eyelets: a section through each hole; the background must show through.
- Show the admin the result in Blender (`open_scene.py <blend> side|top|…`).

### Rules learnt (admin decisions)

- The generated mesh is the size: repair it once, then never bend, rebuild or
  patch it. The last is fitted to the shoe.
- Design features are never cut: the opening is the design's own; under a
  tongue the last gives in height.
- Keep the original mesh's outside features and texture.

### Tried and dropped

- **Bending the shoe to the last** (FFD lattice, heel pull-back, thickened
  sheets, a 5 mm wall united inside, voxel rebuild, snapping back to the
  skin, smoothing the collar; until 2026-10-29): replaced by fitting the last.
- Fitting by rays per point with the collar's rim height: points above a dip
  in the collar and behind a raked heel belonged to neither the opening nor
  the shoe, and the last shrank to 50% to escape them.
- Keeping the largest piece of a split mesh: it threw half the shoe away.
- **Stretching the shoe** evenly per axis until the whole last fit (admin
  refused it, 2026-10-29: the shoe is not to be resized — a 75% last is
  fine). It made a 247 mm tall slip-on and a 419 mm long shoe.

### Known limits

- Meshy shoes so far hold about 70–80% of a US M 9 last on every axis when
  scaled alike; length first, the length reaches about 95% and the height
  drops to about half. The design (`FOOT_ROOM`) is where room is made.
- A last fitted against the room on every side shows where the voxel
  envelope and the wall rays disagree: a few points per shoe (retro chic: 4).
- Two holes at the heel collar of retro chic (x ≈ 45 mm, z ≈ 56 mm) are
  taken for eyelets and punched; not yet checked against the design.
- A moulded eyelet must be a cup at least 0.6 mm deep in a row of at least 3,
  over the fitted last within 30 mm; with a smaller last fewer are found.
- `open_scene.py`'s `back34` view looks from below; use `side` or `top`.

## Rules

- Millimetres come **only** from the user's foot (`resolve_size.py`) — never
  from a photo, Meshy or a default.
- Every value records where it came from: exemplar, repair or default.
- Image generation and Meshy cost money: only on an explicit request. Each
  generation has its own stem; files that are cleared go to the `_removed_*`
  folder, never deleted.
