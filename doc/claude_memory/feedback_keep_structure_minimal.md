---
name: feedback-keep-structure-minimal
description: KE engine — keep the folder structure and code minimal; remove what the current framework does not use rather than keeping it "just in case"
metadata:
  type: feedback
---

Keep the KE engine structure simple and only what is necessary ("不要把結構內的東西複雜化，只留必要的就好", 2026-10-22). When the framework changes, restructure the folders to match and delete obsolete code/docs instead of leaving them beside the new ones.

**Why:** the user found the old tree (skills/<name>/scripts nesting, 12 reference docs, a 41-root build chain kept after the switch to 5 roots) hard to supervise; they want a framework a reviewer can read.

**How to apply:** propose a delete/move list and get approval first (project rule: ask before each step, in Chinese). Never `rm -rf` untracked data — move it to a holding folder (e.g. `D:\Sky\KE engine\_removed_YYYYMMDD\`) and let the user delete it. Docker is kept on purpose (deployment to other machines). See [[project-ke-engine]].
