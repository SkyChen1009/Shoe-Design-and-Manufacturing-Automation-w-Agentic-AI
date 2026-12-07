---
name: project-your-take-slider
description: "2026-11-06 — Your take shows every poll set at once, one page per set behind a slider; picks across sets (\"2:p3\"); no \"None of these\"; the reading gets the picks plus at most 5 not-chosen"
metadata:
  node_type: memory
  type: project
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-06T02:58:32.360Z
---

On 2026-11-06 the admin replaced the "None of these" button on Your take with a slider: "以拉桿的方式往右邊延伸讓使用者可以選擇". The same day all five roots got their 5 poll sets built.

Decisions:
- **1A:** picks across sets. Pick ids are `set:image` (`2:p3`). Old readings with bare ids plus `poll_version` still resolve through `poll.pick_file`.
- **2B:** one page per set. The slider, the arrows and a swipe turn one set at a time.
- **3B:** "None of these" is removed; continuing needs at least one pick, and the server refuses an empty answer.
- The reading's few-shot is the picks plus **at most 5** of the shoes the user saw and did not choose ("沒選的僅需挑選其中五個作為few-shot"). `poll._negatives` takes them from the sets the user picked in first, then from the other sets the user paged through, one from each set in turn.

**How to apply:**
- `show_poll(root)` sends every built set. The Lead calls it again when a new set is built, and the page keeps the user's picks.
- `read_answer(root, picked, seen)` builds the reading; see [[project-feature-variety]] for what happens after it.
