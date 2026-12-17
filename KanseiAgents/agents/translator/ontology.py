"""
Build the TWO-LEVEL ontology: a fixed set of single kansei roots, five L2
words each. No antonyms, no L3.

    python agents/translator/ontology.py                    # rebuild all 25 paths
    python agents/translator/ontology.py --audit            # R9 + R10 check of the current words
    python agents/translator/ontology.py --candidates retro # replacement options for a root
    python agents/translator/ontology.py --root-candidates supportive  # options for the root itself
    python agents/translator/ontology.py --swap retro puffy=cozy thin=airy [--force]

ADMIN OVERRIDES (data/ontology/overrides.json)
The admin (the project owner) may swap any feature word of any root at any
time. A swap BANS the old word for that root and PINS every branch; every later
rebuild keeps both, so an admin decision is never silently undone by the
corpus. The Lead agent reads the same file: a banned word is never proposed
again for that root.
  banned[root]  never propose again
  pinned[root]  rebuilds keep exactly these five (a swap freezes every branch)
  chosen[root]  the words the admin PICKED -- not merely frozen. The rules
                below are advice for these words, never a reason to replace
                them: `--audit` labels them `admin` instead of flagging them.
                Decision, 2026-10-28: retro's vintage (fails R3), chic (R7
                said no 12 times) and colorful are the admin's choice.

WHY THIS SHAPE
Decision, 2026-10-22: the framework is for rapid prototyping, not exhaustive
coverage. The admin keeps five roots -- classic, fashionable, minimal,
supportive, retro -- drops every opposite pole, and drops the L3 level, so a
path is just (root, L2) and the whole tree is 5 x 5 = 25 nodes. On 2026-10-28
the admin replaced `supportive` (its words were mostly fit and firmness, not
something a shopper sees in a photo) with `sporty` (--root-candidates).

THE RULES (renumbered 2026-10-28 so none is empty; old number in brackets)
  R1 [R4]  a root never appears as an L2 word
  R2 [R6]  a branch never repeats a word
  R3 [R7]  L2 words must be groundable (groundability.py)
  R4 [R8]  an L2 word must not contradict its root (semantic_compat.py)
  R5 [R9]  an L2 word must name a design dimension, not sentiment (kansei_dimension.py)
  R6 [R10] no L2 word is shared between two roots. With 25 nodes every L2 is a
       path of its own, gets its own images and its own design exemplars; a
       word under two roots would make "which root did the user mean" ambiguous
       at exactly the point the poll is trying to pin it down.
  R7 [R11] an L2 word must be a FACET of its root -- a more specific design
       quality a person would mean when they call a shoe that root. R4 only
       rejects contradiction, so on a performance-review corpus `minimal` took
       `gusseted` and `classic` took `affordable`: co-occurring, compatible,
       and not what anyone means by the root. Claude judges the top corpus
       candidates per root (cached in r7_facet_cache.json); the corpus score
       still ranks the survivors, so the words stay grounded in what people
       actually wrote.
  R8 [R12] an L2 word must be PLAIN: understood at a glance by an ordinary
       shopper, including one whose first language is not English. The user
       rejected `rugged` (2026-10-22) as too hard for a general user; R3/R5/R7
       check that a word is depictable, a design dimension and a facet of the
       root, but not whether a shopper would actually use or understand it, so
       jargon (`rockered`) and literary words survived. Claude judges each
       candidate (cached in r8_plain_cache.json) BEFORE the R7 pool is cut,
       so a rejected word's slot goes to the next plain word the corpus ranks.
  R9 [R13] ADVISORY, never automatic: is the word a kansei word -- an impression
       of the shoe's character -- rather than a bare measurement? The admin
       rejected `puffy`, `thin` and `flat` on 2026-10-27 for exactly this. R9
       is scored 1-5 by Claude (cached in r9_kansei_cache.json) and used to
       flag words (--audit) and filter replacements (--candidates); it never
       changes a branch on its own -- only an admin swap does.
  R10 NEW  no two words in ONE branch may be OPPOSITE (one shoe cannot be both:
       retro's chunky + slim) or the SAME design change (a designer would do
       the same thing for both: supportive's stiff + firm). The UI lets a user
       tick several features of one root and the Mesh agent merges their
       exemplars: opposites cancel into the average shoe, and near-synonyms
       give designs that the diversity check calls duplicates. R2/R6 compare
       strings only, R4 compares a word with its root only -- neither sees a
       pair of siblings. Claude judges each pair (cached in
       r10_sibling_cache.json, order-free key). Enforced in a rebuild (a
       conflicting candidate is skipped), in a swap (refused unless
       `--force`, which records an admin override) and reported by --audit.
       Across roots it is not checked: a user always works inside one root.
       Fail-closed: a pair Claude did not judge counts as a conflict and is
       NOT cached, so the next run asks again.
  (The old opposite-roots rule went with the opposite roots.)

Ranking is unchanged: PMI(root, word) * log2(freq(word)), from the cached
corpus the Trend agent already acquired. No crawling, no search spend; R4/R5
only call Claude for words their caches have not judged before.
"""
import csv
import json
import os
import re
import sys
import glob
import math
import warnings
from collections import Counter, defaultdict

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402

from groundability import is_groundable          # noqa: E402  R3
from semantic_compat import filter_compatible    # noqa: E402  R4
from kansei_dimension import filter_dimension    # noqa: E402  R5

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

TOKEN_RE = re.compile(r"[a-z][a-z\-]+")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def load_adjectives():
    """The open adjective vocabulary discovered in the corpus."""
    with open(P.ADJECTIVES_CSV, encoding="utf-8-sig") as f:
        return {row["Adjective"] for row in csv.DictReader(f)}


def scan(roots, vocab):
    """One pass over the cached review pages (data/corpus/).

    Returns (mentions per root, sentence co-occurrence, sentence frequency,
    number of sentences, number of pages). A sentence counts only if it holds
    at least one vocabulary word; nav/header/footer text is dropped first.
    """
    root_set = set(roots)
    vocab = root_set | vocab
    total, base_freq, open_co = Counter(), Counter(), defaultdict(Counter)
    files = glob.glob(os.path.join(P.CORPUS, "*.html"))
    n_sents = 0
    for fp in files:
        html = open(fp, "r", encoding="utf-8", errors="ignore").read()
        soup = BeautifulSoup(html, "lxml")
        for t in soup(["script", "style", "nav", "header", "footer", "noscript", "svg"]):
            t.decompose()
        text = re.sub(r"\s+", " ", soup.get_text(" ").lower())
        for tok in TOKEN_RE.findall(text):
            if tok in root_set:
                total[tok] += 1
        for sent in SENT_SPLIT.split(text):
            present = set(TOKEN_RE.findall(sent)) & vocab
            if not present:
                continue
            n_sents += 1
            for w in present:
                base_freq[w] += 1
            for a in present:
                for b in present:
                    if a != b:
                        open_co[a][b] += 1
    return total, open_co, base_freq, n_sents, len(files)


def balanced_score(cooc, freq_anchor, freq_word, n_sents):
    """PMI(anchor, word) * log2(freq(word)): distinctive AND commonly used."""
    if cooc == 0 or freq_anchor == 0 or freq_word == 0 or n_sents == 0:
        return 0.0
    p_ab = cooc / n_sents
    p_a = freq_anchor / n_sents
    p_b = freq_word / n_sents
    pmi = math.log2(p_ab / (p_a * p_b)) if p_ab > (p_a * p_b) else 0.0
    return pmi * math.log2(max(freq_word, 2))

ROOTS = ["classic", "fashionable", "minimal", "sporty", "retro"]
AXIS = {"classic": "aesthetic", "fashionable": "aesthetic", "minimal": "aesthetic",
        "retro": "aesthetic", "sporty": "aesthetic"}
N_L2 = 5
R4_WINDOW = 200             # candidates per root that R4/R5 judge
R8_POOL = 400              # corpus candidates per root screened for plainness (per-word cache)
R7_POOL = 40               # plain candidates per root shown to the facet judge
R7_CACHE = os.path.join(P.RULES, "r7_facet_cache.json")

R7_PROMPT = """You are curating a footwear kansei (design-feel) ontology for
ordinary shoppers, not athletes or researchers.

ROOT: "{root}"

Below are candidate child words, mined from shoe reviews because they often
appear near the root. Keep a candidate ONLY if it is a more specific design
quality that a shopper could mean when they call a shoe "{root}" -- something a
designer could change (shape, proportion, material, colour, detailing,
construction) to make the shoe read as more "{root}" in that particular way.
Reject words that merely co-occur (price, durability, generic comfort, fit
terms) or that belong to a different root.

Candidates:
{block}

Respond with ONLY JSON, no markdown: {{"keep": ["word", ...]}}"""


R8_CACHE = os.path.join(P.RULES, "r8_plain_cache.json")

R8_MIN = 4                 # keep words scored 4 or 5 on the scale below

R8_PROMPT = """You are rating vocabulary for a shoe design app used by ordinary
shoppers -- not athletes, designers or reviewers. They pick words that describe
how they want a shoe to look and feel.

Rate how easily an ordinary shopper understands each word AS A DESCRIPTION OF
A SHOE, on this fixed scale:
  5  everyday word anyone says about shoes        comfy, light, soft, simple
  4  common style word, clear on a shoe           chunky, sleek, slim, sporty
  3  understood, but mostly reviewer/writer talk  (bookish or vague-ish)
  2  shoe meaning is vague or needs imagination   rugged  (rejected by the user)
  1  technical or industry jargon                 rockered, gusseted

Words:
{block}

Respond with ONLY JSON, no markdown: {{"scores": {{"word": n, ...}}}}"""


def r8_scores(words):
    """{word: 1..5} plainness, cached per word so new candidates are the only
    ones ever sent."""
    cache = {}
    if os.path.exists(R8_CACHE):
        with open(R8_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    todo = [w for w in words if w not in cache]
    for i in range(0, len(todo), 60):
        batch = todo[i:i + 60]
        import semantic_compat as _sc
        out = _sc.llm.ask_json(R8_PROMPT.format(
            block="\n".join(f"- {w}" for w in batch)))
        got = out.get("scores") or {}
        for w in batch:
            try:
                cache[w] = int(got.get(w, 0))
            except (TypeError, ValueError):
                cache[w] = 0
        with open(R8_CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, sort_keys=True)
    return {w: cache.get(w, 0) for w in words}


def r8_plain(words):
    """Subset of `words` scored at least R8_MIN."""
    return {w for w, n in r8_scores(words).items() if n >= R8_MIN}


def r7_facets(root, words):
    """Subset of `words` Claude judges to be facets of `root`. Cached."""
    cache = {}
    if os.path.exists(R7_CACHE):
        with open(R7_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    key = root + "|" + ",".join(sorted(words))
    if key not in cache:
        import semantic_compat as _sc          # brings the runtime bridge in
        out = _sc.llm.ask_json(R7_PROMPT.format(
            root=root, block="\n".join(f"- {w}" for w in words)))
        cache[key] = [w for w in (out.get("keep") or []) if w in words]
        with open(R7_CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, sort_keys=True)
    return set(cache[key])


R9_CACHE = os.path.join(P.RULES, "r9_kansei_cache.json")
R9_OK = 4                  # 4-5: recommended as a kansei word
OVERRIDES = os.path.join(P.ONTOLOGY_DIR, "overrides.json")

R9_PROMPT = """You are rating words for a Kansei Engineering shoe-design app.
A kansei word expresses the IMPRESSION a shoe gives a person -- its character,
mood or style -- in words ordinary shoppers use. A bare measurement (how thick,
how flat, how wide) is a geometry parameter, not a kansei word.

Rate each word, as a description of a shoe, on this fixed scale:
  5  a clear impression of the shoe's character or style   sporty, elegant, vintage
  4  an impression with a clear design reading             chunky, sleek
  3  mostly a physical property, with some impression      (borderline)
  2  a bare size or shape, little impression               thin, flat, puffy
  1  not a description of how the shoe looks or feels
The user rejected "puffy", "thin" and "flat": they read as literal
measurements, not impressions. Apply the same judgement.

Words:
{block}

Respond with ONLY JSON, no markdown: {{"scores": {{"word": n, ...}}}}"""


def r9_scores(words):
    """{word: 1..5} kansei-ness, cached per word."""
    cache = {}
    if os.path.exists(R9_CACHE):
        with open(R9_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    todo = [w for w in words if w not in cache]
    for i in range(0, len(todo), 60):
        batch = todo[i:i + 60]
        import semantic_compat as _sc
        out = _sc.llm.ask_json(R9_PROMPT.format(
            block="\n".join(f"- {w}" for w in batch)))
        got = out.get("scores") or {}
        for w in batch:
            try:
                cache[w] = int(got.get(w, 0))
            except (TypeError, ValueError):
                cache[w] = 0
        with open(R9_CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, sort_keys=True)
    return {w: cache.get(w, 0) for w in words}


R10_CACHE = os.path.join(P.RULES, "r10_sibling_cache.json")
R10_BLOCK = ("opposite", "same")

R10_PROMPT = """You are checking a shoe-design vocabulary. Every pair below is
two feature words under the same root, "{root}". A shopper may tick BOTH, and
one new shoe is then designed to show both.

For each pair answer one label:
  "opposite"  one shoe cannot clearly be both -- making it more of one makes it
              less of the other (chunky + slim, flexible + stiff)
  "same"      a designer would make essentially the SAME change for both, so
              the two designs would look alike (stiff + firm, sleek + streamlined)
  "distinct"  different design changes that can live on one shoe
              (chunky + colorful, clean + elegant)

Pairs:
{block}

Respond with ONLY JSON, no markdown: {{"labels": ["opposite|same|distinct", ...]}}
(one label per pair, in the order listed)"""


def _r10_key(root, a, b):
    a, b = sorted((a.lower(), b.lower()))
    return f"{root.lower()}|{a}|{b}"


def r10_labels(root, pairs, ask=None, prompt=R10_PROMPT):
    """{(a, b): "opposite"|"same"|"distinct"|"unjudged"} for sibling pairs of
    `root`. Cached with an order-free key. A pair the model left out is
    "unjudged" and is NOT cached -- callers treat it as a conflict."""
    ask = ask or (lambda prompt: __import__("semantic_compat").llm.ask_json(prompt))
    cache = {}
    if os.path.exists(R10_CACHE):
        with open(R10_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    todo = [p for p in dict.fromkeys(tuple(p) for p in pairs)
            if _r10_key(root, *p) not in cache]
    for i in range(0, len(todo), 40):
        batch = todo[i:i + 40]
        out = ask(prompt.format(root=root, block="\n".join(
            f'{n}. "{a}" + "{b}"' for n, (a, b) in enumerate(batch, 1))))
        got = out.get("labels") if isinstance(out, dict) else None
        if isinstance(got, list) and len(got) == len(batch):
            for (a, b), lab in zip(batch, got):
                lab = str(lab).strip().lower()
                if lab in ("opposite", "same", "distinct"):
                    cache[_r10_key(root, a, b)] = lab
        with open(R10_CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, sort_keys=True)
    return {tuple(p): cache.get(_r10_key(root, *p), "unjudged") for p in pairs}


def r10_conflicts(root, word, siblings, ask=None):
    """[(sibling, label)] for every sibling `word` may not sit beside."""
    sib = [s for s in siblings if s != word]
    if not sib:
        return []
    lab = r10_labels(root, [(word, s) for s in sib], ask=ask)
    return [(s, lab[(word, s)]) for s in sib
            if lab[(word, s)] in R10_BLOCK + ("unjudged",)]


def load_overrides():
    """{"banned": {root: [words]}, "pinned": {root: [five words]},
        "chosen": {root: [words the admin picked]}, "forced": {root: [notes]}}"""
    if os.path.exists(OVERRIDES):
        with open(OVERRIDES, encoding="utf-8") as f:
            d = json.load(f)
    else:
        d = {}
    d.setdefault("banned", {})
    d.setdefault("pinned", {})
    d.setdefault("chosen", {})
    return d


def save_overrides(d):
    with open(OVERRIDES, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2, sort_keys=True)


def admissible(root, root_set, open_co, base_freq, n_sents, exclude=()):
    """Phase A for one root: corpus candidates through R1/R3/R4/R5/R8/R7.
    `exclude` words never enter the pool (user bans, words taken elsewhere)."""
    exclude = set(exclude)
    cands = []
    for word, cooc in open_co[root].items():
        if word in root_set or word in exclude or not is_groundable(word):  # R1, R3
            continue
        cands.append((word, cooc,
                      balanced_score(cooc, base_freq[root], base_freq[word], n_sents)))
    cands.sort(key=lambda x: -x[2])
    # R4/R5 default to checking only the top 40 and DROPPING the rest (their
    # fail-safe). With R8 and R7 rejecting most of that window, plain words
    # ranked below 40 never got a chance, so the window is widened here. Each
    # judgement is cached, so this costs only the first build.
    cands = filter_dimension(filter_compatible(root, cands, top_k=R4_WINDOW),
                             top_k=R4_WINDOW)                            # R4, R5
    screened = cands[:R8_POOL]
    plain = r8_plain([c[0] for c in screened])                         # R8
    pool = [c for c in screened if c[0] in plain][:R7_POOL]
    keep = r7_facets(root, [c[0] for c in pool])                       # R7
    return [c for c in pool if c[0] in keep]


def build(roots, open_co, base_freq, n_sents):
    root_set = set(roots)
    # THREE PHASES, so no root wins a word just by being processed first.
    # A per-root greedy loop let `fashionable` (fallback, co-occurrence 0) take
    # `chunky` before `retro` -- whose strongest word it is (35 co-occurrences,
    # the highest score in the tree) -- was even considered.

    ov = load_overrides()
    # A. every root's admissible candidates, through R1/R3/R4/R5/R8/R7,
    #    minus the words the user banned for that root
    accepted = {root: admissible(root, root_set, open_co, base_freq, n_sents,
                                 exclude=ov["banned"].get(root, []))
                for root in roots}

    # A2. a root the user curated keeps exactly the user's five words
    claimed, picked = set(), {r: [] for r in roots}
    for root, words in ov["pinned"].items():
        if root not in picked:
            continue
        for w in words:
            c = open_co[root].get(w, 0)
            picked[root].append((w, c, balanced_score(c, base_freq[root],
                                                       base_freq[w], n_sents)))
            claimed.add(w)

    # B. contested words go to the root they score highest under (R6)
    offers = sorted(((score, root, word, cooc)
                     for root in roots for word, cooc, score in accepted[root]),
                    key=lambda x: -x[0])
    for score, root, word, cooc in offers:
        if word not in claimed and len(picked[root]) < N_L2 \
                and not r10_conflicts(root, word, [p[0] for p in picked[root]]):  # R10
            picked[root].append((word, cooc, score))
            claimed.add(word)

    # C. LAST RESORT, only after every root has had its co-occurring words: the
    # root co-occurs with too few words (fashionable: 48 in the whole corpus).
    # Draw from the corpus vocabulary by overall frequency, through EVERY rule
    # including R7, so a word still has to be a plain facet of this root.
    # Written with co-occurrence 0 so the thinner evidence stays visible.
    for root in roots:
        if len(picked[root]) >= N_L2:
            continue
        glob_c = sorted(((w, 0, float(f)) for w, f in base_freq.items()
                         if f >= 5 and w not in root_set and w not in claimed
                         and w not in open_co[root] and is_groundable(w)),
                        key=lambda x: -x[2])
        glob_c = filter_dimension(filter_compatible(root, glob_c, top_k=R4_WINDOW),
                                  top_k=R4_WINDOW)
        plain = r8_plain([c[0] for c in glob_c])
        pool = [c for c in glob_c if c[0] in plain][:R7_POOL]
        keep = r7_facets(root, [c[0] for c in pool])
        for word, _c, _f in pool:
            if len(picked[root]) == N_L2:
                break
            if word in keep and word not in claimed \
                    and not r10_conflicts(root, word, [p[0] for p in picked[root]]):
                picked[root].append((word, 0, 0.0))
                claimed.add(word)

    rows, short = [], []
    for root in roots:
        if len(picked[root]) < N_L2:
            short.append(f"{root}: {len(picked[root])}/{N_L2}")
        for word, cooc, score in sorted(picked[root], key=lambda x: -x[2]):
            rows.append([root, word, "", cooc, f"{score:.2f}", 0, "0"])
    return rows, short


def main(roots):
    # pinned words may be user choices outside the discovered vocabulary; scan
    # them too, so their co-occurrence evidence is real rather than 0
    pinned = {w for ws in load_overrides()["pinned"].values() for w in ws}
    adj = load_adjectives() | set(roots) | pinned
    total, open_co, base_freq, n_sents, nfiles = scan(roots, adj)
    print(f"scanned {nfiles} cached pages, {n_sents} sentences")
    rows, short = build(roots, open_co, base_freq, n_sents)

    # Same file names and columns as before, so every reader keeps working:
    # Opposite is empty, L3 and the L2_L3 columns are empty/zero.
    ranked = sorted(roots, key=lambda r: -total.get(r, 0))
    with open(P.L1_CSV, "w", newline="",
              encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Positive", "Opposite", "Axis",
                    "Freq_Positive", "Freq_Opposite", "Freq_Total"])
        for i, r in enumerate(ranked, 1):
            w.writerow([i, r, "", AXIS.get(r, "aesthetic"),
                        total.get(r, 0), 0, total.get(r, 0)])
    with open(P.FREQUENCY_CSV, "w", newline="",
              encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Positive", "Opposite", "Axis",
                    "Freq_Positive", "Freq_Opposite", "Freq_Total"])
        for i, r in enumerate(ranked, 1):
            w.writerow([i, r, "", AXIS.get(r, "aesthetic"),
                        total.get(r, 0), 0, total.get(r, 0)])
    with open(P.ONTOLOGY_CSV, "w", newline="",
              encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["L1", "L2", "L3", "L1_L2_cooccur", "L1_L2_score",
                    "L2_L3_cooccur", "L2_L3_score"])
        w.writerows(rows)
    with open(P.RELEVANCE_CSV, "w", newline="",
              encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["L1", "Word", "Cooccur", "Balanced_Score", "Rank"])
        for r in roots:
            sc = sorted(((wd, n, balanced_score(n, base_freq[r], base_freq[wd], n_sents))
                         for wd, n in open_co[r].items() if wd not in roots),
                        key=lambda x: -x[2])[:10]
            for i, (wd, n, s) in enumerate(sc, 1):
                w.writerow([r, wd, n, f"{s:.3f}", i])

    print(f"\n{len(rows)} paths over {len(roots)} roots")
    for r in roots:
        print(f"  {r:12} ({total.get(r, 0):5} mentions)  ->  "
              + ", ".join(x[1] for x in rows if x[0] == r))
    if short:
        print("  SHORT: " + "; ".join(short))
    # a root with no poll gets its Your take reference set built in the
    # background (admin 2026-12-17); it stays locked in the UI until then
    try:
        import reference_set
        for r in reference_set.roots_without_poll():
            print(f"  {r}: no Your take yet -> reference set {reference_set.start(r)}")
    except Exception as e:
        print(f"  could not start the reference sets: {type(e).__name__}: {e}")


def current_tree():
    """{root: [L2 words]} from the ontology CSV, in file order."""
    tree = {}
    with open(P.ONTOLOGY_CSV, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            tree.setdefault(r["L1"], []).append(r["L2"])
    return tree


def audit(ask=None):
    """R9 and R10 over the current words. Words the admin chose are labelled
    `admin` and never flagged: the rules advise, the admin decides.
    Returns (flagged words, flagged sibling pairs)."""
    tree = current_tree()
    ov = load_overrides()
    chosen = {(r, w) for r, ws in ov["chosen"].items() for w in ws}
    forced = {(r, tuple(sorted(p))) for r, ps in ov.get("forced", {}).items()
              for p in ps}
    sc = r9_scores([w for ws in tree.values() for w in ws])
    print("R9 kansei score (5 = clear impression, 1-2 = bare measurement)\n")
    for root, ws in tree.items():
        print(f"  {root:12} " + "  ".join(
            f"{w}={sc[w]}" + ("(admin)" if (root, w) in chosen
                              else "" if sc[w] >= R9_OK else "!") for w in ws))
    flagged = [(r, w) for r, ws in tree.items() for w in ws
               if sc[w] < R9_OK and (r, w) not in chosen]
    print(f"\n{len(flagged)} word(s) below {R9_OK}: "
          + (", ".join(f"{r}/{w}" for r, w in flagged) or "none"))

    print("\nR10 sibling pairs that cannot share a branch\n")
    pairs = []
    for root, ws in tree.items():
        sib = [(a, b) for i, a in enumerate(ws) for b in ws[i + 1:]]
        for (a, b), lab in r10_labels(root, sib, ask=ask).items():
            if lab in R10_BLOCK + ("unjudged",):
                tag = " (admin override)" if (root, tuple(sorted((a, b)))) in forced else ""
                print(f"  {root:12} {a} + {b}: {lab}{tag}")
                if not tag:
                    pairs.append((root, a, b, lab))
    print(f"\n{len(pairs)} pair(s) to resolve" if pairs else "  none")
    return flagged, pairs


PROPOSE_PROMPT = """You help curate a Kansei Engineering vocabulary for a shoe
design app used by ordinary shoppers.

ROOT: "{root}"

List {n} everyday words a shopper would use for a shoe that is "{root}" --
words for the IMPRESSION the shoe gives (its character, mood or style), each a
distinct facet of "{root}" that a designer could make stronger or weaker
through shape, material, colour or detailing, and that a shopper can SEE in a
photo of the shoe. Every word must be a different design change from the
others: no two near-synonyms, no two opposites.

Do NOT list: bare measurements (thin, flat, wide, thick), price or durability
words, technical jargon, the root itself, or any of these: {avoid}.

Respond with ONLY JSON, no markdown: {{"words": ["word", ...]}}"""


def propose(root, avoid, n=15):
    """Claude's suggestions for a root: used where the corpus is thin on style
    vocabulary (it is mostly performance reviews). Every suggestion is still
    checked by the rules and shown with its corpus evidence."""
    import semantic_compat as _sc
    out = _sc.llm.ask_json(PROPOSE_PROMPT.format(
        root=root, n=n, avoid=", ".join(sorted(avoid)) or "-"))
    return [str(w).strip().lower() for w in (out.get("words") or [])
            if str(w).strip()]


def candidates(root, n=12):
    """Replacement options for one root, from two sources:
      corpus    co-occurs with the root and passes R1-R8 incl. the R7 facet
                judge -- strongest evidence
      proposed  suggested by Claude, then checked by R3/R4/R5/R8/R9; shown
                with how often the corpus mentions it (0 = no corpus evidence)
    The user chooses; nothing is changed here."""
    tree = current_tree()
    ov = load_overrides()
    roots = list(tree)
    used = {w for ws in tree.values() for w in ws}
    banned = set(ov["banned"].get(root, []))
    exclude = used | banned

    proposed = [w for w in propose(root, exclude | set(roots)) if w not in exclude
                and w not in roots and re.fullmatch(r"[a-z][a-z\-]+", w)]
    _total, open_co, base_freq, n_sents, _n = scan(
        roots, load_adjectives() | set(roots) | set(proposed))

    corpus = admissible(root, set(roots), open_co, base_freq, n_sents, exclude=exclude)
    corpus_words = {c[0] for c in corpus}
    # R3 is a WordNet heuristic built to strip corpus noise; on Claude's style
    # suggestions it misfires (it rejects `vintage`, `old-school`). For these it
    # is reported, not enforced -- R4, R5 and R9 still apply.
    prop = [w for w in proposed if w not in corpus_words]
    prop_rows = [(w, open_co[root].get(w, 0), float(base_freq[w])) for w in prop]
    prop_rows = filter_dimension(filter_compatible(root, prop_rows, top_k=R4_WINDOW),
                                 top_k=R4_WINDOW)                        # R4, R5

    words = [c[0] for c in corpus] + [c[0] for c in prop_rows]
    k8, k9 = r8_scores(words), r9_scores(words)
    corpus = sorted([c for c in corpus if k8[c[0]] >= R8_MIN and k9[c[0]] >= R9_OK],
                    key=lambda c: -c[2])
    # proposals: R9 must hold; R8 is shown so the admin can judge plainness
    prop_rows = sorted([c for c in prop_rows if k9[c[0]] >= R9_OK],
                       key=lambda c: (-k8[c[0]], -c[2]))

    # R10 against the branch as it stands: the admin sees which current word an
    # option would clash with, and so which word it can only replace
    current = tree.get(root, [])
    shown = [c[0] for c in corpus[:n]] + [c[0] for c in prop_rows[:n]]
    lab = r10_labels(root, [(w, s) for w in shown for s in current])

    def clash(w):
        return ", ".join(f"{lab[(w, s)]}:{s}" for s in current
                         if lab[(w, s)] != "distinct") or "-"

    print(f"replacement options for {root}")
    print(f"  current: {', '.join(current)}")
    print(f"  banned:  {', '.join(sorted(banned)) or '-'}\n")
    print("source\tword\tcooccur_with_root\tcorpus_mentions\tplain(R8)\tkansei(R9)"
          "\tgroundable(R3)\tclashes(R10)")
    for w, c, _sc in corpus[:n]:
        print(f"corpus\t{w}\t{c}\t{base_freq[w]}\t{k8[w]}\t{k9[w]}\tpass\t{clash(w)}")
    for w, c, _f in prop_rows[:n]:
        print(f"proposed\t{w}\t{c}\t{base_freq[w]}\t{k8[w]}\t{k9[w]}\t"
              f"{'pass' if is_groundable(w) else 'fail (shown only)'}\t{clash(w)}")
    return corpus[:n], prop_rows[:n]


ROOT_PROPOSE_PROMPT = """You help curate a Kansei Engineering vocabulary for a
shoe design app used by ordinary shoppers. A ROOT is the first word a shopper
picks: the overall impression they want a shoe to give.

The root "{old}" is being replaced. The roots that stay are: {keep}.

List {n} replacement roots, as JSON lists:
  "kin"   visual words for what "{old}" meant -- a shoe that LOOKS the part
  "other" other style directions a shopper picks shoes by
Every root must be an everyday word for an IMPRESSION a shopper can SEE in a
photo of the shoe, broad enough to hold five more specific design words, and
neither the same idea as nor the opposite of a root that stays.

Do NOT list: bare measurements (thin, flat, wide, thick), comfort or fit words,
price or durability words, technical jargon, or any of these: {avoid}.

Respond with ONLY JSON, no markdown: {{"kin": ["word", ...], "other": ["word", ...]}}"""

ROOT_PAIR_PROMPT = """You are checking the ROOTS of a shoe-design vocabulary
("{root}"). A shopper picks ONE root as the overall impression they want, so
two roots must be clearly different choices. For each pair answer one label:
  "opposite"  two poles of one scale (classic + trendy)
  "same"      a shopper would mean essentially the same shoe by both
  "distinct"  different impressions
Pairs:
{block}

Respond with ONLY JSON, no markdown: {{"labels": ["opposite|same|distinct", ...]}}
(one label per pair, in the order listed)"""


def root_candidates(old, n=20, ask=None):
    """Options for replacing a whole ROOT. Claude proposes (kin of the old
    root, other directions); each is checked like a root must be: R8 plain,
    R9 an impression, R1/R6 not a feature word anywhere, and -- R10 at root
    level -- neither the same as nor the opposite of a root that stays (the
    opposite poles were dropped 2026-10-22). Corpus evidence is shown: how
    often reviews say it, and how many corpus words co-occur with it 3+
    times (the pool its five feature words would come from).
    The admin chooses; nothing is changed here."""
    import semantic_compat as _sc
    ask = ask or _sc.llm.ask_json
    tree = current_tree()
    keep = [r for r in tree if r != old]
    used = {w for ws in tree.values() for w in ws} | set(tree)
    out = ask(ROOT_PROPOSE_PROMPT.format(old=old, keep=", ".join(keep), n=n,
                                         avoid=", ".join(sorted(used))))
    kin = {}
    for side in ("kin", "other"):
        for w in out.get(side) or []:
            w = str(w).strip().lower()
            if re.fullmatch(r"[a-z][a-z\-]+", w) and w not in kin:
                kin[w] = side
    words = [w for w in kin if w not in used]

    total, open_co, _bf, _n, _f = scan(keep + words, load_adjectives())
    k8, k9 = r8_scores(words), r9_scores(words)
    lab = r10_labels("(roots)", [(w, r) for w in words for r in keep],
                     ask=ask, prompt=ROOT_PAIR_PROMPT)
    rows = []
    for w in words:
        clash = ", ".join(f"{lab[(w, r)]}:{r}" for r in keep
                          if lab[(w, r)] != "distinct") or "-"
        pool = sum(1 for x, c in open_co[w].items()
                   if c >= 3 and x not in tree and is_groundable(x))
        ok = k8[w] >= R8_MIN and k9[w] >= R9_OK and clash == "-"
        rows.append((w, kin[w], total.get(w, 0), pool, k8[w], k9[w], clash, ok))
    rows.sort(key=lambda r: (not r[7], r[1] != "kin", -r[2]))
    print(f"replacement roots for {old} (kept: {', '.join(keep)})\n")
    print("word\tkind\tcorpus_mentions\tcooccur_pool(3+)\tplain(R8)\tkansei(R9)"
          "\tclashes(R10 roots)\tpasses")
    for w, k, t, p, a, b, c, ok in rows:
        print(f"{w}\t{k}\t{t}\t{p}\t{a}\t{b}\t{c}\t{'yes' if ok else 'no'}")
    return rows


def swap_check(root, words, new, ask=None):
    """R10 for a swap: every NEW word against every other word the branch will
    hold (the new ones included). Returns [(new, other, label)]."""
    bad, seen = [], set()
    for w in new:
        for s, lab in r10_conflicts(root, w, words, ask=ask):
            k = tuple(sorted((w, s)))
            if k not in seen:
                seen.add(k)
                bad.append((w, s, lab))
    return bad


def swap(root, pairs, force=False, ask=None):
    """Replace feature words of one root: pairs = [(old, new), ...].
    R10 refuses a swap that puts opposite or near-synonym words in one branch;
    `force` applies it anyway and records the pair as an admin override."""
    tree = current_tree()
    words = list(tree[root])
    for old, new in pairs:
        if old not in words:
            raise SystemExit(f"{old!r} is not a feature word of {root}")
        if any(new in ws for ws in tree.values()) or \
                [n for _o, n in pairs].count(new) > 1:
            raise SystemExit(f"{new!r} is already used in the tree (R6)")
        words[words.index(old)] = new
    new_words = [n for _o, n in pairs]
    bad = swap_check(root, words, new_words, ask=ask)
    if bad and not force:
        raise SystemExit("R10 refuses this swap -- these words cannot share the "
                         f"{root} branch:\n" + "\n".join(
                             f"  {a} + {b}: {lab}" for a, b, lab in bad)
                         + "\nchoose other words, or add --force to keep them "
                           "as an admin decision")
    ov = load_overrides()
    old_words = {o for o, _n in pairs}
    forced = [p for p in ov.get("forced", {}).get(root, []) if not set(p) & old_words]
    forced += [sorted((a, b)) for a, b, _l in bad]
    if forced or root in ov.get("forced", {}):
        ov.setdefault("forced", {})[root] = forced
    # the new words are the admin's own picks (rules advise, the admin decides)
    ov["chosen"][root] = sorted((set(ov["chosen"].get(root, [])) - old_words)
                                | set(new_words))
    # Freeze every OTHER branch as it stands. Without this the rebuild below
    # re-derives them, and a swap leaks: on 2026-10-27 freeing `thin` from retro
    # let minimal take it, and the extra vocabulary shifted fashionable's
    # ranking. A swap changes one branch, never its neighbours.
    for r, ws in tree.items():
        ov["pinned"].setdefault(r, ws)
    banned = set(ov["banned"].get(root, [])) | {o for o, _ in pairs}
    ov["banned"][root] = sorted(banned - set(words))
    ov["pinned"][root] = words
    save_overrides(ov)

    # images on the removed paths no longer illustrate anything
    import image_vetting as T
    removed = {o for o, _ in pairs}
    with T.image_table_lock("ontology.swap"):
        if os.path.exists(P.IMAGES_TSV):
            with open(P.IMAGES_TSV, encoding="utf-8-sig") as f:
                rd = csv.DictReader(f, delimiter="\t")
                fields, rows = rd.fieldnames, list(rd)
            keep = [r for r in rows if not (r["L1"] == root and r["L2"] in removed)]
            if len(keep) != len(rows):
                with open(P.IMAGES_TSV, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.DictWriter(f, fieldnames=fields, delimiter="\t",
                                       extrasaction="ignore")
                    w.writeheader()
                    w.writerows(keep)
            print(f"image rows removed for {root}/{sorted(removed)}: {len(rows) - len(keep)}")
    print(f"{root}: banned {ov['banned'][root]}, pinned {words}; rebuilding...")
    main(list(tree))


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--audit"]:
        audit()
    elif args[:1] == ["--candidates"] and len(args) == 2:
        candidates(args[1].lower())
    elif args[:1] == ["--root-candidates"] and len(args) == 2:
        root_candidates(args[1].lower())
    elif args[:1] == ["--swap"] and len(args) >= 3:
        force = "--force" in args
        swap(args[1].lower(), [tuple(a.lower().split("=", 1)) for a in args[2:]
                               if a != "--force"], force=force)
    else:
        main([w.lower() for w in args] or ROOTS)
