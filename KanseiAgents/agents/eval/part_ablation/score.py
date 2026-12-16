"""S3 scoring: OpenCLIP style score under part fills (round 3, 2026-12-08).

    python bench.py measure <variant> [<design> ...]   (bench.py drives this file)

Per image X:

  s(X)    = mean over the 5 paired templates t of
            cos(E_img(X), E_txt(t_root)) − cos(E_img(X), E_txt(t_plain))
            t_root "A photo of a retro sneaker", t_plain "A photo of a sneaker".
            The plain sentence takes out "looks like a clean sneaker photo":
            with the root sentence alone, a shoe with every part filled scored
            HIGHER than the shoe (round 2 check), because the fill reads as a
            clean product shot.
  v(S)    = s(X with every part outside S filled)        S ⊆ 6 parts, all 64
  R_p     = v(N) − v(N∖{p})   leave-one-out drop; > 0: the part carries the root
  φ_p     = exact Shapley over the 64 v(S)
  Δ_p     = R_p(i2d) − R_p(r_side), templates paired
  p_root  = CLIP's root probabilities for the unfilled image, softmax over the
            5 roots of the root-sentence similarity (does CLIP see the root?)
  heads   = R_p with s replaced by the direct contribution of one attention head
            (Gandelsman et al. 2024): L22.H1 shape, L22.H11 colour, L23.H12 texture

No thresholds and no random same-area controls (Sky, 2026-12-08): each effect is
reported with its 95 % BCa interval over the 5 templates and its rank inside the
image.

Laces and unassigned pixels are never filled: they stay as they are in every v(S).
"""
import os
import time
from itertools import combinations
from math import factorial

import numpy as np
import torch
from PIL import Image
from scipy import stats

import config as C

PAIRS = (("An image of a sneaker with {root} design", "An image of a sneaker"),
         ("A photo of a {root} sneaker", "A photo of a sneaker"),
         ("A {root} style shoe", "A shoe"),
         ("A product photo of a {root} sneaker", "A product photo of a sneaker"),
         ("A sneaker that looks {root}", "A sneaker"))
TEMPLATES = tuple(a for a, _ in PAIRS)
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
    def _sent(self, sentences):
        t = self.m.encode_text(self.tok(list(sentences)).to(self.dev)).float()
        return t / t.norm(dim=-1, keepdim=True)

    def text(self, root):
        """[5, 768] style directions: root sentence minus its plain twin, so that
        (unit image embedding) @ text.T is s(X) per template."""
        return (self._sent(a.format(root=root) for a, _ in PAIRS)
                - self._sent(b for _, b in PAIRS))

    @torch.no_grad()
    def recognise(self, img):
        """CLIP's probability of each root (config.ROOTS) for one image: softmax
        over the roots of the root-sentence similarity, per template, averaged."""
        x = self.pre(Image.fromarray(img))[None].to(self.dev)
        e = self.m.encode_image(x).float()
        e = e / e.norm(dim=-1, keepdim=True)
        cos = torch.stack([(e @ self._sent(a.format(root=r) for a, _ in PAIRS).T)[0]
                           for r in C.ROOTS])                       # [roots, 5]
        p = torch.softmax(self.m.logit_scale.exp() * cos, 0).mean(1)
        return p.cpu().numpy()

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


# ── measurement ────────────────────────────────────────────────────────
def load_image(design, name, masks="masks"):
    """masks: the mask set's folder under results/<design>/ (bench.py variants)."""
    ip, fp, md = IMAGES[name]
    md = os.path.join(masks, os.path.basename(md))
    base = os.path.join(C.RESULTS, design)
    img = np.asarray(Image.open(os.path.join(base, ip)).convert("RGB"))
    fg = np.asarray(Image.open(os.path.join(base, fp)).convert("L")) > 127
    read = lambda n: np.asarray(Image.open(os.path.join(base, md, n + ".png")).convert("L")) > 127  # noqa: E731
    masks = np.stack([read(p) for p in C.PARTS])
    keep = np.zeros_like(fg)                       # laces + unassigned: never filled
    for n in ("laces", "unassigned"):
        if os.path.exists(os.path.join(base, md, n + ".png")):
            keep |= read(n)
    return img, fg, masks, keep


def measure(design, name, clip, fill, txt_cache={}, masks="masks", out="style"):
    """fill: any fill(img, grown_mask, grown=True) -> img (inpaint.py).
    masks / out: folders under results/<design>/."""
    from inpaint import grow
    root = C.DESIGNS[design][0]
    if root not in txt_cache:
        txt_cache[root] = clip.text(root)
    txt = txt_cache[root]
    img, fg, masks, keep = load_image(design, name, masks)
    grown = np.stack([grow(m) for m in masks])
    out_name, out = out, C.out_dir(design, out, name)
    jobs = [("full", None)]
    for S in range(FULL):                                            # FULL itself is the original
        drop = [i for i in range(NP) if not S >> i & 1]
        jobs.append((S, np.any(grown[drop], 0)))
    t0 = time.time()
    v = np.full((1 << NP, len(PAIRS)), np.nan)
    hv = np.full((1 << NP, len(HEADS), len(PAIRS)), np.nan)
    buf = []

    def flush():
        s, hs = clip.encode([b[1] for b in buf], txt)
        for (key, _im), si, hi in zip(buf, s, hs):
            k = FULL if key == "full" else key
            v[k], hv[k] = si, hi
        buf.clear()

    for key, m in jobs:
        if m is None:
            im = img
        else:
            im = fill(img, m, grown=True).copy()
            im[keep] = img[keep]                   # the 15 px growth must not erase the laces
        if key != "full" and bin(key).count("1") == NP - 1:
            p = C.PARTS[[i for i in range(NP) if not key >> i & 1][0]]
            Image.fromarray(im).save(os.path.join(out, f"loo_{p}.png"))
        if key == 0:
            Image.fromarray(im).save(os.path.join(out, "all_parts_filled.png"))
        buf.append((key, im))
        if len(buf) == BATCH:
            flush()
    if buf:
        flush()
    np.savez(os.path.join(C.RESULTS, design, out_name, name + ".npz"), v=v, hv=hv,
             p_roots=clip.recognise(img), roots=np.array(C.ROOTS), areas=masks.sum((1, 2)),
             fg_area=fg.sum(), templates=np.array(PAIRS))
    dt = time.time() - t0
    print(design[:24], name, f"{len(jobs)} images in {dt:.0f}s", flush=True)
    return dt


# ── statistics ─────────────────────────────────────────────────────────
def bca(theta, boots, jack, alpha=0.05):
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


def ci(x, rng):
    """Mean of per-template values x [T] and its 95 % BCa interval, templates resampled."""
    T = len(x)
    theta = float(x.mean())
    boots = np.array([x[rng.integers(T, size=T)].mean() for _ in range(B)])
    jack = np.array([np.delete(x, j).mean() for j in range(T)])
    return theta, bca(theta, boots, jack)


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


def loo(v, p):
    """Per-template leave-one-out drop R_p(t) [T]."""
    return v[FULL] - v[FULL ^ (1 << p)]
