---
name: vocabulary-curation
description: Maintain the kansei vocabulary of 5 roots x 5 feature words: build it from the review corpus, audit words, propose replacements and apply the admin's swap without touching other branches. Use when a word looks wrong, the admin wants a word replaced, or the vocabulary is rebuilt.
---

# Vocabulary curation

**Agent:** Kansei Translator · **Code:** `agents/translator/ontology.py` ·
**Data:** `data/ontology/` (CSV + `overrides.json`), `data/cache/rules/`

## Shape (admin decision, 2026-10-22)

5 roots — classic, fashionable, minimal, sporty, retro — each with 5
feature words (L2). No antonyms, no L3. A path is `(root, L2)`. `sporty`
replaced `supportive` on 2026-10-28 (admin, from `--root-candidates`).

## What makes a word acceptable

A feature word must be a **design quality a shopper would feel and can see in
a photo** — an impression of the shoe's character that a designer can push up
or down — not a bare measurement and not sentiment. The admin rejected `thin`,
`flat`, `puffy` (measurements) and `rugged` (too hard for ordinary shoppers).

Rules are numbered R1–R10 with no gap (renumbered 2026-10-28; the old number
is in brackets in `ontology.py`).

| rule | check | how |
|---|---|---|
| R1 | a root is never a feature word | set check |
| R2 | no repeats in a branch | set check |
| R3 | depictable (WordNet heuristic) | enforced on corpus words; **reported only** on Claude's suggestions (it rejects style words like `vintage`) |
| R4 | does not contradict its root | Claude, cached |
| R5 | a design dimension, not sentiment | lists + Claude, cached |
| R6 | no word under two roots | set check |
| R7 | a facet of its root | Claude, cached |
| R8 | an ordinary shopper understands it, ≥ 4 / 5 | Claude, cached |
| R9 | an impression, not a measurement, ≥ 4 / 5 | Claude, cached — **advisory**: flags, never changes a branch by itself |
| R10 | no two words of one branch are **opposite** (chunky + slim) or the **same design change** (stiff + firm) | Claude per pair, cached order-free; **fail-closed** — an unjudged pair counts as a conflict and is not cached |

Why R10: a user may tick several features of one root and the Mesh agent
merges their exemplars — opposites cancel into the average shoe, near-synonyms
give designs the diversity check calls duplicates. It is checked inside a
branch only (a user always works inside one root). Where it acts:

- **rebuild** — a candidate that clashes with a sibling already picked is skipped;
- **swap** — refused, naming the pairs; `--force` keeps them as an admin
  decision, recorded in `overrides.json → forced`;
- **candidates** — each option shows which current word it would clash with;
- **audit** — lists every clashing pair still in the tree.

Ranking: PMI(root, word) × log2(frequency) over `data/corpus/`. A contested
word goes to the root it scores highest under.

## The admin's own picks

Words the admin **chose** (`overrides.json → chosen`) are the admin's decision:
the rules are advice for them, never a reason to replace them. `--audit`
labels them `admin` instead of flagging them. Today: retro's `vintage` (fails
R3), `chic` (R7 said no 12 times out of 12) and `colorful`. A swap records its
new words here automatically.

## The admin swaps words — at any time, in any branch

1. `ontology.py --audit` — R9 scores and R10 pairs for all 25 words; flag what
   fails to the admin (except the admin's own picks), do not change it.
2. `ontology.py --candidates <root>` — options from two sources, each with its
   evidence: **corpus** (co-occurs with the root, passes R1–R9) and
   **proposed** (Claude's everyday visual words for the root, checked by
   R4/R5/R9, R8 shown), plus the R10 clash column. The corpus is mostly
   performance reviews, so style words often come from the proposed list.
3. The admin chooses. Never pick for them; if two picks collide (the same word
   twice, or an R10 pair), say so and ask again.
4. `ontology.py --swap <root> old=new ... [--force]` — bans the old words for
   that root, **pins every branch** (so the swap cannot change a neighbour),
   records the new words as `chosen`, removes the removed paths' images, and
   rebuilds.

## The admin replaces a whole root

`ontology.py --root-candidates <root>` — Claude proposes **kin** (visual words
for what the old root meant) and **other** directions; each is checked as a
root: R8 ≥ 4, R9 ≥ 4, not a feature word anywhere (R1/R6), and neither the
same as nor the opposite of a root that stays (R10 at root level; the
opposite poles were dropped 2026-10-22). Shown with corpus mentions and the
co-occurrence pool its five words would come from — a pool near 0 means its
words will lean on Claude's proposals, as `fashionable`'s do. The admin
chooses; then the new branch is built through every rule and the old root's
images and poll data are moved aside.

**A new root's Your take** (admin 2026-12-17): once its branch is in the
ontology, its reference set is built in the background
(`reference-set-curation`; `ontology.py` starts it for every root with no
poll, or `reference_set.py start <root>`). The root is locked in the UI and
shows nothing until the set is complete. Swapping a feature word does not
touch Your take: its groups are by colour, shape and material, not by word.

## `overrides.json` is the admin's word

- `banned[root]`: never propose these again for that root.
- `pinned[root]`: rebuilds keep exactly these five.
- `chosen[root]`: picked by the admin — rules advise only.
- `forced[root]`: R10 pairs the admin kept on purpose (2026-10-28:
  fashionable classy + athletic, minimal sleek + streamlined, retro chunky +
  slim).
- Read it before proposing anything. Change it only through `--swap` or to
  record a decision the admin stated.

## After a swap

The new paths have no images. Fill them (`image-vetting`) — the Translator may
do this without asking (`cost-and-consent`) — then the Lead runs `work-review`.
