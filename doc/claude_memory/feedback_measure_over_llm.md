---
name: feedback-measure-over-llm
description: KE engine — don't over-rely on an LLM's yes/no judgements; measure what pixels/search can show, gate only on what affects downstream extraction
metadata:
  type: feedback
---

Don't let the pipeline hinge on an LLM's understanding of style or image quality. When a check can be measured (pixels, outline geometry, search-result titles), measure it and keep the model's answer as a secondary signal. Gate only on rules that actually affect downstream parameter extraction; record the rest.

**Why:** 2026-10-28 the user found Google Images returns good "vintage retro sneaker" shots immediately, while gpt-4o-mini rejected them (read "vintage" as literally old, denied "retro" on plain retro sneakers) and also passed a heel close-up as "whole shoe in frame". User: "過於依賴LLM的理解能力，這部分可以放鬆" and "有沒有那麼乾淨不應該是提取後續鞋子部位參數的影響原因".

**How to apply:** style gate = search title OR model evidence, reject only if model denies both (word_gate). Background/overlay/confidence are recorded, not gated. Mistakes that reach the image table become Lead-agent lessons (`agents/lead/lessons.md`) and, when measurable, checks in `agents/lead/review.py` (L1: cut-off close-ups via outline edge contact + aspect). The Lead reviews after every fill. Related: [[feedback-kansei-design-mindset]], [[project-ke-engine]].
