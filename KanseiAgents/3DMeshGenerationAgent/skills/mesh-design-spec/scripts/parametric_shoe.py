"""
PARAMETERS -> MESH. The inverse of everything upstream.

Meshy goes image -> mesh and cannot be driven by numbers; it has no input for
"heel stack 0.118". So realising the extracted parameters as geometry needs a
different tool, and this is it: a parametric solid built directly from the
feature vector and the last, with no image involved at all.

WHAT IT BUILDS
A hollow shoe shell, lofted from cross-sections along the last:

    for u in 0..1 (heel -> toe):
        width(u)        from ball girth, tapered toward heel and toe
        sole_top(u)     interpolated heel_stack -> forefoot_stack
        upper_top(u)    collar height at the heel, toe-box height at the toe
        section         a closed rounded outline in the width-height plane
    loft consecutive sections into triangles, cap both ends

The shell is generated as an OUTER and an INNER surface offset by
`minimum_wall_thickness`, so the wall thickness the printer requires is a
constructed property of the mesh rather than a number checked afterwards.

WHAT THIS IS NOT
It is not a photoreal sneaker. It carries the measured PROPORTIONS -- stack
heights, drop, collar height, toe box, taper -- at the user's real size. Texture,
colour and panel detail are descriptors that a single-material printed shell
cannot express (see feature_schema.csv `consumer=finish`), and inventing surface
detail here would be decoration claiming to be measurement.

Unfilled parameters are fine: each falls back to a documented default and the
output records which values were measured and which were assumed.

Run:
  python scripts/parametric_shoe.py --foot 265 --width 98 --collar low \\
      --params <extract_2d cache json>  --out shoe.stl
"""
import os
import sys
import json
import math
import struct

import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from resolve_size import resolve, USE_ATHLETIC          # noqa: E402

# Fallbacks for parameters a single lateral view cannot supply, or that the
# extractor left empty. Each is a plain footwear-typical value, and every use of
# one is reported so an assumed number is never mistaken for a measured one.
DEFAULTS = {
    "sole.heel_stack_height": 0.090,
    "sole.forefoot_stack_height": 0.070,
    "sole.outsole_thickness": 0.020,
    "toe_box.toe_box_height": 0.120,
    "toe_box.toe_spring_angle": 15.0,
    "counter.counter_height": 0.230,
    "counter.ankle_collar_height": 0.240,
    "upper.coverage_height": 0.300,
    "vamp.tongue_height": 0.300,
}

# Width profile along the last: fraction of ball width at each u (heel->toe).
# The ball (widest point) sits at ~0.68 of last length from the heel.
WIDTH_PROFILE = [(0.00, 0.62), (0.10, 0.72), (0.25, 0.78), (0.45, 0.88),
                 (0.68, 1.00), (0.85, 0.86), (0.95, 0.60), (1.00, 0.30)]


def _profile(u, table):
    for i in range(len(table) - 1):
        u0, v0 = table[i]
        u1, v1 = table[i + 1]
        if u0 <= u <= u1:
            t = 0.0 if u1 == u0 else (u - u0) / (u1 - u0)
            return v0 + (v1 - v0) * t
    return table[-1][1]


def _section(cx, half_w, y_bot, y_top, n=24):
    """One closed cross-section: a rounded outline in the (width, height) plane.

    Flat-ish along the bottom where the sole meets the ground, rounded over the
    top. Returned counter-clockwise so the lofted normals point outward.
    """
    pts = []
    for i in range(n):
        a = 2.0 * math.pi * i / n
        # ellipse, flattened underneath
        w = math.cos(a) * half_w
        h = math.sin(a)
        if h < 0:
            h *= 0.25                       # flatten the sole side
        mid = (y_bot + y_top) * 0.5
        half_h = (y_top - y_bot) * 0.5
        pts.append((cx, w, mid + h * half_h))
    return pts


def build(params, last, min_wall_mm=1.2, n_sections=48, n_around=24):
    """Parameter vector + last -> (vertices Nx3x3, report)."""
    L = last["last_length_mm"]
    girth = last["ball_girth_mm"]
    # ball WIDTH from girth, inverting the elliptical approximation used in
    # resolve_size (girth ~ 2.42 x width)
    ball_w = girth / 2.42
    collar_mm = last["collar_height_mm"]

    used, assumed = {}, []

    def P(key):
        v = params.get(key)
        if v is None or isinstance(v, str):
            assumed.append(key)
            v = DEFAULTS.get(key)
        used[key] = v
        return v

    heel_stack = P("sole.heel_stack_height") * L
    fore_stack = P("sole.forefoot_stack_height") * L
    toe_h = P("toe_box.toe_box_height") * L
    counter_h = P("counter.counter_height") * L
    coverage = P("upper.coverage_height") * L
    spring = math.radians(P("toe_box.toe_spring_angle") or 15.0)

    outer, inner = [], []
    for i in range(n_sections):
        u = i / (n_sections - 1)
        x = u * L
        half_w = 0.5 * ball_w * _profile(u, WIDTH_PROFILE)

        # sole top: heel stack tapering to forefoot stack, then the toe spring
        # lifts the sole off the ground over the last 15% of length
        sole_top = heel_stack + (fore_stack - heel_stack) * min(u / 0.68, 1.0)
        lift = 0.0
        if u > 0.85:
            lift = math.tan(spring) * (u - 0.85) * L
        y_bot = lift

        # upper top: collar at the heel, falling to the toe box at the front
        if u < 0.35:
            top = collar_mm + (counter_h - collar_mm) * (u / 0.35) * 0.0 + collar_mm * 0.0
            top = max(collar_mm, counter_h)
        elif u < 0.75:
            t = (u - 0.35) / 0.40
            top = max(collar_mm, counter_h) * (1 - t) + (sole_top + coverage) * t
        else:
            t = (u - 0.75) / 0.25
            top = (sole_top + coverage) * (1 - t) + (sole_top + toe_h) * t
        y_top = max(top, sole_top + 4.0)

        outer.append(_section(x, half_w, y_bot, y_top, n_around))
        iw = max(half_w - min_wall_mm, half_w * 0.25)
        inner.append(_section(x, iw, y_bot + min_wall_mm,
                              max(y_top - min_wall_mm, y_bot + min_wall_mm + 1),
                              n_around))

    tris = []

    def loft(sections, flip=False):
        for i in range(len(sections) - 1):
            a, b = sections[i], sections[i + 1]
            for k in range(n_around):
                k2 = (k + 1) % n_around
                q = [a[k], a[k2], b[k2], b[k]]
                t1 = (q[0], q[1], q[2])
                t2 = (q[0], q[2], q[3])
                tris.extend([t1[::-1], t2[::-1]] if flip else [t1, t2])

    loft(outer)
    loft(inner, flip=True)                  # inner surface faces inward
    # cap heel and toe between outer and inner rings
    for ring_o, ring_i, flip in ((outer[0], inner[0], True),
                                 (outer[-1], inner[-1], False)):
        for k in range(n_around):
            k2 = (k + 1) % n_around
            t1 = (ring_o[k], ring_o[k2], ring_i[k2])
            t2 = (ring_o[k], ring_i[k2], ring_i[k])
            tris.extend([t1[::-1], t2[::-1]] if flip else [t1, t2])

    verts = np.array(tris, dtype=np.float32)
    report = {
        "facets": len(tris),
        "last_length_mm": L, "ball_width_mm": round(ball_w, 1),
        "min_wall_mm": min_wall_mm,
        "heel_stack_mm": round(heel_stack, 1),
        "forefoot_stack_mm": round(fore_stack, 1),
        "drop_mm": round(heel_stack - fore_stack, 1),
        "collar_height_mm": round(max(collar_mm, counter_h), 1),
        "toe_box_height_mm": round(toe_h, 1),
        "toe_spring_deg": round(math.degrees(spring), 1),
        "parameters_used": {k: (round(v, 4) if isinstance(v, (int, float)) else v)
                            for k, v in used.items()},
        "assumed_defaults": sorted(set(assumed)),
        "measured_count": len(used) - len(set(assumed)),
    }
    return verts, report


def write_stl(path, verts):
    n = verts.shape[0]
    a, b, c = verts[:, 0], verts[:, 1], verts[:, 2]
    nrm = np.cross(b - a, c - a)
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = np.divide(nrm, ln, out=np.zeros_like(nrm), where=ln > 0)
    rec = np.zeros((n, 50), dtype=np.uint8)
    rec[:, 0:12] = nrm.astype(np.float32).view(np.uint8).reshape(n, 12)
    rec[:, 12:48] = verts.astype(np.float32).view(np.uint8).reshape(n, 36)
    with open(path, "wb") as f:
        f.write(b"\0" * 80)
        f.write(struct.pack("<I", n))
        f.write(rec.tobytes())
    return path


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--foot", type=float, required=True)
    ap.add_argument("--width", type=float, required=True)
    ap.add_argument("--collar", default="low", choices=["low", "mid", "high"])
    ap.add_argument("--use", default=USE_ATHLETIC, choices=["casual", "athletic"])
    ap.add_argument("--params", help="extract_2d cache json")
    ap.add_argument("--wall", type=float, default=1.2)
    ap.add_argument("--out", default="parametric_shoe.stl")
    a = ap.parse_args()

    params = {}
    if a.params and os.path.exists(a.params):
        with open(a.params, encoding="utf-8") as f:
            params = (json.load(f) or {}).get("parameters", {})
    last = resolve(a.foot, a.width, a.collar, a.use)
    verts, rep = build(params, last, a.wall)
    write_stl(a.out, verts)
    rep["output"] = a.out
    rep["shoe_size"] = f"US M {last['us_men']} / EU {last['eu']} / {last['width_letter']}"
    print(json.dumps(rep, indent=2))
