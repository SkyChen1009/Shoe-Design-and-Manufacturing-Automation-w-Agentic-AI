"""
Comparative semantic-differential (SD) ranking of committed images.

Used only where an ordering is actually needed -- the Lead agent's poll and the
final choice of design exemplars -- never while filling paths (decision,
2026-10-27). Filling is judged by one vision call per candidate in
image_vetting.py.

HOW IT MEASURES
Shown several shoes side by side, the model ORDERS them from the `neg` pole to
the `pos` pole. Comparison is a judgement a model can make; an absolute -3..+3
rating was not (it collapsed twice onto a constant and was removed). Blocks of
SET_MAX images share N_ANCHOR anchor images so blocks can be stitched onto one
scale. Each root is single since 2026-10-22, so the scale is unipolar:
"not retro" <-> "retro" (see l1_axis).

WHAT IT PRODUCES, AND WHAT IT DOES NOT
A rank and a percentile, ORDINAL and WITHIN-BRANCH. It says this shoe reads more
retro than that one; it does not say by how much, and it cannot compare across
branches. N_AGENTS_S instances of one model are correlated -- their spread is
model noise, never human variance.
"""
import os
import sys
import re
import csv
import json
import base64
import hashlib
import statistics as stats

# Every location comes from runtime/paths.py; importing it also puts every
# agent folder on sys.path.
_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
ROOT_DIR = P.ROOT

MODEL = "gpt-4o-mini"
N_AGENTS_S = 3               # ranking instances per block (Borda-averaged)
SD_PROMPT_VERSION = 4        # 4 = comparative. Part of the anchor cache key, so
                             # bumping it retires stale anchors.
TEMPERATURE = 0.3            # a little spread so the instances are not identical

_pairs = None


def l1_axis(l1_word):
    """(negative_pole, positive_pole) with `l1_word` as the POSITIVE end."""
    global _pairs
    if _pairs is None:
        _pairs = []
        with open(P.L1_CSV,
                  encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                _pairs.append((r["Positive"].lower(),
                               (r.get("Opposite") or "").lower()))
    w = l1_word.lower()
    for pos, neg in _pairs:
        if w == pos:
            # Single roots since 2026-10-22 have no antonym. The scale becomes
            # UNIPOLAR -- "not retro" to "retro" -- which is the standard SD
            # form when no natural opposite exists, and keeps every caller's
            # (neg, pos) contract intact.
            return (neg or f"not {pos}"), pos
        if w == neg:
            return pos, neg
    return None



# ── Agent S (blinded) — the persona ────────────────────────────────────
#
# WHY A PERSONA AT ALL, AND WHERE THE LINE IS.
# A persona here is INSTRUMENT SPECIFICATION: it fixes what the rater attends
# to, so the same shoe is read the same way every time. That is legitimate and
# it is what the previous neutral prompt lacked.
#
# What a persona canNOT do is manufacture independent raters. Three instances of
# one persona are still one instrument sampled three times; the spread stays
# MODEL noise and is never reported as perceptual variance across people. Any
# future temptation to run "five different personas" as a panel is the silicon-
# sampling fallacy and must be resisted — the human overlap slice is the only
# thing that measures rater variation.
#
# The measured problem it is meant to fix: across 23 attached images the scores
# were 0, 1 and 2 only. No 3s at all. An unanchored 7-point scale collapses
# toward the middle because the rater has no idea what an extreme looks like.

S_PERSONA = """You are a footwear analyst on a Kansei Engineering panel. Your
single job is to place ONE shoe on ONE bipolar semantic-differential scale,
judged from the photograph alone.

You are not a shopper, a reviewer, or a marketer. You never infer from brand,
logo, price, model name, or marketing claims.

READ THREE CHANNELS OF EVIDENCE, NOT ONE.

  A. FORM      stack height, midsole thickness and taper, toe-box volume,
               silhouette width and mass, collar height, where visual weight sits

  B. TEXTURE   what the material IS and how it behaves: knit vs leather vs
     & MATERIAL synthetic vs suede; weave openness, perforation, mesh
               translucency, surface grain, gloss vs matte; whether the upper
               drapes softly or holds a rigid shape; how many layers deep it looks

  C. CONSTRUCTION  visible functional detail: seam and overlay count, bonded vs
     & FUNCTION    stitched joins, taped or sealed seams, flex grooves, ventilation
                   holes, tread pattern and lug depth, closure type, reinforcement

WHICH CHANNEL DOMINATES DEPENDS ON THE AXIS, AND THIS IS THE POINT.
A kansei quality often does not live in the silhouette at all. `light` shows up
as much in an open knit weave and sparse bonded overlays as in a thin midsole —
a shoe can have a tall midsole of visibly aerated foam and still read light.
Axes like durable/flimsy, premium/cheap or comfortable/stiff have almost no
geometric signature; they live almost entirely in B and C.

So: decide which channels actually carry information for THIS axis, weigh those,
and say which ones you used. Do not default to measuring the midsole. A rating
that cites only stack height on an axis where material is the real signal is a
failed reading, not a cautious one.

You use the WHOLE scale. Reserve the extremes for shoes that genuinely sit at an
extreme — but do not avoid them: a 7-point scale on which nobody scores 3 is a
broken instrument. A score of 0 means the shoe genuinely sits between the poles,
NOT that you are unsure. Uncertainty belongs in `confidence`, never in the
score."""

ANCHOR_PROMPT = """You are defining a measurement instrument for a Kansei
Engineering study of footwear.

The bipolar scale is:   {neg}  <-------->  {pos}

Describe what each pole looks like in a photograph, across THREE channels:

  A. FORM         proportions, stack height, midsole taper, volume, silhouette
  B. TEXTURE/MATERIAL  material identity, weave openness, perforation, grain,
                  gloss, how the upper drapes or holds shape
  C. CONSTRUCTION/FUNCTION  seams, overlays, bonded vs stitched, sealing, flex
                  grooves, venting, tread pattern, closures

CRITICAL: judge honestly which channels actually carry information for THIS
axis. Many kansei qualities are NOT geometric. `durable` vs `flimsy` lives in
material and construction, barely in silhouette. `light` vs `heavy` lives in
material openness and overlay density as much as in midsole thickness — an
aerated tall midsole can still read light.

If a channel carries little signal for this axis, say so rather than inventing
a geometric proxy for it. No marketing language, no use-cases, no brands.

Respond with ONLY JSON, no markdown:
{{"neg_signature": "<max 35 words: what a strongly {neg} shoe looks like, across whichever channels matter>",
  "pos_signature": "<max 35 words: what a strongly {pos} shoe looks like>",
  "channel_weights": {{"form": <0.0-1.0>, "texture": <0.0-1.0>, "construction": <0.0-1.0>}},
  "primary_channel": "form|texture|construction",
  "discriminating_cue": "<max 20 words, and it must NOT be geometric unless form genuinely dominates>"}}"""

CACHE_ANCHOR = P.CACHE_ANCHOR
os.makedirs(CACHE_ANCHOR, exist_ok=True)


def axis_anchors(neg, pos, client):
    """Stage A: the visual signature of each pole, computed once per axis.

    Cached to disk — the anchors describe the AXIS, not any image, so paying for
    them per image would be waste and would also let the anchors drift between
    images that are supposed to be measured against the same yardstick.
    """
    key = hashlib.sha1(f"{neg}|{pos}|v{SD_PROMPT_VERSION}".encode()).hexdigest()
    path = os.path.join(CACHE_ANCHOR, key + ".json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    try:
        r = client.chat.completions.create(
            model=MODEL, max_tokens=300, temperature=0.2,
            messages=[{"role": "user",
                       "content": ANCHOR_PROMPT.format(neg=neg, pos=pos)}])
        t = r.choices[0].message.content.strip()
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
        out = json.loads(t)
    except Exception:
        # an unanchored rating is still better than no rating; it just reverts
        # to the old, compression-prone behaviour for this axis
        out = {"neg_signature": "", "pos_signature": "", "discriminating_cue": ""}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f)
    return out



# ── Agent S, comparative ───────────────────────────────────────────────
#
# WHY RANKING REPLACED ABSOLUTE RATING (2026-08-19)
#
# The absolute instrument collapsed twice. v2 became a stack-height meter; v3
# added three evidence channels and then collapsed onto a single point: with the
# attach threshold REMOVED, so nothing was filtering the results, five freshly
# rated images came back
#
#     sd=2 spread=0 conf=0.80   x5,  evidence strings on one template
#
# and all 27 committed rows scored exactly 2, 22 of them with spread 0. The
# rater was not being truncated by a gate -- it simply emits +2 for any shoe
# retrieved for its own branch, which is unsurprising: retrieval already
# conditioned on the word, so every candidate genuinely IS heavy, and "how
# heavy" is a judgement absolute self-calibration is bad at.
#
# Note the persona ALREADY says "a 7-point scale on which nobody scores 3 is a
# broken instrument". Exhortation had its turn. What follows changes the task
# instead: a model asked to ORDER shoes it can see side by side is doing a
# comparison, which is the judgement it can actually make, and variance comes
# out of the comparison rather than out of the model's calibration.
#
# WHAT THIS DOES NOT CLAIM. A ranking is ORDINAL and WITHIN-BRANCH. It says
# this shoe reads heavier than that one; it does not say either is a +2. The
# output is therefore a rank and a percentile, never a manufactured -3..+3
# score -- forcing an ordinal result onto the bipolar scale would invent
# spacing the data does not contain.

SET_MAX = 5          # new images per block. Plus 2 anchors = 7 images/call.
N_ANCHOR = 2         # images repeated in EVERY block to make blocks comparable

S_SET_PROMPT = """{persona}

THE SCALE FOR THIS COMPARISON:   {neg}  <-------->  {pos}

Most reliable cue separating them: {cue}
Channel that carries most of the signal on this axis: {primary}
Channel weights -- form {w_form}, texture/material {w_tex}, construction {w_con}

You are shown {k} shoe photographs, labelled by position: image 1, image 2, and
so on in the order they appear.

DO NOT rate them one by one on a numeric scale. ORDER them, from the one that
reads most `{neg}` to the one that reads most `{pos}`, judging only what the
photographs show. You are comparing shoes against EACH OTHER, not against an
absolute standard, and the comparison is the whole task.

Two shoes may genuinely tie. Say so by giving them the same position number
rather than inventing a difference -- a tie is a real finding, and a forced
ordering of identical shoes is noise dressed as data.

Answer as JSON only:

{{"order": [<image numbers, most {neg} first>],
  "ties": [[<image numbers that genuinely tie>], ...],
  "cue_used": "<the single visual difference that drove the ordering>",
  "channels_used": ["form"|"texture"|"construction", ...],
  "confidence": 0.0-1.0}}"""


def _call_multi(client, prompt, images, max_tokens):
    """One call, several images. `images` is [(bytes, mime), ...] in order."""
    content = [{"type": "text", "text": prompt}]
    for b, mime in images:
        b64 = base64.b64encode(b).decode()
        content.append({"type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"}})
    r = client.chat.completions.create(
        model=MODEL, max_tokens=max_tokens, temperature=TEMPERATURE,
        messages=[{"role": "user", "content": content}],
    )
    t = r.choices[0].message.content.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    return json.loads(t)


def rank_axis_set(items, neg, pos, client, n=N_AGENTS_S):
    """Rank ONE block of images. `items` = [(key, bytes, mime), ...].

    Returns {key: mean_rank} on 0..k-1 (0 = most `neg`), plus the raw orderings
    so disagreement between instances stays inspectable. Instances that name an
    image twice, or miss one, are discarded whole rather than patched: a
    malformed ordering is not partially informative.
    """
    k = len(items)
    if k < 2:
        return {"ranks": {items[0][0]: 0.0} if items else {}, "runs": [],
                "n_ok": 0, "confidence": 0.0, "cues": []}

    a = axis_anchors(neg, pos, client)
    cw = a.get("channel_weights") or {}
    prompt = S_SET_PROMPT.format(
        persona=S_PERSONA, neg=neg, pos=pos, k=k,
        cue=a.get("discriminating_cue") or "(none supplied)",
        primary=a.get("primary_channel") or "(unspecified)",
        w_form=cw.get("form", "?"), w_tex=cw.get("texture", "?"),
        w_con=cw.get("construction", "?"))

    imgs = [(b, m) for _, b, m in items]
    runs, confs, cues, errors = [], [], [], []
    for _ in range(n):
        try:
            r = _call_multi(client, prompt, imgs, 60 * k + 200)
        # KEEP THE REASON. This used to be a bare `except Exception: continue`,
        # which mapped a billing failure, a network failure and a malformed
        # response onto the same silence -- the caller then reported only
        # "first block failed". On 2026-08-27 that turned a plain
        # `429 credit_balance_exhausted` into a nine-hour outage that read as a
        # bug in the ranker. The call is still retried and still not fatal here;
        # the difference is that the error now travels with the result.
        except Exception as e:
            errors.append(f"{type(e).__name__}: {str(e)[:200]}")
            continue
        order = [int(x) for x in (r.get("order") or []) if str(x).strip().isdigit()]
        if sorted(order) != list(range(1, k + 1)):
            errors.append(f"malformed order: {str(r.get('order'))[:120]}")
            continue                      # malformed: dropped whole
        runs.append(order)
        confs.append(float(r.get("confidence") or 0))
        if r.get("cue_used"):
            cues.append(str(r["cue_used"])[:90])

    if not runs:
        return {"ranks": {}, "runs": [], "n_ok": 0, "confidence": 0.0,
                "cues": [], "errors": errors}

    # Mean rank across instances (Borda). Position in the ordering IS the rank,
    # so an instance that disagrees about two neighbours moves them by half a
    # place rather than flipping the result.
    acc = {key: [] for key, _, _ in items}
    for order in runs:
        for rank, img_no in enumerate(order):
            acc[items[img_no - 1][0]].append(rank)
    ranks = {key: stats.mean(v) for key, v in acc.items() if v}
    return {"ranks": ranks, "runs": runs, "n_ok": len(runs),
            "confidence": round(stats.mean(confs), 2) if confs else 0.0,
            "cues": cues, "errors": errors}   # carried even on success: 2 of 3
                                              # instances failing is worth seeing


def stitch_blocks(blocks, anchor_keys):
    """Put every block on one scale using the anchors they all share.

    Each block ranks its own images 0..k-1, so block-local ranks are not
    comparable -- block 2's "rank 0" is only the most `neg` of THAT block. The
    two anchor images appear in every block, so each block carries two known
    points, and mapping those to a common 0..1 puts the rest of the block
    between them.

    Degenerate blocks (the anchors tie, so there is nothing to interpolate
    between) are returned unscaled and flagged, never silently divided by zero.
    """
    out, degenerate = {}, []
    for bi, ranks in enumerate(blocks):
        present = [k for k in anchor_keys if k in ranks]
        if len(present) < 2:
            degenerate.append(bi)
            for key, r in ranks.items():
                out.setdefault(key, []).append(r / max(1, len(ranks) - 1))
            continue
        lo_key, hi_key = present[0], present[1]
        lo, hi = ranks[lo_key], ranks[hi_key]
        if lo > hi:
            lo_key, hi_key, lo, hi = hi_key, lo_key, hi, lo
        span = hi - lo
        if span <= 0:
            degenerate.append(bi)
            for key, r in ranks.items():
                out.setdefault(key, []).append(r / max(1, len(ranks) - 1))
            continue
        for key, r in ranks.items():
            out.setdefault(key, []).append((r - lo) / span)
    # an anchor appears in every block, so it gets one reading per block
    return {k: stats.mean(v) for k, v in out.items()}, degenerate


def rank_branch(items, neg, pos, client, set_max=SET_MAX):
    """Rank every image on a branch, in anchored blocks.

    `items` = [(key, bytes, mime), ...]. Returns {key: {"rank", "percentile"}}
    where rank 1 is the most `neg` image on the branch.

    The anchors are chosen by ranking the first block and taking its extremes:
    two images the instrument itself judged furthest apart are the pair it can
    most reliably re-locate in later blocks.
    """
    if len(items) < 2:
        return {}, {"blocks": 0, "anchors": [], "degenerate": []}

    by_key = {k: (k, b, m) for k, b, m in items}
    head = items[:set_max + N_ANCHOR]
    first = rank_axis_set(head, neg, pos, client)
    if not first["ranks"]:
        # Say WHY. "first block failed" on its own sent someone looking for a
        # bug in the ranker while the actual message underneath was
        # `429 credit_balance_exhausted`.
        errs = first.get("errors") or []
        detail = errs[0] if errs else "no error recorded"
        return {}, {"blocks": 0, "anchors": [], "degenerate": [],
                    "errors": errs,
                    "error": f"first block failed after {N_AGENTS_S} attempts: "
                             f"{detail}"}

    ordered = sorted(first["ranks"], key=lambda k: first["ranks"][k])
    anchors = [ordered[0], ordered[-1]]
    rest = [it for it in items if it[0] not in set(k for k, _, _ in head)]

    blocks = [first["ranks"]]
    cues = list(first["cues"])
    n_ok = [first["n_ok"]]
    errors = list(first.get("errors") or [])
    dropped = 0
    for i in range(0, len(rest), set_max):
        chunk = rest[i:i + set_max] + [by_key[a] for a in anchors]
        r = rank_axis_set(chunk, neg, pos, client)
        errors.extend(r.get("errors") or [])
        if r["ranks"]:
            blocks.append(r["ranks"])
            cues.extend(r["cues"])
            n_ok.append(r["n_ok"])
        else:
            # Those images get no percentile at all. Silently skipping the
            # block hid that: the branch came back "ranked", just short.
            dropped += 1

    merged, degenerate = stitch_blocks(blocks, anchors)
    order = sorted(merged, key=lambda k: merged[k])
    lo, hi = merged[order[0]], merged[order[-1]]
    span = (hi - lo) or 1.0
    out = {}
    for rank, key in enumerate(order, 1):
        out[key] = {"rank": rank,
                    "percentile": round((merged[key] - lo) / span, 3),
                    "position": round(merged[key], 4)}
    return out, {"blocks": len(blocks), "anchors": anchors,
                 "degenerate": degenerate, "cues": cues, "runs_ok": n_ok,
                 "blocks_dropped": dropped, "errors": errors}

