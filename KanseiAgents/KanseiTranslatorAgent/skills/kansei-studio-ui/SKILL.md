---
name: kansei-studio-ui
description: The Kansei Studio web interface — the packaged front end for Skill 1, where a user types or picks a kansei word, multi-selects features across the L1/L2/L3 tree, sets fit parameters, and gets a build spec. Use when building, regenerating, or changing the interface, or when the page's data has drifted from the ontology.
---

# Kansei Studio UI

**Agent:** [Kansei Translator](../../kansei_translator_agent.md)
**Files:** `ui/template.html` (source) · `ui/build_ui.py` (generator) ·
`ui/kansei_studio.html` (standalone) · `ui/kansei_studio.fragment.html` (for publishing)
**Backend:** `ui/server.py` — see `../../reference/runtime_api.md`

This is `kansei-lookup-word` packaged as a product surface, plus the novel-word path
running silently behind it.

## Regenerating

```bash
cd KanseiAgents/ui
python build_ui.py              # embeds images as data URIs (~440 KB, works offline)
python build_ui.py --no-embed   # keeps remote URLs (~70 KB, needs internet)
```

The page embeds a snapshot of the ontology, so **re-run this after every
`rebuild_final.py`** or the interface silently drifts from the data. `build_ui.py`
drops image rows whose `(L1,L2,L3)` path no longer exists rather than showing an image
against a path it was never vetted for.

## Flow

```
1 Feeling   search box + 20 bipolar roots (plain list, no scale chrome)
2 Features  all 5 L2 groups open, each with its 5 L3 leaves — multi-select both levels
3 Fit       length (mondopoint + US/EU) · width (forefoot max + B/D/2E/4E) · collar height
4 Spec      build code, selected paths, fit, image-coverage warning
```

A persistent right rail carries root, selected paths, and fit. Back is available at every
step. Only the **root** is single-select; L2 and L3 are unrestricted — an earlier 30-node
cap was removed, as was the gate that hid L3s until their L2 was picked.

## Lookup behaviour

| Input | Result |
|---|---|
| L1 root | opens that branch |
| L2 or L3 word | opens the **parent** branch with the word preselected and a "Parent resolved" banner showing the chain — the user is never asked to pick the root again |
| word under several roots | banner lists the alternates as one-click switches (the semantic-network property) |
| novel word | silent build, then drops the user straight into the branch |

## Novel-word handling — deliberately invisible

The interface shows **no** pipeline internals: no skill names, rule codes, JSON payloads,
score tables, or step traces. A novel word shows one screen — the word, a spinner, and
*"Working out what this means for a shoe, then building the features that express it."*

On success the branch is grafted into the client-side `TREE`, the root is appended to the
picker, and the user lands in Features with a short banner (*"Built a new **gothic**
branch — 30 features"*) that clears when they pick a different root. **No confirmation
button.**

`kansei-commit` and per-path image acquisition both run in the **background, after** the
user is already working — neither blocks the interface. Images appear in the cards as
they arrive; failures are silent because images are a bonus, not a blocker.

## Images — strictly path-based

An image is only ever shown for the exact `(L1,L2,L3)` path it was searched and vetted
for. An L2 card may preview an image from inside its own subtree, never one borrowed from
another branch. Paths without an image get an honest hatched "no image yet" placeholder.

Current coverage is **22 of 983 paths** — the batch crawl has not been run.

## Design

Shoe-design studio palette: vellum ground `#EAE8E3` / ink `#141519` dark, racing magenta
`#C81E5A` reserved **only** for user selection, teal for system state, amber for data
gaps. Bahnschrift (DIN lineage, ships on Win11) for display, Segoe UI Variable for body,
Cascadia Mono for data. Both themes are token-defined; the viewer's toggle stamps
`data-theme` and must win over `prefers-color-scheme` in both directions.

## Known limitations

- **Static build cannot execute.** Served as a file (or published as an artifact), the
  novel-word path shows an honest "engine isn't running" message rather than faking a
  result. Live placement needs `python server.py`.
- **Not React.** Vanilla JS, no framework — a CDN React would be blocked by the artifact
  CSP and fail silently. The behaviour matches the spec; this file doubles as a precise
  visual spec for a later Vite + React port.
- **Embedded data goes stale** until `build_ui.py` is re-run.
