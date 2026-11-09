"""
AN OUTSOLE FOR THE DESIGN'S VIEW FROM BELOW (admin, 2026-11-03: Meshy's
outsoles are plain; the outsole is found by a TEXT search on the user's kansei
words + "sneaker outsole" -- never a reverse image search, which would send the
design out -- and the closest one is used).

    python agents/mesh/outsole.py <outsole photo>

A photo found by the search is cut from its background, turned so its length
runs left to right, and measured: a sole seen from below is long and narrow
(SOLE_ASPECT); a side view of a high shoe, a pair or a box is not. The cut-out
goes to the image model as the tread reference for the design's bottom view
(synthesize_image.generate_view), which Meshy then builds the mesh from with
the design's other views (multi-image-to-3D).
"""
import json
import os
import sys

SOLE_ASPECT = (1.8, 5.0)   # a subject this many times as long as wide can be a sole seen from below


def prepare(photo, out_png):
    """Cut the sole out of a photo and turn it lengthwise; writes out_png
    (RGBA). Returns its measures; `usable` False with a reason otherwise."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "translator"))
    from prune import _subject_mask, _dominant_component
    im = Image.open(photo).convert("RGB")
    im.thumbnail((1024, 1024))
    a = np.asarray(im)
    m, n_sig = _dominant_component(_subject_mask(a))
    if m.sum() < 0.02 * m.size:
        return {"usable": False, "reason": "no subject found"}
    # turn the subject's long axis horizontal
    ys, xs = np.nonzero(m)
    _ev, evec = np.linalg.eigh(np.cov(np.vstack([xs, ys])))
    ang = np.degrees(np.arctan2(evec[1, 1], evec[0, 1]))
    rim = Image.fromarray(np.dstack([a, (m * 255).astype(np.uint8)]), "RGBA")
    r = np.asarray(rim.rotate(ang, resample=Image.BICUBIC, expand=True))
    mm = ndimage.binary_fill_holes(r[:, :, 3] > 127)
    ys, xs = np.nonzero(mm)
    r = r[ys.min():ys.max() + 1, xs.min():xs.max() + 1].copy()
    mm = mm[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    H, W = mm.shape
    aspect = W / max(H, 1)
    info = {"usable": SOLE_ASPECT[0] <= aspect <= SOLE_ASPECT[1], "aspect": round(aspect, 2),
            "fill": round(float(mm.sum()) / (H * W), 2), "subjects": n_sig, "size_px": [W, H]}
    if not info["usable"]:
        info["reason"] = (f"the subject is {aspect:.1f} times as long as wide: not a sole "
                          f"seen from below ({SOLE_ASPECT[0]}-{SOLE_ASPECT[1]})")
    # on white: the image model reads a cut-out on white like a product photo
    r[~mm, :3] = 255
    r[:, :, 3] = 255
    Image.fromarray(r, "RGBA").convert("RGB").save(out_png)
    info["png"] = out_png
    return info


if __name__ == "__main__":
    print(json.dumps(prepare(sys.argv[1], os.path.splitext(sys.argv[1])[0] + ".sole.png")))
