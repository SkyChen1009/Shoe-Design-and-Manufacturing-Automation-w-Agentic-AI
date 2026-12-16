"""Benchmark round (Sky, 2026-12-08): how much each method choice moves the result.

    python bench.py persam  [<design> ...]          spec S2 masks -> masks_persam/
    python bench.py wb      [<design> ...]          Workbench renders + polygon masks
    python bench.py measure <variant> [<design> ...] -> <design>/scores_<variant>/
    python bench.py analyse                          -> bench/*.csv, bench/bench.json
    python bench.py report                           -> REPORT.md

Primary result = variant "polygon": Claude's seam polygons (annotate.py), LaMa,
EEVEE. Every other variant changes ONE thing:

  mask method   point   anatomical point prompts (round 1, scores/ reused)
                persam  the spec's S2 as written: PerSAM with the part sheet,
                        Grounded SAM + DINOv2 when PerSAM fails
  fill          mean    mean colour of a 15 px band around the mask
                blur    Gaussian blur, sigma 46 px (= 10 px at CLIP's 224 px)
                white   pure white
  engine        wb      Workbench renders at the EEVEE cameras (r_side_wb,
                        r_34_wb); same silhouette, so the polygon masks carry
  delta         (analysis only) 1x / 2x / 3x the pooled SD, and a per-image delta

The random same-area controls always use the variant's own fill.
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
    "polygon": ("masks_polygon", "lama", ("i2d", "r_side", "r_34"), "scores_polygon", "主結果"),
    "point": ("masks", "lama", ("i2d", "r_side", "r_34"), "scores", "遮罩：點提示（第一輪）"),
    "persam": ("masks_persam", "lama", ("i2d", "r_side", "r_34"), "scores_persam",
               "遮罩：規格 PerSAM→Grounded SAM"),
    "mean": ("masks_polygon", "mean", ("i2d", "r_side", "r_34"), "scores_mean", "填補：周圍平均色"),
    "blur": ("masks_polygon", "blur", ("i2d", "r_side", "r_34"), "scores_blur", "填補：高斯模糊"),
    "white": ("masks_polygon", "white", ("i2d", "r_side", "r_34"), "scores_white", "填補：白色"),
    "wb": ("masks_polygon", "lama", ("r_side_wb", "r_34_wb"), "scores_wb", "渲染：Workbench"),
}
BENCH = os.path.join(C.RESULTS, "bench")
WB_OF = {"r_side_wb": "r_side", "r_34_wb": "r_34"}     # engine benchmark pairs
DELTA_MULT = (1, 2, 3)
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
    if sdir == "scores":
        print(variant, "reuses round-1 scores/; nothing to measure")
        return {}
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


def pooled_sd(data, design=None, image=None):
    """SD of the template-mean R of the K random masks, variance pooled over the
    (image, part) cells given (spec CP5 rule)."""
    import score as S
    var = []
    for (d, n), z in data.items():
        if (design and d != design) or (image and n != image):
            continue
        for p in range(S.NP):
            if z["areas"][p] == 0:
                continue
            rr = (z["v"][S.FULL][None] - z["rnd"][p]).mean(1)
            var.append(rr.var(ddof=1))
    return float(np.sqrt(np.mean(var))) if var else float("nan")


def analyse_variant(variant, rng, heads=False):
    import score as S
    data = load_scores(variant)
    if not data:
        return None
    sd = pooled_sd(data, design=C.PILOT)                 # spec: the pilot fixes delta
    delta = 2 * sd
    rows, hrows, point = [], [], {}
    for (d, n), z in data.items():
        phi = S.shapley(z["v"])
        sd_img = pooled_sd(data, design=d, image=n)
        for p in range(S.NP):
            r = {"variant": variant, "design": d, "root": C.DESIGNS[d][0], "image": n,
                 "part": C.PARTS[p], "area": round(float(z["areas"][p] / z["fg_area"]), 4),
                 "s_full": float(z["v"][S.FULL].mean()), "delta": delta, "sd_image": sd_img}
            if z["areas"][p] == 0:
                r.update(Rt=np.nan, lo=np.nan, hi=np.nan, R_loo=np.nan, R_rand=np.nan,
                         phi=0.0, judge="無遮罩")
                rows.append(r)
                continue
            loo, rr = S.drops(z["v"], z["rnd"], p)
            th, (lo, hi) = S.rtilde_ci(loo, rr, rng)
            point[d, n, p] = (loo, rr)
            r.update(Rt=th, lo=lo, hi=hi, R_loo=float(loo.mean()), R_rand=float(rr.mean()),
                     phi=float(phi[p].mean()), judge=S.judge(lo, hi, delta))
            for m in DELTA_MULT:
                r[f"judge_{m}sd"] = S.judge(lo, hi, m * sd)
            r["judge_img"] = S.judge(lo, hi, 2 * sd_img)
            rows.append(r)
            if heads:
                for hj, (lay, h, hn) in enumerate(S.HEADS):
                    hloo, hrr = S.drops(z["hv"][:, hj], z["hrnd"][:, :, hj], p)
                    hth, (hlo, hhi) = S.rtilde_ci(hloo, hrr, rng)
                    hrows.append({"design": d, "image": n, "part": C.PARTS[p],
                                  "head": f"L{lay}.H{h}", "role": hn, "Rt": hth, "lo": hlo,
                                  "hi": hhi, "judge": S.judge(hlo, hhi, delta)})
        eff = float(np.abs(phi.sum(0) - (z["v"][S.FULL] - z["v"][0])).max())
        assert eff < 1e-6, eff
    drows = []
    for d in C.DESIGNS:
        for p in range(S.NP):
            if (d, "i2d", p) in point and (d, "r_side", p) in point:
                th, (lo, hi) = S.delta_ci(point[d, "i2d", p], point[d, "r_side", p], rng)
                drows.append({"variant": variant, "design": d, "part": C.PARTS[p], "Delta": th,
                              "lo": lo, "hi": hi, "judge": S.judge(lo, hi, delta)})
    return {"rows": rows, "heads": hrows, "delta_rows": drows, "sd": sd, "delta": delta}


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
    """Agreement of `other` with `base` over the cells both have; pair maps an
    image of `other` to the image of `base` it stands for (engine benchmark)."""
    pair = pair or {}
    b = {(r["design"], r["image"], r["part"]): r for r in base if np.isfinite(r["Rt"])}
    cells = []
    for r in other:
        k = (r["design"], pair.get(r["image"], r["image"]), r["part"])
        if k in b and np.isfinite(r["Rt"]):
            cells.append((b[k], r))
    if not cells:
        return None
    x = np.array([c[0]["Rt"] for c in cells])
    y = np.array([c[1]["Rt"] for c in cells])
    jb = [c[0]["judge"] for c in cells]
    jo = [c[1]["judge"] for c in cells]
    taus = []
    groups = {}
    for c0, c1 in cells:
        groups.setdefault((c0["design"], c0["image"]), []).append((c0["Rt"], c1["Rt"]))
    for g in groups.values():
        if len(g) >= 3:
            taus.append(stats.kendalltau([a for a, _ in g], [bb for _, bb in g])[0])
    return {"cells": len(cells), "judge_agree": float(np.mean([a == bb for a, bb in zip(jb, jo)])),
            "kappa": kappa(jb, jo), "spearman": float(stats.spearmanr(x, y)[0]),
            "pearson": float(stats.pearsonr(x, y)[0]),
            "sign_agree": float(np.mean(np.sign(x) == np.sign(y))),
            "kendall_tau_mean": float(np.nanmean(taus)) if taus else np.nan,
            "scale_ratio": float(np.median(np.abs(y)) / max(1e-12, np.median(np.abs(x)))),
            "carry_base": int(sum(j == "承載" for j in jb)), "carry_other": int(sum(j == "承載" for j in jo)),
            "undecided_other": int(sum(j == "無法判定" for j in jo))}


def kappa(a, b):
    labs = sorted(set(a) | set(b))
    n = len(a)
    po = np.mean([x == y for x, y in zip(a, b)])
    pe = sum((a.count(l) / n) * (b.count(l) / n) for l in labs)
    return float((po - pe) / (1 - pe)) if pe < 1 else 1.0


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
    cells = [r for v in res for r in res[v]["rows"]]
    write_csv("cells.csv", cells)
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
            summary.append({"variant": v, "what": VARIANTS[v][4], "delta": r["delta"], **c})
    # δ sensitivity on the primary
    sens = []
    for key, lab in [(f"judge_{m}sd", f"δ = {m}×SD") for m in DELTA_MULT] + [("judge_img", "δ = 2×SD（每張圖自己的）")]:
        js = [r[key] for r in base if key in r]
        sens.append({"rule": lab, **{j: js.count(j) for j in ("承載", "抵消", "不影響", "無法判定")},
                     "agree_with_2sd": float(np.mean([r[key] == r["judge_2sd"] for r in base if key in r]))})
    write_csv("summary.csv", summary)
    write_csv("delta_sensitivity.csv", sens)
    meta = {v: {"pooled_sd": r["sd"], "delta": r["delta"], "cells": len(r["rows"])}
            for v, r in res.items()}
    with open(os.path.join(BENCH, "bench.json"), "w", encoding="utf-8") as f:
        json.dump({"variants": meta, "summary": summary, "delta_sensitivity": sens}, f, indent=2,
                  ensure_ascii=False, default=float)
    print(json.dumps(meta, indent=1, default=float))
    for s in summary:
        print(s["variant"], {k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()
                             if k not in ("variant", "what")})
    print(json.dumps(sens, ensure_ascii=False))
    return res, summary, sens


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
