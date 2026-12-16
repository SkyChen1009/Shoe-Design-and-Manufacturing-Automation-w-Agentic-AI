"""S3 scoring: OpenCLIP root similarity under part fills (spec S3, §5, §6).

    python score.py measure <design> [<image> ...]   # LaMa fills + CLIP, -> scores/<image>.npz
    python score.py analyse                          # R~_p, Shapley, Δ_p, heads, CIs, CP4, CP5

Per image X (i2d, r_side, r_34; pilot also r_side_wb):

  s(X)      = cos(E_img(X), E_txt(t)) for the 5 root-only templates t
  v(S)      = s(X with every part outside S LaMa-filled)      S ⊆ 6 parts, all 64
  R_p       = v(N) − v(N∖{p})                                 (leave-one-out)
  R̃_p       = mean_t [ R_p(t) − mean_k (s(X) − s(LaMa(X, M'_k)))(t) ]
              M'_k: K = 20 random connected regions in the foreground, |M'| = |M_p|
  φ_p       = exact Shapley over the 64 v(S), per template, then averaged
  Δ_p       = R̃_p(i2d) − R̃_p(r_side)
  heads     = the same R̃_p with s replaced by the direct contribution of one
              attention head (Gandelsman et al. 2024) to s: L22.H1 shape,
              L22.H11 colour, L23.H12 texture (0-based layer index)

Uncertainty: bootstrap over templates × random draws (B = 2000, seed
config.SEED), BCa 95 % intervals; the jackknife for the acceleration leaves
out one template or one draw at a time.

Laces and unassigned pixels are never filled: they stay as they are in every
v(S) and every random control.
"""
import json
import os
import sys
import time
from itertools import combinations
from math import factorial

import numpy as np
import torch
from PIL import Image
from scipy import stats

import config as C

TEMPLATES = ("An image of a sneaker with {root} design", "A photo of a {root} sneaker",
             "A {root} style shoe", "A product photo of a {root} sneaker",
             "A sneaker that looks {root}")
K = 20
B = 2000
HEADS = ((22, 1, "shape"), (22, 11, "color"), (23, 12, "texture"))
CLIP_W = os.path.join(C.WEIGHTS, "open_clip_ViT-L-14_laion2b_s32b_b82k.bin")
BATCH = 8
IMAGES = {  # name: (image, foreground, masks dir)
    "i2d": ("side/i2d.png", "side/i2d_fg.png", "masks/i2d"),
    "r_side": ("side/r_side.png", "side/r_side_fg.png", "masks/r_side"),
    "r_34": ("threequarter/r_34.png", "threequarter/r_34_fg.png", "masks/r_34"),
    "r_side_wb": ("side/r_side_wb.png", "side/r_side_fg.png", "masks/r_side_wb"),
    "r_34_wb": ("threequarter/r_34_wb.png", "threequarter/r_34_fg.png", "masks/r_34_wb"),
}
NP = len(C.PARTS)
FULL = (1 << NP) - 1
LOW_VIS = 0.02


def images_for(design):
    names = ["i2d", "r_side", "r_34"]
    if design == C.PILOT:
        names.append("r_side_wb")
    return names


# ── CLIP with head contributions ───────────────────────────────────────
class Clip:
    def __init__(self, dev="cuda"):
        import open_clip
        self.dev = dev
        self.m, _, self.pre = open_clip.create_model_and_transforms("ViT-L-14", pretrained=CLIP_W)
        self.m = self.m.to(dev).eval()
        self.tok = open_clip.get_tokenizer("ViT-L-14")
        v = self.m.visual
        assert getattr(v, "pool_type", "tok") == "tok" and v.attn_pool is None
        self._x, self._post = {}, None
        for layer, _h, _n in HEADS:
            blk = v.transformer.resblocks[layer]
            assert isinstance(blk.ls_1, torch.nn.Identity)
            blk.attn.register_forward_pre_hook(self._grab(layer))
        v.ln_post.register_forward_pre_hook(self._grab_post)

    def _grab(self, layer):
        def f(_mod, args):
            self._x[layer] = args[0].detach()
        return f

    def _grab_post(self, _mod, args):
        x = args[0].detach()
        self._post = x[:, 0] if x.dim() == 3 else x

    @torch.no_grad()
    def text(self, root):
        t = self.m.encode_text(self.tok([s.format(root=root) for s in TEMPLATES]).to(self.dev))
        return t / t.norm(dim=-1, keepdim=True)                     # [5, 768]

    def _head(self, layer, h):
        """Direct contribution of head h in `layer` to the final (unnormalised)
        image embedding, through a linearised ln_post (Gandelsman et al.)."""
        v = self.m.visual
        att = v.transformer.resblocks[layer].attn
        x = self._x[layer]                                          # [N, L, C] (after ln_1)
        n, L, c = x.shape
        d = att.head_dim
        q, k, val = torch.nn.functional.linear(x, att.in_proj_weight, att.in_proj_bias).chunk(3, -1)
        sl = slice(h * d, (h + 1) * d)
        a = torch.softmax(torch.einsum("nd,nld->nl", q[:, 0, sl] * att.scale, k[:, :, sl]), -1)
        o = torch.einsum("nl,nld->nd", a, val[:, :, sl])                 # [N, d]
        contrib = o @ att.out_proj.weight[:, sl].T                       # [N, C]
        ln = v.ln_post
        post = self._post.float()
        sd = torch.sqrt(post.var(-1, unbiased=False, keepdim=True) + ln.eps)
        lin = ln.weight * (contrib - contrib.mean(-1, keepdim=True)) / sd
        return lin @ v.proj                                              # [N, 768]

    @torch.no_grad()
    def encode(self, imgs, txt):
        """imgs: list of HxWx3 uint8 -> (s [n, 5], heads [n, 3, 5])."""
        x = torch.stack([self.pre(Image.fromarray(i)) for i in imgs]).to(self.dev)
        e = self.m.encode_image(x).float()
        norm = e.norm(dim=-1, keepdim=True)
        s = (e / norm) @ txt.T
        hs = torch.stack([(self._head(lay, h) / norm) @ txt.T for lay, h, _n in HEADS], 1)
        return s.cpu().numpy(), hs.cpu().numpy()


# ── random same-area connected regions ────────────────────────────────
def random_region(fg, n, rng):
    """Connected region of exactly n foreground pixels: geodesic growth (3x3
    cross, inside the foreground) from a random seed, last ring cut at random."""
    import cv2
    ys, xs = np.nonzero(fg)
    for _ in range(50):
        i = rng.integers(len(xs))
        cur = np.zeros_like(fg)
        cur[ys[i], xs[i]] = True
        kern = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        f8 = fg.astype(np.uint8)
        while cur.sum() < n:
            nxt = (cv2.dilate(cur.astype(np.uint8), kern) & f8) > 0
            if nxt.sum() == cur.sum():
                break                                                # its component is too small
            if nxt.sum() >= n:
                ring = np.argwhere(nxt & ~cur)
                need = n - int(cur.sum())
                pick = ring[rng.choice(len(ring), need, replace=False)]
                cur[pick[:, 0], pick[:, 1]] = True
                break
            cur = nxt
        if cur.sum() == n:
            return cur
    raise RuntimeError("no connected region of that size")


# ── measurement ────────────────────────────────────────────────────────
def load_image(design, name, masks="masks"):
    """masks: the mask set's folder under results/<design>/ (bench.py variants)."""
    ip, fp, md = IMAGES[name]
    md = os.path.join(masks, os.path.basename(md))
    base = os.path.join(C.RESULTS, design)
    img = np.asarray(Image.open(os.path.join(base, ip)).convert("RGB"))
    fg = np.asarray(Image.open(os.path.join(base, fp)).convert("L")) > 127
    masks = np.stack([np.asarray(Image.open(os.path.join(base, md, p + ".png")).convert("L")) > 127
                      for p in C.PARTS])
    return img, fg, masks


def measure(design, name, clip, lama, txt_cache={}, masks="masks", out="scores"):
    """lama: any fill(img, grown_mask, grown=True) -> img (inpaint.py); the random
    controls use the same fill. masks / out: folders under results/<design>/."""
    from inpaint import grow
    root = C.DESIGNS[design][0]
    if root not in txt_cache:
        txt_cache[root] = clip.text(root)
    txt = txt_cache[root]
    img, fg, masks = load_image(design, name, masks)
    grown = np.stack([grow(m) for m in masks])
    out_name, out = out, C.out_dir(design, out, name)
    rng = np.random.default_rng([C.SEED, list(C.DESIGNS).index(design), list(IMAGES).index(name)])
    jobs = [("full", None)]
    for S in range(FULL):                                            # FULL itself is the original
        drop = [i for i in range(NP) if not S >> i & 1]
        jobs.append((("v", S), np.any(grown[drop], 0)))
    areas = masks.sum((1, 2))
    for i in range(NP):
        if areas[i] == 0:
            continue
        for k in range(K):
            jobs.append((("rnd", i, k), grow(random_region(fg, int(areas[i]), rng))))
    t0 = time.time()
    v = np.full((1 << NP, len(TEMPLATES)), np.nan)
    hv = np.full((1 << NP, len(HEADS), len(TEMPLATES)), np.nan)
    rnd = np.full((NP, K, len(TEMPLATES)), np.nan)
    hrnd = np.full((NP, K, len(HEADS), len(TEMPLATES)), np.nan)
    buf = []

    def flush():
        s, hs = clip.encode([b[1] for b in buf], txt)
        for (key, _im), si, hi in zip(buf, s, hs):
            if key == "full":
                v[FULL], hv[FULL] = si, hi
            elif key[0] == "v":
                v[key[1]], hv[key[1]] = si, hi
            else:
                rnd[key[1], key[2]], hrnd[key[1], key[2]] = si, hi
        buf.clear()

    for key, m in jobs:
        im = img if m is None else lama(img, m, grown=True)
        if key != "full" and key[0] == "v" and bin(key[1]).count("1") == NP - 1:
            p = C.PARTS[[i for i in range(NP) if not key[1] >> i & 1][0]]
            Image.fromarray(im).save(os.path.join(out, f"loo_{p}.png"))
        if key == ("v", 0):
            Image.fromarray(im).save(os.path.join(out, "all_parts_filled.png"))
        if key != "full" and key[0] == "rnd" and key[2] == 0:
            Image.fromarray(im).save(os.path.join(out, f"random_{C.PARTS[key[1]]}_0.png"))
        buf.append((key, im))
        if len(buf) == BATCH:
            flush()
    if buf:
        flush()
    np.savez(os.path.join(C.RESULTS, design, out_name, name + ".npz"), v=v, hv=hv, rnd=rnd,
             hrnd=hrnd, areas=areas, fg_area=fg.sum(), templates=np.array(TEMPLATES))
    dt = time.time() - t0
    print(design[:24], name, f"{len(jobs)} images in {dt:.0f}s", flush=True)
    return dt


# ── statistics ─────────────────────────────────────────────────────────
def bca(stat, theta, boots, jack, alpha=0.05):
    """BCa interval from bootstrap replicates and jackknife values."""
    boots = boots[np.isfinite(boots)]
    prop = np.clip((boots < theta).mean() + 0.5 * (boots == theta).mean(), 1e-6, 1 - 1e-6)
    z0 = stats.norm.ppf(prop)
    jm = jack.mean()
    num = ((jm - jack) ** 3).sum()
    den = 6 * (((jm - jack) ** 2).sum()) ** 1.5
    a = num / den if den > 0 else 0.0
    out = []
    for q in (alpha / 2, 1 - alpha / 2):
        z = stats.norm.ppf(q)
        adj = stats.norm.cdf(z0 + (z0 + z) / (1 - a * (z0 + z)))
        out.append(float(np.quantile(boots, adj)))
    return out


def rt(Rt, Rr, ti, ki):
    """R̃ for resampled template indices ti and draw indices ki.
    Rt [T]: leave-one-out drop per template; Rr [K, T]: random drops."""
    return float(np.mean(Rt[ti] - Rr[np.ix_(ki, ti)].mean(0)))


def rtilde_ci(Rt, Rr, rng):
    T, Kk = len(Rt), Rr.shape[0]
    allt, allk = np.arange(T), np.arange(Kk)
    theta = rt(Rt, Rr, allt, allk)
    boots = np.array([rt(Rt, Rr, rng.integers(T, size=T), rng.integers(Kk, size=Kk))
                      for _ in range(B)])
    jack = np.array([rt(Rt, Rr, np.delete(allt, j), allk) for j in range(T)]
                    + [rt(Rt, Rr, allt, np.delete(allk, j)) for j in range(Kk)])
    return theta, bca(None, theta, boots, jack)


def delta_ci(a, b, rng):
    """Δ = R̃(a) − R̃(b); templates paired, random draws resampled per image."""
    (Ra, Rra), (Rb, Rrb) = a, b
    T, Ka, Kb = len(Ra), Rra.shape[0], Rrb.shape[0]
    allt, ak, bk = np.arange(T), np.arange(Ka), np.arange(Kb)
    f = lambda ti, ki, kj: rt(Ra, Rra, ti, ki) - rt(Rb, Rrb, ti, kj)  # noqa: E731
    theta = f(allt, ak, bk)
    boots = []
    for _ in range(B):
        ti = rng.integers(T, size=T)
        boots.append(f(ti, rng.integers(Ka, size=Ka), rng.integers(Kb, size=Kb)))
    jack = ([f(np.delete(allt, j), ak, bk) for j in range(T)]
            + [f(allt, np.delete(ak, j), bk) for j in range(Ka)]
            + [f(allt, ak, np.delete(bk, j)) for j in range(Kb)])
    return theta, bca(None, theta, np.array(boots), np.array(jack))


def shapley(v):
    """v [64, T] -> φ [6, T], exact."""
    phi = np.zeros((NP, v.shape[1]))
    for p in range(NP):
        others = [i for i in range(NP) if i != p]
        for r in range(NP):
            w = factorial(r) * factorial(NP - r - 1) / factorial(NP)
            for sub in combinations(others, r):
                S = sum(1 << i for i in sub)
                phi[p] += w * (v[S | 1 << p] - v[S])
    return phi


def drops(v, rnd, p):
    """Per-template leave-one-out drop R_p(t) and random drops [K, T]."""
    loo = v[FULL] - v[FULL ^ (1 << p)]
    return loo, v[FULL][None] - rnd[p]


def judge(lo, hi, delta):
    if lo > delta:
        return "承載"
    if hi < -delta:
        return "抵消"
    if lo >= -delta and hi <= delta:
        return "不影響"
    return "無法判定"


def analyse():
    rng = np.random.default_rng(C.SEED)
    data = {}
    for d in C.DESIGNS:
        for n in images_for(d):
            f = os.path.join(C.RESULTS, d, "scores", n + ".npz")
            if os.path.exists(f):
                data[d, n] = dict(np.load(f))
    rows, head_rows, delta_rows = [], [], []
    point = {}
    for (d, n), z in data.items():
        phi = shapley(z["v"])
        for p in range(NP):
            area = float(z["areas"][p] / z["fg_area"])
            r = {"design": d, "root": C.DESIGNS[d][0], "feature": C.DESIGNS[d][1], "image": n,
                 "part": C.PARTS[p], "area": round(area, 4), "s_full": float(z["v"][FULL].mean())}
            if z["areas"][p] == 0:
                r.update(R_loo=np.nan, R_rand=np.nan, Rt=np.nan, lo=np.nan, hi=np.nan,
                         phi=0.0, phi_sd=0.0)
                rows.append(r)
                continue
            loo, rr = drops(z["v"], z["rnd"], p)
            th, (lo, hi) = rtilde_ci(loo, rr, rng)
            point[d, n, p] = (loo, rr)
            r.update(R_loo=float(loo.mean()), R_rand=float(rr.mean()), Rt=th, lo=lo, hi=hi,
                     rand_sd=float(rr.mean(1).std(ddof=1)),
                     phi=float(phi[p].mean()), phi_sd=float(phi[p].std(ddof=1)))
            rows.append(r)
            for hj, (lay, h, hn) in enumerate(HEADS):
                hv, hr = z["hv"][:, hj], z["hrnd"][:, :, hj]
                hloo, hrr = drops(hv, hr, p)
                hth, (hlo, hhi) = rtilde_ci(hloo, hrr, rng)
                head_rows.append({"design": d, "image": n, "part": C.PARTS[p],
                                  "head": f"L{lay}.H{h}", "role": hn, "Rt": hth, "lo": hlo,
                                  "hi": hhi, "s_head_full": float(hv[FULL].mean())})
        # efficiency check of the Shapley values
        eff = float(np.abs(phi.sum(0) - (z["v"][FULL] - z["v"][0])).max())
        assert eff < 1e-6, eff
    for d in C.DESIGNS:
        for p in range(NP):
            if (d, "i2d", p) in point and (d, "r_side", p) in point:
                th, (lo, hi) = delta_ci(point[d, "i2d", p], point[d, "r_side", p], rng)
                delta_rows.append({"design": d, "part": C.PARTS[p], "delta": th, "lo": lo, "hi": hi})
    # CP4: EEVEE vs Workbench ranking on the pilot side view
    cp = {}
    by = {(r["image"], r["part"]): r["Rt"] for r in rows if r["design"] == C.PILOT}
    if all(("r_side_wb", p) in by for p in C.PARTS):
        a = [by["r_side", p] for p in C.PARTS]
        b = [by["r_side_wb", p] for p in C.PARTS]
        tau, pval = stats.kendalltau(a, b)
        cp["CP4"] = {"kendall_tau": float(tau), "p": float(pval), "eevee": dict(zip(C.PARTS, a)),
                     "workbench": dict(zip(C.PARTS, b)), "threshold": 0.8,
                     "decision": "EEVEE（τ ≥ 0.8：兩引擎排序一致，依規格用 EEVEE）" if tau >= 0.8
                     else "EEVEE（τ < 0.8：引擎影響排序，依規格用 EEVEE）"}
    # CP5: δ = 2 × SD of the pilot's same-area random-mask R (pooled within area class)
    var, per = [], {}
    for n in ("i2d", "r_side", "r_34"):
        z = data.get((C.PILOT, n))
        if z is None:
            continue
        for p in range(NP):
            if z["areas"][p] == 0:
                continue
            rr = (z["v"][FULL][None] - z["rnd"][p]).mean(1)              # [K] template-mean R
            var.append(rr.var(ddof=1))
            per[f"{n}/{C.PARTS[p]}"] = float(np.sqrt(rr.var(ddof=1)))
    sd = float(np.sqrt(np.mean(var)))
    delta = 2 * sd
    cp["CP5"] = {"pooled_sd": sd, "delta": delta, "per_image_part_sd": per,
                 "how": "每個 pilot EEVEE 影像 × 部件：K=20 個同面積隨機遮罩的 R（模板平均）的 SD；"
                        "變異數取平均後開根號（pooled），δ = 2 × pooled SD；三雙鞋共用"}
    for r in rows:
        if np.isfinite(r["Rt"]):
            r["judge"] = judge(r["lo"], r["hi"], delta)
        else:
            r["judge"] = "無遮罩"
        r["low_vis"] = r["area"] < LOW_VIS
    for r in head_rows:
        r["judge"] = judge(r["lo"], r["hi"], delta)
    import csv
    os.makedirs(C.ROUND1, exist_ok=True)
    for fn, rs in (("scores.csv", rows), ("heads.csv", head_rows), ("delta.csv", delta_rows)):
        with open(os.path.join(C.ROUND1, fn), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rs[0]))
            w.writeheader()
            w.writerows(rs)
    with open(os.path.join(C.ROUND1, "checkpoints.json"), "w", encoding="utf-8") as f:
        json.dump(cp, f, indent=2, ensure_ascii=False)
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if not isinstance(vv, dict)}
                      for k, v in cp.items()}, ensure_ascii=False, indent=1))
    return rows, head_rows, delta_rows, cp


def run_all(designs=None, images=None):
    from inpaint import Lama
    designs = designs or [C.PILOT] + [d for d in C.DESIGNS if d != C.PILOT]
    clip, lama = Clip(), Lama()
    times = {}
    for d in designs:
        for n in images or images_for(d):
            times[f"{d}/{n}"] = measure(d, n, clip, lama)
    return times


if __name__ == "__main__":
    if sys.argv[1] == "measure":
        run_all([sys.argv[2]] if len(sys.argv) > 2 else None, sys.argv[3:] or None)
    else:
        analyse()
