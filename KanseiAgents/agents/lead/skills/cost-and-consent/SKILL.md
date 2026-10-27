---
name: cost-and-consent
description: Decide whether a step may run without asking, by what it costs and whether it changes anything shared. Use before any search, vision call, image generation, Meshy reconstruction, poll refresh, or change to the vocabulary or image table.
---

# Cost and consent

**Agent:** Lead (applies to every agent it dispatches)

## Ask the user first

- Anything that spends money: Serper searches, OpenAI vision or image calls,
  Meshy reconstructions (30 credits each, click-only).
- Anything every user will see: a new or refreshed poll set, a vocabulary swap.
- Anything that removes data the user chose.

State what will run, roughly what it costs, and what it changes. One approval
covers that one action, not later ones.

## Free — no need to ask

- Re-deciding cached judgements after a rule change (the vetting cache keeps
  the model's raw answers; `image_vetting.decide()` re-applies today's rules).
- Measurements (`prune`, `review` checks), offline tests, rebuilding the page.
- Re-running a fill whose candidates are all cached.

## Spend as little as possible

- Cache first: Serper results, vision answers, rule judgements and readings are
  all cached; a cache key must not change unless the question changed.
- A model omission is stored, not re-asked (missing fields saved empty).
- One vision call per candidate; first pass wins; 4 candidates at a time.
- Image detail stays at the default (user decision); brand logos are **not**
  removed (user decision, to save cost).
- Test logic offline (fake search / model / Claude) before a paid run, then a
  small paid run (one root) before a large one.

## Reference costs (measured 2026-10)

| step | cost |
|---|---|
| fill one path, easy word | 3–4 vision calls |
| fill one path, hard word | ~40 vision calls |
| build a poll set | ~50 vision calls (~US$0.2) |
| one reading | 1 Claude call + its fill (~US$0.1–0.5) |
