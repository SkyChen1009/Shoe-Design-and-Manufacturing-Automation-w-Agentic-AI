"""
Rule R3: Groundability.

A word may enter the ontology as L2/L3 only if it is a real, usable
descriptor a shoe shopper would actually reach for -- NOT necessarily a
narrow, technically-specific visual cue. This excludes:
  - pure adverbs (barely, hardly, aesthetically, remarkably...)
  - words that are grammatically not adjectives at all: abstract nouns/
    verbs, gerunds/participles used as bare verb forms, grammar/function
    words (durability, justify, walking-the-verb, respective...)
  - typos and pipeline artifacts (durabiity, orderby)
  - off-topic noise from source corpus: wrong domain entirely (positionless
    -- a basketball player-role term), category labels that aren't
    descriptors (colorway, pinky)
  - words about the CONDITIONS/CONTEXT rather than the shoe itself:
    weather/terrain (muddy, rainy, snowy), audio/scent (squeaky, smelly)
    -- not verifiable from a photo under any definition, distinct from
    "vague"
  - words describing the WEARER's emotion/person, not the shoe (happy,
    surprised, angry, picky)
  - medical/scientific/business/legal jargon that isn't plain consumer
    vocabulary (arthritic, proprioceptive, non-negotiable, subsidiary)

It deliberately does NOT exclude a word merely for being generic or
evaluative (attractive, reliable, useful, sexy, forgiving, amazing...).
An earlier version of this rule DID exclude that whole category, on the
theory that a downstream VLM needs a specific, checkable visual cue -- but
ordinary shoe shoppers describe products with exactly these simple, common
words, and this ontology's purpose is to capture the vocabulary real users
reach for (CLAUDE.md: "這些語彙需要是一般使用者會使用的，而非運動員或研究所
使用的"), not to pre-filter down to only VLM-friendly specific cues.
Corrected 2026-07 after explicit user feedback: the old rule's exclusion of
"good-looking"-type words was the same mistake as excluding "attractive"/
"beautiful"/"ugly" -- simple words are exactly what should be RETAINED.

WordNet's adjective check alone is NOT sufficient: manual audit of all 351
ontology words (2026-07) found WordNet has ZERO entries at all for common,
legitimate compound sneaker-review adjectives like "breathable", "grippy",
"slip-resistant"; "colorway" is a false ally in the opposite direction (WN
lists it as a noun) -- see GROUNDABLE_OVERRIDE for verified real words
WordNet is missing, and NON_GROUNDABLE_DENY for words that must be excluded
regardless of what WordNet's imperfect POS signal says.
"""
import nltk
try:
    from nltk.corpus import wordnet as wn
    wn.synsets("test", pos=wn.ADJ)
except Exception:
    nltk.download("wordnet", quiet=True)
    from nltk.corpus import wordnet as wn

# Legitimate compound/informal adjectives WordNet's dictionary lacks entirely
# (verified empirically: wn.synsets(word) == [] for every one of these).
# Manually vetted as real, usable sneaker-review descriptors.
GROUNDABLE_OVERRIDE = {
    "all-day", "beginner-friendly", "bendy", "bottom-heavy", "breathable",
    "budget-friendly", "dual-density", "eco-friendly", "grippy",
    "marshmallowy", "non-intrusive", "non-restrictive", "platformy",
    "pointy", "race-ready", "retro-futuristic", "slip-resistant",
    "summer-ready", "trail-ready", "travel-friendly", "twist-resistant",
    "ultra-durable", "ultra-flexible", "ultra-grippy", "wear-resistant",
    "winter-ready",

    # second batch (min_count=3 corpus re-scan): verified genuine visual/
    # tactile/material/size/price descriptors WordNet lacks
    "baggy", "bulbous", "bumpy", "curvy", "dressy", "edgy", "fluffy",
    "funky", "geometric", "gritty", "monochromatic", "spiky", "spongy",
    "scratchy", "velvety", "wonky", "unbendable", "unrestrictive",
    "unintrusive", "cost-effective", "costly", "gluey", "graphic",
    "grainy", "homey", "humongous", "organic", "weighty", "anatomic",
    "permeable",

    # third batch: -ed/-ing participial CONSTRUCTION/VISUAL terms WordNet
    # lacks entirely (verified against full 332-word -ed/-ing candidate
    # audit) -- these describe visible, checkable construction/material
    # features (a plate you can see, a lugged outsole, a beveled heel...)
    "engineered", "rockered", "carbon-plated", "non-gusseted",
    "hard-wearing", "semi-gusseted", "rubberized", "high-stacked",
    "contoured", "non-plated", "printed", "form-fitting", "beveled",
    "seam-sealed", "lugged", "forward-leaning", "flared", "decoupled",
    "multi-layered", "double-layered", "low-stacked", "non-rockered",
    "non-tapered",

    # fourth batch: simple, common, real-word compounds/hyphenates that
    # WordNet lacks entirely, restored after the generic-evaluative
    # over-filtering correction (listed explicitly since they have no
    # WordNet entry to fall back on)
    "high-quality", "top-quality", "user-friendly", "modern-day",
    "long-lasting", "well-balanced", "well-rounded", "surefooted",
}

# Explicit denial regardless of WordNet POS signal: adverbs, words that are
# not grammatically adjectives at all (nouns/verbs/gerunds/grammar words),
# typos, pipeline bugs, off-topic corpus noise, condition/context words
# (weather, audio, scent), wearer-emotion words, and jargon that isn't
# plain consumer vocabulary. NOTE: this list deliberately does NOT exclude
# a word merely for being generic/evaluative/non-specific -- see module
# docstring. If a word is a real adjective an ordinary shopper might use
# to describe a shoe, it belongs in the ontology even if it names no single
# specific visual cue.
NON_GROUNDABLE_DENY = {
    # pure adverbs (degree/manner) -- not visually depictable, and not
    # even the right part of speech (a user says "a beautiful shoe", not
    # "a beautifully shoe")
    "aesthetically", "aggressively", "amazingly", "annually",
    "astonishingly", "barely", "basically", "beautifully", "carefully",
    "clearly", "comfortably", "completely", "confidently", "consistently",
    "constantly", "environmentally", "exactly", "excessively", "fairly",
    "freely", "fully", "greatly", "hardly", "heavily", "ideally",
    "inherently", "insanely", "instantly", "medially", "mildly", "mostly",
    "nicely", "notably", "noticeably", "occasionally", "overly",
    "personally", "pleasantly", "plenty", "potentially", "practically",
    "primarily", "properly", "rapidly", "rarely", "readily", "regularly",
    "relatively", "reliably", "remarkably", "securely", "seriously",
    "strongly", "sufficiently", "surely", "tightly", "undeniably",
    "unusually", "virtually", "visually", "poorly", "kindly",

    # abstract nouns / verbs / grammar words -- not an adjective in any
    # usable form; describes a fact, process, or grammatical relation, not
    # a describable property of a shoe
    "accuracy", "adjustment", "anatomy", "apply", "attachment",
    "capability", "capacity", "coefficient", "comment", "compatibility",
    "complement", "compliment", "containment", "deformity", "discrepancy",
    "display", "durability", "efficiency", "enjoy", "environment", "event",
    "finish", "improvement", "injury", "instability", "intensity",
    "investment", "journey", "justify", "longevity", "maneuverability",
    "meant", "mobility", "obesity", "overlay", "pavement", "penalty",
    "plant", "play", "pliability", "priority", "publish", "reflectivity",
    "reinforcement", "reliability", "rely", "security", "sensitivity",
    "severity", "stay", "suitability", "survive", "sustainability",
    "topic", "transparency", "vary", "verify", "versatility", "worry",
    "mimic", "splay", "initiative", "intent", "variant", "respective",
    "sent", "spent", "wanted", "cutting", "preferred", "approved",
    "assisted", "unresisting", "expected", "experienced",

    # typos / pipeline bugs
    "durabiity",   # typo of "durability" (itself also excluded)
    "orderby",     # SQL/pipeline artifact, not a word
    # off-topic noise from source corpus
    "positionless",     # basketball player-role term, not a shoe attribute
    "slow-and-steady",  # idiom, not a descriptor
    "non-existent",     # negation, not a descriptor
    "documentary", "alphanumeric", "accessory",  # wrong-domain corpus noise
    # category labels / body-part nouns, not descriptors
    "colorway",  # names a category ("the colorway"), doesn't describe one
    "pinky",     # WordNet: little_finger.n.01 -- not a color/shade word here

    # environment/terrain/weather -- describes the CONDITIONS the shoe is
    # used in, not the shoe's own appearance (corpus noise from trail/race
    # condition sentences: "hilly terrain", "muddy trail", "rainy day")
    "hilly", "muddy", "rainy", "rocky", "snowy", "dirty", "mossy",
    "chilly", "cloudy", "inclement", "mountainous", "murky", "swampy",
    "windy",

    # material nouns used adjectivally -- consistent with derive_l1.py's
    # NON_KANSEI list (rubber/leather/mesh/etc. already excluded there)
    "plastic", "thermoplastic",

    # AUDIO/SCENT properties -- real, meaningful shoe qualities, but NOT
    # visually depictable under any definition (distinct from "vague" --
    # this ontology feeds image-based feature extraction, so "real and
    # specific" is not sufficient, it must be verifiable from a photo)
    "noisy", "squeaky", "smelly", "stinky",

    # wearer emotion / person-words -- describe the PERSON, not the shoe
    "absent", "angry", "hungry", "lazy", "miserable", "scary", "silly",
    "thankful", "unhappy", "wary", "greedy", "pregnant", "happy",
    "curious", "picky", "reluctant", "fanatic", "faithful", "victorious",
    "hopeful", "cautious", "careless", "surprised", "excited",
    "interested", "impressed", "pleased", "satisfied", "disappointed",
    "disappointing", "concerned", "tired", "loved", "liked", "appreciated",

    # temporal / quantity / literal-number fragments -- not descriptors of
    # a shoe's appearance
    "hourly", "monthly", "midway", "halfway", "twenty", "nearby",
    "distant", "lengthy", "scant", "negligible", "permanent", "early",
    "five", "subsequent",

    # medical / scientific jargon -- not plain consumer vocabulary (the
    # opposite of what we want to keep)
    "arthritic", "metabolic", "proprioceptive", "toxic", "amphibious",
    "aquatic",

    # off-topic domain nouns misclassified as adjectives
    "academic", "domestic", "military", "assistant", "resident",
    "detergent", "polish",

    # business/legal/process status -- describes the SELLER's process or
    # market status, not the product's own describable property
    "non-negotiable", "subsidiary", "strategic", "patented", "published",
    "best-selling", "unavailable", "advisable", "defensive",

    # bare verb forms / gerunds describing an EVENT or PROCESS, not a
    # stable property of the shoe
    "measured", "looking", "tested", "used", "based", "going", "wearing",
    "needed", "following", "standing", "tried", "trying", "moving",
    "taking", "turned", "planted", "rolling", "knowing", "changing",
    "beginning", "fitting", "varying", "selected", "changed", "ordered",
    "aforementioned", "perceived", "dissected", "demanding", "intended",
    "compromising", "lacking", "charged", "recorded", "restricted",
    "walking",      # activity gerund ("walking shoe" is a category, not
                     # an appearance)
    "designed",      # tautological -- true of every shoe

    # off-topic-to-the-shoe noise (photo/defect/humor/food-domain) --
    # excluded for being about something OTHER than the shoe, not for
    # being vague
    "bent",       # defect/damage complaint, not a design descriptor
    "obvious",    # meta-word needing an object ("obviously X"), not
                  # itself a descriptor
    "delicious", "lemony",  # food-domain, nonsensical for footwear
    "blurry",     # describes photo quality, not the shoe
    "funny",      # describes humor, not the shoe
    "stationary", # motion-state/physics term, not a shoe property
    "contrary", "evident", "inevitable", "independent", "understandable",
    "unable",     # grammar/logical connectors and negations, not usable
                  # standalone descriptors
    "measurable", "collective", "comparative", "conducive",
    "contradictory", "dependent", "doable", "forgivable", "identifiable",
    "irrelevant", "intrinsic", "mindless", "persistent", "prevalent",
    "qualitative", "quantitative", "reactive", "regrettable",
    "replaceable", "self-explanatory", "stray", "tentative",
    "unsupportive",  # redundant/confusable with L1 root "supportive"
}


def is_groundable(word):
    """True if `word` is a real, usable shoe descriptor (not necessarily
    a narrow, technically-specific visual cue -- see module docstring)."""
    if word in NON_GROUNDABLE_DENY:
        return False
    if word in GROUNDABLE_OVERRIDE:
        return True
    has_adj = bool(wn.synsets(word, pos=wn.ADJ) or wn.synsets(word, pos=wn.ADJ_SAT))
    return has_adj


if __name__ == "__main__":
    import csv
    rows = list(csv.DictReader(open("../kansei_final_ontology.csv", encoding="utf-8-sig")))
    words = set()
    for r in rows:
        for col in ("L1", "L2", "L3"):
            if r[col]:
                words.add(r[col])
    bad = sorted(w for w in words if not is_groundable(w))
    print(f"total words: {len(words)}")
    print(f"non-groundable (would be excluded): {len(bad)}")
    for w in bad:
        print(" ", w)
