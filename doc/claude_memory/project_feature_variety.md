---
name: project-feature-variety
description: "2026-11-06 — the Lead looks at a reading's five feature images together before the user sees them; too-alike ones are re-searched by the Translator; judged by the agent's eye, not code"
metadata:
  node_type: memory
  type: project
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-06T03:43:30.455Z
---

On 2026-11-06 the admin saw the five feature images under a reading come out as the same shoe from different angles. Classic set ab54a9a8a9 was five white canvas low-tops. The admin chose:
- **1B:** the Lead judges by looking at the five images; no CLIP or other local model.
- **2B:** strict. Each image must differ visibly in colour or shape, and it may leave the reading's narrower phrases to do so.
- **3B, changed the same day:** the page held all images until the check passed. The first run took 7 minutes, so the admin then chose "先顯示再檢查": each image shows as soon as it is found, replacements swap in place, and Continue is held until `release_features`.

The admin also said: "一切都以agent 的方法進行，不要撰寫過多的程式碼，程式碼過於限制圖片".

**Why:** the five fills run in parallel and cannot see each other's choices. phash and the model-line check from titles do not catch the same look from another angle.

**How to apply:**
- After the fills, the Lead calls `look_features` and, for each image too like another, calls `start_fill(feature, hint)`. The Translator then calls `feature_status` to see the other images, and commits with `replaces` + `too_alike` (the old photo is not banned).
- After at most 3 looks, `release_features` frees Continue.
- Until the release, every feature image is locked: no choosing, no note under a feature, and no replace or 3D button (admin: "應該鎖定這些圖片讓agent 執行完工作之後再讓使用者輸入feedback").
- The page keeps listening while the features wait or are checked. `_busy` also counts a job that has ended but has not been reported to the Lead yet: that race once left the page without its images.
- Do not add coded similarity gates; keep the judgement in the agents' instructions. See [[feedback-measure-over-llm]]: the admin overrode it for this one check.
