---
name: kansei-score-placement
description: Score an unknown kansei word (one kansei-lookup-word couldn't find) for placement into the ontology as an L2 or L3 node under one of the 40 L1 branches. Use this immediately after a lookup miss.
---

# Kansei Score Placement

**Agent:** [Kansei Translator](../../kansei_translator_agent.md)
**Reference:** `../../reference/ontology_rules.md` (R4/R5/R9, balanced scoring formula) — this skill mirrors `crawler/rebuild_final.py`'s logic, applied incrementally to one new word instead of a full rebuild.
**Escalates to:** `market-intel-tier0-native-search` (via the Trend & Market Intelligence agent), scope `"cold_start"`

## Step 2a — Gather evidence (Tier A: cached rescan)

1. Scan the 1,081 cached HTML pages in `crawler/cache/` for sentences containing the new word (or its lemma variants via WordNet lemmatizer).
2. For each sentence found, count co-occurrence with every word in the existing vocabulary (1,661 candidate adjectives + 40 L1 roots), applying `is_groundable()` (R7) and `is_kansei_dimension()` (R9) before treating any match as a real candidate — a word that is merely common (passes R7) but pure sentiment/valence (e.g. "amazing", "promising") still fails R9 and is never scored.
3. Record `base_freq[new_word]` = number of sentences containing it.

**If Tier A yields >= 20 sentences:** proceed to Step 2b.
**If Tier A yields < 20 sentences:** the cached corpus doesn't know this word. REQUEST to the Market Intelligence agent:
```
{target_word, scope: "cold_start", reason: "insufficient_cached_data"}
```
Wait for `{text_corpus[], candidate_images[], co_occurrence{}}`, then resume Step 2b with the enriched data.

## Step 2b — Score against all 40 branches

For each L1 root (i = 1..40):
```
score(L1_i, new_word) = PMI(L1_i, new_word) × log2(base_freq[new_word])
```
Apply R4 (reject if new_word matches any L1 root string) and R5 (reject as L2 under the opposite branch if new_word already sits under one).

## Step 2c — Test as L2

Compare `score(L1_i, new_word)` against that branch's current 5th-place L2 score (the cutoff stored in `kansei_final_ontology.csv`). If it clears the cutoff for any branch → candidate L2 insertion. The displaced word either demotes to L3 or gets checked for better placement elsewhere.

## Step 2d — Test as L3

If it did not qualify as L2 anywhere, for each L2 child under branches where new_word scored above a minimum threshold:
```
score(L2_j, new_word) = PMI(L2_j, new_word) × log2(base_freq[new_word])
```
Apply R6 (unique within the branch), then compare against L2_j's 5th-place L3 cutoff.

## Step 2e — No fit anywhere → build the word its own root

Three distinct exits all mean the same thing — the word cannot be attached to an existing
branch on evidence — and all three hand off to `kansei-build-new-root`:

| Exit | Condition |
|---|---|
| `no_corpus_evidence` | zero sentences after Tier A **and** market intelligence |
| `no_signal` | present in the corpus but scores zero against all 40 roots |
| no branch accepted | every candidate root rejected by R4/R5/R6/R8 |

None of them may terminate the request. Naming the next step and not taking it is the
failure mode this pipeline was corrected for twice.

**Reporting rule:** report how many roots were actually tested. An earlier version broke
out of the loop on the first rejection and then claimed "every candidate root was
rejected", which was false. Word-level gates (R7/R9) are never reported per-branch —
they have nothing to do with any branch, and labelling them that way produced nonsense
like `trendy: R7 — not a groundable descriptor`.

## Next

Placement candidate → `kansei-validate-structure`.
