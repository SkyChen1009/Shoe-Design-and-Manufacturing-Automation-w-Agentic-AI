---
name: cost-and-consent
description: Decide whether a step may run on its own or needs the admin, by who triggered it, what it costs and what it changes. Use before any search, vision call, image generation, Meshy reconstruction, poll set build, or change to the vocabulary or image table.
---

# Cost and consent

**Agent:** Lead (applies to every agent it dispatches)

## Two roles (admin decision, 2026-10-28)

- **admin** — the project owner. Sets the rules, chooses words,
  spot-checks poll sets, decides anything that changes the framework.
- **user** — an end user of the UI. Picks a root, answers the poll, picks
  features, asks for a design. Never asked to approve spending.

"Ask" in any skill means: ask the **admin**.

## Runs and spends on its own — no one is asked

- Serper searches and OpenAI vision calls for any fill: a path, a reading's
  five paths, the UI's replace button, a poll pool.
- The Lead's repair loop (`work-review`, up to 3 rounds) and extra search
  rounds.
- Building the next poll set of a root (up to `MAX_SETS`), added to the Your take page when done.
- Building poll **set 1** the first time a user picks a root without one
  (admin, 2026-10-30), once: the admin spot-checks it afterwards. A failed
  build is not retried on its own; that needs the admin.
- SD scoring after a fill.
- Re-deciding cached judgements, measurements, offline tests, page rebuilds.

## Ask the admin first

- Changing the vocabulary (a swap) or a rule.
- Building set 1 again after it failed.
- Removing data the admin chose (words, approved sets).
- Anything outside the list above that spends money.

State what will run, roughly what it costs, and what it changes. One approval
covers that one action, not later ones. The same open request is asked once
(`request_approval` returns the earlier one).

## Spend as little as possible

- Cache first: Serper results, vision answers, rule judgements, readings and
  extractions are all cached; a cache key must not change unless the question
  changed.
- A model omission is stored, not re-asked (missing fields saved empty).
- One vision call per candidate; first pass wins; 4 candidates at a time; a
  second shoe of a model line already on the root is skipped before download.
- Candidate detail stays at the default (admin decision); brand logos are
  **not** removed (admin decision, to save cost).
- Test logic offline (fake search / model / Claude) before a paid run, then a
  small paid run (one root) before a large one.

## Where automatic spending can still grow (reported to the admin 2026-10-28)

| case | why it grows | bounded? |
|---|---|---|
| a user clicks **replace** again and again | each click is a new fill, up to 3 rounds × 20 candidates | **no** |
| a user clicks **design** again and again | each click is a new generated image, plus extraction of 6 exemplars with gpt-4o the first time | **no** |
| a user clicks **mesh** | 30 Meshy credits each; the credit balance is finite | **no** |
| the cavity fails a design's mesh | the Mesh agent makes another design and mesh (an image + 30 Meshy credits each) until one passes, with no cap (admin 2026-11-03) | **no** |
| many different answers | up to 31 pick combinations × 5 sets × 5 roots readings, each ~US$0.1–0.5 | yes, but large |
| a hard word under a reading | ~40 vision calls per path, × 3 repair rounds | yes |
| a deployed server with no login | anyone who reaches it can trigger all of the above | **no** |
| Claude calls (readings, R7–R10, set queries) | not money (Claude Pro) but usage limits; heavy use can lock the admin out for hours | yes, by quota |

No per-user cap exists yet; until one does, these are the cases to watch.

## Reference costs (measured 2026-10)

| step | cost |
|---|---|
| fill one path, easy word | 3–4 vision calls |
| fill one path, hard word | ~40 vision calls |
| build a poll set | ~50 vision calls (~US$0.2) |
| one reading | 1 Claude call + its fill (~US$0.1–0.5) + SD (~15–20 calls) |
