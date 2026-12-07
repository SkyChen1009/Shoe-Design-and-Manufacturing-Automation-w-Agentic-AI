---
name: project-dev-mode
description: "2026-11-05 — user/developer mode toggle; dev mode: Your take pick notes, a note under each CHOSEN feature, Spec rounds (six parts folded before the 2D, 2D+feedback, 3D/cut+feedback); feedback stops the running Mesh and revises that design"
metadata:
  node_type: memory
  type: project
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-05T14:37:22.141Z
---

On 2026-11-05 the admin asked for two UI modes with a masthead toggle, remembered in localStorage. User mode has no Studio assistant, only a status line.

**Second round of decisions (same day):**
- Features: a note box appears only under a feature the user CHOSE ("為什麼選"), not under every L2. The note goes to the Lead (Translator replaces the image only if the note says it is wrong) and into the design brief (`feature_block`). (1B)
- Spec: feedback under the 2D image as soon as the image exists, and under the 3D model once it is cut. Both have Shape / Colour / Material. Sending it stops the running Mesh job at once (`jobs.stop`, state "stopped", not reported as a failure), gives the limit +1 (`design_regen`), and the Lead dispatches Mesh to `revise_design`. (2B, 3A)
- `revise_design`: Claude analyses the design image plus its feedback into `changes` / `keep`, then `SY.revise` edits the design (the design is image 1). The outsole candidates are copied over.
- Six parts: 6 gpt-image-2 images for EVERY design that passes the photo check, made by a background job kind "parts" (`agents/mesh/parts.py`). Files go to `designs/parts/<id>/`, not the session. Shown folded before the 2D image, dev mode only. (4C, automatic)
- All feedback is dev-only. User mode shows only the newest round. (5A)
- The Spec page shows results only: no photo check, proportions or feedback_used. It reads `GET /api/designs`. The Regenerate button and the `design_regenerate` event were removed.

**How to apply:** keep process text off the Spec page. Each feedback costs 1 image + 3 views + 30 Meshy credits + 6 part images. Rebuild the UI after editing the template, and restart the server after editing `server.py` (the admin runs it from a VS Code terminal). See [[feedback-ui-keep-state]] and [[project-appearance-required]].
