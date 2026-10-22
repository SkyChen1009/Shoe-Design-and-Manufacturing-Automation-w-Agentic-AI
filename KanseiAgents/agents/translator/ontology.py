"""
Build the TWO-LEVEL ontology: a fixed set of single kansei roots, five L2
words each. No antonyms, no L3.

    python agents/translator/ontology.py                    # the decided roots
    python agents/translator/ontology.py classic retro ...  # any other set

WHY THIS SHAPE
Decision, 2026-10-22: the framework is for rapid prototyping, not exhaustive
coverage. The user keeps five roots -- classic, fashionable, minimal,
supportive, retro -- drops every opposite pole, and drops the L3 level, so a
path is just (root, L2) and the whole tree is 5 x 5 = 25 nodes.

WHAT IS KEPT FROM THE OLD RULES
  R4  a root never appears as an L2 word
  R6  a branch never repeats a word
  R7  L2 words must be groundable (groundability.py)
  R8  an L2 word must not contradict its root (semantic_compat.py)
  R9  an L2 word must name a design dimension, not sentiment (kansei_dimension.py)
  NEW R11  an L2 word must be a FACET of its root -- a more specific design
       quality a person would mean when they call a shoe that root. R8 only
       rejects contradiction, so on a performance-review corpus `minimal` took
       `gusseted` and `classic` took `affordable`: co-occurring, compatible,
       and not what anyone means by the root. Claude judges the top corpus
       candidates per root (cached in r11_facet_cache.json); the corpus score
       still ranks the survivors, so the words stay grounded in what people
       actually wrote.
  NEW R12  an L2 word must be PLAIN: understood at a glance by an ordinary
       shopper, including one whose first language is not English. The user
       rejected `rugged` (2026-10-22) as too hard for a general user; R7/R9/R11
       check that a word is depictable, a design dimension and a facet of the
       root, but not whether a shopper would actually use or understand it, so
       jargon (`rockered`) and literary words survived. Claude judges each
       candidate (cached in r12_plain_cache.json) BEFORE the R11 pool is cut,
       so a rejected word's slot goes to the next plain word the corpus ranks.
  NEW R10  no L2 word is shared between two roots. With 25 nodes every L2 is a
       path of its own, gets its own images and its own design exemplars; a
       word under two roots would make "which root did the user mean" ambiguous
       at exactly the point the poll is trying to pin it down.
WHAT IS DROPPED
  R5  (opposite roots share no children) -- there are no opposite roots.

Ranking is unchanged: PMI(root, word) * log2(freq(word)), from the cached
corpus the Trend agent already acquired. No crawling, no search spend; R8/R9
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

from groundability import is_groundable          # noqa: E402  R7
from semantic_compat import filter_compatible    # noqa: E402  R8
from kansei_dimension import filter_dimension    # noqa: E402  R9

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

ROOTS = ["classic", "fashionable", "minimal", "supportive", "retro"]
AXIS = {"classic": "aesthetic", "fashionable": "aesthetic", "minimal": "aesthetic",
        "retro": "aesthetic", "supportive": "performance"}
N_L2 = 5
R8_WINDOW = 200             # candidates per root that R8/R9 judge
R12_POOL = 400              # corpus candidates per root screened for plainness (per-word cache)
R11_POOL = 40               # plain candidates per root shown to the facet judge
R11_CACHE = os.path.join(P.RULES, "r11_facet_cache.json")

R11_PROMPT = """You are curating a footwear kansei (design-feel) ontology for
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


R12_CACHE = os.path.join(P.RULES, "r12_plain_cache.json")

R12_MIN = 4                 # keep words scored 4 or 5 on the scale below

R12_PROMPT = """You are rating vocabulary for a shoe design app used by ordinary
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


def r12_scores(words):
    """{word: 1..5} plainness, cached per word so new candidates are the only
    ones ever sent."""
    cache = {}
    if os.path.exists(R12_CACHE):
        with open(R12_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    todo = [w for w in words if w not in cache]
    for i in range(0, len(todo), 60):
        batch = todo[i:i + 60]
        import semantic_compat as _sc
        out = _sc.llm.ask_json(R12_PROMPT.format(
            block="\n".join(f"- {w}" for w in batch)))
        got = out.get("scores") or {}
        for w in batch:
            try:
                cache[w] = int(got.get(w, 0))
            except (TypeError, ValueError):
                cache[w] = 0
        with open(R12_CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, sort_keys=True)
    return {w: cache.get(w, 0) for w in words}


def r12_plain(words):
    """Subset of `words` scored at least R12_MIN."""
    return {w for w, n in r12_scores(words).items() if n >= R12_MIN}


def r11_facets(root, words):
    """Subset of `words` Claude judges to be facets of `root`. Cached."""
    cache = {}
    if os.path.exists(R11_CACHE):
        with open(R11_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    key = root + "|" + ",".join(sorted(words))
    if key not in cache:
        import semantic_compat as _sc          # brings the runtime bridge in
        out = _sc.llm.ask_json(R11_PROMPT.format(
            root=root, block="\n".join(f"- {w}" for w in words)))
        cache[key] = [w for w in (out.get("keep") or []) if w in words]
        with open(R11_CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, sort_keys=True)
    return set(cache[key])


def build(roots, open_co, base_freq, n_sents):
    root_set = set(roots)
    # THREE PHASES, so no root wins a word just by being processed first.
    # A per-root greedy loop let `fashionable` (fallback, co-occurrence 0) take
    # `chunky` before `retro` -- whose strongest word it is (35 co-occurrences,
    # the highest score in the tree) -- was even considered.

    # A. every root's admissible candidates, through R4/R7/R8/R9/R12/R11
    accepted = {}
    for root in roots:
        cands = []
        for word, cooc in open_co[root].items():
            if word in root_set or not is_groundable(word):           # R4, R7
                continue
            cands.append((word, cooc,
                          balanced_score(cooc, base_freq[root], base_freq[word], n_sents)))
        cands.sort(key=lambda x: -x[2])
        # R8/R9 default to checking only the top 40 and DROPPING the rest
        # (their fail-safe). With R12 and R11 now rejecting most of that
        # window, plain words ranked below 40 never got a chance and three
        # roots ran short, so the window is widened here. Each judgement is
        # cached, so this costs only the first build.
        cands = filter_dimension(filter_compatible(root, cands, top_k=R8_WINDOW),
                                 top_k=R8_WINDOW)                        # R8, R9
        screened = cands[:R12_POOL]
        plain = r12_plain([c[0] for c in screened])                     # R12
        pool = [c for c in screened if c[0] in plain][:R11_POOL]
        keep = r11_facets(root, [c[0] for c in pool])                   # R11
        accepted[root] = [c for c in pool if c[0] in keep]

    # B. contested words go to the root they score highest under (R10)
    claimed, picked = set(), {r: [] for r in roots}
    offers = sorted(((score, root, word, cooc)
                     for root in roots for word, cooc, score in accepted[root]),
                    key=lambda x: -x[0])
    for score, root, word, cooc in offers:
        if word not in claimed and len(picked[root]) < N_L2:
            picked[root].append((word, cooc, score))
            claimed.add(word)

    # C. LAST RESORT, only after every root has had its co-occurring words: the
    # root co-occurs with too few words (fashionable: 48 in the whole corpus).
    # Draw from the corpus vocabulary by overall frequency, through EVERY rule
    # including R11, so a word still has to be a plain facet of this root.
    # Written with co-occurrence 0 so the thinner evidence stays visible.
    for root in roots:
        if len(picked[root]) >= N_L2:
            continue
        glob_c = sorted(((w, 0, float(f)) for w, f in base_freq.items()
                         if f >= 5 and w not in root_set and w not in claimed
                         and w not in open_co[root] and is_groundable(w)),
                        key=lambda x: -x[2])
        glob_c = filter_dimension(filter_compatible(root, glob_c, top_k=R8_WINDOW),
                                  top_k=R8_WINDOW)
        plain = r12_plain([c[0] for c in glob_c])
        pool = [c for c in glob_c if c[0] in plain][:R11_POOL]
        keep = r11_facets(root, [c[0] for c in pool])
        for word, _c, _f in pool:
            if len(picked[root]) == N_L2:
                break
            if word in keep and word not in claimed:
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
    adj = load_adjectives() | set(roots)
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


if __name__ == "__main__":
    main([w.lower() for w in sys.argv[1:]] or ROOTS)
