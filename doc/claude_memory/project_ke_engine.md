---
name: project-ke-engine
description: 「Agent-based Footwear Design & Manufacturing Automation」專案的目標、5 軸架構、人工標註需求與 3D-概念連結地基
metadata: 
  node_type: memory
  type: project
  originSessionId: 8642351e-b98d-486e-85e5-a3f3659fc56e
---

KE engine 專案（工作目錄 D:\Sky\KE engine）。

**起點資料**：兩份文件——(1) 余銘丰/吳珏《基於感性工學的運動鞋造型智能設計探究》(2023) 提供手動感性工學流程；(2)《Preparation for 0625.pdf》是把該流程升級為多 Agent 自動化閉環的 10 週執行計劃 (Week1-3 基礎建設 / Week4-6 2D&3D 生物力學模擬與製造 / Week7-10 管線優化與閉環稽核)。

**系統 = 5 條設計軸**（論文只有美學軸一條）：美學/感性 (Trend&Market + Kansei Translator)、生物力學 (Dynamic Biomechanics, 3D scan)、壓力結構 (Pressure Performance, 2D 壓力板)、使用者綁定 (Persona, 如 Over-Pronating Marathoner)、製造約束 (AM Pro-Agent, PLA/ABS→纖維/皮革)。閉環見 page13。

**Why**：目標是「一網打盡所有設計方向與概念」並達成「3D ↔ 設計概念完整連結」。

**How to apply**：
- 一網打盡 = 三層概念本體 (L1抽象感性詞→L2具體設計屬性→L3參數化形態碼) + 形態矩陣主動補洞 + 可量化覆蓋率指標。
- 3D↔概念連結靠「design genome 設計基因向量」當唯一真相源 [感性條件|形態碼|生物力學參數|材料約束]，當 mesh metadata 黏附做溯源。
- 最優先地基：Week1-3 先把 design genome 共用 schema 定死（所有 Agent 讀寫同一結構，否則閉環會斷）。
- 已知風險：CLIP 語義漂移、Mesh→Solid CAD 轉換難、製程不可即時監控 (page12)、未來材料無剛性依賴鞋楦 (page11)、市場資料偏誤。

詳見 [[ke-engine-annotation-strategy]]。

**2026-10-22 framework reset (overrides older notes on 41 roots / L3 / crawler paths):** rapid-prototyping framework — 5 roots (classic, fashionable, minimal, supportive, retro) × 5 L2, no antonyms, no L3; plain-language rule R12. LLM judgements on the user's Claude Pro via `claude -p` (`runtime/llm.py`); images stay on OpenAI. Every agent gets its own loop + a Lead agent that polls the user with 5 contrasting images per root (few-shot for Trend). Printing agent ends at G-code with NO post-print feedback. Layout: `KanseiAgents/agents/{trend,translator,visual,mesh}`, `data/`, `runtime/paths.py`. Handover doc: `PROJECT_DELIVERY.md`. See [[feedback-keep-structure-minimal]].

**2026-10-27 vetting + poll decisions:** vetting = one gpt-4o-mini call per candidate (photo checks + word_gate: L2 shown, root not denied), first pass wins, 3 search rounds, no SD while filling (sd_rank on demand only). Poll (step 4): the SAME 5 images per root for every new user; refresh the set (same folder) only when a user picks none. Images found under a user's reading go to the SHARED image table with a reading tag (not per-user folders). The user is NOT shown the system's reading of their picks. No CLIP pre-filter by default — decide after measuring real cost.

**2026-10-28 rules live in Agent Skills:** every established rule is in `KanseiAgents/agents/<agent>/skills/<name>/SKILL.md` (lead: kansei-poll, work-review, cost-and-consent + lessons.md; translator: vocabulary-curation, image-vetting; trend: image-search; visual: parameter-extraction; mesh: design-generation). `runtime/skills.py` = catalogue + load (progressive disclosure) for the step-5 agent loops. New rules go into the owning skill; selftest checks skills cite real files and state the code's numbers.

**2026-10-28 conflict resolution (supersedes the 10-27 poll note):** roles = **admin** (the user/owner) vs **user** (end user); fills, repairs, extra search rounds, poll sets 2+ and SD spend automatically, admin decides vocabulary/rules/poll set 1. Vocabulary rules renumbered **R1–R10** (no gaps; old R4–R13 → R1–R9) + new R10 (no opposite/near-synonym siblings, fail-closed, swap `--force` = admin override). `overrides.json → chosen` = admin-picked words, rules advise only. Poll = up to 5 sets per root in ONE fixed order for all users (`set<n>/`), next set built in background, must look clearly different. One shoe model per root (`acquire.model_line`, Lead lesson L4). Three-quarter views first (extract v6). SD scored after a fill as reference only for Mesh (expert SD comes later). All earlier designs + diversity history cleared; admin will give a new design-differentiation idea. Agents may ask each other for help directly; the Lead dispatches.
