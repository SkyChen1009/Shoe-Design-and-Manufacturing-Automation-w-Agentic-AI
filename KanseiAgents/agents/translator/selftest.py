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
_r = D
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as KP  # noqa: E402  -- also puts every agent folder on sys.path
import sd_score as S
import image_vetting as T

fails = []
def eq(label, got, want):
    ok = got == want
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}")
    if not ok:
        fails.append((label, got, want))

print("--- word_gate (relaxed): search evidence first, model as a sanity check ---")
def V(**kw):
    return {"words": kw}

G = lambda v, t="": T.word_gate(v, "retro", "vintage", t)["reject_reason"]
eq("model confirms both -> PASS", G(V(retro="yes", vintage="yes")), None)
eq("model confirms one -> PASS", G(V(retro="yes", vintage="no")), None)
eq("model n/a on both, title has a word -> PASS",
   G(V(retro="n/a", vintage="n/a"), "Barefoot Sneakers Retro Run"), None)
eq("model denies both -> FAIL, even if the title has them",
   G(V(retro="no", vintage="no"), "Vintage Retro Sneaker"), "style_denied:retro+vintage")
eq("no evidence anywhere -> FAIL",
   G(V(retro="n/a", vintage="no"), "Classic Leather Shoe"), "no_style_evidence")
eq("hyphenated words match spaced titles",
   T.word_gate(V(), "retro", "old-school", "Old School Runner")["words_in_title"], ["old-school"])
eq("no word answers, no title -> FAIL", G({}), "no_style_evidence")
eq("root-only (poll set): title has the root -> PASS",
   T.word_gate(V(retro="n/a"), "retro", "", "OS Retro Sneaker")["reject_reason"], None)
eq("root-only: model denies the root -> FAIL",
   T.word_gate(V(retro="no"), "retro", "", "Retro")["reject_reason"], "style_denied:retro")

print("\n--- build_prompt: one call carries both checks ---")
p2 = T.build_prompt(["retro", "chunky"])
eq("word question present with words", '"chunky"' in p2 and "10. WORDS" in p2, True)
eq("JSON asks for the words", '"words": {"retro": "yes|no|n/a"' in p2, True)
eq("no word question without words", "10. WORDS" in T.build_prompt(), False)
p3 = T.build_prompt(["retro", "vintage"], refs=(2, 3), root="retro", style=True)
eq("with a reading: preamble names the reference counts",
   p3.startswith("You will see 6 images. The FIRST 2"), True)
eq("  closeness and style are asked", '"closeness": <1-5>' in p3 and '"style"' in p3, True)
eq("closeness threshold", T.CLOSENESS_MIN, 4)

print("\n--- build_queries (3 rounds, both words every round) ---")
qs = T.build_queries({"L1": "retro", "L2": "chunky", "L3": ""})
for i, q in enumerate(qs, 1):
    print(f"  round {i}: {q!r}")
eq("3 rounds", len(qs), 3)
eq("every round keeps the L2 word", all("chunky" in q for q in qs), True)
eq("every round keeps the root", all("retro" in q for q in qs), True)
eq("no double spaces", all("  " not in q for q in qs), True)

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
eq("OUT_FIELDS count (v5 adds Reading)", len(T.OUT_FIELDS), 29)
eq("  Reading is the last column", T.OUT_FIELDS[-1], "Reading")
eq("  table_row fills every column", len(T.table_row(
    {"L1": "retro", "L2": "chunky"}, {"url": "u"})), 29)
eq("  and carries the reading id", T.table_row(
    {"L1": "retro", "L2": "chunky"}, {"url": "u", "reading": "abc"})[-1], "abc")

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
eq("MAX_ATTACH_ROUNDS", T.MAX_ATTACH_ROUNDS, 3)
eq("VET_WORKERS", T.VET_WORKERS, 4)
eq("no SD or pool code left in the fill path",
   any(hasattr(T, n) for n in ("MIN_POOL", "score_words", "measure_axis")), False)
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
# relaxed 2026-10-28: these do not affect parameter extraction -- recorded only
eq("overlay -> ACCEPTED, recorded (relaxed)",
   (V(has_overlay=True)["reject_reason"], V(has_overlay=True)["has_overlay"]), (None, True))
eq("busy background -> ACCEPTED, recorded (prune decides)",
   (V(background_clean=False)["reject_reason"], V(background_clean=False)["background_clean"]),
   (None, False))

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
eq("low model confidence -> ACCEPTED (relaxed)", V(confidence=0.4)["reject_reason"], None)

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
# The whole Translator agent folder: ownership is the folder.
_AGENT = KP.TRANSLATOR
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
eq("no requests/urllib/fetcher imports under agents/translator/", _offenders, [])

# ...and the door itself must exist and expose the contract
import acquire as _acq
for _name in ("search_round", "fetch_batch", "fetch", "build_queries",
              "is_blocked", "keyring", "load_key"):
    eq(f"acquire.{_name} present", hasattr(_acq, _name), True)
eq("blocklist lives with the acquirer", "tiktok.com" in _acq.DOMAIN_BLOCKLIST, True)
eq("serper cache is the shared data cache", _acq.CACHE_SERPER, KP.CACHE_SERPER)
eq("acquirer sits in the Trend agent's folder", _acq.AGENT_DIR, KP.TREND)
eq("translator keeps no serper cache",
   os.path.exists(os.path.join(D, "cache_serper")), False)
eq("both sides resolve the same data root",
   _acq.ROOT_DIR, T.ROOT_DIR)

print("\n--- Lead review L1: whole shoe in frame (measured, not asked) ---")
import review as _rv
W1 = lambda e, a: _rv.whole_shoe_in_frame({"edges_touched": e, "outline_aspect": a})
eq("heel close-up (retro/vintage) -> flagged", W1(["left", "right"], 1.29) is not None, True)
eq("shoe on a full-width colour band (retro/chunky) -> ok", W1(["left", "right"], 2.18), None)
eq("mask leaked to all four edges -> not judged", W1(["left", "right", "top", "bottom"], 1.56), None)
eq("touches the top only -> ok", W1(["top"], 1.13), None)
eq("no edge contact -> ok", W1([], 1.0), None)

print("\n--- agent skills: well-formed, and every file they cite exists ---")
import re as _re2, glob as _gl
import skills as _sk
_code = {os.path.basename(f) for d in ("agents", "ui", "runtime")
         for f in _gl.glob(os.path.join(KP.ROOT, d, "**", "*.*"), recursive=True)} | {
         os.path.basename(f) for d in (KP.IMAGES_DIR, KP.ONTOLOGY_DIR) for f in _gl.glob(os.path.join(d, "*.*"))}
_n = 0
for _ag in _sk.all_agents():
    for _s in _sk.catalog(_ag):
        _n += 1
        _folder = os.path.basename(os.path.dirname(_s["path"]))
        eq(f"{_ag}/{_folder}: name matches folder", _s["name"], _folder)
        eq(f"{_ag}/{_folder}: has a description", len(_s["description"]) > 40, True)
        _body = _sk.load(_ag, _s["name"])
        _cited = set(_re2.findall(r"[A-Za-z_][A-Za-z0-9_]*\.(?:py|csv|md|jsonl|json|txt)", _body))
        _missing = sorted(c for c in _cited if c not in _code and c not in
                          ("overrides.json", "manifest.json", "SKILL.md", "lessons.md"))
        eq(f"{_ag}/{_folder}: every cited file exists", _missing, [])
eq("eight skills across five agents", (_n, len(_sk.all_agents())), (8, 5))
# the numbers the skills state are the numbers the code uses
import aggregate as _ag_m, diversity as _dv_m, review as _rv_m, poll as _pl_m
eq("skill numbers match code",
   (_ag_m.CONTRAST, _dv_m.MIN_DISTANCE, _rv_m.CUT_ASPECT, _rv_m.PANEL_FILL,
    _rv_m.MAX_REPAIR_ROUNDS, _pl_m.POLL_SIZE, _pl_m.POOL_TARGET,
    T.CLOSENESS_MIN, T.MAX_ATTACH_ROUNDS, T.VET_WORKERS),
   (0.6, 0.08, 1.8, 0.88, 3, 5, 20, 4, 3, 4))

print("\n" + ("ALL PASS" if not fails else f"{len(fails)} FAILURES: {fails}"))
sys.exit(1 if fails else 0)

