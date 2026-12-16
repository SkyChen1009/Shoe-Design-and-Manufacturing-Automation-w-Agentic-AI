"""S2 part masks (spec §4, method changed 2026-12-08 with Sky's approval).

    python masks.py [<design>]        default: the pilot

Six mutually exclusive part masks per evaluation image (i2d, r_side, r_34).

Why not PerSAM's own location prior: on the pilot the five upper pieces are
the same navy suede/nylon, PerSAM's similarity map peaks anywhere on the
upper and SAM returns the whole shoe (96-98 % for 5 of 6 parts, RUN_LOG).
SAM itself does cut along the seams when told WHERE a piece is, so:

 1. Sole: PerSAM (reference = the sole sheet), kept when plausible.
 2. Stations: one point per part, placed by rule on the side-view silhouette
    in shoe coordinates -- u from toe (0) to heel (1) over the silhouette's
    length, v from the sole line (0, top of the sole mask in that column) to
    the upper's top edge (1). STATIONS were read off the pilot's design image
    once and are used unchanged for every image and design.
 3. Laces: SAM at the throat's top edge (LACE_U); accepted as laces only when
    the mask is thin and open (solidity < LACE_SOLIDITY), then unassigned.
 4. Each part: SAM with its station positive and every other station (and
    the lace point) negative, multimask; candidates must be plausible
    (area, on the shoe, contain the station, contain no other station); the
    one most like the part sheet by DINOv2 (CLS cosine) is kept.
 5. Three-quarter view: the r_side stations are cast onto the mesh and
    projected into the 3/4 camera (project.py); an occluded station leaves
    that part empty (visible area 0, flagged as low visibility).
 6. Post: clipped to the foreground, laces removed, overlaps go to the
    smaller part, the rest is `unassigned`.

Writes results/part_ablation/<design>/masks/<image>/<part>.png, masks.json
and overlay_<image>.png. The pilot's Workbench side render shares r_side's
camera and silhouette, so its masks are r_side's (copied to r_side_wb/).
"""
import json
import os
import shutil
import sys

import cv2
import numpy as np
import torch
from PIL import Image
from torch.nn import functional as F

import config as C
from align import design_fg

sys.path.insert(0, C.PERSAM)
from per_segment_anything import SamPredictor, sam_model_registry  # noqa: E402

IMAGES = {  # name: (image, foreground), relative to results/<design>/
    "i2d": ("side/i2d.png", "side/i2d_fg.png"),
    "r_side": ("side/r_side.png", "side/r_side_fg.png"),
    "r_34": ("threequarter/r_34.png", "threequarter/r_34_fg.png"),
}
# (u from toe, v from sole line up); read off the pilot design image 2026-12-08
STATIONS = {"toe_box": (0.07, 0.35), "vamp": (0.30, 0.60), "upper": (0.74, 0.55),
            "counter": (0.93, 0.32), "eyelet": (0.55, 0.80)}
LACE_U = 0.40             # the throat's top edge is laces at this u
LACE_SOLIDITY = 0.55      # laces: area / convex-hull area below this
LACE_MAX_SHARE = 0.12
MIN_SHARE, MAX_SHARE, MIN_INSIDE = 0.005, 0.45, 0.70
SOLE_MIN, SOLE_MAX = 0.05, 0.45
CRUMB = 0.002             # mask pieces smaller than this share of the shoe are dropped
SNAP_FAR, SNAP_NEAR = 35.0, 25.0   # Lab distance: off-material / back on material
PALETTE_K = 8
EXTRA_K, EXTRA_MARGIN = 3, 15   # interior points per part carried from i2d
PALETTE_DE = 15.0         # a pixel "has" a sheet colour within this (L weighted 0.5)
REASSIGN_MIN = 0.003      # unassigned regions at least this big are considered
REASSIGN_COVER, REASSIGN_MARGIN = 0.60, 0.30
COLOURS = {"upper": (230, 25, 75), "vamp": (60, 180, 75), "toe_box": (255, 225, 25),
           "counter": (0, 130, 200), "eyelet": (245, 130, 48), "sole": (145, 30, 180)}
DEV = "cuda" if torch.cuda.is_available() else "cpu"


def load(path, mode="RGB"):
    return np.asarray(Image.open(path).convert(mode))


def part_ref(design, part):
    return load(C.part_png(design, part)), design_fg(C.part_png(design, part),
                                                     white=C.PART_WHITE, largest=False)


# ── models ─────────────────────────────────────────────────────────────
class Sam:
    def __init__(self):
        sam = sam_model_registry["vit_h"](checkpoint=os.path.join(C.WEIGHTS, "sam_vit_h_4b8939.pth"))
        self.p = SamPredictor(sam.to(DEV).eval())

    @torch.no_grad()
    def persam_ref(self, img, mask):
        m = np.repeat((mask * 255).astype(np.uint8)[..., None], 3, -1)
        rm = self.p.set_image(img, m)
        feat = self.p.features.squeeze().permute(1, 2, 0)
        rm = F.interpolate(rm, size=feat.shape[:2], mode="bilinear").squeeze()[0]
        emb = feat[rm > 0].mean(0).unsqueeze(0)
        return emb / emb.norm(dim=-1, keepdim=True), emb.unsqueeze(0)

    @torch.no_grad()
    def set_image(self, img):
        self.p.set_image(img)
        f = self.p.features.squeeze()
        c, h, w = f.shape
        self.feat = (f / f.norm(dim=0, keepdim=True)).reshape(c, h * w)
        self.hw = (h, w)

    @torch.no_grad()
    def persam(self, ref, fg):
        """PerSAM (Zhang et al. 2024) with its prompts kept on / off the shoe."""
        tfeat, temb = ref
        sim = (tfeat @ self.feat).reshape(1, 1, *self.hw)
        sim = F.interpolate(sim, scale_factor=4, mode="bilinear")
        sim = self.p.model.postprocess_masks(sim, input_size=self.p.input_size,
                                             original_size=self.p.original_size).squeeze()
        fgt = torch.from_numpy(fg).to(sim.device)
        pos = torch.where(fgt, sim, torch.full_like(sim, -1e4))
        neg = torch.where(fgt, torch.full_like(sim, 1e4), sim)
        w = sim.shape[1]
        i, j = int(pos.flatten().argmax()), int(neg.flatten().argmin())
        pts, lab = np.array([[i % w, i // w], [j % w, j // w]]), np.array([1, 0])
        s = (sim - sim.mean()) / torch.std(sim)
        attn = F.interpolate(s[None, None], size=(64, 64), mode="bilinear").sigmoid_().unsqueeze(0).flatten(3)
        m, sc, lg, _ = self.p.predict(point_coords=pts, point_labels=lab, multimask_output=False,
                                      attn_sim=attn, target_embedding=temb)
        m, sc, lg, _ = self.p.predict(point_coords=pts, point_labels=lab,
                                      mask_input=lg[0:1], multimask_output=True)
        b = int(np.argmax(sc))
        ys, xs = np.nonzero(m[b])
        if len(xs):
            box = np.array([xs.min(), ys.min(), xs.max(), ys.max()])
            m, sc, lg, _ = self.p.predict(point_coords=pts, point_labels=lab, box=box[None],
                                          mask_input=lg[b:b + 1], multimask_output=True)
            b = int(np.argmax(sc))
        return m[b].astype(bool)

    @torch.no_grad()
    def points(self, pos, neg):
        pts = np.array(list(pos) + list(neg), dtype=np.float32)
        lab = np.array([1] * len(pos) + [0] * len(neg))
        m, sc, _l, _ = self.p.predict(point_coords=pts, point_labels=lab, multimask_output=True)
        return [(m[k].astype(bool), float(sc[k])) for k in range(len(sc))]


class Dino:
    def __init__(self):
        from transformers import AutoImageProcessor, AutoModel
        d = os.path.join(C.HF, "dinov2-base")
        self.dp = AutoImageProcessor.from_pretrained(d)
        self.dm = AutoModel.from_pretrained(d).to(DEV).eval()

    @torch.no_grad()
    def embed(self, img, mask):
        ys, xs = np.nonzero(mask)
        if len(xs) == 0:
            return None
        crop = np.where(mask[..., None], img, 255)[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        v = self.dm(**self.dp(images=Image.fromarray(crop.astype(np.uint8)),
                              return_tensors="pt").to(DEV)).pooler_output[0]
        return v / v.norm()


# ── geometry ───────────────────────────────────────────────────────────
def toe_left(fg):
    cols = np.nonzero(fg.any(0))[0]
    w = cols[-1] - cols[0]
    h = lambda c0, c1: fg[:, c0:c1].any(1).sum()  # noqa: E731
    return h(cols[0], cols[0] + w // 5) < h(cols[-1] - w // 5, cols[-1])


def station(fg, sole, u, v, left):
    """Pixel (x, y) of shoe coordinates (u, v) on a side-view silhouette."""
    cols = np.nonzero(fg.any(0))[0]
    x0, x1 = cols[0], cols[-1]
    x = int(round(x0 + u * (x1 - x0))) if left else int(round(x1 - u * (x1 - x0)))
    col = np.nonzero(fg[:, x])[0]
    top, bottom = col[0], col[-1]
    s = np.nonzero(sole[:, x])[0] if sole is not None else []
    soletop = s[0] if len(s) else int(bottom - 0.18 * (bottom - top))
    y = int(round(soletop - v * (soletop - top)))
    if not fg[y, x]:                                   # snap onto the shoe in this column
        y = int(col[np.argmin(np.abs(col - y))])
    return [x, y]


def solidity(m):
    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return 1.0
    hull = cv2.convexHull(np.vstack(cs))
    return float(m.sum() / max(1.0, cv2.contourArea(hull)))


def share(m, fg):
    return float((m & fg).sum() / fg.sum())


def plausible(m, fg, lo=MIN_SHARE, hi=MAX_SHARE):
    a = m.sum()
    return a > 0 and (m & fg).sum() / a >= MIN_INSIDE and lo <= share(m, fg) <= hi


def contains(m, xy):
    x, y = int(round(xy[0])), int(round(xy[1]))
    return 0 <= y < m.shape[0] and 0 <= x < m.shape[1] and bool(m[y, x])


# ── one image ──────────────────────────────────────────────────────────
def segment(sam, dino, img, fg, refs, embs, stations, sole_ref, lace_xy, sole_hint=None, extra=None,
            sole_fixed=None):
    """stations: {part: [x, y] or None (occluded)}; extra: {part: [[x, y], ...]}
    more positives per part. Returns raw masks, laces, info."""
    extra = extra or {}
    sam.set_image(img)
    info, raw = {}, {}
    # sole: found before the stations (find_sole) where the view allows it
    if sole_fixed is not None and sole_fixed[0] is not None:
        sole = sole_fixed[0]
    else:
        sole = sam.persam(sole_ref, fg)
    ys = np.nonzero(sole)[0]
    fy = np.nonzero(fg.any(1))[0]
    low = len(ys) and np.median(ys) > fy[0] + 0.6 * (fy[-1] - fy[0])
    if plausible(sole, fg, SOLE_MIN, SOLE_MAX) and low:
        raw["sole"] = keep_seeded(sole, [])
        info["sole"] = {"method": sole_fixed[1] if sole_fixed is not None and sole_fixed[0] is not None
                        else "PerSAM"}
    elif sole_hint is not None:
        cands = [m for m, _s in sam.points([sole_hint], []) if plausible(m, fg, SOLE_MIN, SOLE_MAX)]
        raw["sole"] = max(cands, key=lambda m: m.sum()) if cands else np.zeros_like(fg)
        info["sole"] = {"method": "point" if cands else "none", "persam_rejected": True,
                        "station": sole_hint}
    else:
        raw["sole"], info["sole"] = np.zeros_like(fg), {"method": "none", "persam_rejected": True}
    # laces
    laces = np.zeros_like(fg)
    lace_info = {"point": lace_xy, "found": False}
    if lace_xy is not None:
        for m, _s in sorted(sam.points([lace_xy], [s for s in stations.values() if s]),
                            key=lambda c: c[0].sum()):
            if 0.003 <= share(m, fg) <= LACE_MAX_SHARE and solidity(m) < LACE_SOLIDITY:
                laces, lace_info = m & fg, {"point": lace_xy, "found": True,
                                            "solidity": round(solidity(m), 3),
                                            "share": round(share(m, fg), 4)}
                break
    # the five upper pieces
    for part, xy in stations.items():
        if xy is None:
            raw[part] = np.zeros_like(fg)
            info[part] = {"method": "occluded", "station": None}
            continue
        others = [s for p, s in stations.items() if p != part and s]
        neg = others + [q for p2, qs in extra.items() if p2 != part for q in qs]             + ([lace_xy] if lace_info["found"] else [])
        cands = sam.points([xy] + extra.get(part, []), neg)
        ok = [(m, s) for m, s in cands if plausible(m & ~laces, fg) and contains(m, xy)
              and not any(contains(m, o) for o in others)]
        relaxed = False
        if not ok:
            ok = [(m, s) for m, s in cands if plausible(m & ~laces, fg) and contains(m, xy)]
            relaxed = True
        if not ok:
            raw[part] = np.zeros_like(fg)
            info[part] = {"method": "point (no plausible candidate)", "station": xy}
            continue
        scored = []
        for m, s in ok:
            e = dino.embed(img, m & fg & ~laces)
            scored.append((float(e @ embs[part]) if e is not None else -1.0, s, m))
        # SAM's multimask outputs are nested (sub-part / part / whole): the
        # largest plausible one holding no other station is the part. DINOv2
        # cannot tell patches of one fabric apart (pilot r_side: it chose a
        # 5 % patch of the quarter), so it is recorded, not used (RUN_LOG).
        # relaxed: every candidate also holds another station, so the smallest is
        # the one that took least of its neighbours
        best = (min if relaxed else max)(scored, key=lambda t: t[2].sum())
        raw[part] = keep_seeded(best[2], [xy] + extra.get(part, []))
        info[part] = {"method": "point" + (" (relaxed)" if relaxed else ""), "station": xy,
                      "dinov2_sim": round(best[0], 4), "sam_score": round(best[1], 4),
                      "candidates": len(ok)}
    return raw, laces, info, lace_info


def keep_seeded(m, seeds):
    """Only the connected pieces of m that hold a seed point (largest if none):
    SAM spreads one point over every patch of the same fabric."""
    from scipy import ndimage
    lab, n = ndimage.label(m)
    if n <= 1:
        return m
    ids = {int(lab[int(round(y)), int(round(x))]) for x, y in seeds
           if 0 <= int(round(y)) < m.shape[0] and 0 <= int(round(x)) < m.shape[1]} - {0}
    if not ids:
        ids = {int(np.argmax(np.bincount(lab.ravel())[1:])) + 1}
    return np.isin(lab, list(ids))


def low_enough(m, fg):
    ys = np.nonzero(m)[0]
    fy = np.nonzero(fg.any(1))[0]
    return len(ys) > 0 and np.median(ys) > fy[0] + 0.6 * (fy[-1] - fy[0])


def find_sole(sam, sole_ref, fg, left):
    """PerSAM with the sole sheet; if that is rejected, SAM points along the
    bottom band of the silhouette (3 positives at 6 % column height, negatives
    at 60 %), largest plausible low candidate."""
    sole = sam.persam(sole_ref, fg)
    if plausible(sole, fg, SOLE_MIN, SOLE_MAX) and low_enough(sole, fg):
        return sole, "PerSAM"
    pos, neg = [], []
    cols = np.nonzero(fg.any(0))[0]
    for u in (0.3, 0.5, 0.7):
        x = int(round(cols[0] + u * (cols[-1] - cols[0])))
        col = np.nonzero(fg[:, x])[0]
        h = col[-1] - col[0]
        pos.append([x, int(col[-1] - 0.06 * h)])
        neg.append([x, int(col[-1] - 0.6 * h)])
    cands = [m for m, _s in sam.points(pos, neg)
             if plausible(m, fg, SOLE_MIN, SOLE_MAX) and low_enough(m, fg)]
    if cands:
        return max(cands, key=lambda m: m.sum()), "bottom-band points (PerSAM rejected)"
    return None, "none"


def clean(m, fg):
    """Texture speckle out, pinholes filled, crumbs (< CRUMB of the shoe) dropped."""
    from scipy import ndimage
    m = ndimage.binary_opening(m, iterations=1)
    m = ndimage.binary_closing(m, iterations=2)
    m = ndimage.binary_fill_holes(m) & fg
    lab, n = ndimage.label(m)
    if n:
        sizes = ndimage.sum(m, lab, range(1, n + 1))
        keep = 1 + np.nonzero(sizes >= CRUMB * fg.sum())[0]
        m = np.isin(lab, keep)
    return m


def snap(img, fg, sole, xy, col_h):
    """Slide a station down its column off pixels that are not upper material
    (laces, stripes): Lab distance from the upper's median colour."""
    lab = cv2.cvtColor(img.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    upper = fg & ~(sole if sole is not None else np.zeros_like(fg))
    med = np.median(lab[upper], axis=0)
    x, y0 = int(xy[0]), int(xy[1])

    def de(y):
        p = lab[max(0, y - 2):y + 3, max(0, x - 2):x + 3].reshape(-1, 3).mean(0)
        return float(np.linalg.norm(p - med))
    if de(y0) <= SNAP_FAR:
        return xy, None
    for y in range(y0, min(fg.shape[0] - 1, int(y0 + 0.25 * col_h)), 4):
        if fg[y, x] and not (sole is not None and sole[y, x]) and de(y) <= SNAP_NEAR:
            return [x, y], round(de(y0), 1)
    return xy, None


def interior_points(m, k=EXTRA_K, margin=EXTRA_MARGIN):
    """Up to k points deep inside a mask (>= margin px from its edge), spread by
    farthest-point sampling."""
    from scipy import ndimage
    dt = ndimage.distance_transform_edt(m)
    ys, xs = np.nonzero(dt >= margin)
    if len(xs) == 0:
        return []
    cand = np.stack([xs, ys], 1)
    pts = [cand[int(np.argmax(dt[ys, xs]))]]
    while len(pts) < k:
        d = np.min([np.linalg.norm(cand - p, axis=1) for p in pts], axis=0)
        if d.max() < 2 * margin:
            break
        pts.append(cand[int(np.argmax(d))])
    return [[int(x), int(y)] for x, y in pts]


LACE_ID = len(C.PARTS)          # label ids: parts 0..5, laces 6, unassigned -1, background -2
TRANSFER_STRIDE = 2


def to_labels(masks, laces, fg):
    L = np.full(fg.shape, -2, np.int8)
    L[fg] = -1
    for i, p in enumerate(C.PARTS):
        L[masks[p] & fg] = i
    L[laces & fg] = LACE_ID
    return L


def from_labels(L, fg):
    masks = {p: (L == i) & fg for i, p in enumerate(C.PARTS)}
    return masks, (L == LACE_ID) & fg, (L == -1) & fg


def transfer_aligned(L_src, fg_src, fg):
    """r_side is aligned to i2d: every r_side pixel takes the label of the
    nearest i2d foreground pixel (itself where both silhouettes overlap)."""
    from scipy import ndimage
    _, (iy, ix) = ndimage.distance_transform_edt(~fg_src, return_indices=True)
    return np.where(fg, L_src[iy, ix], -2).astype(np.int8)


def transfer_3d(L_side, L_fallback, fg, mesh, cam34, cam_side):
    """Every (stride-2) r_34 foreground pixel is cast onto the mesh from the 3/4
    camera and read off the r_side label map when the side camera sees that same
    surface point; pixels the side view cannot see keep the SAM label."""
    import project
    n = fg.shape[0]
    t = TRANSFER_STRIDE
    ys, xs = np.nonzero(fg[::t, ::t])
    pts = [[int(x) * t + t / 2 - 0.5, int(y) * t + t / 2 - 0.5] for x, y in zip(xs, ys)]
    proj = project.run(mesh, cam34, cam_side, pts, n)
    got = np.full(fg[::t, ::t].shape, -3, np.int16)
    for (x, y), r in zip(zip(xs, ys), proj):
        if r.get("visible") and r.get("inside"):
            px, py = (min(n - 1, max(0, int(round(v)))) for v in r["xy"])
            lab = int(L_side[py, px])
            if lab >= 0:
                got[y, x] = lab
    up = np.kron(got, np.ones((t, t), np.int16))[:n, :n]
    L = np.where(fg & (up >= 0), up, L_fallback).astype(np.int8)
    return L, float(((up >= 0) & fg).sum() / max(fg.sum(), 1))


def mask_iou(a, b):
    u = (a | b).sum()
    return float((a & b).sum() / u) if u else 1.0


def palettes(design):
    """Six Lab palettes (k-means, PALETTE_K colours) of the part sheets."""
    out = {}
    for p in C.PARTS:
        img, m = part_ref(design, p)
        lab = cv2.cvtColor(img.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)[m].astype(np.float32)
        lab = lab[np.random.default_rng(C.SEED).choice(len(lab), min(len(lab), 20000), replace=False)]
        _c, _l, cen = cv2.kmeans(lab, PALETTE_K, None,
                                 (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5),
                                 3, cv2.KMEANS_PP_CENTERS)
        out[p] = cen
    return out


def reassign(masks, un, laces, img, fg, pal):
    """An unassigned region whose colours only one part sheet has goes to that
    part (the pilot's red and blue stripes are printed on the quarters)."""
    from scipy import ndimage
    lab = cv2.cvtColor(img.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    w = np.array([0.5, 1.0, 1.0], np.float32)          # lightness counts half: shading
    lab_c, n = ndimage.label(un & ~laces)
    moved = []
    for k in range(1, n + 1):
        comp = lab_c == k
        if comp.sum() < REASSIGN_MIN * fg.sum():
            continue
        px = lab[comp][:: max(1, comp.sum() // 4000)]
        cov = {}
        for p, cen in pal.items():
            d = np.linalg.norm((px[:, None, :] - cen[None]) * w, axis=-1).min(1)
            cov[p] = float((d < PALETTE_DE).mean())
        ranked = sorted(cov.items(), key=lambda t: -t[1])
        (p1, c1), (_p2, c2) = ranked[0], ranked[1]
        # never to the sole (found on its own, white stripes match it), and only to
        # a part the region touches (monochrome designs: shared fabric colours)
        touch = ndimage.binary_dilation(comp, iterations=3)
        if (c1 >= REASSIGN_COVER and c1 - c2 >= REASSIGN_MARGIN and p1 != "sole"
                and (masks[p1] & touch).any()):
            masks[p1] = masks[p1] | comp
            un = un & ~comp
            moved.append({"to": p1, "share": round(share(comp, fg), 4),
                          "coverage": round(c1, 3), "runner_up": round(c2, 3)})
    return masks, un, moved


def exclusive(raw, laces, fg):
    clipped = {p: clean(raw[p], fg) & ~laces for p in C.PARTS}
    owner = np.full(fg.shape, -1, int)
    for k, p in sorted(enumerate(C.PARTS), key=lambda kp: -clipped[kp[1]].sum()):
        owner[clipped[p]] = k                       # largest first; smaller parts overwrite
    return {p: owner == k for k, p in enumerate(C.PARTS)}, fg & (owner < 0)


# ── one design ─────────────────────────────────────────────────────────
def run(design):
    import project
    base = os.path.join(C.RESULTS, design)
    out = C.out_dir(design, "masks")
    sam, dino = Sam(), Dino()
    refs = {p: part_ref(design, p) for p in C.PARTS}
    embs = {p: dino.embed(*refs[p]) for p in C.PARTS}
    sole_ref = sam.persam_ref(*refs["sole"])
    pal = palettes(design)
    with open(os.path.join(base, "side", "align.json"), encoding="utf-8") as f:
        al = json.load(f)
    report = {"design": design, "method": "anatomical point prompts (+PerSAM sole)",
              "stations_uv": STATIONS, "lace_u": LACE_U, "images": {}}
    side_st, extra2d = None, {}
    for name in ("i2d", "r_side", "r_34"):
        ip, fp = IMAGES[name]
        img = load(os.path.join(base, ip))
        fg = load(os.path.join(base, fp), "L") > 127
        if name in ("i2d", "r_side"):
            left = toe_left(fg)
            sam.set_image(img)
            sole0, sole_how = find_sole(sam, sole_ref, fg, left)
            st = {p: station(fg, sole0, u, v, left) for p, (u, v) in STATIONS.items()}
            snapped = {}
            for p, xy in st.items():
                col = np.nonzero(fg[:, xy[0]])[0]
                st[p], why = snap(img, fg, sole0, xy, col[-1] - col[0])
                if why is not None:
                    snapped[p] = {"from": xy, "to": st[p], "lab_dist": why}
            lace_xy = station(fg, sole0, LACE_U, 0.97, left)
            sole_hint = station(fg, None, 0.5, -0.5, left) if sole0 is None else None
            # r_side is aligned to i2d: points deep inside i2d's parts are extra positives
            extra = {p: [q for q in pts if fg[q[1], q[0]]] for p, pts in extra2d.items()}
            if name == "r_side":
                side_st = {"stations": st, "lace": lace_xy, "extra": extra,
                           "sole": station(fg, sole0, 0.5, -0.3, left)}
        else:
            keys = list(side_st["stations"])
            ex = [(p, q) for p, qs in side_st["extra"].items() for q in qs]
            pts = ([side_st["stations"][k] for k in keys] + [side_st["lace"], side_st["sole"]]
                   + [q for _p, q in ex])
            cam_side = {"az": al["yaw_side"], **al["camera_side"]}
            cam34 = {"az": al["yaw_34"], "elev": al["elev_34"], **al["camera_34"]}
            proj = project.run(C.mesh_glb(design), cam_side, cam34, pts, C.RES)
            vis = lambda r: [round(v, 1) for v in r["xy"]] if (r["visible"] and r["inside"]) else None  # noqa: E731
            st = {k: vis(r) for k, r in zip(keys, proj[:len(keys)])}
            lace_xy, sole_hint = vis(proj[len(keys)]), vis(proj[len(keys) + 1])
            extra = {}
            for (p, _q), r in zip(ex, proj[len(keys) + 2:]):
                v = vis(r)
                if v is not None and fg[int(v[1]), int(v[0])]:
                    extra.setdefault(p, []).append(v)
            st = {k: (v if v is None or fg[int(v[1]), int(v[0])] else None) for k, v in st.items()}
            left, snapped = None, {}
        if name == "i2d":
            extra = {}
        raw, laces, info, lace_info = segment(sam, dino, img, fg, refs, embs, st, sole_ref,
                                              lace_xy, sole_hint, extra,
                                              (sole0, sole_how) if name != "r_34" else None)
        masks, un = exclusive(raw, laces, fg)
        masks, un, moved = reassign(masks, un, laces, img, fg, pal)
        # Same anatomy in every view: r_side takes i2d's labels (aligned), r_34 takes
        # r_side's through the mesh. The SAM result is the fallback and the check.
        sam_masks, cover = masks, None
        if name == "r_side":
            L = transfer_aligned(L_prev, fg_prev, fg)
            how = "i2d labels transferred (aligned views)"
        elif name == "r_34":
            L, cover = transfer_3d(L_prev, to_labels(masks, laces, fg), fg, C.mesh_glb(design),
                                   cam34, cam_side)
            how = f"r_side labels through the mesh ({cover:.0%} of fg), SAM elsewhere"
        if name != "i2d":
            masks, laces, un = from_labels(L, fg)
            for part in C.PARTS:
                info[part]["sam_method"] = info[part]["method"]
                info[part]["method"] = how
                info[part]["sam_iou"] = round(mask_iou(sam_masks[part], masks[part]), 3)
                info[part]["sam_area"] = round(share(sam_masks[part], fg), 4)
        L_prev, fg_prev = to_labels(masks, laces, fg), fg
        d = C.out_dir(design, "masks", name)
        for part, m in masks.items():
            Image.fromarray((m * 255).astype(np.uint8)).save(os.path.join(d, part + ".png"))
            info[part]["area"] = round(share(m, fg), 4)
            info[part]["extra_points"] = len(extra.get(part, []))
        if name == "i2d":
            extra2d = {p: interior_points(masks[p]) for p in C.PARTS if p != "sole"}
        Image.fromarray((un * 255).astype(np.uint8)).save(os.path.join(d, "unassigned.png"))
        Image.fromarray((laces * 255).astype(np.uint8)).save(os.path.join(d, "laces.png"))
        report["images"][name] = {"parts": info, "laces": lace_info, "toe_left": left,
                                  "snapped": snapped, "reassigned": moved,
                                  "unassigned": round(share(un, fg), 4),
                                  "transfer_cover": cover}
        overlay(img, masks, un, laces, info, st, name, os.path.join(out, f"overlay_{name}.png"))
        print(design[:20], name, {p: (info[p]["method"], info[p]["area"]) for p in C.PARTS},
              "laces", lace_info["found"], "unassigned", report["images"][name]["unassigned"],
              flush=True)
    if design == C.PILOT and os.path.exists(os.path.join(base, "side", "r_side_wb.png")):
        dst = os.path.join(out, "r_side_wb")
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(os.path.join(out, "r_side"), dst)
        report["images"]["r_side_wb"] = {"copied_from": "r_side",
                                         "why": "same camera and silhouette as r_side"}
    with open(os.path.join(out, "masks.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    return report


def overlay(img, masks, un, laces, info, st, name, path):
    h = img.shape[0]
    base = img.astype(np.float32)
    allc = base.copy()
    for p, m in masks.items():
        allc[m] = 0.45 * base[m] + 0.55 * np.array(COLOURS[p])
    allc[un] = 0.5 * base[un] + 0.5 * np.array([128, 128, 128])
    allc = allc.astype(np.uint8)
    for p, m in masks.items():
        cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(allc, cs, -1, (255, 255, 255), 2)
    for p, xy in st.items():
        if xy:
            cv2.circle(allc, (int(xy[0]), int(xy[1])), 10, COLOURS[p], -1)
            cv2.circle(allc, (int(xy[0]), int(xy[1])), 10, (0, 0, 0), 2)
    small = h // 2
    panels = []
    for p in C.PARTS:
        m = masks[p]
        pc = (base * 0.35 + 255 * 0.65).astype(np.uint8)
        pc[m] = (0.4 * base[m] + 0.6 * np.array(COLOURS[p])).astype(np.uint8)
        pc = cv2.resize(pc, (small, small), interpolation=cv2.INTER_AREA)
        cv2.putText(pc, f"{p} {info[p]['area']:.1%} {info[p]['method'][:18]}", (8, 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 2)
        panels.append(pc)
    grid = np.vstack([np.hstack(panels[0:3]), np.hstack(panels[3:6])])
    left = cv2.resize(allc, (grid.shape[0], grid.shape[0]), interpolation=cv2.INTER_AREA)
    sheet = np.hstack([left, grid])
    bar = np.full((40, sheet.shape[1], 3), 255, np.uint8)
    fgn = max(1, un.sum() + sum(m.sum() for m in masks.values()) + laces.sum())
    cv2.putText(bar, f"{name}   unassigned (grey) {un.sum() / fgn:.1%}   laces {laces.sum() / fgn:.1%}",
                (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
    Image.fromarray(np.vstack([bar, sheet])).save(path)


if __name__ == "__main__":
    for d in (sys.argv[1:] or [C.PILOT]):
        run(d)
