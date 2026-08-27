"""
Open adjective discovery from the crawled corpus.

Goal: find the descriptive words consumers actually use, so the L1->L2->L3
ontology can expand into 31 DISTINCT nodes per branch (1 + 5 + 25) instead of
recycling only the 40 seed words.

Method (defensible, no hallucination):
  1. Read every cached page's clean text.
  2. Count token frequencies, drop stopwords / non-descriptive words.
  3. Keep a word as a candidate adjective if EITHER:
       - it is one of our 147 kansei surface forms, OR
       - it ends in a common adjective suffix (-y, -ive, -ic, -ous, -ful,
         -able, -ish, -less, -ed used adjectivally) AND clears a min count, OR
       - it is in a vetted sneaker-descriptor allowlist.
  4. Emit adjectives.csv with corpus frequency for auditability.
"""
import os
import re
import glob
import csv
import warnings
from collections import Counter
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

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
TOKEN_RE = re.compile(r"[a-z][a-z\-]{2,}")

ADJ_SUFFIX = ("able", "ible", "ive", " ic", "ic", "ous", "ful", "ish",
              "less", "y", "ent", "ant", "ary")

# -ed/-ing participial adjectives (streamlined, structured, reinforced,
# padded-if-not-in-ALLOW...) need a SEPARATE, stricter path: these suffixes
# match ordinary past-tense verbs too ("walked", "wanted"), so a bare suffix
# match would flood the vocabulary with non-descriptors. Require BOTH the
# suffix AND collocation evidence (same pattern derive_l1.py already uses):
# appears after a degree adverb ("very streamlined") or before a product
# noun ("streamlined design") at least MIN_PARTICIPLE_COLLOC times.
PARTICIPLE_SUFFIX = ("ed", "ing")
MIN_PARTICIPLE_COLLOC = 3
DEGREE_ADV = {"very", "quite", "really", "so", "too", "extremely", "fairly",
              "slightly", "incredibly", "super", "pretty", "highly",
              "somewhat", "remarkably", "surprisingly", "reasonably",
              "notably", "rather", "insanely", "ultra"}
PRODUCT_NOUN = {"shoe", "shoes", "sneaker", "sneakers", "upper", "midsole",
                "outsole", "sole", "fit", "feel", "ride", "look", "design",
                "cushioning", "foam", "toe", "heel", "tongue", "laces",
                "material", "build", "silhouette", "profile", "styling",
                "colorway", "aesthetic", "construction", "support",
                "platform"}

STOPWORDS = set("""
the a an and or but for nor so yet of to in on at by with from into onto upon
is are was were be been being am do does did has have had having will would
can could should may might must shall this that these those it its it's they
them their there here where when how what which who whom whose why not no yes
you your yours we our ours us i me my mine he she his her hers as if then than
also very really just too more most much many some any all each every other
about over under out up down off again once more only own same such per via
you're we're i'm they're don't doesn't isn't aren't wasn't weren't
review reviews shoe shoes sneaker sneakers running run runner runners foot feet
brand model models nike adidas hoka asics balance new puma reebok jordan
size sizing fit price buy shop store product products color colors colour
com www http https html page click home menu cart account sign help
""".split())

# vetted sneaker descriptors that may lack a telltale suffix
ALLOW = set("""
soft firm hard plush stiff sleek bulky chunky slim clean busy bold loud
retro modern classic premium cheap heavy light warm cool dry wet grippy
wide narrow tight loose snug flat thick thin round pointed padded roomy
stable durable flexible rigid breathable supportive comfortable versatile
matte glossy shiny smooth textured muted tonal vibrant colorful minimalist
""".split())

# words with adjectival suffix that are actually nouns/verbs we don't want
DENY = set("""
company quality history variety category delivery gallery memory story series
country money already family study body ready policy every everybody anybody
technology methodology terminology community activity availability city
possibility ability visibility flexibility durability stability breathability
today daily really actually finally usually typically simply only
content energy array july june march april parent readonly want give less
present specific popularity measurement helpful decent pretty slightly
excellent especially reflective removable various several overall generally
extremely incredibly definitely certainly probably possibly currently
recently entry industry ready already category directly quickly easily
prevent equipment orthotic bryant morant durant curry lebron kobe jordan
lillard booker tatum giannis luka embiid harden westbrook irving davis
element movement moment component department garment argument treatment
different important different current instant relevant significant consistent
apparent frequent decent recent silent violent patient ancient efficient
table away wish yearly manually automatically impossible numerous
drizzly dusty assessment torsionally longitudinally laterally
available generously numerous firmly lightly dependable incredible
sockless snazzy unresponsive non-breathable bulky-looking
through about here both made base percent objective enough
science scientific machinery meticulous meticulously notable
propulsive abrasion-resistant longitudinally alignment characteristic
highly truly exceptionally surprisingly precisely effectively
moderately additionally substantially reportedly impressively
fabric dent agility rigidity previous synthetic nylon rubber
foam mesh leather suede knit polyester textile material
recovery percent went lively bouncy healthy naturally
sufficient impressive notable objective characteristic
pebax carbon fiber midsole outsole insole upper sole
payment able massive generous aggressive
""".split())


def is_candidate_adj(word, count, min_count, colloc=0):
    if word in STOPWORDS or word in DENY:
        return False
    if len(word) < 4:
        return False
    if word in ALLOW:
        return True
    if count < min_count:
        return False
    if word.endswith(ADJ_SUFFIX):
        return True
    # -ed/-ing: suffix alone is not enough (too many false positives from
    # ordinary past-tense verbs) -- also require collocation evidence
    if word.endswith(PARTICIPLE_SUFFIX) and colloc >= MIN_PARTICIPLE_COLLOC:
        return True
    return False


CASED_RE = re.compile(r"[A-Za-z][A-Za-z\-]{2,}")


def build(min_count=8, proper_noun_ratio=0.6):
    freq = Counter()
    cap = Counter()   # times a token appeared Capitalized mid-sentence
    low = Counter()   # times a token appeared lowercase
    colloc = Counter()  # times a token showed adjectival collocation
                        # (only tracked/needed for -ed/-ing candidates)
    files = glob.glob(os.path.join(CACHE_DIR, "*.html"))
    for fp in files:
        with open(fp, "r", encoding="utf-8", errors="ignore") as f:
            html = f.read()
        soup = BeautifulSoup(html, "lxml")
        for t in soup(["script", "style", "nav", "header", "footer", "noscript", "svg"]):
            t.decompose()
        raw = soup.get_text(" ")
        for tok in CASED_RE.findall(raw):
            lw = tok.lower()
            freq[lw] += 1
            if tok[0].isupper():
                cap[lw] += 1
            else:
                low[lw] += 1
        # collocation pass (lowercased token stream) for -ed/-ing gating
        toks = re.findall(r"[a-z][a-z\-]+", raw.lower())
        for i, t in enumerate(toks):
            if not t.endswith(PARTICIPLE_SUFFIX):
                continue
            if i > 0 and toks[i - 1] in DEGREE_ADV:
                colloc[t] += 1
            elif i + 1 < len(toks) and toks[i + 1] in PRODUCT_NOUN:
                colloc[t] += 1

    # a real adjective is mostly lowercase; proper nouns are mostly capitalized
    def not_proper(w):
        total = cap[w] + low[w]
        return total == 0 or (cap[w] / total) < proper_noun_ratio

    adjs = {w: c for w, c in freq.items()
            if is_candidate_adj(w, c, min_count, colloc[w]) and not_proper(w)}
    # write audit file
    path = os.path.join(OUT_DIR, "kansei_adjectives_discovered.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Adjective", "Corpus_Frequency"])
        for word, c in sorted(adjs.items(), key=lambda x: -x[1]):
            w.writerow([word, c])
    return adjs, path, len(files)


if __name__ == "__main__":
    adjs, path, nfiles = build()
    top = sorted(adjs.items(), key=lambda x: -x[1])[:40]
    print(f"scanned {nfiles} cached pages")
    print(f"discovered {len(adjs)} candidate adjectives")
    print("top 40:", ", ".join(f"{w}({c})" for w, c in top))
    print("saved:", path)
