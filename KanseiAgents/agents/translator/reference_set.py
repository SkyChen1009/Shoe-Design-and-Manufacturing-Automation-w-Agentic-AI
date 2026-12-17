"""
A root's Your take reference set: 5 groups x 5 photos, each photo agreed on by
two vision judges (gpt-4o-mini and Claude), each group one attribute combo
(main colour x shape x material), groups differing in at least two attributes,
the five in a group as different in detail and proportion as the pool allows.
Plan: doc/eval/yourtake_consensus_plan.md (admin approved 2026-12-17).

    python agents/translator/reference_set.py start retro      # background build (Translator agent)
    python agents/translator/reference_set.py status retro
    python agents/translator/reference_set.py budget retro 15  # the admin raised the cap
    python agents/translator/reference_set.py switch retro     # the admin approved: go live
    python agents/translator/reference_set.py result retro     # rewrite result.html

The Translator agent drives it through its tools (tools.py, skill
`reference-set-curation`); every rule the plan fixes is enforced HERE, so a
tool refuses what breaks one instead of trusting the prompt:
  * the judges are separate calls with fixed prompts; the agent never judges;
  * typicality = a forced choice against the borderline anchor, both judges,
    both orders (position bias cancelled, self-consistency measured); a judge
    that disagrees with itself makes the photo "unstable" -> out;
  * a split goes to at most MAX_DEBATE rounds; a changed answer must name a
    visible feature or it does not count; still split -> out;
  * the 1-5 scores against the three anchors are written down, never used;
  * colour is measured (van de Weijer et al. 2009, w2c11.npy), never asked;
  * "other" shape / "uncertain" material never form a group; a new category
    needs EXPAND_MIN photos and both judges' agreement (admin 2026-12-17:
    automatic, no admin check);
  * five groups, every two differing in >= MIN_DIFF of colour / shape /
    material; a short group is topped up, never filled with a photo that
    failed; the five are chosen by Vendi on a colour-free embedding;
  * the budget (US$ BUDGET per root) stops every paid call;
  * the result is written beside the live poll (data/poll_v2/<root>/); a root
    with no poll goes live at once, one with a poll waits for the admin's
    `switch` (the old one is moved aside, never deleted).

DATA  data/poll_v2/<root>/
  state.json        progress, spending, anchors, taxonomy, every candidate's evidence
  set<k>/p1..p5.png the five of group k (poll.py's layout, so `switch` is a move)
  manifest.json     poll.py's manifest + generation, groups, anchors, evidence
  reference/g<k>/   up to REF_TARGET photos per group, for comparing 2D designs later
  result.html       the one page the admin sees
  annotation/       images and sheets for a later human check (not a gate)
"""
import base64
import csv
import hashlib
import html
import itertools
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
V2 = os.path.join(P.DATA, "poll_v2")
REPLACED = os.path.join(P.DATA, "_replaced_poll")       # old polls, moved aside by `switch`
CACHE = os.path.join(P.CACHE, "refset")
EMBED_CACHE = os.path.join(P.CACHE, "refset_embed")

# ── the plan's fixed numbers (doc/eval/yourtake_consensus_plan.md) ─────
GROUPS = 5
PER_GROUP = 5
MIN_DIFF = 2            # attributes (colour, shape, material) any two groups differ in
MAX_DEBATE = 3          # rounds before a split is dropped
EXPAND_MIN = 8          # photos a new category needs
REF_TARGET = 20         # reference photos kept per group (reported when short)
BUDGET = 10.0           # US$ per root; the only thing that pauses the build
SECOND_COLOUR_MIN = 0.10
SOLE_BAND = 0.22        # lowest share of the shoe's height left out of the colour
CUT_LOW, CUT_HIGH = 0.35, 0.50   # proposed cut-height ratio bounds, calibrated from the pilot
JUDGE_GPT = "gpt-4o-mini"
JUDGE_CLAUDE = os.environ.get("KANSEI_JUDGE_CLAUDE", "sonnet")
PROMPT_VERSION = 1      # in every judge cache key
WORKERS = 4
# gpt-4o-mini, US$ per token (input, output); Serper, US$ per search
GPT_PRICE = (0.15e-6, 0.60e-6)
SERPER_PRICE = 0.001
VET_PRICE = 0.004       # one vetting call (image_vetting.vet_candidate), estimated

COLOURS = ("black", "blue", "brown", "grey", "green", "orange", "pink", "purple",
           "red", "white", "yellow")          # w2c11.npy column order
CUTS = ("low", "mid", "high")
SHAPES = {
    "court": "court / tennis: flat thin cupsole, low profile, clean upper with few overlays, round toe",
    "runner": "runner: wedge midsole higher at the heel, streamlined toe, layered overlays (nylon, suede, mesh)",
    "basketball": "basketball: thick cupsole, padded collar, usually mid or high, maybe a strap",
    "skate": "skate: wide, puffy tongue and padded collar, flat vulcanised or cup sole, reinforced toe",
    "chunky": "chunky / dad: stacked thick midsole, many layered panels, heavy overall",
    "plimsoll": "canvas plimsoll: canvas upper, vulcanised rubber sole with foxing, often a rubber toe cap",
    "slip-on": "slip-on: no laces, elastic gores or a stretch upper",
}
MATERIALS = {
    "smooth leather": "smooth or finely grained leather, coated leather included",
    "suede": "suede / nubuck: napped leather, soft look, no shine",
    "canvas": "canvas / textile: a woven cloth whose weave can be seen",
    "mesh": "mesh / knit: open holes or a knitted structure",
    "synthetic": "synthetic / patent: glossy patent, plastic-looking synthetic, TPU overlays",
}
NO_SHAPE, NO_MATERIAL = "other", "uncertain"
ANCHOR_KINDS = ("strong", "borderline", "not")


_LOCK = threading.Lock()


class BudgetReached(PermissionError):
    pass


# ── storage ────────────────────────────────────────────────────────────
def root_dir(root):
    if not re.match(r"^[a-z][a-z-]{1,30}$", root or ""):
        raise ValueError(f"bad root {root!r}")
    return os.path.join(V2, root)


def _state_path(root):
    return os.path.join(root_dir(root), "state.json")


def new_state(root):
    return {"root": root, "status": "building", "created": time.strftime("%Y-%m-%d %H:%M"),
            "budget": BUDGET, "spent": {"openai": 0.0, "vetting": 0.0, "claude_calls": 0},
            "taxonomy": {"version": 1, "shape": dict(SHAPES), "material": dict(MATERIALS),
                         "added": []},
            "anchors": None, "anchor_attempts": 0, "pools": [], "cands": {},
            "groups": [], "log": []}


def load(root):
    p = _state_path(root)
    if not os.path.exists(p):
        return new_state(root)
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save(st):
    d = root_dir(st["root"])
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, "state.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1, ensure_ascii=False)
    os.replace(tmp, _state_path(st["root"]))


def log(st, what, **kw):
    st["log"].append(dict(kw, what=what, time=time.strftime("%Y-%m-%d %H:%M:%S")))


# ── budget ─────────────────────────────────────────────────────────────
def serper_spent(st):
    """Searches are paid per query; the pools record which were run."""
    try:
        import pools
        qs = set()
        for pid in st["pools"]:
            try:
                qs |= {c.get("query") for c in pools.load(pid)["cands"]}
            except OSError:
                pass
        return round(len(qs - {None, ""}) * SERPER_PRICE, 4)
    except Exception:
        return 0.0


def spent(st):
    return round(st["spent"]["openai"] + st["spent"]["vetting"] + serper_spent(st), 4)


def check_budget(st):
    """Every paid call goes through here first."""
    if spent(st) >= st["budget"]:
        if st["status"] == "building":
            st["status"] = "paused_budget"
            log(st, "budget reached", spent=spent(st), budget=st["budget"])
            save(st)
        raise BudgetReached(f"the budget of US${st['budget']:.2f} for {st['root']} is reached "
                            f"(spent US${spent(st):.2f}): stop and request_approval for more")


# ── measuring (no model) ───────────────────────────────────────────────
_W2C = None


def _w2c():
    global _W2C
    if _W2C is None:
        _W2C = np.load(os.path.join(HERE, "w2c11.npy")).astype(np.float32)
    return _W2C


def shoe_mask(rgb):
    """The shoe in a cut-out (white background): prune's own subject mask."""
    import prune
    return prune._subject_mask(rgb)


def colour_names(rgb, mask):
    """Share of each of the 11 colour names over the masked pixels, most first.
    Each pixel takes its most probable name (van de Weijer et al. 2009)."""
    px = rgb[mask].astype(np.int32)
    if not len(px):
        return []
    idx = px[:, 0] // 8 + 32 * (px[:, 1] // 8) + 1024 * (px[:, 2] // 8)
    names = np.argmax(_w2c()[idx], axis=1)
    n = np.bincount(names, minlength=len(COLOURS)) / len(names)
    return sorted(((COLOURS[i], round(float(n[i]), 3)) for i in range(len(COLOURS)) if n[i] > 0),
                  key=lambda x: -x[1])


def upper_mask(mask):
    """The shoe without its lowest SOLE_BAND: a gum or white sole is not the
    upper's colour."""
    rows = np.where(mask.any(axis=1))[0]
    if not len(rows):
        return mask
    top, bot = rows[0], rows[-1]
    cut = int(bot - (bot - top) * SOLE_BAND)
    m = mask.copy()
    m[cut + 1:] = False
    return m


def cut_ratio(mask):
    """A proxy for cut height: the taller end of the silhouette (the heel end
    in a side or three-quarter view) over its length. Unvalidated -- the
    judges' cut is used, this is recorded to calibrate CUT_LOW/CUT_HIGH."""
    cols = np.where(mask.any(axis=0))[0]
    if len(cols) < 10:
        return None
    left, right = cols[0], cols[-1]
    length = right - left + 1
    h = mask.sum(axis=0)
    end = max(1, int(length * 0.3))
    return round(float(max(h[left:left + end].max(), h[right - end + 1:right + 1].max()) / length), 3)


def cut_class(ratio):
    if ratio is None:
        return None
    return "low" if ratio < CUT_LOW else "mid" if ratio <= CUT_HIGH else "high"


def measure_image(path):
    rgb = np.asarray(Image.open(path).convert("RGB"))
    mask = shoe_mask(rgb)
    names = colour_names(rgb, upper_mask(mask))
    second = [n for n in names[1:] if n[1] >= SECOND_COLOUR_MIN]
    r = cut_ratio(mask)
    return {"colour": names[0][0] if names else None,
            "colour_share": names[0][1] if names else 0,
            "colour2": second[0][0] if second else None,
            "colours": names[:4], "cut_ratio": r, "cut_measured": cut_class(r)}


# ── pure rules (selftest.py checks these offline) ──────────────────────
def pair_outcome(order_a, order_b):
    """One judge's two answers on (anchor, candidate) shown in both orders.
    order_a: which image was more <root> with the anchor FIRST (1 or 2);
    order_b: the same with the candidate FIRST. -> "cand", "anchor" or
    "unstable" (the judge picked by position, not by the shoe)."""
    a_cand = order_a == 2
    b_cand = order_b == 1
    if a_cand and b_cand:
        return "cand"
    if not a_cand and not b_cand:
        return "anchor"
    return "unstable"


def typicality_verdict(gpt, claude):
    """Two judges' outcomes -> pass / fail / unstable / split."""
    if "unstable" in (gpt, claude):
        return "unstable"
    if gpt == claude:
        return "pass" if gpt == "cand" else "fail"
    return "split"


def debate_step(prev, new):
    """A judge's answer in a debate round. A changed answer counts only with
    a visible feature named; otherwise the judge keeps its answer and the
    attempt is recorded (a flip with no reason is conformity, not evidence)."""
    if new.get("answer") == prev:
        return prev, None
    if str(new.get("feature") or "").strip():
        return new.get("answer"), {"from": prev, "to": new.get("answer"),
                                   "feature": str(new["feature"])[:160]}
    return prev, {"from": prev, "to": new.get("answer"), "feature": "", "counted": False}


def shape_key(c):
    return (c.get("cut"), c.get("shape"))


def differences(a, b):
    """Of colour / shape (cut + kind) / material, how many differ."""
    return (int(a["colour"] != b["colour"]) + int(shape_key(a) != shape_key(b))
            + int(a["material"] != b["material"]))


def check_combos(combos, taxonomy):
    """Problems with five proposed group combos, [] when they are fine."""
    out = []
    if len(combos) != GROUPS:
        out.append(f"need exactly {GROUPS} groups, got {len(combos)}")
    for c in combos:
        if c.get("colour") not in COLOURS:
            out.append(f"{label(c)}: colour must be one of {COLOURS}")
        if c.get("cut") not in CUTS:
            out.append(f"{label(c)}: cut must be one of {CUTS}")
        if c.get("shape") not in taxonomy["shape"]:
            out.append(f"{label(c)}: shape must be one of {sorted(taxonomy['shape'])}")
        if c.get("material") not in taxonomy["material"]:
            out.append(f"{label(c)}: material must be one of {sorted(taxonomy['material'])}")
    for a, b in itertools.combinations(combos, 2):
        d = differences(a, b)
        if d < MIN_DIFF:
            out.append(f"{label(a)} and {label(b)} differ in {d} attribute(s); need {MIN_DIFF}")
    return out


def label(c):
    return f"{c.get('colour')}|{c.get('cut')}|{c.get('shape')}|{c.get('material')}"


def parse_label(s):
    parts = [x.strip().lower() for x in str(s).split("|")]
    if len(parts) != 4:
        raise ValueError(f"{s!r}: write a group as colour|cut|shape|material")
    return dict(zip(("colour", "cut", "shape", "material"), parts))


def vendi(emb):
    """Vendi score (Friedman & Dieng 2023) of row-normalised embeddings,
    cosine kernel: the effective number of different items."""
    x = np.asarray(emb, dtype=np.float64)
    x = x / np.linalg.norm(x, axis=1, keepdims=True)
    k = x @ x.T / len(x)
    ev = np.clip(np.linalg.eigvalsh(k), 0, None)
    ev = ev[ev > 1e-12]
    return float(np.exp(-(ev * np.log(ev)).sum()))


def best_subset(emb, lines, k=PER_GROUP, exhaustive_max=24):
    """Indices of k items with the highest Vendi score, never two of one
    model line. Exhaustive up to `exhaustive_max` items, greedy above."""
    n = len(emb)
    ok = lambda idx: len({lines[i] for i in idx if lines[i]}) == sum(1 for i in idx if lines[i])
    if n <= exhaustive_max:
        best, score = None, -1
        for idx in itertools.combinations(range(n), k):
            if ok(idx):
                s = vendi([emb[i] for i in idx])
                if s > score:
                    best, score = list(idx), s
        return best, score
    chosen = []
    while len(chosen) < k:
        cands = [(vendi([emb[j] for j in chosen + [i]]) if chosen else 0, i)
                 for i in range(n) if i not in chosen and ok(chosen + [i])]
        if not cands:
            return None, -1
        chosen.append(max(cands)[1])
    return chosen, vendi([emb[i] for i in chosen])


def final_attr(c):
    """A candidate's agreed attributes, or None where the judges did not agree."""
    a = c.get("attr") or {}
    m = c.get("measure") or {}
    return {"colour": m.get("colour"), "cut": a.get("cut"), "shape": a.get("shape"),
            "material": a.get("material")}


def groupable(c, taxonomy):
    f = final_attr(c)
    return (c.get("typ", {}).get("verdict") == "pass" and not c.get("anchor")
            and f["colour"] in COLOURS and f["cut"] in CUTS
            and f["shape"] in taxonomy["shape"] and f["material"] in taxonomy["material"])


def members(st, combo):
    return [k for k, c in st["cands"].items()
            if groupable(c, st["taxonomy"]) and final_attr(c) == {
                "colour": combo["colour"], "cut": combo["cut"],
                "shape": combo["shape"], "material": combo["material"]}]


# ── the two judges ─────────────────────────────────────────────────────
def _jpeg(path, side=512):
    im = Image.open(path).convert("RGB")
    im.thumbnail((side, side))
    buf = BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _key(*parts):
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p).encode())
        h.update(b"\x00")
    return h.hexdigest()


def _cached(key):
    p = os.path.join(CACHE, key + ".json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


def _store(key, obj):
    os.makedirs(CACHE, exist_ok=True)
    with open(os.path.join(CACHE, key + ".json"), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def _json(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


_OPENAI = None


def _openai():
    global _OPENAI
    if _OPENAI is None:
        import acquire
        from openai import OpenAI
        _OPENAI = OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))
    return _OPENAI


def ask_gpt(st, prompt, images, detail="low", max_tokens=400):
    """gpt-4o-mini, temperature 0, cached; its cost is added to the state."""
    jp = [_jpeg(p) for p in images]
    key = _key("gpt", JUDGE_GPT, PROMPT_VERSION, detail, prompt, *jp)
    hit = _cached(key)
    if hit is not None:
        return hit["answer"]
    check_budget(st)
    content = [{"type": "text", "text": prompt}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,"
                                            + base64.b64encode(b).decode(), "detail": detail}}
        for b in jp]
    r = _openai().chat.completions.create(model=JUDGE_GPT, temperature=0, max_tokens=max_tokens,
                                          messages=[{"role": "user", "content": content}])
    u = r.usage
    with _LOCK:
        st["spent"]["openai"] = round(st["spent"]["openai"] + u.prompt_tokens * GPT_PRICE[0]
                                      + u.completion_tokens * GPT_PRICE[1], 6)
    ans = _json(r.choices[0].message.content)
    _store(key, {"answer": ans})
    return ans


def ask_claude(st, prompt, images):
    """Claude through the Pro login (runtime/llm.py), cached; counted, not billed."""
    import llm
    jp = [_jpeg(p) for p in images]
    key = _key("claude", JUDGE_CLAUDE, PROMPT_VERSION, prompt, *jp)
    hit = _cached(key)
    if hit is not None:
        return hit["answer"]
    text = llm.ask(prompt, model=JUDGE_CLAUDE, images=[(b, "image/jpeg") for b in jp],
                   system="You are a careful visual judge of sneaker photos. Answer only "
                          "from what you see. Reply with JSON only.")
    with _LOCK:
        st["spent"]["claude_calls"] += 1
    ans = _json(text)
    _store(key, {"answer": ans})
    return ans


def both(st, prompt_gpt, prompt_claude, images, detail="low"):
    """The same question to both judges, in parallel: {"gpt": ..., "claude": ...}.
    A failed call is returned as {"error": ...}, never guessed."""
    def g():
        try:
            return ask_gpt(st, prompt_gpt, images, detail)
        except BudgetReached:
            raise
        except Exception as e:
            return {"error": f"{type(e).__name__}: {str(e)[:160]}"}

    def c():
        try:
            return ask_claude(st, prompt_claude, images)
        except Exception as e:
            return {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    with ThreadPoolExecutor(2) as ex:
        fg, fc = ex.submit(g), ex.submit(c)
        return {"gpt": fg.result(), "claude": fc.result()}


PAIR_PROMPT = """You see two photos of sneakers: Image 1, then Image 2.
Which shoe looks more "{root}" to an everyday shopper? Judge only what you
see -- silhouette, sole, materials, colours, details -- never a brand or
product name. You must choose one.
Reply with JSON only: {{"more": 1 or 2, "reason": "<at most 20 words on what you see>"}}"""

ATTR_PROMPT = """Four sneaker photos. Image 1 is strongly "{root}", Image 2 is
borderline "{root}" (only just), Image 3 is not "{root}". Every question is
about Image 4.

1. shape: which kind is Image 4? One of:
{shapes}
   "other": none of these fits.
2. shape_words: at most 6 words describing its kind of shoe in your own words.
3. material: the material covering most of the UPPER (more than half of it).
   One of:
{materials}
   "uncertain": you cannot tell from the photo, or two materials cover about
   the same area.
4. material_words: at most 6 words on the upper's material in your own words.
5. cut: "low" (collar below the ankle bone), "mid" (about at the ankle bone)
   or "high" (above the ankle bone).
6. score: how "{root}" is Image 4, 1-5, where 5 = like Image 1, 3 = like
   Image 2, 1 = like Image 3.
Reply with JSON only: {{"shape": "...", "shape_words": "...", "material": "...",
 "material_words": "...", "cut": "low|mid|high", "score": 1-5}}"""

DEBATE_PROMPT = """{question}

Earlier you answered: {mine} ({my_reason}).
Another judge, looking at the same photo(s), answered: {theirs} ({their_reason}).
Look at the photo(s) again. Keep your answer, or change it -- but change only
if you can name a feature you can SEE in the photo that decides it.
Reply with JSON only: {{"answer": {fmt}, "feature": "<the visible feature that
decides it; required if you change>", "reason": "<at most 20 words>"}}"""


def _bullets(d):
    return "\n".join(f'   "{k}": {v}' for k, v in d.items())


def _asset(c):
    return os.path.join(P.ASSETS, c["asset"])


def anchor_paths(st):
    return {k: _asset(st["cands"][v]) if v in st["cands"] else os.path.join(P.ASSETS, v)
            for k, v in st["anchors"].items() if k in ANCHOR_KINDS}


def judge_one(st, key):
    """Typicality (both judges x both orders against the borderline anchor)
    and attributes (both judges, with the three anchors shown) for one
    candidate. Writes its evidence into the state."""
    c = st["cands"][key]
    root = st["root"]
    an = anchor_paths(st)
    cand = _asset(c)
    pair = PAIR_PROMPT.format(root=root)
    a = both(st, pair, pair, [an["borderline"], cand])
    b = both(st, pair, pair, [cand, an["borderline"]])
    typ = {"answers": {"anchor_first": a, "cand_first": b}}
    out = {}
    for j in ("gpt", "claude"):
        try:
            out[j] = pair_outcome(int(a[j]["more"]), int(b[j]["more"]))
        except (KeyError, TypeError, ValueError):
            out[j] = "error"
    typ.update(outcome=out)
    if "error" in out.values():
        typ["verdict"] = "error"
    else:
        typ["verdict"] = typicality_verdict(out["gpt"], out["claude"])
    tax = st["taxonomy"]
    ap = ATTR_PROMPT.format(root=root, shapes=_bullets(tax["shape"]),
                            materials=_bullets(tax["material"]))
    at = both(st, ap, ap, [an["strong"], an["borderline"], an["not"], cand], detail="high")
    errs = [j for j in ("gpt", "claude") if "error" in (at[j] or {"error": 1})]
    if typ["verdict"] == "error" or errs:
        # a failed call says nothing about the photo: judged again next time,
        # twice at most
        c["errors"] = c.get("errors", 0) + 1
        c["last_error"] = str([x for x in (a, b, at) for v in x.values() if "error" in (v or {})])[:300]
        if c["errors"] < 2:
            return
        c.update(typ=dict(typ, verdict="error"), attr={"answers": at}, judged=True)
        return
    attr = {"answers": at}
    for f, allowed, none in (("shape", tax["shape"], NO_SHAPE),
                             ("material", tax["material"], NO_MATERIAL), ("cut", CUTS, None)):
        g = str((at["gpt"] or {}).get(f, "")).strip().lower()
        k = str((at["claude"] or {}).get(f, "")).strip().lower()
        g = g if g in allowed or g == none else (none or "")
        k = k if k in allowed or k == none else (none or "")
        attr[f] = g if g == k and g in allowed else None
        if g != k and g and k:
            attr.setdefault("split", []).append(f)
        elif g == k and g == none:
            attr.setdefault("outside", []).append(f)
    c["score"] = {j: (at[j] or {}).get("score") for j in ("gpt", "claude")}   # debug only
    c["typ"], c["attr"] = typ, attr
    m = c.get("measure") or {}
    c["cut_check"] = ("agrees" if attr["cut"] and attr["cut"] == m.get("cut_measured")
                      else "differs" if attr["cut"] else "n/a")
    c["judged"] = True


def debate_one(st, key, topic):
    """One split (typicality, or one attribute) argued for up to MAX_DEBATE
    rounds. Returns the agreed answer or None."""
    c = st["cands"][key]
    root, tax = st["root"], st["taxonomy"]
    an = anchor_paths(st)
    if topic == "typicality":
        imgs = [an["borderline"], _asset(c)]
        q = PAIR_PROMPT.format(root=root).split("Reply with JSON")[0].strip()
        fmt = "1 or 2"
        ans = c["typ"]["answers"]["anchor_first"]
        pos = {j: int(ans[j]["more"]) for j in ("gpt", "claude")}
        why = {j: ans[j].get("reason", "") for j in ("gpt", "claude")}
    else:
        allowed = dict(tax[topic]) if topic in tax else {x: x for x in CUTS}
        none = {"shape": NO_SHAPE, "material": NO_MATERIAL}.get(topic)
        if none:
            allowed[none] = "none of the others fits / cannot tell"
        imgs = [_asset(c)]
        q = (f'The photo shows a sneaker. Its {topic}: one of\n{_bullets(allowed)}')
        fmt = '"' + '" or "'.join(allowed) + '"'
        ans = c["attr"]["answers"]
        pos = {j: str(ans[j].get(topic, "")).lower() for j in ("gpt", "claude")}
        why = {j: ans[j].get(f"{topic}_words", "") for j in ("gpt", "claude")}
    rounds = []
    for r in range(1, MAX_DEBATE + 1):
        prompts = {j: DEBATE_PROMPT.format(question=q, mine=pos[j], my_reason=why[j],
                                           theirs=pos[o], their_reason=why[o], fmt=fmt)
                   for j, o in (("gpt", "claude"), ("claude", "gpt"))}
        res = {}
        with ThreadPoolExecutor(2) as ex:
            fg = ex.submit(ask_gpt, st, prompts["gpt"], imgs, "high")
            fc = ex.submit(ask_claude, st, prompts["claude"], imgs)
            res["gpt"], res["claude"] = fg.result(), fc.result()
        rec = {"round": r, "flips": {}}
        for j in ("gpt", "claude"):
            new = dict(res[j])
            if topic == "typicality":
                try:
                    new["answer"] = int(new.get("answer"))
                except (TypeError, ValueError):
                    new["answer"] = pos[j]
            else:
                new["answer"] = str(new.get("answer", "")).lower()
            kept, flip = debate_step(pos[j], new)
            if flip:
                if topic == "typicality":     # was this judge consistent before? (conformity check)
                    flip["was_stable"] = c["typ"]["outcome"][j] != "unstable"
                rec["flips"][j] = flip
            pos[j], why[j] = kept, str(res[j].get("reason", ""))[:160]
        rec["answers"] = dict(pos)
        rounds.append(rec)
        if pos["gpt"] == pos["claude"]:
            break
    agreed = pos["gpt"] if pos["gpt"] == pos["claude"] else None
    c.setdefault("debates", {})[topic] = {"rounds": rounds, "agreed": agreed}
    return agreed


def pending_debates(st):
    out = []
    for k, c in st["cands"].items():
        if not c.get("judged"):
            continue
        done = c.get("debates") or {}
        if c["typ"].get("verdict") == "split" and "typicality" not in done:
            out.append((k, "typicality"))
        for f in (c["attr"].get("split") or []):
            if f not in done:
                out.append((k, f))
    return out


def settle(st, key, topic, agreed):
    c = st["cands"][key]
    if topic == "typicality":
        c["typ"]["verdict"] = "pass" if agreed == 2 else "fail" if agreed == 1 else "split_dropped"
    else:
        tax = st["taxonomy"]
        allowed = tax[topic] if topic in tax else CUTS
        c["attr"][topic] = agreed if agreed in allowed else None


# ── finding and vetting (the existing gates) ───────────────────────────
QUERY_PROMPT = """Write 4 image-search queries (3-7 words each) that would find
sneakers an everyday shopper sees as "{root}"{aim}. Product photos of ONE shoe.
Always include "sneaker". No brand or model names.
Reply with JSON only: {{"queries": ["...", "...", "...", "..."]}}"""


def judge_queries(st, aim=""):
    """Each judge writes its own queries (plan step 1), text only."""
    p = QUERY_PROMPT.format(root=st["root"], aim=f", specifically: {aim}" if aim else
                            " -- as many different kinds of them as you can")
    res = both(st, p, p, [])
    return {j: [q for q in (res[j] or {}).get("queries") or [] if isinstance(q, str)][:4]
            for j in res}


def cand_key(url):
    return hashlib.sha1(url.encode()).hexdigest()[:12]


def vet_pool(st, pid, limit=24):
    """Run the existing gates on what Trend downloaded into a pool: photo
    checks + cut-out (image_vetting.vet_candidate, no word gate -- typicality
    is judged against the anchor), the Lead's measured checks (review.CHECKS),
    duplicates; then measure colour and cut ratio. Passing photos join the
    state."""
    import pools
    import image_vetting as T
    import review
    import acquire
    pl = pools.load(pid)
    todo = [c for c in pl["cands"] if c.get("reachable") and not c.get("refset")][:int(limit)]
    if not todo:
        return {"vetted_now": 0, "added": 0, "why_not": {}}
    check_budget(st)
    new_calls = sum(1 for c in todo if not os.path.exists(os.path.join(
        T.CACHE_VLM, T._hash(c["url"] + "::-::style" + f"::v{T.VET_VERSION}") + ".json")))
    with ThreadPoolExecutor(T.VET_WORKERS) as ex:
        res = list(ex.map(lambda c: T.vet_candidate(pools.cand_bytes(pid, c), _openai(),
                                                    None, None, style=True), todo))
    st["spent"]["vetting"] = round(st["spent"]["vetting"] + new_calls * VET_PRICE, 4)
    hashes = [(c.get("phash"), c["url"]) for c in st["cands"].values() if c.get("phash")]
    why, added = Counter(), 0
    for c, v in zip(todo, res):
        v = {k: x for k, x in v.items() if k != "bytes"}
        reason = None
        if not v.get("accept"):
            reason = str(v.get("reject_reason") or v.get("reason") or "rejected").split(":")[0]
        else:
            failed = [chk.__name__ for chk in review.CHECKS if chk(v.get("prune") or {})]
            if failed:
                reason = "review:" + ",".join(failed)
            elif cand_key(c["url"]) in st["cands"]:
                reason = "already in the set"
            elif T.phash_is_duplicate(v.get("phash"), hashes):
                reason = "duplicate"
        c["refset"] = reason or "added"
        if reason:
            why[reason] += 1
            continue
        k = cand_key(c["url"])
        st["cands"][k] = {"url": c["url"], "title": c.get("title", "")[:120],
                          "source": c.get("source", ""), "query": c.get("query", ""),
                          "pool": pid, "cid": c["cid"], "asset": v["asset"],
                          "phash": v.get("phash"), "style": v.get("style", ""),
                          "line": acquire.model_line(c.get("title")) or "",
                          "measure": measure_image(os.path.join(P.ASSETS, v["asset"]))}
        hashes.append((v.get("phash"), c["url"]))
        added += 1
    pools.save(pid, pl)
    return {"vetted_now": len(todo), "added": added, "why_not": dict(why),
            "left_in_pool": sum(1 for c in pl["cands"] if c.get("reachable") and not c.get("refset"))}


# ── anchors ────────────────────────────────────────────────────────────
ANCHOR_PROMPT = """Numbered sneaker photos (the number is in each tile's corner).
For "{root}" as an everyday shopper means it, pick 2 numbers for each:
  "strong":     clearly, typically "{root}"
  "borderline": only just "{root}" -- the weakest you would still call "{root}"
  "not":        not "{root}"
Judge only what you see, never a brand or product name.
Reply with JSON only: {{"strong": [n, n], "borderline": [n, n], "not": [n, n],
 "reasons": {{"<n>": "<at most 15 words>"}}}}"""

ANCHOR_AGREE = """Numbered sneaker photos (the number is in each tile's corner).
Two judges proposed anchors for "{root}" (everyday shopper's sense):
  you:     {mine}
  other:   {theirs}
For each of {kinds}, choose ONE number from the numbers either judge proposed
for that kind. Judge only what you see.
Reply with JSON only: {{{fmt}, "reasons": {{"<n>": "<at most 15 words>"}}}}"""


def contact_sheet(paths, out, cols=6, tile=256):
    rows = math.ceil(len(paths) / cols)
    sheet = Image.new("RGB", (cols * tile, rows * tile), "white")
    d = ImageDraw.Draw(sheet)
    for i, p in enumerate(paths):
        im = Image.open(p).convert("RGB")
        im.thumbnail((tile - 8, tile - 8))
        x, y = (i % cols) * tile, (i // cols) * tile
        sheet.paste(im, (x + (tile - im.width) // 2, y + (tile - im.height) // 2))
        d.rectangle([x + 2, y + 2, x + 40, y + 30], fill="black")
        d.text((x + 8, y + 8), str(i + 1), fill="white")
        d.rectangle([x, y, x + tile - 1, y + tile - 1], outline=(200, 200, 200))
    sheet.save(out)
    return out


def other_root_images(root, n=4, seed=0):
    """A few poll photos of the other roots, so a "not <root>" anchor exists."""
    out = []
    for d in sorted(os.listdir(P.POLL)) if os.path.isdir(P.POLL) else []:
        if d == root or d.startswith("_"):
            continue
        for s in sorted(os.listdir(os.path.join(P.POLL, d))):
            sd = os.path.join(P.POLL, d, s)
            if os.path.isdir(sd) and s.startswith("set"):
                out += [os.path.join(sd, f) for f in sorted(os.listdir(sd)) if f.endswith(".png")]
    random.Random(seed).shuffle(out)
    return out[:n]


def choose_anchors(st, n_own=20):
    """Both judges propose 2 per kind on one numbered sheet, then agree on one
    per kind in up to MAX_DEBATE rounds. Unresolved kinds are reported; the
    next call samples another sheet."""
    root = st["root"]
    seed = st["anchor_attempts"]
    st["anchor_attempts"] += 1
    own = [k for k, c in st["cands"].items() if c.get("asset")]
    random.Random(seed).shuffle(own)
    own = own[:n_own]
    others = other_root_images(root, 4, seed)
    if len(own) < 10:
        raise ValueError(f"only {len(own)} vetted photos; vet at least 10 before anchors")
    items = [("cand", k, _asset(st["cands"][k])) for k in own] + [("other", os.path.basename(
        os.path.dirname(p)) + "/" + os.path.basename(p), p) for p in others]
    random.Random(seed + 100).shuffle(items)
    os.makedirs(root_dir(root), exist_ok=True)
    sheet = contact_sheet([p for _, _, p in items],
                          os.path.join(root_dir(root), f"anchor_sheet_{seed}.jpg"))
    prompt = ANCHOR_PROMPT.format(root=root)
    first = both(st, prompt, prompt, [sheet], detail="high")
    num = lambda x: [int(v) for v in (x or []) if str(v).isdigit() and 1 <= int(v) <= len(items)]
    props = {j: {k: num((first[j] or {}).get(k))[:2] for k in ANCHOR_KINDS} for j in first}
    talk = [{"round": 0, "proposals": props}]
    chosen = {}
    todo = list(ANCHOR_KINDS)
    pick = {j: {} for j in props}
    for r in range(1, MAX_DEBATE + 1):
        fmt = ", ".join(f'"{k}": n' for k in todo)
        res = {}
        for j, o in (("gpt", "claude"), ("claude", "gpt")):
            p = ANCHOR_AGREE.format(root=root, kinds=", ".join(todo), fmt=fmt,
                                    mine={k: props[j][k] for k in todo},
                                    theirs={k: props[o][k] for k in todo})
            res[j] = (ask_gpt(st, p, [sheet], "high") if j == "gpt" else ask_claude(st, p, [sheet]))
        for j in res:
            for k in todo:
                v = num([res[j].get(k)])
                allowed = set(props["gpt"][k]) | set(props["claude"][k])
                if v and v[0] in allowed:
                    pick[j][k] = v[0]
        talk.append({"round": r, "picks": {j: dict(pick[j]) for j in pick}})
        for k in list(todo):
            if pick["gpt"].get(k) and pick["gpt"].get(k) == pick["claude"].get(k):
                chosen[k] = pick["gpt"][k]
                todo.remove(k)
        if not todo:
            break
    rec = {"attempt": seed, "sheet": os.path.basename(sheet),
           "items": [(t, ref) for t, ref, _ in items], "talk": talk}
    st.setdefault("anchor_talk", []).append(rec)
    if todo:
        log(st, "anchors unresolved", kinds=todo, attempt=seed)
        return {"agreed": {k: items[v - 1][1] for k, v in chosen.items()}, "unresolved": todo}
    anchors = {}
    for k, v in chosen.items():
        t, ref, path = items[v - 1]
        if t == "cand":
            st["cands"][ref]["anchor"] = k
            anchors[k] = ref
        else:            # another root's poll photo: copy it into assets by content
            name = "anchor_" + hashlib.sha1(open(path, "rb").read()).hexdigest() + ".png"
            dst = os.path.join(P.ASSETS, name)
            if not os.path.exists(dst):
                shutil.copy2(path, dst)
            anchors[k] = name
            anchors[k + "_source"] = ref
    st["anchors"] = anchors
    log(st, "anchors agreed", anchors=anchors, attempt=seed)
    return {"agreed": anchors, "unresolved": []}


# ── taxonomy expansion ─────────────────────────────────────────────────
EXPAND_PROMPT = """Sneaker photos were judged as {attr} "{none}" -- outside these categories:
{known}
Their descriptions (two judges each):
{descs}
A curator proposes a NEW {attr} category:
  name: {name}
  how to recognise it: {features}
Is it one coherent kind that at least {n} of these photos belong to, and
distinct from every existing category? If yes, give its final name (1-3
words) and how to recognise it (at most 25 words).
{previous}Reply with JSON only: {{"accept": true or false, "name": "...", "features": "...",
 "reason": "<at most 20 words>"}}"""

MEMBER_PROMPT = """The photo shows a sneaker. Does it belong to this {attr} category?
  {name}: {features}
Reply with JSON only: {{"belongs": true or false, "reason": "<at most 15 words>"}}"""


def outside(st, attr):
    """Judged candidates both judges put outside the categories for `attr`."""
    return [k for k, c in st["cands"].items() if c.get("judged")
            and attr in (c["attr"].get("outside") or [])
            and c["typ"].get("verdict") == "pass"]


def expand(st, attr, name, features, proposed):
    """A new shape or material category, if both judges agree on it (up to
    MAX_DEBATE rounds) and at least EXPAND_MIN photos are confirmed members
    by both. Automatic (admin 2026-12-17): marked "added in the pilot"."""
    if attr not in ("shape", "material"):
        raise ValueError("attr is shape or material")
    none = NO_SHAPE if attr == "shape" else NO_MATERIAL
    pool = set(outside(st, attr))
    proposed = [k for k in proposed if k in pool]
    if len(proposed) < EXPAND_MIN:
        raise ValueError(f"name at least {EXPAND_MIN} of the photos judged {none!r}; "
                         f"{len(proposed)} of those named are")
    descs = "\n".join(f"- {k}: " + " / ".join(
        str((st["cands"][k]["attr"]["answers"][j] or {}).get(f"{attr}_words", ""))
        for j in ("gpt", "claude")) for k in proposed)
    known = _bullets(st["taxonomy"][attr])
    cur = {"gpt": (name, features), "claude": (name, features)}
    talk, final = [], None
    for r in range(1, MAX_DEBATE + 1):
        res = {}
        for j, o in (("gpt", "claude"), ("claude", "gpt")):
            prev = "" if r == 1 else (f"Last round you said: {cur[j][0]} -- {cur[j][1]}. "
                                      f"The other judge said: {cur[o][0]} -- {cur[o][1]}. "
                                      "Agree on one name if you can.\n")
            p = EXPAND_PROMPT.format(attr=attr, none=none, known=known, descs=descs, name=name,
                                     features=features, n=EXPAND_MIN, previous=prev)
            res[j] = ask_gpt(st, p, []) if j == "gpt" else ask_claude(st, p, [])
        talk.append(res)
        if not all(res[j].get("accept") for j in res):
            break
        cur = {j: (str(res[j].get("name", "")).strip().lower(), str(res[j].get("features", "")))
               for j in res}
        if cur["gpt"][0] and cur["gpt"][0] == cur["claude"][0]:
            final = (cur["gpt"][0], cur["gpt"][1])
            break
    rec = {"attr": attr, "proposed": name, "talk": talk, "time": time.strftime("%Y-%m-%d %H:%M")}
    if not final:
        rec["added"] = False
        st["taxonomy"].setdefault("rejected", []).append(rec)
        return {"added": False, "why": "the judges did not agree on one category", "talk": talk}
    fname, ffeat = final
    if fname in st["taxonomy"][attr] or fname in (none,):
        rec["added"] = False
        st["taxonomy"].setdefault("rejected", []).append(rec)
        return {"added": False, "why": f"{fname!r} already exists"}
    mp = MEMBER_PROMPT.format(attr=attr, name=fname, features=ffeat)
    confirmed = []
    for k in sorted(pool):
        res = both(st, mp, mp, [_asset(st["cands"][k])], detail="high")
        if all((res[j] or {}).get("belongs") is True for j in res):
            confirmed.append(k)
    rec.update(name=fname, features=ffeat, confirmed=confirmed)
    if len(confirmed) < EXPAND_MIN:
        rec["added"] = False
        st["taxonomy"].setdefault("rejected", []).append(rec)
        return {"added": False, "why": f"only {len(confirmed)} photos confirmed by both judges; "
                                       f"need {EXPAND_MIN}", "name": fname}
    st["taxonomy"][attr][fname] = ffeat + " (added in the pilot)"
    st["taxonomy"]["version"] += 1
    rec["added"] = True
    st["taxonomy"]["added"].append(rec)
    for k in confirmed:
        a = st["cands"][k]["attr"]
        a[attr] = fname
        a["outside"] = [x for x in a.get("outside") or [] if x != attr]
    log(st, "category added", attr=attr, name=fname, members=len(confirmed))
    return {"added": True, "name": fname, "features": ffeat, "members": len(confirmed)}


# ── embeddings for diversity (in .venv-eval, like Blender) ─────────────
def _eval_python():
    env = os.path.join(P.REPO, ".cache_eval", "env.json")
    try:
        with open(env, encoding="utf-8-sig") as f:
            py = json.load(f).get("python")
        if py and os.path.exists(py):
            return py
    except (OSError, ValueError):
        pass
    py = os.path.join(P.REPO, ".venv-eval", "Scripts", "python.exe")
    if os.path.exists(py):
        return py
    raise RuntimeError("the diversity embedding runs in .venv-eval: run "
                       "agents/eval/part_ablation/setup_eval.ps1 on this machine first")


def embeddings(paths):
    """Colour-free (greyscale) CLIP ViT-L/14 image embeddings, cached by file
    content. DINOv2 is kept out of this, for evaluating designs later."""
    os.makedirs(EMBED_CACHE, exist_ok=True)
    keys = [hashlib.sha1(open(p, "rb").read()).hexdigest() for p in paths]
    todo = [(p, k) for p, k in zip(paths, keys)
            if not os.path.exists(os.path.join(EMBED_CACHE, k + ".npy"))]
    if todo:
        job = os.path.join(EMBED_CACHE, f"job_{os.getpid()}.json")
        with open(job, "w", encoding="utf-8") as f:
            json.dump([[p, os.path.join(EMBED_CACHE, k + ".npy")] for p, k in todo], f)
        r = subprocess.run([_eval_python(), os.path.join(HERE, "diversity_embed.py"), job],
                           capture_output=True, text=True, timeout=1800)
        os.unlink(job)
        if r.returncode != 0:
            raise RuntimeError(f"diversity_embed failed: {(r.stderr or r.stdout)[-400:]}")
    return [np.load(os.path.join(EMBED_CACHE, k + ".npy")) for k in keys]


# ── status ─────────────────────────────────────────────────────────────
def available_combos(st, top=15):
    n = Counter(label(final_attr(c)) for c in st["cands"].values()
                if groupable(c, st["taxonomy"]))
    return n.most_common(top)


def summary(st):
    cs = st["cands"].values()
    judged = [c for c in cs if c.get("judged")]
    verdicts = Counter(c["typ"]["verdict"] for c in judged)
    groups = [{"group": i + 1, "combo": label(g), "members": len(members(st, g)),
               "short_by": max(0, PER_GROUP - len(members(st, g))),
               "reference": min(REF_TARGET, len(members(st, g))),
               "picked": len(g.get("picked") or [])} for i, g in enumerate(st["groups"])]
    return {"root": st["root"], "status": st["status"],
            "budget": st["budget"], "spent": spent(st), "claude_calls": st["spent"]["claude_calls"],
            "pools": len(st["pools"]), "vetted": len(st["cands"]),
            "anchors": st["anchors"], "judged": len(judged),
            "not_judged": sum(1 for c in cs if not c.get("judged") and not c.get("anchor")),
            "typicality": dict(verdicts),
            "debates_pending": len(pending_debates(st)),
            "outside_shape": len(outside(st, "shape")),
            "outside_material": len(outside(st, "material")),
            "groupable": sum(1 for c in cs if groupable(c, st["taxonomy"])),
            "available_combos": available_combos(st),
            "taxonomy_version": st["taxonomy"]["version"],
            "added_categories": [a["name"] for a in st["taxonomy"]["added"]],
            "groups": groups}


def next_step(s):
    """What the state says is missing (advice; the agent decides)."""
    if s["status"] != "building":
        return f"status is {s['status']}: nothing to build"
    if s["vetted"] < 30 and not s["anchors"]:
        return "search: refset_pool, ask Trend, then vet_and_measure (aim for 30+ vetted)"
    if not s["anchors"]:
        return "choose_anchors"
    if s["not_judged"]:
        return "judge"
    if s["debates_pending"]:
        return "debate"
    if (s["outside_shape"] >= EXPAND_MIN or s["outside_material"] >= EXPAND_MIN) \
            and not s["groups"]:
        return "look at the photos outside the categories (outside_descriptions); expand_taxonomy if one kind recurs"
    if not s["groups"]:
        return "propose_groups from available_combos (5 combos, any two differ in >= 2)"
    short = [g for g in s["groups"] if g["short_by"]]
    if short:
        return "top up " + ", ".join(f"group {g['group']} ({g['combo']}) needs {g['short_by']}"
                                     for g in short)
    if any(g["picked"] < PER_GROUP for g in s["groups"]):
        return "pick_diverse for each group"
    return "commit_set"


# ── commit, result page, annotation package ────────────────────────────
def _evidence(c):
    return {"typicality": c["typ"]["outcome"], "verdict": c["typ"]["verdict"],
            "attributes": final_attr(c), "cut_measured": (c.get("measure") or {}).get("cut_measured"),
            "cut_ratio": (c.get("measure") or {}).get("cut_ratio"),
            "colours": (c.get("measure") or {}).get("colours"),
            "score_debug": c.get("score"), "debates": c.get("debates") or {}}


def commit(st):
    root = st["root"]
    if len(st["groups"]) != GROUPS:
        raise ValueError(f"{len(st['groups'])} groups proposed; need {GROUPS}")
    probs = check_combos(st["groups"], st["taxonomy"])
    if probs:
        raise ValueError("; ".join(probs))
    for i, g in enumerate(st["groups"], 1):
        pk = g.get("picked") or []
        if len(pk) != PER_GROUP:
            raise ValueError(f"group {i} has {len(pk)} picked; need {PER_GROUP} (pick_diverse)")
        bad = [k for k in pk if k not in members(st, g)]
        if bad:
            raise ValueError(f"group {i}: {bad} no longer match {label(g)} (purity)")
    d = root_dir(root)
    gen = "v2-" + time.strftime("%Y%m%d-%H%M")
    sets, notes = [], []
    for i, g in enumerate(st["groups"], 1):
        sd = os.path.join(d, f"set{i}")
        shutil.rmtree(sd, ignore_errors=True)
        os.makedirs(sd)
        images = []
        for j, k in enumerate(g["picked"], 1):
            c = st["cands"][k]
            shutil.copy2(_asset(c), os.path.join(sd, f"p{j}.png"))
            images.append({"id": f"p{j}", "file": f"p{j}.png", "url": c["url"],
                           "style": c.get("style", ""), "title": c.get("title", ""),
                           "phash": c.get("phash", ""), "kind": label(g), "cand": k,
                           "evidence": _evidence(c)})
        ref = os.path.join(d, "reference", f"g{i}")
        shutil.rmtree(ref, ignore_errors=True)
        os.makedirs(ref)
        mem = members(st, g)
        for k in mem:
            shutil.copy2(_asset(st["cands"][k]), os.path.join(ref, k + ".png"))
        if len(mem) < REF_TARGET:
            notes.append(f"group {i} has {len(mem)} reference photos (target {REF_TARGET})")
        sets.append({"n": i, "dir": f"set{i}", "created": time.strftime("%Y-%m-%d %H:%M"),
                     "queries": sorted({st["cands"][k].get("query", "") for k in g["picked"]}),
                     "kinds": [label(g)], "group": {x: g[x] for x in ("colour", "cut", "shape", "material")},
                     "vendi": g.get("vendi"), "reference": len(mem), "approved": None,
                     "images": images})
    m = {"root": root, "generation": gen, "built_by": "reference-set (agents/translator/reference_set.py)",
         "anchors": st["anchors"], "taxonomy": st["taxonomy"], "notes": notes, "sets": sets}
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1, ensure_ascii=False)
    write_result(st, m)
    write_annotation(st)
    live = os.path.exists(os.path.join(P.POLL, root, "manifest.json"))
    if live:
        st["status"] = "ready_for_switch"
    else:
        install(root)
        st["status"] = "live"
    log(st, "committed", generation=gen, status=st["status"])
    return {"generation": gen, "status": st["status"], "notes": notes,
            "result": os.path.join(d, "result.html")}


def install(root):
    """Move the built set into data/poll/<root>/ (old poll, if any, moved aside)."""
    d = root_dir(root)
    live = os.path.join(P.POLL, root)
    if os.path.exists(live):
        os.makedirs(REPLACED, exist_ok=True)
        shutil.move(live, os.path.join(REPLACED, f"{root}_{time.strftime('%Y%m%d-%H%M%S')}"))
    os.makedirs(live)
    with open(os.path.join(d, "manifest.json"), encoding="utf-8") as f:
        m = json.load(f)
    for s in m["sets"]:
        shutil.copytree(os.path.join(d, s["dir"]), os.path.join(live, s["dir"]))
    shutil.copy2(os.path.join(d, "manifest.json"), os.path.join(live, "manifest.json"))


def agreement_stats(st):
    judged = [c for c in st["cands"].values() if c.get("judged")]
    if not judged:
        return {}
    stable = {j: sum(1 for c in judged if c["typ"]["outcome"].get(j) not in ("unstable", "error"))
              for j in ("gpt", "claude")}
    both_ok = [c for c in judged if c["typ"]["outcome"].get("gpt") in ("cand", "anchor")
               and c["typ"]["outcome"].get("claude") in ("cand", "anchor")]
    agree = sum(1 for c in both_ok if c["typ"]["outcome"]["gpt"] == c["typ"]["outcome"]["claude"])
    kappa = None
    if both_ok:
        n = len(both_ok)
        pg = sum(1 for c in both_ok if c["typ"]["outcome"]["gpt"] == "cand") / n
        pc = sum(1 for c in both_ok if c["typ"]["outcome"]["claude"] == "cand") / n
        pe = pg * pc + (1 - pg) * (1 - pc)
        kappa = round((agree / n - pe) / (1 - pe), 3) if pe < 1 else None
    flips = Counter()
    unsupported = Counter()
    debates = 0
    for c in judged:
        for t, dbt in (c.get("debates") or {}).items():
            debates += 1
            for r in dbt["rounds"]:
                for j, f in r["flips"].items():
                    (unsupported if f.get("counted") is False else flips)[j] += 1
    attr_agree = {f: round(sum(1 for c in judged if c["attr"].get(f)) / len(judged), 3)
                  for f in ("shape", "material", "cut")}
    cut = Counter(c.get("cut_check") for c in judged)
    calib = {}
    for c in judged:
        if c["attr"].get("cut") and (c.get("measure") or {}).get("cut_ratio") is not None:
            calib.setdefault(c["attr"]["cut"], []).append(c["measure"]["cut_ratio"])
    calib = {k: {"n": len(v), "median": round(float(np.median(v)), 3),
                 "p10": round(float(np.percentile(v, 10)), 3),
                 "p90": round(float(np.percentile(v, 90)), 3)} for k, v in calib.items()}
    return {"judged": len(judged), "self_consistent": stable,
            "typicality_agreement": round(agree / len(both_ok), 3) if both_ok else None,
            "kappa": kappa, "debates": debates, "counted_flips": dict(flips),
            "flips_without_a_feature": dict(unsupported), "attribute_agreed_share": attr_agree,
            "cut_measure_vs_judges": dict(cut), "cut_ratio_by_judged_cut": calib,
            "verdicts": dict(Counter(c["typ"]["verdict"] for c in judged))}


def write_result(st, m):
    """The one page the admin sees: five groups and the evidence behind them."""
    d = root_dir(st["root"])
    stats = agreement_stats(st)
    e = html.escape
    rows = []
    for s in m["sets"]:
        g = s["group"]
        cells = []
        for im in s["images"]:
            ev = im["evidence"]
            sw = "".join(f'<span class="sw" title="{e(n)} {p:.0%}" style="background:{_css(n)}"></span>'
                         for n, p in (ev["colours"] or [])[:3])
            dbt = "; ".join(f"{t}: " + " → ".join(str(r["answers"]) for r in v["rounds"])
                            for t, v in ev["debates"].items())
            cells.append(f"""<figure><img src="{s['dir']}/{im['file']}">
<figcaption>{sw}<br>typicality: gpt {e(str(ev['typicality'].get('gpt')))}, claude {e(str(ev['typicality'].get('claude')))}
<br>cut measured {e(str(ev['cut_measured']))} ({ev['cut_ratio']})
<br>debug score: {e(str(ev['score_debug']))}{('<br>debate: ' + e(dbt)) if dbt else ''}
<br><a href="{e(im['url'])}">source</a> · {e(im.get('title', '')[:60])}</figcaption></figure>""")
        rows.append(f"""<section><h2>Group {s['n']}: {e(g['colour'])} · {e(g['cut'])} · {e(g['shape'])} · {e(g['material'])}</h2>
<p>Vendi {s.get('vendi')} · reference photos {s.get('reference')}</p><div class="row">{''.join(cells)}</div></section>""")
    an = "".join(f'<figure><img src="{os.path.relpath(p, d).replace(os.sep, "/")}"><figcaption>{k}</figcaption></figure>'
                 for k, p in anchor_paths(st).items())
    hosts = Counter(re.sub(r"^www\.", "", (c.get("url") or "").split("/")[2] if "//" in (c.get("url") or "") else "")
                    for s in m["sets"] for c in s["images"])
    added = "".join(f"<li>{e(a['attr'])}: <b>{e(a['name'])}</b> — {e(a['features'])} "
                    f"({len(a['confirmed'])} photos, added in the pilot)</li>" for a in st["taxonomy"]["added"])
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{e(st['root'])} reference set</title>
<style>body{{font-family:system-ui,sans-serif;margin:24px;color:#222}}.row{{display:flex;gap:12px;flex-wrap:wrap}}
figure{{width:220px;margin:0}}img{{width:220px;height:220px;object-fit:contain;background:#fff;border:1px solid #ddd}}
figcaption{{font-size:12px;line-height:1.35}}.sw{{display:inline-block;width:14px;height:14px;border:1px solid #999;margin-right:3px}}
pre{{background:#f4f4f4;padding:10px;font-size:12px}}section{{margin-bottom:28px}}</style></head><body>
<h1>“{e(st['root'])}” — Your take reference set ({e(m['generation'])})</h1>
<p>Status: <b>{e(st['status'])}</b> · spent US${spent(st):.2f} of {st['budget']:.2f} · Claude calls {st['spent']['claude_calls']}</p>
{''.join(rows)}
<h2>Anchors (agreed by both judges)</h2><div class="row">{an}</div>
<h2>Categories added in the pilot</h2><ul>{added or '<li>none</li>'}</ul>
<h2>Judges</h2><pre>{e(json.dumps(stats, indent=1))}</pre>
<h2>Sources</h2><pre>{e(json.dumps(hosts.most_common(), indent=0))}</pre>
<h2>Notes</h2><ul>{''.join(f'<li>{e(n)}</li>' for n in m['notes']) or '<li>none</li>'}</ul>
<p>Agreement between two models is not shown to match human perception until the annotation package (annotation/) is done.</p>
</body></html>"""
    with open(os.path.join(d, "result.html"), "w", encoding="utf-8") as f:
        f.write(page)


_CSS = {"black": "#111", "blue": "#2a55c9", "brown": "#7a4a22", "grey": "#999", "green": "#2d8a3e",
        "orange": "#f08a1c", "pink": "#e9a3c0", "purple": "#7a3fa0", "red": "#c62828",
        "white": "#fff", "yellow": "#f2d22e"}


def _css(name):
    return _CSS.get(name, "#ccc")


ALPHA_SCRIPT = '''"""Agreement on the annotation sheets (run after people fill them in).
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
'''


def write_annotation(st, n_root=45, n_other=15, n_triplets=30, seed=7):
    """Images and sheets for a later human check (admin 2026-12-17: prepared,
    not a gate). Items are shuffled and renamed so nobody sees a verdict."""
    root = st["root"]
    d = os.path.join(root_dir(root), "annotation")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "images"))
    rnd = random.Random(seed)
    judged = [k for k, c in st["cands"].items() if c.get("judged")]
    passed = [k for k in judged if st["cands"][k]["typ"]["verdict"] == "pass"]
    failed = [k for k in judged if k not in passed]
    rnd.shuffle(passed)
    rnd.shuffle(failed)
    own = passed[:n_root * 2 // 3] + failed[:n_root - min(len(passed), n_root * 2 // 3)]
    others = other_root_images(root, n_other, seed)
    items = [("cand", k, _asset(st["cands"][k])) for k in own] + [("other", p, p) for p in others]
    rnd.shuffle(items)
    key, rows = {}, []
    for i, (t, ref, path) in enumerate(items, 1):
        name = f"item{i:03d}.png"
        shutil.copy2(path, os.path.join(d, "images", name))
        if t == "cand":
            c = st["cands"][ref]
            key[name] = {"cand": ref, "is_root": "yes" if c["typ"]["verdict"] == "pass" else "no",
                         "material": c["attr"].get("material"),
                         "main_colour": (c.get("measure") or {}).get("colour")}
        else:
            key[name] = {"other_root": os.path.relpath(path, P.POLL).split(os.sep)[0],
                         "is_root": "no"}
        rows.append({"item": name, "is_root": "", "material": "", "main_colour": ""})
    with open(os.path.join(d, "items_template.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["item", "is_root", "material", "main_colour"])
        w.writeheader()
        w.writerows(rows)
    trip = []
    for i, g in enumerate(st["groups"], 1):
        mem = members(st, g)
        for _ in range(n_triplets // GROUPS):
            if len(mem) >= 3:
                trip.append((i, rnd.sample(mem, 3)))
    os.makedirs(os.path.join(d, "triplets"))
    with open(os.path.join(d, "triplets_template.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["triplet", "a", "b", "c", "odd_one_out (a/b/c)"])
        for t, (gi, ks) in enumerate(trip, 1):
            names = []
            for s, k in zip("abc", ks):
                nm = f"t{t:02d}_{s}.png"
                shutil.copy2(_asset(st["cands"][k]), os.path.join(d, "triplets", nm))
                names.append(nm)
            key[f"triplet{t:02d}"] = {"group": gi, "cands": ks}
            w.writerow([f"triplet{t:02d}"] + names + [""])
    with open(os.path.join(d, "key.json"), "w", encoding="utf-8") as f:
        json.dump(key, f, indent=1)
    with open(os.path.join(d, "agreement.py"), "w", encoding="utf-8") as f:
        f.write(ALPHA_SCRIPT)
    mats = ", ".join(st["taxonomy"]["material"]) + ", uncertain"
    with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
        f.write(f"""# Annotation: "{root}" reference set

Copy `items_template.csv` to `items_<your name>.csv` and fill in, for each image in `images/`:

- **is_root**: is this shoe "{root}" to you? `yes`, `no` or `unsure`.
- **material**: the material covering most of the upper: {mats}.
- **main_colour**: the upper's main colour, one of {', '.join(COLOURS)}.

Then copy `triplets_template.csv` to `triplets_<your name>.csv`: each row shows three
shoes from `triplets/`; write the one that differs most from the other two in
**details and proportions** (ignore colour): `a`, `b` or `c`.

Work alone, about 30-40 minutes. Do not look at `key.json`.
When everyone is done: `python agreement.py items_*.csv`.
""")
    return d


# ── background build ───────────────────────────────────────────────────
TASK = """Build the Your take reference set for the root "{root}" (admin plan
2026-12-17). Load the skill `reference-set-curation` first, then call
`curation_status("{root}")` and continue from where it stands. Work until the
set is committed, the budget stops you, or this run is nearly out of time;
another run continues from the saved state. Nothing is shown to any user."""

MAX_RUNS = 40


def job_sid(root):
    return f"refset_{root}"


def run_job(root, take=None):
    """The background job (runtime/jobs.py kind "refset"): Translator runs,
    one after another, until the state leaves "building". `take` waits for an
    agent slot and returns the turn file to release."""
    import agent as A
    st = load(root)
    if st["status"] in ("paused_budget",) and spent(st) < st["budget"]:
        st["status"] = "building"
    save(st)
    for i in range(MAX_RUNS):
        st = load(root)
        if st["status"] != "building":
            return {"status": st["status"], "runs": i}
        turn = take() if take else None
        try:
            A.run("translator", TASK.format(root=root), job_sid(root))
        finally:
            if turn:
                try:
                    os.unlink(turn)
                except OSError:
                    pass
    st = load(root)
    if st["status"] == "building":
        raise RuntimeError(f"not finished after {MAX_RUNS} Translator runs: {next_step(summary(st))}")
    return {"status": st["status"], "runs": MAX_RUNS}


def start(root):
    import jobs
    key = f"refset_{root}"
    stt = jobs.status(key)
    if stt.get("state") in jobs.LIVE:
        return {"job": key, "already_running": True}
    st = load(root)
    save(st)
    jobs.start("refset", key, root=root)
    return {"job": key, "already_running": False}


def state_brief(root):
    """For the Lead and the UI: is the root's Your take ready?"""
    live = os.path.exists(os.path.join(P.POLL, root, "manifest.json"))
    st = load(root) if os.path.exists(_state_path(root)) else None
    try:
        import jobs
        running = jobs.status(f"refset_{root}").get("state") in jobs.LIVE
    except Exception:
        running = False
    return {"ready": live, "reference_set": st["status"] if st else None,
            "building": running}


def roots_without_poll():
    with open(P.ONTOLOGY_CSV, encoding="utf-8-sig") as f:
        roots = list(dict.fromkeys(r["L1"] for r in csv.DictReader(f)))
    return [r for r in roots if not os.path.exists(os.path.join(P.POLL, r, "manifest.json"))]


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 2 and a[0] == "start":
        print(start(a[1]))
    elif len(a) == 2 and a[0] == "status":
        s = summary(load(a[1]))
        print(json.dumps(dict(s, next=next_step(s)), indent=1, ensure_ascii=False))
    elif len(a) == 3 and a[0] == "budget":
        st = load(a[1])
        st["budget"] = float(a[2])
        if st["status"] == "paused_budget":
            st["status"] = "building"
        log(st, "budget set by the admin", budget=st["budget"])
        save(st)
        print(f"budget US${st['budget']:.2f}; status {st['status']} (start it again with `start`)")
    elif len(a) == 2 and a[0] == "switch":
        st = load(a[1])
        if st["status"] != "ready_for_switch":
            raise SystemExit(f"status is {st['status']}, not ready_for_switch")
        install(a[1])
        mp = os.path.join(P.POLL, a[1], "manifest.json")
        with open(mp, encoding="utf-8") as f:
            m = json.load(f)
        for s_ in m["sets"]:
            s_["approved"] = {"by": "admin", "date": time.strftime("%Y-%m-%d")}
        with open(mp, "w", encoding="utf-8") as f:
            json.dump(m, f, indent=1, ensure_ascii=False)
        st["status"] = "live"
        log(st, "switched by the admin")
        save(st)
        print(f"{a[1]}: the reference set is live; the old poll is in {REPLACED}")
    elif len(a) == 2 and a[0] == "result":
        st = load(a[1])
        with open(os.path.join(root_dir(a[1]), "manifest.json"), encoding="utf-8") as f:
            write_result(st, json.load(f))
        print(os.path.join(root_dir(a[1]), "result.html"))
    else:
        print(__doc__)
