"""
Colour-free image embeddings for choosing the five of a reference-set group
(reference_set.best_subset). Runs in .venv-eval (setup_eval.ps1), called as a
subprocess by reference_set.embeddings -- the agents' own Python has no torch.

    <.venv-eval python> agents/translator/diversity_embed.py job.json

job.json: [[image_path, out_npy_path], ...]. Each image is turned to greyscale
first, so the groups (already one colour each) are spread by detail and
proportion, not by shade. CLIP ViT-L/14 (laion2b, the weights the part
ablation fetched); DINOv2 is left out on purpose, for evaluating designs later
without reusing the embedding that chose the references.
"""
import json
import os
import sys

import numpy as np
import torch
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WEIGHTS = os.path.join(REPO, ".cache_eval", "weights", "open_clip_ViT-L-14_laion2b_s32b_b82k.bin")


def main(job):
    import open_clip
    with open(job, encoding="utf-8") as f:
        todo = json.load(f)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model, _, pre = open_clip.create_model_and_transforms("ViT-L-14", pretrained=WEIGHTS)
    model = model.to(dev).eval()
    for i in range(0, len(todo), 16):
        batch = todo[i:i + 16]
        x = torch.stack([pre(Image.open(p).convert("L").convert("RGB")) for p, _ in batch]).to(dev)
        with torch.no_grad():
            e = model.encode_image(x).float()
        e = torch.nn.functional.normalize(e, dim=-1).cpu().numpy()
        for (_, out), v in zip(batch, e):
            np.save(out, v.astype(np.float32))
    print(f"embedded {len(todo)} images on {dev}")


if __name__ == "__main__":
    main(sys.argv[1])
