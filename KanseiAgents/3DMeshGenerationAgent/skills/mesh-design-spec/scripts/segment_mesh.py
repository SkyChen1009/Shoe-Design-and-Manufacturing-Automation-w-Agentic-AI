"""
GEOMETRIC COMPONENT SEGMENTATION -- so the spec can be CHECKED, not just claimed.

Ten spec parameters used to be reported as "unverifiable without 3D component
segmentation". That list was honest but it was also an excuse: those ten
parameters shaped the generated image and therefore the mesh, and nothing
measured whether the mesh actually came out that way. A spec nobody checks is a
wish.

This module segments the shoe from the outer shell alone, with no learned model
and no per-shoe tuning, using the one structural fact a shoe cross-section
always has:

    THE BITELINE IS WHERE THE SHOE IS WIDEST.
    Slice the mesh across the length axis and look at width as a function of
    height. From the ground the outsole rises and the midsole FLARES OUT to its
    maximum, then the upper tucks back IN toward the topline. The height of that
    maximum is the top of the sole unit -- the biteline. Above it is upper,
    below it is sole. That is a real feature of the object, not a threshold
    someone picked.

Given the biteline and the topline (the highest material at a station), the
sole-height and upper-height families both fall out.

WHAT THIS DELIBERATELY DOES NOT CLAIM
Three of the ten stay unverifiable, and they stay unverifiable for a REASON that
is stated rather than for lack of effort:

  sole.outsole_thickness    outsole and midsole differ by MATERIAL, not by
                            shape. A single-material shell has no geometric
                            boundary between them to find.
  counter.ankle_collar_height  the padded collar band is soft goods; it makes no
                            silhouette break the mesh can be cut at.
  vamp.tongue_height        the tongue sits inside the throat opening, and
                            Meshy returns a CLOSED shell -- the opening it would
                            be measured in does not exist in the geometry.

Reporting those three as "not measured" is correct. Inventing a number for them
would be worse than the original list, because it would look like verification.

Stations are fractions of length from the HEEL. The classic ones:
  0.12 heel stack   0.68 ball (the girth-critical station)   0.88 toe box
"""
import os
import sys

import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from scale_mesh import read_stl, measure                     # noqa: E402

# Longitudinal stations, as fractions of length from the heel.
U_HEEL = 0.12
U_BALL = 0.68
U_TOE = 0.88
U_MIDFOOT = 0.45

BAND = 0.03           # +/- half-width of a slice, as a fraction of length
H_BINS = 60           # height resolution when looking for the widest point
BITE_SEARCH = 0.60    # only look for the biteline in the lower 60% of height,
                      # so a flared ankle collar cannot masquerade as a midsole.
                      # It really does flare: at the heel the width profile
                      # rebounds 97->66->75 mm around 51-59 mm up, which without
                      # this ceiling would be read as a very thick sole.
BITE_FRACS = (0.90, 0.93, 0.95, 0.97)   # swept, not chosen — see biteline()
UNCERTAIN_AT = 0.35   # spread/value beyond which a reading is not worth quoting
BITE_SANITY = 1.8     # a station's biteline this far above the heel/ball sole
                      # line is not the sole -- see trust() in segment()
LOW_PCT, HIGH_PCT = 1.0, 99.0   # percentiles instead of min/max: a few stray
                                # facets must not define the ground or topline

NOT_MEASURABLE = {
    "sole.outsole_thickness":
        "outsole and midsole differ by material, not shape — a single-material "
        "shell has no boundary between them",
    "counter.ankle_collar_height":
        "the padded collar band is soft goods and makes no silhouette break to "
        "cut the mesh at",
    "vamp.tongue_height":
        "the tongue sits inside the throat opening, and Meshy returns a closed "
        "shell — that opening is not in the geometry",
}


def orient(verts):
    """Axes, ground plane, and which end is the heel."""
    m = measure(verts)
    la, wa, ha = m["length_axis"], m["width_axis"], m["height_axis"]
    flat = verts.reshape(-1, 3)
    lo, hi = float(flat[:, la].min()), float(flat[:, la].max())
    mid = (lo + hi) / 2
    # the heel end carries more material than the tapering toe
    heel_low = (flat[:, la] < mid).sum() > (flat[:, la] >= mid).sum()
    return {"flat": flat, "length_axis": la, "width_axis": wa, "height_axis": ha,
            "l_lo": lo, "l_hi": hi, "span": hi - lo, "heel_low": heel_low,
            "ground": float(np.percentile(flat[:, ha], LOW_PCT))}


def slice_at(o, u):
    """Vertices in a band at fraction `u` of the length, measured FROM THE HEEL."""
    uu = u if o["heel_low"] else (1.0 - u)
    c = o["l_lo"] + uu * o["span"]
    la = o["length_axis"]
    band = o["flat"][np.abs(o["flat"][:, la] - c) <= o["span"] * BAND]
    return band


def width_curve(o, u):
    """Width as a function of height at one station, over the search region."""
    band = slice_at(o, u)
    if len(band) < 40:
        return None
    ha, wa = o["height_axis"], o["width_axis"]
    h = band[:, ha]
    h_lo = float(np.percentile(h, LOW_PCT))
    h_hi = float(np.percentile(h, HIGH_PCT))
    if h_hi - h_lo < 1e-6:
        return None
    ceiling = h_lo + BITE_SEARCH * (h_hi - h_lo)
    edges = np.linspace(h_lo, ceiling, H_BINS + 1)
    curve = []
    for i in range(H_BINS):
        sel = band[(h >= edges[i]) & (h < edges[i + 1])]
        if len(sel) < 6:
            continue
        curve.append((float((edges[i] + edges[i + 1]) / 2) - o["ground"],
                      float(sel[:, wa].max() - sel[:, wa].min())))
    return curve or None


def biteline(o, u):
    """Top of the sole unit: the height at which the widest band ENDS.

    THE FIRST VERSION OF THIS WAS WRONG, and the mesh said so. It took the
    single widest slice, which on a modern midsole sits within a few millimetres
    of the ground because the base flares outward for stability. That returned a
    6.6 mm forefoot stack for a shoe with an obviously thick midsole.

    What the data actually shows at the ball is a PLATEAU: width holds near its
    maximum from the ground up to roughly 20 mm, then falls away steadily as the
    upper wraps over the foot. The sole is the plateau; the biteline is where it
    ends. So the measurement is the HIGHEST point still within a fraction of the
    maximum width, not the maximum itself.

    THE FRACTION IS ARBITRARY, SO ITS EFFECT IS MEASURED RATHER THAN HIDDEN.
    A Meshy shell is smoothed, and at the heel the sole blends into the counter
    with no crisp edge, so the answer moves with the threshold. Sweeping several
    thresholds and reporting the spread turns that into a stated uncertainty
    instead of a number with false precision -- and when the spread swamps the
    quantity being measured, the caller can see that and disregard it.

    Returns (median_height, (low, high)) above the ground plane.
    """
    curve = width_curve(o, u)
    if not curve:
        return None, None
    w_max = max(w for _h, w in curve)
    if w_max <= 0:
        return None, None
    hs = []
    for frac in BITE_FRACS:
        within = [h for h, w in curve if w >= frac * w_max]
        if within:
            hs.append(max(within))
    if not hs:
        return None, None
    return float(np.median(hs)), (float(min(hs)), float(max(hs)))


def topline(o, u):
    """Height of the highest material at a station, above the ground plane."""
    band = slice_at(o, u)
    if len(band) < 40:
        return None
    return float(np.percentile(band[:, o["height_axis"]], HIGH_PCT)) - o["ground"]


def toe_spring(o, n=14):
    """Degrees the sole lifts off the ground at the toe.

    Walk the bottom contour from the ball forward. The ground-contact region is
    flat; past it the sole rises. The angle is that rise against the flat part,
    which is what toe spring means -- not the angle to the mesh's bounding box.
    """
    la, ha = o["length_axis"], o["height_axis"]
    us = np.linspace(U_BALL, 0.995, n)
    pts = []
    for u in us:
        band = slice_at(o, float(u))
        if len(band) < 20:
            continue
        pts.append((float(u) * o["span"],
                    float(np.percentile(band[:, ha], LOW_PCT)) - o["ground"]))
    if len(pts) < 5:
        return None
    pts = np.array(pts)
    contact = pts[pts[:, 1] <= pts[:, 1].min() + 0.5]      # within 0.5 mm of flat
    x0 = contact[:, 0].max() if len(contact) else pts[0, 0]
    rise = pts[pts[:, 0] > x0]
    if len(rise) < 3:
        return 0.0
    dx = rise[-1, 0] - x0
    dy = rise[-1, 1] - pts[:, 1].min()
    if dx <= 1e-6:
        return None
    return float(np.degrees(np.arctan2(dy, dx)))


def segment(stl_path, shoe_length_mm=None):
    """Measure the component parameters that an outer shell can actually support.

    Values are returned BOTH in mm and as ratios of shoe length, because the
    spec is written in ratios but a human checking the result thinks in mm.
    """
    _n, verts = read_stl(stl_path)
    o = orient(verts)
    L = shoe_length_mm or o["span"]

    heel_bite, heel_rng = biteline(o, U_HEEL)
    ball_bite, ball_rng = biteline(o, U_BALL)

    out, mm, unc, low_conf = {}, {}, {}, []

    def put(key, value_mm, rng=None):
        if value_mm is None:
            return
        mm[key] = round(float(value_mm), 1)
        out[key] = round(float(value_mm) / L, 4)
        if rng:
            spread = rng[1] - rng[0]
            unc[key] = {"mm": round(spread, 1),
                        "range_mm": [round(rng[0], 1), round(rng[1], 1)]}
            if value_mm and spread / abs(value_mm) > UNCERTAIN_AT:
                low_conf.append(key)

    put("sole.heel_stack_height", heel_bite, heel_rng)
    put("sole.forefoot_stack_height", ball_bite, ball_rng)
    if heel_bite is not None and ball_bite is not None:
        # THE DROP IS A DIFFERENCE OF TWO UNCERTAIN NUMBERS, so its uncertainty
        # is the sum of theirs while the quantity itself is small. On a smoothed
        # shell that routinely makes it unresolvable -- and a drop reported as
        # "1.6 mm" when it is only known to +/- 8 mm is a fabricated number, not
        # a measurement. It is emitted with that spread attached so the check
        # can refuse to grade it.
        drop = heel_bite - ball_bite
        dspread = (heel_rng[1] - heel_rng[0]) + (ball_rng[1] - ball_rng[0])
        mm["sole.heel_to_toe_drop"] = round(drop, 1)
        out["sole.heel_to_toe_drop"] = round(drop / L, 4)
        unc["sole.heel_to_toe_drop"] = {
            "mm": round(dspread, 1),
            "range_mm": [round(drop - dspread / 2, 1),
                         round(drop + dspread / 2, 1)]}
        if abs(drop) < dspread:
            low_conf.append("sole.heel_to_toe_drop")

    # TWO DATUMS, BECAUSE THE SPEC USES TWO.
    # extract_2d measures the sole family from the GROUND
    # (`ground - sole_top_v_heel`) but the upper family as each component's own
    # BOX HEIGHT (`hc[3] - hc[1]`, `up[3] - up[1]`, `tb[3] - tb[1]`). Measuring
    # every upper height from the ground here made all three read ~115 mm --
    # essentially the whole shoe -- and produced three confident FAILs that were
    # really one datum mismatch. The mesh analogue of a component's box height
    # is topline minus biteline: the part of the silhouette that is upper.
    mid_bite, mid_rng = biteline(o, U_MIDFOOT)
    toe_bite, toe_rng = biteline(o, U_TOE)

    # A BITELINE THAT DISAGREES WITH THE SOLE IS NOT A BITELINE.
    # The sole unit varies smoothly along the shoe, so heel, ball, midfoot and
    # toe should all land within a comparable range. Observed midfoot = 65.7 mm
    # against heel 29.8 / ball 24.9 / toe 26.2: at that station the plateau the
    # detector locks onto is the lacing panel, not the midsole. Left unchecked
    # it drove coverage_height 24 mm between two runs of the SAME spec and
    # produced a confident FAIL from a broken datum.
    # The heel and ball stations define the sole line because they are the two
    # the sole is thickest and least ambiguous at.
    ref = [b for b in (heel_bite, ball_bite) if b]
    ref_med = float(np.median(ref)) if ref else None
    suspect = []

    def trust(name, bite):
        if bite is None or ref_med is None:
            return bite
        if bite > BITE_SANITY * ref_med:
            suspect.append(f"{name}: biteline {bite:.1f} mm vs sole line "
                           f"{ref_med:.1f} mm — the detector locked onto upper "
                           f"structure, not the midsole")
            return None
        return bite

    mid_bite = trust("midfoot", mid_bite)
    toe_bite = trust("toe", toe_bite)

    def extent(u, bite, rng):
        top = topline(o, u)
        if top is None or bite is None:
            return None, None
        return top - bite, rng

    put("counter.counter_height", *extent(U_HEEL, heel_bite, heel_rng))
    put("upper.coverage_height", *extent(U_MIDFOOT, mid_bite, mid_rng))
    put("toe_box.toe_box_height", *extent(U_TOE, toe_bite, toe_rng))

    ang = toe_spring(o)
    if ang is not None:
        out["toe_box.toe_spring_angle"] = round(ang, 1)
        mm["toe_box.toe_spring_angle"] = round(ang, 1)

    return {"parameters": out, "mm": mm,
            "uncertainty_mm": unc, "low_confidence": low_conf,
            "rejected_bitelines": suspect,
            "shoe_length_mm": round(float(L), 1),
            "ground_datum": "lowest 1% of vertices along the height axis",
            "biteline_mm": {"heel": None if heel_bite is None else round(heel_bite, 1),
                            "ball": None if ball_bite is None else round(ball_bite, 1),
                            "midfoot": None if mid_bite is None else round(mid_bite, 1),
                            "toe": None if toe_bite is None else round(toe_bite, 1)},
            "datum": {"sole.*": "height above the ground plane",
                      "counter/upper/toe_box": "topline minus biteline — the "
                      "component's own vertical extent, matching the box "
                      "heights extract_2d reports"},
            "not_measurable": NOT_MEASURABLE}


if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser()
    ap.add_argument("stl")
    ap.add_argument("--length", type=float, help="shoe length in mm")
    a = ap.parse_args()
    r = segment(a.stl, a.length)
    print(f"shoe length {r['shoe_length_mm']} mm   "
          f"biteline heel/ball/toe = {r['biteline_mm']}")
    print(f"{'parameter':34} {'measured':>10} {'ratio':>9}  uncertainty")
    print("-" * 74)
    for k, v in r["parameters"].items():
        u = r["uncertainty_mm"].get(k)
        tag = f"+/-{u['mm']/2:.1f} mm" if u else ""
        if k in r["low_confidence"]:
            tag += "  << spread swamps the value, do not quote"
        print(f"{k:34} {r['mm'][k]:>10} {v:>9}  {tag}")
    print("\nnot measurable from an outer shell:")
    for k, why in r["not_measurable"].items():
        print(f"  {k}\n      {why}")
