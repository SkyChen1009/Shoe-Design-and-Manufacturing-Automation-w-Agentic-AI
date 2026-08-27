# Ontology Construction Rules (R4-R9) and Scoring

Referenced by `kansei-score-placement`, `kansei-mine-antonym`, and `kansei-validate-structure`. Enforced in `KanseiTranslatorAgent/ontology/rebuild_final.py`.

## Rules

| Rule | What it prevents | How it is enforced |
|---|---|---|
| R4 | L1 words appearing as L2 or L3 | `exclude_l2 = set(l1_set)` — all 40 L1 roots are excluded from the candidate pool before scoring. Same for L3. |
| R5 | Opposite L1 pairs sharing ANY node — L2 **or** L3 (e.g. "supportive"→"powerful"→"plush" and "unstable"→"high-stacked"→"plush" both existing let one design cue serve two contradictory root intents) | `branch_claimed_by[word].add(l1)` tracks every word used anywhere in a branch, at any level; `opp_claimed` (words already claimed anywhere in the opposite branch) is subtracted from the candidate pool at both L2 and L3 selection. Originally only tracked L2 sharing — extended to the whole branch after a user-found counterexample. Fallback relaxes this only if the branch cannot reach its target count otherwise. |
| R6 | Duplicate words within a branch | `branch_used = {l1}` grows as each L2/L3 is picked; every candidate is checked against it. A word used as L2 in one branch CAN appear as L2/L3 in a non-opposite branch (the semantic network property). |
| R7 | Non-descriptor words entering the ontology (adverbs, abstract nouns/verbs, off-topic corpus noise, wearer-emotion words, jargon) | `is_groundable(word)` from `groundability.py`, checked at every candidate-selection point. Deliberately does NOT exclude a word merely for being generic/evaluative — "attractive", "reliable", "amazing" etc. are real consumer vocabulary and stay in. |
| R8 | A child word semantically CONTRADICTING its immediate parent OR the L1 grandparent (e.g. "rigid" L1 + "bendy" L2; "narrow" L1 + "appealing" L2 + "wide" L3 — L3 doesn't conflict with its immediate L2 parent, but does conflict with the L1 root two levels up) | `filter_compatible(parent, ranked_candidates)` from `semantic_compat.py`, applied right after R7. L3 selection checks compatibility against BOTH `l2_word` and `l1` (`compat_parents=(l2_word, l1)`), not just the immediate parent. Uses an LLM (gpt-4o-mini) to judge each (parent, child) pair rather than a hand-maintained antonym dictionary — co-occurrence scoring can't catch this class of error, and a static antonym list misses compound contradictions ("non-gusseted"/"semi-gusseted" isn't a WordNet antonym pair). Judgments cached to disk (`semantic_compat_cache.json`, case-insensitive `parent\|child` keys) so repeat builds cost no extra API calls. |
| R9 | A word that is pure SENTIMENT/VALENCE rather than a real design dimension — it rates the shoe's overall quality/hype without describing any specific, nameable aspect of it (e.g. "awful", "promising", "amazing", "outstanding") | `filter_dimension(ranked_candidates)` from `kansei_dimension.py`, applied right after R8, both in `rank_children()` and `global_fill()`. The test: "this shoe is X" — can you tell WHAT aspect (looks, durability, comfort, price, style) the speaker means? "reliable" → durability, clearly. "amazing" → could mean anything, so it means nothing. Backed by a human-reviewed static list (`VALENCE_DENY` / `DIMENSION_OVERRIDE`), not a live LLM call per word — three successive zero-shot prompt attempts against the same 382-word vocabulary returned unstable, mutually inconsistent results (206, then 120, then 158 words flagged, with words like "fluffy"/"stacked"/"reliable"/"attractive" flipping between runs). The LLM output was used as a draft; the committed list is the reviewed result. A live LLM call remains only as a fallback for genuinely new words not yet in either static list. Removed ~70 words from the ontology (382→310 distinct words) when first enabled, and — as expected — thinned two already-sparse branches ("wobbly": 18/31, "specialized": 27/31) further, since those branches were already relying on the now-excluded high-frequency valence words to pad out via Tier 3. Not yet resolved by widening the Tier 3 frequency floor (3→1) alone; needs a targeted re-crawl for those two anchors to genuinely grow their candidate pool (see `ontology_state.md`). |

## Scope: what the rules gate, and what they do not

R4–R9 govern **what may enter the ontology as a node**. They are deliberately **not** a
gate on what a user may type. Someone entering "tech" means a real design direction;
refusing it and demanding a different word is the tool failing them. User input is
interpreted into the nearest design adjective first (see `kansei-lookup-word`), and only
the resulting node is gated.

R7 and R9 are **word-level** — they do not depend on any branch, so they must be
evaluated once, before any per-branch loop. Evaluating them inside it produces
meaningless labels like `trendy: R7 — not a groundable descriptor`, which reads as though
the trendy branch rejected the word when the word simply is not a descriptor.

## Corpus evidence vs model inference

When the corpus cannot supply enough children, `kansei-build-new-root` tops up from an
LLM. **Model-proposed words pass exactly the same R6/R7/R8/R9 gates** — the model widens
the candidate pool, it never bypasses a rule. Each node records `src: "corpus" | "llm"`
so evidence and inference remain distinguishable, and the interface marks model-proposed
nodes rather than presenting them as observed usage.

## The balanced scoring formula

```
balanced_score(L1, candidate) = PMI(L1, candidate) × log2(freq(candidate))
final_score = balanced_score / (1 + REUSE_PENALTY_K × global_reuse[candidate])   # REUSE_PENALTY_K = 0.5
```

- `PMI = log2( P(L1 ∩ candidate) / (P(L1) × P(candidate)) )` — how much more often they co-occur than expected by chance. High PMI = distinctive to this L1.
- `log2(freq)` — corpus frequency of the candidate. High frequency = a word real users know and type.
- The product ensures a word must be BOTH distinctive AND user-friendly. Pure PMI surfaces rare jargon ("torsionally"); pure frequency surfaces generic words ("wide" everywhere).
- `global_reuse[candidate]` — a running count of how many times this exact word has already been selected into ANY branch so far in the build. Every time a word is scored, its score is divided down by how often it has already won elsewhere. Without this, a handful of globally-strong words (e.g. "all-day", "breathable") crowd out weaker-but-still-real words everywhere, collapsing the ontology's distinct-word count.

Example — selecting L2 for L1="comfortable":
- "all-day": PMI=3.4, freq=592, raw score = 22.2, but already reused in 12 branches → final = 22.2 / (1 + 0.5×12) = **3.2**
- "cushiony": PMI=2.1, freq=180, raw score = 15.8, never yet used → final = **15.8** → now outranks "all-day" despite a lower raw score

## The fallback chain (aims for 40/40 fill, reuse-penalty- and R7/R8/R9-aware throughout)

When a branch's primary scoring cannot fill all 5 L2 or 5 L3 slots (happens for rare L1 words like "wobbly", "specialized"):

1. **Tier 1 (strict)**: score candidates with co-occurrence ≥ 2 by `final_score(L2, candidate)` using L2 as anchor, `is_groundable()` (R7), `filter_compatible()` (R8), and `filter_dimension()` (R9) all required
2. **Tier 2 (widened)**: relax to co-occurrence ≥ 1, same anchor and R7/R8/R9 gates — widens the net before ever touching R5
3. **Tier 3 (global fill)**: take the globally most frequent groundable, compatible, on-dimension adjectives not yet used in this branch, reuse-penalty applied; frequency floor lowered to `base_freq >= 1` (from 3) after R9 shrank the eligible pool — guarantees fill with real consumer words even with zero co-occurrence data, GIVEN enough of them still pass R7-R9

R5 (opposite pairs never share a node) is a hard invariant across all three tiers — it is never silently relaxed to force a fill; the tiers widen the *co-occurrence* search instead.

**Single-pole roots are a documented R5 exception.** A root created by
`kansei-build-new-root` has its opposite pole recorded but not developed, so R5 cannot be
enforced against it until that second branch exists.

**This is a best-effort guarantee, not an absolute one.** After R9 was added, two branches ("wobbly", "specialized") ran out of valid candidates before reaching 31 nodes even at Tier 3 — the build prints a `WARNING: {l1} branch has {n}/31 nodes` for these rather than silently accepting a rule violation or an empty slot. See `ontology_state.md` for current counts and the plan to fix via targeted re-crawl.
