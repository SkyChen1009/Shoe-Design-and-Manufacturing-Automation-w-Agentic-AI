"""
The Lead agent's review of committed images: measured checks, not model opinions.

    python agents/lead/review.py retro          # report problems on one root
    python agents/lead/review.py retro --fix    # ban + drop the bad rows
    python agents/lead/review.py retro --repair # fix, refill, review again (<= 3 rounds)
    python agents/lead/review.py                # every root

Run after every fill. Each check below exists because something got past the
vision model; see lessons.md for the case behind each one.
"""
import csv
import os
import sys
import time

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
import acquire  # noqa: E402
import image_vetting as T  # noqa: E402
from prune import prune  # noqa: E402


CUT_ASPECT = 1.8      # a whole shoe seen from the side or 3/4 is at least
                      # this much wider than tall; a close-up is squarer


def whole_shoe_in_frame(info):
    """L1 (lessons.md): a shoe whose outline reaches the left or right edge of
    the original photo AND is squarer than a whole shoe is a close-up with the
    toe or heel cut off; the missing part's parameters cannot be extracted.
    Edge contact alone is not enough -- a product shot on a full-width colour
    band reaches both edges with the shoe whole (retro/chunky)."""
    edges = info.get("edges_touched") or []
    cut = [e for e in edges if e in ("left", "right")]
    aspect = info.get("outline_aspect") or 99
    if len(edges) == 4:
        return None       # the mask leaked into the background (a whole black
                          # shoe on a shaded backdrop, retro/chic): the outline
                          # says nothing about cropping, so do not judge
    if cut and aspect < CUT_ASPECT:
        return f"cut_off_at_{'+'.join(cut)}(aspect {aspect})"
    return None


PANEL_FILL = 0.88     # shoes measured 0.60-0.76; the grey panel 0.95


def is_a_shoe_shape(info):
    """L2 (lessons.md): an outline that fills almost all of its bounding box is
    a solid rectangle -- a background panel the cutout grabbed instead of the
    shoe (retro poll p2 came out as a grey block)."""
    fill = info.get("outline_fill")
    if fill is not None and fill > PANEL_FILL:
        return f"solid_panel_not_a_shoe(fill {fill})"
    return None


CHECKS = [whole_shoe_in_frame, is_a_shoe_shape]


def one_model_per_root(rows, root=None):
    """L4 (lessons.md): a root's images -- its generic five, or one reading's
    five -- show at most one shoe of any model line (acquire.model_line). The
    first stays; later ones are returned as [(row, [problem])]. Read from the
    titles: nothing is downloaded."""
    seen, dups = {}, []
    for r in rows:
        if root and r["L1"] != root:
            continue
        line = acquire.model_line(r.get("Title"))
        if not line:
            continue
        k = (r["L1"], r.get("Reading") or "", line)
        if k in seen:
            dups.append((r, [f"same_model_line:{line}(also on {seen[k]})"]))
        else:
            seen[k] = r["L2"]
    return dups


def review(root=None, fix=False):
    with open(P.IMAGES_TSV, encoding="utf-8-sig") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fields, rows = rd.fieldnames, list(rd)
    dups = one_model_per_root(rows, root)
    for r, problems in dups:
        print(f"  BAD {r['L1']}/{r['L2']:10} {', '.join(problems)}")
    bad = []
    for r in rows:
        if root and r["L1"] != root:
            continue
        try:
            data, _mime = acquire.fetch(r["Image_URL"])
        except Exception as e:
            print(f"  ?  {r['L1']}/{r['L2']:10} original unreachable ({type(e).__name__}); not judged")
            continue
        _png, info = prune(data, background_uniform=True,
                           expect_shoes=int(r.get("Shoe_Count") or 1))
        problems = [p for p in (c(info) for c in CHECKS) if p]
        mark = "BAD" if problems else "ok "
        print(f"  {mark} {r['L1']}/{r['L2']:10} edges={info.get('edges_touched')} "
              f"aspect={info.get('outline_aspect')}"
              f"  {', '.join(problems)}")
        if problems:
            bad.append((r, problems))
    if fix and (bad or dups):
        with T.image_table_lock("lead.review"):
            # a bad PHOTO is banned for good; a duplicate model is a fine photo
            # on the wrong root, so it is only dropped (the cap keeps it out)
            with open(P.EXCLUSIONS, "a", encoding="utf-8") as f:
                for r, problems in bad:
                    f.write(f"\n# lead review {time.strftime('%Y-%m-%d')} "
                            f"{r['L1']}/{r['L2']}: {', '.join(problems)}\n{r['Image_URL']}\n")
            drop = {r["Image_URL"] for r, _ in bad + dups}
            with open(P.IMAGES_TSV, encoding="utf-8-sig") as f:
                rd = csv.DictReader(f, delimiter="\t")
                fields, rows = rd.fieldnames, list(rd)
            with open(P.IMAGES_TSV, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=fields, delimiter="\t", extrasaction="ignore")
                w.writeheader()
                w.writerows(r for r in rows if r["Image_URL"] not in drop)
        print(f"\nbanned and removed {len(bad)} image(s), dropped {len(dups)} "
              f"duplicate model(s); refill those paths")
    return bad + dups


MAX_REPAIR_ROUNDS = 3


def repair(root):
    """The Lead's loop for one root: review -> ban and drop what fails ->
    refill the emptied generic paths -> review again. A refill can pick
    another bad image (the next candidate may also be a close-up), so one
    pass is not enough; it stops when the review is clean or after
    MAX_REPAIR_ROUNDS. Rows found under a user reading are refilled by
    poll.fill, which runs this same review."""
    with open(P.ONTOLOGY_CSV, encoding="utf-8-sig") as f:
        idx = [i for i, r in enumerate(csv.DictReader(f)) if r["L1"] == root]
    for n in range(1, MAX_REPAIR_ROUNDS + 1):
        print(f"\n-- review round {n} --")
        bad = review(root, fix=True)
        if not bad:
            print("clean")
            if n > 1:                      # something was refilled: score again
                import poll
                poll.score_after_fill(root)
            return True
        T.run(limit=len(idx), start=idx[0])     # done paths are skipped
    print(f"still failing after {MAX_REPAIR_ROUNDS} rounds -- needs a person")
    return False


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if "--repair" in sys.argv and a:
        repair(a[0])
    else:
        review(a[0] if a else None, fix="--fix" in sys.argv)
