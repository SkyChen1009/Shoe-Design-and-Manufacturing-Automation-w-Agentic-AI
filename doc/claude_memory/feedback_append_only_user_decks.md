---
name: feedback-append-only-user-decks
description: "When adding to a file the user has edited by hand, only add what they named; never rewrite or touch their existing content"
metadata:
  node_type: memory
  type: feedback
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-12T16:13:19.850Z
---

On 2026-11-11 I appended 8 slides to the user's hand-edited 1109 deck by opening and re-saving it with python-pptx. They replied: "把我之前的原檔備份改回來，你只能新增我說明的部分，不能修改我之前修改的". I restored the backup.

**Why:** the user's own edits are off limits. A tool round-trip re-saves every part of the file, even when the slides stay the same.

**How to apply:**
- Keep a byte-for-byte backup before touching such a file.
- Add at package level: leave every existing part unchanged and touch only the registries that must list the new parts.
- Add only what was asked for, and say so before writing into their file.
- Method that worked (2026-11-13, 0911 report, +9 slides): build the slides with python-pptx on a scratch copy. Then copy only the new slide, notes and media parts into the original zip, and insert entries into [Content_Types].xml, presentation.xml.rels and presentation.xml (sldIdLst plus a new section). Afterwards, verify that every other part is byte-identical.

Related: [[feedback-keep-structure-minimal]].
