"""Offline regression test for the vetting logic -- no API calls, no network.

Run:  python scripts/selftest.py

This exists because the pipeline has now silently broken twice in ways no run
would report: `img_bytes` vs `image_bytes` meant rule 5 never executed, and an
`update()` with an explicit field list threw away the rule-5a answers for weeks.
Both were pure-logic faults reachable without a single API call. Everything
here is deterministic and free, so there is no excuse for not running it after
touching the gate, the prune guards or the query ladder.
"""
import os, sys
D = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, D)
import sd_score as S
import image_vetting as T

def W(**kw):
    return {w: {"verdict": v} for w, v in kw.items()}

fails = []
def eq(label, got, want):
    ok = got == want
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}")
    if not ok:
        fails.append((label, got, want))

print("--- gate_decision (>=2 of 3, root must not be denied) ---")
w = ["light", "abundant", "plush"]

g = S.gate_decision(w, W(light="yes", abundant="yes", plush="no"), l1="light")
eq("2 of 3 confirmed, root yes -> PASS", g["gate"], True)
eq("  margin", g["gate_margin"], 0.67)
eq("  unconfirmed", g["words_unconfirmed"], ["plush"])

g = S.gate_decision(w, W(light="no", abundant="yes", plush="yes"), l1="light")
eq("root DENIED, 2 leaves confirmed -> FAIL", g["gate"], False)
eq("  reason", g["reject_reason"], "root_denied:light")

g = S.gate_decision(w, W(light="yes", abundant="no", plush="no"), l1="light")
eq("only 1 of 3 -> FAIL", g["gate"], False)

g = S.gate_decision(w, W(light="yes", abundant="yes", plush="yes"), l1="light")
eq("3 of 3 -> PASS", g["gate"], True)
eq("  margin", g["gate_margin"], 1.0)

# n/a leaves the denominator
g = S.gate_decision(w, W(light="yes", abundant="yes", plush="n/a"), l1="light")
eq("2 determinable both yes, 1 n/a -> PASS", g["gate"], True)
eq("  margin (n/a out of denominator)", g["gate_margin"], 1.0)
eq("  n/a still counts as unconfirmed", g["words_unconfirmed"], ["plush"])

g = S.gate_decision(w, W(light="yes", abundant="no", plush="n/a"), l1="light")
eq("1 of 2 determinable -> FAIL (need=2)", g["gate"], False)

g = S.gate_decision(w, W(light="n/a", abundant="n/a", plush="n/a"), l1="light")
eq("nothing determinable -> PASS (unverifiable)", g["gate"], True)

# 2-word L2 path: 2 of 2 = the same requirement as before
g = S.gate_decision(["light", "abundant"], W(light="yes", abundant="no"), l1="light")
eq("L2 path 1 of 2 -> FAIL", g["gate"], False)
g = S.gate_decision(["light", "abundant"], W(light="yes", abundant="yes"), l1="light")
eq("L2 path 2 of 2 -> PASS", g["gate"], True)

# single determinable word
g = S.gate_decision(w, W(light="yes", abundant="n/a", plush="n/a"), l1="light")
eq("1 determinable, confirmed -> PASS", g["gate"], True)

print("\n--- build_queries (re-search ladder) ---")
qs = T.build_queries({"L1": "light", "L2": "abundant", "L3": "plush"})
for i, q in enumerate(qs, 1):
    print(f"  round {i}: {q!r}")
eq("5 rounds", len(qs), 5)
eq("round 1 == build_query", qs[0], T.build_query({"L1": "light", "L2": "abundant", "L3": "plush"}))

qs2 = T.build_queries({"L1": "light", "L2": "abundant", "L3": ""})
print("  no-L3 path:", qs2)
eq("no double spaces", all("  " not in q for q in qs2), True)
eq("no duplicate queries", len(qs2), len(set(qs2)))

print("\n--- is_blocked ---")
for u, want in [
    ("https://www.tiktok.com/x.jpg", True),
    ("https://lookaside.instagram.com/a.jpg", True),
    ("https://i.pinimg.com/564x/a.jpg", True),
    ("https://cdn.trendhunterstatic.com/a.jpg", True),
    ("https://cdn.runrepeat.com/a.jpg", False),
    ("https://notinstagram.com/a.jpg", False),
]:
    eq(f"{u[:44]}", T.is_blocked(u), want)

print("\n--- schema ---")
eq("OUT_FIELDS count", len(T.OUT_FIELDS), 28)
eq("  the graded DV the regression needs", "SD_Percentile" in T.OUT_FIELDS, True)
eq("  and its ordinal companion", "SD_Rank" in T.OUT_FIELDS, True)
eq("  the choice is auditable", "Chunk_Considered" in T.OUT_FIELDS, True)
eq("  and so is what it was made on", "Leaf_Evidence" in T.OUT_FIELDS, True)
eq("SD NEVER gates an attach (v3)", S.SD_MIN_KEEP, None)
eq("  wrong pole recorded, not enforced", S.WRONG_POLE_MARGIN, -1)
eq("  gate version bumped so old verdicts retire", S.GATE_VERSION, 4)
eq("  SD prompt version in the cache key", S.SD_PROMPT_VERSION, 4)

print("\n--- leaf_evidence: W selects, S measures, and they never swap ---")
# Ranking is lexicographic: word count first, then the LEAF word, then L2, then
# the root -- which every sneaker photo scores 5-6 on and so must not decide.
three = {"words_confirmed": ["light", "airy", "breezy"],
         "intensities": {"light": 5, "airy": 4, "breezy": 3}}
two_strong = {"words_confirmed": ["light", "airy"],
              "intensities": {"light": 7, "airy": 7, "breezy": 7}}
eq("3 of 3 beats 2 of 3 however strong",
   S.leaf_evidence(three, "light", "airy", "breezy") >
   S.leaf_evidence(two_strong, "light", "airy", "breezy"), True)

leaf_hi = {"words_confirmed": ["light", "airy", "breezy"],
           "intensities": {"light": 5, "airy": 2, "breezy": 6}}
leaf_lo = {"words_confirmed": ["light", "airy", "breezy"],
           "intensities": {"light": 7, "airy": 7, "breezy": 2}}
eq("among equals, the stronger LEAF word wins",
   S.leaf_evidence(leaf_hi, "light", "airy", "breezy") >
   S.leaf_evidence(leaf_lo, "light", "airy", "breezy"), True)

denied_hi = {"words_confirmed": ["light", "airy"],
             "intensities": {"light": 5, "airy": 5, "breezy": 7}}
denied_lo = {"words_confirmed": ["light", "airy"],
             "intensities": {"light": 5, "airy": 5, "breezy": 1}}
eq("intensity on an UNCONFIRMED word counts for nothing",
   S.leaf_evidence(denied_hi, "light", "airy", "breezy") ==
   S.leaf_evidence(denied_lo, "light", "airy", "breezy"), True)

eq("evidence survives a JSON round-trip as a comparable key",
   list(S.leaf_evidence(three, "light", "airy", "breezy")),
   [3, 3.0, 4.0, 5.0])

print("\n--- comparative S: block stitching (no API) ---")
eq("SD prompt version bumped for the comparative rater", S.SD_PROMPT_VERSION, 4)

# Two blocks sharing anchors A and B. Block-local ranks are NOT comparable --
# 'd' is rank 0 in block 2 but that only makes it the most `neg` of THAT block.
# Mapping each block onto its own anchors is what makes the two commensurable.
b1 = {"a": 0.0, "A": 1.0, "c": 2.0, "B": 3.0, "e": 4.0}
b2 = {"d": 0.0, "A": 1.0, "f": 2.0, "B": 3.0}
merged, degen = S.stitch_blocks([b1, b2], ["A", "B"])
eq("anchors land on 0 and 1 in both blocks", (merged["A"], merged["B"]), (0.0, 1.0))
eq("  'c' sits midway between the anchors", merged["c"], 0.5)
eq("  'f' (same relative slot, other block) agrees", merged["f"], 0.5)
eq("  outside-anchor items extrapolate, not clamp", merged["a"] < 0.0, True)
eq("  no degenerate blocks here", degen, [])

# A block whose anchors tie carries no scale: there is nothing to interpolate
# between, and dividing by that zero span would silently produce inf/NaN.
flat = {"x": 0.0, "A": 1.0, "B": 1.0, "y": 2.0}
merged2, degen2 = S.stitch_blocks([b1, flat], ["A", "B"])
eq("tied anchors flag the block instead of dividing by zero", degen2, [1])
eq("  and every value stays finite",
   all(v == v and abs(v) != float("inf") for v in merged2.values()), True)

# One block, one anchor present -> also degenerate, same treatment
merged3, degen3 = S.stitch_blocks([{"p": 0.0, "A": 1.0}], ["A", "B"])
eq("a block missing an anchor is degenerate too", degen3, [0])
eq("SINGLE_SHOE_REQUIRED (v2.3: count does not gate)",
   T.SINGLE_SHOE_REQUIRED, False)
eq("FETCH_N", T.FETCH_N, 20)
eq("MAX_ATTACH_ROUNDS", T.MAX_ATTACH_ROUNDS, 5)
eq("MIN_POOL (best-of-pool spans chunks)", T.MIN_POOL, 3)
eq("  and is bigger than 1, or the comparison never happens", T.MIN_POOL > 1, True)
eq("VIEW_ACCEPT (v2.2: angle relaxed)", T.VIEW_ACCEPT, ("full", "near", "lateral"))
eq("  'other' still rejected", "other" in T.VIEW_ACCEPT, False)
eq("  full ranks above lateral", T.VIEW_RANK["full"] < T.VIEW_RANK["lateral"], True)

print("\n--- Agent V gate (v_verdict), incl. the 3 bad v2 attachments ---")

def V(**kw):
    """A model answer for a clean, acceptable single-shoe photo, overridden."""
    base = dict(shoe_count=1, has_human=False, has_overlay=False,
                is_product_photo=True, structure_clear=True,
                background_clean=True, view_quality="near",
                shoe_dominates=True, has_logo=False, confidence=0.9)
    base.update(kw)
    return T.v_verdict(base)

eq("clean single shoe, near view -> ACCEPT", V()["reject_reason"], None)
eq("lateral now ACCEPTED (Meshy handles depth)",
   V(view_quality="lateral")["reject_reason"], None)
eq("full ACCEPTED", V(view_quality="full")["reject_reason"], None)
eq("outsole/top-down still rejected",
   V(view_quality="other")["reject_reason"], "view:other")

# the three images the v2 trace wrongly attached
eq("`plush`  worn pair on feet -> reject",
   V(shoe_count=2, has_human=True)["reject_reason"], "worn_or_human_present")
eq("`responsive`  banner with headline -> reject",
   V(shoe_count=2, has_overlay=True)["reject_reason"], "text_or_graphic_overlay")
eq("`serious`  shoe on box + wallpaper -> reject",
   V(background_clean=False)["reject_reason"], "background_not_clean")

# v2.3: the count no longer gates -- recorded, never rejecting
eq("pair -> ACCEPTED (count relaxed)", V(shoe_count=2)["reject_reason"], None)
eq("unparseable count -> ACCEPTED", V(shoe_count=None)["reject_reason"], None)
eq("pair + spare (4) -> ACCEPTED", V(shoe_count=4)["reject_reason"], None)

# ...but a LINEUP is not a pair. `hydrophobic/clean` attached five shoes
# receding into the distance; the cap must survive the count relaxation.
eq("lineup of 5 -> REJECT (cap independent of the relaxation)",
   V(shoe_count=5)["reject_reason"], "lineup:5_shoes")
eq("lineup of 9 -> REJECT", V(shoe_count=9)["reject_reason"], "lineup:9_shoes")
eq("  but the count is still RECORDED", V(shoe_count=2)["shoe_count"], 2)
eq("  and single_shoe stays derived", V(shoe_count=2)["single_shoe"], False)
eq("worn pair still rejected (occlusion, not count)",
   V(shoe_count=2, has_human=True)["reject_reason"], "worn_or_human_present")

eq("blurred / cut-off shoe -> reject",
   V(structure_clear=False)["reject_reason"], "structure_unclear")
eq("low confidence -> reject",
   V(confidence=0.4)["reject_reason"], "low_confidence:0.40")

# legacy cache entries must not crash
eq("legacy bool view maps to 'full'",
   T.v_verdict({"is_three_quarter_view": True})["view_quality"], "full")

print("\n--- prune: fused pair is kept, not rejected (v2.3) ---")
import numpy as np
import prune as P
from PIL import Image
from io import BytesIO
_f = np.full((400, 600, 3), 255, np.uint8)
_f[150:300, 60:400] = 40                     # one fused silhouette
_b = BytesIO(); Image.fromarray(_f).save(_b, "PNG")
_png, _i = P.prune(_b.getvalue(), background_uniform=True, expect_shoes=2)
eq("fused pair -> ACCEPTED", _png is not None, True)
eq("  flagged fused", _i["fused"], True)
eq("  no reject reason", _i["reason"], None)

print("\n--- v2.1 prune guards ---")
import numpy as np
import prune as P
# a synthetic frame: two separated blobs on white -> trims to one
img = np.full((400, 600, 3), 255, np.uint8)
img[150:300, 60:240] = 40      # blob A (larger)
img[170:290, 360:520] = 40     # blob B
from PIL import Image
from io import BytesIO
buf = BytesIO(); Image.fromarray(img).save(buf, "PNG")
png, info = P.prune(buf.getvalue(), background_uniform=True, expect_shoes=2)
eq("two separated blobs -> trimmed", (png is not None, info["trimmed"], info["n_components"]),
   (True, True, 2))

# one blob but the model counted 2 -> kept and flagged (v2.3; the strict
# rejection this used to assert is gone -- see the v2.3 block above)
img2 = np.full((400, 600, 3), 255, np.uint8)
img2[150:300, 60:400] = 40
buf2 = BytesIO(); Image.fromarray(img2).save(buf2, "PNG")

# mask covering the scene -> reject
img3 = np.random.randint(0, 255, (400, 600, 3), dtype=np.uint8)
buf3 = BytesIO(); Image.fromarray(img3).save(buf3, "PNG")
png3, info3 = P.prune(buf3.getvalue(), background_uniform=True, expect_shoes=1)
eq("scene-covering mask -> reject", png3 is None, True)
eq("  reason", info3["reason"].startswith("mask_covers_scene"), True)

# transparent PNG must be COMPOSITED onto white, not converted (a plain
# RGBA->RGB convert leaves transparent pixels black and prints a black
# rectangle into the asset -- observed on the v2.2 `responsive` attachment)
rgba = Image.new("RGBA", (600, 400), (0, 0, 0, 0))
for y in range(150, 300):
    for x in range(100, 420):
        rgba.putpixel((x, y), (220, 220, 220, 255))
bufa = BytesIO(); rgba.save(bufa, "PNG")
png5, info5 = P.prune(bufa.getvalue(), background_uniform=True, expect_shoes=1)
eq("transparent PNG -> accepted", png5 is not None, True)
eq("  flagged had_alpha", info5.get("had_alpha"), True)
_a = np.array(Image.open(BytesIO(png5)).convert("RGB"))
eq("  NO black pixels from lost alpha", int((_a.sum(axis=2) < 40).sum()), 0)

# ordinary single subject still passes
png4, info4 = P.prune(buf2.getvalue(), background_uniform=True, expect_shoes=1)
eq("single subject -> accept", png4 is not None, True)
eq("  not trimmed", info4["trimmed"], False)

print("\n--- AGENT BOUNDARY: no fetching on the Translator side ---")
# The Translator adjudicates, the Trend agent acquires. That split is only real
# if it is checkable, so this walks every Translator-side module and fails on any
# direct network import. `acquire` is the one sanctioned door between them.
import re as _re
# The whole Translator agent folder, not just its `kansei-*` skills: the check
# used to key on the name prefix, which meant renaming a skill could silently
# drop it out of coverage. Ownership is the folder now.
_AGENT = os.path.dirname(os.path.dirname(os.path.dirname(D)))   # KanseiTranslatorAgent/
_BANNED = _re.compile(r"^\s*(?:import\s+(requests|urllib)\b"
                      r"|from\s+(requests|urllib|fetcher)\b"
                      r"|import\s+fetcher\b)", _re.M)
_offenders = []
for _dirpath, _dirnames, _files in os.walk(_AGENT):
    if "__pycache__" in _dirpath:
        continue
    for _fn in _files:
        if not _fn.endswith(".py"):
            continue
        _p = os.path.join(_dirpath, _fn)
        _src = open(_p, encoding="utf-8", errors="ignore").read()
        if _BANNED.search(_src):
            _offenders.append(os.path.relpath(_p, _AGENT))
eq("no requests/urllib/fetcher imports under KanseiTranslatorAgent/", _offenders, [])

# ...and the door itself must exist and expose the contract
import acquire as _acq
for _name in ("search_round", "fetch_batch", "fetch", "build_queries",
              "is_blocked", "keyring", "load_key", "tier0_sentences"):
    eq(f"acquire.{_name} present", hasattr(_acq, _name), True)
eq("blocklist lives with the acquirer", "tiktok.com" in _acq.DOMAIN_BLOCKLIST, True)
eq("serper cache lives with the acquirer",
   os.path.basename(os.path.dirname(_acq.CACHE_SERPER)), "market-intel-target-search")
eq("acquirer sits in the Trend agent's folder",
   os.path.basename(_acq.AGENT_DIR), "TrendMarketIntelligenceAgent")
eq("translator keeps no serper cache",
   os.path.exists(os.path.join(os.path.dirname(D), "cache_serper")), False)
eq("both sides resolve the same data root",
   _acq.ROOT_DIR, T.ROOT_DIR)

print("\n--- GRAPH WIRING: every skill declared, every node accounted for ---")
# The orchestrator declares which node runs which agent's which skill, and that
# declaration is only worth having if something checks it. Adding a skill and
# forgetting to wire it up, or renaming a node, both surface here rather than in
# a report six branches into a sweep. Free and offline, like everything above.
sys.path.insert(0, os.path.join(T.ROOT_DIR, "orchestrator"))
import skill_map as _sm
eq("skill_map agrees with the tree and with graph.py", _sm.verify(quiet=True), [])

print("\n" + ("ALL PASS" if not fails else f"{len(fails)} FAILURES: {fails}"))
sys.exit(1 if fails else 0)

