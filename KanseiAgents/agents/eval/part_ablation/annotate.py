"""Part polygons drawn by hand along the visible seams (benchmark round, 2026-12-08).

    python annotate.py grid [<design>]       grid sheets to read coordinates off
    python annotate.py build [<design>]      polygons.json -> masks_polygon/<image>/*.png

Sky chose (2026-12-08) to have Claude annotate the parts by their seams after the
automatic point prompts failed on the single-colour minimal and sporty shoes.
Every image (i2d, r_side, r_34) is annotated on its own, so each mask follows
that image's own seams (the mesh does not put the seams exactly where the
design image has them).

polygons.json, per design and image: an ordered list of [label, [[x, y], ...]]
in 1024-px image coordinates. Labels are painted in list order, later over
earlier, then clipped to the foreground: draw the big panels first and the
small pieces over them. Label "laces" is never filled (spec: unassigned).
Part definitions follow agents/mesh/parts.py: upper = quarters (side panels,
with anything printed on them), vamp = vamp + tongue, toe_box = toe cap / toe
area, counter = heel counter + collar, eyelet = eyelet stay, sole = midsole +
outsole.
"""
import json
import os
import sys

import cv2
import numpy as np
from PIL import Image

import config as C

POLYS = os.path.join(C.HERE, "polygons.json")
IMAGES = {"i2d": ("side/i2d.png", "side/i2d_fg.png"),
          "r_side": ("side/r_side.png", "side/r_side_fg.png"),
          "r_34": ("threequarter/r_34.png", "threequarter/r_34_fg.png")}
LABELS = C.PARTS + ("laces",)
COLOURS = {"upper": (230, 25, 75), "vamp": (60, 180, 75), "toe_box": (255, 225, 25),
           "counter": (0, 130, 200), "eyelet": (245, 130, 48), "sole": (145, 30, 180),
           "laces": (90, 90, 90)}


def load(design, name):
    ip, fp = IMAGES[name]
    base = os.path.join(C.RESULTS, design)
    img = np.asarray(Image.open(os.path.join(base, ip)).convert("RGB"))
    fg = np.asarray(Image.open(os.path.join(base, fp)).convert("L")) > 127
    return img, fg


def grid(design):
    """Each image with a labelled 32-px grid, cropped to the shoe and upscaled."""
    out = C.out_dir(design, "annot")
    for name in IMAGES:
        img, fg = load(design, name)
        ys, xs = np.nonzero(fg)
        x0, x1 = max(0, xs.min() - 20) // 32 * 32, min(1024, xs.max() + 52) // 32 * 32
        y0, y1 = max(0, ys.min() - 20) // 32 * 32, min(1024, ys.max() + 52) // 32 * 32
        g = img.copy()
        for x in range(x0, min(x1 + 1, 1024), 32):
            g[:, x] = (0, 160, 255) if x % 128 == 0 else (150, 200, 255)
        for y in range(y0, min(y1 + 1, 1024), 32):
            g[y, :] = (0, 160, 255) if y % 128 == 0 else (150, 200, 255)
        crop = g[y0:y1, x0:x1]
        s = 1600 / max(crop.shape[:2])
        big = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
        for x in range(x0, x1, 64):
            cv2.putText(big, str(x), (int((x - x0) * s) + 2, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        (200, 0, 0), 1)
        for y in range(y0, y1, 64):
            cv2.putText(big, str(y), (2, int((y - y0) * s) - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        (200, 0, 0), 1)
        Image.fromarray(big).save(os.path.join(out, f"grid_{name}.png"))


def zoom(design, name, x0, y0, x1, y1, out=None):
    """A crop with local contrast raised (seams on white leather), a 16-px grid
    and every 32 px labelled in image coordinates."""
    img, _fg = load(design, name)
    lab = cv2.cvtColor(img, cv2.COLOR_RGB2LAB)
    lab[..., 0] = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(16, 16)).apply(lab[..., 0])
    g = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
    crop = g[y0:y1, x0:x1]
    s = 1500 / max(crop.shape[:2])
    big = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    for x in range((x0 + 15) // 16 * 16, x1, 16):
        X = int((x - x0) * s)
        big[:, X] = (0, 160, 255) if x % 64 == 0 else (170, 210, 255)
        if x % 32 == 0:
            cv2.putText(big, str(x), (X + 2, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 0, 0), 1)
    for y in range((y0 + 15) // 16 * 16, y1, 16):
        Y = int((y - y0) * s)
        big[Y, :] = (0, 160, 255) if y % 64 == 0 else (170, 210, 255)
        if y % 32 == 0:
            cv2.putText(big, str(y), (2, Y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 0, 0), 1)
    out = out or os.path.join(C.out_dir(design, "annot"), f"zoom_{name}_{x0}_{y0}.png")
    Image.fromarray(big).save(out)
    return out


def rasterise(polys, fg):
    """Label map: -2 background, -1 unassigned, 0..5 parts, 6 laces."""
    L = np.full(fg.shape, -1, np.int8)
    for lab, pts in polys:
        m = np.zeros(fg.shape, np.uint8)
        cv2.fillPoly(m, [np.round(np.array(pts, np.float32)).astype(np.int32)], 1)
        L[m > 0] = LABELS.index(lab)
    L[~fg] = -2
    return L


def build(design):
    with open(POLYS, encoding="utf-8") as f:
        allp = json.load(f)
    rep = {"design": design, "method": "hand polygons along seams (Claude, 2026-12-08)",
           "images": {}}
    for name in IMAGES:
        polys = allp.get(design, {}).get(name)
        if not polys:
            continue
        img, fg = load(design, name)
        L = rasterise(polys, fg)
        d = C.out_dir(design, "masks_polygon", name)
        info = {}
        for i, p in enumerate(C.PARTS):
            m = L == i
            Image.fromarray((m * 255).astype(np.uint8)).save(os.path.join(d, p + ".png"))
            info[p] = {"method": "polygon", "area": round(float(m.sum() / fg.sum()), 4)}
        lace = L == 6
        un = L == -1
        Image.fromarray((lace * 255).astype(np.uint8)).save(os.path.join(d, "laces.png"))
        Image.fromarray((un * 255).astype(np.uint8)).save(os.path.join(d, "unassigned.png"))
        rep["images"][name] = {"parts": info, "laces": round(float(lace.sum() / fg.sum()), 4),
                               "unassigned": round(float(un.sum() / fg.sum()), 4)}
        overlay(img, L, info, name, os.path.join(C.out_dir(design, "masks_polygon"),
                                                 f"overlay_{name}.png"))
    with open(os.path.join(C.out_dir(design, "masks_polygon"), "masks.json"), "w",
              encoding="utf-8") as f:
        json.dump(rep, f, indent=2)
    return rep


def overlay(img, L, info, name, path):
    base = img.astype(np.float32)
    col = base.copy()
    for i, lab in enumerate(LABELS):
        m = L == i
        col[m] = 0.45 * base[m] + 0.55 * np.array(COLOURS[lab])
    un = L == -1
    col[un] = 0.3 * base[un] + 0.7 * np.array([255, 0, 255])        # unassigned: magenta
    col = col.astype(np.uint8)
    for i in range(len(LABELS)):
        cs, _ = cv2.findContours((L == i).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(col, cs, -1, (255, 255, 255), 1)
    y = 30
    for p in C.PARTS:
        cv2.putText(col, f"{p} {info[p]['area']:.1%}", (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                    tuple(int(c) for c in COLOURS[p]), 2)
        y += 26
    cv2.putText(col, f"{name}  unassigned {un.sum() / max(1, (L >= -1).sum()):.1%} (magenta)",
                (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    Image.fromarray(col).save(path)


if __name__ == "__main__":
    what = sys.argv[1]
    designs = ([sys.argv[2]] if what == "zoom" else sys.argv[2:]) or list(C.DESIGNS)
    for d in designs:
        if what == "zoom":
            print(zoom(d, sys.argv[3], *map(int, sys.argv[4:8])))
            break
        if what == "grid":
            grid(d)
        else:
            print(json.dumps(build(d)["images"], indent=1))
