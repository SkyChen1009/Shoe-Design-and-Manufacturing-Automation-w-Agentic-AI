"""
Rule R8: Semantic Compatibility.

A child word (L2 under its L1 root, or L3 under its L2 parent) must not be
semantically CONTRADICTORY to its immediate parent -- a single shoe cannot
coherently be described as both, e.g., "rigid" and "bendy", or
"non-gusseted" and "semi-gusseted", at the same time.

Co-occurrence-based scoring (balanced_score) cannot catch this by itself:
"bendy" can score highly as a candidate under the "rigid" branch because
both words co-occur often with the same SURROUNDING vocabulary across many
DIFFERENT shoe reviews -- the corpus never asserts the two words describe
the same shoe, it just means both are common in similar review contexts
(e.g. reviewers discussing flexibility bring up both "rigid" and "bendy"
shoes in the same breath, as a contrast).

Per user instruction, this uses an LLM's reasoning (gpt-4o-mini) instead of
a hand-maintained antonym dictionary: a static antonym list (like
DOMAIN_ANTONYMS in derive_l1.py, or WordNet's antonym graph) only catches
classic lexical opposites and misses compound/morphological contradictions
that aren't in any dictionary as an "antonym pair" -- e.g. "non-gusseted"
vs "semi-gusseted" are contradictory by construction-logic, not by being a
recognized antonym pair. An LLM generalizes to any pair without the
exclusion list needing to be extended by hand every time a new kind of
contradiction is found (which is exactly the pattern R7's NON_GROUNDABLE_
DENY list fell into -- five manual audit batches to catch new cases).

Every (parent, child) judgment is cached to disk (semantic_compat_cache.json)
keyed case-insensitively, so re-running the ontology build costs zero extra
API calls once a pair has been judged once.
"""
import os
import re
import json
from openai import OpenAI

ONTOLOGY_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(ONTOLOGY_DIR, "semantic_compat_cache.json")
MODEL = "gpt-4o-mini"
BATCH_SIZE = 25  # pairs per LLM call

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
            raise SystemExit("OPENAI_API_KEY not found for semantic_compat.py")
        _client = OpenAI(api_key=key)
    return _client


PROMPT = """You are auditing a sneaker/footwear design-feel ontology for internal contradictions.

Each numbered pair below is a (PARENT, CHILD) relationship in the ontology tree: the CHILD is meant to be a more specific version of the PARENT design quality, and both words will be used TOGETHER to describe the SAME single shoe.

For each pair, judge: would it be CONTRADICTORY / INCOHERENT for one real shoe to be described as having BOTH qualities at once?

Examples of CONTRADICTORY pairs: "rigid"+"bendy" (opposite stiffness), "non-gusseted"+"semi-gusseted" (a tongue construction can't be both), "loose"+"tight" (opposite fit), "heavy"+"featherlight".
Examples of NOT contradictory (normal specialization or unrelated-enough dimensions): "comfortable"+"cushioned", "sleek"+"narrow", "durable"+"expensive".

Pairs:
{pairs_block}

Respond with ONLY a JSON array, one object per pair in the same order as listed, no markdown, no explanation:
[{{"contradictory": true/false}}, ...]
"""


def _query_batch(pairs, client):
    pairs_block = "\n".join(f'{i+1}. PARENT="{p}" CHILD="{c}"' for i, (p, c) in enumerate(pairs))
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT.format(pairs_block=pairs_block)}],
        max_tokens=30 * len(pairs) + 50,
    )
    text = resp.choices[0].message.content.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    parsed = json.loads(text)
    if len(parsed) != len(pairs):
        raise ValueError(f"LLM returned {len(parsed)} judgments for {len(pairs)} pairs")
    return parsed


def _resolve(parent, candidates):
    """Ensure every (parent, candidate) pair is in the cache, making batched
    LLM calls only for cache misses. Returns nothing -- reads happen via
    is_compatible() / filter_compatible() after this populates the cache."""
    cache = _load_cache()
    misses = []
    for c in candidates:
        key = f"{parent.lower()}|{c.lower()}"
        if key not in cache:
            misses.append((parent, c))
    if not misses:
        return
    client = _get_client()
    for i in range(0, len(misses), BATCH_SIZE):
        chunk = misses[i:i + BATCH_SIZE]
        try:
            results = _query_batch(chunk, client)
        except Exception:
            # fail-open: don't block the ontology build on an API hiccup;
            # these pairs simply stay uncached and default to "compatible"
            # (see is_compatible) until a future run retries them
            continue
        for (p, c), r in zip(chunk, results):
            cache[f"{p.lower()}|{c.lower()}"] = bool(r.get("contradictory"))
    _save_cache()


def is_compatible(parent, child):
    """True if parent+child are NOT contradictory (fail-open on cache miss
    with no live API access -- see _resolve)."""
    if not parent or not child:
        return True
    cache = _load_cache()
    key = f"{parent.lower()}|{child.lower()}"
    if key not in cache:
        _resolve(parent, [child])
        cache = _load_cache()
    return not cache.get(key, False)


def filter_compatible(parent, ranked_candidates, top_k=40):
    """
    `ranked_candidates` is a list of (word, ...) tuples already sorted by
    score (word is index 0). Batch-resolves compatibility for the top_k
    window against `parent`, then returns ONLY the compatible candidates
    from that window, preserving original score order.

    Candidates beyond top_k are DROPPED, not passed through unchecked. An
    earlier version passed them through on the theory that top_k was "a
    generous buffer over the 5 slots ever needed" -- but when several other
    rules (R4/R5/R6/R7, or R8 itself rejecting some of the window) also
    thin out the same window, the walk-down loop that picks the final 5 can
    reach past top_k into never-checked territory and silently accept a
    contradictory word (found via a post-build audit, 2026-07-24: 10 pairs
    like "restrictive"+"versatile" and "pointy"+"abundant" slipped through
    exactly this gap). Dropping unchecked candidates instead relies on the
    caller's existing tiered fallback (widen co-occurrence -> global
    frequency fill) to find a verified-safe replacement, same as R7.
    """
    if not parent or not ranked_candidates:
        return ranked_candidates
    window = ranked_candidates[:top_k]
    words = [t[0] for t in window]
    _resolve(parent, words)
    cache = _load_cache()
    return [
        t for t in window
        if not cache.get(f"{parent.lower()}|{t[0].lower()}", False)
    ]


if __name__ == "__main__":
    import csv
    rows = list(csv.DictReader(open("../kansei_final_ontology.csv", encoding="utf-8-sig")))
    pairs_to_check = set()
    for r in rows:
        if r["L1"] and r["L2"]:
            pairs_to_check.add((r["L1"], r["L2"]))
        if r["L2"] and r["L3"]:
            pairs_to_check.add((r["L2"], r["L3"]))
        # grandparent-grandchild: an L3 can pass both adjacent checks (L1-L2,
        # L2-L3) via a "neutral" bridging L2 word yet still directly
        # contradict the L1 root itself (e.g. narrow -> appealing -> wide)
        if r["L1"] and r["L3"]:
            pairs_to_check.add((r["L1"], r["L3"]))
    print(f"auditing {len(pairs_to_check)} distinct parent-child pairs (incl. L1-L3)...")
    by_parent = {}
    for p, c in pairs_to_check:
        by_parent.setdefault(p, []).append(c)
    for parent, children in by_parent.items():
        _resolve(parent, children)
    cache = _load_cache()
    contradictions = [
        (p, c) for p, c in pairs_to_check
        if cache.get(f"{p.lower()}|{c.lower()}", False)
    ]
    print(f"contradictory pairs found: {len(contradictions)}")
    for p, c in sorted(contradictions):
        print(f"  PARENT={p!r} CHILD={c!r}")
