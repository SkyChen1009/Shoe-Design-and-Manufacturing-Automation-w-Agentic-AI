---
name: project-appearance-required
description: "2026-11-04 rule — Visual must get every part's shape/colour/material (18 fields); numbers optional; if not, Visual asks Translator (user's Your take picks as few-shot), no round limit, replacements never in the UI"
metadata:
  node_type: memory
  type: project
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-04T16:04:28.180Z
---

**The trigger (2026-11-04).** The user chose black on Your take, but the design came out light blue. The cause:
- The reading's black photo, a pair, was dropped for its numbers, although all 18 of its appearance fields had been read.
- The only reference left was a generic light-blue photo found for another user.
- The brief said only "take colours from the references".

**The admin's rules:**
- "visual extractor agent 如果無法抽取圖片的參數，需要呼叫translator agent 再使用該關鍵字進行類似的查詢，直到可以把每個部件的形狀、顏色、材質都提取出來為止，其餘數值的參數非必要提取"
- "不要設定上限，新找到的圖不需出現在UI上(但搜圖時要將讓LLM 連同剛剛在your take 選擇的作為few-shot 進行搜尋)"
- Writing colours and materials into the prompt was approved in the same reply ("一起做").

**What was built:**
- `extract_2d.appearance_gaps` / `APPEARANCE` count the 18 fields in code. A landmark failure no longer raises; it gives `numbers_failed` plus the descriptors.
- Visual's `verdict` records two results: `usable` (the appearance, counted) and `numbers_usable` (Visual's judgement).
- An incomplete appearance hands back a `translator_job`, and Visual now has `MAY_ASK` access to the translator.
- The Translator works with `look_picks`, the few-shot from the user's picks, and `hand_exemplar`. The handed-over photo goes into the session `exemplar_extras` only: no table, no UI.
- Trend excludes those URLs.
- Mesh sends every photo with `usable` as a reference. Only photos with `numbers_usable` feed the proportions; otherwise the corpus means are used.
- `synthesize_image.appearance_block` writes the reading's means and not_means, plus each reference's part-by-part colour, material and shape.

**Second round, 2026-11-05.** The admin approved two changes:
1. `poll.read`: the picks are seen. `llm.ask(images=)` now uses `claude -p` with stream-json input.
2. Every Translator fill starts with `look_picks`.

The admin's expectation: "translator agent 會得到和剛剛拒絕的圖類似，但這次是可以提取出參數的參考圖". The replacement must look **like the rejected photo**, so `like=` is passed to `look_picks` and to `new_pool`, and vetting counts the photo as one more pick.

**Numbers not usable → ONE round** (the admin chose "數值失敗只試一輪"):
- Visual `verdict` tracks `asked` / `numbers_tried`.
- A replacement that can be read takes the photo's place (`replaced_by`).
- If the round fails, the old photo stays and the corpus means are used.

**What it replaces:** the 11-03 route (Visual → Lead → a generic Translator job, with Mesh `await_exemplars` and MAX_EXEMPLAR_ROUNDS), which is removed.

**Why:** the user's colour and material must survive into the design; a pair's numbers being wrong is no reason to lose its look.

**How to apply:**
- Never drop a photo for its numbers alone.
- Never substitute another user's or a generic photo's colours when this reading has a photo.
- Never put a cap on the replacement loop without asking the admin.
- Still pending, deferred by the admin ("先把這裡完成"): a measured main-colour check before Meshy, possibly merged into the feature-hit evaluation [[project-kansei-relevance-plan]].

See [[project-design-realism-first]] and [[feedback-measure-over-llm]].
