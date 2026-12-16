"""Benchmarks (Sky, 2026-12-08): how much each method choice moves the result.

    python bench.py persam  [<design> ...]          spec S2 masks -> masks_persam/
    python bench.py wb      [<design> ...]          Workbench renders + polygon masks
    python bench.py measure <variant> [<design> ...] -> <design>/style_<variant>/
    python bench.py analyse                          -> bench/*.csv, bench/bench.json
    python bench.py report                           -> REPORT.md

Primary result = variant "polygon": Claude's seam polygons (annotate.py), LaMa,
EEVEE. Every other variant changes ONE thing:

  mask method   point   anatomical point prompts (round 1 masks)
                persam  the spec's S2 as written: PerSAM with the part sheet,
                        Grounded SAM + DINOv2 when PerSAM fails
  fill          mean    mean colour of a 15 px band around the mask
                blur    Gaussian blur, sigma 46 px (= 10 px at CLIP's 224 px)
                white   pure white
  engine        wb      Workbench renders at the EEVEE cameras (r_side_wb,
                        r_34_wb); same silhouette, so the polygon masks carry

Round 3: style score (score.py), no thresholds, no random controls; the
variants are compared by rank and sign, not by judgments.
"""
import csv
import json
import os
import shutil
import sys

import numpy as np
from PIL import Image
from scipy import stats

import config as C

PRIMARY = "polygon"
VARIANTS = {  # name: (mask folder, fill, images, scores folder, what it tests)
    "polygon": ("masks_polygon", "lama", ("i2d", "r_side", "r_34"), "style_polygon", "主結果"),
    "point": ("masks", "lama", ("i2d", "r_side", "r_34"), "style_point", "遮罩：點提示（第一輪）"),
    "persam": ("masks_persam", "lama", ("i2d", "r_side", "r_34"), "style_persam",
               "遮罩：規格 PerSAM→Grounded SAM"),
    "mean": ("masks_polygon", "mean", ("i2d", "r_side", "r_34"), "style_mean", "填補：周圍平均色"),
    "blur": ("masks_polygon", "blur", ("i2d", "r_side", "r_34"), "style_blur", "填補：高斯模糊"),
    "white": ("masks_polygon", "white", ("i2d", "r_side", "r_34"), "style_white", "填補：白色"),
    "wb": ("masks_polygon", "lama", ("r_side_wb", "r_34_wb"), "style_wb", "渲染：Workbench"),
}
BENCH = os.path.join(C.RESULTS, "bench")
WB_OF = {"r_side_wb": "r_side", "r_34_wb": "r_34"}     # engine benchmark pairs
IMG_FILES = {"i2d": ("side/i2d.png", "side/i2d_fg.png"),
             "r_side": ("side/r_side.png", "side/r_side_fg.png"),
             "r_34": ("threequarter/r_34.png", "threequarter/r_34_fg.png")}


# ── spec S2 masks: PerSAM, then Grounded SAM + DINOv2 ─────────────────
PROMPTS = {"upper": "side panel of the shoe upper", "vamp": "shoe vamp and tongue",
           "toe_box": "toe cap of the shoe", "counter": "heel counter and collar of the shoe",
           "eyelet": "eyelet stay with lace holes", "sole": "shoe sole"}
GD_BOX, GD_TEXT, GD_TOP = 0.20, 0.20, 5


class GroundingDino:
    def __init__(self, dev):
        from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor
        d = os.path.join(C.HF, "grounding-dino-base")
        self.dev = dev
        self.proc = AutoProcessor.from_pretrained(d)
        self.m = AutoModelForZeroShotObjectDetection.from_pretrained(d).to(dev).eval()

    def boxes(self, img, text):
        import torch
        with torch.no_grad():
            inp = self.proc(images=Image.fromarray(img), text=text.lower() + ".",
                            return_tensors="pt").to(self.dev)
            out = self.m(**inp)
        r = self.proc.post_process_grounded_object_detection(
            out, inp.input_ids, threshold=GD_BOX, text_threshold=GD_TEXT,
            target_sizes=[img.shape[:2]])[0]
        order = r["scores"].argsort(descending=True)[:GD_TOP]
        return [(r["boxes"][i].cpu().numpy(), float(r["scores"][i])) for i in order]


def persam(design):
    """The spec's S2 exactly: per part, PerSAM with the part sheet; when its mask
    is implausible (masks.plausible: 0.5-45 % of the shoe, >= 70 % on it), Grounded
    SAM boxes for the part's name -> SAM -> the candidate most like the part
    sheet by DINOv2. Overlaps go to the smaller part; the rest is unassigned."""
    import torch
    import annotate
    import masks as M
    sam, dino = M.Sam(), M.Dino()
    gd = GroundingDino(M.DEV)
    refs = {p: M.part_ref(design, p) for p in C.PARTS}
    prefs = {p: sam.persam_ref(*refs[p]) for p in C.PARTS}
    embs = {p: dino.embed(*refs[p]) for p in C.PARTS}
    base = os.path.join(C.RESULTS, design)
    rep = {"design": design, "method": "spec S2: PerSAM -> Grounded SAM + DINOv2", "images": {}}
    for name, (ip, fp) in IMG_FILES.items():
        img = M.load(os.path.join(base, ip))
        fg = M.load(os.path.join(base, fp), "L") > 127
        sam.set_image(img)
        raw, info = {}, {}
        for p in C.PARTS:
            m = sam.persam(prefs[p], fg) & fg
            if M.plausible(m, fg):
                raw[p], info[p] = m, {"method": "PerSAM"}
                continue
            best, how = None, {"method": "none", "persam_share": round(M.share(m, fg), 4)}
            for box, bs in gd.boxes(img, PROMPTS[p]):
                with torch.no_grad():
                    ms, sc, _l, _ = sam.p.predict(box=box[None], multimask_output=True)
                for k in range(len(sc)):
                    c = ms[k].astype(bool) & fg
                    if not M.plausible(c, fg):
                        continue
                    e = dino.embed(img, c)
                    sim = float(e @ embs[p]) if e is not None else -1
                    if best is None or sim > best[0]:
                        best = (sim, c)
                        how = {"method": "Grounded SAM", "box_score": round(bs, 3),
                               "dinov2_sim": round(sim, 4), "persam_share": round(M.share(m, fg), 4)}
            raw[p], info[p] = (best[1] if best else np.zeros_like(fg)), how
        L = np.full(fg.shape, -1, np.int8)                  # larger first, smaller wins
        for p in sorted(C.PARTS, key=lambda q: -raw[q].sum()):
            L[raw[p]] = C.PARTS.index(p)
        L[~fg] = -2
        d = C.out_dir(design, "masks_persam", name)
        for i, p in enumerate(C.PARTS):
            m = L == i
            Image.fromarray((m * 255).astype(np.uint8)).save(os.path.join(d, p + ".png"))
            info[p]["area"] = round(float(m.sum() / fg.sum()), 4)
        un = L == -1
        Image.fromarray((un * 255).astype(np.uint8)).save(os.path.join(d, "unassigned.png"))
        rep["images"][name] = {"parts": info, "unassigned": round(float(un.sum() / fg.sum()), 4)}
        annotate.overlay(img, L, info, name, os.path.join(C.out_dir(design, "masks_persam"),
                                                          f"overlay_{name}.png"))
        print(design[:24], name, {p: (info[p]["method"], info[p]["area"]) for p in C.PARTS},
              flush=True)
    with open(os.path.join(C.out_dir(design, "masks_persam"), "masks.json"), "w",
              encoding="utf-8") as f:
        json.dump(rep, f, indent=2, ensure_ascii=False)
    return rep


# ── engine benchmark: Workbench at the EEVEE cameras ──────────────────
def wb(design):
    import align
    import render as R
    base = os.path.join(C.RESULTS, design)
    with open(os.path.join(base, "side", "align.json"), encoding="utf-8") as f:
        al = json.load(f)
    jobs = []
    side, tq = os.path.join(base, "side"), os.path.join(base, "threequarter")
    if not os.path.exists(os.path.join(side, "r_side_wb.png")):
        jobs.append({"out": os.path.join(side, "r_side_wb.raw.png"), "az": al["yaw_side"],
                     "engine": "WORKBENCH", "res": C.RES, **al["camera_side"]})
    if not os.path.exists(os.path.join(tq, "r_34_wb.png")):
        jobs.append({"out": os.path.join(tq, "r_34_wb.raw.png"), "az": al["yaw_34"],
                     "elev": al["elev_34"], "engine": "WORKBENCH", "res": C.RES, **al["camera_34"]})
    if jobs:
        R.run(C.mesh_glb(design), jobs)
    rep = {}
    for d, stem, ee in ((side, "r_side_wb", "r_side"), (tq, "r_34_wb", "r_34")):
        raw = os.path.join(d, stem + ".raw.png")
        if os.path.exists(raw):
            align.on_white(raw).save(os.path.join(d, stem + ".png"))
            align.save_mask(align.alpha_fg(raw), os.path.join(d, stem + "_fg.png"))
            os.remove(raw)
        a = np.asarray(Image.open(os.path.join(d, stem + "_fg.png")).convert("L")) > 127
        b = np.asarray(Image.open(os.path.join(d, ee + "_fg.png")).convert("L")) > 127
        rep[stem] = {"silhouette_iou_vs_eevee": round(align.iou(a, b), 5)}
        src = os.path.join(base, "masks_polygon", ee)
        dst = os.path.join(base, "masks_polygon", stem)
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src, dst)
    print(design[:24], rep, flush=True)
    return rep


# ── measuring ──────────────────────────────────────────────────────────
def fill_for(kind):
    import inpaint as I
    return {"lama": I.Lama, "mean": I.Mean, "blur": I.Blur, "white": I.White}[kind]()


def measure(variant, designs=None):
    import score as S
    mdir, kind, images, sdir, _what = VARIANTS[variant]
    clip, fill = S.Clip(), fill_for(kind)
    times = {}
    for d in designs or list(C.DESIGNS):
        for n in images:
            if kind == "mean":
                fill.fg = np.asarray(Image.open(os.path.join(C.RESULTS, d, S.IMAGES[n][1]))
                                     .convert("L")) > 127
            times[f"{d}/{n}"] = S.measure(d, n, clip, fill, masks=mdir, out=sdir)
    return times


# ── analysis ───────────────────────────────────────────────────────────
def load_scores(variant):
    _m, _k, images, sdir, _w = VARIANTS[variant]
    out = {}
    for d in C.DESIGNS:
        for n in images:
            f = os.path.join(C.RESULTS, d, sdir, n + ".npz")
            if os.path.exists(f):
                out[d, n] = dict(np.load(f))
    return out


def ranks(values):
    """1 = largest; NaN stays unranked."""
    order = sorted((v, i) for i, v in enumerate(values) if np.isfinite(v))[::-1]
    r = [np.nan] * len(values)
    for k, (_v, i) in enumerate(order):
        r[i] = k + 1
    return r


def analyse_variant(variant, rng, heads=False):
    import score as S
    data = load_scores(variant)
    if not data:
        return None
    rows, irows, hrows, per = [], [], [], {}
    for (d, n), z in data.items():
        v = z["v"]
        phi = S.shapley(v)
        eff = float(np.abs(phi.sum(0) - (v[S.FULL] - v[0])).max())
        assert eff < 1e-6, eff
        p_roots = dict(zip([str(r) for r in z["roots"]], z["p_roots"].tolist()))
        root = C.DESIGNS[d][0]
        allr, (alo, ahi) = S.ci(v[S.FULL] - v[0], rng)
        irows.append({"variant": variant, "design": d, "root": root, "image": n,
                      "s_full": float(v[S.FULL].mean()), "all_removed": allr,
                      "all_lo": alo, "all_hi": ahi, "p_own": p_roots[root],
                      "top_root": max(p_roots, key=p_roots.get),
                      **{f"p_{r}": p for r, p in p_roots.items()}})
        cell = []
        for p in range(S.NP):
            r = {"variant": variant, "design": d, "root": root, "image": n, "part": C.PARTS[p],
                 "area": round(float(z["areas"][p] / z["fg_area"]), 4)}
            if z["areas"][p] == 0:
                r.update(R=np.nan, lo=np.nan, hi=np.nan, phi=np.nan)
            else:
                x = S.loo(v, p)
                per[d, n, p] = x
                th, (lo, hi) = S.ci(x, rng)
                r.update(R=th, lo=lo, hi=hi, phi=float(phi[p].mean()))
            cell.append(r)
            if heads and z["areas"][p]:
                for hj, (lay, h, hn) in enumerate(S.HEADS):
                    hth, (hlo, hhi) = S.ci(S.loo(z["hv"][:, hj], p), rng)
                    hrows.append({"design": d, "image": n, "part": C.PARTS[p],
                                  "head": f"L{lay}.H{h}", "role": hn, "R": hth, "lo": hlo, "hi": hhi})
        for r, k in zip(cell, ranks([c["R"] for c in cell])):
            r["rank"] = k
        rows += cell
    drows = []
    for d in C.DESIGNS:
        for p in range(S.NP):
            if (d, "i2d", p) in per and (d, "r_side", p) in per:
                th, (lo, hi) = S.ci(per[d, "i2d", p] - per[d, "r_side", p], rng)
                drows.append({"variant": variant, "design": d, "part": C.PARTS[p],
                              "Delta": th, "lo": lo, "hi": hi})
    return {"rows": rows, "images": irows, "heads": hrows, "delta_rows": drows}


def ratio_ci(num, den, rng):
    """mean(num) / mean(den) over templates and its 95 % BCa interval."""
    import score as S
    T = len(num)
    theta = float(num.mean() / den.mean())
    boots = []
    for _ in range(S.B):
        i = rng.integers(T, size=T)
        boots.append(num[i].mean() / den[i].mean())
    jack = np.array([np.delete(num, j).mean() / np.delete(den, j).mean() for j in range(T)])
    return theta, S.bca(theta, np.array(boots), jack)


def across(variant, rng):
    """Round 4 (Sky, 2026-12-08): the three shoes side by side -- for each shoe,
    how much each part carries its own root's style. Per shoe x part, over the
    shoe's three images (i2d, r_side, r_34; templates paired):
      phi    Shapley value, mean of the three images   (x 1e-3 in the report)
      R      leave-one-out drop, mean of the three images
      share  phi / the shoe's whole-part effect v(FULL) - v(empty), i.e. the
             part's share of everything the six parts carry together
    and per part the difference between every two shoes (A - B, templates
    paired). No thresholds: values, 95 % BCa intervals and ranks only."""
    import score as S
    data = load_scores(variant)
    images = VARIANTS[variant][2]
    shoes = [d for d in C.DESIGNS if all((d, n) in data for n in images)]
    if not shoes:
        return None
    prim = data if variant == PRIMARY else load_scores(PRIMARY)   # a part the shoe does not
    phi, loo, tot, full = {}, {}, {}, {}                         # have (polygons) stays empty
    for d in shoes:
        vs = [data[d, n]["v"] for n in images]
        tot[d] = np.mean([v[S.FULL] - v[0] for v in vs], 0)
        full[d] = np.mean([v[S.FULL] for v in vs], 0)
        ph = np.mean([S.shapley(v) for v in vs], 0)                # [6, T]
        for p in range(S.NP):
            if all(data[d, n]["areas"][p] > 0 and (d, n) in prim and prim[d, n]["areas"][p] > 0
                   for n in images):
                phi[d, p] = ph[p]
                loo[d, p] = np.mean([S.loo(v, p) for v in vs], 0)
    rows, shoe_rows, pair_rows = [], [], []
    for d in shoes:
        t, (tlo, thi) = S.ci(tot[d], rng)
        f, (flo, fhi) = S.ci(full[d], rng)
        fr, (frlo, frhi) = ratio_ci(tot[d], full[d], rng)
        shoe_rows.append({"variant": variant, "design": d, "root": C.DESIGNS[d][0],
                          "feature": C.DESIGNS[d][1], "s_full": f, "s_lo": flo, "s_hi": fhi,
                          "all_removed": t, "all_lo": tlo, "all_hi": thi,
                          "all_over_full": fr, "aof_lo": frlo, "aof_hi": frhi})
        cell = []
        for p in range(S.NP):
            r = {"variant": variant, "design": d, "root": C.DESIGNS[d][0], "part": C.PARTS[p],
                 "area": round(float(np.mean([data[d, n]["areas"][p] / data[d, n]["fg_area"]
                                              for n in images])), 4)}
            if (d, p) not in phi:
                r.update(phi=np.nan, phi_lo=np.nan, phi_hi=np.nan, R=np.nan, R_lo=np.nan,
                         R_hi=np.nan, share=np.nan, share_lo=np.nan, share_hi=np.nan)
            else:
                a, (alo, ahi) = S.ci(phi[d, p], rng)
                b, (blo, bhi) = S.ci(loo[d, p], rng)
                s, (slo, shi) = ratio_ci(phi[d, p], tot[d], rng)
                r.update(phi=a, phi_lo=alo, phi_hi=ahi, R=b, R_lo=blo, R_hi=bhi,
                         share=s, share_lo=slo, share_hi=shi)
            cell.append(r)
        for r, k in zip(cell, ranks([c["phi"] for c in cell])):
            r["rank_in_shoe"] = k
        rows += cell
    for p in C.PARTS:
        cs = [r for r in rows if r["part"] == p]
        for r, k in zip(cs, ranks([c["phi"] for c in cs])):
            r["rank_across_shoes"] = k
        for r, k in zip(cs, ranks([c["share"] for c in cs])):
            r["rank_share_across_shoes"] = k
    pi = C.PARTS.index
    for p in C.PARTS:
        for i, a in enumerate(shoes):
            for b in shoes[i + 1:]:
                if (a, pi(p)) in phi and (b, pi(p)) in phi:
                    th, (lo, hi) = S.ci(phi[a, pi(p)] - phi[b, pi(p)], rng)
                    pair_rows.append({"variant": variant, "part": p, "A": a, "B": b,
                                      "phi_A_minus_B": th, "lo": lo, "hi": hi})
    return {"rows": rows, "shoes": shoe_rows, "pairs": pair_rows}


def mask_iou():
    """Each mask set against the polygons, per design × image × part."""
    out = []
    for d in C.DESIGNS:
        for n in IMG_FILES:
            for p in C.PARTS:
                ref = os.path.join(C.RESULTS, d, "masks_polygon", n, p + ".png")
                a = np.asarray(Image.open(ref).convert("L")) > 127
                for v, folder in (("point", "masks"), ("persam", "masks_persam")):
                    f = os.path.join(C.RESULTS, d, folder, n, p + ".png")
                    if not os.path.exists(f):
                        continue
                    b = np.asarray(Image.open(f).convert("L")) > 127
                    u = (a | b).sum()
                    out.append({"variant": v, "design": d, "image": n, "part": p,
                                "iou": round(float((a & b).sum() / u), 4) if u else np.nan})
    return out


def compare(base, other, pair=None):
    """How far `other` moves the primary result, over the cells both have; pair
    maps an image of `other` to the image of `base` it stands for (engine)."""
    pair = pair or {}
    b = {(r["design"], r["image"], r["part"]): r for r in base if np.isfinite(r["R"])}
    cells = []
    for r in other:
        k = (r["design"], pair.get(r["image"], r["image"]), r["part"])
        if k in b and np.isfinite(r["R"]):
            cells.append((b[k], r))
    if not cells:
        return None
    x = np.array([c[0]["R"] for c in cells])
    y = np.array([c[1]["R"] for c in cells])
    taus, top = [], []
    groups = {}
    for c0, c1 in cells:
        groups.setdefault((c0["design"], c0["image"]), []).append((c0, c1))
    for g in groups.values():
        if len(g) >= 3:
            taus.append(stats.kendalltau([a["R"] for a, _ in g], [o["R"] for _, o in g])[0])
            top.append(max(g, key=lambda t: t[0]["R"])[0]["part"] == max(g, key=lambda t: t[1]["R"])[1]["part"])
    return {"cells": len(cells), "images": len(groups),
            "spearman": float(stats.spearmanr(x, y)[0]), "pearson": float(stats.pearsonr(x, y)[0]),
            "sign_agree": float(np.mean(np.sign(x) == np.sign(y))),
            "kendall_tau_mean": float(np.nanmean(taus)) if taus else np.nan,
            "top_part_agree": float(np.mean(top)) if top else np.nan,
            "scale_ratio": float(np.median(np.abs(y)) / max(1e-12, np.median(np.abs(x))))}


def write_csv(name, rows):
    if not rows:
        return
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(BENCH, name), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def analyse():
    os.makedirs(BENCH, exist_ok=True)
    rng = np.random.default_rng(C.SEED)
    res = {v: analyse_variant(v, rng, heads=(v == PRIMARY)) for v in VARIANTS}
    res = {v: r for v, r in res.items() if r}
    write_csv("cells.csv", [r for v in res for r in res[v]["rows"]])
    write_csv("images.csv", [r for v in res for r in res[v]["images"]])
    write_csv("delta.csv", [r for v in res for r in res[v]["delta_rows"]])
    write_csv("heads.csv", res[PRIMARY]["heads"])
    write_csv("mask_iou.csv", mask_iou())
    base = res[PRIMARY]["rows"]
    summary = []
    for v, r in res.items():
        if v == PRIMARY:
            continue
        c = compare(base, r["rows"], WB_OF if v == "wb" else None)
        if c:
            summary.append({"variant": v, "what": VARIANTS[v][4], **c})
    write_csv("summary.csv", summary)
    acr = {v: across(v, rng) for v in res if VARIANTS[v][2] == VARIANTS[PRIMARY][2]}
    acr = {v: a for v, a in acr.items() if a}
    write_csv("across.csv", [r for a in acr.values() for r in a["rows"]])
    write_csv("across_shoes.csv", [r for a in acr.values() for r in a["shoes"]])
    write_csv("across_pairs.csv", [r for a in acr.values() for r in a["pairs"]])
    with open(os.path.join(BENCH, "bench.json"), "w", encoding="utf-8") as f:
        json.dump({"variants": {v: len(r["rows"]) for v, r in res.items()}, "summary": summary},
                  f, indent=2, ensure_ascii=False, default=float)
    for s in summary:
        print(s["variant"], {k: (round(x, 3) if isinstance(x, float) else x) for k, x in s.items()
                             if k not in ("variant", "what")})
    return res, summary


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "persam":
        for d in sys.argv[2:] or list(C.DESIGNS):
            persam(d)
    elif what == "wb":
        for d in sys.argv[2:] or list(C.DESIGNS):
            wb(d)
    elif what == "measure":
        print(measure(sys.argv[2], sys.argv[3:] or None))
    elif what == "analyse":
        analyse()
    elif what == "report":
        import bench_report
        bench_report.run()
