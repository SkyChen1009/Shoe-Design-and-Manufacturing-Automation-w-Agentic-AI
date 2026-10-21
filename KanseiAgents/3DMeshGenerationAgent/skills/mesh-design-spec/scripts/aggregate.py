"""
Combine the extractions of the SELECTED leaves into one parameter vector.

WHY NOT JUST MERGE
The first version merged with `dict.setdefault`, so the first exemplar won every
contested parameter and the rest contributed nothing. Selecting three leaves
then produced the same design as selecting one -- the differentiation the leaf
words exist to provide was discarded at the last step.

Each selected L3 has its OWN vetted image, and those images genuinely differ.
So each extraction must move the result, in proportion to how well it represents
what the user asked for.

HOW EACH KIND COMBINES, AND WHY IT DIFFERS BY KIND
  ratio, angle   weighted MEAN. These interpolate meaningfully: a design
                 between a 28 mm and a 34 mm heel stack is a 31 mm heel stack.
  count, enum    weighted MODE. Six eyelets and eight eyelets do not average to
                 seven-point-three, and `criss_cross` does not average with
                 `straight_bar`.
  descriptor     COLLECTED, deduplicated, never merged. "open knit" and "smooth
                 leather" have no midpoint; the brief should say both and let
                 the generator resolve it.

CONFLICT IS REPORTED, NOT AVERAGED AWAY
If the chosen leaves disagree strongly on a numeric parameter, the mean
describes NEITHER of them -- a midsole halfway between thin and thick is a shoe
nobody asked for. Those are flagged so the interface can say so.
"""
import glob as _glob
import json as _json
import os as _os
import statistics as _st

# CONTRAST AGAINST THE CORPUS, NOT ONLY A MEAN OF THE SELECTION.
# A weighted mean of up to six exemplars sits closer to the corpus average than
# any of them, and the corpus average is one shoe. Measured 2026-10-22: designs
# for `light`, `comfortable` and `light/hydrophobic` came out as the same
# silhouette. So the selection's mean is pushed AWAY from the corpus mean, by
# CONTRAST of the gap between them -- what makes these words different from the
# average shoe is exaggerated rather than diluted -- and kept inside the range
# the corpus actually spans, so the push can never invent a shoe no photograph
# showed. 0 reproduces the old behaviour exactly.
CONTRAST = 0.6

# Fraction of the combined range beyond which leaves are treated as disagreeing
# rather than merely varying.
CONFLICT_SPREAD = 0.45

DESCRIPTOR_SUFFIXES = (".shape", ".texture", ".color")
DISCRETE_SUFFIXES = (".pair_count", ".panel_count", ".seam_count",
                     ".lacing_pattern", ".perforation_density")


def _kind(key, value):
    if key.endswith(".image_segment"):
        return "artifact"
    if key.endswith(DESCRIPTOR_SUFFIXES):
        return "descriptor"
    if key.endswith(DISCRETE_SUFFIXES):
        return "discrete"
    if isinstance(value, (int, float)):
        return "numeric"
    return "descriptor"


def corpus_stats(cache_dir=None):
    """{numeric parameter: (mean, min, max)} over every cached extraction.

    The reference the contrast is measured from. Read from Visual Design's
    `cache_2d/` (read-only), so it widens as more images are extracted.
    """
    if cache_dir is None:
        root = _os.path.dirname(_os.path.abspath(__file__))
        while not _os.path.exists(_os.path.join(root, ".kansei_root")):
            parent = _os.path.dirname(root)
            if parent == root:
                return {}
            root = parent
        cache_dir = _os.path.join(root, "VisualDesignAgent", "skills",
                                  "mesh-parameter-extraction", "cache_2d")
    vals = {}
    for fn in _glob.glob(_os.path.join(cache_dir, "*.json")):
        try:
            with open(fn, encoding="utf-8") as f:
                p = (_json.load(f) or {}).get("parameters") or {}
        except (OSError, ValueError):
            continue
        for k, v in p.items():
            if isinstance(v, (int, float)) and _kind(k, v) == "numeric":
                vals.setdefault(k, []).append(float(v))
    return {k: (_st.mean(v), min(v), max(v)) for k, v in vals.items() if len(v) >= 3}


def aggregate(entries, corpus=None, contrast=CONTRAST):
    """`entries` is [(label, weight, parameters_dict), ...] -> (params, report).

    `label` names the path the extraction came from, so every value can be
    traced back to the leaf that produced it. `corpus` is `corpus_stats()`;
    without it numeric values are the plain weighted mean.
    """
    entries = [(l, max(float(w), 1e-6), p) for l, w, p in entries if p]
    if not entries:
        return {}, {"sources": [], "conflicts": [], "provenance": {}}

    keys = set()
    for _l, _w, p in entries:
        keys |= set(p)

    out, prov, conflicts = {}, {}, []
    for k in sorted(keys):
        vals = [(l, w, p[k]) for l, w, p in entries if p.get(k) is not None]
        if not vals:
            continue
        kind = _kind(k, vals[0][2])

        if kind == "artifact":
            out[k] = vals[0][2]
            continue

        if kind == "numeric":
            nums = [(l, w, float(v)) for l, w, v in vals
                    if isinstance(v, (int, float))]
            if not nums:
                continue
            tot = sum(w for _l, w, _v in nums)
            mean = sum(w * v for _l, w, v in nums) / tot
            value, kind = mean, "weighted_mean"
            ref = (corpus or {}).get(k)
            if ref and contrast:
                c_mean, c_lo, c_hi = ref
                value = min(max(mean + contrast * (mean - c_mean), c_lo), c_hi)
                kind = "contrast_from_corpus"
            out[k] = round(value, 4)
            lo = min(v for _l, _w, v in nums)
            hi = max(v for _l, _w, v in nums)
            prov[k] = {"value": out[k], "kind": kind,
                       "selection_mean": round(mean, 4),
                       "corpus_mean": round(ref[0], 4) if ref else None,
                       "from": [{"path": l, "value": round(v, 4), "weight": round(w, 3)}
                                for l, w, v in nums]}
            if len(nums) > 1 and mean and (hi - lo) / max(abs(mean), 1e-6) > CONFLICT_SPREAD:
                conflicts.append({
                    "parameter": k, "spread": round(hi - lo, 4),
                    "mean": out[k],
                    "detail": [{"path": l, "value": round(v, 4)} for l, w, v in nums],
                    "note": "the chosen leaves disagree; the mean describes "
                            "neither of them"})
            continue

        if kind == "discrete":
            tally = {}
            for l, w, v in vals:
                tally[v] = tally.get(v, 0) + w
            best = max(tally.items(), key=lambda kv: kv[1])[0]
            out[k] = best
            prov[k] = {"value": best, "kind": "weighted_mode",
                       "from": [{"path": l, "value": v, "weight": round(w, 3)}
                                for l, w, v in vals]}
            continue

        # descriptor: keep every distinct wording, best-weighted first
        seen, ordered = set(), []
        for l, w, v in sorted(vals, key=lambda x: -x[1]):
            s = str(v).strip()
            if s and s.lower() not in seen:
                seen.add(s.lower())
                ordered.append(s)
        out[k] = "; ".join(ordered[:3])
        prov[k] = {"value": out[k], "kind": "collected",
                   "from": [{"path": l, "value": str(v)} for l, w, v in vals]}

    return out, {"sources": [l for l, _w, _p in entries],
                 "conflicts": conflicts, "provenance": prov}


def differentiation(entries):
    """How much do these extractions actually differ? Diagnostic, not a gate.

    If this is near zero the selected leaves are illustrated by near-identical
    photographs, and no amount of prompt weighting will make the designs differ.
    That is a corpus problem, and it should be visible as one.
    """
    nums = {}
    for _l, _w, p in entries:
        for k, v in (p or {}).items():
            if isinstance(v, (int, float)) and _kind(k, v) == "numeric":
                nums.setdefault(k, []).append(float(v))
    scores = []
    for k, vs in nums.items():
        if len(vs) > 1:
            m = _st.mean(vs)
            if abs(m) > 1e-6:
                scores.append(_st.pstdev(vs) / abs(m))
    return {"parameters_compared": len(scores),
            "mean_relative_spread": round(_st.mean(scores), 4) if scores else 0.0}
