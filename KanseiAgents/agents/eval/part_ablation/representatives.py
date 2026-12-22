"""Round 5 (Sky, 2026-12-22): one representative photo per Your take group.

    python representatives.py            (in .venv-eval) -> results/part_ablation/round5/representatives.json

Each root's Your take is 5 groups x 5 shown photos (data/poll/<root>/set<k>/p*.png).
The representative of a group is its medoid among the 5 shown photos: the photo
with the highest mean cosine to the other four, on the raw OpenCLIP image
embedding the Your take ablation scores with (yourtake.Enc, same white-square
framing). Kaufman & Rousseeuw (1990): the medoid is the member with the least
total dissimilarity to the rest. With 5 photos it is exact (no search).

Also written: each pair of groups' representative cosine, so the two groups a
root's two shoes come from can be the two least alike, and a contact sheet per
root (representative framed) to check the cut-outs by eye.
"""
import json
import os

import numpy as np
from PIL import Image, ImageDraw

import config as C
import yourtake as Y

OUT = os.path.join(C.RESULTS, "round5")


def groups(root):
    """set dir -> {photo id: PIL square}"""
    base = os.path.join(Y.POLL, root)
    out = {}
    for sd in sorted(os.listdir(base)):
        if sd.startswith("set") and os.path.isdir(os.path.join(base, sd)):
            ims = {}
            for f in sorted(os.listdir(os.path.join(base, sd))):
                if f.endswith(".png"):
                    img = Y.on_white(os.path.join(base, sd, f))
                    ims[f[:-4]] = Y.square(img, Y.fg_box(img))
            out[sd] = ims
    return out


def sheet(root, gs, reps, path, cell=200):
    rows = len(gs)
    W = Image.new("RGB", (cell * 5 + 80, cell * rows), "white")
    d = ImageDraw.Draw(W)
    for i, (sd, ims) in enumerate(gs.items()):
        d.text((5, i * cell + cell // 2), sd, fill="black")
        for j, (pid, im) in enumerate(ims.items()):
            x, y = 80 + j * cell, i * cell
            W.paste(im.resize((cell - 8, cell - 8)), (x + 4, y + 4))
            d.text((x + 6, y + 6), pid, fill="black")
            if pid == reps[sd]["rep"]:
                d.rectangle((x + 1, y + 1, x + cell - 2, y + cell - 2), outline=(0, 90, 200), width=4)
    W.save(path)


def main():
    os.makedirs(OUT, exist_ok=True)
    enc = Y.Enc(None)
    out = {"method": "medoid of the 5 shown photos, raw OpenCLIP ViT-L-14 (yourtake.Enc), "
                     "white-square framing", "roots": {}}
    for root in C.ROOTS:
        gs = groups(root)
        reps, emb = {}, {}
        for sd, ims in gs.items():
            ids = list(ims)
            E = enc(list(ims.values()))
            S = E @ E.T
            n = len(ids)
            mean_other = (S.sum(1) - np.diag(S)) / (n - 1)
            k = int(np.argmax(mean_other))
            # how clear the choice is: margin to the runner-up
            order = np.argsort(-mean_other)
            reps[sd] = {"rep": ids[k], "mean_cos_to_others": {i: round(float(v), 4)
                                                              for i, v in zip(ids, mean_other)},
                        "margin_to_second": round(float(mean_other[order[0]] - mean_other[order[1]]), 4)}
            emb[sd] = E[k]
        sds = list(reps)
        pair = {f"{a}~{b}": round(float(emb[a] @ emb[b]), 4)
                for i, a in enumerate(sds) for b in sds[i + 1:]}
        least = min(pair, key=pair.get)
        out["roots"][root] = {"groups": reps, "rep_pair_cos": pair, "least_alike_pair": least}
        sheet(root, gs, reps, os.path.join(OUT, f"representatives_{root}.png"))
        print(root, {sd: r["rep"] for sd, r in reps.items()}, "least alike:", least, pair[least],
              flush=True)
    with open(os.path.join(OUT, "representatives.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
