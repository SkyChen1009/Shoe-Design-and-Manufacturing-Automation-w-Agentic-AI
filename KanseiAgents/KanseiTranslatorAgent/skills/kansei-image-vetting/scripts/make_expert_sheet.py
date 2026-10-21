"""
Build the 20% expert annotation sheet (80/20 split).

The point of the 20% is NOT to annotate a fifth of the corpus for its own sake.
It is to make the other 80% trustworthy, which needs three things the VLM
cannot supply about itself:

  1. a CEILING  -- how well do two humans agree with each other on this word?
                   The VLM cannot be held to a standard humans do not meet.
  2. a BIAS     -- does the VLM sit systematically high or low on an axis?
                   Correctable with a per-axis offset once measured.
  3. a PER-WORD verdict -- which words are reliably scorable from a photo at
                   all, and which should be dropped from the scored set.

Two sampling consequences follow, and both are easy to get wrong:

  * DOUBLE-RATE AN OVERLAP. Human-human agreement is uncomputable with one
    rater per image. A slice of the sample (OVERLAP_FRAC) is emitted twice, for
    two different annotators. Without it you can measure VLM-vs-human but have
    no idea whether that number is good.

  * DEPTH BEATS BREADTH. Spread 20% evenly over 20 axes and each axis gets ~20
    images -- too thin for a stable reliability estimate. So the sheet is built
    in two parts: a DEEP subset of a few axes (enough per axis to actually
    compute agreement) plus a THIN spot-audit spread over the rest (enough to
    catch a badly broken axis, not to characterise it).

Scale must match sd_score.py exactly (7 points, -3..+3, same anchor wording) or
the two rating sets cannot be compared at all.

Run:  python make_expert_sheet.py [--deep-axes 6] [--out ../../../kansei_expert_sheet.csv]
"""
import os
import csv
import random
import argparse
from collections import defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)

# Shared data root: walk up to the `.kansei_root` marker, so this file does not
# care how deeply its agent folder nests it.
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p

SAMPLE_FRAC = 0.20        # the 20%
OVERLAP_FRAC = 0.30       # of the sample, double-rated for human-human agreement
DEEP_PER_AXIS = 40        # images per deep axis -- enough for a stable ICC
SEED = 20260730

HEADER = [
    "annotator_id", "row_id", "image_url", "asset_file",
    "L1", "L2", "L3", "axis_negative", "axis_positive",
    # ── expert fills these in ────────────────────────────────────────────
    "sd_score_-3_to_+3",
    "L1_visible_yes_no_na", "L2_visible_yes_no_na", "L3_visible_yes_no_na",
    "unusable_image", "comment",
]


def load_axes():
    ax = {}
    with open(os.path.join(ROOT_DIR, "kansei_L1_final.csv"), encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            p, n = r["Positive"].lower(), (r.get("Opposite") or "").lower()
            ax[p] = (n or f"not {p}", p)    # unipolar when the root has no antonym
            if n:
                ax[n] = (p, n)
    return ax


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deep-axes", type=int, default=6)
    ap.add_argument("--out", default=os.path.join(ROOT_DIR, "kansei_expert_sheet.csv"))
    a = ap.parse_args()

    tsv = os.path.join(ROOT_DIR, "kansei_target_images.tsv")
    rows = list(csv.DictReader(open(tsv, encoding="utf-8-sig"), delimiter="\t"))
    if not rows:
        raise SystemExit("no images in kansei_target_images.tsv -- run image_vetting.py first")

    axes = load_axes()
    by_axis = defaultdict(list)
    for i, r in enumerate(rows):
        r["_id"] = f"IMG{i:05d}"
        by_axis[r["L1"]].append(r)

    rng = random.Random(SEED)
    target = max(1, round(len(rows) * SAMPLE_FRAC))

    # deep: the axes with the most images, so agreement is computable somewhere
    ranked = sorted(by_axis, key=lambda k: -len(by_axis[k]))
    deep_axes = ranked[:a.deep_axes]

    sample, seen = [], set()
    for ax_name in deep_axes:
        pool = by_axis[ax_name][:]
        rng.shuffle(pool)
        for r in pool[:DEEP_PER_AXIS]:
            if r["_id"] not in seen:
                sample.append((r, "deep"))
                seen.add(r["_id"])

    thin_pool = [r for k in by_axis if k not in deep_axes for r in by_axis[k]]
    rng.shuffle(thin_pool)
    for r in thin_pool:
        if len(sample) >= target:
            break
        if r["_id"] not in seen:
            sample.append((r, "thin"))
            seen.add(r["_id"])

    rng.shuffle(sample)
    n_overlap = round(len(sample) * OVERLAP_FRAC)
    overlap = set(r["_id"] for r, _ in sample[:n_overlap])

    out_rows = []
    for r, stratum in sample:
        ax = axes.get(r["L1"], ("(unspecified)", r["L1"]))
        base = {
            "row_id": r["_id"], "image_url": r["Image_URL"],
            "asset_file": r.get("Asset", ""),
            "L1": r["L1"], "L2": r["L2"], "L3": r["L3"],
            "axis_negative": ax[0], "axis_positive": ax[1],
            "sd_score_-3_to_+3": "", "L1_visible_yes_no_na": "",
            "L2_visible_yes_no_na": "", "L3_visible_yes_no_na": "",
            "unusable_image": "", "comment": "",
        }
        out_rows.append(dict(base, annotator_id="A"))
        if r["_id"] in overlap:
            out_rows.append(dict(base, annotator_id="B"))

    out_rows.sort(key=lambda x: (x["annotator_id"], x["row_id"]))
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        w.writerows(out_rows)

    # a second file with the instrument, so annotators rate the same thing
    guide = os.path.splitext(a.out)[0] + "_INSTRUCTIONS.txt"
    with open(guide, "w", encoding="utf-8") as f:
        f.write(INSTRUCTIONS)

    print(f"corpus            : {len(rows)} images")
    print(f"sampled (20%)     : {len(sample)}  "
          f"[deep {sum(1 for _, s in sample if s == 'deep')} across {len(deep_axes)} axes"
          f" / thin {sum(1 for _, s in sample if s == 'thin')}]")
    print(f"double-rated      : {n_overlap} images -> {len(out_rows)} total rating tasks")
    print(f"deep axes         : {', '.join(deep_axes)}")
    print(f"wrote             : {a.out}")
    print(f"                    {guide}")


INSTRUCTIONS = """KANSEI IMAGE ANNOTATION — INSTRUCTIONS
=======================================

You will rate sneaker photographs. Judge ONLY what the photograph shows —
proportions, silhouette, volume, sole thickness, materials as they appear.
Do not rate from brand knowledge or from what you assume the shoe is like to
wear.

Fill in one row at a time. Do not look at other annotators' sheets.

1. sd_score_-3_to_+3
   Rate the shoe on the bipolar scale given in your row
   (axis_negative <-> axis_positive), using SEVEN points:

       -3  strongly [axis_negative]
       -2  [axis_negative]
       -1  slightly [axis_negative]
        0  neither / balanced
       +1  slightly [axis_positive]
       +2  [axis_positive]
       +3  strongly [axis_positive]

   Use the whole scale. If you find yourself giving 0 to most images, you are
   probably being too cautious.

2. L1_visible / L2_visible / L3_visible
   For each word in your row, does the shoe VISIBLY show that quality?

       yes  clearly visible in the photo
       no   clearly not true of this shoe
       n/a  the word is about function or wearing experience and cannot be
            judged from a photograph (breathable, durable, all-day,
            slip-resistant, ...)

   "n/a" is a real and useful answer. Do not guess.
   Leave blank if the row has no L3 word.

3. unusable_image
   Put "y" if the photo is broken, shows more than one shoe, or the shoe is
   too small/obscured to judge. Then leave the ratings blank.

4. comment
   Optional, short. Most useful when you disagree with the path or found the
   call difficult.

WHY THE SAME IMAGE APPEARS TWICE FOR DIFFERENT ANNOTATORS
Some images are deliberately rated by two people. This measures how much two
experts agree with each other, which sets the standard the automatic scorer is
held to. Please do not coordinate on those.
"""


if __name__ == "__main__":
    main()
