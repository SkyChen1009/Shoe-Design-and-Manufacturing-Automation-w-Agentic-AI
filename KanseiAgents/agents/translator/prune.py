"""
Rule 5 — Single-subject pruning, for Meshy image-to-3D.

Image-to-3D reconstruction is only as good as its input framing. A photo where
the shoe occupies 30% of the frame, sits next to a second shoe, or floats in a
lifestyle scene produces a mesh whose proportions are wrong -- and wrong
proportions are worse than no mesh, because the 6-feature extraction downstream
reads real numbers off them.

SCOPE NOTE (2026-08-03). This argument holds for FRAMING, which is geometry the
reconstructor cannot recover: a second shoe in frame, or a shoe swimming in a
wider scene, misleads it about scale. It does NOT hold for CAMERA ANGLE -- Meshy
has been shown in practice to infer depth from a plain side view, so the
three-quarter requirement was dropped in image_vetting.py v2.2. Framing rules
stayed; the view rule went. The two were never the same claim.

So a candidate that already passed rules 1-4 (unique URL, reachable, real
product photo in three-quarter view, perceptually unique) is then PRUNED:

  a. reject if more than one shoe is present, or the shoe is incidental
  b. crop to the shoe's bounding box plus a small margin
  c. matte a near-uniform background to flat white
  d. pad to square and resize, so every asset Meshy sees is framed alike

Layer A (this module) needs only Pillow + numpy, which are already installed.
It handles studio product shots well -- which is what rules 3 and 4 select for
anyway -- because their backgrounds are near-uniform.

Layer B (TRUE alpha cutout) needs `pip install rembg onnxruntime` plus a ~180 MB
U2-Net download. Set PRUNE_ALPHA=1 to use it when available; it is strictly
better for cluttered or textured backgrounds. Without it, `background_uniform`
from the VLM decides whether matting is attempted at all -- we never try to
"remove" a background we cannot actually separate, because a bad matte damages
the mesh more than an honest untouched crop.

NOT handled: brand-logo removal. Detecting a logo is easy (the VLM reports it);
removing one requires inpainting, and a clumsy inpaint leaves artefacts that a
mesh will faithfully reproduce as surface detail. Logo presence is recorded so
those assets can be filtered or hand-cleaned before a 3D pass.

TRIMMING (added 2026-08-03) -- rule 5a becomes REPAIR-THEN-REJECT
A 5-path trace attached a marketing banner, a pair worn on someone's feet, and
a shoe sitting on its box in front of wallpaper. Two observations followed:

  * `multiple_shoes` was the second-largest filter (37 rejections). Most of
    those are ordinary retail photos of a PAIR -- two COMPLETE, unoccluded
    shoes, the best imagery in the corpus.
  * IF the two shoes are separate blobs in the subject mask, cropping to the
    larger yields a legitimate single-subject asset.

So a multi-shoe frame is TRIMMED to its dominant component instead of being
rejected outright.

MEASURED CAVEAT -- this recovers almost nothing under Layer A. Tested on 8 real
pair photos from the reject log: **7 of 8 give ONE connected component**, at
every opening kernel from 3x3 to 13x13. Retail pair shots place the shoes
touching or overlapping, and the soft contact shadow bridges them, so there is
no thin neck to open away. Under Layer A, `expect_shoes >= 2` therefore almost
always ends at `shoes_not_separable`. The machinery is kept because it is
correct and becomes effective the moment Layer B (rembg) supplies a real alpha
mask, where the shadow is not part of the subject at all.

What trimming can NEVER do, regardless of segmentation quality:

  * WORN shoes cannot be repaired. Cropping reaches the frame, not the
    geometry -- the part of the shoe behind a trouser hem or a sock is simply
    not in the pixels, and a mesh built from it is invented, not reconstructed.
    `has_human` therefore rejects upstream, before prune is ever called.
  * A shoe touching a large object (its box) is one component with that object.
    The scene guard below catches that case instead.
"""
import os
import io
import numpy as np
from PIL import Image
from scipy import ndimage

MARGIN = 0.06          # fraction of the bbox added on each side
OUT_SIZE = 1024        # Meshy prefers a square, generously sized subject
BG_TOL = 18            # per-channel tolerance when judging "same as border"
EDGE_PCT = 96          # gradient percentile counted as a subject contour
EDGE_MIN = 12          # floor, so a featureless image cannot promote noise
WHITE_BG = 244         # border at least this bright per channel = already white
                       # -> matting onto white is a no-op that can only erase
                       # white parts of the shoe, so it is skipped entirely
MIN_SUBJECT_FRAC = 0.10   # a subject smaller than this is not a product shot
SCENE_FRAC = 0.60      # above this the mask has swallowed the whole SCENE, not
                       # a subject: nothing was isolated, so there is nothing to
                       # frame. The `serious` reject of the v2 trace (a shoe on
                       # its box against wallpaper) measured 0.788 here.
COMPONENT_MIN_REL = 0.25  # a blob counts as a real second subject only at >=25%
                          # of the largest; below that it is shadow or speckle
USE_ALPHA = os.environ.get("PRUNE_ALPHA") == "1"


def _alpha_cutout(im):
    """Layer B — real segmentation. Returns RGBA or None if unavailable."""
    if not USE_ALPHA:
        return None
    try:
        from rembg import remove
        return remove(im.convert("RGBA"))
    except Exception:
        return None


def _border_colour(a):
    """Modal colour of a 4-px frame around the edge."""
    edges = np.concatenate([
        a[:4].reshape(-1, 3), a[-4:].reshape(-1, 3),
        a[:, :4].reshape(-1, 3), a[:, -4:].reshape(-1, 3),
    ])
    return np.median(edges, axis=0)


def _subject_mask(a):
    """True where the pixel belongs to the subject.

    COLOUR ALONE IS NOT ENOUGH, and assuming it was destroyed real assets.
    A white shoe photographed on a white background differs from the border
    colour by almost nothing, so a pure colour test marks the shoe as
    background — and the matte then paints it white and it vanishes. Observed
    on `airy/effortless`, where the whole upper disappeared and only the gum
    sole survived.

    A white shoe is still perfectly visible to a human because of its CONTOURS:
    seams, panel edges, shading, the shadow under the sole. So the mask is
    colour-difference OR local gradient, closed and hole-filled to turn an
    outline into a solid region.
    """
    bg = _border_colour(a)
    diff = (np.abs(a.astype(np.int16) - bg.astype(np.int16)) > BG_TOL).any(axis=2)

    g = a.mean(axis=2).astype(np.float32)
    gx = ndimage.sobel(g, axis=1)
    gy = ndimage.sobel(g, axis=0)
    mag = np.hypot(gx, gy)
    # adaptive: a clean studio background is almost gradient-free, so a high
    # percentile still sits low and the subject outline clears it comfortably
    edge = mag > max(EDGE_MIN, np.percentile(mag, EDGE_PCT))

    m = diff | edge
    m = ndimage.binary_closing(m, np.ones((7, 7)))   # join the outline up
    m = ndimage.binary_fill_holes(m)                 # outline -> solid body
    return m


def _dominant_component(mask):
    """Split the mask into blobs and keep the biggest one.

    Returns (component_mask, n_significant). A pair of shoes on white gives 2
    significant blobs and we keep one; a single shoe gives 1 and this is a
    no-op. Opening first, or JPEG speckle around the subject fragments it into
    hundreds of blobs and the "largest" becomes meaningless.
    """
    clean = ndimage.binary_opening(mask, structure=np.ones((3, 3)))
    if not clean.any():
        clean = mask                      # opening ate a thin subject; keep raw
    lab, n = ndimage.label(clean)
    if n <= 1:
        return clean, max(n, 1)
    sizes = ndimage.sum(clean, lab, range(1, n + 1))
    biggest = int(sizes.argmax()) + 1
    n_significant = int((sizes >= sizes.max() * COMPONENT_MIN_REL).sum())
    return lab == biggest, n_significant


def prune(image_bytes, background_uniform=True, expect_shoes=1):
    """
    Returns (png_bytes, info) or (None, info) when the image should be rejected.

    `background_uniform` comes from the VLM. When it is False we still crop, but
    we do NOT matte -- a threshold matte on a textured background eats parts of
    the shoe, and a shoe with a bite taken out of it reconstructs as a shoe with
    a bite taken out of it.

    `expect_shoes` is the VLM's shoe COUNT. At >= 2 the mask is trimmed to its
    dominant blob when the shoes separate. When they do not -- they touch or
    overlap, giving one silhouette -- the frame is kept anyway and flagged
    `fused=True`. The count stopped gating in v2.3; see
    image_vetting.SINGLE_SHOE_REQUIRED for the reasoning and the consequence.
    """
    info = {"pruned": False, "reason": None, "subject_frac": None, "alpha": False,
            "trimmed": False, "fused": False, "n_components": None,
            "expect_shoes": expect_shoes, "white_bg": False, "matted": False}
    try:
        im = Image.open(io.BytesIO(image_bytes))
        # TRANSPARENCY MUST BE COMPOSITED, NOT CONVERTED. `RGBA.convert("RGB")`
        # discards the alpha channel and leaves transparent pixels at whatever
        # RGB they carried -- which for most cut-out product PNGs is BLACK. That
        # turned a white-background retailer PNG into a black field, wrecked the
        # border-colour estimate, and printed a black rectangle into the asset
        # (observed on the v2.2 `responsive` attachment). Compositing onto white
        # is also exactly the background this module produces anyway.
        if im.mode in ("RGBA", "LA") or (im.mode == "P"
                                          and "transparency" in im.info):
            rgba = im.convert("RGBA")
            flat = Image.new("RGB", rgba.size, (255, 255, 255))
            flat.paste(rgba, mask=rgba.split()[3])
            im = flat
            info["had_alpha"] = True
        else:
            im = im.convert("RGB")
    except Exception as e:
        info["reason"] = f"decode_failed:{type(e).__name__}"
        return None, info

    cut = _alpha_cutout(im)
    if cut is not None:
        info["alpha"] = True
        alpha = np.array(cut)[:, :, 3]
        mask = alpha > 12
        base = cut
    else:
        base = im.convert("RGB")
        a = np.array(base)
        info["white_bg"] = bool((_border_colour(a) >= WHITE_BG).all())
        mask = _subject_mask(a)

    if not mask.any():
        info["reason"] = "no_subject_found"
        return None, info

    # SCENE GUARD, before anything else. Measured on the FULL mask: if the
    # subject mask covers most of the frame, the border colour was not a
    # background at all and nothing has been isolated. Cropping such a mask
    # returns the whole photograph with a margin -- the box, the wallpaper and
    # the floor included -- which is exactly the asset the v2 trace produced.
    scene_frac = float(mask.mean())
    if scene_frac > SCENE_FRAC:
        info["subject_frac"] = round(scene_frac, 4)
        info["reason"] = f"mask_covers_scene:{scene_frac:.2f}"
        return None, info

    # TRIM: keep the dominant blob. Under Layer A this is usually a no-op (a
    # touching pair is one blob -- see the module docstring); under Layer B it
    # is what turns a pair into a single-subject asset instead of a rejection.
    full_mask = mask
    mask, n_comp = _dominant_component(mask)
    info["n_components"] = n_comp
    info["trimmed"] = n_comp > 1
    if not mask.any():
        info["reason"] = "no_subject_found"
        return None, info

    if expect_shoes >= 2 and n_comp < 2:
        # The model saw two shoes but the pixels give one silhouette -- they touch
        # or overlap, so no crop yields ONE shoe.
        #
        # v2.3: this is RECORDED, NOT REJECTED. The count no longer gates
        # (image_vetting.SINGLE_SHOE_REQUIRED), so a fused pair is kept and framed
        # as it is. `fused` rides along on the row so the scored set can still be
        # filtered later without re-running anything.
        info["fused"] = True

    frac = float(mask.mean())
    info["subject_frac"] = round(frac, 4)
    if frac < MIN_SUBJECT_FRAC:
        info["reason"] = "subject_too_small"     # shoe is incidental in the frame
        return None, info

    ys, xs = np.where(mask)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    h, w = mask.shape
    # Which frame edges the shoe's own outline reaches. Measured, not asked: a
    # vision model called a heel close-up "whole shoe in frame" (retro/vintage,
    # 2026-10-28). Left/right contact means the toe or heel is cut off.
    # The mask's closing step erodes ~3 px at the frame, hence the tolerance.
    tx, ty = max(4, int(w * 0.005)), max(4, int(h * 0.005))
    info["edges_touched"] = [e for e, hit in (("left", x0 <= tx), ("right", x1 >= w - 1 - tx),
                                              ("top", y0 <= ty), ("bottom", y1 >= h - 1 - ty)) if hit]
    info["outline_aspect"] = round((x1 - x0 + 1) / max(1, y1 - y0 + 1), 2)
    # share of its own bounding box the outline fills: a shoe is ~0.6-0.75,
    # a solid background panel the mask grabbed instead is ~0.95 (lesson L2)
    info["outline_fill"] = round(float(mask.sum()) / ((x1 - x0 + 1) * (y1 - y0 + 1)), 2)
    my, mx = int((y1 - y0) * MARGIN) + 2, int((x1 - x0) * MARGIN) + 2
    y0, y1 = max(0, y0 - my), min(h, y1 + my + 1)
    x0, x1 = max(0, x0 - mx), min(w, x1 + mx + 1)

    crop = base.crop((int(x0), int(y0), int(x1), int(y1)))

    # The kept component, in crop coordinates. Dilated because the opening in
    # _dominant_component erodes the silhouette by a pixel or two, and matting
    # with an eroded mask shaves a rim off the shoe -- the same "bite" damage
    # this module exists to avoid.
    keep = ndimage.binary_dilation(mask[int(y0):int(y1), int(x0):int(x1)],
                                   iterations=2)

    # flatten onto white: alpha cutouts always, threshold mattes only when the
    # VLM said the background really is uniform
    if info["alpha"]:
        flat = Image.new("RGB", crop.size, (255, 255, 255))
        flat.paste(crop, mask=crop.split()[3])
        crop = flat
    elif background_uniform and not info["white_bg"]:
        ca = np.array(crop)
        # matte against the KEPT COMPONENT, not a freshly thresholded mask. A
        # second shoe reaching into this bounding box is background as far as
        # this asset is concerned, and re-thresholding would keep it
        ca[~keep] = 255
        crop = Image.fromarray(ca)
        info["matted"] = True
    elif info["white_bg"]:
        # SECOND SAFEGUARD. The background is already white, so painting
        # non-subject pixels white changes nothing about the background — the
        # only thing it can do is erase white parts of the SHOE if the mask
        # under-covers them. Skip it: a plain crop is strictly safer and looks
        # identical. Every mask is imperfect; this makes the imperfection
        # harmless in the most common case in the whole corpus.
        info["matted"] = False
    elif info["trimmed"]:
        # textured background: we do NOT claim to remove it (a threshold matte
        # would eat the shoe). But the OTHER shoe still has to go, or trimming
        # achieved nothing -- so erase only what the discarded components cover
        ca = np.array(crop)
        others = ndimage.binary_dilation(
            full_mask[int(y0):int(y1), int(x0):int(x1)] & ~keep, iterations=2)
        ca[others] = 255
        crop = Image.fromarray(ca)

    # pad to square so every Meshy input has identical framing
    side = max(crop.size)
    canvas = Image.new("RGB", (side, side), (255, 255, 255))
    canvas.paste(crop, ((side - crop.size[0]) // 2, (side - crop.size[1]) // 2))
    canvas = canvas.resize((OUT_SIZE, OUT_SIZE), Image.LANCZOS)

    buf = io.BytesIO()
    canvas.save(buf, "PNG", optimize=True)
    info["pruned"] = True
    return buf.getvalue(), info


if __name__ == "__main__":
    import sys
    src = sys.argv[1]
    data = open(src, "rb").read()
    out, info = prune(data)
    print(info)
    if out:
        dst = os.path.splitext(src)[0] + ".pruned.png"
        open(dst, "wb").write(out)
        print("wrote", dst)
