"""Mechanism 1 (Sky, 2026-12-10): part ablation scored against the Your take picks.

    python yourtake.py            (in .venv-eval) -> results/part_ablation/yourtake/

Per 2D design image X (side/i2d.png) and its part-removed versions
(style_<fill>/i2d/loo_<part>.png, all_parts_filled.png; already made by bench.py):

  s(X)   = mean over the picks j of cos(E(X), E(pick_j))     E = CLIP image embedding
  R_p    = s(full) - s(X without p)       > 0: part p makes the design closer to the picks
  check  = s(X) minus mean cos to the 100 poll images of the other four roots
           (takes out "still looks like a whole sneaker", as round 3 did for text)

No thresholds (Sky, 2026-12-08): effects, ranks and spreads only. The spread is over
K test-time augmentations (flip + crop 0.85-1, the style-CLIP training augmentation),
applied identically to X and its part-removed versions; it is a measurement range,
not a sampling interval over references.
"""
import csv
import json
import os
import sys

import numpy as np
import torch
from PIL import Image
from scipy import stats

import config as C

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "style_clip"))
import train as SC  # noqa: E402  (load_model, open_clip weights, LoRA)

POLL = os.path.join(C.REPO, "KanseiAgents", "data", "poll")
OUT = os.path.join(C.RESULTS, "yourtake")
LORA = os.path.join(C.REPO, "results", "style_clip", "model", "lora.pt")
# Your take picks, from each design's session events (poll_answer):
PICKS = {
    "design_retro_colorful_20261105-233348": ["set1/p2"],                  # session 3cbc515b
    # 2026-12-10: the 11-06 sporty (picks set1/p2, set3/p3, session 222f8cef) did not
    # look like its picks (cos 0.54 vs 0.51 unpicked); Sky had a new one made, Claude
    # picking in the UI (results of the old one: yourtake/run1_old_sporty/)
    "design_sporty_modern_20261210-211546": ["set1/p1", "set4/p1", "set5/p3"],  # session faea1213
    "design_minimal_streamlined_20261208-181344":                         # session 313ebe63
        ["set1/p2", "set1/p3", "set2/p1", "set4/p1", "set4/p2"],
}
# designs made for this experiment only (not in config.DESIGNS, the round-4 text benchmark)
EXTRA = {"design_sporty_modern_20261210-211546": ("sporty", "modern")}
C.DESIGNS.update({d: v for d, v in EXTRA.items() if d not in C.DESIGNS})
FILLS = ("polygon", "mean", "blur", "white")        # style_<fill>; polygon = LaMa, main
MAIN_FILL, MAIN_MODEL = "polygon", "base"
K = 64
SEED = 20261210


def on_white(path):
    im = Image.open(path).convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    bg.alpha_composite(im)
    return np.asarray(bg.convert("RGB"))


def fg_box(img, white=C.BG_WHITE):
    """Bounding box of the pixels that are not near-white."""
    ys, xs = np.nonzero((img < white).any(-1))
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def square(img, box, margin=0.05):
    """Crop to box, pad to a white square with a margin: every image gets the same framing."""
    x0, y0, x1, y1 = box
    c = img[y0:y1, x0:x1]
    s = int(max(c.shape[:2]) * (1 + 2 * margin))
    out = np.full((s, s, 3), 255, np.uint8)
    oy, ox = (s - c.shape[0]) // 2, (s - c.shape[1]) // 2
    out[oy:oy + c.shape[0], ox:ox + c.shape[1]] = c
    return Image.fromarray(out)


def poll_images(root):
    out = {}
    for sd in sorted(os.listdir(os.path.join(POLL, root))):
        if sd.startswith("set"):
            for f in sorted(os.listdir(os.path.join(POLL, root, sd))):
                if f.endswith(".png"):
                    img = on_white(os.path.join(POLL, root, sd, f))
                    out[f"{sd}/{f[:-4]}"] = square(img, fg_box(img))
    return out


class Enc:
    def __init__(self, lora=None, dev="cuda"):
        m, self.pre = SC.load_model(lora)
        self.m, self.dev = m.to(dev).eval(), dev

    @torch.no_grad()
    def __call__(self, ims, bs=16):
        out = []
        for i in range(0, len(ims), bs):
            x = torch.stack([self.pre(im) for im in ims[i:i + bs]]).to(self.dev)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                e = self.m.encode_image(x).float()
            out.append(e / e.norm(dim=-1, keepdim=True))
        return torch.cat(out).cpu().numpy()


def augs(rng):
    """K (flip, crop box as fractions) pairs; k = 0 is the unaugmented image."""
    out = [(False, (0.0, 0.0, 1.0, 1.0))]
    for _ in range(K - 1):
        sc = rng.uniform(0.85, 1.0)
        r = rng.uniform(0.95, 1.05)
        w, h = min(1.0, np.sqrt(sc * r)), min(1.0, np.sqrt(sc / r))
        x0, y0 = rng.uniform(0, 1 - w), rng.uniform(0, 1 - h)
        out.append((bool(rng.integers(2)), (x0, y0, x0 + w, y0 + h)))
    return out


def apply(im, a):
    flip, (x0, y0, x1, y1) = a
    W, H = im.size
    im = im.crop((round(x0 * W), round(y0 * H), round(x1 * W), round(y1 * H)))
    return im.transpose(Image.FLIP_LEFT_RIGHT) if flip else im


def design_images(d, fill):
    """name -> PIL square, all cropped with the full design's box (paired framing)."""
    base = os.path.join(C.RESULTS, d)
    full = np.asarray(Image.open(os.path.join(base, "side", "i2d.png")).convert("RGB"))
    box = fg_box(full)
    ims = {"full": square(full, box)}
    sd = os.path.join(base, f"style_{fill}", "i2d")
    for p in C.PARTS:
        ims[p] = square(np.asarray(Image.open(os.path.join(sd, f"loo_{p}.png")).convert("RGB")), box)
    ims["all"] = square(np.asarray(Image.open(os.path.join(sd, "all_parts_filled.png")).convert("RGB")), box)
    return ims


def part_area(d):
    md = os.path.join(C.RESULTS, d, "masks_polygon", "i2d")
    return {p: int((np.asarray(Image.open(os.path.join(md, p + ".png")).convert("L")) > 127).sum())
            for p in C.PARTS}


def summarise(eff):
    """eff [K] -> value at k = 0 (no augmentation), mean, 2.5 / 97.5 % of the K values."""
    return {"value": float(eff[0]), "mean": float(eff.mean()),
            "lo": float(np.quantile(eff, 0.025)), "hi": float(np.quantile(eff, 0.975))}


def rank(vals):
    """1 = largest; NaN stays unranked."""
    v = np.array([np.nan if x is None else x for x in vals], float)
    r = np.full(len(v), np.nan)
    ok = np.isfinite(v)
    r[ok] = stats.rankdata(-v[ok], method="min")
    return [None if np.isnan(x) else int(x) for x in r]


def prepare(design):
    """Part-removed 2D images for a design bench.py has not run: masks from
    polygons.json (annotate.py build), then score.measure on i2d per fill."""
    import annotate
    import bench
    import score as S
    annotate.build(design)
    clip = S.Clip()
    for fill in FILLS:
        mdir, kind, _images, sdir, _what = bench.VARIANTS[fill]
        f = bench.fill_for(kind)
        if kind == "mean":
            f.fg = np.asarray(Image.open(os.path.join(C.RESULTS, design, S.IMAGES["i2d"][1]))
                              .convert("L")) > 127
        S.measure(design, "i2d", clip, f, masks=mdir, out=sdir)


def main():
    os.makedirs(OUT, exist_ok=True)
    for d in EXTRA:
        if not os.path.exists(os.path.join(C.RESULTS, d, "style_white", "i2d", "all_parts_filled.png")):
            prepare(d)
    rng = np.random.default_rng(SEED)
    A = augs(rng)
    polls = {r: poll_images(r) for r in C.ROOTS}
    rows, refrows, ctx, out = [], [], [], {"K": K, "seed": SEED, "picks": PICKS, "designs": {}}
    for model in ("base", "lora"):
        enc = Enc(LORA if model == "lora" else None)
        pe = {r: dict(zip(polls[r], enc(list(polls[r].values())))) for r in C.ROOTS}
        for d, picks in PICKS.items():
            root = C.DESIGNS[d][0]
            P = np.stack([pe[root][k] for k in picks])                          # [J, 768]
            others = np.stack([v for r in C.ROOTS if r != root for v in pe[r].values()])
            unpicked = np.stack([v for k, v in pe[root].items() if k not in picks])
            area = part_area(d)
            for fill in FILLS:
                ims = design_images(d, fill)
                names = list(ims)
                flat = [apply(ims[n], a) for a in A for n in names]
                E = enc(flat).reshape(K, len(names), -1)                         # [K, N, 768]
                cp = E @ P.T                                                     # [K, N, J]
                s = cp.mean(-1)                                                  # [K, N]
                chk = s - (E @ others.T).mean(-1)
                if fill == MAIN_FILL:
                    f = E[0, 0]
                    ctx.append({"model": model, "design": d, "root": root,
                                "cos_picks": float((P @ f).mean()),
                                "cos_unpicked_same_root": float((unpicked @ f).mean()),
                                "cos_other_roots": float((others @ f).mean())})
                for i, p in enumerate(C.PARTS + ("all",), start=1):
                    gone = p != "all" and area[p] == 0                           # minimal has no eyelet
                    r = {"model": model, "fill": fill, "design": d, "root": root, "part": p,
                         "area_frac": None if p == "all" else area[p] / sum(area.values())}
                    for key, x in (("R", s), ("check", chk)):
                        e = summarise(x[:, 0] - x[:, i])
                        r.update({f"{key}_{k}": (None if gone else v) for k, v in e.items()})
                    rows.append(r)
                    if fill == MAIN_FILL:
                        for j, pk in enumerate(picks):
                            refrows.append({"model": model, "design": d, "part": p, "pick": pk,
                                            "R": None if gone else float(cp[0, 0, j] - cp[0, i, j])})
        del enc
        torch.cuda.empty_cache()
    # ranks inside each (model, fill, design), parts only
    for key in ("R_mean", "check_mean"):           # ranks on the augmentation mean
        groups = {}
        for r in rows:
            if r["part"] != "all":
                groups.setdefault((r["model"], r["fill"], r["design"]), []).append(r)
        for g in groups.values():
            for r, k in zip(g, rank([r[key] for r in g])):
                r[key.split("_")[0] + "_rank"] = k
    # robustness: Spearman of part effects vs the main fill and model
    rob = []
    main = {(r["design"], r["part"]): r["R_mean"] for r in rows
            if r["model"] == MAIN_MODEL and r["fill"] == MAIN_FILL and r["part"] != "all"}
    for model in ("base", "lora"):
        for fill in FILLS:
            for d in PICKS:
                pairs = [(main[(d, r["part"])], r["R_mean"]) for r in rows
                         if r["model"] == model and r["fill"] == fill and r["design"] == d
                         and r["part"] != "all" and r["R_mean"] is not None]
                a, b = zip(*pairs)
                rob.append({"model": model, "fill": fill, "design": d,
                            "spearman_vs_main": float(stats.spearmanr(a, b).statistic)})
    out.update({"effects": rows, "per_pick": refrows, "context": ctx, "robustness": rob})
    with open(os.path.join(OUT, "yourtake.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    for name, data in (("effects", rows), ("per_pick", refrows), ("context", ctx), ("robustness", rob)):
        with open(os.path.join(OUT, name + ".csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
