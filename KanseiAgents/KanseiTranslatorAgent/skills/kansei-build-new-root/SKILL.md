---
name: kansei-build-new-root
description: Develop a novel word that fits nowhere in the existing tree into a full 31-node L1 root branch (5 L2 groups x 5 L3 leaves), using corpus co-occurrence first and LLM reasoning to complete what the corpus cannot supply. Use when kansei-score-placement finds no valid branch, finds no measurable signal, or finds no corpus evidence at all.
---

# Kansei Build New Root

**Agent:** [Kansei Translator](../../kansei_translator_agent.md)
**Implementation:** `ui/server.py` — `build_new_root()`, `gated_children()`, `llm_propose_children()`
**Reference:** `../../reference/ontology_rules.md` (R4–R9), `../../reference/runtime_api.md`
**Trigger:** any of three exits from `kansei-score-placement`:
- no branch accepted the word (every candidate root rejected by a rule)
- the word scores zero against all 40 roots (`no_signal`)
- the word has no corpus evidence at all (`no_corpus_evidence`)

## Why this exists

Before this skill, all three exits above *stopped* — the pipeline named antonym-mining as
the next step and did nothing. A user entering a legitimate design direction the corpus
happens not to cover got a dead end. A root that cannot be developed is not a root; the
agent has to build it.

## Method

**1 — L2 groups (5).** `gated_children(word, word, exclude)`:
- rank every ontology word by `balanced_score` against the new root, `cooccur >= 2`
- whatever the corpus supplies is marked `src: "corpus"`
- top up the shortfall with `llm_propose_children()`, marked `src: "llm"`

**2 — L3 leaves (5 per group, 25 total).** Same call anchored on each L2, with the new
root passed as the R8 grandparent so a leaf must be compatible with *both* its group and
the root.

**3 — Opposite pole.** `mine_antonym()` runs and the result is **recorded, not built**
(see Scope below).

## Gating — the LLM widens the pool, it does not bypass the rules

Every proposed word, corpus or model, passes the same gates before entering:

| Gate | Check |
|---|---|
| R6 | not already used anywhere in this branch |
| R7 | `is_groundable()` — a real descriptor |
| R9 | `is_kansei_dimension()` — a design dimension, not sentiment |
| R8 (parent) | `is_compatible(l2, candidate)` |
| R8 (root) | `is_compatible(root, candidate)` — the grandparent check |

Because these filter hard, a single LLM round under-delivers. The proposal loop runs up
to **4 rounds**, asking for `max(n*3, n+8)` candidates each time and excluding everything
already proposed (pass or fail) so nothing is re-offered.

## Provenance

Each node carries `src: "corpus" | "llm"`. The response reports `llm_l2` and `llm_l3`
counts. This matters: a corpus node is evidence that real reviewers use the word that way;
an LLM node is a plausible inference. They must not be silently equivalent — the UI marks
model-proposed nodes, and any later audit can separate them.

## Scope — the opposite pole is NOT developed

Only the entered root's branch is built. Its antonym is recorded so the axis is named,
but its 31 nodes are not crawled.

**Consequence, stated plainly:** R5 (opposite poles share no node) **cannot be enforced
for such a root** until that second branch exists. A committed single-pole root is a
deliberate, documented exception to R5 — not an oversight. Building the pair together is
the only way to enforce it, and that was scoped out as too large a crawl for an
interactive flow.

## Expected yield

A full branch is 31 nodes (1 + 5 + 25). Observed in practice: **30–31**. Shortfalls are
R8 legitimately rejecting candidates — e.g. `gothic → distressed` filled 4 of 5 leaves.
Forcing 31 by relaxing R8 would defeat the rule; the count is reported honestly instead.

Measured examples:

```
gothic      31/31   dramatic · tattered · pointed · glistening · distressed
sculptural  31/31   angular · textured · dynamic · elegant · geometric
nautical    31/31
```

## Cost

Roughly 6–30 LLM calls per branch (1 L2 round + 5 L3 rounds, more when retries fire),
plus R8/R9 checks for words not yet in their caches. 30–60 s wall clock. Both rule caches
grow permanently, so repeat builds get cheaper.

## Next

→ `kansei-image-vetting` for the 25 new paths → `kansei-commit` (level `L1`).
