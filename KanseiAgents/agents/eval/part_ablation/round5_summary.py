"""Round 5 summary (2026-12-23): one table and the cross-shoe statistics from the
ten round5/<design>/ablation.json files. Needs numpy + scipy only (no CLIP, no GPU).

    python round5_summary.py      -> round5/summary_rows.json, summary.csv, stats.json

Main setting, as in round5.ablate: polygon (LaMa) fill, LOO, side views only
(i2d = 2D design, r_side = 3D side render).
  R      mechanism 1, base CLIP, against the group's representative (R_mean over K augs)
  LOO    text-CLIP leave-one-out, mean over the 5 templates, 95 % BCa
  phi    text-CLIP exact Shapley, mean over the 5 templates, 95 % BCa
  rank1  in how many of the 16 settings (2 models x 4 fills x 2 references) the part
         ranks #1 in mechanism 1
  area   share of the analysed parts' pixels in that image

Five-part shoes (Sky, 2026-12-23): design_minimal_smooth is a slip-on; its "eyelet"
mask holds only the elastic gores (~1.5 % of the parts' area), not a lace eyestay.
It is analysed with five parts: the elastic stays in every image (like the laces,
it is never filled), eyelet gets no value, ranks run over the five parts, areas are
shares of the five, and Shapley is recomputed from the 64 v(S) as a five-player
game v5(S) = v(S + eyelet). LOO of the other five parts does not change (each is
removed with the elastic present). Mechanism 1's "all parts" row was measured with
the elastic removed too and is left as measured. This is the same treatment
round 4 gave minimal_streamlined, which had no eyelet at all.
"""
import csv
import json
import os
from itertools import combinations
from math import factorial

import numpy as np
from scipy import stats

import config as C

OUT = os.path.join(C.RESULTS, "round5")
IMAGES = ("i2d", "r_side")
MAIN_FILL = "polygon"
FIVE_PART = {"design_minimal_smooth_20261223-014127": "eyelet"}   # design -> part left out
SEED = 20261223
B = 2000


def bca(theta, boots, jack, alpha=0.05):
    """Same BCa interval as score.bca (copied so this file needs no torch)."""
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
    T = len(x)
    theta = float(x.mean())
    boots = np.array([x[rng.integers(T, size=T)].mean() for _ in range(B)])
    jack = np.array([np.delete(x, j).mean() for j in range(T)])
    return theta, bca(theta, boots, jack)


def shapley(v, players, always=0):
    """Exact Shapley over `players` (bit indices); bits in `always` are kept in every S."""
    n = len(players)
    phi = {}
    for p in players:
        others = [i for i in players if i != p]
        acc = np.zeros(v.shape[1])
        for r in range(n):
            w = factorial(r) * factorial(n - r - 1) / factorial(n)
            for sub in combinations(others, r):
                S = always | sum(1 << i for i in sub)
                acc += w * (v[S | 1 << p] - v[S])
        phi[p] = acc
    return phi


def rank_desc(vals):
    v = np.array([np.nan if x is None else x for x in vals], float)
    r = np.full(len(v), np.nan)
    ok = np.isfinite(v)
    r[ok] = stats.rankdata(-v[ok], method="min")
    return [None if np.isnan(x) else int(x) for x in r]


def designs():
    return sorted(d for d in os.listdir(OUT) if os.path.isfile(os.path.join(OUT, d, "ablation.json")))


def rows_for(design, rng):
    with open(os.path.join(OUT, design, "ablation.json"), encoding="utf-8") as f:
        a = json.load(f)
    drop = FIVE_PART.get(design)
    parts = [p for p in C.PARTS if p != drop]
    out = []
    for img in IMAGES:
        text = {r["part"]: r for r in a["text"] if r["image"] == img and r["fill"] == MAIN_FILL}
        mech = [r for r in a["mech1"] if r["image"] == img and r["part"] != "all"]
        main = {r["part"]: r for r in mech if r["fill"] == MAIN_FILL and r["model"] == "base"
                and r["reference"] == "representative"}
        # #1 counts over the 16 settings, ranks over the analysed parts only
        rank1 = {p: 0 for p in parts}
        settings = {}
        for r in mech:
            settings.setdefault((r["model"], r["fill"], r["reference"]), {})[r["part"]] = r["R_mean"]
        for s in settings.values():
            ks = [p for p in parts if s.get(p) is not None]
            for p, k in zip(ks, rank_desc([s[p] for p in ks])):
                rank1[p] += k == 1
        # text Shapley: recomputed for five-part shoes, else as stored
        z = np.load(os.path.join(C.RESULTS, design, f"style_{MAIN_FILL}", img + ".npz"))
        v = z["v"]
        if drop:
            e = C.PARTS.index(drop)
            phis = shapley(v, [i for i in range(len(C.PARTS)) if i != e], always=1 << e)
            phi = {C.PARTS[i]: ci(x, rng) for i, x in phis.items()}
        else:
            phi = {p: (text[p]["shapley"], [text[p]["shapley_lo"], text[p]["shapley_hi"]]) for p in parts}
        tot = sum(text[p]["area_frac"] for p in parts)
        mranks = dict(zip(parts, rank_desc([main[p]["R_mean"] for p in parts])))
        tranks = dict(zip(parts, rank_desc([text[p]["LOO"] for p in parts])))
        for p in parts:
            t, m = text[p], main[p]
            out.append({
                "design": design, "root": a["root"], "img": img, "part": p, "n_parts": len(parts),
                "area": t["area_frac"] / tot,
                "R": m["R_mean"], "R_lo": m["R_lo"], "R_hi": m["R_hi"], "R_rank": mranks[p],
                "LOO": t["LOO"], "LOO_lo": t["LOO_lo"], "LOO_hi": t["LOO_hi"], "LOO_rank": tranks[p],
                "phi": phi[p][0], "phi_lo": phi[p][1][0], "phi_hi": phi[p][1][1],
                "rank1": rank1[p], "n": len(settings),
                "p_own": t["p_own_root"], "top": t["top_root"], "text_reference_only": t["reference_only"],
            })
    return out


def stat_block(rows):
    st = {}
    for img in IMAGES:
        rs = [r for r in rows if r["img"] == img]
        sp_r = stats.spearmanr([r["area"] for r in rs], [r["R"] for r in rs])
        sp_t = stats.spearmanr([r["area"] for r in rs], [r["LOO"] for r in rs])
        per = {}
        for p in C.PARTS:
            pr = [r for r in rs if r["part"] == p]
            if not pr:
                continue
            per[p] = {"n_shoes": len(pr),
                      "R_mean": float(np.mean([r["R"] for r in pr])),
                      "R_per_area_mean": float(np.mean([r["R"] / r["area"] for r in pr])),
                      "R_sig_pos": sum(r["R_lo"] > 0 for r in pr),
                      "LOO_mean": float(np.mean([r["LOO"] for r in pr])),
                      "LOO_sig_pos": sum(r["LOO_lo"] > 0 for r in pr),
                      "LOO_sig_pos_recognised": sum(r["LOO_lo"] > 0 for r in pr if not r["text_reference_only"]),
                      "rank1_total": sum(r["rank1"] for r in pr),
                      "area_mean": float(np.mean([r["area"] for r in pr]))}
        # upper vs sole: did the smaller part win in mechanism 1?
        smaller_won = []
        for d in sorted({r["design"] for r in rs}):
            u = next(r for r in rs if r["design"] == d and r["part"] == "upper")
            s = next(r for r in rs if r["design"] == d and r["part"] == "sole")
            big, small = (u, s) if u["area"] >= s["area"] else (s, u)
            if small["R"] > big["R"]:
                smaller_won.append(d)
        st[img] = {"n_rows": len(rs),
                   "spearman_area_R": {"rho": float(sp_r.statistic), "p": float(sp_r.pvalue)},
                   "spearman_area_LOO": {"rho": float(sp_t.statistic), "p": float(sp_t.pvalue)},
                   "parts": per, "upper_vs_sole_smaller_won": smaller_won}
    st["upper_vs_sole_smaller_won_total"] = sum(len(st[i]["upper_vs_sole_smaller_won"]) for i in IMAGES)
    return st


def main():
    rng = np.random.default_rng(SEED)
    rows = [r for d in designs() for r in rows_for(d, rng)]
    with open(os.path.join(OUT, "summary_rows.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT, "summary.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    st = stat_block(rows)
    st["five_part"] = FIVE_PART
    with open(os.path.join(OUT, "stats.json"), "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    print(len(rows), "rows;", json.dumps({i: {k: st[i][k] for k in ("spearman_area_R", "spearman_area_LOO")}
                                          for i in IMAGES}))


if __name__ == "__main__":
    main()
