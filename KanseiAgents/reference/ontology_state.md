# Current Ontology State

Snapshot after Rule R9 (kansei dimension) was added. Regenerate via the build pipeline (`build_pipeline.md`) and diff against this file to see drift.

| Metric | Value |
|---|---|
| L1 root words | 40 (20 bipolar pairs) |
| Unique L1→L2→L3 paths | 986 |
| Distinct kansei words | 310 |
| Node positions filled | 1,199 / 1,240 (38 branches at 31/31; 2 short — see below) |
| Branches at 31 nodes | 38/40 |
| R4 violations | 0 |
| R5 violations (whole-branch, incl. L3) | 0 |
| R7 violations | 0 |
| R8 violations (incl. L1-L3 grandparent pairs) | 0 / 2,071 audited pairs |
| R9 violations (pure valence, not a design dimension) | 0 / 270 audited L2/L3 words |
| Cached corpus pages | 1,081 |
| Co-occurrence sentences | 71,017 |
| Appearance images | 1,152 (image-level tagged) |
| Adjective vocabulary | 1,661 (min_count=3, incl. -ed/-ing collocation-gated) |

## Known gap: two thin branches

| Branch | Nodes filled |
|---|---|
| `wobbly` | 18/31 |
| `specialized` | 27/31 |

These were already the documented "rare L1" example in the fallback chain (low corpus co-occurrence, historically padded out via Tier 3 global-fill). R9 removed ~70 high-frequency pure-valence words from the eligible pool ontology-wide, which happened to be exactly the kind of filler these two branches relied on most. Widening the Tier 3 frequency floor (`base_freq >= 3` → `>= 1`) did not meaningfully help — this is a genuine pool-exhaustion problem, not a threshold-tuning one. **Not yet fixed.** The correct next step is a targeted re-crawl for "wobbly" and "specialized" specifically (growing their real candidate pool, the same lever used earlier to grow the ontology from 170→395 distinct words), not a further threshold adjustment or a manual patch.

## Notable bugs found and fixed (via direct ontology inspection)

1. R8 only checked adjacent L1-L2 and L2-L3 links, missing grandparent-grandchild contradictions where a "neutral" L2 bridges an L1/L3 conflict (e.g. narrow→appealing→wide). Fixed by checking L3 candidates against `(l2_word, l1)` together.
2. R5 only tracked L2-word sharing between opposite L1 branches, letting them share L3 words (e.g. supportive and unstable both landing on "plush"). Fixed by tracking whole-branch claims (`branch_claimed_by`), not just L2.
3. `filter_compatible()` only vetted the top-40 scored candidates and silently passed through everything ranked below that as if pre-approved — when other rules thinned the top window, the walk-down could reach unvetted territory and accept a contradictory word anyway. Fixed by dropping unchecked candidates instead of trusting them, relying on the existing tiered fallback to backfill.
4. `audit_images.py` (bundled with `kansei-view-classification`; Gemini-based view classification) hit persistent `429 RESOURCE_EXHAUSTED` quota errors across two stratified samples (33 and 158 images, 0% success both times). The `kansei-image-vetting` skill's bundled script uses OpenAI's gpt-4o-mini instead, and works reliably. **Resolved 2026-08-18:** the skill and its script were deleted rather than repaired — the vetting pass had already replaced them, and the table they fed (`kansei_images.tsv`) had no reader.
5. R7's loosening pass (restoring "generic evaluative" words after an earlier over-filtering correction) conflated "simple word ordinary users say" with "word that names a describable dimension" — letting pure-valence words like "awful"/"promising"/"amazing"/"outstanding" back into the ontology alongside legitimately-restored words like "attractive"/"reliable". Required a new rule (R9, `kansei_dimension.py`) to separate the two. Zero-shot LLM classification for this specific judgment proved unstable across repeated runs (206 → 120 → 158 words flagged on 3 successive attempts against the identical 382-word vocabulary, with individual words flipping classification each time) — the shipped fix uses the LLM output only as a draft, finalized into a static, human-reviewed list (`VALENCE_DENY`/`DIMENSION_OVERRIDE`) so the rule behaves deterministically on every rebuild.
