"""
Does the mesh actually match the spec? Measure it and say so.

WHY THIS EXISTS
`scale_to_last` sets the mesh's longest axis to the last length. That makes ONE
number true by construction, and reporting it proves nothing -- of course the
length matches, we forced it. Everything else about the mesh is whatever the
reconstruction happened to produce, and until it is measured nobody knows
whether the shoe is the shoe that was specified.

WHAT CAN AND CANNOT BE VERIFIED FROM A TRIANGLE SOUP

  CAN   the envelope, and the width PROFILE along the length. Slicing the mesh
        at the ball position (~68% of last length from the heel) gives the
        girth-critical width at the place it actually matters, which is a real
        fit check rather than a bounding-box maximum taken who-knows-where.

  CANNOT  the component parameters -- heel stack, toe spring, counter height.
        Those need the mesh SEGMENTED into the six components, which is not
        built. A bounding box cannot tell midsole from upper.

So this reports the checks it can genuinely make and NAMES the ones it cannot,
rather than implying whole-spec conformance from three numbers.

Run:  python scripts/verify_mesh.py <scaled.stl> --foot 265 --width 98
"""
import os
import sys

import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from scale_mesh import read_stl, measure                # noqa: E402
from resolve_size import resolve, USE_ATHLETIC          # noqa: E402

BALL_POSITION = 0.68          # fraction of last length, heel -> toe
SLICE_HALF = 0.02             # +/- band sampled around it
TOL_LENGTH_MM = 1.0           # length is forced, so this is a sanity check

# INSIDE IS NOT OUTSIDE.
# `last["ball_girth_mm"] / 2.42` is the width of the LAST -- the internal form
# the foot occupies. The mesh measures the width of the FINISHED SHOE, which is
# the last plus upper material and midsole flare on BOTH sides. Comparing them
# directly is a category error: it was failing meshes for being the width a real
# shoe has to be.
#
# The allowance is not a single number anyone can quote, so it is not pretended
# to be one. It is a BAND -- narrow for an unlined court shoe, wide for a flared
# cushioned runner -- and the check still fails on both sides of it: below the
# floor the shoe cannot accommodate the foot, above the ceiling it is not a shoe.
WIDTH_ALLOWANCE_MM = (4.0, 16.0)

# Spec parameters that cannot be checked without 3D component segmentation.
UNVERIFIABLE = [
    "sole.heel_stack_height", "sole.forefoot_stack_height",
    "sole.heel_to_toe_drop", "sole.outsole_thickness",
    "toe_box.toe_box_height", "toe_box.toe_spring_angle",
    "counter.counter_height", "counter.ankle_collar_height",
    "upper.coverage_height", "vamp.tongue_height",
]


def width_profile(verts, axes, n=24):
    """Width at n stations along the length axis. The shape of the shoe, not
    just its box."""
    la, wa = axes["length_axis"], axes["width_axis"]
    flat = verts.reshape(-1, 3)
    lo, hi = flat[:, la].min(), flat[:, la].max()
    span = hi - lo
    out = []
    for i in range(n):
        u = (i + 0.5) / n
        c = lo + u * span
        band = flat[np.abs(flat[:, la] - c) <= span * (0.5 / n)]
        w = float(band[:, wa].max() - band[:, wa].min()) if len(band) else 0.0
        out.append((round(u, 3), round(w, 1)))
    return out


def width_at(verts, axes, u):
    la, wa = axes["length_axis"], axes["width_axis"]
    flat = verts.reshape(-1, 3)
    lo, hi = flat[:, la].min(), flat[:, la].max()
    span = hi - lo
    c = lo + u * span
    band = flat[np.abs(flat[:, la] - c) <= span * SLICE_HALF]
    if not len(band):
        return None
    return float(band[:, wa].max() - band[:, wa].min())


def component_checks(stl_path, last, spec):
    """Grade the SPEC's component parameters against the finished mesh.

    These were the ten reported as "unverifiable without 3D component
    segmentation". Seven of them now are; the other three have a stated reason
    rather than a blank. See segment_mesh.py.

    A reading whose uncertainty swamps it is NOT graded. Passing or failing a
    parameter on a number that is only known to +/- 8 mm would be theatre --
    the verdict would be decided by the threshold sweep, not by the shoe.
    """
    import segment_mesh as SG
    seg = SG.segment(stl_path, last["last_length_mm"])
    L = last["last_length_mm"]
    rows = []
    for key, measured_ratio in seg["parameters"].items():
        want = (spec or {}).get(key)
        mm_meas = seg["mm"][key]
        unc = seg["uncertainty_mm"].get(key, {}).get("mm")
        low = key in seg["low_confidence"]
        is_angle = key.endswith("_angle")
        row = {"parameter": key, "measured": mm_meas,
               "measured_ratio": measured_ratio,
               "unit": "deg" if is_angle else "mm",
               "uncertainty_mm": unc, "graded": False, "pass": None}
        if want is None:
            row["note"] = "not in the spec — measured for the record"
        elif low:
            row["note"] = (f"measurement uncertainty +/-{unc/2:.1f} mm exceeds "
                           f"the value; not graded")
            row["spec"] = round(want if is_angle else want * L, 1)
        else:
            target = want if is_angle else want * L
            tol = max(6.0, (unc or 0)) if not is_angle else 8.0
            row["spec"] = round(target, 1)
            row["tolerance"] = round(tol, 1)
            row["graded"] = True
            row["pass"] = abs(mm_meas - target) <= tol
            row["note"] = ("within tolerance" if row["pass"] else
                           f"off by {mm_meas - target:+.1f} "
                           f"{'deg' if is_angle else 'mm'}")
        rows.append(row)
    return {"rows": rows, "not_measurable": seg["not_measurable"],
            "biteline_mm": seg["biteline_mm"],
            "rejected_bitelines": seg.get("rejected_bitelines") or [],
            "graded": sum(1 for r in rows if r["graded"]),
            "graded_pass": sum(1 for r in rows if r["pass"])}


def verify(stl_path, last, heel_at_low=True, spec=None):
    n, verts = read_stl(stl_path)
    m = measure(verts)
    ext = m["extent"]
    length = float(ext[m["length_axis"]])
    width = float(ext[m["width_axis"]])
    height = float(ext[m["height_axis"]])

    # which end is the heel? the bulkier half, same rule the 2D extractor uses
    la = m["length_axis"]
    flat = verts.reshape(-1, 3)
    mid = (flat[:, la].min() + flat[:, la].max()) / 2
    heel_low = (flat[:, la] < mid).sum() > (flat[:, la] >= mid).sum()
    u_ball = BALL_POSITION if heel_low else (1.0 - BALL_POSITION)

    ball_w = width_at(verts, m, u_ball)
    last_w = last["ball_girth_mm"] / 2.42            # inverse of the girth model
    lo_w = last_w + WIDTH_ALLOWANCE_MM[0]
    hi_w = last_w + WIDTH_ALLOWANCE_MM[1]

    checks = []

    def add(name, got, target, tol, unit="mm", note=""):
        ok = got is not None and abs(got - target) <= tol
        checks.append({"check": name, "measured": None if got is None else round(got, 1),
                       "target": round(target, 1), "tolerance": tol,
                       "unit": unit, "pass": bool(ok), "note": note})

    def add_band(name, got, lo, hi, unit="mm", note=""):
        ok = got is not None and lo <= got <= hi
        why = ""
        if got is not None and got < lo:
            why = f" — {lo - got:.1f} mm too narrow to enclose the last"
        elif got is not None and got > hi:
            why = f" — {got - hi:.1f} mm wider than any plausible construction"
        checks.append({"check": name, "measured": None if got is None else round(got, 1),
                       "target": f"{lo:.1f}–{hi:.1f}", "tolerance": None,
                       "unit": unit, "pass": bool(ok), "note": note + why})

    add("overall length", length, last["last_length_mm"], TOL_LENGTH_MM,
        note="forced by the scaler — a sanity check, not evidence")
    if ball_w is not None:
        add_band("width at the ball", ball_w, lo_w, hi_w,
                 note=f"sampled at {u_ball:.0%} of length, where girth decides "
                      f"fit; last is {last_w:.1f} mm, so the finished shoe must "
                      f"sit above it")
    add_band("max width", width, lo_w, hi_w + 6.0,
             note="bounding maximum, wherever it occurs")

    passed = sum(1 for c in checks if c["pass"])
    out = {
        "file": os.path.basename(stl_path), "facets": n,
        "physical_mm": {"length": round(length, 1), "width": round(width, 1),
                        "height": round(height, 1)},
        "checks": checks,
        "passed": passed, "of": len(checks),
        "width_profile": width_profile(verts, m),
        "scaler": "mesh-design-spec/scripts/scale_mesh.py :: scale_to_last()",
    }
    try:
        out["components"] = component_checks(stl_path, last, spec)
        out["unverifiable_without_segmentation"] = sorted(
            out["components"]["not_measurable"])
    except Exception as e:
        out["components_error"] = f"{type(e).__name__}: {str(e)[:140]}"
        out["unverifiable_without_segmentation"] = UNVERIFIABLE
    return out


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("stl")
    ap.add_argument("--foot", type=float, required=True)
    ap.add_argument("--width", type=float, required=True)
    ap.add_argument("--collar", default="low", choices=["low", "mid", "high"])
    ap.add_argument("--spec", help="json holding the spec parameters to grade against")
    a = ap.parse_args()
    last = resolve(a.foot, a.width, a.collar, USE_ATHLETIC)
    spec = None
    if a.spec and os.path.exists(a.spec):
        with open(a.spec, encoding="utf-8") as f:
            d = json.load(f)
        spec = d.get("parameters_used") or d.get("parameters") or d
    r = verify(a.stl, last, spec=spec)
    print(f"{r['file']}  {r['facets']:,} facets")
    print(f"{'check':22} {'measured':>10} {'target':>10} {'tol':>6}  result")
    print("-" * 66)
    for c in r["checks"]:
        tol = "band" if c["tolerance"] is None else f"{c['tolerance']:.1f}"
        print(f"{c['check']:22} {str(c['measured']):>10} {str(c['target']):>11} "
              f"{tol:>6}  {'PASS' if c['pass'] else 'FAIL'}")
        if c["note"]:
            print(f"{'':22} {c['note']}")
    print(f"\n{r['passed']} of {r['of']} checks passed")
    print(f"scaler: {r['scaler']}")
    comp = r.get("components")
    if comp:
        print(f"\nCOMPONENT PARAMETERS — spec vs finished mesh "
              f"({comp['graded_pass']} of {comp['graded']} graded pass)")
        print(f"{'parameter':32} {'spec':>8} {'mesh':>8} {'tol':>6}  result")
        print("-" * 74)
        for w in comp["rows"]:
            res = "—" if not w["graded"] else ("PASS" if w["pass"] else "FAIL")
            print(f"{w['parameter']:32} {str(w.get('spec','—')):>8} "
                  f"{w['measured']:>8} {str(w.get('tolerance','—')):>6}  {res}")
            print(f"{'':32} {w['note']}")
        print("\nNOT measurable from an outer shell, and why:")
        for k, why in comp["not_measurable"].items():
            print(f"  {k}\n      {why}")
    else:
        print(f"\ncomponent segmentation unavailable: {r.get('components_error')}")
