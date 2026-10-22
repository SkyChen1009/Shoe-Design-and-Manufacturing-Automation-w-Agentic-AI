"""
Repair implausible extracted parameters BEFORE they reach the design brief.

WHY THIS STAGE EXISTS
Measured on three consecutive assets, the extractor produced:
  * heel_to_toe_drop NEGATIVE every time -- the forefoot midsole read thicker
    than the heel. Real footwear is almost always positive-drop, and three in a
    row is a systematic reading bias, not three unusual shoes.
  * counter_height 0.299 (83.7 mm on a 280 mm last) on a LOW-TOP -- that is
    ankle height. The counter box is capturing the whole rear upper rather than
    the stiff heel cup.

Left alone, both reach the generation brief and assert things about the shoe
that are false: "rising slightly toward the forefoot", "a tall, structured heel
counter". The brief is what shapes the image, so a wrong number there becomes a
wrong shoe.

THE RULE THIS STAGE FOLLOWS
Repair, never invent. Every change is
  * triggered by a stated plausibility bound drawn from real footwear,
  * applied as the SMALLEST edit that restores plausibility,
  * recorded with the original value and the reason.
A repaired parameter is marked `driver: "repaired"` so it can never be mistaken
for a measurement -- the same discipline the manufacturing adjustments follow.

Nothing here is a model call. These are arithmetic bounds, so they are cheap,
deterministic and inspectable.
"""

# CONSERVATIVE BY DECISION (user, 2026-08-10). Repair only what is IMPOSSIBLE,
# never what is merely unusual.
#
# The first version clamped to tight "plausible" ranges and destroyed the
# differentiation the design depends on. Measured across 8 extractions:
#     counter_height   sd 0.113 -> 0.027   (4x flatter)
#     toe_box_height   sd 0.085 -> 0.021   (4x flatter)
# Every value above the cap became THE CAP, so distinct shoes converged on
# identical numbers and the generated designs looked alike. Clamping fixed
# implausibility by deleting variance -- the wrong trade when the leaf words are
# supposed to differentiate.
#
# These bounds are therefore OUTER limits: past them the value cannot describe a
# shoe at all. A 0.35 toe box is odd; a 0.8 one is not a toe box.
BOUNDS = {
    "sole.heel_stack_height":      (0.010, 0.320),
    "sole.forefoot_stack_height":  (0.005, 0.300),
    "sole.outsole_thickness":      (0.002, 0.120),
    "toe_box.toe_box_height":      (0.020, 0.400),
    "toe_box.toe_spring_angle":    (0.5, 45.0),
    "toe_box.taper_angle":         (2.0, 80.0),
    "counter.counter_height":      (0.030, 0.500),
    "counter.ankle_collar_height": (0.005, 0.300),
    "upper.coverage_height":       (0.030, 0.600),
    "vamp.tongue_height":          (0.030, 0.600),
    "eyelet.spacing":              (0.030, 0.700),
    "eyelet.vertical_spacing":     (0.005, 0.350),
    "vamp.instep_curvature":       (0.050, 0.800),
}

# Collar caps are now GENEROUS. A low-top counter really cannot reach the
# malleolus, but the previous 0.170 cap was doing most of the flattening, so
# these sit at the point where the silhouette would genuinely be misdescribed.
COLLAR_CAP = {"low": 0.280, "mid": 0.380, "high": 0.520}

# Typical drop as a fraction of length (a 10 mm drop on a 280 mm last ~ 0.036).
DROP_TYPICAL = 0.030
DROP_MIN = 0.000        # zero-drop shoes are real; negative ones essentially are not


def repair(params, collar="low"):
    """Return (repaired_params, log). `params` is not mutated."""
    p = dict(params)
    log = []

    def note(key, old, new, why):
        log.append({"parameter": key, "from": old, "to": new,
                    "reason": why, "driver": "repaired"})

    # 1. bounds
    for key, (lo, hi) in BOUNDS.items():
        v = p.get(key)
        if not isinstance(v, (int, float)):
            continue
        if v < lo:
            note(key, round(v, 4), lo, f"below the plausible minimum {lo}")
            p[key] = lo
        elif v > hi:
            note(key, round(v, 4), hi, f"above the plausible maximum {hi}")
            p[key] = hi

    # 2. the counter cannot exceed its own silhouette
    cap = COLLAR_CAP.get(collar, 0.170)
    ch = p.get("counter.counter_height")
    if isinstance(ch, (int, float)) and ch > cap:
        note("counter.counter_height", round(ch, 4), cap,
             f"a {collar}-top counter cannot reach {ch:.3f} of length; "
             f"the box captured the whole rear upper")
        p["counter.counter_height"] = cap

    # 2b. the same silhouette bound for every height that ends at the collar.
    # Measured 2026-10-22 across the 23 cached extractions: coverage_height and
    # tongue_height reach 0.53 of length (~145 mm) on shoes the user asked to be
    # low-tops. Stated in mm in every component brief, those numbers made every
    # generated design a mid/high boot regardless of its words -- the single
    # largest reason the designs looked alike. A low-top whose upper rises
    # 145 mm is not unusual, it is a different shoe, so this is an impossibility
    # repair, not a clamp on variance. The tongue may sit slightly proud of the
    # collar, hence its margin.
    for key, margin in (("upper.coverage_height", 0.0),
                        ("counter.ankle_collar_height", 0.0),
                        ("vamp.tongue_height", 0.04)):
        v = p.get(key)
        if isinstance(v, (int, float)) and v > cap + margin:
            note(key, round(v, 4), round(cap + margin, 4),
                 f"a {collar}-top shoe cannot rise to {v:.3f} of length")
            p[key] = round(cap + margin, 4)

    # 3. drop. NOT clamped to a constant -- the smallest edit that removes the
    # impossibility is to lower the forefoot, keeping the measured heel stack.
    heel = p.get("sole.heel_stack_height")
    fore = p.get("sole.forefoot_stack_height")
    if isinstance(heel, (int, float)) and isinstance(fore, (int, float)):
        if fore > heel - DROP_MIN:
            new_fore = max(BOUNDS["sole.forefoot_stack_height"][0],
                           heel - DROP_TYPICAL)
            note("sole.forefoot_stack_height", round(fore, 4), round(new_fore, 4),
                 "forefoot read thicker than the heel: negative drop is not a "
                 "real shoe geometry, and this bias appeared on every asset "
                 "measured. Heel stack kept, forefoot lowered to a typical drop")
            p["sole.forefoot_stack_height"] = new_fore
        p["sole.heel_to_toe_drop"] = round(
            p["sole.heel_stack_height"] - p["sole.forefoot_stack_height"], 4)

    # 4. the collar rise sits above the instep, never below it
    ach = p.get("counter.ankle_collar_height")
    if isinstance(ach, (int, float)) and ach <= 0:
        note("counter.ankle_collar_height", round(ach, 4), None,
             "non-positive collar rise is meaningless; dropped rather than "
             "guessed")
        p.pop("counter.ankle_collar_height", None)

    return p, log


if __name__ == "__main__":
    import sys, json
    src = json.load(open(sys.argv[1], encoding="utf-8"))
    got = src.get("parameters", src)
    fixed, log = repair(got, sys.argv[2] if len(sys.argv) > 2 else "low")
    print(json.dumps({"repairs": log,
                      "parameters": {k: v for k, v in fixed.items()
                                     if isinstance(v, (int, float))}}, indent=2))
