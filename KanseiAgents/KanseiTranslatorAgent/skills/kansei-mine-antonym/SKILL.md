---
name: kansei-mine-antonym
description: Propose a brand-new L1 root (bipolar pair) by mining an antonym for a word that fit nowhere in the existing ontology. Use this only after kansei-score-placement finds no valid L2/L3 placement.
---

# Kansei Mine Antonym (New L1 Root)

**Agent:** [Kansei Translator](../../kansei_translator_agent.md)
**Trigger:** `kansei-score-placement` Step 2e — the word fits nowhere in the existing tree.
**Escalates to:** nothing. The opposite pole is RECORDED, not developed — see `kansei-build-new-root`, which builds only the entered word's branch from cached co-occurrence plus LLM top-up. (The `market-intel-extend-branch` skill that once promised a 62-node dual-root crawl was removed 2026-08-18: it was never implemented, and `build_new_root()` documents the decision not to pay for it.)

## Method (mirrors `crawler/derive_l1.py`'s antonym logic)

1. **Domain antonym map check.** The `DOMAIN_ANTONYMS` dictionary in `derive_l1.py` covers 30+ sneaker-specific pairs (comfortable↔stiff, sleek↔bulky, etc.). Check if the new word or a close synonym has an entry.

2. **WordNet antonym extraction.** For each adjective synset of the new word in WordNet, collect all lemma antonyms:
   ```python
   for syn in wn.synsets(word, pos=wn.ADJ):
       for lemma in syn.lemmas():
           for ant in lemma.antonyms():
               antonyms.add(ant.name())
   ```

3. **Negation detection.** Scan the collected text_corpus for negation patterns: "not [word]", "unlike [word]", "[word]-free", "anti-[word]". The word following the negation is an antonym candidate.

4. **Score each antonym candidate** with the balanced formula (`../../reference/ontology_rules.md`). Verify it also appears in the corpus.

5. **Validate the proposed pair** against R4 (neither word is an existing L1 root) and R5 (the new pair does not collide with existing pairs).

6. **REQUEST to the Market Intelligence agent** to crawl branch children:
   ```
   {target_word, antonym}   -> recorded on the new root, no crawl requested
   ```
   It crawls the new word and its antonym, returning co-occurrence data sufficient to pick 5 L2 per root and 5 L3 per L2 (= 31 nodes per branch, 62 total for the new pair).

## Next

New branch data → `kansei-validate-structure`.
