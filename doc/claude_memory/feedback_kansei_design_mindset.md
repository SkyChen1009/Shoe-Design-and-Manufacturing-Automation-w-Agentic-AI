---
name: feedback-kansei-design-mindset
description: "When crawling/selecting/auditing Kansei design-feel vocabulary, only admit words naming an adjustable design dimension, not sentiment/valence"
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 0b05abeb-4d17-4ae8-9ea6-1cf4f469b339
  modified: 2026-07-27T18:31:30.396Z
---

Kansei ontology words must name a describable, adjustable DESIGN dimension (e.g. "chunky" = sole thickness, "cozy" = cushioning softness, "sleek" = silhouette narrowness) — not pure sentiment/valence ("awful", "wonderful", "amazing", "promising", "outstanding", "remarkable") that only rates the shoe overall without describing anything specific about it. You cannot design a shoe to be "more promising" or "less awful" — there is no physical axis there. You CAN design one to be more/less chunky, cozy, or sleek.

**Why:** User caught "awful" and "promising" as improper ontology nodes (2026-07-27) after an earlier R7 groundability loosening pass conflated two different things: "simple word ordinary users say" and "word that names a describable dimension." "Attractive" still points to a real (if broad) visual-appeal axis and was rightly restored; pure-valence words like "awful"/"wonderful"/"amazing" point to no axis at all, and got swept back in by the same loosening pass without that distinction being drawn. See [[project_kansei_crawler]] — this required building a new LLM-backed rule (R9, `kansei_dimension.py`) since no static dictionary can enumerate "words that describe nothing in particular"; it had to be a judgment call per word.

**How to apply:** Whenever crawling, discovering, auditing, or curating kansei/design-feel vocabulary — in this project or any future one — explicitly apply a "design mindset" filter: would an actual design choice (material, geometry, construction, color) make this word MORE or LESS true of the product? If there's no such choice, the word is sentiment, not kansei, and must be excluded regardless of how common, simple, or positive/negative it is. Don't rely on "is this a word ordinary users would say" alone as the inclusion bar — that catches simple-but-valid words (attractive, cozy) but also lets in simple-but-empty sentiment words (awful, amazing) unless the dimension check is applied on top.

**Second bar (2026-10-27):** a kansei word must also be an IMPRESSION of the shoe's character, not a bare measurement. The user rejected `puffy`, `thin`, `flat` under retro as "not suitable to express kansei" — they read as geometry parameters, not feelings. Rule R9 (was R13 before the 2026-10-28 renumbering; older numbers above map R7→R3 groundability, R9→R5 kansei_dimension) (Claude, 1–5, ≥4 recommended) in `agents/translator/ontology.py` encodes this; `--audit` flags words, it never auto-changes a branch.

**The user swaps L2 words of any branch at any time.** Lead agent / any agent must: read `data/ontology/overrides.json` (banned words per root are never proposed again; pinned roots keep exactly the user's five), offer replacements via `ontology.py --candidates <root>` (corpus + Claude-proposed, rule-checked, with corpus evidence shown), let the user choose, then `--swap`. Never re-add a banned word, never overwrite a pinned root on rebuild.
