---
name: kansei-validate-structure
description: Validate a candidate word/branch insertion against all ontology rules (R4-R9) before it is ever committed. Use this as the mandatory gate after kansei-score-placement or kansei-mine-antonym, and again after any manual edit to the ontology CSV.
---

# Kansei Validate Structure

**Agent:** [Kansei Translator](../../kansei_translator_agent.md)
**Reference:** `../../reference/ontology_rules.md` (full R4-R9 definitions)
**Trigger:** any candidate insertion from `kansei-score-placement` or `kansei-mine-antonym`

## Checks (mirrors the validation block in `crawler/rebuild_final.py`)

1. **R4:** scan all L2 and L3 entries — none may be identical to any L1 root word.
   ```python
   l2l3_words = {r['L2'] for r in ontology if r['L2']} | {r['L3'] for r in ontology if r['L3']}
   violations = l2l3_words & l1_set  # must be empty
   ```

2. **R5 (whole-branch):** for each of the 20 opposite pairs, collect ALL of their nodes (L2 **and** L3, not just L2) and check for intersection.
   ```python
   for pos, neg in pairs:
       shared = (branch[pos] - {pos}) & (branch[neg] - {neg})  # must be empty
   ```

3. **R6:** for each L1 branch, collect all 31 nodes and verify no duplicates.
   ```python
   for l1 in l1_words:
       branch_words = {l1} | {L2s under l1} | {L3s under l1}
       assert len(branch_words) == 31  # no duplicates
   ```

4. **R7:** the candidate word must be groundable (`is_groundable()` from `groundability.py`) — a real, usable shoe descriptor, not an adverb/abstract noun/off-topic term.

5. **R8:** the candidate must not be semantically contradictory to its immediate parent OR (if it's an L3) the L1 grandparent (`is_compatible()` from `semantic_compat.py` — an LLM judgment, not a static antonym list).

6. **R9:** the candidate must name an actual design/perceptual dimension, not pure sentiment/valence (`is_kansei_dimension()` from `kansei_dimension.py` — "reliable" passes because it points to a durability aspect; "amazing" fails because it names no aspect at all). Backed by a reviewed static list, not a live per-word LLM call — see that module's docstring for why.

## Scope of R7 and R9 — nodes, not user input

R7 and R9 are **word-level** properties: they do not depend on any branch. Check them
**once, before** the per-branch loop. Checking them inside it produced labels like
`trendy: R7 — not a groundable descriptor`, which reads as though the trendy branch
rejected the word when the word simply is not a descriptor.

They gate what may **enter the ontology as a node**. They do **not** gate what a user may
type — see `kansei-lookup-word`. Words proposed by a model are held to exactly the same
gates as words drawn from the corpus; the model widens the candidate pool, it never
bypasses the rules.

## Re-validation after a write

`kansei-commit` re-runs R4–R9 across the **whole file**, not just the inserted row. An
insert is only trustworthy if the file it landed in still holds. Any violation restores
the pre-write backup.

## Outcome

**PASS:** continue to `kansei-image-vetting` and `kansei-commit`.
**FAIL:** demote the word to the next-best branch. If no valid branch exists, flag for human review.
