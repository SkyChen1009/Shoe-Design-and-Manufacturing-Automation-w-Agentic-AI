"""Agreement on the annotation sheets (run after people fill them in).
    python agreement.py items_<name>.csv [items_<name2>.csv ...]
Krippendorff's alpha (nominal) per question across annotators, and each
annotator against the two judges (key.json)."""
import csv, json, sys, itertools
from collections import Counter

def alpha(units):
    """units: list of lists of values (one list per item, one value per coder)."""
    pairs, n = Counter(), 0
    for vals in units:
        vals = [v for v in vals if v]
        m = len(vals)
        if m < 2:
            continue
        for a, b in itertools.permutations(vals, 2):
            pairs[(a, b)] += 1 / (m - 1)
        n += m
    if not n:
        return None
    tot = Counter()
    for (a, b), w in pairs.items():
        tot[a] += w
    do = sum(w for (a, b), w in pairs.items() if a != b) / n
    de = sum(tot[a] * tot[b] for a in tot for b in tot if a != b) / (n * (n - 1))
    return round(1 - do / de, 3) if de else None

key = json.load(open("key.json", encoding="utf-8"))
sheets = [list(csv.DictReader(open(p, encoding="utf-8-sig"))) for p in sys.argv[1:]]
for q in ("is_root", "material", "main_colour"):
    items = sorted({r["item"] for s in sheets for r in s})
    units = [[next((r[q].strip().lower() for r in s if r["item"] == i), "") for s in sheets] for i in items]
    print(q, "alpha among people:", alpha(units))
    for s, p in zip(sheets, sys.argv[1:]):
        hit = [r for r in s if r[q].strip() and key[r["item"]].get(q)]
        same = sum(1 for r in hit if r[q].strip().lower() == str(key[r["item"]][q]).lower())
        print(f"  {p}: agrees with the judges on {same}/{len(hit)}")
