"""Round 5 (Sky, 2026-12-22): 2 shoes per root, made from the current Your take.

    python round5.py check <design>        (in .venv-eval) gate a new design
    python round5.py check-side <design>   the same CLIP-root check on side/r_side.png
    python round5.py measure <design>      part-filled side images, text-CLIP v(S), 4 fills
    python round5.py ablate <design>       LOO (main) + Shapley; text CLIP and mechanism 1

Each shoe is made in the UI from 3-5 picks inside ONE Your take group; the
ablation compares it with that group's representative (representatives.py:
medoid of the group's 5 shown photos), the picks' mean kept alongside.

A shoe is kept when it looks like its picks (Sky 12-22: regenerate until it
does, no cap):
  like picks  mean cosine to its picks > mean cosine to the unpicked shown photos
              of the same root (the 12-10 sporty check; yourtake.Enc framing)
Recorded, never a gate (Sky 12-22: CLIP itself puts only 4/25 retro and 3/25
fashionable Your take photos in their own root, so gating on it fights "like
the picks"):
  recognised  CLIP gives its own root the highest probability over the 5 roots
              (score.Clip.recognise) -- on the 2D design and on the 3D side
              view. Text-CLIP ablation of an unrecognised shoe is reported as
              reference only; mechanism 1 (vs the representative) is the main
              result either way.
"""
import json
import os
import sys

import numpy as np

import config as C
import yourtake as Y

OUT = os.path.join(C.RESULTS, "round5")
REPS = os.path.join(OUT, "representatives.json")

# design -> (root, feature, group, picks, UI session); filled as shoes are made
SHOES = {}
_SHOES = os.path.join(OUT, "shoes.json")
if os.path.exists(_SHOES):
    with open(_SHOES, encoding="utf-8") as f:
        SHOES = json.load(f)


def rep(root, group):
    with open(REPS, encoding="utf-8") as f:
        return json.load(f)["roots"][root]["groups"][group]["rep"]


def _sq(path):
    im = Y.on_white(path)
    return Y.square(im, Y.fg_box(im))


def check(design, image=None):
    import score as S
    root, _feat, group, picks = (SHOES[design][k] for k in ("root", "feature", "group", "picks"))
    path = image or C.design_png(design)
    img = np.asarray(_sq(path))
    clip = S.Clip()
    p = clip.recognise(img)
    del clip
    probs = {r: round(float(x), 3) for r, x in zip(C.ROOTS, p)}
    out = {"design": design, "image": path, "p_root": probs,
           "recognised": max(probs, key=probs.get) == root}
    if image is None:
        enc = Y.Enc(None)
        polls = Y.poll_images(root)
        keys = [f"{group}/{k}" for k in picks]
        e = enc([_sq(path)])[0]
        E = dict(zip(polls, enc(list(polls.values()))))
        r = f"{group}/{rep(root, group)}"
        cp = float(np.mean([E[k] @ e for k in keys]))
        cu = float(np.mean([v @ e for k, v in E.items() if k not in keys]))
        out.update({"cos_picks": round(cp, 4), "cos_unpicked_same_root": round(cu, 4),
                    "cos_representative": round(float(E[r] @ e), 4), "representative": r,
                    "like_picks": cp > cu})
    if "like_picks" in out:
        out["pass"] = out["like_picks"]
    log = SHOES[design].setdefault("checks", [])
    log.append(out)
    with open(_SHOES, "w", encoding="utf-8") as f:
        json.dump(SHOES, f, ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return out


# ── ablation (Sky 12-22: side views only -- i2d and r_side, no 3/4; LOO main,
#    Shapley alongside) ───────────────────────────────────────────────
IMAGES = ("i2d", "r_side")
FILLS = ("polygon", "mean", "blur", "white")       # bench.VARIANTS; polygon = LaMa, main
IMG = {"i2d": "side/i2d.png", "r_side": "side/r_side.png"}


def _register():
    for d, v in SHOES.items():
        C.DESIGNS.setdefault(d, (v["root"], v["feature"]))


def measure(design):
    """score.measure on both side images for each fill: writes style_<fill>/<image>/
    (loo_<part>.png, all_parts_filled.png) and <image>.npz with the 64 v(S)."""
    import bench
    import score as S
    from PIL import Image
    _register()
    clip = S.Clip()
    for fill in FILLS:
        mdir, kind, _i, sdir, _w = bench.VARIANTS[fill]
        f = bench.fill_for(kind)
        for n in IMAGES:
            if kind == "mean":
                f.fg = np.asarray(Image.open(os.path.join(C.RESULTS, design, S.IMAGES[n][1]))
                                  .convert("L")) > 127
            print(design, n, fill, f"{S.measure(design, n, clip, f, masks=mdir, out=sdir):.0f}s",
                  flush=True)


def _images(design, name, fill):
    """name -> PIL square: full, each part removed, all removed; framed by the full
    image's box so every version is cropped the same (yourtake.design_images)."""
    from PIL import Image
    base = os.path.join(C.RESULTS, design)
    full = np.asarray(Image.open(os.path.join(base, IMG[name])).convert("RGB"))
    box = Y.fg_box(full)
    ims = {"full": Y.square(full, box)}
    sd = os.path.join(base, f"style_{fill}", name)
    for p in C.PARTS:
        ims[p] = Y.square(np.asarray(Image.open(os.path.join(sd, f"loo_{p}.png")).convert("RGB")), box)
    ims["all"] = Y.square(np.asarray(Image.open(os.path.join(sd, "all_parts_filled.png"))
                                     .convert("RGB")), box)
    return ims


def _area(design, name):
    from PIL import Image
    md = os.path.join(C.RESULTS, design, "masks_polygon", name)
    return {p: int((np.asarray(Image.open(os.path.join(md, p + ".png")).convert("L")) > 127).sum())
            for p in C.PARTS}


def ablate(design):
    """Per side image, per fill, per part p:
      text   R_p = LOO drop of the text-CLIP root score (score.py), 95 % BCa over the
             5 templates; phi_p = exact Shapley. Marked reference_only when CLIP does
             not put the unfilled image in its own root.
      mech1  R_p = cos(E(X), E(rep)) - cos(E(X without p), E(rep)), rep = the group's
             representative (main); the same against the mean of the picks alongside;
             check = s - mean cos to the other four roots' poll photos. Spread over
             yourtake.K augmentations, base CLIP and the LoRA style CLIP.
    Writes round5/<design>/ablation.json and text.csv, mech1.csv."""
    import csv
    import torch
    import score as S
    _register()
    sh = SHOES[design]
    root, group, picks = sh["root"], sh["group"], sh["picks"]
    rk = f"{group}/{rep(root, group)}"
    out_dir = os.path.join(OUT, design)
    os.makedirs(out_dir, exist_ok=True)
    rng = np.random.default_rng(Y.SEED)

    text = []
    for fill in FILLS:
        sdir = __import__("bench").VARIANTS[fill][3]
        for n in IMAGES:
            z = np.load(os.path.join(C.RESULTS, design, sdir, n + ".npz"))
            v = z["v"]
            phi = S.shapley(v)
            pr = dict(zip([str(r) for r in z["roots"]], z["p_roots"].tolist()))
            recog = max(pr, key=pr.get) == root
            area = _area(design, n)
            vals = []
            for i, p in enumerate(C.PARTS):
                gone = area[p] == 0
                r, (lo, hi) = S.ci(S.loo(v, i), rng)
                f, (flo, fhi) = S.ci(phi[i], rng)
                vals.append(r)
                text.append({"fill": fill, "image": n, "part": p, "area_frac": area[p] / sum(area.values()),
                             "LOO": None if gone else r, "LOO_lo": None if gone else lo,
                             "LOO_hi": None if gone else hi, "shapley": None if gone else f,
                             "shapley_lo": None if gone else flo, "shapley_hi": None if gone else fhi,
                             "p_own_root": pr[root], "top_root": max(pr, key=pr.get),
                             "reference_only": not recog})
            for row, k in zip(text[-len(C.PARTS):], Y.rank([t["LOO"] for t in text[-len(C.PARTS):]])):
                row["LOO_rank"] = k
            allr, (alo, ahi) = S.ci(v[S.FULL] - v[0], rng)
            text.append({"fill": fill, "image": n, "part": "all", "LOO": allr, "LOO_lo": alo,
                         "LOO_hi": ahi, "p_own_root": pr[root], "top_root": max(pr, key=pr.get),
                         "reference_only": not recog})

    A = Y.augs(np.random.default_rng(Y.SEED))
    polls = {r: Y.poll_images(r) for r in C.ROOTS}
    mech, ctx = [], []
    for model in ("base", "lora"):
        enc = Y.Enc(Y.LORA if model == "lora" else None)
        pe = {r: dict(zip(polls[r], enc(list(polls[r].values())))) for r in C.ROOTS}
        refs = {"representative": pe[root][rk][None],
                "picks": np.stack([pe[root][f"{group}/{k}"] for k in picks])}
        others = np.stack([v for r in C.ROOTS if r != root for v in pe[r].values()])
        unpicked = np.stack([v for k, v in pe[root].items()
                             if k not in {f"{group}/{x}" for x in picks}])
        for n in IMAGES:
            area = _area(design, n)
            for fill in FILLS:
                ims = _images(design, n, fill)
                names = list(ims)
                E = enc([Y.apply(ims[m], a) for a in A for m in names]).reshape(len(A), len(names), -1)
                oth = (E @ others.T).mean(-1)
                if fill == FILLS[0]:
                    f0 = E[0, 0]
                    ctx.append({"model": model, "image": n,
                                "cos_representative": float(refs["representative"][0] @ f0),
                                "cos_picks": float((refs["picks"] @ f0).mean()),
                                "cos_unpicked_same_root": float((unpicked @ f0).mean()),
                                "cos_other_roots": float((others @ f0).mean())})
                for ref, Rm in refs.items():
                    s_ = (E @ Rm.T).mean(-1)
                    chk = s_ - oth
                    block = []
                    for i, p in enumerate(C.PARTS + ("all",), start=1):
                        gone = p != "all" and area[p] == 0
                        row = {"model": model, "image": n, "fill": fill, "reference": ref, "part": p}
                        for key, x in (("R", s_), ("check", chk)):
                            e = Y.summarise(x[:, 0] - x[:, i])
                            row.update({f"{key}_{k}": (None if gone else val) for k, val in e.items()})
                        block.append(row)
                    for row, k in zip(block[:-1], Y.rank([r["R_mean"] for r in block[:-1]])):
                        row["R_rank"] = k
                    mech += block
        del enc
        torch.cuda.empty_cache()

    res = {"design": design, "root": root, "group": group, "picks": picks, "representative": rk,
           "images": IMAGES, "fills": FILLS, "main": {"fill": "polygon", "effect": "LOO",
           "mech1_reference": "representative", "mech1_model": "base"},
           "text": text, "mech1": mech, "context": ctx}
    with open(os.path.join(out_dir, "ablation.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    for name, data in (("text", text), ("mech1", mech), ("context", ctx)):
        keys = list(dict.fromkeys(k for r in data for k in r))
        with open(os.path.join(out_dir, name + ".csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(data)
    print("wrote", out_dir)
    return res


if __name__ == "__main__":
    cmd, d = sys.argv[1], sys.argv[2]
    if cmd == "check":
        check(d)
    elif cmd == "check-side":
        check(d, os.path.join(C.RESULTS, d, "side", "r_side.png"))
    elif cmd == "measure":
        measure(d)
    elif cmd == "ablate":
        ablate(d)
