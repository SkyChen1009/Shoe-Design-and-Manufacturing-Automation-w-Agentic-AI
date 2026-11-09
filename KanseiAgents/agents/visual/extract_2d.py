"""
Extract design parameters DIRECTLY FROM THE IMAGE, not from a reconstruction.

WHY 2D FIRST
The assets are already pruned to a standard framing: one shoe, clean
background, square 1024, silhouette known exactly. That is a measurable image.
Going image -> mesh -> measure inserts a lossy, 30-credit step between the
evidence and the number, and every error the reconstruction makes becomes a
measurement error. Shape, texture and colour are *image* properties in the
first place; asking a mesh for them is backwards.

THE CENTRAL DESIGN DECISION: ASK FOR LANDMARKS, COMPUTE THE PARAMETERS.

A model asked "what is the heel stack height ratio?" returns a plausible number
it cannot actually see -- the answer is generated, not measured. A model asked
"at what fraction of the shoe's height is the top edge of the midsole at the
heel?" is doing a perceptual task it can do. We then do the arithmetic.

Three things follow from that:
  * every ratio is EXACT given the landmarks, and recomputable
  * a wrong parameter traces to a wrong landmark, which is visible in the
    debug overlay -- a hallucinated ratio traces to nothing
  * the silhouette (free, from prune._subject_mask) anchors the coordinate
    system, so the model only ever reports positions WITHIN the shoe's own
    bounding box, never absolute pixels

WHAT ONE LATERAL VIEW CANNOT GIVE
Width lives on the other axis. `toe_box_width`, `tongue_width`,
`rocker_curvature_width`, `wrap_angle` and `shoe_width` need a top or front
view and are returned as null rather than guessed: a three-quarter view shows
the width foreshortened, by an angle nobody measured. Three-quarter views are
the preferred exemplars (admin, 2026-10-28; most catalogue photos are `near`),
so the landmark prompt names the view and reads heights on the near-side
profile (VIEW_LINES, THREE_QUARTER_RULE).
"""
import os
import re
import sys
import json
import base64
import hashlib

import numpy as np
from PIL import Image, ImageDraw

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# Every location comes from runtime/paths.py; importing it also puts every
# agent folder on sys.path.
_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
ROOT_DIR = P.ROOT

from prune import _subject_mask                       # noqa: E402

CACHE = P.CACHE_2D
OVERLAY = P.OVERLAYS
os.makedirs(CACHE, exist_ok=True)
os.makedirs(OVERLAY, exist_ok=True)

# TWO MODELS, CHOSEN BY MEASUREMENT.
# Landmark localisation and descriptive cataloguing are different tasks and the
# cheap model is only adequate at one of them. Tested on the same asset, three
# readings each, scored by the physical-ordering rules:
#     gpt-4o-mini   1 of 3 valid   (places the heel counter BELOW the midsole)
#     gpt-4o        3 of 3 valid   (and tight: sole_top 0.65/0.65/0.65)
# So landmarks pay for the stronger model; descriptors do not.
LANDMARK_MODEL = "gpt-4o"
DESCRIPTOR_MODEL = "gpt-4o-mini"
MODEL = DESCRIPTOR_MODEL          # back-compat for _call's default
# 5 (2026-10-22): eyelet counting instruction rewritten. Under v4 all 23 cached
# extractions read 2 or 3 pairs -- two distinct values across 23 different
# shoes -- so every design brief asked for a short-laced shoe. Bumping the
# version makes the old readings miss the cache and be re-extracted.
# 6 (2026-10-28): three-quarter views come FIRST (admin decision) -- the landmark
# prompt now names the view and, for a 3/4 shot, has every height read on the
# near-side profile edge. Under v5 the prompt assumed a pure side view and
# heights read high on 3/4 shots (the top of the upper sits above the profile).
EXTRACT_VERSION = 6

# The view the vetting call graded (image_vetting.VIEW_ACCEPT). A 3/4 view
# shows the toe and the top of the upper as well as the side profile; the
# landmarks are positions on the side profile, so the model is told which
# outline to read.
VIEW_LINES = {
    "lateral": "photographed squarely from the side.",
    "near": ("photographed from a shallow three-quarter angle: mostly the side "
             "profile, with a little of the top of the upper visible."),
    "full": ("photographed from a three-quarter angle: the side profile, the toe "
             "and the top of the upper are all visible."),
}
THREE_QUARTER_RULE = """
THREE-QUARTER VIEW. Read every landmark on the NEAR-SIDE PROFILE -- the outline
of the side facing the camera, where the upper meets the sole on that side.
The top surface of the upper and the far side sit higher in the picture than
the profile does; a height read on them comes out too tall. The ground line is
the bottom of the near-side sole.
"""

COMPONENTS = ("sole", "toe_box", "eyelet", "counter", "upper", "vamp")

# APPEARANCE IS REQUIRED, NUMBERS ARE NOT (admin, 2026-11-04: "直到可以把每個部件
# 的形狀、顏色、材質都提取出來為止，其餘數值的參數非必要提取"). A photo whose
# proportions cannot be measured (a pair, readings out of order) still gives
# its six components' shape, material and colour -- the black pair of
# 2026-11-04 had all 18 and was dropped for its numbers only, and the design
# took the colours of another user's light-blue shoe. So a landmark failure no
# longer ends the extraction, and what is missing is counted, not judged.
APPEARANCE = tuple(f"{c}.{f}" for c in COMPONENTS for f in ("shape", "texture", "color"))
_UNSEEN = ("not visible", "unknown", "n/a", "unclear", "hidden", "cannot", "not shown",
           "none visible", "obscured")


def appearance_gaps(params):
    """The appearance fields (6 components x shape, texture = material, colour)
    an extraction lacks: empty, or a value saying it could not be seen. "none"
    (no eyelets on a slip-on) is a description, not a gap."""
    out = []
    for k in APPEARANCE:
        v = str((params or {}).get(k) or "").strip().lower()
        if not v or v in ("-", "?") or any(w in v for w in _UNSEEN):
            out.append(k)
    return out

# Parameters that need a second viewpoint. Returned null, never estimated.
NEEDS_OTHER_VIEW = {
    "global.shoe_width", "sole.rocker_curvature_width", "toe_box.toe_box_width",
    "counter.wrap_angle", "vamp.tongue_width",
}


# ?? stage 1: silhouette (free) ?????????????????????????????????????????
def silhouette(image_bytes):
    """Shoe mask and bounding box, from the same routine prune uses.

    Costs nothing and is exact, so the model is never asked for anything the
    pixels already answer.
    """
    im = Image.open(os.fspath(image_bytes) if isinstance(image_bytes, str)
                    else __import__("io").BytesIO(image_bytes)).convert("RGB")
    a = np.asarray(im)
    m = _subject_mask(a)
    if not m.any():
        raise ValueError("no subject found")
    ys, xs = np.where(m)
    box = dict(x0=int(xs.min()), x1=int(xs.max()),
               y0=int(ys.min()), y1=int(ys.max()))
    box["w"] = box["x1"] - box["x0"] + 1
    box["h"] = box["y1"] - box["y0"] + 1
    return im, m, box


# ?? stage 2: landmarks (VLM) ???????????????????????????????????????????
COMPONENT_BOX_PROMPT = """You are anchoring the six design components of a shoe
photographed from the side, exactly as in the project's reference diagram.

The shoe's TOE is at u=1.0 and its HEEL at u=0.0 ??the u axis runs along the
shoe's length from heel to toe regardless of which way it faces in the picture.
The v axis runs from the TOP of the shoe (v=0) to the GROUND (v=1).

THE SIX COMPONENTS ARE OVERLAPPING BOXES, NOT SLICES. In particular:
  * SOLE spans the whole length underneath everything else.
  * VAMP is a large central box that reaches DOWN to the sole.
  * EYELET is a small box sitting INSIDE the upper part of the vamp.
  * HEEL COUNTER, VAMP, UPPER, TOE BOX partition the length heel-to-toe in
    that order, and each may overlap its neighbour slightly.

Give each box as [u0, v0, u1, v1] with u0<u1 and v0<v1, all in 0.0-1.0.

  sole          from the top edge of the midsole down to the ground, full length
  heel_counter  the stiff heel cup at the back, above the sole
  vamp          the instep region: from the collar down to the sole, between the
                heel counter and the forward upper panel
  eyelet        just the lacing hardware and the panel carrying it
  upper         the main forward body panel, between vamp and toe box
  toe_box       the front cap over the toes

THE SHOE GETS LOWER TOWARD THE TOE. Its top edge descends from the collar at the
back to the toe cap at the front, so the TOP of each box (v0) must INCREASE
heel-to-toe:

    heel_counter.v0  <=  vamp.v0  <  upper.v0  <  toe_box.v0

THE TOE BOX IS A CAP, NOT A PANEL. It covers only the toes: its top sits well
below the collar and it is the SHORTEST of the four. A toe box whose top is near
the top of the picture is wrong -- that is the whole shoe, not the toe box.

Every box except `sole` has its BOTTOM (v1) at the midsole top edge. None of
them reach the ground; the sole is underneath them.

Also give two sole heights, because the midsole is not parallel to the ground:
  sole_top_v_heel   v of the midsole top edge at the HEEL
  sole_top_v_ball   v of the midsole top edge at the BALL (~u 0.65)
  outsole_top_v     v of the outsole/midsole boundary at mid-foot, or null

Report POSITIONS ONLY. Do not compute ratios ??another program does that.
v GROWS DOWNWARD: the collar has a SMALLER v than the sole.

Respond with ONLY JSON, no markdown:
{{"sole":[],"heel_counter":[],"vamp":[],"eyelet":[],"upper":[],"toe_box":[],
  "sole_top_v_heel":,"sole_top_v_ball":,"outsole_top_v":}}"""


LANDMARK_PROMPT = """You are measuring a single shoe {view_line}
{view_rule}The shoe is facing {facing} ??its toe is at x={toe_x}, its heel at x={heel_x}.

The shoe fills the image. Report POSITIONS ONLY ??do not compute any ratios,
proportions or measurements. Another program does the arithmetic.

Use a coordinate system on the SHOE'S OWN BOUNDING BOX:
  x = 0.0 at the leftmost point of the shoe, 1.0 at the rightmost
  y = 0.0 at the TOP of the shoe, 1.0 at the BOTTOM (the ground)

y GROWS DOWNWARD. A point higher up the shoe has a SMALLER y.
The physical order from top to bottom is therefore ALWAYS:

    collar_top_y  <  heel_top_y  <  heel_sole_top_y  <  ground_y (=1.0)

The ankle collar is at the TOP of the shoe. The midsole is at the BOTTOM.
If you are about to report a collar y larger than a midsole y, you have the
axis inverted ??re-read the image.

Report each landmark as a number in 0.0??.0. Use null if a landmark is genuinely
not visible. Do not guess a hidden landmark.

  heel_sole_top_y  y where the midsole top edge meets the upper, AT THE HEEL
  ball_sole_top_y  y where the midsole top edge meets the upper, AT THE BALL
                   (the widest part of the forefoot, roughly 2/3 toward the toe)
  outsole_top_y    y of the boundary between the dark outsole/tread and the
                   midsole above it, measured at mid-foot. null if one piece.
  toe_tip_y        y of the very front of the shoe where it meets the ground
  toe_lift_x       x where the outsole first leaves the ground at the front
                   (toe spring). null if the sole is flat to the tip.
  collar_top_y     y of the topmost edge of the ankle collar opening
  collar_front_x   x of the front edge of the collar opening (where the tongue
                   emerges)
  heel_top_y       y of the top of the heel counter at the very back
  first_eyelet_x   x of the eyelet closest to the toe.  null if none visible
  last_eyelet_x    x of the eyelet closest to the ankle. null if none visible
  eyelet_row_y     y of the lowest row of eyelets
  vamp_point_x     x of the vamp point ??where the lacing area meets the
                   forefoot panel

Respond with ONLY JSON, no markdown:
{{"heel_sole_top_y":,"ball_sole_top_y":,"outsole_top_y":,"toe_tip_y":,
 "toe_lift_x":,"collar_top_y":,"collar_front_x":,"heel_top_y":,
 "first_eyelet_x":,"last_eyelet_x":,"eyelet_row_y":,"vamp_point_x":}}"""

# Physical ordering that any real shoe obeys, in image coordinates where y grows
# downward. Violations are not "a bit off" -- they mean the model inverted the
# axis, and every ratio derived from them is nonsense. Checked, not hoped for.
def _box(v):
    """Validate a [u0,v0,u1,v1] box. None if malformed."""
    try:
        b = [float(x) for x in v]
    except (TypeError, ValueError):
        return None
    if len(b) != 4:
        return None
    u0, v0, u1, v1 = b
    if not (0 <= u0 < u1 <= 1 and 0 <= v0 < v1 <= 1):
        return None
    return b


def box_violations(bx):
    """Which anchoring rules a box set breaks.

    The failure this exists to catch is concrete: an unconstrained reading gave
    a toe box spanning 60% of the shoe's height, which became a 99 mm "toe box"
    on a 280 mm last and then asserted "a tall, roomy toe box" in the generation
    brief. A wrong number that reaches the brief becomes a wrong shoe.
    """
    bad = []
    v0 = {k: bx[k][1] for k in ("heel_counter", "vamp", "upper", "toe_box")
          if bx.get(k)}
    # the top edge must descend heel -> toe
    for a, b in (("heel_counter", "vamp"), ("vamp", "upper"), ("upper", "toe_box")):
        if a in v0 and b in v0 and v0[a] > v0[b] + 1e-6:
            bad.append(f"{a}.v0({v0[a]:.2f}) > {b}.v0({v0[b]:.2f}) — top edge "
                       f"must descend toward the toe")
    # the toe box is the shortest of the four
    heights = {k: bx[k][3] - bx[k][1] for k in
               ("heel_counter", "vamp", "upper", "toe_box") if bx.get(k)}
    if "toe_box" in heights and len(heights) > 1:
        if heights["toe_box"] > min(v for k, v in heights.items()
                                    if k != "toe_box") + 1e-6:
            bad.append(f"toe_box height {heights['toe_box']:.2f} is not the "
                       f"shortest — it is a cap, not a panel")
    # eyelet sits inside the vamp
    if bx.get("eyelet") and bx.get("vamp"):
        e, v = bx["eyelet"], bx["vamp"]
        if not (e[0] >= v[0] - 0.08 and e[2] <= v[2] + 0.08):
            bad.append("eyelet box is not inside the vamp box")
    # length order heel -> toe
    u0 = {k: bx[k][0] for k in ("heel_counter", "vamp", "upper", "toe_box")
          if bx.get(k)}
    for a, b in (("heel_counter", "vamp"), ("vamp", "upper"), ("upper", "toe_box")):
        if a in u0 and b in u0 and u0[a] > u0[b] + 1e-6:
            bad.append(f"{a} starts after {b} along the length")
    return bad


def derive_from_boxes(boxes, aspect):
    """Component boxes -> parameters, EACH FROM ITS OWN BOX.

    This is what fixes the collapse. In the landmark-only version
    `ankle_collar_height`, `coverage_height` and `tongue_height` all evaluated
    to the same number because all three were computed from a single
    `collar_top_y`. Three names for one observation is not three features: in a
    regression it triple-counts one measurement.

    With the reference diagram's anchoring each component owns a box, so a
    counter height comes from the counter box, an upper coverage from the upper
    box, and a tongue height from the vamp box. Different edges, different
    numbers, genuinely independent.

    All heights are expressed as a fraction of shoe LENGTH (v is scaled by the
    bbox aspect) so they match feature_schema.csv and scale onto any last.
    """
    out, why = {}, {}
    g = boxes.get("_ground_v", 1.0)

    def h(v):                       # vertical distance -> fraction of length
        return None if v is None else round(v * aspect, 4)

    sole = boxes.get("sole")
    heel_v = boxes.get("sole_top_v_heel")
    ball_v = boxes.get("sole_top_v_ball")
    outsole_v = boxes.get("outsole_top_v")

    if heel_v is not None:
        out["sole.heel_stack_height"] = h(g - heel_v)
        why["sole.heel_stack_height"] = "ground - sole_top_v_heel"
    if ball_v is not None:
        out["sole.forefoot_stack_height"] = h(g - ball_v)
        why["sole.forefoot_stack_height"] = "ground - sole_top_v_ball"
    if heel_v is not None and ball_v is not None:
        out["sole.heel_to_toe_drop"] = round(
            out["sole.heel_stack_height"] - out["sole.forefoot_stack_height"], 4)
        why["sole.heel_to_toe_drop"] = "heel_stack - forefoot_stack"
    if outsole_v is not None:
        out["sole.outsole_thickness"] = h(g - outsole_v)
        why["sole.outsole_thickness"] = "ground - outsole_top_v"

    hc = boxes.get("heel_counter")
    if hc:
        out["counter.counter_height"] = h(hc[3] - hc[1])
        why["counter.counter_height"] = "heel_counter box height"
        out["counter.curvature_radius"] = round(hc[2] - hc[0], 4)
        why["counter.curvature_radius"] = "heel_counter box length"

    vamp = boxes.get("vamp")
    if vamp:
        out["vamp.tongue_height"] = h(vamp[3] - vamp[1])
        why["vamp.tongue_height"] = "vamp box height"
        out["vamp.instep_curvature"] = round(vamp[2] - vamp[0], 4)
        why["vamp.instep_curvature"] = "vamp box length"
        if hc:
            # v grows DOWNWARD, so the collar sitting ABOVE the instep means a
            # SMALLER v. The rise is vamp_top - counter_top; written the other
            # way round it produced a negative height.
            rise = h(vamp[1] - hc[1])
            out["counter.ankle_collar_height"] = rise if rise and rise > 0 else None
            why["counter.ankle_collar_height"] = \
                "vamp top - heel_counter top (collar rise above the instep)"

    up = boxes.get("upper")
    if up:
        out["upper.coverage_height"] = h(up[3] - up[1])
        why["upper.coverage_height"] = "upper box height"

    tb = boxes.get("toe_box")
    if tb:
        out["toe_box.toe_box_height"] = h(tb[3] - tb[1])
        why["toe_box.toe_box_height"] = "toe_box box height"
        run = tb[2] - tb[0]
        rise = (tb[3] - tb[1]) * aspect
        if run > 1e-6:
            import math
            out["toe_box.taper_angle"] = round(
                math.degrees(math.atan2(rise, run)), 2)
            why["toe_box.taper_angle"] = "atan2(toe_box height, toe_box length)"

    ey = boxes.get("eyelet")
    if ey:
        out["eyelet.spacing"] = round(ey[2] - ey[0], 4)
        why["eyelet.spacing"] = "eyelet box length"
        out["eyelet.vertical_spacing"] = h(ey[3] - ey[1])
        why["eyelet.vertical_spacing"] = "eyelet box height"

    return {k: v for k, v in out.items() if v is not None}, why


ORDER_RULES = [
    ("collar_top_y", "heel_top_y"),
    ("heel_top_y", "heel_sole_top_y"),
    ("heel_sole_top_y", "ground_y"),
    ("ball_sole_top_y", "ground_y"),
    ("outsole_top_y", "ground_y"),
    ("eyelet_row_y", "heel_sole_top_y"),
]


def order_violations(g):
    """Which physical-ordering rules this landmark set breaks."""
    bad = []
    for hi, lo in ORDER_RULES:
        a, b = g.get(hi), g.get(lo)
        if a is not None and b is not None and a >= b:
            bad.append(f"{hi}({a:.3f}) >= {lo}({b:.3f})")
    return bad


DESCRIPTOR_PROMPT = """You are cataloguing one shoe for a footwear design database.

For EACH of these six components, describe what you can see:
  sole      the midsole and outsole together
  toe_box   the front of the upper over the toes
  eyelet    the lacing hardware and the panel carrying it
  counter   the heel cup and ankle collar
  upper     the main body panel of the shoe
  vamp      the instep area and tongue

For each give:
  "shape"    max 6 words on its form  (e.g. "rounded, low-profile, tapered")
  "texture"  max 6 words on material and surface (e.g. "open knit mesh, matte")
  "color"    the dominant colour in plain words (e.g. "off-white", "gum brown")

Then count what is countable:
  eyelet_pair_count     number of eyelet PAIRS. Count EVERY lace hole, eyelet,
                        loop or webbing anchor along the ONE visible side,
                        from the one nearest the toe to the one nearest the
                        collar -- including the topmost (often a different
                        style) and any partly hidden under the laces. That
                        per-side count IS the pair count. null if not visible.
  lacing_pattern        "criss_cross" | "straight_bar" | "other" | null
  upper_panel_count     distinct stitched or bonded panels on the upper
  vamp_seam_count       visible seams crossing the vamp
  perforation_density   "none" | "sparse" | "moderate" | "dense"

Judge only what is visible. Do not infer from brand or model knowledge.

Respond with ONLY JSON, no markdown:
{"components":{"sole":{"shape":"","texture":"","color":""},
 "toe_box":{...},"eyelet":{...},"counter":{...},"upper":{...},"vamp":{...}},
 "eyelet_pair_count":,"lacing_pattern":,"upper_panel_count":,
 "vamp_seam_count":,"perforation_density":""}"""


def descriptors(client, data, tries=3):
    """The six components' shape / texture / colour and the counts, straight
    from the image -- they are not measurements. The call is repeated while
    an appearance field is still missing (a bad JSON reply, an empty field);
    what stays missing is reported by `appearance_gaps`."""
    best = {}
    for _ in range(tries):
        try:
            desc = _call(client, DESCRIPTOR_PROMPT, data, "image/png", 900)
        except Exception:
            continue
        params = {}
        comps = desc.get("components") or {}
        for c in COMPONENTS:
            e = comps.get(c) or {}
            for field in ("shape", "texture", "color"):
                v = str(e.get(field, "")).strip()
                if v:
                    params[f"{c}.{field}"] = v
        for src, dst in (("eyelet_pair_count", "eyelet.pair_count"),
                         ("lacing_pattern", "eyelet.lacing_pattern"),
                         ("upper_panel_count", "upper.panel_count"),
                         ("vamp_seam_count", "vamp.seam_count"),
                         ("perforation_density", "upper.perforation_density")):
            v = desc.get(src)
            if v not in (None, ""):
                params[dst] = v
        if not best or len(appearance_gaps(params)) < len(appearance_gaps(best)):
            best = params
        if not appearance_gaps(best):
            break
    return best


def _call(client, prompt, image_bytes, mime, max_tokens, model=None):
    b64 = base64.b64encode(image_bytes).decode()
    r = client.chat.completions.create(
        model=model or MODEL, max_tokens=max_tokens, temperature=0.1,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]}])
    t = r.choices[0].message.content.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    return json.loads(t)


def _num(v):
    try:
        f = float(v)
        return f if 0.0 <= f <= 1.0 else None
    except (TypeError, ValueError):
        return None


def from_silhouette(mask, box):
    """Landmarks the PIXELS already answer. Never ask a model for these.

    `ground_y`, `toe_x` and `heel_x` are the bounding box edges by definition ??    asking for them spent a perceptual call on arithmetic and imported error
    into the coordinate system everything else is measured against.

    Facing is decided by where the shoe's mass sits: a shoe is bulkier at the
    heel than at the toe, so the heavier half is the heel end.
    """
    y0, y1, x0, x1 = box["y0"], box["y1"], box["x0"], box["x1"]
    sub = mask[y0:y1 + 1, x0:x1 + 1]
    h, w = sub.shape
    left_mass = sub[:, :w // 2].sum()
    right_mass = sub[:, w // 2:].sum()
    facing = "left" if left_mass < right_mass else "right"
    # toe is the light end, heel the heavy end
    toe_x, heel_x = (0.0, 1.0) if facing == "left" else (1.0, 0.0)

    # ground: lowest row that still has subject, as a fraction of bbox height
    rows = np.where(sub.any(axis=1))[0]
    ground_y = float(rows.max()) / max(h - 1, 1)
    return {"ground_y": ground_y, "toe_x": toe_x, "heel_x": heel_x,
            "facing": facing}


def _median_landmarks(runs):
    """Median per landmark across instances. One stray reading must not move a
    parameter, and the spread tells us how reliable the reading was."""
    keys = set()
    for r in runs:
        keys |= set(r)
    out, spread = {}, {}
    for k in keys:
        vals = [_num(r.get(k)) for r in runs]
        vals = [v for v in vals if v is not None]
        if not vals:
            out[k] = None
            continue
        vals.sort()
        out[k] = vals[len(vals) // 2]
        spread[k] = round(max(vals) - min(vals), 3)
    return out, spread


# ?? stage 3: arithmetic (exact) ????????????????????????????????????????
def derive(lm, box):
    """Landmarks -> the geometric parameters. Pure arithmetic, no model.

    Every value here is recomputable from the landmarks, which is the point:
    a wrong number traces to a wrong landmark, and the landmark is visible in
    the overlay.

    Ratios are normalised by shoe LENGTH, matching feature_schema.csv, so they
    scale onto any last.
    """
    g = {k: _num(lm.get(k)) for k in
         ("toe_x", "heel_x", "ground_y", "heel_sole_top_y", "ball_sole_top_y",
          "outsole_top_y", "toe_tip_y", "toe_lift_x", "collar_top_y",
          "collar_front_x", "heel_top_y", "first_eyelet_x", "last_eyelet_x",
          "eyelet_row_y", "vamp_point_x")}
    aspect = box["h"] / box["w"]          # height per unit length, in bbox units
    out, why = {}, {}

    def px_y(y):
        """normalised y -> a fraction of shoe LENGTH (not of height)."""
        return None if y is None else y * aspect

    ground = g["ground_y"] if g["ground_y"] is not None else 1.0

    # --- sole -----------------------------------------------------------
    if g["heel_sole_top_y"] is not None:
        out["sole.heel_stack_height"] = round(px_y(ground - g["heel_sole_top_y"]), 4)
        why["sole.heel_stack_height"] = "ground_y - heel_sole_top_y, x aspect"
    if g["ball_sole_top_y"] is not None:
        out["sole.forefoot_stack_height"] = round(px_y(ground - g["ball_sole_top_y"]), 4)
        why["sole.forefoot_stack_height"] = "ground_y - ball_sole_top_y, x aspect"
    if ("sole.heel_stack_height" in out and "sole.forefoot_stack_height" in out):
        out["sole.heel_to_toe_drop"] = round(
            out["sole.heel_stack_height"] - out["sole.forefoot_stack_height"], 4)
        why["sole.heel_to_toe_drop"] = "heel_stack - forefoot_stack (derived)"
    if g["outsole_top_y"] is not None:
        out["sole.outsole_thickness"] = round(px_y(ground - g["outsole_top_y"]), 4)
        why["sole.outsole_thickness"] = "ground_y - outsole_top_y, x aspect"

    # --- toe box --------------------------------------------------------
    if g["ball_sole_top_y"] is not None and g["toe_x"] is not None:
        # toe box height = upper height above the sole at the forefoot
        if g["collar_top_y"] is not None:
            pass  # collar is not the toe box; left explicit for the reader
        out["toe_box.toe_box_height"] = round(
            px_y(g["ball_sole_top_y"] - min(g["ball_sole_top_y"],
                                            g.get("vamp_top_y") or g["ball_sole_top_y"])), 4) or None
    if g["toe_lift_x"] is not None and g["toe_x"] is not None:
        run = abs(g["toe_lift_x"] - g["toe_x"])
        rise = px_y(ground - (g["toe_tip_y"] if g["toe_tip_y"] is not None else ground))
        if run > 1e-6 and rise:
            import math
            out["toe_box.toe_spring_angle"] = round(
                math.degrees(math.atan2(rise, run)), 2)
            why["toe_box.toe_spring_angle"] = "atan2(toe rise, toe_lift run)"

    # --- counter --------------------------------------------------------
    if g["heel_top_y"] is not None:
        out["counter.counter_height"] = round(px_y(ground - g["heel_top_y"]), 4)
        why["counter.counter_height"] = "ground_y - heel_top_y, x aspect"
    if g["collar_top_y"] is not None:
        out["counter.ankle_collar_height"] = round(px_y(ground - g["collar_top_y"]), 4)
        why["counter.ankle_collar_height"] = "ground_y - collar_top_y, x aspect"

    # --- eyelets --------------------------------------------------------
    if g["first_eyelet_x"] is not None and g["last_eyelet_x"] is not None:
        span = abs(g["last_eyelet_x"] - g["first_eyelet_x"])
        out["eyelet.spacing"] = round(span, 4)          # span as a fraction of length
        why["eyelet.spacing"] = "|last_eyelet_x - first_eyelet_x|"
    if g["eyelet_row_y"] is not None and g["collar_top_y"] is not None:
        out["eyelet.vertical_spacing"] = round(
            px_y(abs(g["eyelet_row_y"] - g["collar_top_y"])), 4)
        why["eyelet.vertical_spacing"] = "|eyelet_row_y - collar_top_y|, x aspect"

    # --- vamp / upper ---------------------------------------------------
    if g["vamp_point_x"] is not None and g["toe_x"] is not None:
        out["vamp.vamp_to_toe_angle"] = None            # needs a second landmark
        out["upper.coverage_height"] = (
            round(px_y(ground - g["collar_top_y"]), 4)
            if g["collar_top_y"] is not None else None)
        why["upper.coverage_height"] = "ground_y - collar_top_y, x aspect"
    if g["collar_front_x"] is not None and g["collar_top_y"] is not None:
        out["vamp.tongue_height"] = round(px_y(ground - g["collar_top_y"]), 4)
        why["vamp.tongue_height"] = "ground_y - collar_top_y, x aspect"
    if (g["heel_sole_top_y"] is not None and g["ball_sole_top_y"] is not None):
        out["vamp.instep_curvature"] = round(
            px_y(abs(g["heel_sole_top_y"] - g["ball_sole_top_y"])), 4)
        why["vamp.instep_curvature"] = "|heel_sole_top_y - ball_sole_top_y|, x aspect"

    out = {k: v for k, v in out.items() if v is not None}
    return out, why, g


# ?? stage 5: component bands + overlay ?????????????????????????????????
def component_masks(mask, box, g):
    """Crude per-component masks from the landmark bands.

    Bands, not true segmentation -- honest about what it is. They give
    `image_segment` something real to point at and make the landmarks
    inspectable, which is what they are for.
    """
    h, w = mask.shape
    y0, y1, x0, x1 = box["y0"], box["y1"], box["x0"], box["x1"]

    def ay(v):      # normalised y -> absolute row
        return None if v is None else int(y0 + v * (y1 - y0))

    def ax(v):
        return None if v is None else int(x0 + v * (x1 - x0))

    ground = ay(g.get("ground_y") if g.get("ground_y") is not None else 1.0)
    heel_top = ay(g.get("heel_sole_top_y"))
    collar = ay(g.get("collar_top_y"))
    outsole = ay(g.get("outsole_top_y"))
    toe = ax(g.get("toe_x"))
    heel = ax(g.get("heel_x"))
    facing_left = (toe is not None and heel is not None and toe < heel)

    out = {}
    band = np.zeros_like(mask)
    if heel_top:
        band[heel_top:ground + 1, :] = True
        out["sole"] = mask & band
    if outsole:
        b2 = np.zeros_like(mask)
        b2[outsole:ground + 1, :] = True
        out["sole_outsole"] = mask & b2
    if collar and heel_top:
        b3 = np.zeros_like(mask)
        b3[collar:heel_top, :] = True
        out["upper"] = mask & b3
        # front third = toe box, back third = counter
        third = (x1 - x0) // 3
        b4 = np.zeros_like(mask)
        if facing_left:
            b4[collar:heel_top, x0:x0 + third] = True
        else:
            b4[collar:heel_top, x1 - third:x1] = True
        out["toe_box"] = mask & b4
        b5 = np.zeros_like(mask)
        if facing_left:
            b5[collar:heel_top, x1 - third:x1] = True
        else:
            b5[collar:heel_top, x0:x0 + third] = True
        out["counter"] = mask & b5
    return out


def overlay(im, box, g, path):
    """Draw the landmarks the model reported, so they can be checked by eye.

    A parameter you cannot see the basis of is a parameter you cannot trust.
    """
    d = ImageDraw.Draw(im := im.copy())
    x0, y0, x1, y1 = box["x0"], box["y0"], box["x1"], box["y1"]
    d.rectangle([x0, y0, x1, y1], outline=(0, 140, 220), width=2)

    def ay(v):
        return None if v is None else y0 + v * (y1 - y0)

    def ax(v):
        return None if v is None else x0 + v * (x1 - x0)

    hl = [("ground_y", (60, 60, 60)), ("heel_sole_top_y", (200, 40, 40)),
          ("ball_sole_top_y", (230, 120, 20)), ("outsole_top_y", (120, 80, 40)),
          ("collar_top_y", (30, 150, 90)), ("heel_top_y", (150, 40, 160)),
          ("eyelet_row_y", (20, 90, 200))]
    for k, col in hl:
        y = ay(_num(g.get(k)))
        if y is not None:
            d.line([x0 - 6, y, x1 + 6, y], fill=col, width=2)
            d.text((x1 + 9, y - 6), k.replace("_y", ""), fill=col)
    for k, col in [("toe_x", (200, 40, 40)), ("heel_x", (150, 40, 160)),
                   ("toe_lift_x", (230, 120, 20)), ("collar_front_x", (30, 150, 90)),
                   ("vamp_point_x", (20, 90, 200))]:
        x = ax(_num(g.get(k)))
        if x is not None:
            d.line([x, y0 - 6, x, y1 + 6], fill=col, width=2)
    im.save(path)
    return path


# ?? orchestration ??????????????????????????????????????????????????????
def extract(asset_path, client, use_cache=True, view="near"):
    """`view` is the vetting grade (full | near | lateral); most catalogue
    photos are `near`, the default."""
    view = view if view in VIEW_LINES else "near"
    key = hashlib.sha1(
        (os.path.basename(asset_path) + f"::{view}::v{EXTRACT_VERSION}").encode()).hexdigest()
    cpath = os.path.join(CACHE, key + ".json")
    if use_cache and os.path.exists(cpath):
        with open(cpath, encoding="utf-8") as f:
            return json.load(f)

    with open(asset_path, "rb") as f:
        data = f.read()
    im, mask, box = silhouette(data)
    sil = from_silhouette(mask, box)

    prompt = LANDMARK_PROMPT.format(view_line=VIEW_LINES[view],
                                    view_rule=THREE_QUARTER_RULE if view != "lateral" else "",
                                    facing=sil["facing"],
                                    toe_x=sil["toe_x"], heel_x=sil["heel_x"])
    runs, rejected = [], []
    for _ in range(3):
        try:
            r = _call(client, prompt, data, "image/png", 700,
                      model=LANDMARK_MODEL)
        except Exception:
            continue
        cand = {k: _num(v) for k, v in r.items()}
        cand["ground_y"] = sil["ground_y"]
        bad = order_violations(cand)
        if bad:
            rejected.append(bad)          # axis inverted: unusable, not "noisy"
            continue
        runs.append(r)
    if not runs:
        # no proportions -- the appearance is still read (admin, 2026-11-04)
        out = {"asset": os.path.basename(asset_path), "view": view,
               "bbox": box, "facing": sil["facing"],
               "numbers_failed": "every landmark reading violated physical ordering: "
                                 + "; ".join(rejected[0] if rejected else ["no response"]),
               "readings_accepted": 0, "readings_rejected": rejected,
               "parameters": descriptors(client, data),
               "unavailable_needs_other_view": sorted(NEEDS_OTHER_VIEW),
               "extract_version": EXTRACT_VERSION}
        with open(cpath, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
        return out

    lm, lm_spread = _median_landmarks(runs)
    lm.update(ground_y=sil["ground_y"], toe_x=sil["toe_x"], heel_x=sil["heel_x"])

    # Component boxes (the six-feature anchoring scheme). Each
    # component owns a box, so its parameters come from its own edges instead
    # of every height collapsing onto a single collar landmark.
    aspect = box["h"] / box["w"]
    boxes, box_rejected = {}, []
    for _ in range(3):
        try:
            br = _call(client, COMPONENT_BOX_PROMPT, data, "image/png", 600,
                       model=LANDMARK_MODEL)
        except Exception:
            continue
        cand = {}
        for c in ("sole", "heel_counter", "vamp", "eyelet", "upper", "toe_box"):
            b = _box(br.get(c))
            if b:
                cand[c] = b
        bad = box_violations(cand)
        if bad:
            box_rejected.append(bad)
            continue
        boxes = cand
        boxes["counter"] = cand.get("heel_counter")
        for k in ("sole_top_v_heel", "sole_top_v_ball", "outsole_top_v"):
            boxes[k] = _num(br.get(k))
        boxes["_ground_v"] = 1.0
        break

    params, why = derive_from_boxes(boxes, aspect) if boxes else ({}, {})
    lm_params, lm_why, g = derive(lm, box)
    # boxes win where both produce a value: a box edge is a measurement of the
    # component itself, a landmark is a measurement of a line near it
    for k, v in lm_params.items():
        params.setdefault(k, v)
        why.setdefault(k, lm_why.get(k, "") + " (landmark fallback)")

    params.update(descriptors(client, data))

    masks = component_masks(mask, box, {k: _num(v) for k, v in lm.items()})
    seg_dir = os.path.join(OVERLAY, os.path.splitext(os.path.basename(asset_path))[0])
    os.makedirs(seg_dir, exist_ok=True)
    seg_files = {}
    for name, m in masks.items():
        p = os.path.join(seg_dir, f"{name}.png")
        Image.fromarray((m * 255).astype(np.uint8)).save(p)
        seg_files[name] = os.path.relpath(p, ROOT_DIR)
        params[f"{name.split('_')[0]}.image_segment"] = seg_files[name]

    ov = overlay(im, box, {k: _num(v) for k, v in lm.items()},
                 os.path.join(OVERLAY,
                              os.path.splitext(os.path.basename(asset_path))[0]
                              + ".landmarks.png"))

    out = {
        "asset": os.path.basename(asset_path),
        "view": view,
        "bbox": box, "facing": sil["facing"],
        "landmarks": lm, "landmark_spread": lm_spread,
        "readings_accepted": len(runs), "readings_rejected": rejected, "box_rejected": box_rejected,
        "derivation": why,
        "parameters": params,
        "unavailable_needs_other_view": sorted(NEEDS_OTHER_VIEW),
        "overlay": os.path.relpath(ov, ROOT_DIR),
        "segments": seg_files,
        "extract_version": EXTRACT_VERSION,
    }
    with open(cpath, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    return out


if __name__ == "__main__":
    import acquire
    from openai import OpenAI
    if len(sys.argv) < 2:
        raise SystemExit("usage: extract_2d.py <asset.png>")
    cl = OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))
    r = extract(sys.argv[1], cl)
    print(json.dumps({k: r[k] for k in
                      ("asset", "parameters", "overlay",
                       "unavailable_needs_other_view")}, indent=2))



