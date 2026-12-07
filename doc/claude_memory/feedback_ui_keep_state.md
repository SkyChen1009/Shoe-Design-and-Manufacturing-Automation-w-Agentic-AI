---
name: feedback-ui-keep-state
description: UI must never redo paid work on back/forward navigation; only Start over clears; spec page shows views only; no pink buttons
metadata:
  node_type: memory
  type: feedback
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-10-29T19:09:31.440Z
---

Going back and forward in the Kansei Studio UI must keep every page as it was — no new poll set, reading, search, design or mesh — unless the selection actually changed or the user pressed Start over. The spec page has no generate button (leaving Fit generates once per selection) and shows only the design image, the 3D model and the two last views (no fit numbers, verdict, eyelets or audit panels). Features without an image yet are locked. No pink anywhere: primary buttons are ink, the accent is cobalt (#2B5C9E light / #6FA0E0 dark). Edits to ui/template.html reach the page only after `python ui/build_ui.py` (the server serves the built kansei_studio.html).

**Why:** admin (2026-10-30): regenerating on every revisit "非常消耗成本"; the fit/verdict text and the audit panels are admin detail, not for users; pink felt jarring ("我不要看到任何粉紅色").

**How to apply:** any new UI step that calls a paid API caches its result keyed by its inputs and is cleared only by Start over. See [[project-cavity-fit-last-inside]].
