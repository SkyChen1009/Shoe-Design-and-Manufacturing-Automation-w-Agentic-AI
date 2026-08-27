"""
Two-axis L1 merge.

Derives a Performance-Kansei axis (review/retail corpus) and an Aesthetic-Kansei
axis (style-guide corpus) separately, then merges them into ONE final L1 set of
20 pairs balanced across both axes.

Selection rule (defensible, data-driven):
  - Rank each axis's pairs by combined corpus frequency WITHIN that axis.
  - Take the top N_PERF from performance and top N_AES from aesthetic.
  - If a pair appears in both axes, keep it once, attributed to the axis where
    it ranks higher (marked 'both').
  - Fill to 20 total from whichever axis has remaining high-ranked pairs.

Outputs:
  kansei_L1_final.csv          - merged 20 pairs, ranked, with axis label
  kansei_axis_performance.csv  - full performance-axis pair ranking
  kansei_axis_aesthetic.csv    - full aesthetic-axis pair ranking
"""
import os
import csv

from derive_l1 import (load_corpus_freq, extract_candidates, build_pairs)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Shared data root: walk up to the `.kansei_root` marker, so this file does not
# care how deeply its agent folder nests it.
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p
OUT_DIR = ROOT_DIR

N_PERF = 10   # performance pairs in final set
N_AES = 10    # aesthetic pairs in final set
TOTAL = 20


def derive_axis(axis):
    freq, cap, low, graded, prenom, nfiles = load_corpus_freq(axis=axis)
    cands = extract_candidates(freq, cap, low, graded, prenom)
    pairs = build_pairs(cands)
    print(f"[{axis}] pages={nfiles} candidates={len(cands)} pairs={len(pairs)}")
    return pairs


def write_axis(pairs, axis):
    path = os.path.join(OUT_DIR, f"kansei_axis_{axis}.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Positive", "Opposite",
                    "Freq_Positive", "Freq_Opposite", "Freq_Total"])
        for i, (pos, neg, pf, nf, tot) in enumerate(pairs, 1):
            w.writerow([i, pos, neg, pf, nf, tot])
    return path


def merge(perf, aes):
    """Merge with de-dup by unordered word-set; attribute to higher-ranked axis."""
    def key(p):
        return frozenset((p[0], p[1]))

    perf_rank = {key(p): i for i, p in enumerate(perf)}
    aes_rank = {key(p): i for i, p in enumerate(aes)}

    final = []
    used_words = set()   # no single word may appear in two pairs

    def take(p, axis):
        if p[0] in used_words or p[1] in used_words:
            return False
        final.append((*p, axis))
        used_words.add(p[0])
        used_words.add(p[1])
        return True

    # STEP 1: reserve slots for DISTINCTIVELY-aesthetic pairs (present in the
    # aesthetic axis, weak or absent in performance). This guarantees genuine
    # aesthetic representation instead of letting shared comfort words dominate.
    distinct_aes = [p for p in aes if key(p) not in perf_rank
                    or perf_rank[key(p)] >= N_PERF]
    for p in distinct_aes:
        if sum(1 for x in final if x[5] == "aesthetic") >= N_AES:
            break
        take(p, "aesthetic")

    # STEP 2: fill remaining slots with top performance pairs
    for p in perf:
        if len(final) >= TOTAL:
            break
        take(p, "both" if key(p) in aes_rank else "performance")

    # STEP 3: if still short of TOTAL, backfill from remaining aesthetic then perf
    pool = [(p, "aesthetic") for p in aes] + [(p, "performance") for p in perf]
    pool.sort(key=lambda x: -x[0][4])
    for p, axis in pool:
        if len(final) >= TOTAL:
            break
        take(p, axis)

    # final ordering: by axis group then frequency (stable, readable)
    final.sort(key=lambda x: (x[5] != "both", x[5], -x[4]))
    return final[:TOTAL]


def main():
    print("=== deriving axes ===")
    perf = derive_axis("performance")
    aes = derive_axis("aesthetic")
    write_axis(perf, "performance")
    write_axis(aes, "aesthetic")

    final = merge(perf, aes)
    path = os.path.join(OUT_DIR, "kansei_L1_final.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Positive", "Opposite", "Axis",
                    "Freq_Positive", "Freq_Opposite", "Freq_Total"])
        for i, (pos, neg, pf, nf, tot, axis) in enumerate(final, 1):
            w.writerow([i, pos, neg, axis, pf, nf, tot])

    print("\n=== FINAL MERGED L1 (20 pairs, two-axis) ===")
    for i, (pos, neg, pf, nf, tot, axis) in enumerate(final, 1):
        print(f"{i:2}. {pos:14}/{neg:14} [{axis:11}] total={tot}")
    from collections import Counter
    ac = Counter(x[5] for x in final)
    print(f"\naxis balance: {dict(ac)}")
    print(f"files: {path}")
    return final


if __name__ == "__main__":
    main()
