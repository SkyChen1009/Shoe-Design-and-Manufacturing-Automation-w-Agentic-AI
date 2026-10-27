---
name: vocabulary-curation
description: Maintain the kansei vocabulary of 5 roots x 5 feature words: build it from the review corpus, audit words, propose replacements and apply a user's swap without touching other branches. Use when a word looks wrong, a user wants a word replaced, or the vocabulary is rebuilt.
---

# Vocabulary curation

**Agent:** Kansei Translator · **Code:** `agents/translator/ontology.py` ·
**Data:** `data/ontology/` (CSV + `overrides.json`), `data/cache/rules/`

## Shape (user decision, 2026-10-22)

5 roots — classic, fashionable, minimal, supportive, retro — each with 5
feature words (L2). No antonyms, no L3. A path is `(root, L2)`.

## What makes a word acceptable

A feature word must be a **design quality a shopper would feel** — an
impression of the shoe's character that a designer can push up or down — not a
bare measurement and not sentiment. The user rejected `thin`, `flat`, `puffy`
(measurements) and `rugged` (too hard for ordinary shoppers).

| rule | check | how |
|---|---|---|
| R4 | a root is never a feature word | set check |
| R6/R10 | no repeats in a branch or across roots | set check |
| R7 | depictable (WordNet heuristic) | enforced on corpus words; **reported only** on Claude's suggestions (it rejects style words like `vintage`) |
| R8 | does not contradict its root | Claude, cached |
| R9 | a design dimension, not sentiment | Claude, cached |
| R11 | a facet of its root | Claude, cached |
| R12 | an ordinary shopper understands it, ≥ 4 / 5 | Claude, cached |
| R13 | an impression, not a measurement, ≥ 4 / 5 | Claude, cached — **advisory**: flags, never changes a branch by itself |

Ranking: PMI(root, word) × log2(frequency) over `data/corpus/`. A contested
word goes to the root it scores highest under.

## The user swaps words — at any time, in any branch

1. `ontology.py --audit` — R13 scores for all 25 words; flag those below 4 to
   the user, do not change them.
2. `ontology.py --candidates <root>` — options from two sources, each with its
   evidence: **corpus** (co-occurs with the root, passes R4–R13) and
   **proposed** (Claude's everyday words for the root, checked by R8/R9/R13,
   with corpus mentions shown). The corpus is mostly performance reviews, so
   style words often come from the proposed list.
3. The user chooses. Never pick for them; if two picks collide (the same word
   twice), ask again.
4. `ontology.py --swap <root> old=new ...` — bans the old words for that root,
   **pins every branch** (so the swap cannot change a neighbour), removes the
   removed paths' images, and rebuilds.

## `overrides.json` is the user's word

- `banned[root]`: never propose these again for that root.
- `pinned[root]`: rebuilds keep exactly these five.
- Read it before proposing anything. Never edit it except through `--swap`.

## After a swap

The new paths have no images. Filling them costs money — ask first
(`cost-and-consent`), then fill and run `work-review`.
