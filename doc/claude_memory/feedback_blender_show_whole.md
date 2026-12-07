---
name: feedback-blender-show-whole
description: "When showing cavity results in Blender, always open the finished whole solid (RESULT) for each shoe, not only cut sections; explain in Chinese"
metadata:
  node_type: memory
  type: feedback
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-10T13:56:06.810Z
---

On 2026-11-02 the admin asked to see the results in Blender. I opened only before/after cut-open comparison scenes and wrote the report in English. The admin replied: "使用中文和我說明你修改的成果，必須在blender 打開兩個低筒和高筒完成的實體，不要只有剖面".

**Why:** the admin judges the result by looking at the finished shoe itself. A section only supports that check; it cannot replace it. Reports to the admin are always in Chinese (CLAUDE.md).

**How to apply:**
- For every design discussed, open the finished `.blend` in Blender with `agents/mesh/open_scene.py`. It shows RESULT, the whole shoe.
- Never launch `blender.exe <file>` directly: the saved scene opens in Solid mode and the shoe looks uncoloured (admin complained 2026-11-10). The textures are intact; `open_scene.py` switches to Material Preview.
- Add section or comparison scenes only as extras.
- Write every report in Chinese, including tables and summaries, even after a long English tool run.

See [[project-cavity-fit-last-inside]].

2026-11-03 setting: start the server with `KANSEI_ADMIN_BLENDER=1` and every `fit_cavity` in `agents/mesh/tools.py` opens the finished shoe in Blender (`open_scene`). This is for the admin's checks only and is off by default.
