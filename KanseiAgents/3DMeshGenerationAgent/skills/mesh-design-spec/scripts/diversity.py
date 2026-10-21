"""
Is this design actually different from the ones made for OTHER words?

WHY
Designs for `light`, `comfortable` and `light/hydrophobic` came out as the same
silhouette (2026-10-22). Nothing measured it, so it was found by eye. This
module measures it on the parameter vector the design was built from, so the
Mesh Generation agent's loop can refuse a design that merely repeats another
word's shoe instead of hoping someone notices.

HOW
Every numeric parameter is normalised by the range the extraction corpus spans
(`aggregate.corpus_stats`), so a 5 mm stack difference and a 5 degree toe-spring
difference are comparable. Distance = mean absolute normalised difference over
the parameters both designs share. Only designs whose word set DIFFERS are
compared -- regenerating the same words is allowed to look the same.

Arithmetic only; no model call, no spend.
"""
import json
import os

import aggregate as AG

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(os.path.dirname(SCRIPT_DIR), "generated", "designs_index.jsonl")

# Below this mean normalised difference two designs are treated as the same
# shoe. 0.08 = on average under a twelfth of the corpus range apart.
MIN_DISTANCE = 0.08
MIN_SHARED = 5          # fewer shared parameters than this proves nothing


def _numeric(params):
    return {k: float(v) for k, v in (params or {}).items()
            if isinstance(v, (int, float)) and AG._kind(k, v) == "numeric"}


def _load():
    if not os.path.exists(INDEX):
        return []
    out = []
    with open(INDEX, encoding="utf-8") as f:
        for line in f:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def distance(a, b, corpus):
    shared = [k for k in a if k in b and k in corpus]
    diffs = []
    for k in shared:
        _m, lo, hi = corpus[k]
        span = hi - lo
        if span > 1e-9:
            diffs.append(abs(a[k] - b[k]) / span)
    if len(diffs) < MIN_SHARED:
        return None, len(diffs)
    return sum(diffs) / len(diffs), len(diffs)


def check(words, params, corpus=None):
    """-> {"nearest": {...} | None, "distance": float | None, "too_similar": bool}"""
    corpus = corpus if corpus is not None else AG.corpus_stats()
    mine = _numeric(params)
    key = sorted(w for w in words if w)
    best = None
    for rec in _load():
        if sorted(rec.get("words") or []) == key:
            continue
        d, n = distance(mine, rec.get("parameters") or {}, corpus)
        if d is not None and (best is None or d < best[0]):
            best = (d, n, rec)
    if best is None:
        return {"nearest": None, "distance": None, "too_similar": False}
    d, n, rec = best
    return {"nearest": {"words": rec.get("words"), "stem": rec.get("stem")},
            "distance": round(d, 4), "shared_parameters": n,
            "too_similar": d < MIN_DISTANCE}


def record(words, params, stem=None):
    os.makedirs(os.path.dirname(INDEX), exist_ok=True)
    with open(INDEX, "a", encoding="utf-8") as f:
        f.write(json.dumps({"words": [w for w in words if w], "stem": stem,
                            "parameters": _numeric(params)}) + "\n")
