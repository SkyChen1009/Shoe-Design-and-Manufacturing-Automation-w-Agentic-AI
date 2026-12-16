"""S1 alignment and the three evaluation images of one design (spec §4).

    python align.py [<design>]        default: the pilot

Side view: the camera is turned (yaw) and the picture scaled and slid (a 2D
similarity, which an orthographic camera reproduces exactly) until the
mesh's silhouette best covers the design image's foreground, by IoU. The
search renders flat silhouettes at SEARCH_RES every YAW_COARSE degrees, then
every YAW_FINE degrees around the best; the final view is rendered at RES
and its IoU measured again at full size. IoU < IOU_STOP is reported for Sky
(CP3) rather than silently accepted.

Three-quarter view: AZ_34 degrees from the side view toward the toe, at
ELEV_34, framed to the same size as the side view.

Writes results/part_ablation/<design>/
  side/      i2d.png i2d_fg.png        the design image and its foreground
             r_side.png r_side_fg.png   EEVEE, aligned
             r_side_wb.png              Workbench, same camera (pilot, CP4)
             align.json align_overlay.png
  threequarter/  r_34.png r_34_fg.png (r_34_wb.png for the pilot)
"""
import json
import os
import shutil
import sys
import tempfile

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage

import config as C
import render as R


# ── masks of the design image ──────────────────────────────────────────
def design_fg(path, white=C.BG_WHITE, largest=True):
    """Foreground of a product shot on white: the near-white region connected
    to the border is background; enclosed white (laces, lining) stays shoe."""
    a = np.asarray(Image.open(path).convert("RGB"))
    near = (a >= white).all(-1)
    lab, _n = ndimage.label(near)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    bg = np.isin(lab, edge[edge > 0])
    fg = ndimage.binary_fill_holes(~bg)
    fg = ndimage.binary_opening(fg, iterations=2)
    lab, n = ndimage.label(fg)
    if n > 1 and largest:                             # keep the shoe, drop specks
        sizes = ndimage.sum(fg, lab, range(1, n + 1))
        fg = lab == (1 + int(np.argmax(sizes)))
    return fg


def alpha_fg(png):
    return np.asarray(Image.open(png).convert("RGBA"))[..., 3] > 127


def on_white(png):
    im = Image.open(png).convert("RGBA")
    bg = Image.new("RGB", im.size, "white")
    bg.paste(im, mask=im.split()[3])
    return bg


def save_mask(m, path):
    Image.fromarray((m * 255).astype(np.uint8)).save(path)


# ── 2D similarity fit ──────────────────────────────────────────────────
def iou(a, b):
    u = np.logical_or(a, b).sum()
    return float(np.logical_and(a, b).sum() / u) if u else 0.0


def warp(m, s, tx, ty, n):
    M = np.float32([[s, 0, tx], [0, s, ty]])
    return cv2.warpAffine(m.astype(np.uint8), M, (n, n), flags=cv2.INTER_NEAREST) > 0


def fit(sil, target):
    """(iou, s, tx, ty): sil warped by s*p + t best covers target."""
    n = target.shape[0]
    ys, xs = np.nonzero(sil)
    yt, xt = np.nonzero(target)
    if len(xs) == 0:
        return 0.0, 1.0, 0.0, 0.0
    s = float(np.sqrt(len(xt) / len(xs)))
    tx, ty = xt.mean() - s * xs.mean(), yt.mean() - s * ys.mean()
    best = (iou(warp(sil, s, tx, ty, n), target), s, tx, ty)
    for step_s, step_t in ((0.02, 4.0), (0.01, 2.0), (0.004, 1.0), (0.002, 0.5)):
        moved = True
        while moved:
            moved = False
            _b, s, tx, ty = best
            for ds, dx, dy in ((step_s, 0, 0), (-step_s, 0, 0), (0, step_t, 0),
                               (0, -step_t, 0), (0, 0, step_t), (0, 0, -step_t)):
                c = (s + ds, tx + dx, ty + dy)
                v = iou(warp(sil, *c, n), target)
                if v > best[0] + 1e-6:
                    best, moved = (v,) + c, True
    return best


def camera(s, tx, ty, n):
    """The renderer's (scale, du, dv) for pixel' = s*pixel + t on an n-px base view."""
    return {"scale": s, "du": ((1 - s) / 2 - tx / n) / s, "dv": -((1 - s) / 2 - ty / n) / s}


def search(mesh, target, yaws, work):
    n = target.shape[0]
    jobs = [{"out": os.path.join(work, f"sil_{k:04d}.png"), "az": float(az),
             "engine": "SIL", "res": n} for k, az in enumerate(yaws)]
    R.run(mesh, jobs)
    res = []
    for j in jobs:
        res.append((fit(alpha_fg(j["out"]), target), j["az"]))
        os.remove(j["out"])
    return sorted(res, key=lambda r: -r[0][0])


# ── one design ─────────────────────────────────────────────────────────
def run(design):
    mesh = C.mesh_glb(design)
    side, tq = C.out_dir(design, "side"), C.out_dir(design, "threequarter")
    pilot = design == C.PILOT

    # I_2D: the design image itself, and its foreground. Cut from design.png,
    # not .pruned.png: pruning re-frames the shoe (pilot: 24 px lower), so its
    # mask would not lie on the image it describes (CP2, 2026-12-08)
    fg2d = design_fg(C.design_png(design))
    Image.open(C.design_png(design)).convert("RGB").save(os.path.join(side, "i2d.png"))
    save_mask(fg2d, os.path.join(side, "i2d_fg.png"))
    n = C.SEARCH_RES
    target = np.asarray(Image.fromarray(fg2d.astype(np.uint8) * 255)
                        .resize((n, n), Image.BILINEAR)) > 127

    work = tempfile.mkdtemp(prefix="align_")
    try:
        coarse = search(mesh, target, np.arange(0, 360, C.YAW_COARSE), work)
        az0 = coarse[0][1]
        fine = search(mesh, target, az0 + np.arange(-C.YAW_COARSE, C.YAW_COARSE + 1e-9,
                                                    C.YAW_FINE), work)
        (iou_s, s, tx, ty), az = fine[0]
        cam = camera(s, tx, ty, n)

        # final side views at full size, same camera
        jobs = [{"out": os.path.join(work, "sil.png"), "az": az, "engine": "SIL", "res": C.RES, **cam},
                {"out": os.path.join(side, "r_side.raw.png"), "az": az, "engine": "EEVEE",
                 "res": C.RES, **cam}]
        if pilot:
            jobs.append({"out": os.path.join(side, "r_side_wb.raw.png"), "az": az,
                         "engine": "WORKBENCH", "res": C.RES, **cam})
        # three-quarter: toward the toe, framed like the side view
        az34 = az - C.AZ_34 if _toe_left(fg2d) else az + C.AZ_34
        jobs.append({"out": os.path.join(work, "sil34.png"), "az": az34, "elev": C.ELEV_34,
                     "engine": "SIL", "res": n})
        R.run(mesh, jobs)
        sil_full = alpha_fg(jobs[0]["out"])
        iou_full = iou(sil_full, fg2d)

        sil34 = alpha_fg(os.path.join(work, "sil34.png"))
        s34, tx34, ty34 = _frame_like(sil34, target)
        cam34 = camera(s34, tx34, ty34, n)
        jobs34 = [{"out": os.path.join(tq, "r_34.raw.png"), "az": az34, "elev": C.ELEV_34,
                   "engine": "EEVEE", "res": C.RES, **cam34}]
        if pilot:
            jobs34.append({"out": os.path.join(tq, "r_34_wb.raw.png"), "az": az34,
                           "elev": C.ELEV_34, "engine": "WORKBENCH", "res": C.RES, **cam34})
        R.run(mesh, jobs34)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    for d, stem in ((side, "r_side"), (side, "r_side_wb"), (tq, "r_34"), (tq, "r_34_wb")):
        raw = os.path.join(d, stem + ".raw.png")
        if os.path.exists(raw):
            on_white(raw).save(os.path.join(d, stem + ".png"))
            save_mask(alpha_fg(raw), os.path.join(d, stem + "_fg.png"))
            os.remove(raw)

    rep = {"design": design, "yaw_side": az, "iou_search": round(iou_s, 4),
           "iou_full": round(iou_full, 4), "stop": iou_full < C.IOU_STOP,
           "iou_stop": C.IOU_STOP, "camera_side": cam, "yaw_34": az34, "elev_34": C.ELEV_34,
           "camera_34": cam34, "coarse_top": [(round(r[0][0], 4), r[1]) for r in coarse[:5]]}
    with open(os.path.join(side, "align.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2)
    _overlay(os.path.join(side, "i2d.png"), fg2d, sil_full, iou_full,
             os.path.join(side, "align_overlay.png"))
    return rep


def _toe_left(fg):
    """The toe is the low, long end: compare the silhouette's height in the
    left and right fifths."""
    cols = np.nonzero(fg.any(0))[0]
    w = cols[-1] - cols[0]
    h = lambda c0, c1: fg[:, c0:c1].any(1).sum()  # noqa: E731
    return h(cols[0], cols[0] + w // 5) < h(cols[-1] - w // 5, cols[-1])


def _frame_like(sil, target):
    """s, t putting `sil`'s bounding box at the size and centre of target's."""
    def box(m):
        ys, xs = np.nonzero(m)
        return xs.min(), xs.max(), ys.min(), ys.max()
    x0, x1, y0, y1 = box(sil)
    X0, X1, Y0, Y1 = box(target)
    s = max(X1 - X0, Y1 - Y0) / max(x1 - x0, y1 - y0)
    return s, (X0 + X1) / 2 - s * (x0 + x1) / 2, (Y0 + Y1) / 2 - s * (y0 + y1) / 2


def _overlay(img, a, b, v, out):
    """Design image; green = design only, magenta = render only, outline both."""
    im = np.asarray(Image.open(img).convert("RGB")).astype(np.float32)
    col = im.copy()
    col[a & ~b] = 0.4 * im[a & ~b] + 0.6 * np.array([0, 200, 0])
    col[b & ~a] = 0.4 * im[b & ~a] + 0.6 * np.array([230, 0, 200])
    o = Image.fromarray(col.astype(np.uint8))
    cv = np.asarray(o).copy()
    for m, c in ((a, (0, 160, 0)), (b, (200, 0, 180))):
        cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(cv, cs, -1, c, 2)
    cv2.putText(cv, f"IoU {v:.3f}  green=design only  magenta=3D only", (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
    Image.fromarray(cv).save(out)


if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else C.PILOT
    print(json.dumps(run(d), indent=2))
