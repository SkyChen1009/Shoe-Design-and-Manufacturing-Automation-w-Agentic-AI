---
name: kansei-commit
description: Persist a validated word/branch placement into kansei_final_ontology.csv, kansei_target_images.tsv, and (if a new L1 root) kansei_L1_final.csv, with a timestamped backup, full R4-R9 re-validation, and rollback on any violation. Use this as the final step once kansei-validate-structure passed.
---

# Kansei Commit

**Agent:** [Kansei Translator](../../kansei_translator_agent.md)
**Trigger:** a word passes `kansei-validate-structure` and has images from `kansei-image-vetting`

## Method

1. **Append to `kansei_final_ontology.csv`:**
   - If placed as L2: add 5 new rows `(L1_root, new_word, L3_child)` for each L3 under it.
   - If placed as L3: add 1 new row `(L1_root, parent_L2, new_word)`.
   - If new L1 root: add the full branch (25+ rows).
   - Include co-occurrence count and balanced score in each row.

2. **Update `kansei_final_relevance.csv`:** append the new word's balanced scores against all L1 roots.

3. **Append to `kansei_target_images.tsv`:** add the rows `kansei-image-vetting` produced, tab-separated. `View` and the vetting verdict come from that skill's own pixel-based VLM pass — there is no second image table and no separate view-classification step. (Removed 2026-08-18: `kansei_images.tsv` and the two skills that wrote it. Their pixel check ran on Gemini and returned 0% across two stratified samples, 33 and 158 images; the vetting skill's gpt-4o-mini pass replaced it and the table had no reader left.)

4. **If new L1 root:** append to `kansei_L1_final.csv` with axis label and frequency counts.

5. **Re-run validation (`kansei-validate-structure`)** on the modified ontology to confirm no rules were broken by the insertion.

## Implementation — `POST /api/commit` (`ui/server.py`)

The only endpoint that mutates project data. Handles `level` of `L1`, `L2`, or `L3`.

```
backup  →  append rows  →  re-validate R4–R9 across the whole file
        →  violation? restore backup, return {ok:false, rolled_back:true}
        →  else reload in-memory ontology
```

Rows written: **L1** 25 (plus the axis row in `kansei_L1_final.csv`) · **L2** 5, one per
derived child · **L3** 1.

**Required fields are `word`, `level`, `l1`.** A new-root result from `/api/place`
carries *neither* `level` nor `l1` — the caller must supply `level:"L1"` and `l1:word`
explicitly. Omitting them returns `missing_fields`, which is the endpoint working
correctly, not a server fault.

## Two limitations worth knowing before relying on this

**Committed rows do not survive a rebuild.** `rebuild_final.py` regenerates the ontology
from the corpus alone, so anything added here is erased on the next full rebuild.
Persisting them needs a manual-additions file that the rebuild merges — not yet built.

**Auto-commit accumulates.** The interface commits every novel word silently and without
confirmation (by design — see `kansei-studio-ui`), so exploratory searching adds
permanent rows, some of them model-inferred. Backup, re-validation and rollback bound the
damage but do not prevent accumulation. A corpus-evidence threshold or a review queue
would.

## Outcome

The word is now live and discoverable by `kansei-lookup-word`.
