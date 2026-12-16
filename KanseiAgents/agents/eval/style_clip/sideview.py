"""Free local pre-filter: zero-shot CLIP view label for each downloaded candidate.

Runs in .venv-eval (torch + open_clip). Labels each image with the view prompt
CLIP ranks highest; only "side" goes on to the paid VLM vetting in crawl.py.
No score threshold: the label is the argmax.

    python sideview.py              label results/style_clip/train_data/raw/* -> raw/sideview.json
    python sideview.py --check      how the labels match the VLM's views on the existing image assets
"""
import argparse, glob, json, os, sys

import torch
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "part_ablation"))
import config as C  # noqa: E402  (REPO, WEIGHTS)

RAW = os.path.join(C.REPO, "results", "style_clip", "train_data", "raw")
CLIP_W = os.path.join(C.WEIGHTS, "open_clip_ViT-L-14_laion2b_s32b_b82k.bin")
VIEWS = {
    "side": ["a side view photo of one shoe, seen squarely from the side",
             "a profile photo of a single sneaker from the side"],
    "angled": ["a three-quarter view photo of a shoe, showing the toe and the side",
               "a photo of a shoe seen at an angle from the front"],
    "top": ["a top-down photo of a shoe"],
    "front_back": ["a photo of a shoe seen from the front, toe facing the camera",
                   "a photo of the back of a shoe, heel facing the camera"],
    "sole": ["a photo of the bottom outsole of a shoe"],
    "pair": ["a photo of a pair of shoes", "a photo of several shoes"],
    "worn": ["a photo of a person wearing shoes"],
    "other": ["a photo that is not a shoe", "a size chart or advertisement"],
}


class ViewClip:
    def __init__(self):
        import open_clip
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.m, _, self.pre = open_clip.create_model_and_transforms("ViT-L-14", pretrained=CLIP_W)
        self.m = self.m.to(self.dev).eval()
        tok = open_clip.get_tokenizer("ViT-L-14")
        self.labels, embs = [], []
        with torch.no_grad():
            for lab, ps in VIEWS.items():
                e = self.m.encode_text(tok(ps).to(self.dev)).float()
                e = e / e.norm(dim=-1, keepdim=True)
                e = e.mean(0)
                embs.append(e / e.norm())
                self.labels.append(lab)
        self.T = torch.stack(embs)

    @torch.no_grad()
    def label(self, paths, bs=16):
        out = {}
        for i in range(0, len(paths), bs):
            ims, ok = [], []
            for p in paths[i:i + bs]:
                try:
                    ims.append(self.pre(Image.open(p).convert("RGB")))
                    ok.append(p)
                except Exception:
                    out[os.path.basename(p)] = "unreadable"
            if not ims:
                continue
            f = self.m.encode_image(torch.stack(ims).to(self.dev)).float()
            f = f / f.norm(dim=-1, keepdim=True)
            for p, j in zip(ok, (f @ self.T.T).argmax(1).tolist()):
                out[os.path.basename(p)] = self.labels[j]
        return out


def check():
    vlm_dir = os.path.join(C.REPO, "KanseiAgents", "data", "cache", "vlm")
    assets = os.path.join(C.REPO, "KanseiAgents", "data", "images", "assets")
    truth = {}
    for f in glob.glob(os.path.join(vlm_dir, "*.json")):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        a = d.get("asset") or os.path.basename(f)[:-5] + ".png"
        if d.get("accept") and d.get("view_quality") in ("lateral", "near", "full") and os.path.exists(os.path.join(assets, a)):
            truth[a] = d["view_quality"]
    lab = ViewClip().label([os.path.join(assets, a) for a in truth])
    tab = {}
    for a, v in truth.items():
        tab.setdefault(v, {}).setdefault(lab.get(a), 0)
        tab[v][lab.get(a)] += 1
    for v, row in tab.items():
        n = sum(row.values())
        print(f"VLM {v:8s} n={n:4d}  CLIP side={row.get('side', 0) / n:.0%}  ", dict(sorted(row.items(), key=lambda x: -x[1])))


def run():
    files = sorted(p for p in glob.glob(os.path.join(RAW, "*")) if not p.endswith(".json"))
    path = os.path.join(RAW, "sideview.json")
    have = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    todo = [p for p in files if os.path.basename(p) not in have]
    if todo:
        have.update(ViewClip().label(todo))
        json.dump(have, open(path, "w", encoding="utf-8"), indent=0)
    n = sum(1 for v in have.values() if v == "side")
    print(f"{len(have)} labelled, {n} side views")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    check() if ap.parse_args().check else run()
