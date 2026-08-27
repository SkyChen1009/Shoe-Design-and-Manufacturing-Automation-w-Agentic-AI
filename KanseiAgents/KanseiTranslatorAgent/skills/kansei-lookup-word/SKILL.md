---
name: kansei-lookup-word
description: Look up whether a kansei word (e.g. "husky", "sleek") already exists in the L1/L2/L3 ontology tree and return its path(s) plus associated images, interpreting the input first when it is not itself a design adjective. Use this FIRST for every user-typed kansei word, before any placement or scoring logic.
---

# Kansei Lookup Word

**Agent:** [Kansei Translator](../../kansei_translator_agent.md)
**Reference:** `../../reference/foundation.md` (for `kansei_final_ontology.csv` / `kansei_images.tsv` schema)

## Input interpretation — never reject what the user typed

Before lookup, the raw input is normalised (`normalize_input()` in `ui/server.py`):

1. if it already passes R7 + R9, use it unchanged;
2. else try morphological repair — adjectival forms the corpus actually uses
   (`fashion → fashionable`, `grip → grippy`);
3. else ask a model for the nearest design adjective, preferring the adjectival form of
   the user's own word over a looser synonym (`tech → technical`, not `tech → modern`);
4. on any failure, fall back to the raw word and let scoring decide.

**R7/R9 are not a gate on user input.** They govern what may ENTER the ontology as a node
— that is what keeps the tree clean — but a person typing "tech" means a real design
direction, and answering "that word has no place in a design-feel vocabulary" is the tool
failing them. Interpret, then proceed. When the input is changed, say so.

## Method

1. Load `kansei_final_ontology.csv` into a lookup structure: `word → [(L1_root, level, full_path)]`.
2. Exact match first (cheapest, and the common case). If no exact match, compute
   **cosine similarity between sentence-transformer embeddings** of the input word and
   of all ontology words; accept the top match if similarity > 0.75.

   The embedding model is a **CLIP text encoder or a sentence-transformers model** —
   not a chat model. A chat completion does not return an embedding, so "score with
   GPT-4" (as an earlier revision of this file said) is not a runnable instruction.
   The choice also matters downstream: CLIP's text tower shares a space with its image
   tower, so the same encoder can later score word↔image similarity in
   `clip_review` (see `mesh-parameter-extraction`) without a second vocabulary.
3. Return all paths containing the matched word.

## User interface behavior

- Word is L1: display its 5 L2 children as selectable nodes. User clicks one or more.
- Word is L2: show which L1 branch(es) it belongs to. User confirms branch. Then display its 5 L3 children.
- Word is L3: show its L1→L2→L3 path. User confirms.
- User may multi-select freely across L2 and L3 — there is no cap. Only the ROOT is
  single-select, to keep one coherent axis per design. (An earlier 30-subnode cap was
  removed, as was the gate that hid L3s until their L2 was selected.)
- Each selected node shows associated images from `kansei_images.tsv` (filtered by `(L1_root, word, level)` path tuple).
- After choosing the design features, let user select their 3 bioparameters: shoe length (cm / size grading), shoe width (cm / forefoot max), and shoe height (High/Mid/Low-top) via drop-down menus.
- Retain a "back" button so the user can change their mind — keep the layout user-friendly.

## Outcome

**HIT (any level):** return the path(s) and images. When the hit is an L2 or L3 word, open
its **parent** branch with the word preselected — never make the user pick the root again.
If the word sits under several roots, offer the alternates rather than silently choosing
the first.

**MISS:** hand off to `kansei-score-placement`.
