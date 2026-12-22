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
    both orders; gpt-4o-mini's position bias is averaged out of its answer
    probabilities (admin 2026-12-21, see ask_gpt_pair); a judge with no clear
    answer over the two orders makes the photo "unstable" -> out;
  * anchors are checked before use and chosen again when they turn out not to
    separate the photos (admin 2026-12-21: `reset_anchors`, at most
    MAX_ANCHOR_RESETS times); photos judged against an old anchor are judged again;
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
  * self-iteration (admin 2026-12-17, runtime/selfcheck.py): commit_set is
    refused until `self_review("refset", root)` passed on exactly the set
    being committed; soft checks relax one level at a time, only when stuck;
  * a Claude usage limit is waited out, never a stop (run_job);
  * the result is written beside the live poll (data/poll_v2/<root>/); a root
    with no poll goes live at once, one with a poll waits for the admin's
    `switch` (the old one is moved aside, never deleted).

DATA  data/poll_v2/<root>/
  state.json        progress, spending, anchors, taxonomy, every candidate's evidence
  set<k>/p1..p5.png the five of group k (poll.py's layout, so `switch` is a move)
  manifest.json     poll.py's manifest + generation, groups, anchors, evidence
  reference/g<k>/   up to REF_TARGET photos per group (the five shown + more, under the
                    group rules), for comparing 2D designs later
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
REF_TARGET = 10         # reference photos per group: a target, never required (admin
                        # 2026-12-18: was 20); chosen under the group rules, see reference_photos
REF_SITE_CAP = 4        # reference photos of a group from one site (the five's cap, 2 of 5, scaled)
BUDGET = 10.0           # US$ per root; the only thing that pauses the build
SECOND_COLOUR_MIN = 0.10
SOLE_BAND = 0.22        # lowest share of the shoe's height left out of the colour
CUT_LOW, CUT_HIGH = 0.35, 0.50   # proposed cut-height ratio bounds, calibrated from the pilot
JUDGE_GPT = "gpt-4o-mini"
JUDGE_CLAUDE = os.environ.get("KANSEI_JUDGE_CLAUDE", "sonnet")
PROMPT_VERSION = 1      # in every judge cache key
TYP_METHOD = 2          # how typicality is asked (2 = gpt's two orders averaged as
                        # log-odds, 2026-12-21); a photo judged the old way is asked again
GPT_MARGIN = 1.0        # |mean log-odds| below this: gpt has no clear answer (unstable)
ANCHOR_MIN_N = 30       # photos judged before the anchors themselves are questioned
ANCHOR_RANGE = (0.10, 0.90)   # share passing outside this: the borderline anchor does not
                        # separate the photos (provisional; retro, a good one: 0.44)
MAX_ANCHOR_RESETS = 3   # per root; then the admin is asked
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


class NoCredit(PermissionError):
    """The OpenAI account is out of credit: the admin has to add some."""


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


def _logit(p):
    p = min(max(float(p), 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def gpt_pair_outcome(p2_anchor_first, p2_cand_first):
    """gpt's outcome from its probability of answering "2" in each order.
    A preference for a position adds the same amount to the log-odds in both
    orders, so their mean, taken towards the candidate, no longer holds it
    (a paired comparison with an order effect, Davidson & Beaver 1977; asking
    a model judge in both orders and averaging, Wang et al. 2023, "Large
    language models are not fair evaluators"). -> (outcome, mean log-odds)"""
    m = (_logit(p2_anchor_first) - _logit(p2_cand_first)) / 2
    return ("unstable" if abs(m) < GPT_MARGIN else "cand" if m > 0 else "anchor"), round(m, 3)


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


def check_combos(combos, taxonomy, one_diff_pairs=0):
    """Problems with five proposed group combos, [] when they are fine.
    `one_diff_pairs`: how many pairs may differ in only ONE attribute (the
    self-review's relaxed level of group_difference; never zero attributes)."""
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
    close = []
    for a, b in itertools.combinations(combos, 2):
        d = differences(a, b)
        if d == 0:
            out.append(f"{label(a)} and {label(b)} are the same combo")
        elif d < MIN_DIFF:
            close.append(f"{label(a)} and {label(b)} differ in {d} attribute(s); need {MIN_DIFF}")
    if len(close) > one_diff_pairs:
        out += close
    return out


def close_pairs(combos):
    """Index pairs of groups differing in fewer than MIN_DIFF attributes."""
    return [(i, j) for (i, a), (j, b) in itertools.combinations(enumerate(combos), 2)
            if differences(a, b) < MIN_DIFF]


def host(c):
    u = c.get("url") or ""
    return re.sub(r"^www\.", "", u.split("/")[2]) if "//" in u else ""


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


def best_subset(emb, lines, k=PER_GROUP, exhaustive_max=24, sites=None, site_cap=None,
                clash=()):
    """Indices of k items with the highest Vendi score, never two of one
    model line or a pair in `clash` (and, with `sites` and `site_cap`, at most
    site_cap from one site). Exhaustive up to `exhaustive_max` items, greedy above."""
    n = len(emb)

    def ok(idx):
        if len({lines[i] for i in idx if lines[i]}) != sum(1 for i in idx if lines[i]):
            return False
        if clash and any(frozenset(p) in clash for p in itertools.combinations(idx, 2)):
            return False
        if sites and site_cap:
            return max(Counter(sites[i] for i in idx).values()) <= site_cap
        return True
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
            and (c.get("view") or {}).get("verdict") == "pass"
            and f["colour"] in COLOURS and f["cut"] in CUTS
            and f["shape"] in taxonomy["shape"] and f["material"] in taxonomy["material"])


def members(st, combo):
    return [k for k, c in st["cands"].items()
            if groupable(c, st["taxonomy"]) and final_attr(c) == {
                "colour": combo["colour"], "cut": combo["cut"],
                "shape": combo["shape"], "material": combo["material"]}]


def usable(st, combo):
    """Members the self-review has not asked to keep out (pick_diverse exclude)."""
    ex = set(combo.get("excluded") or [])
    return [k for k in members(st, combo) if k not in ex]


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


def _no_credit(st):
    """Not a photo's fault: nothing is counted against it. The job sees the
    flag, waits until the account answers again and goes on (2026-12-21: 321
    of sporty's photos were thrown away as "vlm_failed" while it was empty)."""
    with _LOCK:
        if not st.get("no_credit"):
            st["no_credit"] = {"time": time.strftime("%Y-%m-%d %H:%M:%S")}
            log(st, "the OpenAI account is out of credit")
            try:
                save(st)        # the job must see the flag even if the tool does not save
            except RuntimeError:
                pass            # another thread was writing; that tool saves at its end
    raise NoCredit("the OpenAI account is out of credit: end this run now with a short note; the "
                   "job waits until the admin adds credit and then goes on (nothing was counted "
                   "against any photo; the web supply is NOT the problem)")


def _gpt_call(st, **kw):
    import llm
    try:
        return _openai().chat.completions.create(model=JUDGE_GPT, temperature=0, **kw)
    except Exception as e:
        if llm.out_of_credit(e):
            _no_credit(st)
        raise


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
    r = _gpt_call(st, max_tokens=max_tokens, messages=[{"role": "user", "content": content}])
    u = r.usage
    with _LOCK:
        st["spent"]["openai"] = round(st["spent"]["openai"] + u.prompt_tokens * GPT_PRICE[0]
                                      + u.completion_tokens * GPT_PRICE[1], 6)
    ans = _json(r.choices[0].message.content)
    _store(key, {"answer": ans})
    return ans


def ask_gpt_pair(st, prompt, images):
    """gpt-4o-mini's choice between two photos, with its probability of "2".

    Why not its plain answer: on 2026-12-21 every one of its contradictions
    was a position, never a shoe -- 77 of 132 "fashionable" photos were
    "always the second", 22 of 46 "minimal" ones "always the first". Tried on
    120 photos: rewording, evidence before the choice and higher detail left
    it 58-69% consistent; averaging the two orders' log-odds gave a clear
    answer on 94%, and the same side on 87% when both photos were mirrored."""
    jp = [_jpeg(p) for p in images]
    key = _key("gpt-pair", JUDGE_GPT, PROMPT_VERSION, prompt, *jp)
    hit = _cached(key)
    if hit is not None:
        return hit["answer"]
    check_budget(st)
    content = [{"type": "text", "text": prompt}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,"
                                            + base64.b64encode(b).decode(), "detail": "high"}}
        for b in jp]
    r = _gpt_call(st, max_tokens=200, logprobs=True, top_logprobs=10,
                  messages=[{"role": "user", "content": content}])
    with _LOCK:
        st["spent"]["openai"] = round(st["spent"]["openai"] + r.usage.prompt_tokens * GPT_PRICE[0]
                                      + r.usage.completion_tokens * GPT_PRICE[1], 6)
    ans = _json(r.choices[0].message.content)
    ans["p2"] = _p_second([(t.token, [(x.token, x.logprob) for x in t.top_logprobs])
                           for t in r.choices[0].logprobs.content])
    _store(key, {"answer": ans})
    return ans


def _p_second(tokens):
    """P("2") against "1" at the token that answers "more"."""
    text = ""
    for tok, top in tokens:
        if re.search(r'"more"\s*:\s*$', text) and tok.strip() in ("1", "2"):
            p = {"1": 0.0, "2": 0.0}
            for t, lp in top:
                if t.strip() in p:
                    p[t.strip()] += math.exp(lp)
            return round(p["2"] / (p["1"] + p["2"]), 6)
        text += tok
    raise ValueError("no answer token in gpt's reply")


def ask_claude(st, prompt, images):
    """Claude through the Pro login (runtime/llm.py), cached; counted, not billed."""
    import llm
    jp = [_jpeg(p) for p in images]
    key = _key("claude", JUDGE_CLAUDE, PROMPT_VERSION, prompt, *jp)
    hit = _cached(key)
    if hit is not None:
        return hit["answer"]
    try:
        text = llm.ask(prompt, model=JUDGE_CLAUDE, images=[(b, "image/jpeg") for b in jp],
                       system="You are a careful visual judge of sneaker photos. Answer only "
                              "from what you see. Reply with JSON only.")
    except llm.UsageLimit as e:
        # not the photo's fault: nothing is counted against it (admin 2026-12-17:
        # wait for the reset). The job sees the flag and waits before the next run.
        with _LOCK:
            st["usage_limit"] = {"time": time.strftime("%Y-%m-%d %H:%M:%S"),
                                 "resets_at": e.resets_at, "by": "claude judge"}
            log(st, "Claude usage limit", resets_at=e.resets_at)
        raise llm.UsageLimit("the Claude usage limit is reached: end this run now with a short "
                             "note; the job waits for the reset and starts the next run "
                             "(nothing was counted against any photo)", e.resets_at) from None
    with _LOCK:
        st["spent"]["claude_calls"] += 1
    ans = _json(text)
    _store(key, {"answer": ans})
    return ans


def both(st, prompt_gpt, prompt_claude, images, detail="low", pair=False):
    """The same question to both judges, in parallel: {"gpt": ..., "claude": ...}.
    A failed call is returned as {"error": ...}, never guessed."""
    def g():
        try:
            return (ask_gpt_pair(st, prompt_gpt, images) if pair
                    else ask_gpt(st, prompt_gpt, images, detail))
        except (BudgetReached, NoCredit):
            raise
        except Exception as e:
            return {"error": f"{type(e).__name__}: {str(e)[:160]}"}

    def c():
        import llm
        try:
            return ask_claude(st, prompt_claude, images)
        except llm.UsageLimit:
            raise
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


# ── fit to show (admin 2026-12-22) ─────────────────────────────────────
# Every photo shown is a real product photo of a real shoe in its group's
# colour. Finished sets still had: a Dreamstime "stock illustration" and a
# magnific (Freepik) stock photo, an eBay photo of a worn pair on a messy floor,
# a "White" New Balance 530 in the grey group, navy shoes in the black groups,
# a cut-out with leftover background bits under the sole. The measured colour
# and the vetting gates let these through. Now: stock sites and stock titles
# and second-hand marketplaces are refused without a call; then both judges
# look at each photo to be shown, and a split is argued out. Tried on the 100
# shown photos of four roots: argued-out "no"s were all real faults (cut-outs
# eaten away, navy in a black group, a brown shoe in a black one, shoe boxes);
# the two splits still open were both a judge wrong (dirt that is not there, a
# white Green Flash called green), so a split that stays open is shown -- one
# judge alone is no gate. The eBay photo of a worn pair got past both judges:
# the marketplace rule catches it.
STOCK_HOSTS = ("dreamstime.", "magnific.", "freepik.", "shutterstock.", "istockphoto.",
               "gettyimages.", "alamy.", "depositphotos.", "123rf.", "stock.adobe.",
               "adobestock.", "vecteezy.", "pngtree.", "canstockphoto.", "bigstockphoto.",
               "pixabay.", "pexels.", "unsplash.", "stocksy.", "pond5.", "rawpixel.",
               "pngwing.", "pngegg.", "cleanpng.", "kindpng.", "pngimg.", "pngitem.")
USED_HOSTS = ("ebayimg.", "ebay.", "poshmark.", "mercari.", "depop.", "grailed.", "vinted.",
              "carousell.", "craigslist.", "kijiji.", "offerup.")
STOCK_TITLE = re.compile(r"\b(stock (photo|image|illustration|vector)|royalty[- ]free|"
                         r"isolated on (a )?white|clipping path|vector illustration|3d render(ing)?|"
                         r"illustration of|ai[- ]generated)\b", re.I)

FIT_PROMPT = """One sneaker photo, to be shown to shoppers as an example of a {colour} shoe.
Answer each from what you see:
1. real: true if it is a real photograph of a real shoe; false for an
   illustration, drawing, 3D render, AI-made image, or a photo with a
   watermark or stock-photo text over it.
2. product: true if it is a clean product photo (shop or brand style); false
   if the shoe looks worn, dirty or second-hand, or lies on a floor, a bed or
   another messy background.
3. cutout: true if the shoe is cleanly cut out; false if pieces of the
   background or other objects are left around it, or parts of the shoe are
   missing or cut away.
4. colour: the main colour of the upper, one of {colours}.
Reply with JSON only: {{"real": true/false, "product": true/false, "cutout": true/false,
 "colour": "<one of the colours>", "reason": "<at most 15 words>"}}"""


def stock_reason(c):
    """Why a candidate is a stock image, from its site or title; '' when not."""
    h = host(c)
    if any(s in h for s in STOCK_HOSTS):
        return f"stock site {h}"
    if any(s in h for s in USED_HOSTS):
        return f"second-hand marketplace {h}"
    m = STOCK_TITLE.search(str(c.get("title") or ""))
    return f"stock title: {m.group(0)}" if m else ""


def fit_to_show(st, key, colour):
    """Is photo `key` fit to be shown as a `colour` shoe? Both judges, once
    per photo and colour, kept in the state with their reasons."""
    c = st["cands"][key]
    kept = st.setdefault("fit", {})
    if f"{key}|{colour}" in kept:
        return kept[f"{key}|{colour}"]["ok"]
    why0 = stock_reason(c)
    if why0:
        kept[f"{key}|{colour}"] = {"ok": False, "by": "rule", "why": why0}
        return False
    p = FIT_PROMPT.format(colour=colour, colours=", ".join(COLOURS))
    img = [_asset(c)]
    ans = both(st, p, p, img, detail="high")
    if any("error" in ans[j] for j in ans):
        raise RuntimeError(f"no answer whether {key} is fit to show: "
                           f"{ {j: ans[j].get('error') for j in ans} }; try again")

    def ok_(a):
        return (a.get("real") is True and a.get("product") is True and a.get("cutout") is True
                and str(a.get("colour", "")).strip().lower() == colour)
    word = lambda x: "yes" if x else "no"
    pos = {j: word(ok_(ans[j])) for j in ans}
    why = {j: "; ".join(f"{f}={ans[j].get(f)}" for f in ("real", "product", "cutout", "colour"))
           + " -- " + str(ans[j].get("reason", ""))[:120] for j in ans}
    first, rounds = dict(pos), 0
    q = (f"Is this photo fit to be shown to shoppers as a {colour} sneaker: a real, clean "
         f"product photo (no illustration, render, watermark or stock text; not worn or on a "
         f"messy background), cleanly cut out, with a {colour} upper?")
    while pos["gpt"] != pos["claude"] and rounds < MAX_DEBATE:
        rounds += 1
        pr = {j: DEBATE_PROMPT.format(question=q, mine=pos[j], my_reason=why[j], theirs=pos[o],
                                      their_reason=why[o], fmt='"yes" or "no"')
              for j, o in (("gpt", "claude"), ("claude", "gpt"))}
        res = both(st, pr["gpt"], pr["claude"], img, detail="high")
        for j in ("gpt", "claude"):
            if "error" in res[j]:
                raise RuntimeError(f"{j} did not answer: {res[j]['error']}; try again")
            new = dict(res[j], answer=str(res[j].get("answer", "")).strip().lower())
            if new["answer"] not in ("yes", "no"):
                new["answer"] = pos[j]
            pos[j] = debate_step(pos[j], new)[0]
            why[j] = str(res[j].get("reason", ""))[:160]
    ok = "yes" in pos.values()
    kept[f"{key}|{colour}"] = {"ok": ok, "by": "judges", "first": first, "last": pos,
                               "rounds": rounds, "why": why}
    return ok


def unfit(st, keys, colour):
    """The photos among `keys` not fit to be shown as `colour`."""
    with ThreadPoolExecutor(5) as ex:
        out = list(ex.map(lambda k: fit_to_show(st, k, colour), keys))
    return [k for k, ok in zip(keys, out) if not ok]


# ── same model (admin 2026-12-21) ──────────────────────────────────────
# A group shows five different shoes. The titles alone let four pairs through:
# a New Balance 550 whose title names no brand, two Common Projects Achilles,
# one Rare Rabbit suede shoe from two pages, one Lugz slip-on twice with the
# same title -- a list of model names never knows them all. So both judges also
# look at every pair. Tried on 60 pairs of two finished sets: Claude named the
# four and nothing else, gpt-4o-mini three of them and three look-alikes; a
# split is argued out like any other, and one that stays split counts as the
# same model, because a repeated shoe costs more than a look-alike left out.
SAME_PROMPT = """Two sneaker photos and the titles of the pages they come from.
Title 1: {a}
Title 2: {b}
Are both photos of the SAME shoe model? The same model in another colour,
size, season or edition, or photographed from another angle, counts as the
same; so does a variant of one model line (a "Lux", "Premium" or "Vintage"
version, with or without perforations, stripes or a logo). Compare the sole, the panels, the seams, the openings and the small
details in the photos; the titles are a hint and may be wrong or too general.
Two shoes that are only similar are not the same model.
Reply with JSON only: {{"same": true or false, "reason": "<at most 15 words>"}}"""


def same_model(st, a, b):
    """Do photos a and b show one shoe model? Asked once per pair, kept in
    the state with both judges' reasons."""
    a, b = sorted((a, b))
    kept = st.setdefault("same_model", {})
    if f"{a}|{b}" in kept:
        return kept[f"{a}|{b}"]["same"]
    ca, cb = st["cands"][a], st["cands"][b]
    if ca.get("line") and ca.get("line") == cb.get("line"):
        return True
    p = SAME_PROMPT.format(a=str(ca.get("title", ""))[:100], b=str(cb.get("title", ""))[:100])
    imgs = [_asset(ca), _asset(cb)]
    ans = both(st, p, p, imgs)
    pos = {j: ans[j].get("same") for j in ("gpt", "claude")}
    if not all(isinstance(x, bool) for x in pos.values()):
        raise RuntimeError(f"no answer whether {a} and {b} are one model: "
                           f"{ {j: ans[j].get('error', ans[j]) for j in ans} }; try again")
    word = lambda x: "yes" if x else "no"
    pos = {j: word(x) for j, x in pos.items()}
    why = {j: str(ans[j].get("reason", ""))[:160] for j in pos}
    first, rounds = dict(pos), 0
    q = p.split("Reply with JSON")[0].strip()
    while pos["gpt"] != pos["claude"] and rounds < MAX_DEBATE:
        rounds += 1
        pr = {j: DEBATE_PROMPT.format(question=q, mine=pos[j], my_reason=why[j], theirs=pos[o],
                                      their_reason=why[o], fmt='"yes" or "no"')
              for j, o in (("gpt", "claude"), ("claude", "gpt"))}
        res = both(st, pr["gpt"], pr["claude"], imgs)
        for j in ("gpt", "claude"):
            if "error" in res[j]:
                raise RuntimeError(f"{j} did not answer: {res[j]['error']}; try again")
            new = dict(res[j], answer=str(res[j].get("answer", "")).strip().lower())
            if new["answer"] not in ("yes", "no"):
                new["answer"] = pos[j]
            pos[j] = debate_step(pos[j], new)[0]
            why[j] = str(res[j].get("reason", ""))[:160]
    same = "yes" in pos.values()
    kept[f"{a}|{b}"] = {"same": same, "first": first, "last": pos, "rounds": rounds, "why": why}
    return same


def repeats(st, keys):
    """The pairs among `keys` that show one model."""
    pairs = list(itertools.combinations(keys, 2))
    with ThreadPoolExecutor(5) as ex:
        out = list(ex.map(lambda p: same_model(st, *p), pairs))
    return [p for p, same in zip(pairs, out) if same]


def pick_five(st, keys, emb, site_cap, colour=None):
    """best_subset, then both judges look at the five: a photo not fit to show
    (`fit_to_show`, with `colour`) is left out, and two of one model may not
    stand together, so it picks again until neither happens.
    -> (keys or None, vendi)."""
    if colour:
        bad = {k for k in keys if (st.get("fit") or {}).get(f"{k}|{colour}", {}).get("ok") is False
               or stock_reason(st["cands"][k])}
        ix = [i for i, k in enumerate(keys) if k not in bad]
        keys, emb = [keys[i] for i in ix], [emb[i] for i in ix]
    lines = [st["cands"][k].get("line") for k in keys]
    sites = [host(st["cands"][k]) for k in keys]
    at = {k: i for i, k in enumerate(keys)}
    clash = {frozenset((at[a], at[b])) for a, b in itertools.combinations(keys, 2)
             if (st.get("same_model") or {}).get("|".join(sorted((a, b))), {}).get("same")}
    while True:
        idx, score = best_subset(emb, lines, sites=sites, site_cap=site_cap, clash=clash)
        if not idx:
            return None, -1
        if colour:
            out = unfit(st, [keys[i] for i in idx], colour)
            if out:
                return pick_five(st, [k for k in keys if k not in out],
                                 [emb[i] for i, k in enumerate(keys) if k not in out], site_cap, colour)
        new = repeats(st, [keys[i] for i in idx])
        if not new:
            return [keys[i] for i in idx], score
        clash |= {frozenset((at[a], at[b])) for a, b in new}


# ── side view (admin 2026-12-18) ───────────────────────────────────────
# Every Your-take photo must show the WHOLE shoe with the side of its upper
# clearly visible: the upper's side carries most of what the user reacts to
# (overlays, stripes, panels, materials); a heel-on photo or a close-up leaves
# the user unable to tell what the photo is for. Two cases got through on
# 2026-12-18 (a heel-on Mexico 66 that the vetting model called "lateral", a
# cropped Reebok Classic Leather it called "near"), because the vetting asked
# one model for one view label among ten questions. Now: a measure first, then
# both judges on one focused question, the debate rule for splits.
VIEW_MIN_ASPECT = 0.75  # cut-out width / height. Of the 274 retro photos, all 16
                        # measured in (0, 0.75) were top-down, toe-on or heel-on;
                        # side and three-quarter views, high-tops included, were
                        # >= 0.75 (a high-top side view measured about 1.0)
VIEW_OK = ("side", "three_quarter")
VIEW_PROMPT = """The photo shows a sneaker. Answer only from what you see.
1. view: the camera angle, one of
   "side"           the side of the shoe faces the camera squarely
   "three_quarter"  turned at an angle, the side of the upper still clearly
                    visible from toe to heel
   "front"          looking at the toe; the side is hidden or strongly foreshortened
   "back"           looking at the heel
   "top"            looking down onto the laces or into the opening
   "bottom"         the outsole
   "detail"         a close-up of part of the shoe
2. whole: true only if the WHOLE shoe -- toe, heel, sole and collar -- lies
   inside the photo; false if the photo's edge cuts any part off.
3. side_visible: true only if the side of the upper (the panel between toe and
   heel where overlays, stripes and stitching sit) is clearly visible along
   its length.
Reply with JSON only: {"view": "...", "whole": true or false,
 "side_visible": true or false, "reason": "<at most 15 words>"}"""


def view_ok(ans):
    """One judge's answer -> True (a whole, clear side view), False, or None
    (no usable answer)."""
    if not isinstance(ans, dict) or "error" in ans or "view" not in ans:
        return None
    return (str(ans.get("view", "")).strip().lower() in VIEW_OK
            and ans.get("whole") is True and ans.get("side_visible") is True)


def outline_aspect(c):
    """Width / height of the cut-out shoe, measured once (prune.py) and kept."""
    m = c.setdefault("measure", {})
    if "aspect" not in m:
        from prune import prune
        with open(_asset(c), "rb") as f:
            _png, info = prune(f.read(), background_uniform=True, expect_shoes=1)
        m["aspect"] = float(info.get("outline_aspect") or 0)
    return m["aspect"]


def judge_view(st, key):
    """The side-view check for one photo: the measure, then both judges.
    -> "pass", "fail", "split" (debated later) or "error" (asked again later)."""
    c = st["cands"][key]
    a = outline_aspect(c)
    if 0 < a < VIEW_MIN_ASPECT:
        c["view"] = {"verdict": "fail", "by": "measure", "aspect": a}
        return "fail"
    ans = both(st, VIEW_PROMPT, VIEW_PROMPT, [_asset(c)], detail="high")
    ok = {j: view_ok(ans[j]) for j in ans}
    if None in ok.values():
        c["view"] = {"verdict": "error", "answers": ans, "aspect": a}
        return "error"
    v = "pass" if all(ok.values()) else "fail" if not any(ok.values()) else "split"
    c["view"] = {"verdict": v, "by": "judges", "answers": ans, "ok": ok, "aspect": a}
    return v


def views_pending(st):
    """Judged photos that could still be grouped but have no side-view verdict
    (judged before the check existed, or a failed call)."""
    return [k for k, c in st["cands"].items()
            if c.get("judged") and c["typ"].get("verdict") in ("pass", "split")
            and (c.get("view") or {}).get("verdict") in (None, "error")]


def _bullets(d):
    return "\n".join(f'   "{k}": {v}' for k, v in d.items())


def _asset(c):
    return os.path.join(P.ASSETS, c["asset"])


def anchor_paths(st):
    return {k: _asset(st["cands"][v]) if v in st["cands"] else os.path.join(P.ASSETS, v)
            for k, v in st["anchors"].items() if k in ANCHOR_KINDS}


def compare(st, x, y):
    """Which photo is more <root>, x or y? Both judges, both orders.
    -> {"answers", "outcome": {judge: "cand" (= y) | "anchor" (= x) |
    "unstable" | "error"}, "gpt_score": gpt's mean log-odds towards y}"""
    pair = PAIR_PROMPT.format(root=st["root"])
    a = both(st, pair, pair, [x, y], pair=True)
    b = both(st, pair, pair, [y, x], pair=True)
    out, score = {}, None
    try:
        out["gpt"], score = gpt_pair_outcome(a["gpt"]["p2"], b["gpt"]["p2"])
    except (KeyError, TypeError, ValueError):
        out["gpt"] = "error"
    try:
        out["claude"] = pair_outcome(int(a["claude"]["more"]), int(b["claude"]["more"]))
    except (KeyError, TypeError, ValueError):
        out["claude"] = "error"
    return {"answers": {"anchor_first": a, "cand_first": b}, "outcome": out, "gpt_score": score}


def judge_typicality(st, key):
    """One photo against the borderline anchor -> its `typ` record."""
    typ = compare(st, anchor_paths(st)["borderline"], _asset(st["cands"][key]))
    out = typ["outcome"]
    typ["verdict"] = ("error" if "error" in out.values()
                      else typicality_verdict(out["gpt"], out["claude"]))
    typ.update(method=TYP_METHOD, anchor=st["anchors"]["borderline"])
    return typ


def typ_pending(st):
    """Judged photos whose typicality is out of date: asked the old way, or
    against a borderline anchor that has been replaced."""
    if not st.get("anchors"):
        return []
    now = (TYP_METHOD, st["anchors"]["borderline"])
    return [k for k, c in st["cands"].items()
            if c.get("judged") and not c.get("anchor")
            and c["typ"].get("verdict") in ("pass", "fail", "unstable", "split", "split_dropped")
            and (c["typ"].get("method"), c["typ"].get("anchor")) != now]


def rejudge_typicality(st, key):
    """Typicality again; shape, material, cut and view stay (they do not depend
    on the anchor). The old verdict and its debate are kept in typ_history.
    Claude's answers to the same pair come from the cache."""
    c = st["cands"][key]
    typ = judge_typicality(st, key)
    if typ["verdict"] == "error":
        c["typ_errors"] = c.get("typ_errors", 0) + 1
        if c["typ_errors"] < 2:
            return "error"                      # asked again on the next judge call
    old = {f: c["typ"].get(f) for f in ("verdict", "outcome", "method", "anchor")}
    old["debate"] = (c.get("debates") or {}).pop("typicality", None)
    c.setdefault("typ_history", []).append(old)
    c["typ"] = typ
    return typ["verdict"]


def pass_rate(st):
    """(photos judged against the present anchors, share that passed)."""
    if not st.get("anchors"):
        return 0, None
    stale = set(typ_pending(st))
    v = [c["typ"]["verdict"] for k, c in st["cands"].items()
         if c.get("judged") and k not in stale and not c.get("anchor")
         and c["typ"].get("verdict") not in ("view_fail", "error", None)]
    return len(v), (round(v.count("pass") / len(v), 3) if v else None)


def judge_one(st, key):
    """Typicality (both judges x both orders against the borderline anchor)
    and attributes (both judges, with the three anchors shown) for one
    candidate. Writes its evidence into the state."""
    c = st["cands"][key]
    root = st["root"]
    v = judge_view(st, key)
    if v == "error":
        return                          # asked again on the next judge call
    if v == "fail":                     # not a whole side view: never groupable,
        c.update(typ={"verdict": "view_fail", "outcome": {}, "answers": {}},  # so the
                 attr={"answers": {}}, judged=True)                           # rest is not asked
        return
    an = anchor_paths(st)
    cand = _asset(c)
    typ = judge_typicality(st, key)
    tax = st["taxonomy"]
    ap = ATTR_PROMPT.format(root=root, shapes=_bullets(tax["shape"]),
                            materials=_bullets(tax["material"]))
    at = both(st, ap, ap, [an["strong"], an["borderline"], an["not"], cand], detail="high")
    errs = [j for j in ("gpt", "claude") if "error" in (at[j] or {"error": 1})]
    if typ["verdict"] == "error" or errs:
        # a failed call says nothing about the photo: judged again next time,
        # twice at most
        c["errors"] = c.get("errors", 0) + 1
        c["last_error"] = str([x for x in (*typ["answers"].values(), at) for v in x.values()
                               if "error" in (v or {})])[:300]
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
    if topic == "view":
        imgs = [_asset(c)]
        q = (VIEW_PROMPT.split("Reply with JSON")[0].strip() + "\n\nThe question now: is this a "
             "whole shoe with the side of its upper clearly visible (view side or three_quarter, "
             "whole true, side_visible true)?")
        fmt = '"yes" or "no"'
        ans = c["view"]["answers"]
        pos = {j: "yes" if c["view"]["ok"][j] else "no" for j in ("gpt", "claude")}
        why = {j: str(ans[j].get("reason", ""))[:160] for j in ("gpt", "claude")}
    elif topic == "typicality":
        imgs = [an["borderline"], _asset(c)]
        q = PAIR_PROMPT.format(root=root).split("Reply with JSON")[0].strip()
        fmt = "1 or 2"
        ans = c["typ"]["answers"]["anchor_first"]
        # each judge's outcome over both orders, not its answer in this one
        pos = {j: 2 if c["typ"]["outcome"][j] == "cand" else 1 for j in ("gpt", "claude")}
        why = {j: ans[j].get("reason", "") if int(ans[j].get("more", 0)) == pos[j]
               else "my answer over both photo orders" for j in ("gpt", "claude")}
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
        if (c.get("view") or {}).get("verdict") == "split" and "view" not in done:
            out.append((k, "view"))
        if c["typ"].get("verdict") == "split" and "typicality" not in done:
            out.append((k, "typicality"))
        for f in (c["attr"].get("split") or []):
            if f not in done:
                out.append((k, f))
    return out


def settle(st, key, topic, agreed):
    c = st["cands"][key]
    if topic == "view":                 # still split after the debate: out (a hard rule)
        c["view"]["verdict"] = "pass" if agreed == "yes" else "fail"
    elif topic == "typicality":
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
    import llm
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
    # a failed call says nothing about the photo: it is not paid, and the photo
    # is vetted again on the next call (three times at most)
    failed = [str(v.get("reason") or "").startswith("vlm_failed") for v in res]
    broke = any(f and llm.out_of_credit(v["reason"]) for f, v in zip(failed, res))
    st["spent"]["vetting"] = round(st["spent"]["vetting"]
                                   + max(0, new_calls - sum(failed)) * VET_PRICE, 4)
    hashes = [(c.get("phash"), c["url"]) for c in st["cands"].values() if c.get("phash")]
    why, added = Counter(), 0
    for c, v, bad in zip(todo, res, failed):
        if bad:
            if not llm.out_of_credit(v["reason"]):
                c["vet_errors"] = c.get("vet_errors", 0) + 1
            if c.get("vet_errors", 0) < 3:
                why["vlm_failed (asked again)"] += 1
                continue
        v = {k: x for k, x in v.items() if k != "bytes"}
        reason = None
        if stock_reason(c):
            reason = "stock image"
        elif not v.get("accept"):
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
                          "measure": dict(measure_image(os.path.join(P.ASSETS, v["asset"])),
                                          **({"aspect": float((v.get("prune") or {})["outline_aspect"])}
                                             if (v.get("prune") or {}).get("outline_aspect") else {}))}
        hashes.append((v.get("phash"), c["url"]))
        added += 1
    pools.save(pid, pl)
    if broke:
        _no_credit(st)
    return {"vetted_now": len(todo), "added": added, "why_not": dict(why),
            "left_in_pool": sum(1 for c in pl["cands"] if c.get("reachable") and not c.get("refset"))}


def reopen_failed_calls(st):
    """Put back every photo dropped because a vision call failed, not because
    of what it shows (before 2026-12-21 such a photo was gone for good).
    -> {"to_vet": n, "to_judge": n}"""
    import pools
    n = 0
    for pid in st["pools"]:
        try:
            pl = pools.load(pid)
        except OSError:
            continue
        lost = [c for c in pl["cands"] if c.get("refset") == "vlm_failed"]
        for c in lost:
            c.pop("refset")
            c.pop("vet_errors", None)
        if lost:
            pools.save(pid, pl)
            n += len(lost)
    again = [c for c in st["cands"].values() if (c.get("typ") or {}).get("verdict") == "error"]
    for c in again:
        for f in ("typ", "attr", "judged", "errors", "last_error"):
            c.pop(f, None)
    for c in st["cands"].values():
        if (c.get("view") or {}).get("verdict") == "error":
            c.pop("view")
    if n or again:
        log(st, "photos lost to failed calls are open again", to_vet=n, to_judge=len(again))
    if n:
        selfcheck.add_lesson(st, f"{n} photos of the earlier pools were lost to failed vision calls "
                                 "(vlm_failed), not to the photos or the web; they are open again: "
                                 "vet_and_measure those pools (`pools_to_vet`) before you search for "
                                 "more, and do not trust notes that the supply is used up.")
    return {"to_vet": n, "to_judge": len(again)}


# ── anchors ────────────────────────────────────────────────────────────
ANCHOR_PROMPT = """Numbered sneaker photos (the number is in each tile's corner).
For "{root}" as an everyday shopper means it, pick 2 numbers for each:
  "strong":     clearly, typically "{root}"
  "borderline": only just "{root}" -- the weakest you would still call "{root}"
  "not":        not "{root}"
Judge only what you see, never a brand or product name.{limits}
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


def _anchor_record(st):
    """The kinds already agreed, each fixed for good (plan step 2: one per
    kind, fixed once decided). Before 2026-12-17 an attempt was kept only
    when all three kinds agreed on one sheet, so agreements were thrown away;
    the first time this runs, the judges' earlier agreements on this root's
    own photos are taken from anchor_talk (no new calls). Another root's
    photo cannot be traced from those records, so such a kind is asked again."""
    if "anchor_partial" in st:
        return st["anchor_partial"]
    part = {}
    for rec in st.get("anchor_talk", []):
        picks = (rec["talk"][-1].get("picks") or {}) if rec.get("talk") else {}
        g, c = picks.get("gpt", {}), picks.get("claude", {})
        used = {v["ref"] for v in part.values()}
        for k in ANCHOR_KINDS:
            v = g.get(k)
            if k in part or not v or v != c.get(k) or not 1 <= v <= len(rec["items"]):
                continue
            t, ref = rec["items"][v - 1]
            if t == "cand" and ref in st["cands"] and ref not in used:
                part[k] = {"type": "cand", "ref": ref, "attempt": rec["attempt"], "replayed": True}
                used.add(ref)
    st["anchor_partial"] = part
    if part:
        log(st, "anchors kept from earlier agreements", kinds=sorted(part))
    return part


def anchor_faults(st, part):
    """Do the three anchors stand in order? Asked the way every photo is judged
    later (compare), because "fashionable" (2026-12-21) got a borderline anchor
    that beat nearly every photo and the build stood still: 6 of 143 passed.
      strong > borderline      both judges
      borderline > not         one judge at least, and neither the reverse
      the new borderline is weaker (stronger) than the one it replaces, both
      judges, after a reset for being too strict (too lenient)
    -> [{"why", "drop": kinds to choose again, "ban": the photo not to use}]"""
    path = {k: v["path"] if v.get("path") else _asset(st["cands"][v["ref"]]) for k, v in part.items()}
    out = []

    def ask(lo, hi):
        r = compare(st, lo, hi)["outcome"]
        if "error" in r.values():
            raise RuntimeError(f"a judge call failed while checking the anchors: {r}; call again")
        return r
    b = ask(path["borderline"], path["strong"])
    if list(b.values()) != ["cand", "cand"]:
        out.append({"why": f"strong does not beat borderline for both judges {b}",
                    "drop": ["strong", "borderline"], "ban": part["borderline"]["ref"]})
    n = ask(path["not"], path["borderline"])
    if "anchor" in n.values() or "cand" not in n.values():
        out.append({"why": f"borderline does not beat not {n}",
                    "drop": ["not"], "ban": part["not"]["ref"]})
    last = (st.get("anchor_resets") or [None])[-1]
    if last and last["direction"] in ("too strict", "too lenient") and os.path.exists(last["old_path"]):
        lo, hi = ((path["borderline"], last["old_path"]) if last["direction"] == "too strict"
                  else (last["old_path"], path["borderline"]))
        r = ask(lo, hi)
        if list(r.values()) != ["cand", "cand"]:
            out.append({"why": f"the new borderline is not on the needed side of the old one "
                               f"({last['direction']}) {r}",
                        "drop": ["borderline"], "ban": part["borderline"]["ref"]})
    return out


def reset_anchors(st, reason):
    """The borderline anchor does not separate the photos: choose another. The
    agent decides to; this checks the evidence for it (admin 2026-12-21: the
    build iterates by itself). Two kinds of evidence: the anchors do not stand
    in order (anchor_faults; anchors chosen before that check existed are
    checked here -- of four roots it refused exactly the two whose builds were
    failing), or nearly no / nearly every photo passes. The kinds not at fault
    stay; every photo keeps its other verdicts and is compared again."""
    if not st.get("anchors"):
        raise PermissionError("no anchors are fixed: choose_anchors")
    if not str(reason or "").strip():
        raise ValueError("give a reason: what you saw")
    an = st["anchors"]
    paths = anchor_paths(st)
    done = st.setdefault("anchor_resets", [])
    if len(done) >= MAX_ANCHOR_RESETS:
        raise PermissionError(f"the anchors were reset {len(done)} times already: request_approval, "
                              "saying what the photos and the anchors look like")
    if not st.get("anchors_checked"):
        now = {k: {"type": "cand" if an[k] in st["cands"] else "other",
                   "ref": an[k] if an[k] in st["cands"] else an.get(k + "_source", an[k]),
                   "path": paths[k]} for k in ANCHOR_KINDS}
        faults = anchor_faults(st, now)
        st["anchors_checked"] = True
        foreign = [k for k in ("strong", "borderline") if an[k] not in st["cands"]]
        if foreign and not faults:      # chosen before the own-photo rule (classic, 2026-12-21)
            return _reopen_anchors(st, set(foreign), [now[k]["ref"] for k in foreign], reason,
                                   "another root's photo",
                                   why=[f"{k} is another root's photo" for k in foreign])
        if faults:
            drop = {k for f in faults for k in f["drop"]}
            return _reopen_anchors(st, drop, [f["ban"] for f in faults], reason,
                                   "too strict" if "borderline" in drop else "not in order",
                                   why=[f["why"] for f in faults])
        log(st, "anchors checked: in order")
    if typ_pending(st):
        raise PermissionError("photos still wait for their typicality: judge first")
    n, rate = pass_rate(st)
    lo, hi = ANCHOR_RANGE
    if n < ANCHOR_MIN_N:
        raise PermissionError(f"only {n} photos judged against these anchors; {ANCHOR_MIN_N} needed "
                              "before the anchors are blamed")
    if lo <= rate <= hi:
        raise PermissionError(f"{rate:.0%} of {n} photos passed, within {lo:.0%}-{hi:.0%}: these "
                              "anchors separate the photos; search for other kinds instead")
    return _reopen_anchors(st, {"borderline"}, [an.get("borderline_source", an["borderline"])],
                           reason, "too strict" if rate < lo else "too lenient")


def _reopen_anchors(st, drop, ban, reason, direction, why=None):
    an, paths = st["anchors"], anchor_paths(st)
    n, rate = pass_rate(st)
    part = {}
    for k in ANCHOR_KINDS:
        if k in drop:
            continue
        own = an[k] in st["cands"]
        if own or k == "not":           # strong, borderline: only this root's own photos
            part[k] = {"type": "cand" if own else "other", "ref": an[k] if own else an.get(k + "_source", an[k]),
                       "path": paths[k], "kept": True}
    done = st.setdefault("anchor_resets", [])
    done.append({"time": time.strftime("%Y-%m-%d %H:%M"), "reason": str(reason)[:300], "photos": n,
                 "pass_rate": rate, "direction": direction, "why": why,
                 "old": dict(an), "old_path": paths["borderline"]})
    for k in ANCHOR_KINDS:
        if k not in part and an[k] in st["cands"]:
            st["cands"][an[k]].pop("anchor", None)      # an ordinary photo again
    st["anchor_banned"] = sorted(set(st.get("anchor_banned") or []) | set(ban))
    st["anchor_partial"], st["anchors"] = part, None
    log(st, "anchors reset", **{k: done[-1][k] for k in ("direction", "photos", "pass_rate", "reason")})
    return {"direction": done[-1]["direction"], "pass_rate": rate, "kept": sorted(part),
            "why": why, "resets_left": MAX_ANCHOR_RESETS - len(done), "next": "choose_anchors, then judge"}


def choose_anchors(st, n_own=20):
    """Both judges propose 2 per kind on one numbered sheet, then agree on one
    per kind in up to MAX_DEBATE rounds. A kind both agree on is fixed at
    once; the next call samples another sheet for the kinds still open
    (never showing an anchor already fixed). Only this root's own photos can be
    strong or borderline; another root's can only be "not" (admin 2026-12-21).
    All three fixed -> checked against each other (anchor_faults); a kind that
    fails is chosen again."""
    root = st["root"]
    part = _anchor_record(st)
    todo = [k for k in ANCHOR_KINDS if k not in part]
    if todo:
        seed = st["anchor_attempts"]
        st["anchor_attempts"] += 1
        fixed = {v["ref"] for v in part.values()}
        banned = set(st.get("anchor_banned") or [])
        own = [k for k, c in st["cands"].items() if c.get("asset") and k not in fixed | banned
               and (c.get("view") or {}).get("verdict") != "fail"
               and not 0 < ((c.get("measure") or {}).get("aspect") or 0) < VIEW_MIN_ASPECT]
        random.Random(seed).shuffle(own)
        own = own[:n_own]
        others = [p for p in other_root_images(root, 4 + len(fixed), seed)
                  if p not in {v.get("path") for v in part.values()}
                  and os.path.relpath(p, P.POLL).replace(os.sep, "/") not in banned][:4]
        if len(own) < 10:
            raise ValueError(f"only {len(own)} vetted photos; vet at least 10 before anchors")
        items = [("cand", k, _asset(st["cands"][k])) for k in own] + [
            ("other", os.path.relpath(p, P.POLL).replace(os.sep, "/"), p) for p in others]
        random.Random(seed + 100).shuffle(items)
        os.makedirs(root_dir(root), exist_ok=True)
        sheet = contact_sheet([p for _, _, p in items],
                              os.path.join(root_dir(root), f"anchor_sheet_{seed}.jpg"))
        foreign = {i + 1 for i, (t, _, _) in enumerate(items) if t == "other"}
        prompt = ANCHOR_PROMPT.format(root=root, limits=(
            f"\nNumbers {', '.join(map(str, sorted(foreign)))} may only be used for \"not\"."
            if foreign else ""))
        first = both(st, prompt, prompt, [sheet], detail="high")
        num = lambda x: [int(v) for v in (x or []) if str(v).isdigit() and 1 <= int(v) <= len(items)]
        props = {j: {k: [v for v in num((first[j] or {}).get(k)) if k == "not" or v not in foreign][:2]
                     for k in ANCHOR_KINDS} for j in first}
        talk = [{"round": 0, "proposals": props}]
        chosen = {}
        pick = {j: {} for j in props}
        open_ = list(todo)
        for r in range(1, MAX_DEBATE + 1):
            fmt = ", ".join(f'"{k}": n' for k in open_)
            res = {}
            for j, o in (("gpt", "claude"), ("claude", "gpt")):
                p = ANCHOR_AGREE.format(root=root, kinds=", ".join(open_), fmt=fmt,
                                        mine={k: props[j][k] for k in open_},
                                        theirs={k: props[o][k] for k in open_})
                res[j] = (ask_gpt(st, p, [sheet], "high") if j == "gpt" else ask_claude(st, p, [sheet]))
            for j in res:
                for k in open_:
                    v = num([res[j].get(k)])
                    allowed = set(props["gpt"][k]) | set(props["claude"][k])
                    if v and v[0] in allowed:
                        pick[j][k] = v[0]
            talk.append({"round": r, "picks": {j: dict(pick[j]) for j in pick}})
            for k in list(open_):
                if pick["gpt"].get(k) and pick["gpt"].get(k) == pick["claude"].get(k):
                    chosen[k] = pick["gpt"][k]
                    open_.remove(k)
            if not open_:
                break
        rec = {"attempt": seed, "sheet": os.path.basename(sheet),
               "items": [(t, ref) for t, ref, _ in items], "talk": talk, "asked": todo}
        st.setdefault("anchor_talk", []).append(rec)
        used = {v["ref"] for v in part.values()}
        for k, v in chosen.items():
            t, ref, path = items[v - 1]
            if ref in used:                 # one photo cannot anchor two kinds
                continue
            part[k] = {"type": t, "ref": ref, "path": path, "attempt": seed}
            used.add(ref)
        todo = [k for k in ANCHOR_KINDS if k not in part]
        log(st, "anchors agreed" if not todo else "anchors partly agreed",
            fixed=sorted(part), open=todo, attempt=seed)
    if todo:
        return {"fixed": {k: v["ref"] for k, v in part.items()}, "unresolved": todo,
                "next": "call choose_anchors again: a new sheet for the open kinds only"}
    faults = anchor_faults(st, part)
    if faults:
        ban = st.setdefault("anchor_banned", [])
        for f in faults:
            for k in f["drop"]:
                v = part.pop(k, None)
                if v and v["ref"] in st["cands"]:
                    st["cands"][v["ref"]].pop("anchor", None)
            if f["ban"] not in ban:
                ban.append(f["ban"])
        log(st, "anchors refused: they do not order", faults=[f["why"] for f in faults])
        return {"fixed": {k: v["ref"] for k, v in part.items()},
                "unresolved": [k for k in ANCHOR_KINDS if k not in part],
                "refused": [f["why"] for f in faults],
                "next": "call choose_anchors again: a new sheet for the open kinds only"}
    anchors = {}
    for k in ANCHOR_KINDS:
        v = part[k]
        if v["type"] == "cand":
            st["cands"][v["ref"]]["anchor"] = k
            anchors[k] = v["ref"]
        else:            # another root's poll photo: copy it into assets by content
            with open(v["path"], "rb") as f:
                name = "anchor_" + hashlib.sha1(f.read()).hexdigest() + ".png"
            dst = os.path.join(P.ASSETS, name)
            if not os.path.exists(dst):
                shutil.copy2(v["path"], dst)
            anchors[k] = name
            anchors[k + "_source"] = v["ref"]
    st["anchors"] = anchors
    st["anchors_checked"] = True
    log(st, "anchors fixed", anchors=anchors)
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


def embeddings(paths, colour=False):
    """Colour-free (greyscale) CLIP ViT-L/14 image embeddings, cached by file
    content; `colour=True` keeps the colour (the self-review's separation of
    whole looks). DINOv2 is kept out of this, for evaluating designs later."""
    os.makedirs(EMBED_CACHE, exist_ok=True)
    tag = "_colour" if colour else ""
    keys = [hashlib.sha1(open(p, "rb").read()).hexdigest() + tag for p in paths]
    todo = [(p, k) for p, k in zip(paths, keys)
            if not os.path.exists(os.path.join(EMBED_CACHE, k + ".npy"))]
    if todo:
        job = os.path.join(EMBED_CACHE, f"job_{os.getpid()}.json")
        with open(job, "w", encoding="utf-8") as f:
            json.dump([[p, os.path.join(EMBED_CACHE, k + ".npy")] + (["colour"] if colour else [])
                       for p, k in todo], f)
        r = subprocess.run([_eval_python(), os.path.join(HERE, "diversity_embed.py"), job],
                           capture_output=True, text=True, timeout=1800)
        os.unlink(job)
        if r.returncode != 0:
            raise RuntimeError(f"diversity_embed failed: {(r.stderr or r.stdout)[-400:]}")
    return [np.load(os.path.join(EMBED_CACHE, k + ".npy")) for k in keys]


# ── self-review (runtime/selfcheck.py; admin 2026-12-17) ───────────────
# The definition of done for a reference set. Each check runs outside the
# Translator (tools or the two judges); the Translator fixes what fails and
# reviews again. Hard checks never relax; a soft one steps down its ladder one
# level at a time, only when stuck (selfcheck.PATIENCE fruitless fixes, or the
# supply used up). Thresholds are provisional: not yet calibrated on people.
import selfcheck  # noqa: E402

INTRUDER_TRIALS = 3

INTRUDER_PROMPT = """Five sneaker photos: Image 1 to Image 5. Four were chosen as one
group -- the same kind of shoe, the same main colour and the same material.
One was not. Which one does not belong? Judge only what you see, never a
brand or product name. You must choose one.
Reply with JSON only: {"odd": 1-5, "reason": "<at most 20 words on what you see>"}"""

HOLISTIC_PROMPT = """The sheet shows a "Your take" question for "{root}": five rows,
each row one group of five sneaker photos (numbered 1-25, row by row). Each
row should be ONE look (the same main colour, kind of shoe and material),
the five rows clearly different looks, and every photo a clean product photo
of one whole shoe that an everyday shopper would call "{root}".
List only problems you can SEE: a photo that does not fit its row, two rows
that look alike, a photo that is not a clean whole-shoe product photo, a shoe
that does not look "{root}". Give the photo numbers and the visible feature.
No problems: an empty list.
Reply with JSON only: {{"issues": [{{"photos": [n, ...], "problem": "<at most 15 words>",
 "feature": "<the visible feature>"}}]}}"""


def _picked(st):
    return [list(g.get("picked") or []) for g in st["groups"]]


def review_complete(st, params):
    """Hard: five groups of valid categories, five picked in each, every
    picked photo a member (passed typicality, attributes agreed, the combo
    exactly), no anchor among them."""
    probs, short = [], 0
    if typ_pending(st):
        probs.append(f"{len(typ_pending(st))} photos were judged against an old anchor or the old "
                     "way; judge")
    if len(st["groups"]) != GROUPS:
        probs.append(f"{len(st['groups'])} groups; need {GROUPS} (propose_groups)")
    for p in check_combos(st["groups"], st["taxonomy"], one_diff_pairs=GROUPS * GROUPS):
        probs.append(p)
    for i, g in enumerate(st["groups"], 1):
        mem = usable(st, g)
        if len(mem) < PER_GROUP:
            short += PER_GROUP - len(mem)
            probs.append(f"group {i} ({label(g)}) has {len(mem)} usable members; top it up "
                         f"(refset_pool with group={i})")
            continue
        pk = g.get("picked") or []
        if len(pk) != PER_GROUP:
            probs.append(f"group {i} has {len(pk)} picked; pick_diverse")
        bad = [k for k in pk if k not in mem or st["cands"][k].get("anchor")]
        if bad:
            probs.append(f"group {i}: {bad} are not members; pick_diverse again")
        # checked again here, not only when picking (2026-12-18: models missing
        # from acquire.MODEL_LINES got three Terminators into one group)
        lines = Counter(st["cands"][k].get("line") for k in pk if st["cands"][k].get("line"))
        rep_ = [ln for ln, n in lines.items() if n > 1]
        if rep_:
            probs.append(f"group {i}: more than one {', '.join(rep_)}; pick_diverse again "
                         "(top the group up with other models if it has no five)")
        # each photo fit to show, by both judges (admin 2026-12-22)
        for k in unfit(st, [k for k in pk if k in st["cands"]], g["colour"]):
            f_ = st["fit"][f"{k}|{g['colour']}"]
            probs.append(f"group {i}: {k} is not fit to show ({f_.get('why')}); pick_diverse again "
                         "(top the group up if it has no five)")
        # every pair looked at by both judges too (admin 2026-12-21)
        for a, b in repeats(st, [k for k in pk if k in st["cands"]]):
            if st["cands"][a].get("line") and st["cands"][a].get("line") == st["cands"][b].get("line"):
                continue                     # named just above
            probs.append(f"group {i}: {a} and {b} are one model; pick_diverse again (top the "
                         "group up with other models if it has no five)")
    return {"ok": not probs, "score": -short - len(probs), "detail": probs,
            "fix": "top up the short groups, then pick_diverse" if probs else ""}


def review_side_view(st, params):
    """Hard (admin 2026-12-18): every picked photo shows the whole shoe with the
    side of its upper clearly visible -- the measure and both judges agreed."""
    bad = [(i, k, (st["cands"][k].get("view") or {}).get("verdict"))
           for i, pk in enumerate(_picked(st), 1) for k in pk
           if (st["cands"][k].get("view") or {}).get("verdict") != "pass"]
    return {"ok": not bad, "score": -len(bad),
            "detail": [f"group {i}: {k} side view {v or 'not judged'}" for i, k, v in bad],
            "fix": "judge (it checks the side view of earlier photos), then pick_diverse again; "
                   "a photo without a whole, clear side view is never a member" if bad else ""}


def review_difference(st, params):
    allowed = params["one_diff_pairs"]
    pairs = close_pairs(st["groups"])
    ok = len(pairs) <= allowed
    return {"ok": ok, "score": -len(pairs),
            "detail": [f"groups {i + 1} and {j + 1} differ in one attribute" for i, j in pairs],
            "fix": "" if ok else "propose_groups with combos that differ in >= 2 attributes",
            "failing_groups": sorted({x + 1 for p in pairs for x in p}) if not ok else []}


def review_duplicates(st, params):
    """Soft: no two of a group's five nearly the same picture (colour-free
    CLIP cosine; SemDeDup, Abbas et al. 2023 -- Vendi alone can hide one
    near-identical pair)."""
    worst, detail, failing = 0.0, [], []
    for i, pk in enumerate(_picked(st), 1):
        if len(pk) < 2:
            continue
        emb = np.asarray(embeddings([_asset(st["cands"][k]) for k in pk]), dtype=np.float64)
        emb /= np.linalg.norm(emb, axis=1, keepdims=True)
        sim = emb @ emb.T
        for a, b in itertools.combinations(range(len(pk)), 2):
            worst = max(worst, float(sim[a, b]))
            if sim[a, b] >= params["max_cosine"]:
                detail.append(f"group {i}: {pk[a]} and {pk[b]} are near duplicates "
                              f"(cosine {sim[a, b]:.3f})")
                failing.append(i)
    return {"ok": not detail, "score": -round(worst, 4), "detail": detail,
            "fix": "" if not detail else "pick_diverse with one of each pair in `exclude`",
            "failing_groups": sorted(set(failing))}


def silhouettes(emb_by_group):
    """Silhouette (Rousseeuw 1987) of every item, cosine distance."""
    out = []
    flat = [(gi, e) for gi, es in enumerate(emb_by_group) for e in es]
    x = np.asarray([e for _, e in flat], dtype=np.float64)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    dist = 1 - x @ x.T
    lab = np.asarray([gi for gi, _ in flat])
    for n, gi in enumerate(lab):
        own = [m for m in range(len(lab)) if lab[m] == gi and m != n]
        a = float(np.mean(dist[n, own])) if own else 0.0
        b = min(float(np.mean(dist[n, lab == o])) for o in set(lab.tolist()) if o != gi)
        out.append((int(gi), (b - a) / max(a, b) if max(a, b) > 0 else 0.0))
    return out


def review_separation(st, params):
    """Soft: every photo looks more like its own group than the nearest other
    one (silhouette > 0 on colour CLIP embeddings) -- groups that differ by
    label must also differ to the eye, or the user's choice says nothing."""
    pk = _picked(st)
    if len(pk) < 2 or any(len(p) < 2 for p in pk):
        return {"ok": False, "score": None, "detail": ["needs the picks of every group"],
                "fix": "pick_diverse"}
    emb = [embeddings([_asset(st["cands"][k]) for k in p], colour=True) for p in pk]
    s = silhouettes(emb)
    neg = Counter(gi for gi, v in s if v <= 0)
    per = [(gi + 1, sum(1 for g, v in s if g == gi and v > 0)) for gi in range(len(pk))]
    flat_keys = [k for p in pk for k in p]
    bad = [f"group {gi + 1}: {flat_keys[n]} sits closer to another group (silhouette {v:.2f})"
           for n, (gi, v) in enumerate(s) if v <= 0]
    ok = all(n >= params["min_positive"] for _, n in per)
    return {"ok": ok, "score": sum(n for _, n in per), "detail": bad,
            "fix": "" if ok else "pick_diverse excluding those photos, or change the group's combo",
            "failing_groups": sorted(gi + 1 for gi in neg if
                                     PER_GROUP - neg[gi] < params["min_positive"])}


def review_sources(st, params):
    """Soft: no site supplies too many of one group (dataset bias, Torralba &
    Efros 2011: a set drawn from one shop learns that shop's look)."""
    detail, failing, excess = [], [], 0
    for i, pk in enumerate(_picked(st), 1):
        n = Counter(host(st["cands"][k]) for k in pk)
        for h, c in n.items():
            if c > params["max_per_site"]:
                detail.append(f"group {i}: {c} photos from {h}")
                failing.append(i)
                excess += c - params["max_per_site"]
    return {"ok": not detail, "score": -excess, "detail": detail,
            "fix": "" if not detail else "pick_diverse (it keeps the site cap) or top the group up from other sites",
            "failing_groups": sorted(set(failing))}


def intruder_trials(st, sig):
    """Per group, INTRUDER_TRIALS sets of 4 of its five + 1 of another group
    (its close partner, if group_difference was relaxed), shuffled."""
    rnd = random.Random(sig)
    pk = _picked(st)
    partner = {}
    for i, j in close_pairs(st["groups"]):
        partner.setdefault(i, j)
        partner.setdefault(j, i)
    out = []
    for gi, p in enumerate(pk):
        others = [k for gj, q in enumerate(pk) if gj != gi for k in q]
        for t in range(INTRUDER_TRIALS):
            own = rnd.sample(p, 4)
            odd = rnd.choice(pk[partner[gi]]) if gi in partner else rnd.choice(others)
            items = own + [odd]
            rnd.shuffle(items)
            out.append({"group": gi + 1, "items": items, "odd": items.index(odd) + 1})
    return out


def review_intruder(st, params):
    """Soft, paid: the judges find the photo that does not belong (word/topic
    intrusion, Chang et al. 2009) -- a direct test that a group reads as one
    group and the groups as different."""
    sig = selfcheck_signature(st)
    trials = intruder_trials(st, sig)
    right = {}
    for tr in trials:
        imgs = [_asset(st["cands"][k]) for k in tr["items"]]
        ans = both(st, INTRUDER_PROMPT, INTRUDER_PROMPT, imgs, detail="low")
        for j in ("gpt", "claude"):
            try:
                hit = int((ans[j] or {}).get("odd")) == tr["odd"]
            except (TypeError, ValueError):
                hit = False
            right.setdefault(tr["group"], {}).setdefault(j, 0)
            right[tr["group"]][j] += int(hit)
    failing = []
    for g, r in right.items():
        if params["rule"] == "each_judge":
            ok = all(r.get(j, 0) >= params["min_each"] for j in ("gpt", "claude"))
        else:
            ok = sum(r.values()) >= params["min_total"]
        if not ok:
            failing.append(g)
    st.setdefault("intruder", {})[sig] = right
    return {"ok": not failing, "score": sum(sum(r.values()) for r in right.values()),
            "detail": {f"group {g}": r for g, r in sorted(right.items())},
            "fix": "" if not failing else "the failing groups do not read as one look: "
                   "exclude the members least like the rest (look_group) and pick again, "
                   "or change the combo",
            "failing_groups": failing}


def review_holistic(st, params):
    """Soft, paid: both judges look at the whole question once for problems
    the checklist does not name. An issue counts only if it names a visible
    feature and both judges point at a common photo (the debate rule)."""
    pk = _picked(st)
    flat = [k for p in pk for k in p]
    sheet = contact_sheet([_asset(st["cands"][k]) for k in flat],
                          os.path.join(root_dir(st["root"]), "review_sheet.jpg"), cols=PER_GROUP)
    p = HOLISTIC_PROMPT.format(root=st["root"])
    ans = both(st, p, p, [sheet], detail="high")
    named = {}
    for j in ("gpt", "claude"):
        named[j] = {}
        for it in (ans[j] or {}).get("issues") or []:
            if not str(it.get("feature") or "").strip():
                continue
            for n in it.get("photos") or []:
                if str(n).isdigit() and 1 <= int(n) <= len(flat):
                    named[j].setdefault(int(n), []).append(str(it.get("problem", ""))[:100])
    common = sorted(set(named["gpt"]) & set(named["claude"]))
    issues = [{"photo": flat[n - 1], "group": (n - 1) // PER_GROUP + 1,
               "gpt": named["gpt"][n], "claude": named["claude"][n]} for n in common]
    ok = len(issues) <= params["max_agreed_issues"]
    return {"ok": ok, "score": -len(issues), "detail": issues,
            "fix": "" if ok else "exclude the photos both judges named and pick_diverse again",
            "failing_groups": sorted({x["group"] for x in issues}) if not ok else []}


def _fruitless(st, g):
    """Top-up pools aimed at a group (refset_pool with `group`) that are fully
    vetted and judged and added none of its members."""
    import pools
    mem_pools = Counter(st["cands"][k].get("pool") for k in members(st, g))
    n = 0
    for pid, lab in (st.get("pool_group") or {}).items():
        if lab != label(g):
            continue
        try:
            pl = pools.load(pid)
        except OSError:
            continue
        if any(c.get("reachable") and not c.get("refset") for c in pl["cands"]):
            continue                         # not fully vetted yet
        if any(not c.get("judged") for c in st["cands"].values() if c.get("pool") == pid):
            continue                         # not fully judged yet
        n += int(not mem_pools.get(pid))
    return n


def spread(st, one_diff_pairs=0, without=()):
    """The most combos with PER_GROUP+ photos that keep the group-difference
    rule together (at most GROUPS); photos from the pools in `without` are
    left out."""
    n = Counter(label(final_attr(c)) for c in st["cands"].values()
                if groupable(c, st["taxonomy"]) and c.get("pool") not in without)
    full = [parse_label(x) for x, k in n.most_common() if k >= PER_GROUP][:14]
    for size in range(min(GROUPS, len(full)), 0, -1):
        for ix in itertools.combinations(full, size):
            if len(close_pairs(ix)) <= one_diff_pairs:
                return [label(c) for c in ix]
    return []


def _spread_stuck(st):
    """No five full combos keep the rule, and the last PATIENCE pools (all
    vetted and judged) did not get one combo closer to it."""
    import pools
    now = len(spread(st))
    last = st["pools"][-selfcheck.PATIENCE:]
    if now >= GROUPS or len(last) < selfcheck.PATIENCE:
        return False
    if any(not c.get("judged") and not c.get("anchor") for c in st["cands"].values()):
        return False
    for pid in last:
        try:
            pl = pools.load(pid)
        except OSError:
            return False
        if any(c.get("reachable") and not c.get("refset") for c in pl["cands"]):
            return False
    return len(spread(st, without=set(last))) == now


def pools_to_vet(st):
    """{pool: photos downloaded but not vetted yet}"""
    import pools
    out = {}
    for pid in st["pools"]:
        try:
            n = sum(1 for c in pools.load(pid)["cands"] if c.get("reachable") and not c.get("refset"))
        except OSError:
            continue
        if n:
            out[pid] = n
    return out


def models(st, keys):
    """How many different shoe models `keys` hold: one model line, or a pair
    both judges called one model, counts once."""
    parent = {k: k for k in keys}

    def root_(k):
        while parent[k] != k:
            k = parent[k]
        return k
    line = {}
    for k in keys:
        ln = st["cands"][k].get("line")
        if ln:
            if ln in line:
                parent[root_(k)] = root_(line[ln])
            else:
                line[ln] = k
    for pair, v in (st.get("same_model") or {}).items():
        a, b = pair.split("|")
        if v.get("same") and a in parent and b in parent:
            parent[root_(a)] = root_(b)
    return len({root_(k) for k in keys})


def _models_stuck(st, g):
    """A group with too few models for a five, whose last PATIENCE top-up
    pools (all vetted and judged) brought no new model (classic 2026-12-22:
    12 pools for grey suede runners, still 4 models)."""
    import pools
    mem = usable(st, g)
    if models(st, mem) >= PER_GROUP:
        return False
    aimed = [p for p in st["pools"] if (st.get("pool_group") or {}).get(p) == label(g)]
    last = aimed[-selfcheck.PATIENCE:]
    if len(last) < selfcheck.PATIENCE:
        return False
    for pid in last:
        try:
            pl = pools.load(pid)
        except OSError:
            return False
        if any(c.get("reachable") and not c.get("refset") for c in pl["cands"]):
            return False
    if any(not c.get("judged") and c.get("pool") in last for c in st["cands"].values()):
        return False
    return models(st, [k for k in mem if st["cands"][k].get("pool") not in last]) == models(st, mem)


def selfcheck_exhausted(st, cid):
    """The supply is used up for a check: every group it fails on has no
    spare members and PATIENCE top-up pools aimed at it found none. Before any
    groups are set, group_difference is judged on the combos themselves
    (`_spread_stuck`): propose_groups refuses a set that breaks the rule, so
    without this the approved relaxation could never be reached (minimal,
    2026-12-21)."""
    if cid == "group_difference" and not st["groups"]:
        return _spread_stuck(st)
    if cid == "group_difference" and any(_models_stuck(st, g) for g in st["groups"]):
        return True       # a group that cannot get five models: another combo may differ in 1
    rec = selfcheck.record(st)
    last = rec["rounds"][-1]["results"].get(cid) if rec["rounds"] else None
    if cid == "group_difference":
        groups = [g for g in st["groups"] if len(usable(st, g)) < PER_GROUP]
    else:
        idx = (last or {}).get("failing_groups") or []
        groups = [st["groups"][i - 1] for i in idx if 0 < i <= len(st["groups"])]
    if not groups:
        return False
    for g in groups:
        spare = set(usable(st, g)) - set(g.get("picked") or [])
        if spare or _fruitless(st, g) < selfcheck.PATIENCE:
            return False
    return True


def selfcheck_signature(st):
    rec = st.get("selfcheck") or {}
    return hashlib.sha1(json.dumps(
        {"groups": [(label(g), sorted(g.get("picked") or [])) for g in st["groups"]],
         "taxonomy": st["taxonomy"]["version"], "levels": rec.get("levels", {})},
        sort_keys=True).encode()).hexdigest()[:16]


def _editable(st):
    if st["status"] != "building":
        raise PermissionError(f"{st['root']}: status {st['status']!r}, nothing to review")


CHECKS = [
    selfcheck.Check("complete", "five full, pure groups", "the plan (admin 2026-12-17, decisions 1, 2, 15)",
                    [("as planned", {}, "")], hard=True),
    selfcheck.Check("side_view", "every photo shows the whole shoe, side of the upper clearly visible",
                    "admin 2026-12-18: the upper's side carries what the user reacts to; a heel-on or "
                    "cropped photo leaves the user unable to tell what it is for",
                    [("as required", {}, "")], hard=True),
    selfcheck.Check("group_difference", "any two groups differ in >= 2 of colour / shape / material",
                    "the plan, decision 3: the user's choice must mean something",
                    [("every pair >= 2", {"one_diff_pairs": 0}, ""),
                     ("one pair may differ in 1", {"one_diff_pairs": 1},
                      "one pair of groups differs in a single attribute; that pair is the "
                      "intruder test's hardest case")]),
    selfcheck.Check("near_duplicates", "no near-identical pictures within a group",
                    "SemDeDup (Abbas et al. 2023): CLIP cosine finds near duplicates",
                    [("cosine < 0.95", {"max_cosine": 0.95}, ""),
                     ("cosine < 0.97", {"max_cosine": 0.97}, "two photos of a group may be closer")]),
    selfcheck.Check("separation", "every photo nearer its own group than any other",
                    "silhouette (Rousseeuw 1987) on colour CLIP embeddings",
                    [("all 5 per group", {"min_positive": 5}, ""),
                     ("4 of 5 per group", {"min_positive": 4},
                      "one photo per group may sit nearer another group")]),
    selfcheck.Check("sources", "no site supplies too much of a group",
                    "dataset bias (Torralba & Efros 2011)",
                    [("<= 2 per site", {"max_per_site": 2}, ""),
                     ("<= 3 per site", {"max_per_site": 3}, "three of a group may come from one site")]),
    selfcheck.Check("intruder", "the judges find the photo that does not belong",
                    "intrusion test (Chang et al. 2009)",
                    [("each judge >= 2 of 3", {"rule": "each_judge", "min_each": 2}, ""),
                     ("together >= 4 of 6", {"rule": "total", "min_total": 4},
                      "one judge may miss more, if the two together still find it")], paid=True),
    selfcheck.Check("holistic", "no problem both judges see in the whole question",
                    "verifying with tools (CRITIC, Gou et al. 2024); the debate rule for evidence",
                    [("no agreed issue", {"max_agreed_issues": 0}, ""),
                     ("at most 1 agreed issue", {"max_agreed_issues": 1},
                      "one issue both judges named stays, recorded on the result page")], paid=True),
]

_REVIEWS = {"complete": review_complete, "side_view": review_side_view, "group_difference": review_difference,
            "near_duplicates": review_duplicates, "separation": review_separation,
            "sources": review_sources, "intruder": review_intruder, "holistic": review_holistic}


def _run_check(st, check, params):
    return _REVIEWS[check.id](st, params)


def level_params(st, cid):
    c = next(x for x in CHECKS if x.id == cid)
    return selfcheck.level(st, c)[2]


SELFCHECK = selfcheck.Task("refset", CHECKS, load, save, _run_check, selfcheck_signature,
                           exhausted=selfcheck_exhausted, editable=_editable)
selfcheck.TASKS["refset"] = SELFCHECK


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
               "excluded": len(g.get("excluded") or []),
               "short_by": max(0, PER_GROUP - len(usable(st, g))),
               "reference_models": min(REF_TARGET, len({st["cands"][k].get("line") or k
                                                         for k in usable(st, g)})),
               "picked": len(g.get("picked") or [])} for i, g in enumerate(st["groups"])]
    return {"root": st["root"], "status": st["status"],
            "budget": st["budget"], "spent": spent(st), "claude_calls": st["spent"]["claude_calls"],
            "pools": len(st["pools"]), "vetted": len(st["cands"]),
            "anchors": st["anchors"], "judged": len(judged),
            "not_judged": sum(1 for c in cs if not c.get("judged") and not c.get("anchor")),
            "typicality": dict(verdicts),
            "debates_pending": len(pending_debates(st)),
            "views_pending": len(views_pending(st)),
            "typicality_to_redo": len(typ_pending(st)),
            "anchors_checked": bool(st.get("anchors_checked")),
            "pass_rate": pass_rate(st)[1], "anchor_resets": len(st.get("anchor_resets") or []),
            "view": dict(Counter((c.get("view") or {}).get("verdict", "none") for c in judged)),
            "outside_shape": len(outside(st, "shape")),
            "outside_material": len(outside(st, "material")),
            "pools_to_vet": pools_to_vet(st),
            "groupable": sum(1 for c in cs if groupable(c, st["taxonomy"])),
            "available_combos": available_combos(st),
            "full_combos_that_fit": spread(st, level_params(st, "group_difference")["one_diff_pairs"]),
            "group_difference_may_relax": selfcheck.may_relax(SELFCHECK, st, "group_difference")[0],
            "groups_without_five_models": [i for i, g in enumerate(st["groups"], 1)
                                           if models(st, usable(st, g)) < PER_GROUP],
            "taxonomy_version": st["taxonomy"]["version"],
            "added_categories": [a["name"] for a in st["taxonomy"]["added"]],
            "groups": groups, "self_review": selfcheck.brief(SELFCHECK, st),
            "self_review_passed_on_this_set": bool(st.get("selfcheck", {}).get("passed"))
            and st["selfcheck"]["passed"] == selfcheck_signature(st),
            "waiting": st.get("waiting"), "usage_limit": st.get("usage_limit"),
            "no_credit": st.get("no_credit")}


def next_step(s):
    """What the state says is missing (advice; the agent decides)."""
    if s["status"] != "building":
        return f"status is {s['status']}: nothing to build"
    if s["vetted"] < 30 and not s["anchors"]:
        return "search: refset_pool, ask Trend, then vet_and_measure (aim for 30+ vetted)"
    if not s["anchors"]:
        return "choose_anchors"
    if not s["anchors_checked"]:
        return ("reset_anchors: these anchors were chosen before their order was checked; it checks "
                "them first and only opens the kinds that fail")
    if s["not_judged"] or s["views_pending"] or s["typicality_to_redo"]:
        return "judge" + (f" ({s['views_pending']} earlier photos still need the side-view check)"
                          if s["views_pending"] else "") + (
            f" ({s['typicality_to_redo']} photos need their typicality again: the anchor or the "
            "way of asking changed)" if s["typicality_to_redo"] else "")
    if s["debates_pending"]:
        return "debate"
    if s["pools_to_vet"]:
        return "vet_and_measure the downloaded photos that wait in " + ", ".join(s["pools_to_vet"])
    n = s["judged"] - s["typicality"].get("view_fail", 0) - s["typicality"].get("error", 0)
    if n >= ANCHOR_MIN_N and s["pass_rate"] is not None and s["pass_rate"] < ANCHOR_RANGE[0] \
            and s["anchor_resets"] < MAX_ANCHOR_RESETS:
        return (f"reset_anchors: only {s['pass_rate']:.0%} of {n} photos passed, so the borderline "
                "anchor is too strong; more searching will not help")
    if (s["outside_shape"] >= EXPAND_MIN or s["outside_material"] >= EXPAND_MIN) \
            and not s["groups"]:
        return "look at the photos outside the categories (outside_descriptions); expand_taxonomy if one kind recurs"
    if not s["groups"] and s["group_difference_may_relax"]:
        return ("no five full combos differ in >= 2 attributes and the last pools did not help: "
                'relax_check("refset", root, "group_difference", reason) allows ONE pair that '
                "differs in 1; then propose_groups")
    if not s["groups"]:
        return "propose_groups from available_combos (5 combos, any two differ in >= 2)"
    short = [g for g in s["groups"] if g["short_by"]]
    if short:
        return "top up " + ", ".join(f"group {g['group']} ({g['combo']}) needs {g['short_by']}"
                                     for g in short)
    if s["group_difference_may_relax"] and s["groups_without_five_models"]:
        return (f"groups {s['groups_without_five_models']} have fewer than five models and the "
                "top-ups found no new one: relax_check(\"refset\", root, \"group_difference\", "
                "reason), then propose_groups with another combo for them (one pair may then "
                "differ in 1; `full_combos_that_fit`)")
    if any(g["picked"] < PER_GROUP for g in s["groups"]):
        return "pick_diverse for each group"
    if not s["self_review_passed_on_this_set"]:
        return ('self_review("refset", root); fix what fails (each result says how) and review '
                "again; relax_check only for a check it lists in may_relax")
    return "commit_set"


# ── commit, result page, annotation package ────────────────────────────
def _evidence(c):
    return {"typicality": c["typ"]["outcome"], "verdict": c["typ"]["verdict"],
            "attributes": final_attr(c), "cut_measured": (c.get("measure") or {}).get("cut_measured"),
            "cut_ratio": (c.get("measure") or {}).get("cut_ratio"),
            "colours": (c.get("measure") or {}).get("colours"),
            "score_debug": c.get("score"), "debates": c.get("debates") or {}}


def reference_photos(st, g):
    """A group's reference photos (admin 2026-12-18): the five shown, then up to
    REF_TARGET under the same rules as the five -- never two of one model line,
    no near duplicates (the near_duplicates level), at most REF_SITE_CAP from
    one site -- added greedily by Vendi so they spread over the group's looks.
    Fewer when the members do not allow more (a target, not required)."""
    mem = usable(st, g)
    chosen = [k for k in (g.get("picked") or []) if k in mem]
    rest = [k for k in mem if k not in chosen]
    if not rest or len(chosen) >= REF_TARGET:
        return chosen[:max(REF_TARGET, len(chosen))]
    keys = chosen + rest
    emb = np.asarray(embeddings([_asset(st["cands"][k]) for k in keys]), dtype=np.float64)
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    at = {k: i for i, k in enumerate(keys)}
    cos = level_params(st, "near_duplicates")["max_cosine"]
    line = lambda k: st["cands"][k].get("line") or None

    def fits(k):
        if line(k) and line(k) in {line(x) for x in chosen}:
            return False
        if sum(1 for x in chosen if host(st["cands"][x]) == host(st["cands"][k])) >= REF_SITE_CAP:
            return False
        return all(float(emb[at[k]] @ emb[at[x]]) < cos for x in chosen)
    while len(chosen) < REF_TARGET:
        ok = [k for k in rest if k not in chosen and fits(k)]
        if not ok:
            break
        new = max(ok, key=lambda k: vendi([emb[at[x]] for x in chosen + [k]]))
        if not fit_to_show(st, new, g["colour"]) or any(same_model(st, new, x) for x in chosen):
            rest.remove(new)
        else:
            chosen.append(new)
    return chosen


def write_reference(st, d):
    """reference/g<k>/ for every group; -> ([counts], [notes])."""
    counts, notes = [], []
    for i, g in enumerate(st["groups"], 1):
        ref = os.path.join(d, "reference", f"g{i}")
        shutil.rmtree(ref, ignore_errors=True)     # copies of assets/, rewritten each commit
        os.makedirs(ref)
        keep = reference_photos(st, g)
        for k in keep:
            shutil.copy2(_asset(st["cands"][k]), os.path.join(ref, k + ".png"))
        g["reference"] = keep
        counts.append(len(keep))
        if len(keep) < REF_TARGET:
            notes.append(f"group {i} has {len(keep)} reference photos (target {REF_TARGET}; "
                         "no more members of other models, unlike enough and within the site cap)")
    return counts, notes


def commit(st):
    root = st["root"]
    selfcheck.gate(SELFCHECK, st)        # the last self_review passed on exactly this set
    if len(st["groups"]) != GROUPS:
        raise ValueError(f"{len(st['groups'])} groups proposed; need {GROUPS}")
    probs = check_combos(st["groups"], st["taxonomy"],
                         level_params(st, "group_difference")["one_diff_pairs"])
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
        sets.append({"n": i, "dir": f"set{i}", "created": time.strftime("%Y-%m-%d %H:%M"),
                     "queries": sorted({st["cands"][k].get("query", "") for k in g["picked"]}),
                     "kinds": [label(g)], "group": {x: g[x] for x in ("colour", "cut", "shape", "material")},
                     "vendi": g.get("vendi"), "approved": None, "images": images})
    counts, notes = write_reference(st, d)
    for s_, n in zip(sets, counts):
        s_["reference"] = n
    rec = selfcheck.record(st)
    m = {"root": root, "generation": gen, "built_by": "reference-set (agents/translator/reference_set.py)",
         "anchors": st["anchors"], "taxonomy": st["taxonomy"], "notes": notes, "sets": sets,
         "self_review": {"rounds": len(rec["rounds"]), "relaxed": rec["relaxed"],
                         "levels": selfcheck.brief(SELFCHECK, st)["levels"]}}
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


def relabel_lines(st):
    """Read every photo's model line again from its title (acquire.MODEL_LINES
    grows when a model is found flooding a root). -> how many changed."""
    import acquire
    n = 0
    for c in st["cands"].values():
        new = acquire.model_line(c.get("title")) or ""
        if new != (c.get("line") or ""):
            c["line"] = new
            n += 1
    return n


def reopen(root, reason, exclude=()):
    """Back to building a committed, not yet switched set, when a rule it was
    built under turns out to have a gap (admin decision). Nothing is deleted:
    the judged photos, the groups and the picks stay; the self-review must pass
    again before the next commit, which rewrites the output. `exclude`: photos
    the admin does not want shown."""
    st = load(root)
    if st["status"] not in ("ready_for_switch", "live"):
        raise PermissionError(f"{root}: status {st['status']!r}; only a committed set")
    # a live set stays live (data/poll) while it is rebuilt here; the next
    # commit waits for the admin's switch like any other
    n = relabel_lines(st)
    for g in st["groups"]:
        g["excluded"] = sorted(set(g.get("excluded") or []) | (set(exclude) & set(members(st, g))))
    st["status"] = "building"
    st.setdefault("selfcheck", {})["passed"] = None
    log(st, "reopened by the admin", reason=reason, lines_relabelled=n, excluded=list(exclude))
    selfcheck.add_lesson(st, f"The admin reopened this committed set: {reason}. Keep the groups; run "
                             "self_review to see what fails, pick_diverse again (it now compares every "
                             "pair by eye), top up a group that has no five.")
    save(st)
    detail = review_complete(st, {})["detail"]
    save(st)                                 # the pairs it compared are kept
    return {"status": st["status"], "lines_relabelled": n, "self_review": detail}


def refresh_reference(root):
    """Rewrite a committed set's reference photos under the current rule
    (admin 2026-12-18: target 10, the group rules), without touching the five
    shown or the self-review; manifest and result page follow. The old folder
    is moved aside, not deleted."""
    st = load(root)
    if st["status"] not in ("ready_for_switch", "live"):
        raise PermissionError(f"{root}: status {st['status']!r}; only a committed set")
    d = root_dir(root) if st["status"] == "ready_for_switch" else os.path.join(P.POLL, root)
    old = os.path.join(d, "reference")
    if os.path.isdir(old):
        os.makedirs(REPLACED, exist_ok=True)
        shutil.move(old, os.path.join(REPLACED, f"{root}_reference_{time.strftime('%Y%m%d-%H%M%S')}"))
    counts, notes = write_reference(st, d)
    mp = os.path.join(d, "manifest.json")
    with open(mp, encoding="utf-8") as f:
        m = json.load(f)
    for s_, n in zip(m["sets"], counts):
        s_["reference"] = n
    m["notes"] = [n for n in m.get("notes", []) if "reference photos" not in n] + notes
    with open(mp, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1, ensure_ascii=False)
    write_result(st, m)
    log(st, "reference photos rewritten", counts=counts, target=REF_TARGET)
    save(st)
    return {"reference": counts, "notes": notes}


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
    judged = [c for c in st["cands"].values() if c.get("judged")
              and c["typ"].get("verdict") != "view_fail"]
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
    os.makedirs(os.path.join(d, "anchors"), exist_ok=True)    # beside the page: it opens locally and in the UI
    for k, p in anchor_paths(st).items():
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(d, "anchors", f"{k}.png"))
    an = "".join(f'<figure><img src="anchors/{k}.png"><figcaption>{k}</figcaption></figure>'
                 for k in anchor_paths(st))
    hosts = Counter(re.sub(r"^www\.", "", (c.get("url") or "").split("/")[2] if "//" in (c.get("url") or "") else "")
                    for s in m["sets"] for c in s["images"])
    rec = selfcheck.record(st)
    lv = selfcheck.brief(SELFCHECK, st)["levels"]
    checks = "".join(
        f"<tr><td>{e(c.id)}{' (hard)' if c.hard else ''}</td><td>{e(c.title)}</td><td>{e(lv[c.id])}</td>"
        f"<td>{e(c.basis)}</td></tr>" for c in CHECKS)
    rounds = "".join(
        f"<li>round {r['n']} ({e(r['time'])}): {'passed' if r['passed'] else 'failed: ' + e(', '.join(k for k, v in r['results'].items() if v['ok'] is False))}</li>"
        for r in rec["rounds"])
    relaxed = "".join(f"<li><b>{e(r['check'])}</b>: {e(r['from'])} → {e(r['to'])} — {e(r['deviation'])}. "
                      f"Why: {e(r['because'])}; {e(r['agent_reason'])} ({e(r['time'])})</li>"
                      for r in rec["relaxed"])
    lessons = "".join(f"<li>{e(x['text'])}</li>" for x in rec["lessons"])
    last = rec["rounds"][-1]["results"] if rec["rounds"] else {}
    added = "".join(f"<li>{e(a['attr'])}: <b>{e(a['name'])}</b> — {e(a['features'])} "
                    f"({len(a['confirmed'])} photos, added in the pilot)</li>" for a in st["taxonomy"]["added"])
    resets = "".join(f"<li>{e(r['time'])}: {e(r['direction'])} ({(r['pass_rate'] or 0):.0%} of {r['photos']} "
                     f"photos passed) — {e(r['reason'])}</li>" for r in st.get("anchor_resets") or [])
    resets = f"<h3>Anchors chosen again</h3><ul>{resets}</ul>" if resets else ""
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{e(st['root'])} reference set</title>
<style>body{{font-family:system-ui,sans-serif;margin:24px;color:#222}}.row{{display:flex;gap:12px;flex-wrap:wrap}}
figure{{width:220px;margin:0}}img{{width:220px;height:220px;object-fit:contain;background:#fff;border:1px solid #ddd}}
figcaption{{font-size:12px;line-height:1.35}}.sw{{display:inline-block;width:14px;height:14px;border:1px solid #999;margin-right:3px}}
pre{{background:#f4f4f4;padding:10px;font-size:12px}}section{{margin-bottom:28px}}</style></head><body>
<h1>“{e(st['root'])}” — Your take reference set ({e(m['generation'])})</h1>
<p>Status: <b>{e(st['status'])}</b> · spent US${spent(st):.2f} of {st['budget']:.2f} · Claude calls {st['spent']['claude_calls']}</p>
{''.join(rows)}
<h2>Anchors (agreed by both judges)</h2><div class="row">{an}</div>
{resets}<h2>Categories added in the pilot</h2><ul>{added or '<li>none</li>'}</ul>
<h2>Self-review</h2>
<p>The set was committed only after a review that ran outside the Translator passed on exactly this set.
Thresholds are provisional (not yet calibrated on people).</p>
<table border="1" cellpadding="4" style="border-collapse:collapse;font-size:13px">
<tr><th>check</th><th>what</th><th>level used</th><th>basis</th></tr>{checks}</table>
<ul>{rounds or '<li>no rounds</li>'}</ul>
<h3>Last round</h3><pre>{e(json.dumps(last, indent=1, ensure_ascii=False))}</pre>
<h2>Relaxations</h2><ul>{relaxed or '<li>none: every check at its planned level</li>'}</ul>
<h2>Lessons written while building</h2><ul>{lessons or '<li>none</li>'}</ul>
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
    judged = [k for k, c in st["cands"].items() if c.get("judged")
              and c["typ"].get("verdict") != "view_fail"]   # not a side view: no typicality asked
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
set is committed, the budget stops you, or this run is nearly out of time
(`minutes_left` in curation_status); another run continues from the saved
state. The set is committed only after `self_review("refset", "{root}")`
passed: review, fix, review again. Nothing is shown to any user."""

MAX_RUNS = 40
MAX_IDLE_RUNS = 4       # runs in a row that changed nothing: stop, the build is stuck
MAX_RUN_ERRORS = 3      # other failures in a row (network, a crash) before the job stops


def job_sid(root):
    return f"refset_{root}"


def _progress(st):
    """What a run can change; a run that changed none of it may have been
    stopped by the usage limit inside a helper agent (Trend)."""
    return (len(st["cands"]), sum(1 for c in st["cands"].values() if c.get("judged")),
            len(st["pools"]), len(selfcheck.record(st)["rounds"]), st["status"],
            json.dumps(st["groups"], sort_keys=True), len(st["log"]), len(typ_pending(st)),
            sum(len(c.get("debates") or {}) for c in st["cands"].values()))


def _flag_limit(root, resets_at, by):
    st = load(root)
    st["usage_limit"] = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "resets_at": resets_at, "by": by}
    log(st, "Claude usage limit", resets_at=resets_at, by=by)
    save(st)


def _wait_for_reset(root):
    """Admin 2026-12-17: the usage limit is waited out, never a stop."""
    import llm
    st = load(root)
    at = (st.get("usage_limit") or {}).get("resets_at")

    def note(until):
        s_ = load(root)
        s_["waiting"] = {"for": "the Claude usage reset",
                         "until": time.strftime("%Y-%m-%d %H:%M", time.localtime(until)),
                         "since": (s_.get("waiting") or {}).get("since") or time.strftime("%Y-%m-%d %H:%M")}
        save(s_)
    llm.wait_for_usage(at, on_wait=note)
    st = load(root)
    log(st, "usage reset; continuing", waited_since=(st.get("waiting") or {}).get("since"))
    st.pop("waiting", None)
    st.pop("usage_limit", None)
    save(st)


CREDIT_POLL_S = 600


def has_credit():
    """One tiny paid call: does the OpenAI account answer?"""
    import llm
    try:
        _openai().chat.completions.create(model=JUDGE_GPT, max_tokens=1,
                                          messages=[{"role": "user", "content": "ok"}])
    except Exception as e:
        return not llm.out_of_credit(e)
    return True


def _wait_for_credit(root):
    """Out of OpenAI credit: ask every CREDIT_POLL_S seconds, with no limit,
    and go on once the admin has added some."""
    since = time.strftime("%Y-%m-%d %H:%M")
    st = load(root)
    st["waiting"] = {"for": "OpenAI credit (the admin adds it)", "since": since}
    save(st)
    while not has_credit():
        time.sleep(CREDIT_POLL_S)
    st = load(root)
    reopen_failed_calls(st)
    st.pop("waiting", None)
    st.pop("no_credit", None)
    log(st, "OpenAI answers again; continuing", waited_since=since)
    save(st)


def run_job(root, take=None):
    """The background job (runtime/jobs.py kind "refset"): Translator runs,
    one after another, until the state leaves "building". A run stopped by
    the Claude usage limit is not counted and the job waits for the reset; a
    run stopped at its time limit is counted and the next one continues.
    `take` waits for an agent slot and returns the turn file to release."""
    import agent as A
    import llm
    st = load(root)
    if st["status"] in ("paused_budget",) and spent(st) < st["budget"]:
        st["status"] = "building"
    if st["status"] == "building":
        reopen_failed_calls(st)
    save(st)
    runs = errors = idle = 0
    while runs < MAX_RUNS:
        st = load(root)
        if st["status"] != "building":
            return {"status": st["status"], "runs": runs}
        if st.get("usage_limit"):
            _wait_for_reset(root)
            continue
        if st.get("no_credit"):
            _wait_for_credit(root)
            continue
        before = _progress(st)
        turn = take() if take else None
        counted = True
        try:
            A.run("translator", TASK.format(root=root), job_sid(root))
            errors = 0
        except llm.UsageLimit as e:
            _flag_limit(root, e.resets_at, "translator run")
            counted = False
        except A.RunTimedOut:
            st = load(root)
            log(st, "run stopped at its time limit; the next run continues")
            save(st)
        except Exception as e:
            errors += 1
            st = load(root)
            log(st, "run failed", error=f"{type(e).__name__}: {str(e)[:300]}", in_a_row=errors)
            save(st)
            if errors >= MAX_RUN_ERRORS:
                raise
            time.sleep(300)
        finally:
            if turn:
                try:
                    os.unlink(turn)
                except OSError:
                    pass
        st = load(root)
        if st.get("no_credit"):
            continue                    # waited out at the top; not a run of its own
        if counted and st["status"] == "building" and not st.get("usage_limit") \
                and _progress(st) == before:
            try:
                llm.ask("Reply with the single word: ok", model="haiku", timeout=120)
            except llm.UsageLimit as e:
                _flag_limit(root, e.resets_at, "probe after a run that changed nothing")
                counted = False
            except llm.LLMError:
                pass
            if counted:
                idle += 1
                if idle >= MAX_IDLE_RUNS:
                    raise RuntimeError(f"stuck: {idle} Translator runs in a row changed nothing: "
                                       f"{next_step(summary(st))}")
        else:
            idle = 0
        runs += int(counted)
    st = load(root)
    if st["status"] == "building":
        raise RuntimeError(f"not finished after {MAX_RUNS} Translator runs: {next_step(summary(st))}")
    return {"status": st["status"], "runs": runs}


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
    elif len(a) >= 3 and a[0] == "reopen":
        out_ = [x.split("=", 1)[1] for x in a[2:] if x.startswith("exclude=")]
        print(json.dumps(reopen(a[1], " ".join(x for x in a[2:] if not x.startswith("exclude=")), out_),
                         indent=1, ensure_ascii=False))
    elif len(a) == 2 and a[0] == "refresh_reference":
        print(json.dumps(refresh_reference(a[1]), indent=1, ensure_ascii=False))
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
