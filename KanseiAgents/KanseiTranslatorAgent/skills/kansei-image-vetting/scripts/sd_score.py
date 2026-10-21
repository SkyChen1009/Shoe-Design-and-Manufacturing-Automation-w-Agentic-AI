"""
Path-aware image scoring: flat word inspection + dual-scale rating.

WHY THIS IS SEPARATE FROM image_vetting.py's RULES 1-5
Those rules judge properties INTRINSIC to the image -- real product photo,
three-quarter view, one shoe, visually unique. Same answer whichever node the
image is considered for, so they cache by URL alone. This module judges the
image AGAINST A SPECIFIC PATH, so it caches by (image, path).

TWO AGENTS, DELIBERATELY SPLIT

  Agent W -- word inspector (3 instances)
      Per path word, two judgements in one call:
        verdict   yes / no / n/a   -- the GATE
        intensity 1..7 UNIPOLAR    -- "how <word> is this shoe?"
      Aggregated by majority vote (verdict) and median (intensity).

  Agent S -- axis rater (3 instances), BLINDED
      One 7-point BIPOLAR semantic differential on the L1 axis:
          -3 ......... 0 ......... +3
         light                    heavy
      S is shown ONLY the axis and the image -- never the L2/L3 words. Told
      "bulky, exposed" it would rate the axis to match what it was just given,
      destroying the independent check the score exists to provide.

They are split because one call doing both lets the answers anchor each other,
and because W is the cheap gate: an image failing W never costs an S call.

THE GATE IS >=2 OF 3, WITH THE ROOT REQUIRED (changed 2026-08-03)
The original gate demanded EVERY determinable word confirmed. A measured trace
of 5 paths attached nothing: 3 of 3 images that reached W were rejected, all on
one of three words. A 3-word path is a conjunction of three independent
judgements, and demanding all three of a single photograph is near-impossible.

So: at least MIN_CONFIRMED (2) determinable words confirmed, AND the L1 word
must not be denied. The L1 clause is not decoration -- the root defines which
branch the image is illustrating. An image confirming `abundant` + `plush` but
denying `light` is a correct image of the WRONG BRANCH, and without the clause
the >=2 rule would attach it anyway.

A 2-word (L2) path still needs both: min(2, n_determinable) = 2 of 2, which is
the same requirement as before. The relaxation only ever applies at L3.

What is relaxed is the ATTACHMENT, not the EVIDENCE. `words_unconfirmed` names
every word the photo did not confirm, and those (image, word) pairs stay OUT of
the scored set -- the row is usable as node imagery, never as a measurement of a
word the image failed to show.

WHY BOTH SCALES, AND WHY THEY MUST NOT BE POOLED
Classical SD is bipolar by definition and needs an opposite. L1 has one (20
bipolar pairs); L2/L3 words do not, and mining 274 antonyms proved unreliable
(`seamless` -> `seamed`, a word with no corpus presence). So L2/L3 get a
UNIPOLAR intensity scale -- widely used for single Kansei words, but NOT the
semantic differential. The two are different constructs:

    bipolar  0  =  balanced between light and heavy
    unipolar 1  =  bulkiness is ABSENT

Absence is not balance. Separate fields, scale type recorded, never averaged
into one number.

The bipolar score does one thing the unipolar cannot: DISPROVE a match. An
image retrieved for `heavy` scoring -2 shows the opposite of what it was
fetched for. A unipolar scale can only ever fail to confirm.

ENSEMBLE NOTE
3 instances of one model on one prompt are CORRELATED, not independent. The
spread is MODEL noise, never perceptual variance across people. Running 3
instead of 1 buys tighter estimates (hence tighter PPI intervals downstream),
not extra validity.
"""
import os
import re
import csv
import json
import base64
import hashlib
import statistics as stats

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)

# Shared data root: walk up to the `.kansei_root` marker, so this file does not
# care how deeply its agent folder nests it.
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p

CACHE_SD = os.path.join(SKILL_DIR, "cache_sd")
os.makedirs(CACHE_SD, exist_ok=True)

MODEL = "gpt-4o-mini"
N_AGENTS_W = 3               # word inspectors
N_AGENTS_S = 3               # axis raters
MAX_ATTACH_ROUNDS = 5        # re-search budget per path before a partial match
MIN_CONFIRMED = 2            # determinable words that must be confirmed (>=2 of 3)
GATE_VERSION = 4             # BUMP whenever the gate rule or a prompt changes
                             # 3 = SD threshold replaces the wrong-pole veto
                             # 4 = SD leaves the decision entirely; W alone
                             #     gates, and the choice BETWEEN gate-passing
                             #     candidates is made on leaf evidence
SD_PROMPT_VERSION = 4        # 1 = unanchored; 2 = anchored persona (collapsed
                             # into a stack-height meter); 3 = three evidence
                             # channels, form/texture/construction, weighted
                             # per axis (collapsed again, onto +2 -- see the
                             # comparative section); 4 = COMPARATIVE: images are
                             # ordered against each other in blocks, and the
                             # result is a within-branch rank, not an absolute
                             # score.
                             # Part of both the anchor cache key and the score
                             # cache key, so bumping it retires stale ratings
                             # instead of serving them as if current.
SD_MIN, SD_MAX = -3, 3       # bipolar 7-point
UNI_MIN, UNI_MAX = 1, 7      # unipolar 7-point
WRONG_POLE_MARGIN = -1       # RECORDED, not enforced. An image whose blinded
                             # axis rating lands this far on the wrong side is
                             # flagged in the row and in the reject log so the
                             # case stays visible, but it no longer stops an
                             # attach -- see SD_MIN_KEEP below for why nothing
                             # about S may decide anything.

SD_MIN_KEEP = None           # RETIRED 2026-08-19. Was an ATTACH THRESHOLD: +2
                             # on 2026-08-06, loosened to +1 the same day, and
                             # wrong either way. Both values selected samples on
                             # the dependent variable, and the result was exactly
                             # what that always produces -- all 27 committed rows
                             # scored EXACTLY 2. Zero within-branch variance, so
                             # the feature->kansei regression the whole project
                             # is built toward had nothing left to fit.
                             #
                             # The deeper fault was instrument confusion. This
                             # module deliberately runs two agents: W inspects
                             # WORDS and is the gate; S rates the AXIS and is
                             # BLINDED to L2/L3 precisely so it can serve as an
                             # independent check. Selecting on S destroyed that
                             # independence -- a measurement used to choose its
                             # own sample is no longer a measurement.
                             #
                             # So: W selects, S measures, and the two never swap
                             # roles. `sd_score` is now recorded on every row and
                             # consulted by nothing in the attach path. To choose
                             # BETWEEN candidates that all clear W, see
                             # `leaf_evidence()` -- it ranks on the L3/L2 word
                             # evidence, which is what "this image describes THIS
                             # path" actually means, and is independent of S.
TEMPERATURE = 0.3            # a little spread so 3 instances are not identical

_pairs = None


def l1_axis(l1_word):
    """(negative_pole, positive_pole) with `l1_word` as the POSITIVE end."""
    global _pairs
    if _pairs is None:
        _pairs = []
        with open(os.path.join(ROOT_DIR, "kansei_L1_final.csv"),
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


def _call(client, prompt, image_bytes, mime, max_tokens):
    b64 = base64.b64encode(image_bytes).decode()
    r = client.chat.completions.create(
        model=MODEL, max_tokens=max_tokens, temperature=TEMPERATURE,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]}],
    )
    t = r.choices[0].message.content.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    return json.loads(t)


# ── Agent W ────────────────────────────────────────────────────────────
W_PROMPT = """You are rating a sneaker photograph for a Kansei Engineering study.
Look ONLY at the shoe in this image. Do not infer from brand knowledge.

For EACH word below give TWO answers:

  "verdict" -- does the shoe VISIBLY show this quality?
     "yes"  clearly visible in the photo
     "no"   clearly NOT true of this shoe
     "n/a"  the word is about function, materials performance or wearing
            experience and CANNOT be settled from a photograph
            (breathable, durable, all-day, slip-resistant, ...)

  "intensity" -- HOW MUCH, on a 1-7 scale:
     1 = not at all   4 = moderately   7 = extremely
     Use null when the verdict is "n/a".

Words: {words}

Judge only what the photograph shows: proportions, silhouette, volume, sole
thickness, materials as they appear.

Respond with ONLY JSON, no markdown:
{{"words": {{{keys}}}}}"""


def inspect_words(image_bytes, mime, words, client, n=N_AGENTS_W):
    """Agent W x n. Majority vote on verdict, median on intensity."""
    keys = ", ".join(f'"{w}": {{"verdict": "yes|no|n/a", "intensity": 1-7 or null}}'
                     for w in words)
    prompt = W_PROMPT.format(words=", ".join(f'"{w}"' for w in words), keys=keys)

    votes = {w: [] for w in words}
    inten = {w: [] for w in words}
    ok_runs = 0
    for _ in range(n):
        try:
            r = _call(client, prompt, image_bytes, mime, 60 * len(words) + 80)
        except Exception:
            continue
        ok_runs += 1
        got = {k.lower(): v for k, v in (r.get("words") or {}).items()}
        for w in words:
            e = got.get(w) or {}
            v = str(e.get("verdict", "")).lower()
            if v in ("yes", "no", "n/a"):
                votes[w].append(v)
            try:
                i = e.get("intensity")
                if i is not None:
                    inten[w].append(max(UNI_MIN, min(UNI_MAX, int(round(float(i))))))
            except (TypeError, ValueError):
                pass

    out = {}
    for w in words:
        vs = votes[w]
        if not vs:
            verdict, agree = "n/a", 0.0
        else:
            counts = {v: vs.count(v) for v in set(vs)}
            top = max(counts.values())
            winners = [v for v, c in counts.items() if c == top]
            # ties resolve to n/a: the conservative answer, and the one that
            # keeps the re-search loop terminating
            verdict = winners[0] if len(winners) == 1 else "n/a"
            agree = top / len(vs)
        out[w] = {
            "verdict": verdict,
            "agreement": round(agree, 2),
            "intensity": (round(stats.median(inten[w]), 1)
                          if inten[w] and verdict != "n/a" else None),
            "intensity_spread": (max(inten[w]) - min(inten[w])) if len(inten[w]) > 1 else 0,
            "scale": "unipolar_1_7",
        }
    return out, ok_runs


def gate_decision(words, wres, l1=None):
    """The W gate, as one pure function so nothing can drift from it.

    `words` in path order (L1 first); `wres` is inspect_words' output. Returns
    the full verdict bookkeeping, whether or not the gate passes, so a rejected
    candidate's shortfall is as visible as an accepted one's margin.

    Rule: >= min(MIN_CONFIRMED, n_determinable) confirmed, AND the root not
    denied. `n/a` words leave the denominator entirely -- demanding a word no
    photograph can settle makes the re-search loop non-terminating.
    """
    l1 = l1 if l1 is not None else (words[0] if words else None)
    confirmed = [w for w in words if wres[w]["verdict"] == "yes"]
    denied = [w for w in words if wres[w]["verdict"] == "no"]
    nd = [w for w in words if wres[w]["verdict"] == "n/a"]
    determinable = confirmed + denied
    unverifiable = not determinable

    need = min(MIN_CONFIRMED, len(determinable))
    l1_denied = l1 in denied
    enough = len(confirmed) >= need
    gate = unverifiable or (enough and not l1_denied)

    if gate:
        reason = None
    elif l1_denied:
        # a correct image of the wrong branch -- the one failure the >=2 rule
        # must not forgive, however many leaf words it confirms
        reason = f"root_denied:{l1}"
    else:
        reason = f"only_{len(confirmed)}_of_{len(determinable)}_determinable_need_{need}"

    return {
        "words_confirmed": confirmed,
        "words_denied": denied,
        "words_not_determinable": nd,
        # every word the photo did NOT confirm (denied + n/a). These (image,
        # word) pairs are excluded from the scored set even when the row attaches
        "words_unconfirmed": [w for w in words if w not in confirmed],
        "unverifiable": unverifiable,
        "n_confirmed": len(confirmed),
        "n_determinable": len(determinable),
        "need_confirmed": need,
        "gate_margin": (round(len(confirmed) / len(determinable), 2)
                        if determinable else 0.0),
        "gate": gate,
        "reject_reason": reason,
    }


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

# Stage A, once per axis and cached: what does each pole LOOK like on a shoe?
# Doing this per axis rather than per image means every rating on `light<->heavy`
# is anchored to the same description, which is what makes the scores comparable
# between images at all.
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

S_PROMPT = """{persona}

THE SCALE FOR THIS RATING:   {neg}  <-------->  {pos}

  -3 = strongly {neg}      {neg_sig}
  -2 = {neg}
  -1 = slightly {neg}
   0 = neither / balanced — the form sits genuinely between the poles
  +1 = slightly {pos}
  +2 = {pos}
  +3 = strongly {pos}      {pos_sig}

Most reliable cue separating them: {cue}
Channel that carries most of the signal on this axis: {primary}
Channel weights — form {w_form}, texture/material {w_tex}, construction {w_con}

Name the evidence FIRST, then commit to a number. State WHICH channels you
actually read; if you cite only form on an axis where texture or construction
dominates, you have measured the wrong thing. If the evidence you can genuinely
see is weak, lower `confidence` — do not drift the score toward 0.

Respond with ONLY JSON, no markdown:
{{"channels_used": ["form"|"texture"|"construction", ...],
  "evidence": "<max 25 words: the specific features you are reading, naming material and construction where they matter>",
  "sd_score": <integer -3..3>, "confidence": <0.0-1.0>,
  "note": "<max 12 words on what drove the score>"}}"""

CACHE_ANCHOR = os.path.join(SKILL_DIR, "cache_anchor")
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


def rate_axis(image_bytes, mime, neg, pos, client, n=N_AGENTS_S):
    """Agent S x n, blinded to the L2/L3 words. Median score."""
    a = axis_anchors(neg, pos, client)
    cw = a.get("channel_weights") or {}
    prompt = S_PROMPT.format(
        persona=S_PERSONA, neg=neg, pos=pos,
        neg_sig=("— " + a["neg_signature"]) if a.get("neg_signature") else "",
        pos_sig=("— " + a["pos_signature"]) if a.get("pos_signature") else "",
        cue=a.get("discriminating_cue") or "(none supplied)",
        primary=a.get("primary_channel") or "(unspecified)",
        w_form=cw.get("form", "?"), w_tex=cw.get("texture", "?"),
        w_con=cw.get("construction", "?"))
    scores, confs, notes = [], [], []
    evid, chans = [], []
    for _ in range(n):
        try:
            # 300 truncated the JSON once `channels_used` and the longer
            # evidence string were added: the response was cut mid-object and
            # json.loads threw, which the caller reads as a rater failure. With
            # the SD now a threshold, a parse failure REJECTS the image, so a
            # tight token budget silently costs real candidates.
            r = _call(client, prompt, image_bytes, mime, 450)
        except Exception:
            continue
        if r.get("evidence"):
            evid.append(str(r["evidence"])[:110])
        for c in (r.get("channels_used") or []):
            chans.append(str(c).lower())
        try:
            scores.append(max(SD_MIN, min(SD_MAX,
                                          int(round(float(r.get("sd_score", 0)))))))
        except (TypeError, ValueError):
            continue
        confs.append(float(r.get("confidence") or 0))
        notes.append(str(r.get("note", ""))[:60])
    if not scores:
        return None
    return {
        # median, not mean: one stray -3 must not drag a +2/+2 consensus
        "sd_score": stats.median(scores),
        "sd_raw": scores,
        "sd_spread": max(scores) - min(scores),   # MODEL noise, not human variance
        "sd_confidence": round(stats.mean(confs), 2) if confs else 0.0,
        "note": notes[0] if notes else "",
        "sd_evidence": evid[0] if evid else "",
        # which evidence channels the rater actually used. Audited, because the
        # v2 instrument silently collapsed into a stack-height meter -- every
        # rating on the branch opened "Thick stack height, minimal midsole
        # taper". If this comes back all-`form` on a material axis, the
        # instrument has failed the same way again.
        "sd_channels": sorted(set(chans)),
        "scale": "bipolar_-3_+3",
        "sd_prompt_version": SD_PROMPT_VERSION,
    }


# ── orchestration ──────────────────────────────────────────────────────
def leaf_evidence(w, l1, l2, l3):
    """Ranking key for choosing BETWEEN candidates that all clear the W gate.

    THE PROBLEM THIS SOLVES. Until 2026-08-19 the attach loop took the FIRST
    candidate that cleared the gate and stopped -- it never compared two images,
    so "best describes this path" was not an operation the pipeline performed.
    Combined with a `>=2 of 3` gate whose easiest pair is always (L1 + anything),
    the measured result over 27 committed rows was:

        all three path words confirmed        1 of 27  (4%)
        the UNCONFIRMED word was L2 or L3    27 of 27  (L1: never)
        L2 word rated intensity 1 (absent)   15 of 27

    Every image described its BRANCH and almost none described its PATH.

    The key is lexicographic, so the ordering is explainable and carries no
    invented weights:

        1. how many of the path's words the photo actually confirms
        2. how strongly it shows the L3 word   <- the leaf, the finest distinction
        3. then the L2 word
        4. then the L1 root, which barely discriminates (every sneaker photo
           rates 5-6 on it) and so breaks ties rather than deciding them

    A candidate confirming all three always beats one confirming two, whatever
    the intensities -- so image quality rises without the gate getting stricter
    and without fill rate paying for it.

    Intensity counts only for CONFIRMED words: a rating of 6 on a word the panel
    voted "no" on is evidence against the image, not for it.
    """
    conf = set(w.get("words_confirmed") or [])
    inten = w.get("intensities") or {}
    path_words = [x for x in (l1, l2, l3) if x]

    def strength(word):
        if not word or word not in conf:
            return 0.0
        v = inten.get(word)
        return float(v) if isinstance(v, (int, float)) else 0.0

    return (len([x for x in path_words if x in conf]),
            strength(l3), strength(l2), strength(l1))


def score_words(image_bytes, mime, l1, l2, l3, client):
    """Agent W only: the GATE and the ranking evidence. Never calls S.

    Split out of `score_path` on 2026-08-19 so the attach loop can score a whole
    chunk of candidates on W (cheap, and the basis for choosing between them)
    and pay for S exactly once, on the winner.
    """
    path = "|".join(x for x in (l1, l2, l3) if x)
    # GATE_VERSION is IN the key on purpose. A cached verdict records what the
    # rule said when it ran; without the version, relaxing the gate would keep
    # serving old `accept: False` answers as if current -- the same stale-cache
    # trap that hid the v1 VLM prompt change. Bumping the constant retires the
    # whole cache, no manual archiving needed.
    key = hashlib.sha1((hashlib.sha1(image_bytes).hexdigest() + "::" + path +
                        f"::g{GATE_VERSION}::w").encode()).hexdigest()
    cache_path = os.path.join(CACHE_SD, key + ".json")
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            return json.load(f)

    words = [w for w in (l1, l2, l3) if w]
    wres, w_runs = inspect_words(image_bytes, mime, words, client)

    g = gate_decision(words, wres, l1=l1)
    out = {
        "path": path, "w_runs": w_runs, "words": wres,
        "intensities": {w: wres[w]["intensity"] for w in words},
    }
    out.update(g)
    out["accept"] = out["gate"]
    # stored as a LIST: this dict round-trips through JSON, and a tuple would
    # come back as a list anyway -- comparing the two forms across a cached and
    # an uncached candidate would then raise. Callers rank with
    # `leaf_evidence()` directly rather than trusting the stored copy.
    out["evidence"] = list(leaf_evidence(out, l1, l2, l3))
    if not out["accept"]:
        out["retry"] = True
    else:
        out["reject_reason"] = None

    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(out, f)
    return out


def measure_axis(image_bytes, mime, l1, client):
    """Agent S only: the MEASUREMENT. Decides nothing.

    Keyed by (image, axis) rather than by path, because S is blinded to L2/L3 --
    the same photograph on two paths of one branch is the same measurement, and
    used to be paid for twice.
    """
    axis = l1_axis(l1)
    if axis is None:
        # A single-pole root (from kansei-build-new-root) has no opposite, so a
        # bipolar SD does not apply. Flagged, so analysis can exclude it rather
        # than read a missing score as a zero.
        return {"sd_score": None, "sd_axis": None, "sd_skipped": "no_opposite_pole"}

    neg, pos = axis
    key = hashlib.sha1((hashlib.sha1(image_bytes).hexdigest() +
                        f"::{neg}<->{pos}::s{SD_PROMPT_VERSION}")
                       .encode()).hexdigest()
    cache_path = os.path.join(CACHE_SD, key + ".json")
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            return json.load(f)

    s = rate_axis(image_bytes, mime, neg, pos, client)
    if s is None:
        # An unmeasured image is no longer a rejected one: S does not gate. The
        # row attaches on W's evidence and carries an explicit null, so it can
        # be excluded from analysis instead of silently counted.
        out = {"sd_score": None, "sd_axis": f"{neg}<->{pos}",
               "sd_skipped": "rater_failed"}
    else:
        out = dict(s)
        out["sd_axis"] = f"{neg}<->{pos}"
        # RECORDED, NOT ENFORCED. An image rating on the wrong side of the axis
        # it was retrieved for is worth seeing in the data -- but W has already
        # confirmed the root word on this image, so treating S as a veto would
        # be one instrument overruling another on the same question, using the
        # very numbers the study needs to keep unbiased.
        out["wrong_pole"] = s["sd_score"] <= WRONG_POLE_MARGIN

    with open(cache_path, "w", encoding="utf-8") as f:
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


def score_path(image_bytes, mime, l1, l2, l3, client):
    """W (the gate) then S (the measurement), for callers that want both.

    `accept` comes from W alone. S is attached for the record and cannot change
    the decision -- see SD_MIN_KEEP. The batch pipeline calls `score_words` and
    `measure_axis` separately so S is paid for once per path; this wrapper is
    for the single-path route in `ui/server.py`, where there is nothing to
    choose between.
    """
    out = score_words(image_bytes, mime, l1, l2, l3, client)
    if out.get("accept"):
        out = dict(out)
        out.update(measure_axis(image_bytes, mime, l1, client))
        out["accept"] = True          # S must not flip a decision W has made
    else:
        out = dict(out)
        out.setdefault("sd_score", None)
    return out
