"""
Rule R9: Kansei Dimension.

A word may enter the ontology only if it names an actual PERCEPTUAL or
DESIGN-FEEL DIMENSION of a shoe -- a SPECIFIC, nameable aspect (how it
looks, how stable/durable/comfortable/responsive it feels, its price or
material story, its style era) that a material/geometry/construction/
pricing choice could make more or less true. The test: if someone says
"this shoe is X", can you guess roughly WHAT aspect they mean? "reliable"
-> clearly durability/consistency. "amazing" -> could be about looks,
comfort, or price -- you cannot tell, because it names no aspect at all.
That is SENTIMENT/VALENCE, and it is excluded regardless of how common,
simple, or positive/negative the word is: "awful", "wonderful", "amazing",
"promising", "outstanding" all fail this test the same way "attractive",
"reliable", and "sleek" pass it.

This is a DIFFERENT check than the other rules:
  - R7 (groundability.py) excludes words that aren't real usable
    descriptors at all: adverbs, verbs, off-topic corpus noise.
  - R8 (semantic_compat.py) checks whether TWO words (parent + child)
    contradict each other.
  - R9 (this module) checks a SINGLE word's own validity as a kansei
    dimension, independent of how common, simple, or positive it is.

Found necessary 2026-07-27 after a user flagged "awful" and "promising"
as improper ontology nodes. R7's earlier loosening pass (restoring
"generic evaluative" words like attractive/beautiful/ugly after an
over-filtering correction) conflated two different things: "simple word
ordinary users say" and "word that names a describable aspect".
"attractive" still points to a visual-appeal aspect; "awful"/"wonderful"/
"amazing"/"promising" name no aspect at all, just valence.

WHY THIS IS A STATIC LIST, NOT A LIVE LLM CALL PER WORD: three successive
zero-shot prompt attempts at this exact classification task, run back to
back against the same 382-word vocabulary, returned wildly different and
internally inconsistent results (206, then 120, then 158 words flagged --
with individual words like "fluffy", "stacked", "reliable", and
"attractive" flipping between dimension/valence across runs with no
underlying change). That instability is disqualifying for a rule meant
to be applied consistently every time the ontology is rebuilt. The fix
mirrors how R7 (groundability.py) is actually built: the three LLM
passes' output was used as a DRAFT, then manually reviewed word-by-word
against the "can you guess WHAT aspect they mean" test, and the reviewed
result is committed here as a static, deterministic list. A live LLM
call remains as the fallback path ONLY for genuinely new words not yet
reviewed (same pattern as GROUNDABLE_OVERRIDE/NON_GROUNDABLE_DENY falling
back to a WordNet check) -- new words get a first-pass LLM judgment, but
should be reviewed and folded into VALENCE_DENY/DIMENSION_OVERRIDE the
same way if they recur or look wrong, rather than trusted forever from a
single ungrounded call.
"""
import os
import re
import json
from openai import OpenAI

ONTOLOGY_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(ONTOLOGY_DIR, "kansei_dimension_cache.json")
MODEL = "gpt-4o-mini"
BATCH_SIZE = 30

# Human-reviewed, after 3 LLM draft passes: real design/perceptual dimensions
# that at least one LLM pass mis-flagged as valence. Explicit override so a
# future re-run (or a differently-worded prompt) can never silently exclude
# them again. Grouped by which aspect they point to.
DIMENSION_OVERRIDE = {
    # visual-appeal aspect
    "attractive", "good-looking", "gorgeous", "sexy", "ugly", "cool",
    "classy", "appealing", "aesthetic", "cosmetic", "colored", "bold",
    "chic", "fancy", "muted", "vibrant", "transparent", "visible",
    "prominent", "pronounced",
    # durability/consistency aspect
    "reliable", "trustworthy", "lasting", "weak", "incompressible",
    "malleable",
    # comfort/fit aspect
    "uncomfortable", "intrusive", "obtrusive", "soothing", "baggy",
    "relaxed", "unrestricted", "accommodating", "non-intrusive",
    "protected",
    # stability/rigidity aspect
    "steady", "shaky", "shifty", "sloppy", "static", "unforgiving",
    "twisty", "segmented", "sliced", "squared",
    # responsiveness/energy aspect
    "powerful", "forceful", "energetic", "peppy", "high-energy",
    "explosive", "dynamic", "tenacious", "sensitive",
    # ease-of-use aspect
    "easy", "easygoing", "effortless", "convenient", "friendly",
    "beginner-friendly", "day-to-day", "handy", "accessible",
    "everyday", "active", "athletic",
    # style / design-approach / era aspect
    "basic", "authentic", "creative", "serious", "centered", "modern",
    "contemporary", "nostalgic", "outdated", "timeless", "iconic",
    "dramatic", "playful", "elevated", "innovative", "advanced",
    "integrated", "proprietary",
    # tactile/material aspect
    "fluffy", "fuzzy", "buttery", "silky", "luscious", "stuffy",
    # price/value and quantity/degree/size aspect
    "competitive", "abundant", "copious", "maximum", "increased",
    "reduced", "extensive", "limited", "luxurious", "exclusive",
    "giant", "expansive", "extended", "exposed", "stacked", "towering",
    "exaggerated", "convertible", "closed", "enhanced", "all-day",
    "raised",
    # performance/efficiency aspect
    "inefficient", "controlled", "connected", "snappy", "slippery",
    "excessive",
    # tactile/breathability aspect
    "breezy", "aerobic",
    # ornamentation/finish aspect
    "detailed", "refined", "top-quality", "toothed", "toothy",
    # geometric/construction aspect
    "pointed", "non-plated",
    # use-case aspect
    "summer-ready",
}

# Human-reviewed, after 3 LLM draft passes: true valence/vague-meta words
# with no identifiable aspect. This is the actual gate; the live LLM call
# below only fires for words NOT in this set and NOT in DIMENSION_OVERRIDE.
VALENCE_DENY = {
    # pure hype / undifferentiated satisfaction -- interchangeable across
    # any aspect (looks, comfort, price, durability), so it names none
    "amazing", "wonderful", "awful", "extraordinary", "unbelievable",
    "unbeatable", "unparalleled", "unmatched", "flawless", "impeccable",
    "outstanding", "remarkable", "legendary", "heavenly", "magic",
    "otherworldly", "unquestionable", "undeniable", "questionable",
    "crazy", "tricky", "nasty", "okay", "pleasant", "delightful",
    "enjoyable", "annoying", "boring", "exhilarating", "refreshing",
    "promising", "mighty", "famous",
    # vague meta/abstract -- no shoe-specific content at all, not even
    # hype, just a logical/possibility/comparison statement
    "possible", "likely", "necessary", "subjective", "tangible",
    "comparable", "suitable", "regardless", "relative", "systematic",
    "comprehensive", "compliant", "constant", "countless", "endless",
    "boundless", "inherent", "primary", "reasonable", "predictable",
    "repetitive", "unwavering", "vulnerable", "well-rounded",
    "alternative", "automatic", "capable", "careful", "confident",
    "dangerous", "dedicated", "difficult", "challenging", "effective",
    "focused", "risky", "negative", "positive", "noticeable",
    "unnecessary", "arduous", "boundless", "exciting", "rigorous",
    "unsuitable", "useful",
}

_cache = None
_client = None


def _load_cache():
    global _cache
    if _cache is None:
        if os.path.exists(CACHE_PATH):
            with open(CACHE_PATH, encoding="utf-8") as f:
                _cache = json.load(f)
        else:
            _cache = {}
    return _cache


def _save_cache():
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(_cache, f, sort_keys=True)


def _get_client():
    global _client
    if _client is None:
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            env_path = os.path.join(ONTOLOGY_DIR, ".env")
            if os.path.exists(env_path):
                with open(env_path, encoding="utf-8") as f:
                    for line in f:
                        m = re.match(r"^\s*OPENAI_API_KEY\s*=\s*(.+?)\s*$", line)
                        if m:
                            key = m.group(1).strip('"').strip("'")
        if not key:
            raise SystemExit("OPENAI_API_KEY not found for kansei_dimension.py")
        _client = OpenAI(api_key=key)
    return _client


PROMPT = """You are auditing a sneaker/footwear kansei (perceptual design-feel) ontology.

The test: does this word point to a SPECIFIC ASPECT of the shoe (how it
looks, how stable/durable/comfortable/responsive it feels, its price/
material story, its style era) -- OR does it express UNDIFFERENTIATED
overall satisfaction/hype that could equally be said about ANY aspect
with no way to tell which one? ("this shoe is reliable" -> clearly
durability. "this shoe is amazing" -> amazing WHAT? Unclear -> valence.)

Words:
{words_block}

Respond with ONLY a JSON array, one object per word in the same order as
listed, no markdown, no explanation:
[{{"word": "<word>", "is_dimension": true/false}}, ...]
"""


def _query_batch(words, client):
    words_block = "\n".join(f"{i+1}. {w}" for i, w in enumerate(words))
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT.format(words_block=words_block)}],
        max_tokens=20 * len(words) + 50,
    )
    text = resp.choices[0].message.content.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    parsed = json.loads(text)
    if len(parsed) != len(words):
        raise ValueError(f"LLM returned {len(parsed)} judgments for {len(words)} words")
    return parsed


def _resolve_new(words):
    """Only called for words in neither static list -- a first-pass LLM
    judgment for genuinely new vocabulary, cached so it's asked once."""
    cache = _load_cache()
    misses = [w for w in words if w.lower() not in cache]
    if not misses:
        return
    client = _get_client()
    for i in range(0, len(misses), BATCH_SIZE):
        chunk = misses[i:i + BATCH_SIZE]
        try:
            results = _query_batch(chunk, client)
        except Exception:
            continue  # fail-open on API hiccup; stays uncached, retried next run
        for w, r in zip(chunk, results):
            cache[w.lower()] = bool(r.get("is_dimension"))
    _save_cache()


def is_kansei_dimension(word):
    """True if `word` names a describable design/perceptual dimension.
    Static lists are authoritative; the LLM is only consulted for words
    in neither list (fail-open to True on cache miss with no API access)."""
    if not word:
        return True
    key = word.lower()
    if key in VALENCE_DENY:
        return False
    if key in DIMENSION_OVERRIDE:
        return True
    cache = _load_cache()
    if key not in cache:
        _resolve_new([word])
        cache = _load_cache()
    return cache.get(key, True)


def filter_dimension(ranked_candidates, top_k=40):
    """
    `ranked_candidates` is a list of (word, ...) tuples already sorted by
    score (word is index 0). Static lists resolve most words instantly;
    only genuinely new words in the top_k window trigger an LLM call.
    Candidates beyond top_k are DROPPED, not passed through unchecked --
    same fail-safe design as R8's filter_compatible().
    """
    if not ranked_candidates:
        return ranked_candidates
    window = ranked_candidates[:top_k]
    new_words = [t[0] for t in window
                 if t[0].lower() not in VALENCE_DENY
                 and t[0].lower() not in DIMENSION_OVERRIDE]
    if new_words:
        _resolve_new(new_words)
    return [t for t in window if is_kansei_dimension(t[0])]


if __name__ == "__main__":
    import csv
    rows = list(csv.DictReader(open("../kansei_final_ontology.csv", encoding="utf-8-sig")))
    words = set()
    l1_words = set()
    for r in rows:
        if r["L1"]:
            l1_words.add(r["L1"])
        for col in ("L2", "L3"):  # L1 roots are axis anchors, not candidates -- R9 doesn't apply to them
            if r[col]:
                words.add(r[col])
    words = sorted(words)
    print(f"auditing {len(words)} distinct L2/L3 ontology words for R9 (kansei dimension)...")
    valence = sorted(w for w in words if not is_kansei_dimension(w))
    print(f"valence-only words found (not a design dimension): {len(valence)}")
    for w in valence:
        print(" ", w)
