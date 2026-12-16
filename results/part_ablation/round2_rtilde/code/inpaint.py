"""LaMa fill for the part ablation (spec S3).

    lama = Lama();  out = lama(img, mask)      # img HxWx3 uint8, mask HxW bool

The mask is grown by DILATE px first (spec: 15 px, so no part edge is left
behind); LaMa (big-lama TorchScript, the lama-cleaner/IOPaint export) fills
it, and only the grown mask is taken from LaMa's output, so everything else
is the original pixel. Semantics: the part is replaced by a neutral version
of its surroundings, not cut out.
"""
import os

import cv2
import numpy as np
import torch

import config as C

DILATE = 15
LAMA = os.path.join(C.WEIGHTS, "big-lama.pt")


def grow(mask, r=DILATE):
    if r <= 0 or not mask.any():
        return mask.astype(bool)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    return cv2.dilate(mask.astype(np.uint8), k) > 0


class Lama:
    def __init__(self, device=None):
        self.dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.m = torch.jit.load(LAMA, map_location=self.dev).eval()

    @torch.no_grad()
    def __call__(self, img, mask, grown=False):
        m = mask if grown else grow(mask)
        if not m.any():
            return img.copy()
        h, w = m.shape
        ph, pw = (-h) % 8, (-w) % 8
        x = torch.from_numpy(np.ascontiguousarray(img)).permute(2, 0, 1)[None].float().div(255)
        k = torch.from_numpy(m.astype(np.float32))[None, None]
        if ph or pw:
            x = torch.nn.functional.pad(x, (0, pw, 0, ph), mode="reflect")
            k = torch.nn.functional.pad(k, (0, pw, 0, ph))
        out = self.m(x.to(self.dev), k.to(self.dev))[0, :, :h, :w]
        out = out.permute(1, 2, 0).clamp(0, 1).mul(255).round().byte().cpu().numpy()
        res = img.copy()
        res[m] = out[m]
        return res


# ── benchmark fills (bench.py, 2026-12-08): same call as Lama ─────────
class White:
    """The grown mask painted pure white (the background is ~246-255)."""
    def __call__(self, img, mask, grown=False):
        m = mask if grown else grow(mask)
        res = img.copy()
        res[m] = 255
        return res


class Mean:
    """The grown mask painted the mean colour of a RING px band just outside it,
    on the shoe where the band touches the shoe (else the whole band)."""
    RING = 15

    def __init__(self, fg=None):
        self.fg = fg

    def __call__(self, img, mask, grown=False):
        m = mask if grown else grow(mask)
        if not m.any():
            return img.copy()
        ring = grow(m, self.RING) & ~m
        if self.fg is not None and (ring & self.fg).sum() > 50:
            ring &= self.fg
        res = img.copy()
        res[m] = img[ring].mean(0).round().astype(np.uint8)
        return res


class Blur:
    """The grown mask replaced by a Gaussian blur of the image (Fong & Vedaldi
    2017 use sigma 10 at 224 px; CLIP sees our 1024 px images at 224 px, so
    sigma = 10 * 1024 / 224 ~ 46 px)."""
    SIGMA = 10 * 1024 / 224

    def __call__(self, img, mask, grown=False):
        m = mask if grown else grow(mask)
        if not m.any():
            return img.copy()
        b = cv2.GaussianBlur(img, (0, 0), self.SIGMA)
        res = img.copy()
        res[m] = b[m]
        return res


if __name__ == "__main__":                                   # smoke test on the pilot
    from PIL import Image
    base = os.path.join(C.RESULTS, C.PILOT)
    img = np.asarray(Image.open(os.path.join(base, "side", "i2d.png")).convert("RGB"))
    m = np.asarray(Image.open(os.path.join(base, "masks", "i2d", "upper.png")).convert("L")) > 127
    import time
    lama = Lama()
    t = time.time()
    out = lama(img, m)
    torch.cuda.synchronize()
    print("lama", round(time.time() - t, 2), "s", out.shape, torch.cuda.max_memory_allocated() / 2**30, "GB")
    Image.fromarray(out).save(os.path.join(C.RESULTS, "_lama_smoke.png"))
