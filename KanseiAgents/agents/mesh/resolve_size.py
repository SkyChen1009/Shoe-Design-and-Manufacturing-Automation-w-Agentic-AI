"""
FOOT -> SHOE SIZE -> LAST -> ABSOLUTE MILLIMETRES.

The user supplies three bioparameters. This module turns them into the physical
numbers everything downstream is built on. It is the ONLY place absolute
millimetres enter the system: a mesh reconstructed from one photograph has no
scale, so the foot is the sole anchor. Meshy's own `auto_size` is deliberately
NOT used -- it guesses a real-world height from the picture, and a guess must
never override a measurement the user gave us.

THREE THINGS THIS GETS RIGHT THAT NAIVE SCALING GETS WRONG

 1. A foot is not a last. last_length = foot_length + toe allowance, and the
    allowance is FUNCTIONAL: the foot lengthens under load and the toes splay
    forward in late stance. A last cut to bare foot length fits standing still
    and hurts walking. Athletic lasts take more allowance than casual ones.

 2. heel_to_ball does NOT grade with total length -- it is tabulated, not
    computed. Scaling a small last uniformly puts the flex point behind the
    wearer's MTP joints and the shoe creases in the wrong place. This is the
    commonest defect in naively graded footwear.

 3. Width controls GIRTH, a circumference, not a linear dimension. The girth
    model here is an ellipse approximation and is the weakest number in the
    chain -- replace it as soon as the foot-scan database supplies a measured
    girth. The table is built so that is a one-column swap.

No network, no API key.
Run:  python scripts/resolve_size.py 265 98 low athletic
"""
import os
import csv
import bisect

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
GRADING = os.path.join(SCRIPT_DIR, "last_grading.csv")   # reference data, kept with the code

GIRTH_PER_WIDTH = 2.42          # ball girth / ball width, elliptical section
MEDIUM_WIDTH_RATIO = 0.370      # medium ("D") ball width as a fraction of length
GIRTH_PER_LETTER_MM = 6.35      # US width letters step by 1/4 inch of girth
WIDTH_LETTERS = ["2A", "A", "B", "C", "D", "E", "2E", "4E", "6E"]
MEDIUM_LETTER_IDX = 4           # "D"

# Collar height as a fraction of LAST length. The landmark is the lateral
# malleolus -- low sits below it, mid at it, high above -- and the ankle scales
# with the foot, so a ratio is the right form.
COLLAR_RATIO = {"low": 0.240, "mid": 0.330, "high": 0.420}

USE_CASUAL, USE_ATHLETIC = "casual", "athletic"
_T = None


def _table():
    with open(GRADING, encoding="utf-8-sig") as f:
        return sorted((r for r in csv.DictReader(f) if r.get("foot_length_mm")),
                      key=lambda r: float(r["foot_length_mm"]))


def _interp(x, x0, x1, y0, y1):
    return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def grade(foot_length_mm):
    """Interpolate the grading table.

    Interpolated, not snapped: a 262 mm foot is not a 260 mm foot, and rounding
    to a tabulated size before building the last throws away precision the user
    actually supplied.
    """
    global _T
    if _T is None:
        _T = _table()
    lengths = [float(r["foot_length_mm"]) for r in _T]
    L = float(foot_length_mm)
    if L <= lengths[0]:
        lo = hi = 0
    elif L >= lengths[-1]:
        lo = hi = len(_T) - 1
    else:
        hi = bisect.bisect_left(lengths, L)
        lo = hi - 1
    a, b, x0, x1 = _T[lo], _T[hi], lengths[lo], lengths[hi]
    out = {k: _interp(L, x0, x1, float(a[k]), float(b[k]))
           for k in ("us_men", "us_women", "eu", "toe_allow_casual_mm",
                     "toe_allow_athletic_mm", "heel_to_ball_mm", "ball_girth_mm")}
    out["out_of_range"] = not (lengths[0] <= L <= lengths[-1])
    return out


def width_letter(foot_length_mm, foot_width_mm):
    """US width letter, plus the girth deviation from medium it represents."""
    medium_w = MEDIUM_WIDTH_RATIO * float(foot_length_mm)
    d_girth = (float(foot_width_mm) - medium_w) * GIRTH_PER_WIDTH
    steps = round(d_girth / GIRTH_PER_LETTER_MM)
    idx = max(0, min(len(WIDTH_LETTERS) - 1, MEDIUM_LETTER_IDX + steps))
    return WIDTH_LETTERS[idx], d_girth, medium_w


# The Fit page offers SHOE SIZES, not foot measurements (admin, 2026-10-28):
# US men's 7-15 in half sizes, 17 in all. Width is not asked -- it will come
# with the last set (one last per size); until then the medium ("D") width.
US_SIZES = [7.0 + 0.5 * i for i in range(17)]


def foot_for_size(us_men):
    """US men's size -> foot length (mm), the inverse of the grading table."""
    global _T
    if _T is None:
        _T = _table()
    pts = [(float(r["us_men"]), float(r["foot_length_mm"])) for r in _T]
    s = float(us_men)
    if not pts[0][0] <= s <= pts[-1][0]:
        raise ValueError(f"US {s} is outside the grading table "
                         f"({pts[0][0]}-{pts[-1][0]})")
    for (s0, l0), (s1, l1) in zip(pts, pts[1:]):
        if s0 <= s <= s1:
            return round(_interp(s, s0, s1, l0, l1), 1)


def medium_width(foot_length_mm):
    """The medium ("D") forefoot width for a foot length, in mm."""
    return round(MEDIUM_WIDTH_RATIO * float(foot_length_mm), 1)


def size_label(us_men):
    """'US M 9  ·  US W 10.5  ·  EU 43  ·  foot 270 mm' for the Fit page."""
    L = foot_for_size(us_men)
    g = grade(L)
    f = lambda x: f"{x:g}"
    return (f"US M {f(us_men)}  ·  US W {f(round(g['us_women'] * 2) / 2)}  ·  "
            f"EU {f(round(g['eu'] * 2) / 2)}  ·  foot {L:g} mm")


def resolve(foot_length_mm, foot_width_mm, collar="low", use=USE_ATHLETIC):
    """foot -> a complete last specification, in absolute millimetres."""
    if collar not in COLLAR_RATIO:
        raise ValueError(f"collar must be one of {sorted(COLLAR_RATIO)}")
    if use not in (USE_CASUAL, USE_ATHLETIC):
        raise ValueError("use must be 'casual' or 'athletic'")
    g = grade(foot_length_mm)
    allow = g["toe_allow_athletic_mm"] if use == USE_ATHLETIC else g["toe_allow_casual_mm"]
    last_length = float(foot_length_mm) + allow
    letter, d_girth, medium_w = width_letter(foot_length_mm, foot_width_mm)
    girth = g["ball_girth_mm"] + d_girth
    return {
        "foot_length_mm": round(float(foot_length_mm), 1),
        "foot_width_mm": round(float(foot_width_mm), 1),
        "collar": collar, "use": use,
        "toe_allowance_mm": round(allow, 1),
        "last_length_mm": round(last_length, 1),
        "ball_girth_mm": round(girth, 1),
        "ball_girth_medium_mm": round(g["ball_girth_mm"], 1),
        "width_letter": letter,
        "medium_width_mm": round(medium_w, 1),
        "heel_to_ball_mm": round(g["heel_to_ball_mm"], 1),
        "heel_to_ball_pct_of_last": round(100 * g["heel_to_ball_mm"] / last_length, 1),
        "collar_height_mm": round(COLLAR_RATIO[collar] * last_length, 1),
        "us_men": round(g["us_men"] * 2) / 2,
        "us_women": round(g["us_women"] * 2) / 2,
        "eu": round(g["eu"] * 2) / 2,
        "out_of_range": g["out_of_range"],
        # what proportional parameters get multiplied by
        "scale_length_mm": round(last_length, 1),
        "scale_width_mm": round(girth, 1),
    }


def to_absolute(ratio_params, last, schema_rows):
    """Proportional parameter vector -> absolute mm / degrees on this last.

    Only `ratio` and `derived` kinds are scaled. Angles are already absolute;
    counts, enums and descriptors are not lengths and are passed through
    untouched. Scaling a descriptor is meaningless and scaling a count is wrong.
    """
    by_name = {f"{r['group']}.{r['parameter']}": r for r in schema_rows}
    out = {}
    for key, val in ratio_params.items():
        row = by_name.get(key)
        if row is None or val is None:
            continue
        kind = row["kind"]
        if kind in ("ratio", "derived"):
            base = (last["scale_width_mm"] if row.get("normalised_by") == "shoe_width"
                    else last["scale_length_mm"])
            out[key + "_mm"] = round(float(val) * base, 2)
        elif kind == "angle":
            out[key + "_deg"] = float(val)
        else:
            out[key] = val
    return out


def check_wall_thickness(absolute_params, min_wall_mm):
    """Printability, checked AFTER scaling and never before.

    A 0.04 x length wall is 11.2 mm on a size-46 last and 8.8 mm on a size-36
    last. In ratio space both pass or both fail, and one of those answers is
    wrong.

    Returns (violations, adjusted). An adjusted value MUST be recorded as
    manufacturing-driven rather than kansei-driven, or a later analysis reads
    printer limits as design intent.
    """
    THICKNESS_LIKE = ("outsole_thickness", "minimum_wall_thickness",
                      "coverage_height", "row_offset_diameter")
    violations, adjusted = [], {}
    for k, v in absolute_params.items():
        if not k.endswith("_mm") or not isinstance(v, (int, float)):
            continue
        if any(t in k for t in THICKNESS_LIKE) and v < min_wall_mm:
            violations.append({"parameter": k, "value_mm": round(v, 2),
                               "minimum_mm": min_wall_mm,
                               "raised_to_mm": min_wall_mm,
                               "driver": "manufacturing"})
            adjusted[k] = min_wall_mm
    return violations, adjusted


if __name__ == "__main__":
    import sys, json
    if len(sys.argv) < 3:
        raise SystemExit("usage: resolve_size.py <foot_len_mm> <foot_width_mm> "
                         "[low|mid|high] [casual|athletic]")
    print(json.dumps(resolve(float(sys.argv[1]), float(sys.argv[2]),
                             sys.argv[3] if len(sys.argv) > 3 else "low",
                             sys.argv[4] if len(sys.argv) > 4 else USE_ATHLETIC),
                     indent=2))
