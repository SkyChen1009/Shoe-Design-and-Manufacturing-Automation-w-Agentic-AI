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

print("\n--- R10 siblings: simulated cases, a fake judge, a scratch cache ---")
import re as _re10, tempfile as _tf10
import ontology as O
_JUDGE = {frozenset(p): l for p, l in [
    (("chunky", "slim"), "opposite"), (("stiff", "firm"), "same"),
    (("rigid", "firm"), "same"), (("flexible", "stiff"), "opposite"),
    (("chunky", "colorful"), "distinct"), (("sturdy", "rigid"), "same")]}
_calls = []
def _fake(prompt, omit=False):
    pairs = _re10.findall(r'^\d+\. "([^"]+)" \+ "([^"]+)"', prompt, _re10.M)
    _calls.append(len(pairs))
    labs = [_JUDGE.get(frozenset(p), "distinct") for p in pairs]
    return {"labels": labs[:-1] if omit else labs}
O.R10_CACHE = os.path.join(_tf10.mkdtemp(), "r10.json")
_lab = O.r10_labels("retro", [("chunky", "slim"), ("chunky", "colorful")], ask=_fake)
eq("opposite siblings are flagged (chunky + slim)", _lab[("chunky", "slim")], "opposite")
eq("distinct siblings pass (chunky + colorful)", _lab[("chunky", "colorful")], "distinct")
_n0 = len(_calls)
eq("the key is order-free: (slim, chunky) is a cache hit",
   O.r10_labels("retro", [("slim", "chunky")], ask=_fake)[("slim", "chunky")], "opposite")
eq("  ...and costs no call", len(_calls), _n0)
eq("near-synonyms are flagged (stiff + firm)",
   O.r10_conflicts("supportive", "stiff", ["firm", "padded"], ask=_fake), [("firm", "same")])
_n0 = len(_calls)
O.r10_labels("minimal", [("chunky", "slim")], ask=_fake)
eq("the same pair under another root is judged afresh (context matters)",
   len(_calls), _n0 + 1)
_l = O.r10_labels("classic", [("clean", "basic"), ("clean", "elegant")],
                  ask=lambda p: _fake(p, omit=True))
eq("a short answer leaves BOTH unjudged (order unknown), not guessed",
   sorted(_l.values()), ["unjudged", "unjudged"])
eq("  unjudged counts as a conflict (fail-closed)",
   O.r10_conflicts("classic", "clean", ["basic"], ask=lambda p: {"labels": "x"}),
   [("basic", "unjudged")])
_n0 = len(_calls)
O.r10_labels("classic", [("clean", "basic")], ask=_fake)
eq("  and is not cached: the next run asks again", len(_calls), _n0 + 1)
eq("swap check: a new word that duplicates a sibling is caught",
   O.swap_check("supportive", ["stable", "padded", "rigid", "firm", "sturdy"], ["rigid"],
                ask=_fake), [("rigid", "firm", "same"), ("rigid", "sturdy", "same")])
eq("swap check: two new words that duplicate EACH OTHER are caught",
   O.swap_check("supportive", ["stiff", "firm", "a", "b", "c"], ["stiff", "firm"],
                ask=_fake), [("stiff", "firm", "same")])
eq("swap check: a new opposite of a sibling is caught",
   O.swap_check("minimal", ["flexible", "stiff"], ["stiff"], ask=_fake),
   [("stiff", "flexible", "opposite")])
eq("rebuild: a candidate that clashes with a picked sibling is skipped",
   bool(O.r10_conflicts("retro", "slim", ["chunky"], ask=_fake)), True)
_ovp = O.OVERRIDES
_mt = os.path.getmtime(_ovp)
_tree = O.current_tree()
_sup = _tree["minimal"]
try:
    O.swap("minimal", [(_sup[0], "rigid")], ask=lambda p: {"labels": ["same"] * 40})
    eq("swap is REFUSED when R10 flags it", "applied", "refused")
except SystemExit as e:
    eq("swap is REFUSED when R10 flags it", "R10 refuses" in str(e), True)
eq("  and nothing was written", os.path.getmtime(_ovp), _mt)
# the admin's own picks are advice-only
_r9, _lo = O.r9_scores, O.load_overrides
O.r9_scores = lambda ws: {w: 1 for w in ws}
O.load_overrides = lambda: {"banned": {}, "pinned": {}, "forced": {},
                            "chosen": {"retro": _tree["retro"]}}
import io as _io10, contextlib as _cl10
with _cl10.redirect_stdout(_io10.StringIO()):
    _flag, _pairs = O.audit(ask=_fake)
O.r9_scores, O.load_overrides = _r9, _lo
eq("audit never flags a word the admin chose",
   [w for r, w in _flag if r == "retro"], [])
eq("  but still flags the others", len([1 for r, _w in _flag if r == "classic"]), 5)
eq("rule numbers have no gap: R1..R10 documented",
   all(f"R{i} " in O.__doc__ for i in range(1, 11)), True)

print("\n--- one shoe model per root (L4): titles, the fill cap, the Lead's check ---")
import acquire as _aq
eq("every Jordan is one line", [_aq.model_line(t) for t in (
    "Air Jordan 4 Retro Comic Off White", '"Miami Vice" Jordan 7 Retro Shoes',
    "AJ1 Mid Grey")], ["jordan"] * 3)
eq("other known lines", [_aq.model_line(t) for t in (
    "Reebok Classic Leather Vintage", "Converse Chuck 70 Hi", "OS Retro Sneaker - Black")],
   ["classic leather", "chuck taylor", ""])
eq("'Retro' in a model name is not style evidence",
   T._in_title("retro", "Air Jordan 5 Retro Soft Pink"), False)
eq("  but a plain 'Retro' product still is", T._in_title("retro", "OS Retro Sneaker"), True)
eq("  and a non-release word in a model title still counts",
   T._in_title("pink", "Air Jordan 5 Retro Soft Pink"), True)
_fetched = []
_sr, _fb, _vc = _aq.search_round, _aq.fetch_batch, T.vet_candidate
eq("sneakers only: other kinds of shoe are read from the title", [_aq.not_sneaker(t) for t in (
    "Vintage 90s Suede Platform Loafers: Chunky Block H", "Elerhythm Women's Two Tone Mary Jane C",
    "70s Retro Women's Slip-on Canvas Shoe", "Nike Air Max with visible heel unit")],
   ["loafers", "mary jane", "", ""])
_aq.search_round = lambda row, rnd, ring=None, queries=None: (
    ("q", [{"url": "u1", "title": "Air Jordan 5 Retro"},
           {"url": "u2", "title": "Jordan 7 Retro"},
           {"url": "u4", "title": "Vintage Suede Platform Loafers"},
           {"url": "u3", "title": "Saucony Jazz Retro"}]) if rnd == 1 else (None, []))
_aq.fetch_batch = lambda metas, exclude=(), on_skip=None: (
    _fetched.extend(m["url"] for m in metas) or
    [dict(m, asset=m["url"]) for m in metas if m["url"] not in exclude])
T.vet_candidate = lambda c, *a, **k: {"accept": True, "phash": "ffffffffffffffff"}
_lines = {"jordan"}
_got = T.fill_path({"L1": "retro", "L2": "chic"}, None, set(), [], want=1, used_lines=_lines)
_aq.search_round, _aq.fetch_batch, T.vet_candidate = _sr, _fb, _vc
eq("a root that has a Jordan never downloads another", _fetched, ["u3"])
eq("  the other shoe fills the path", [g["title"] for g in _got], ["Saucony Jazz Retro"])
import review as _rv
_rows = [{"L1": "retro", "L2": "chic", "Title": "Air Jordan 5 Retro", "Reading": ""},
         {"L1": "retro", "L2": "colorful", "Title": "Jordan 7 Retro", "Reading": ""},
         {"L1": "retro", "L2": "slim", "Title": "Air Jordan 1 Low", "Reading": "abc"},
         {"L1": "classic", "L2": "clean", "Title": "Air Jordan 1", "Reading": ""}]
eq("Lead review: the second Jordan on a root's generic five is caught",
   [(r["L2"], p) for r, p in _rv.one_model_per_root(_rows)],
   [("colorful", ["same_model_line:jordan(also on chic)"])])
eq("  a reading's five and another root are separate scopes",
   len(_rv.one_model_per_root(_rows, "classic")), 0)
eq("root_lines reads one scope", T.root_lines(_rows, "retro"), {"jordan"})

print("\n--- poll sets: fixed order, migration from the one-set layout ---")
import poll as _pl, shutil as _sh, json as _js
eq("one model line per set: two Jordans are caught", _pl.duplicate_lines(
    [{"title": "Air Jordan 4 Retro"}, {"title": "Air Jordan 1 Flight"},
     {"title": "OS Retro Sneaker"}]), ["jordan"])
# every real set holds one shoe per line, unless the admin kept it as an exception
_bad = [f"{_r}/set{_s['n']}" for _r in os.listdir(KP.POLL)
        if os.path.exists(os.path.join(KP.POLL, _r, "manifest.json"))
        for _s in (_pl.load_manifest(_r) or {"sets": []})["sets"]
        if _pl.duplicate_lines(_s["images"])
        and not (_s.get("approved") or {}).get("exception")]
eq("  every built set obeys it (admin exceptions excepted)", _bad, [])
_tmp = _tf10.mkdtemp()
_oldpoll = KP.POLL
KP.POLL = _tmp
_d = os.path.join(_tmp, "retro")
os.makedirs(os.path.join(_d, "history", "1"))
_ims = [{"id": f"p{i}", "file": f"p{i}.png", "url": f"u{i}", "style": "s", "title": "t"}
        for i in range(1, 6)]
for _im in _ims:
    open(os.path.join(_d, "history", "1", _im["file"]), "wb").write(b"x")
_js.dump({"root": "retro", "version": 1, "images": _ims, "history":
          [{"version": 1, "images": _ims}],
          "approved": {"by": "admin", "version": 1}},
         open(os.path.join(_d, "manifest.json"), "w"))
_m = _pl.load_manifest("retro")
eq("an interrupted refresh migrates to set 1, approval kept",
   [(s["n"], s["dir"], bool(s["approved"])) for s in _m["sets"]], [(1, "set1", True)])
eq("  its images moved into set1/", sorted(os.listdir(os.path.join(_d, "set1"))),
   [f"p{i}.png" for i in range(1, 6)])
eq("  history/ is gone", os.path.exists(os.path.join(_d, "history")), False)
eq("set 2 does not exist until built", _pl.get_set("retro", 2), None)
eq("after the last set the poll stops (general images)",
   _pl.next_set("retro", _pl.MAX_SETS), None)
eq("a reading id depends on the set, so set 1's old readings stay valid",
   _pl.reading_id("retro", 1, ["p2", "p4"]) != _pl.reading_id("retro", 2, ["p2", "p4"]), True)
KP.POLL = _oldpoll
_sh.rmtree(_tmp, ignore_errors=True)

print("\n--- fit: US men's 7-15 in half sizes, no width ---")
import resolve_size as _rs
eq("17 sizes from US M 7 to 15", (len(_rs.US_SIZES), _rs.US_SIZES[0], _rs.US_SIZES[-1]),
   (17, 7.0, 15.0))
eq("size -> foot length follows the grading table",
   [_rs.foot_for_size(s) for s in (7, 9, 9.5, 14, 15)], [250.0, 270.0, 275.0, 320.0, 330.0])
eq("width is the medium width until the last set", _rs.medium_width(270), 99.9)
eq("the page labels carry US W, EU and foot length",
   _rs.size_label(9), "US M 9  ·  US W 10.5  ·  EU 43  ·  foot 270 mm")
sys.path.insert(0, KP.UI)
import server as _sv
eq("the server reads a size, refuses anything else",
   [_sv._foot_from_size({"us_size": 9})[:2], bool(_sv._foot_from_size({"us_size": 6.5})[2]),
    bool(_sv._foot_from_size({"foot_length_mm": 270})[2])], [(270.0, 99.9), True, True])

print("\n--- three-quarter views first (exemplars and extraction) ---")
import extract_2d as _ex
_p = _ex.LANDMARK_PROMPT.format(view_line=_ex.VIEW_LINES["near"],
                                view_rule=_ex.THREE_QUARTER_RULE, facing="left",
                                toe_x=0.0, heel_x=1.0)
eq("a 3/4 view is named and heights are read on the near-side profile",
   ("three-quarter" in _p.splitlines()[0], "NEAR-SIDE PROFILE" in _p), (True, True))
eq("vetting ranks 3/4 views first", sorted(T.VIEW_RANK, key=T.VIEW_RANK.get)[:3],
   ["full", "near", "lateral"])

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
eq("ten skills across five agents", (_n, len(_sk.all_agents())), (10, 5))
# the numbers the skills state are the numbers the code uses
import aggregate as _ag_m, diversity as _dv_m, review as _rv_m, poll as _pl_m
eq("skill numbers match code",
   (_ag_m.CONTRAST, _dv_m.MIN_DISTANCE, _rv_m.CUT_ASPECT, _rv_m.PANEL_FILL,
    _rv_m.MAX_REPAIR_ROUNDS, _pl_m.POLL_SIZE, _pl_m.POOL_TARGET, _pl_m.MAX_SETS,
    T.CLOSENESS_MIN, T.MAX_ATTACH_ROUNDS, T.VET_WORKERS, O.R8_MIN, O.R9_OK,
    _aq.RELEASE_WORDS, _ex.EXTRACT_VERSION),
   (0.6, 0.08, 1.8, 0.88, 3, 5, 20, 5, 4, 3, 4, 4, 4,
    ("retro", "classic", "og", "original", "vintage"), 6))

print("\n--- Your take reference set (reference_set.py; plan 2026-12-17) ---")
import tempfile as _tf, numpy as _np
from PIL import Image as _Im
import reference_set as RS
import selfcheck
import llm as _llm0
eq("usage limit: epoch reset read", _llm0.usage_limit("Claude AI usage limit reached|1734567890"),
   (True, 1734567890))
eq("usage limit: a clock time is the next such time",
   _llm0.usage_limit("5-hour limit reached - resets 3pm", now=1765951200.0)[0], True)
eq("the CLI's 'hit your 5-hour limit' text is a usage limit (job died on it 2026-12-18)",
   _llm0.usage_limit("You've hit your 5-hour limit \u00b7 resets 4:40am (Asia/Taipei)")[0], True)
eq("an ordinary failure is not a usage limit", _llm0.usage_limit("exited 1: connection reset"),
   (False, None))
# the general self-iteration rules (runtime/selfcheck.py), on a toy task
_toy = {"v": 0, "w": 0}
_tt0 = selfcheck.Task("toy", [
    selfcheck.Check("hard1", "v >= 1", "", [("as planned", {}, "")], hard=True),
    selfcheck.Check("soft1", "w >= 5", "", [("w >= 5", {"min": 5}, ""), ("w >= 3", {"min": 3}, "lower")])],
    load=lambda t: _toy, save=lambda st: None,
    run=lambda st, c, prm: ({"ok": st["v"] >= 1, "score": st["v"]} if c.id == "hard1"
                            else {"ok": st["w"] >= prm["min"], "score": 0}),
    signature=lambda st: f"{st['v']}-{st['w']}-{selfcheck.record(st)['levels']}")
_toy["v"] = 1
selfcheck.review(_tt0, _toy)
try:
    selfcheck.relax(_tt0, _toy, "soft1", "x"); eq("no relaxing before it is stuck", "relaxed", "refused")
except PermissionError:
    eq("no relaxing before it is stuck", "refused", "refused")
for _w in (1, 2, 3):          # three changed fixes, no progress in its score
    _toy["w"] = _w; selfcheck.review(_tt0, _toy)
_toy["w"] = 3
eq("stuck after three fruitless fixes: may relax", selfcheck.may_relax(_tt0, _toy, "soft1")[0], True)
eq("relaxing steps down one level", selfcheck.relax(_tt0, _toy, "soft1", "x")["to"], "w >= 3")
eq("the hard check never relaxes", selfcheck.may_relax(_tt0, _toy, "hard1")[0], False)
eq("the relaxed level passes", selfcheck.review(_tt0, _toy)["passed"], True)
selfcheck.gate(_tt0, _toy)
_toy["v"] = 2
try:
    selfcheck.gate(_tt0, _toy); eq("a change after the pass needs a new review", "allowed", "refused")
except PermissionError:
    eq("a change after the pass needs a new review", "refused", "refused")
eq("both orders agree on the candidate -> cand", RS.pair_outcome(2, 1), "cand")
eq("both orders agree on the anchor -> anchor", RS.pair_outcome(1, 2), "anchor")
eq("same position twice -> unstable", (RS.pair_outcome(2, 2), RS.pair_outcome(1, 1)),
   ("unstable", "unstable"))
eq("verdicts", [RS.typicality_verdict(*x) for x in (("cand", "cand"), ("anchor", "anchor"),
   ("cand", "anchor"), ("unstable", "cand"))], ["pass", "fail", "split", "unstable"])
eq("a flip naming a visible feature counts",
   RS.debate_step(1, {"answer": 2, "feature": "gum sole"})[0], 2)
eq("a flip with no feature does not count",
   RS.debate_step(1, {"answer": 2, "feature": " "})[0], 1)
_tax = {"shape": dict(RS.SHAPES), "material": dict(RS.MATERIALS)}
_ok = [RS.parse_label(x) for x in ("white|low|court|smooth leather", "black|high|basketball|smooth leather",
       "brown|low|runner|suede", "green|low|plimsoll|canvas", "grey|low|chunky|mesh")]
eq("five combos differing in >= 2 pass", RS.check_combos(_ok, _tax), [])
_bad = _ok[:4] + [RS.parse_label("white|low|court|suede")]
eq("two combos differing in 1 are refused", len(RS.check_combos(_bad, _tax)) > 0, True)
eq("a different cut is a different shape",
   RS.differences(RS.parse_label("white|low|court|suede"), RS.parse_label("white|mid|court|canvas")), 2)
eq("'other' shape never forms a group",
   len(RS.check_combos(_ok[:4] + [RS.parse_label("red|low|other|canvas")], _tax)) > 0, True)
eq("four groups are refused", len(RS.check_combos(_ok[:4], _tax)) > 0, True)
eq("relaxed: one pair may differ in a single attribute", RS.check_combos(_bad, _tax, 1), [])
eq("relaxed or not, never the same combo twice",
   len(RS.check_combos(_ok[:4] + [_ok[0]], _tax, 25)) > 0, True)
_ix, _ = RS.best_subset(list(_np.eye(7)), [""] * 7, sites=list("aaaabcd"), site_cap=2)
eq("the five keep the per-site cap", sum(1 for i in _ix if "aaaabcd"[i] == "a") <= 2, True)
eq("vendi: five identical = 1, five orthogonal = 5",
   (round(RS.vendi(_np.ones((5, 4))), 3), round(RS.vendi(_np.eye(5)), 3)), (1.0, 5.0))
_e = _np.vstack([_np.eye(6), _np.eye(6)[:1] * 0.99 + 0.01])
_idx, _ = RS.best_subset(list(_e), ["a", "a", "", "", "", "", ""])
eq("best five never repeat a model line", sum(1 for i in _idx if i in (0, 1)) <= 1, True)
eq("cut classes", [RS.cut_class(x) for x in (0.3, 0.42, 0.6, None)], ["low", "mid", "high", None])
_a = _np.full((200, 300, 3), 255, _np.uint8); _a[60:160, 40:260] = (200, 30, 30); _a[140:160, 40:260] = (240, 240, 240)
_m = _np.zeros((200, 300), bool); _m[60:160, 40:260] = True
eq("colour is measured on the upper, sole band left out",
   RS.colour_names(_a, RS.upper_mask(_m))[0][0], "red")
eq("a sole-coloured band would otherwise count", RS.colour_names(_a, _m)[1][0], "white")

# a NEW ROOT (plan §4.4): locked, built in the background, live only when complete
_old = (KP.POLL, KP.ASSETS, RS.V2)
_tmp = _tf.mkdtemp(prefix="refset_selftest_")
try:
    KP.POLL, KP.ASSETS, RS.V2 = (os.path.join(_tmp, d) for d in ("poll", "assets", "poll_v2"))
    for d in (KP.POLL, KP.ASSETS):
        os.makedirs(d)
    eq("a root with no poll is not ready", RS.state_brief("newroot")["ready"], False)
    _sv.app.testing = True
    eq("the UI is told the root is locked",
       _sv.app.test_client().get("/api/roots").get_json()["retro"]["ready"], False)
    st = RS.new_state("newroot")
    try:
        RS.check_budget(dict(st, spent={"openai": 10.0, "vetting": 0, "claude_calls": 0}))
        eq("the budget stops a paid call", "no stop", "stop")
    except RS.BudgetReached:
        eq("the budget stops a paid call", "stop", "stop")
    cols = {"white": (250, 250, 250), "black": (15, 15, 15), "brown": (110, 60, 20),
            "green": (40, 140, 60), "grey": (128, 128, 128)}
    st["anchors"] = {"strong": "x.png", "borderline": "x.png", "not": "x.png"}
    for gi, combo in enumerate(_ok):
        for j in range(6):
            k = f"g{gi}c{j}"
            _im = _np.full((64, 64, 3), 255, _np.uint8); _im[10:50, 5 + j:60] = cols[combo["colour"]]
            _Im.fromarray(_im).save(os.path.join(KP.ASSETS, k + ".png"))
            st["cands"][k] = {"url": f"http://shop{gi}{j}.example/{k}", "title": k, "asset": k + ".png",
                              "measure": {"colour": combo["colour"], "colours": [[combo["colour"], 1.0]]},
                              "typ": {"verdict": "pass", "outcome": {"gpt": "cand", "claude": "cand"},
                                      "method": RS.TYP_METHOD, "anchor": "x.png"},
                              "attr": {"cut": combo["cut"], "shape": combo["shape"],
                                       "material": combo["material"], "answers": {}},
                              "view": {"verdict": "pass"}, "judged": True}
    st["cands"]["g0c5"]["typ"]["verdict"] = "unstable"
    st["groups"] = [dict(c) for c in _ok]
    eq("an unstable photo is not a member", len(RS.members(st, _ok[0])), 5)
    # side view (admin 2026-12-18): a whole shoe, side of the upper clearly visible
    eq("side view: a whole side or three-quarter view passes",
       [RS.view_ok({"view": "side", "whole": True, "side_visible": True}),
        RS.view_ok({"view": "three_quarter", "whole": True, "side_visible": True})], [True, True])
    eq("side view: heel-on, cropped, side hidden, or no answer do not",
       [RS.view_ok({"view": "back", "whole": True, "side_visible": False}),
        RS.view_ok({"view": "three_quarter", "whole": False, "side_visible": True}),
        RS.view_ok({"view": "side", "whole": True, "side_visible": False}),
        RS.view_ok({"error": "x"})], [False, False, False, None])
    st["cands"]["g0c4"]["view"] = {"verdict": "fail"}
    eq("a photo without a whole side view is not a member", len(RS.members(st, _ok[0])), 4)
    st["cands"]["g0c4"]["view"] = {"verdict": "pass"}
    _vk = "g1c5"
    _sv = dict(st["cands"][_vk])
    def _no_call(*a, **k):
        raise AssertionError("a judge was asked")
    _rb = RS.both
    RS.both = _no_call
    try:
        st["cands"][_vk]["measure"] = dict(_sv["measure"], aspect=0.4)
        eq("a top-down outline fails on the measure, no judge asked", RS.judge_view(st, _vk), "fail")
        st["cands"][_vk].pop("judged"); st["cands"][_vk]["typ"] = {}
        RS.judge_one(st, _vk)
        eq("a failed view is judged no further", (st["cands"][_vk]["typ"]["verdict"],
           st["cands"][_vk]["judged"], RS.groupable(st["cands"][_vk], st["taxonomy"])),
           ("view_fail", True, False))
        st["cands"][_vk]["measure"]["aspect"] = 2.4
        _yes = {"view": "side", "whole": True, "side_visible": True, "reason": "r"}
        _no = {"view": "back", "whole": True, "side_visible": False, "reason": "r"}
        for _ans, _want in (({"gpt": _yes, "claude": _yes}, "pass"), ({"gpt": _no, "claude": _no}, "fail"),
                            ({"gpt": _yes, "claude": _no}, "split"), ({"gpt": _yes, "claude": {"error": "x"}}, "error")):
            RS.both = lambda *a, _r=_ans, **k: _r
            eq(f"both judges -> {_want}", RS.judge_view(st, _vk), _want)
        RS.both = lambda *a, **k: {"gpt": _yes, "claude": _no}
        RS.judge_view(st, _vk)
        st["cands"][_vk].update(typ={"verdict": "pass", "outcome": {}}, judged=True, debates={})
        eq("a side-view split is debated", (_vk, "view") in RS.pending_debates(st), True)
        RS.settle(st, _vk, "view", None)
        eq("still split after the debate: out", st["cands"][_vk]["view"]["verdict"], "fail")
        RS.settle(st, _vk, "view", "yes")
        eq("agreed yes: in", st["cands"][_vk]["view"]["verdict"], "pass")
        st["cands"][_vk].pop("view")
        eq("a photo judged before the check is checked", _vk in RS.views_pending(st), True)
    finally:
        RS.both = _rb
        st["cands"][_vk] = _sv
    st["groups"][0]["picked"] = ["g0c0", "g0c1", "g0c2", "g0c3", "g0c4"]
    st["cands"]["g0c2"]["view"] = {"verdict": "fail"}
    _r = RS.review_side_view(st, {})
    eq("self-review: a picked photo without a side view fails (hard)", (_r["ok"], len(_r["detail"])), (False, 1))
    st["cands"]["g0c2"]["view"] = {"verdict": "pass"}
    eq("self-review: all side views pass", RS.review_side_view(st, {})["ok"], True)
    st["groups"][0].pop("picked")
    eq("side_view is a hard check", [c.hard for c in RS.CHECKS if c.id == "side_view"], [True])
    # one model twice (admin 2026-12-21): both judges, a split is argued, still split = the same
    _sm = RS.new_state("sameroot")
    for _k in "abcdefg":
        _Im.new("RGB", (8, 8)).save(os.path.join(KP.ASSETS, f"sm{_k}.png"))
        _sm["cands"][_k] = {"asset": f"sm{_k}.png", "title": _k, "url": f"http://{_k}.example/"}
    _said, _nask = {}, []
    def _both_same(st_, p1, p2, imgs, detail="low"):
        ks = "".join(os.path.basename(x)[2] for x in imgs); _nask.append(ks)
        g_, c_ = _said.get(ks, (False, False))
        if "Earlier you answered" not in p1:
            return {"gpt": {"same": g_}, "claude": {"same": c_}}
        flip = ks == "ac"           # gpt names a feature and gives way on this pair only
        return {"gpt": {"answer": "no" if flip else "yes" if g_ else "no", "feature": "thicker sole"},
                "claude": {"answer": "yes" if c_ else "no", "feature": ""}}
    _rb_s, RS.both = RS.both, _both_same
    try:
        _said.update({"ab": (True, True), "ac": (True, False), "de": (False, True)})
        eq("both say one model -> same; a split settled by a feature -> not; still split -> same",
           [RS.same_model(_sm, *p) for p in ("ab", "ca", "de", "fg")], [True, False, True, False])
        _n0 = len(_nask); RS.same_model(_sm, "b", "a")
        eq("a pair is asked once", len(_nask), _n0)
        _emb_s = [_np.eye(7)[i] for i in range(7)]
        _five, _ = RS.pick_five(_sm, list("abcdefg"), _emb_s, None)
        eq("the five never hold two of one model", (len(_five), {"a", "b"} <= set(_five), {"d", "e"} <= set(_five)),
           (5, False, False))
        eq("no five left without a repeat", RS.pick_five(_sm, list("abcde"), _emb_s[:5], None)[0], None)
    finally:
        RS.both = _rb_s
    # fit to show (admin 2026-12-22): rules first, then both judges; a split stays only if argued out
    eq("stock sites, stock titles and second-hand marketplaces are refused without a call",
       [bool(RS.stock_reason(c_)) for c_ in ({"url": "https://thumbs.dreamstime.com/b/x.jpg"},
        {"url": "https://img.magnific.com/x.jpg"}, {"url": "https://i.ebayimg.com/x.jpg"},
        {"url": "https://shop.example/x", "title": "Side view of sport shoes isolated on white background"},
        {"url": "https://www.nike.com/x", "title": "Nike Air Max 90"})], [True, True, True, True, False])
    _sf = RS.new_state("fitroot")
    for _k in "pqrs":
        _Im.new("RGB", (8, 8)).save(os.path.join(KP.ASSETS, f"ft{_k}.png"))
        _sf["cands"][_k] = {"asset": f"ft{_k}.png", "url": f"http://{_k}.example/", "title": _k}
    _fa = {"p": ({"real": True, "product": True, "cutout": True, "colour": "black"},) * 2,
           "q": ({"real": True, "product": True, "cutout": True, "colour": "blue"},) * 2,
           "r": ({"real": True, "product": True, "cutout": True, "colour": "black"},
                 {"real": True, "product": True, "cutout": False, "colour": "black"}),
           "s": ({"real": True, "product": True, "cutout": True, "colour": "black"},
                 {"real": True, "product": True, "cutout": False, "colour": "black"})}
    def _both_fit(st_, p1, p2, imgs, detail="low"):
        k_ = os.path.basename(imgs[0])[2]
        if "Earlier you answered" in p1:
            gives = k_ == "r"           # the judge that said yes names a fault and gives way on r only
            return {"gpt": {"answer": "no" if gives else "yes", "feature": "torn heel edge"},
                    "claude": {"answer": "no", "feature": ""}}
        g_, c_ = _fa[k_]
        return {"gpt": g_, "claude": c_}
    _rb_f, RS.both = RS.both, _both_fit
    try:
        eq("fit: both yes -> shown; a wrong colour -> not; split argued to no -> not; split still open -> shown",
           [RS.fit_to_show(_sf, k_, "black") for k_ in "pqrs"], [True, False, False, True])
    finally:
        RS.both = _rb_f
    _real_same, RS.same_model = RS.same_model, lambda st_, a, b: False
    _real_fit, RS.fit_to_show = RS.fit_to_show, lambda st_, k, col: True
    # reference photos (admin 2026-12-18): target 10, the group rules
    _gr = {"colour": "white", "cut": "low", "shape": "court", "material": "smooth leather", "picked": []}
    _rk = []
    for _i in range(16):
        _k = f"ref{_i:02d}"
        _im = _np.full((64, 64, 3), 255, _np.uint8); _im[10:50, 5:60] = 250
        _Im.fromarray(_im).save(os.path.join(KP.ASSETS, _k + ".png"))
        st["cands"][_k] = {"url": f"http://site{_i % 5 if _i < 10 else 0}.example/{_k}", "title": _k,
                           "asset": _k + ".png", "line": "same line" if _i in (11, 12) else "",
                           "measure": {"colour": "white"}, "view": {"verdict": "pass"},
                           "typ": {"verdict": "pass"}, "judged": True,
                           "attr": {"cut": "low", "shape": "court", "material": "smooth leather"}}
        _rk.append(_k)
    _gr["picked"] = _rk[:5]
    _vec = {k: _np.eye(32)[i] for i, k in enumerate(_rk)}
    _vec["ref09"] = _vec["ref08"] * 0.99 + _vec["ref07"] * 0.01      # a near duplicate of ref08
    _re, _ru = RS.embeddings, RS.usable
    RS.embeddings = lambda paths, colour=False: [_vec[os.path.basename(p_)[:-4]] for p_ in paths]
    RS.usable = lambda st_, g_: list(_rk)
    try:
        _sel = RS.reference_photos(st, _gr)
        _ln = [st["cands"][k]["line"] for k in _sel if st["cands"][k]["line"]]
        for _k in _rk[5:]:
            st["cands"][_k]["line"] = "one model"
        _few = RS.reference_photos(st, _gr)
    finally:
        RS.embeddings, RS.usable = _re, _ru
    from collections import Counter as _Ct
    _hosts = _Ct(RS.host(st["cands"][k]) for k in _sel)
    eq("reference: the five shown come first", _sel[:5], _rk[:5])
    eq("reference: at most the target", len(_sel) <= RS.REF_TARGET, True)
    eq("reference: never two of one model line", len(_ln), len(set(_ln)))
    eq("reference: no near duplicates", {"ref08", "ref09"} <= set(_sel), False)
    eq("reference: at most 4 from one site", max(_hosts.values()) <= RS.REF_SITE_CAP, True)
    eq("reference: the target reached when the members allow", len(_sel), RS.REF_TARGET)
    eq("reference: fewer when the rules allow no more (target, not required)", len(_few), 6)
    for _k in _rk:
        st["cands"].pop(_k)
    # repeated models: checked again in the self-review, the list grows (2026-12-18)
    import acquire as _acq
    eq("model lines: the models found flooding retro are known",
       [_acq.model_line(t) for t in ("Nike Terminator High Gray", "Diadora B.ELITE DOMINIO",
                                     "574 Junior suede sneakers", "ADIDAS TOP TEN RB HI",
                                     "rag & bone Retro Runner in Chocolate")],
       ["terminator", "b.elite", "new balance", "top ten", "rag & bone retro runner"])
    st["groups"][0]["picked"] = ["g0c0", "g0c1", "g0c2", "g0c3", "g0c4"]
    _t0 = st["cands"]["g0c0"]["title"], st["cands"]["g0c1"]["title"]
    st["cands"]["g0c0"]["title"] = "Nike Terminator High Gray"
    st["cands"]["g0c1"]["title"] = "Size 12 - Nike Terminator High"
    eq("relabel: titles read again", RS.relabel_lines(st), 2)
    eq("self-review: two of one model among the five fails",
       any("more than one terminator" in p_ for p_ in RS.review_complete(st, {})["detail"]), True)
    st["cands"]["g0c0"]["title"], st["cands"]["g0c1"]["title"] = _t0
    RS.relabel_lines(st)
    eq("self-review: no repeated model", any("more than one" in p_ for p_ in RS.review_complete(st, {})["detail"]), False)
    RS.same_model = lambda st_, a, b: {a, b} == {"g0c1", "g0c2"}
    eq("self-review: two photos of one model with unlike titles fail",
       any("g0c1 and g0c2 are one model" in p_ for p_ in RS.review_complete(st, {})["detail"]), True)
    RS.same_model = lambda st_, a, b: False
    st["groups"][0].pop("picked")
    # self-iteration (admin 2026-12-17): fake judges and embeddings, no calls
    _rng = _np.random.default_rng(3)
    _base = {f"g{i}": _rng.normal(size=32) for i in range(5)}
    def _fake_emb(paths, colour=False):
        out_ = []
        for p_ in paths:
            n_ = os.path.basename(p_)[:-4]
            v_ = _np.random.default_rng(abs(hash(n_)) % 2**32).normal(size=32)
            out_.append(_base[n_[:2]] * 3 + v_ if colour else v_)
        return out_
    def _fake_both(st_, p1, p2, imgs, detail="low"):
        if p1 == RS.INTRUDER_PROMPT:
            gs = [os.path.basename(x)[:2] for x in imgs]
            odd = next(i for i, g_ in enumerate(gs, 1) if gs.count(g_) == 1)
            return {"gpt": {"odd": odd}, "claude": {"odd": odd}}
        return {"gpt": {"issues": []}, "claude": {"issues": []}}
    _real = (RS.embeddings, RS.both)
    RS.embeddings, RS.both = _fake_emb, _fake_both
    try:
        RS.commit(st); eq("commit before any self_review is refused", "committed", "refused")
    except PermissionError:
        eq("commit before any self_review is refused", "refused", "refused")
    r_ = selfcheck.review(RS.SELFCHECK, st)
    eq("no picks: the hard check fails and the paid ones wait",
       (r_["passed"], r_["results"]["complete"]["ok"], r_["results"]["intruder"].get("skipped") is not None),
       (False, False, True))
    for g in st["groups"]:
        g["picked"] = RS.members(st, g)[:5]
    st["groups"][1]["picked"][0] = "g0c0"
    eq("an impure group fails the self-review",
       selfcheck.review(RS.SELFCHECK, st)["results"]["complete"]["ok"], False)
    st["groups"][1]["picked"] = RS.members(st, st["groups"][1])[:5]
    r_ = selfcheck.review(RS.SELFCHECK, st)
    eq("a complete, distinct set passes every check", (r_["passed"],
       [k for k, v in r_["results"].items() if not v["ok"]]), (True, []))
    _keep = list(st["groups"][0]["picked"])
    st["groups"][0]["picked"] = [_keep[1], _keep[0]] + _keep[2:]
    eq("the same picks in another order are the same set",
       RS.selfcheck_signature(st) == st["selfcheck"]["passed"], True)
    st["groups"][0]["picked"] = _keep[:4] + ["g0c4"] if _keep[4] != "g0c4" else _keep
    st["groups"][2]["picked"] = st["groups"][2]["picked"][:4] + ["g2c5"]
    try:
        RS.commit(st); eq("a set changed after the passing review is refused", "committed", "refused")
    except PermissionError:
        eq("a set changed after the passing review is refused", "refused", "refused")
    selfcheck.review(RS.SELFCHECK, st)
    # a group whose photos sit in another group's look fails separation
    _sv_base = dict(_base)
    _base["g3"] = _base["g4"]
    st["groups"][3]["picked"] = RS.members(st, st["groups"][3])[1:6]
    r_ = selfcheck.review(RS.SELFCHECK, st)
    eq("two groups with one look fail the separation check", r_["results"]["separation"]["ok"], False)
    _base.update(_sv_base)
    eq("a site supplying 3 of a group fails the planned source cap",
       RS.review_sources(dict(st, cands={**st["cands"], **{k: dict(st["cands"][k], url="http://one.example/x")
                                                           for k in st["groups"][0]["picked"][:3]}}),
                         {"max_per_site": 2})["ok"], False)
    out = selfcheck.review(RS.SELFCHECK, st)
    eq("reviewed again after the fix: passes", out["passed"], True)
    out = RS.commit(st)
    RS.embeddings, RS.both = _real
    RS.same_model, RS.fit_to_show = _real_same, _real_fit
    eq("a root with no poll goes live at once", out["status"], "live")
    eq("it is ready now", RS.state_brief("newroot")["ready"], True)
    eq("its five groups are the poll's five sets of five",
       [len(_pl_m.get_set("newroot", n)["images"]) for n in range(1, 6)], [5] * 5)
    eq("the result page and annotation sheets exist",
       [os.path.exists(os.path.join(RS.root_dir("newroot"), f)) for f in
        ("result.html", "annotation/items_template.csv", "annotation/agreement.py")], [True] * 3)
    eq("a new generation gives new reading ids",
       _pl_m.reading_id("newroot", "x" + _pl_m.load_manifest("newroot")["generation"], ["1:p1"])
       != _pl_m.reading_id("newroot", "x", ["1:p1"]), True)
    # anchors: each kind is fixed as soon as both judges agree on it, and
    # earlier agreements (the old all-or-nothing rule threw them away) are kept
    _sa = RS.new_state("anchroot")
    for _i in range(12):
        _k = f"a{_i:02d}"
        _Im.fromarray(_np.full((32, 32, 3), 20 * _i, _np.uint8)).save(os.path.join(KP.ASSETS, _k + ".png"))
        _sa["cands"][_k] = {"asset": _k + ".png", "url": f"http://x{_i}.example/"}
    _sa["anchor_talk"] = [
        {"attempt": 0, "items": [("cand", "a00"), ("cand", "a01")],
         "talk": [{"round": 1, "picks": {"gpt": {"borderline": 1, "strong": 2},
                                         "claude": {"borderline": 1, "strong": 1}}}]},
        {"attempt": 1, "items": [("cand", "a00"), ("cand", "a02")],
         "talk": [{"round": 1, "picks": {"gpt": {"strong": 1, "not": 2}, "claude": {"strong": 1, "not": 2}}}]}]
    _part = RS._anchor_record(_sa)
    eq("earlier agreements kept, one photo never anchors two kinds",
       {k: v["ref"] for k, v in _part.items()}, {"borderline": "a00", "not": "a02"})
    _sa["anchor_attempts"] = 2
    _asked = []
    def _fake_both_a(st_, p1, p2, imgs, detail="low"):
        return {"gpt": {"strong": [3, 4]}, "claude": {"strong": [3, 5]}}
    def _fake_one(st_, p, imgs, *a):
        _asked.append(p)
        return {"strong": 3}
    _real_a = (RS.both, RS.ask_gpt, RS.ask_claude, RS.other_root_images)
    _real_cmp = RS.compare
    _lum = lambda p: _np.asarray(_Im.open(p).convert("L")).mean()     # brighter = more <root>
    def _cmp(st_, x, y):
        o = "cand" if _lum(y) > _lum(x) else "anchor"
        return {"answers": {}, "outcome": {"gpt": o, "claude": o}, "gpt_score": 0}
    RS.compare = lambda st_, x, y: {"answers": {}, "outcome": {"gpt": "cand", "claude": "cand"}, "gpt_score": 0}
    RS.both, RS.ask_gpt, RS.ask_claude = _fake_both_a, _fake_one, _fake_one
    RS.other_root_images = lambda root, n=4, seed=0: []
    try:
        _out = RS.choose_anchors(_sa)
    finally:
        RS.both, RS.ask_gpt, RS.ask_claude, RS.other_root_images = _real_a
        RS.compare = _real_cmp
    eq("a new sheet asks only the open kind", all('"strong": n' in p_ and "borderline" not in p_.split("you:")[1]
                                                  for p_ in _asked), True)
    eq("all three fixed: the anchors are set", (sorted(k for k in _out["agreed"] if k in RS.ANCHOR_KINDS),
       _sa["cands"]["a00"].get("anchor")), (["borderline", "not", "strong"], "borderline"))
    eq("the three anchors are three photos", len({_sa["anchors"][k] for k in RS.ANCHOR_KINDS}), 3)

    # anchors checked and chosen again (admin 2026-12-21)
    _own = lambda k: {"type": "cand", "ref": k, "path": os.path.join(KP.ASSETS, k + ".png")}
    RS.compare = _cmp
    try:
        eq("anchors in order: no fault", RS.anchor_faults(_sa, {"strong": _own("a09"),
           "borderline": _own("a05"), "not": _own("a01")}), [])
        _f = RS.anchor_faults(_sa, {"strong": _own("a05"), "borderline": _own("a09"), "not": _own("a01")})
        eq("a borderline stronger than strong is refused", [(f["drop"], f["ban"]) for f in _f],
           [(["strong", "borderline"], "a09")])
        _f = RS.anchor_faults(_sa, {"strong": _own("a09"), "borderline": _own("a02"), "not": _own("a06")})
        eq("a not above borderline is refused", [(f["drop"], f["ban"]) for f in _f], [(["not"], "a06")])
        # a too strict borderline: nearly nothing passes
        _sr = RS.new_state("resetroot")
        for _i in range(12):
            _sr["cands"][f"a{_i:02d}"] = {"asset": f"a{_i:02d}.png"}
        _sr["anchors"] = {"strong": "a11", "borderline": "a10", "not": "a00"}
        _bad = __import__("copy").deepcopy(dict(_sr, anchors={"strong": "a05", "borderline": "a10", "not": "a00"}))
        eq("anchors never checked: the next step checks them",
           RS.next_step(RS.summary(_bad)).startswith("reset_anchors: these anchors were chosen before"), True)
        _o = RS.reset_anchors(_bad, "nothing passes")
        eq("anchors out of order are reset with no photo judged: strong and borderline open, not kept",
           (_o["kept"], _bad["anchor_banned"], _bad["anchors"]), (["not"], ["a10"], None))
        _far = __import__("copy").deepcopy(_sr)
        _far["cands"].pop("a10")
        _keep_ap, RS.anchor_paths = RS.anchor_paths, lambda st_: {k: os.path.join(KP.ASSETS, v + ".png")
            for k, v in _far["anchors"].items() if k in RS.ANCHOR_KINDS}
        try:
            _o = RS.reset_anchors(_far, "borderline from another root")
        finally:
            RS.anchor_paths = _keep_ap
        eq("anchors in order, but the borderline is another root's photo: chosen again",
           (_o["direction"], _o["kept"], _far["anchor_banned"]), ("another root's photo", ["not", "strong"], ["a10"]))
        for _k, _n in (("a11", "strong"), ("a10", "borderline"), ("a00", "not")):
            _sr["cands"][_k]["anchor"] = _n
        def _fill(n_pass, n):
            for _i in range(n):
                _sr["cands"][f"z{_i:02d}"] = {"asset": "a03.png", "judged": True, "attr": {},
                    "view": {"verdict": "pass"}, "typ": {"verdict": "pass" if _i < n_pass else "fail", "method": RS.TYP_METHOD,
                            "anchor": "a10", "outcome": {"gpt": "cand", "claude": "cand"}}}
        def _try():
            try:
                return RS.reset_anchors(_sr, "the borderline is itself strongly the root")["direction"]
            except PermissionError:
                return "refused"
        _fill(1, 20); eq("reset refused on too few photos", _try(), "refused")
        _fill(15, 40); eq("reset refused when the anchors separate the photos", _try(), "refused")
        _fill(1, 40)
        eq("next step says to reset", RS.next_step(dict(RS.summary(_sr), not_judged=0)).startswith("reset_anchors"), True)
        eq("reset allowed when nearly nothing passes", _try(), "too strict")
        eq("reset: strong and not kept, borderline open and an ordinary photo again",
           (sorted(_sr["anchor_partial"]), _sr["anchors"], _sr["cands"]["a10"].get("anchor")),
           (["not", "strong"], None, None))
        _pt = dict(_sr["anchor_partial"], borderline=_own("a05"))
        eq("a weaker new borderline is accepted", RS.anchor_faults(_sr, _pt), [])
        _pt["strong"] = {"type": "x", "ref": "w", "path": os.path.join(KP.ASSETS, "a11.png")}
        _sr["anchor_resets"][-1]["direction"] = "too lenient"
        eq("after too lenient, a weaker one is refused", [f["drop"] for f in RS.anchor_faults(_sr, _pt)],
           [["borderline"]])
        _sr["anchors"] = {"strong": "a11", "borderline": "a05", "not": "a00"}
        eq("photos judged against the old anchor are judged again", len(RS.typ_pending(_sr)), 40)
        eq("groups cannot pass the review before that", any("old anchor" in p_ for p_ in
           RS.review_complete(_sr, {})["detail"]), True)
        _sr["cands"]["z00"]["debates"] = {"typicality": {"agreed": 2}, "shape": {"agreed": "court"}}
        _v = RS.rejudge_typicality(_sr, "z00")          # a03 is darker than a05
        eq("judged again: new verdict, old one and its debate kept, attributes untouched",
           (_v, _sr["cands"]["z00"]["typ_history"][0]["verdict"], _sr["cands"]["z00"]["debates"],
            len(RS.typ_pending(_sr))), ("fail", "pass", {"shape": {"agreed": "court"}}, 39))
        _sr["anchor_resets"] = [{}] * RS.MAX_ANCHOR_RESETS
        for _c in _sr["cands"].values():
            if _c.get("typ"):
                _c["typ"].update(verdict="fail", anchor="a05", method=RS.TYP_METHOD)
        eq("resets are bounded", _try(), "refused")
    finally:
        RS.compare = _real_cmp
    # another root's photo: never strong or borderline
    _so = RS.new_state("ownroot")
    for _i in range(10):
        _so["cands"][f"a{_i:02d}"] = {"asset": f"a{_i:02d}.png"}
    os.makedirs(os.path.join(KP.POLL, "otherroot", "set1"), exist_ok=True)
    _op = os.path.join(KP.POLL, "otherroot", "set1", "p1.png")
    _Im.fromarray(_np.zeros((32, 32, 3), _np.uint8)).save(_op)
    _prs = []
    def _all_first(st_, p1, p2, imgs, detail="low"):
        _prs.append(p1); _al = {k: list(range(1, 12)) for k in RS.ANCHOR_KINDS}
        return {"gpt": _al, "claude": _al}
    _real_a = (RS.both, RS.ask_gpt, RS.ask_claude, RS.other_root_images)
    RS.both, RS.other_root_images = _all_first, lambda root, n=4, seed=0: [_op]
    RS.ask_gpt = RS.ask_claude = lambda *a: {}
    try:
        RS.choose_anchors(_so)
    finally:
        RS.both, RS.ask_gpt, RS.ask_claude, RS.other_root_images = _real_a
    _rec = _so["anchor_talk"][-1]
    _fi = [i + 1 for i, (t, _) in enumerate(_rec["items"]) if t == "other"][0]
    _pp = _rec["talk"][0]["proposals"]["gpt"]
    eq("another root's photo can only be 'not'", (_fi in _pp["strong"] + _pp["borderline"],
       f"Numbers {_fi} may only be used" in _prs[0]), (False, True))
    _sh_rm = __import__("shutil").rmtree; _sh_rm(os.path.join(KP.POLL, "otherroot"))
    # gpt's position bias (2026-12-21)
    eq("a pure preference for the second photo: no clear answer", RS.gpt_pair_outcome(0.98, 0.98)[0], "unstable")
    eq("second preferred, but more so when it is the candidate -> cand", RS.gpt_pair_outcome(0.999, 0.7)[0], "cand")
    eq("second preferred, but more so when it is the anchor -> anchor", RS.gpt_pair_outcome(0.7, 0.999)[0], "anchor")
    eq("the answer token's probability is read", round(RS._p_second([("{", []), ('"more"', []), (":", []),
       (" ", []), ("2", [("2", _np.log(0.6)), ("1", _np.log(0.2)), ("x", _np.log(0.2))])]), 3), 0.75)

    # run_job: a usage limit is waited out and not counted; a timeout continues
    import llm as _llm, agent as _A
    _calls, _waits = [], []
    def _fake_run(agent, task, sid, model=None):
        _calls.append(1)
        if len(_calls) == 1:
            raise _llm.UsageLimit("usage limit reached", None)
        if len(_calls) == 2:
            raise _A.RunTimedOut("stopped")
        s_ = RS.load("jobroot"); s_["status"] = "ready_for_switch"; RS.save(s_)
    _real_run, _real_wait = _A.run, _llm.wait_for_usage
    _A.run, _llm.wait_for_usage = _fake_run, lambda at=None, on_wait=None, **k: _waits.append(at)
    try:
        RS.save(RS.new_state("jobroot"))
        _res = RS.run_job("jobroot")
        eq("run_job: limit waited out (not counted), timeout continued, then done",
           (_res, len(_calls), len(_waits)), ({"status": "ready_for_switch", "runs": 2}, 3, 1))
        eq("the wait leaves no flag behind", RS.load("jobroot").get("usage_limit"), None)
    finally:
        _A.run, _llm.wait_for_usage = _real_run, _real_wait
    _real_run, _real_ask = _A.run, _llm.ask
    _n = []
    _A.run, _llm.ask = lambda *a, **k: _n.append(1), lambda *a, **k: "ok"
    try:
        RS.save(RS.new_state("idleroot")); RS.run_job("idleroot"); _msg = "finished"
    except RuntimeError as e:
        _msg = str(e)[:6]
    finally:
        _A.run, _llm.ask = _real_run, _real_ask
    eq("run_job: runs that change nothing stop early, not after 40", (_msg, len(_n)), ("stuck:", RS.MAX_IDLE_RUNS))
    # out of OpenAI credit: no photo is dropped, the job waits and goes on (2026-12-21)
    import pools as _pools, image_vetting as _IV
    _empty = "Error code: 429 - {'error': {'message': 'You have no credits remaining.', 'code': 'credit_balance_exhausted'}}"
    eq("an empty account is recognised, a busy server is not",
       (_llm.out_of_credit(_empty), _llm.out_of_credit("Error code: 429 - rate limit, retry in 2s")), (True, False))
    _pl_c = {"root": "creditroot", "cands": [
        {"cid": "a", "url": "http://x/a", "reachable": True}, {"cid": "b", "url": "http://x/b", "reachable": True},
        {"cid": "c", "url": "http://x/c", "reachable": True, "refset": "vlm_failed"},
        {"cid": "d", "url": "http://x/d", "reachable": True, "refset": "prune"}]}
    _keep = (_pools.load, _pools.save, _pools.cand_bytes, _IV.vet_candidate)
    _pools.load, _pools.save = lambda pid: _pl_c, lambda pid, pl: None
    _pools.cand_bytes = lambda pid, c: c
    _why = [_empty]
    _IV.vet_candidate = lambda c, *a, **k: {"url": c["url"], "reachable": True, "reason": f"vlm_failed: {_why[0]}"}
    try:
        _sc = RS.new_state("creditroot"); _sc["pools"] = ["p"]; RS.save(_sc)
        try:
            RS.vet_pool(_sc, "p"); _got = "went on"
        except RS.NoCredit:
            _got = "stopped"
        eq("vetting stops on an empty account, keeps the photos, pays nothing, saves the flag",
           (_got, "refset" in _pl_c["cands"][0], _sc["spent"]["vetting"], bool(RS.load("creditroot").get("no_credit"))),
           ("stopped", False, 0.0, True))
        _why[0] = "connection reset"
        _left = [RS.vet_pool(_sc, "p")["left_in_pool"] for _ in range(3)]
        eq("another failure is asked again, three times at most", _left, [2, 2, 0])
        eq("photos lost to failed calls are opened again, rejected ones are not",
           (RS.reopen_failed_calls(_sc)["to_vet"], _pl_c["cands"][3]["refset"]), (3, "prune"))
        _sc["cands"]["k"] = {"typ": {"verdict": "error"}, "attr": {}, "judged": True, "errors": 2,
                             "view": {"verdict": "pass"}}
        eq("a photo whose judging failed is judged again",
           (RS.reopen_failed_calls(_sc)["to_judge"], _sc["cands"]["k"]), (1, {"view": {"verdict": "pass"}}))
        _runs = []
        def _broke_run(*a, **k):
            _runs.append(1); s_ = RS.load("creditroot")
            if len(_runs) == 1:
                s_["no_credit"] = {"time": "x"}
            else:
                s_["status"] = "ready_for_switch"
            RS.save(s_)
        _real = (_A.run, RS.has_credit, RS.CREDIT_POLL_S)
        _ans = [True, False, False]
        _A.run, RS.has_credit, RS.CREDIT_POLL_S = _broke_run, lambda: _ans.pop(), 0
        try:
            _s2 = RS.new_state("creditroot"); RS.save(_s2)
            _res = RS.run_job("creditroot")
        finally:
            _A.run, RS.has_credit, RS.CREDIT_POLL_S = _real
        _end = RS.load("creditroot")
        eq("run_job waits for credit without counting the run, then goes on",
           (_res["runs"], _ans, _end.get("no_credit"), _end.get("waiting")), (1, [], None, None))
    finally:
        _pools.load, _pools.save, _pools.cand_bytes, _IV.vet_candidate = _keep

    # group_difference can be relaxed before any groups exist, on evidence (minimal, 2026-12-21)
    _ss = RS.new_state("spreadroot")
    def _full(lab, pool, n=5):
        q = RS.parse_label(lab)
        for i in range(n):
            _ss["cands"][f"{lab}{pool}{i}"] = {"pool": pool, "judged": True, "lab": q}
    for _l in ("grey|low|court|suede", "black|low|court|smooth leather", "white|low|slip-on|smooth leather",
               "black|low|slip-on|suede", "brown|low|slip-on|suede"):
        _full(_l, "p0")
    _keep = (RS.groupable, RS.final_attr, _pools.load)
    RS.groupable, RS.final_attr = lambda c, t: "lab" in c, lambda c: c["lab"]
    _pools.load = lambda pid: {"cands": [{"reachable": True, "refset": "prune"}]}
    try:
        _ss["pools"] = ["p0", "p1"]
        eq("four full combos keep the rule, five with one close pair",
           (len(RS.spread(_ss)), len(RS.spread(_ss, 1))), (4, 5))
        eq("not stuck before three pools were tried", RS.selfcheck_exhausted(_ss, "group_difference"), False)
        _ss["pools"] += ["p2", "p3"]
        eq("three pools that did not help: may relax",
           selfcheck.may_relax(RS.SELFCHECK, _ss, "group_difference")[0], True)
        _ss["cands"]["new"] = {"pool": "p3"}
        eq("not while photos wait to be judged", RS.selfcheck_exhausted(_ss, "group_difference"), False)
        del _ss["cands"]["new"]
        _full("green|low|plimsoll|canvas", "p3")
        eq("not when a pool completed the five", (len(RS.spread(_ss)), RS.selfcheck_exhausted(_ss, "group_difference")), (5, False))
    finally:
        RS.groupable, RS.final_attr, _pools.load = _keep

    # a group with too few models whose top-ups bring none: group_difference may relax (classic 2026-12-22)
    _sg = RS.new_state("modelroot")
    _sg["groups"] = [RS.parse_label("grey|low|runner|suede")]
    for _i in range(8):
        _sg["cands"][f"m{_i}"] = {"pool": "q0" if _i < 6 else "q3", "judged": True, "line": f"L{_i % 4}",
                                  "lab": _sg["groups"][0]}
    _keep = (RS.groupable, RS.final_attr, _pools.load)
    RS.groupable, RS.final_attr = lambda c, t: "lab" in c, lambda c: c["lab"]
    _pools.load = lambda pid: {"cands": [{"reachable": True, "refset": "added"}]}
    try:
        eq("eight photos of four models are four models", RS.models(_sg, RS.usable(_sg, _sg["groups"][0])), 4)
        _sg["pools"], _sg["pool_group"] = ["q0", "q1"], {"q1": "grey|low|runner|suede"}
        eq("not before three top-ups", RS.selfcheck_exhausted(_sg, "group_difference"), False)
        _sg["pools"] += ["q2", "q3", "q4"]
        _sg["pool_group"].update({p: "grey|low|runner|suede" for p in ("q2", "q3", "q4")})
        eq("three top-ups with no new model: may relax", RS.selfcheck_exhausted(_sg, "group_difference"), True)
        _sg["cands"]["m8"] = {"pool": "q4", "judged": True, "line": "L9", "lab": _sg["groups"][0]}
        eq("a top-up that brought a new model: not yet",
           RS.selfcheck_exhausted(_sg, "group_difference"), False)
    finally:
        RS.groupable, RS.final_attr, _pools.load = _keep
finally:
    KP.POLL, KP.ASSETS, RS.V2 = _old
    import shutil as _sh; _sh.rmtree(_tmp, ignore_errors=True)

import common_tools as _ct
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("translator_tools_t", os.path.join(D, "tools.py"))
_tt = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_tt)
_ct.LOADED.discard("reference-set-curation")
try:
    _tt.curation_status("retro"); eq("tools refuse before the skill is loaded", "ran", "refused")
except PermissionError:
    eq("tools refuse before the skill is loaded", "refused", "refused")
_spec = _ilu.spec_from_file_location("lead_tools_t", os.path.join(KP.LEAD, "tools.py"))
_lt = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_lt)
try:
    _lt.build_poll_set("newroot", 1); eq("the Lead no longer builds a set 1 the old way", "ran", "refused")
except PermissionError:
    eq("the Lead no longer builds a set 1 the old way", "refused", "refused")

print("\n" + ("ALL PASS" if not fails else f"{len(fails)} FAILURES: {fails}"))
sys.exit(1 if fails else 0)

