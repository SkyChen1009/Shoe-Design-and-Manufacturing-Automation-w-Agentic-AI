"""
Bottom-up L1 derivation (standard Kansei Engineering, steps 2-4).

Pipeline:
  1. Read the cached corpus (the 16,653 descriptions).
  2. Extract candidate kansei adjectives:
       - token appears in text, mostly-lowercase (not a proper noun)
       - WordNet confirms it has an ADJECTIVE sense (drops nouns/verbs like
         'payment', 'synthetic-as-noun', 'vary')
  3. Rank candidates by corpus frequency.
  4. Antonym-pair them:
       - primary: WordNet lemma antonyms
       - fallback: curated sneaker-domain antonym map for words WordNet misses
  5. Rank the resulting bipolar pairs by combined corpus frequency, take top 20.
  6. Cross-check against the assigned 40 (validation only) and write:
       - kansei_L1_derived.csv   (the data-chosen 20 pairs, ranked)
       - kansei_L1_candidates.csv (all ranked candidate adjectives, auditable)
       - kansei_L1_crosscheck.csv (derived vs assigned overlap report)

No frequency is invented; everything is counted from cache.
"""
import os
import re
import csv
import glob
import warnings
from collections import Counter
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

import nltk
try:
    from nltk.corpus import wordnet as wn
    wn.synsets("test", pos=wn.ADJ)
except Exception:
    nltk.download("wordnet", quiet=True)
    from nltk.corpus import wordnet as wn
from nltk.stem import WordNetLemmatizer
_LEM = WordNetLemmatizer()


def lemma_adj(word):
    """Collapse comparative/superlative adjective forms: softer->soft, thinnest->thin."""
    base = _LEM.lemmatize(word, pos="a")
    if base != word:
        return base
    # WordNet lemmatizer misses many -er/-est; try manual strip + validate
    for suf, repl in (("est", ""), ("er", ""), ("iest", "y"), ("ier", "y")):
        if word.endswith(suf):
            cand = word[: -len(suf)] + repl
            if wn.synsets(cand, pos=wn.ADJ):
                return cand
            if wn.synsets(cand + "e", pos=wn.ADJ):  # larg->large
                return cand + "e"
    return word

from lexicon import PAIRS as ASSIGNED_PAIRS, VARIANTS

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Shared data root: walk up to the `.kansei_root` marker, so this file does not
# care how deeply its agent folder nests it.
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p
OUT_DIR = ROOT_DIR
CACHE_DIR = os.path.join(ROOT_DIR, "TrendMarketIntelligenceAgent",
                         "crawler", "cache")   # acquired by Trend, read-only here
CASED_RE = re.compile(r"[A-Za-z][A-Za-z\-]{2,}")

# functional / spec words that are adjectives in WordNet but are NOT kansei
# (perceptual-emotional). Kansei = how it FEELS/LOOKS, not what it IS made of.
NON_KANSEI = set("""
synthetic rubber leather mesh knit textile foam plastic metal cotton nylon
available previous next various several overall general specific standard
regular normal typical common usual similar different additional extra
male female mens womens kids unisex adult youth left right front back top
top-rated recommended popular latest newest current recent online free
first second third final total whole entire full empty single double multi
digital electronic mechanical thermal medical surgical clinical
same other certain sure likely possible probable actual real true false
main major minor primary secondary key core basic essential
daily weekly monthly annual seasonal
""".split())

# domain antonyms WordNet does not reliably give for sneaker kansei
DOMAIN_ANTONYMS = {
    "comfortable": "stiff", "cushioned": "firm", "soft": "hard",
    "breathable": "hot", "supportive": "unstable", "stable": "wobbly",
    "flexible": "rigid", "lightweight": "heavy", "light": "heavy",
    "sleek": "bulky", "slim": "chunky", "clean": "busy",
    "minimalist": "ornate", "premium": "cheap", "retro": "modern",
    "classic": "trendy", "durable": "flimsy", "responsive": "sluggish",
    "grippy": "slippery", "roomy": "narrow", "wide": "narrow",
    "padded": "thin", "plush": "firm", "bold": "subtle",
    "colorful": "muted", "shiny": "matte", "smooth": "textured",
    "elegant": "sporty", "versatile": "specialized",
    # aesthetic-axis antonyms WordNet misses (all poles verified present in corpus)
    "sleek": "bulky", "minimalist": "ornate", "chunky": "slim",
    "retro": "futuristic", "clean": "busy", "bold": "subtle",
    "iconic": "generic", "streamlined": "boxy", "understated": "flashy",
    "timeless": "trendy", "vintage": "modern", "sophisticated": "plain",
    "colorful": "muted", "shiny": "matte", "sporty": "elegant",
}


# degree adverbs: a following word that is graded by these is almost surely a
# gradable (kansei) adjective. "very soft", "quite stiff", "really comfortable".
DEGREE_ADV = {"very", "quite", "really", "so", "too", "extremely", "fairly",
              "slightly", "incredibly", "super", "pretty", "highly", "somewhat",
              "remarkably", "surprisingly", "reasonably", "notably", "a bit",
              "rather", "insanely", "ultra"}

# product nouns: "X <noun>" where X is a pre-nominal modifier -> descriptive adj.
PRODUCT_NOUN = {"shoe", "shoes", "sneaker", "sneakers", "upper", "midsole",
                "outsole", "sole", "fit", "feel", "ride", "look", "design",
                "cushioning", "foam", "toe", "heel", "tongue", "laces",
                "material", "build", "silhouette", "profile", "styling",
                "colorway", "aesthetic", "construction", "support", "platform"}

# irregular comparatives/superlatives + gradable quantifiers to always drop
COMPARATIVE_STOP = {"more", "most", "less", "least", "better", "best", "worse",
                    "worst", "higher", "highest", "lower", "lowest", "bigger",
                    "biggest", "smaller", "smallest", "wider", "widest",
                    "narrower", "narrowest", "further", "furthest", "older",
                    "newer", "much", "many", "few", "fewer", "high", "low"}

FUNCTION_STOP = {"out", "all", "some", "any", "each", "every", "such", "same",
                 "other", "another", "like", "unlike", "just", "even", "only",
                 "new", "old", "first", "last", "next", "own", "able", "sure",
                 "certain", "possible", "true", "false", "real", "main", "whole",
                 "found", "lost", "worn", "running", "standing", "walking",
                 "overall", "actual", "current", "usual", "similar", "several",
                 "single", "double", "left", "right", "front", "back", "top",
                 "safe", "fair", "unfair", "even", "uneven", "free", "full"}

# generic evaluatives (not perceptual - they judge, don't describe a sensation)
GENERIC_EVAL_STOP = {"good", "bad", "great", "poor", "nice", "fine", "well",
                     "ill", "right", "wrong", "correct", "perfect", "decent",
                     "excellent", "amazing", "awesome", "terrible", "awful",
                     "positive", "negative", "neutral", "okay", "ok", "solid",
                     "impressive", "disappointing", "worthy", "worth"}

# pure spatial / quantity / temporal dimensions (measurable, not sensory-emotive)
DIMENSION_STOP = {"top", "side", "bottom", "middle", "center", "long", "short",
                  "much", "little", "big", "small", "large", "slight", "still",
                  "moving", "cut", "rough-cut", "tall", "deep", "shallow",
                  "far", "near", "close", "open", "closed", "extra", "half",
                  "quick", "fast", "slow", "early", "late", "recent",
                  "full", "empty", "internal", "external", "inner", "outer",
                  "upper", "lower", "wide"}


# aesthetic marker words: presence signals style/design writing vs performance
AESTHETIC_MARKERS = ("sleek", "retro", "minimalist", "chunky", "bold", "iconic",
                     "elegant", "vintage", "futuristic", "bulky", "sophisticated",
                     "streamlined", "understated", "timeless", "stylish", "edgy",
                     "sleekness", "aesthetic", "silhouette", "clean-looking")


def select_axis_files(axis, density_threshold=4.0):
    """
    Split cached pages by aesthetic-word density instead of by source, because
    review 'guide' pages turned out to be mostly performance text. A page whose
    aesthetic-marker density >= threshold (hits per 1000 words) is 'aesthetic';
    all others are 'performance'. This yields a genuinely style-focused corpus.
    """
    files = glob.glob(os.path.join(CACHE_DIR, "*.html"))
    aesthetic, performance = [], []
    for fp in files:
        html = open(fp, "r", encoding="utf-8", errors="ignore").read()
        soup = BeautifulSoup(html, "lxml")
        for t in soup(["script", "style", "nav", "header", "footer", "noscript", "svg"]):
            t.decompose()
        txt = re.sub(r"\s+", " ", soup.get_text(" ").lower())
        wc = len(txt.split())
        if wc < 100:
            performance.append(fp)
            continue
        hits = sum(txt.count(m) for m in AESTHETIC_MARKERS)
        density = hits / wc * 1000
        (aesthetic if density >= density_threshold else performance).append(fp)
    return aesthetic if axis == "aesthetic" else performance


def load_corpus_freq(axis=None):
    """
    Return frequency + collocational evidence per token:
      freq  : total lowercase frequency
      cap/low: capitalization counts (proper-noun filter)
      graded: times token appeared right after a degree adverb
      prenom: times token appeared right before a product noun
    If axis in {'performance','aesthetic'}, only pages of that axis are read.
    """
    freq, cap, low = Counter(), Counter(), Counter()
    graded, prenom = Counter(), Counter()
    if axis in ("performance", "aesthetic"):
        files = select_axis_files(axis)
    else:
        files = glob.glob(os.path.join(CACHE_DIR, "*.html"))
    for fp in files:
        html = open(fp, "r", encoding="utf-8", errors="ignore").read()
        soup = BeautifulSoup(html, "lxml")
        for t in soup(["script", "style", "nav", "header", "footer", "noscript", "svg"]):
            t.decompose()
        raw = soup.get_text(" ")
        # frequency + case
        for tok in CASED_RE.findall(raw):
            lw = tok.lower()
            freq[lw] += 1
            (cap if tok[0].isupper() else low)[lw] += 1
        # collocations on lowercased token stream
        toks = re.findall(r"[a-z][a-z\-]+", raw.lower())
        for i, t in enumerate(toks):
            if i > 0 and toks[i - 1] in DEGREE_ADV:
                graded[t] += 1
            if i + 1 < len(toks) and toks[i + 1] in PRODUCT_NOUN:
                prenom[t] += 1
    return freq, cap, low, graded, prenom, len(files)


def is_adjective(word):
    """WordNet says this word has an adjective sense."""
    return bool(wn.synsets(word, pos=wn.ADJ) or wn.synsets(word, pos=wn.ADJ_SAT))


def wordnet_antonyms(word):
    ants = set()
    for syn in wn.synsets(word, pos=wn.ADJ) + wn.synsets(word, pos=wn.ADJ_SAT):
        for lemma in syn.lemmas():
            for ant in lemma.antonyms():
                ants.add(ant.name().replace("_", " "))
    return ants


def extract_candidates(freq, cap, low, graded, prenom,
                       min_freq=20, proper_ratio=0.6, min_colloc=3):
    """
    Return ranked (word, freq, graded, prenom) genuine kansei adjectives.
    A kansei adjective must:
      - clear min frequency and not be a proper noun
      - have a WordNet adjective sense
      - NOT be a comparative/superlative/quantifier or function word
      - show gradable/descriptive USE: appear after a degree adverb OR before a
        product noun at least `min_colloc` times. This is what separates a real
        perceptual descriptor ('very soft', 'soft midsole') from a POS accident.
    """
    # aggregate by lemma so 'soft' and 'softer' merge into one candidate
    agg_f, agg_g, agg_p = Counter(), Counter(), Counter()
    agg_cap, agg_low = Counter(), Counter()
    for word, f in freq.items():
        if f < min_freq or len(word) < 4:
            continue
        base = lemma_adj(word)
        agg_f[base] += f
        agg_g[base] += graded[word]
        agg_p[base] += prenom[word]
        agg_cap[base] += cap[word]
        agg_low[base] += low[word]

    cands = []
    for word, f in agg_f.items():
        if len(word) < 4:
            continue
        if (word in NON_KANSEI or word in COMPARATIVE_STOP or word in FUNCTION_STOP
                or word in GENERIC_EVAL_STOP or word in DIMENSION_STOP):
            continue
        total = agg_cap[word] + agg_low[word]
        if total and agg_cap[word] / total >= proper_ratio:
            continue
        if not is_adjective(word):
            continue
        if agg_g[word] + agg_p[word] < min_colloc:
            continue
        cands.append((word, f, agg_g[word], agg_p[word]))
    cands.sort(key=lambda x: -x[1])
    return cands


def build_pairs(cands):
    """
    Form bipolar pairs from ranked candidates (lemma-aggregated).
    Greedy: walk candidates by frequency; for each unpaired word find its
    antonym (domain map first, then WordNet) that is also a candidate.
    Pair frequency = cand_freq[pos] + cand_freq[neg]. Sorted by that.
    """
    cand_freq = {c[0]: c[1] for c in cands}
    cand_set = set(cand_freq)
    used = set()
    pairs = []
    for word, f, *_ in cands:
        if word in used:
            continue
        antonym = None
        dom = DOMAIN_ANTONYMS.get(word)
        if dom and dom in cand_set and dom not in used:
            antonym = dom
        if not antonym:
            for a in wordnet_antonyms(word):
                a = lemma_adj(a)
                if a in cand_set and a not in used and a != word:
                    antonym = a
                    break
        if not antonym:
            continue
        used.add(word)
        used.add(antonym)
        pf, nf = cand_freq[word], cand_freq.get(antonym, 0)
        if nf > pf:
            word, antonym, pf, nf = antonym, word, nf, pf
        pairs.append((word, antonym, pf, nf, pf + nf))
    pairs.sort(key=lambda x: -x[4])
    return pairs


def crosscheck(derived_pairs):
    """Compare derived words against the assigned 40 (validation only)."""
    assigned = set()
    for pos, neg, _ in ASSIGNED_PAIRS:
        assigned.add(pos.lower())
        assigned.add(neg.lower())
    derived_words = set()
    for pos, neg, *_ in derived_pairs:
        derived_words.add(pos)
        derived_words.add(neg)
    return {
        "assigned_confirmed": sorted(assigned & derived_words),
        "assigned_missed_by_data": sorted(assigned - derived_words),
        "new_from_data": sorted(derived_words - assigned),
    }


def main(top_n=20):
    print("loading corpus ...")
    freq, cap, low, graded, prenom, nfiles = load_corpus_freq()
    print(f"  {nfiles} cached pages, {len(freq):,} unique tokens")

    cands = extract_candidates(freq, cap, low, graded, prenom)
    print(f"kansei adjective candidates (freq>=20, WordNet-adj, gradable): {len(cands)}")

    # write all candidates for audit
    cp = os.path.join(OUT_DIR, "kansei_L1_candidates.csv")
    with open(cp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Adjective", "Corpus_Frequency",
                    "Graded_Count", "PreNoun_Count", "Is_Assigned"])
        assigned = {x.lower() for p in ASSIGNED_PAIRS for x in p[:2]}
        for i, (word, fr, g, pn) in enumerate(cands, 1):
            w.writerow([i, word, fr, g, pn, "yes" if word in assigned else "no"])

    pairs = build_pairs(cands)
    top = pairs[:top_n]
    print(f"derived bipolar pairs: {len(pairs)} total, taking top {top_n}")

    dp = os.path.join(OUT_DIR, "kansei_L1_derived.csv")
    with open(dp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Positive", "Opposite",
                    "Freq_Positive", "Freq_Opposite", "Freq_Total"])
        for i, (pos, neg, pf, nf, tot) in enumerate(top, 1):
            w.writerow([i, pos, neg, pf, nf, tot])

    cc = crosscheck(top)
    xp = os.path.join(OUT_DIR, "kansei_L1_crosscheck.csv")
    with open(xp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Category", "Words"])
        for k, v in cc.items():
            w.writerow([k, ", ".join(v)])

    print("\n=== DATA-DERIVED TOP 20 PAIRS (bottom-up) ===")
    for i, (pos, neg, pf, nf, tot) in enumerate(top, 1):
        print(f"{i:2}. {pos:14}/{neg:14} total={tot:6}  (+{pf} / -{nf})")

    print("\n=== CROSS-CHECK vs assigned 40 ===")
    print(f"confirmed by data ({len(cc['assigned_confirmed'])}):", ", ".join(cc["assigned_confirmed"]))
    print(f"assigned but data missed ({len(cc['assigned_missed_by_data'])}):", ", ".join(cc["assigned_missed_by_data"]))
    print(f"NEW from data ({len(cc['new_from_data'])}):", ", ".join(cc["new_from_data"]))
    print(f"\nfiles: {dp}\n       {cp}\n       {xp}")
    return top


if __name__ == "__main__":
    main()
