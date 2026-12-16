"""Do each style's 25 Your-take poll images form clusters? k-medoids (PAM) on CLIP cosine distance,
k chosen by the highest mean silhouette (Rousseeuw 1987), medoid stability by bootstrap."""
import glob, os, sys, json
import numpy as np, torch
sys.path.insert(0, "KanseiAgents/agents/eval/style_clip")
import train as T

def pam(D, k, iters=100, rng=None):
    n = len(D); rng = rng or np.random.default_rng(0)
    best = None
    for _ in range(20):                       # restarts
        med = list(rng.choice(n, k, replace=False))
        for _ in range(iters):
            lab = D[:, med].argmin(1)
            new = []
            for c in range(k):
                idx = np.where(lab == c)[0]
                new.append(idx[D[np.ix_(idx, idx)].sum(1).argmin()] if len(idx) else med[c])
            if sorted(new) == sorted(med): break
            med = new
        cost = D[:, med].min(1).sum()
        if best is None or cost < best[0]: best = (cost, med, D[:, med].argmin(1))
    return best[1], best[2]

def silhouette(D, lab):
    s = []
    for i in range(len(D)):
        same = (lab == lab[i]); same[i] = False
        if same.sum() == 0: s.append(0); continue
        a = D[i, same].mean()
        b = min(D[i, lab == c].mean() for c in set(lab) if c != lab[i])
        s.append((b - a) / max(a, b))
    return float(np.mean(s))

out = {}
for name, lp in (("base", None), ("finetuned", os.path.join(T.OUT, "lora.pt"))):
    m, pre = T.load_model(lp); m = m.cuda().eval()
    for r in T.ROOTS:
        ps = sorted(glob.glob(os.path.join(T.POLL, r, "set*", "*.png")))
        E = T.embed_images(m, pre, ps, "cuda").cpu().numpy()
        S = E @ E.T; D = 1 - S
        off = S[~np.eye(len(S), dtype=bool)]
        sil = {k: round(silhouette(D, pam(D, k)[1]), 3) for k in range(2, 7)}
        kb = max(sil, key=sil.get)
        med, lab = pam(D, kb)
        # bootstrap: how often each cluster's medoid is picked again
        rng = np.random.default_rng(1); hits = np.zeros(len(ps))
        for b in range(200):
            idx = np.unique(rng.choice(len(ps), len(ps), replace=True))
            mb, _ = pam(D[np.ix_(idx, idx)], kb, rng=rng)
            for j in mb: hits[idx[j]] += 1
        out.setdefault(name, {})[r] = {
            "pair_sim_mean": round(float(off.mean()), 3), "pair_sim_min": round(float(off.min()), 3),
            "pair_sim_max": round(float(off.max()), 3), "silhouette_by_k": sil, "best_k": kb,
            "cluster_sizes": [int((lab == c).sum()) for c in range(kb)],
            "medoids": [os.path.relpath(ps[j], T.POLL) for j in med],
            "medoid_bootstrap_rate": [round(hits[j] / 200, 2) for j in med]}
        print(name, r, json.dumps(out[name][r]["silhouette_by_k"]), "k", kb, "sizes", out[name][r]["cluster_sizes"],
              "medoid stability", out[name][r]["medoid_bootstrap_rate"], "pair sim mean/min/max",
              out[name][r]["pair_sim_mean"], out[name][r]["pair_sim_min"], out[name][r]["pair_sim_max"], flush=True)
    del m; torch.cuda.empty_cache()
json.dump(out, open("C:/Users/User/AppData/Local/Temp/claude/s/733320137005/scratchpad/poll_clusters.json", "w"), indent=1)
