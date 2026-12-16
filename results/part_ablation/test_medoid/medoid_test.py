"""TEST ONLY (Sky, 2026-12-11) - not part of the pipeline; outputs stay in this folder.

Mechanism 1, second baseline: score the 2D part ablation against representative
images (medoids) of the same root's Your take poll, instead of the user's picks.

    .venv-eval\\Scripts\\python results\\part_ablation\\test_medoid\\medoid_test.py

Decisions (Sky, 2026-12-11):
  - medoids: the 12-09 procedure (base CLIP, k-medoids / PAM, k in 2..6 with the highest
    mean silhouette) as the main result, plus 200 bootstrap re-clusterings (k re-chosen
    each time) to show how much the result moves;
  - every cluster weighs the same: s(X) = mean over medoids m of cos(E(X), E(m));
  - minimal set2/p1 (failed background removal) is left out of the clustering;
  - no "all poll images" control; no thresholds.
Embeddings use the ablation's framing (yourtake.py: on white, cropped to the shoe,
padded square), so the medoids can differ from the 12-09 analysis (training framing).
Part-removed images are read from results/part_ablation/<design>/style_<fill>/i2d/
(made earlier by bench.py / yourtake.py); nothing there is written.
"""
import csv
import json
import os
import sys

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "KanseiAgents", "agents", "eval", "part_ablation"))
import yourtake as Y  # noqa: E402  (framing, encoder, augmentation; read-only use)

C = Y.C
DESIGNS = list(Y.PICKS)                    # the same three designs as the Your take run
EXCLUDE = {"minimal": ["set2/p1"]}
FILLS = Y.FILLS
MAIN_FILL = "polygon"
KS = range(2, 7)
B = 200
SEED = 20261211


def pam(D, k, rng, restarts=20, iters=100):
    n, best = len(D), None
    for _ in range(restarts):
        med = list(rng.choice(n, k, replace=False))
        for _ in range(iters):
            lab = D[:, med].argmin(1)
            new = []
            for c in range(k):
                idx = np.where(lab == c)[0]
                new.append(idx[D[np.ix_(idx, idx)].sum(1).argmin()] if len(idx) else med[c])
            if sorted(new) == sorted(med):
                break
            med = new
        cost = D[:, med].min(1).sum()
        if best is None or cost < best[0]:
            best = (cost, med, D[:, med].argmin(1))
    return best[1], best[2]


def silhouette(D, lab):
    s = []
    for i in range(len(D)):
        same = lab == lab[i]
        same[i] = False
        if not same.any():
            s.append(0.0)
            continue
        a = D[i, same].mean()
        b = min(D[i, lab == c].mean() for c in set(lab.tolist()) if c != lab[i])
        s.append((b - a) / max(a, b))
    return float(np.mean(s))


def cluster(D, rng):
    """The fixed procedure: best-silhouette k in 2..6, its PAM medoids."""
    sil, fits = {}, {}
    for k in KS:
        if k >= len(D):
            continue
        fits[k] = pam(D, k, rng)
        sil[k] = silhouette(D, fits[k][1])
    kb = max(sil, key=sil.get)
    return kb, fits[kb][0], fits[kb][1], sil


def effects(E, M, others):
    """E [K, N, d] design images (0 = full), M [m, d] medoids -> R, check [K, N]."""
    s = (E @ M.T).mean(-1)                 # equal weight per cluster
    chk = s - (E @ others.T).mean(-1)
    return s[:, :1] - s, chk[:, :1] - chk


def main():
    rng = np.random.default_rng(SEED)
    A = Y.augs(np.random.default_rng(Y.SEED))            # the same augmentations as yourtake
    enc = Y.Enc(None)
    polls = {r: Y.poll_images(r) for r in C.ROOTS}
    pe = {r: dict(zip(polls[r], enc(list(polls[r].values())))) for r in C.ROOTS}
    out = {"seed": SEED, "B": B, "excluded": EXCLUDE, "designs": {}}
    rows, boot_rows, med_rows, k_rows, pm_rows = [], [], [], [], []
    for d in DESIGNS:
        root = C.DESIGNS[d][0]
        names = [n for n in pe[root] if n not in EXCLUDE.get(root, [])]
        X = np.stack([pe[root][n] for n in names])
        D = 1 - X @ X.T
        others = np.stack([v for r in C.ROOTS if r != root for v in pe[r].values()])
        kb, med, lab, sil = cluster(D, np.random.default_rng(SEED))
        M = X[med]
        area = Y.part_area(d)
        parts = list(C.PARTS) + ["all"]
        gone = {p: p != "all" and area[p] == 0 for p in parts}
        embs = {}
        for fill in FILLS:
            ims = Y.design_images(d, fill)
            order = list(ims)
            assert order == ["full"] + parts
            flat = [Y.apply(ims[n], a) for a in A for n in order]
            embs[fill] = enc(flat).reshape(Y.K, len(order), -1)
            R, chk = effects(embs[fill], M, others)
            for i, p in enumerate(parts, start=1):
                r = {"fill": fill, "design": d, "root": root, "part": p}
                for key, x in (("R", R), ("check", chk)):
                    e = Y.summarise(x[:, i])
                    r.update({f"{key}_{k}": (None if gone[p] else v) for k, v in e.items()})
                rows.append(r)
        # per medoid (main fill): which representative each part effect comes from
        cm = embs[MAIN_FILL] @ M.T                                    # [K, N, m]
        for c, j in enumerate(med):
            for i, p in enumerate(parts, start=1):
                x = cm[:, 0, c] - cm[:, i, c]
                pm_rows.append({"design": d, "root": root, "medoid": names[j], "part": p,
                                "R_value": None if gone[p] else float(x[0]),
                                "R_mean": None if gone[p] else float(x.mean())})
        # medoids and clusters of the main result
        f = embs[MAIN_FILL][0, 0]
        for c, j in enumerate(med):
            med_rows.append({"design": d, "root": root, "cluster": c + 1, "medoid": names[j],
                             "size": int((lab == c).sum()),
                             "members": " ".join(n for n, l in zip(names, lab) if l == c),
                             "cos_design_full": float(X[j] @ f),
                             "is_user_pick": names[j] in Y.PICKS[d]})
        # bootstrap: re-cluster resampled poll images, re-score the main fill
        E0 = embs[MAIN_FILL]
        bR, bk, hits = [], [], np.zeros(len(names))
        for b in range(B):
            idx = np.unique(rng.choice(len(names), len(names), replace=True))
            k, mb, _l, _s = cluster(D[np.ix_(idx, idx)], rng)
            bk.append(k)
            for j in mb:
                hits[idx[j]] += 1
            R, _c = effects(E0, X[idx[mb]], others)
            bR.append(R.mean(0))                          # augmentation mean, [N]
        bR = np.array(bR)                                  # [B, N]
        part_idx = [i for i, p in enumerate(parts, start=1) if p != "all" and not gone[p]]
        top = [parts[part_idx[int(np.argmax(br[part_idx]))] - 1] for br in bR]
        for i, p in enumerate(parts, start=1):
            v = bR[:, i]
            boot_rows.append({"design": d, "root": root, "part": p,
                              "boot_mean": None if gone[p] else float(v.mean()),
                              "boot_lo": None if gone[p] else float(np.quantile(v, 0.025)),
                              "boot_hi": None if gone[p] else float(np.quantile(v, 0.975)),
                              "top_rate": None if p == "all" or gone[p] else top.count(p) / B})
        for k in KS:
            k_rows.append({"design": d, "root": root, "k": k, "silhouette_main": sil.get(k),
                           "boot_rate_chosen": bk.count(k) / B})
        for c, j in enumerate(med):
            med_rows[-len(med) + c]["boot_rate_reselected"] = hits[j] / B
        out["designs"][d] = {"root": root, "n_images": len(names), "k": kb,
                             "silhouette": sil, "medoids": [names[j] for j in med]}
        print(d, "k", kb, "medoids", [names[j] for j in med], "sil", {k: round(v, 3) for k, v in sil.items()},
              flush=True)
    # ranks on the augmentation mean, inside each (fill, design)
    groups = {}
    for r in rows:
        if r["part"] != "all":
            groups.setdefault((r["fill"], r["design"]), []).append(r)
    for g in groups.values():
        for r, k in zip(g, Y.rank([r["R_mean"] for r in g])):
            r["R_rank"] = k
    out.update({"effects": rows, "bootstrap": boot_rows, "medoids": med_rows, "k": k_rows,
                "per_medoid": pm_rows})
    with open(os.path.join(HERE, "medoid_test.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    for name, data in (("effects", rows), ("bootstrap", boot_rows), ("medoids", med_rows), ("k_choice", k_rows),
                       ("per_medoid", pm_rows)):
        keys = list(dict.fromkeys(k for r in data for k in r))
        with open(os.path.join(HERE, name + ".csv"), "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=keys)
            w.writeheader()
            w.writerows(data)
    print("wrote", HERE)


if __name__ == "__main__":
    main()
