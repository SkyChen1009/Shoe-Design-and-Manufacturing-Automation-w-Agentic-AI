---
name: ke-engine-annotation-strategy
description: KE engine 的人工標註策略——種子+校準三錨點，其餘自動傳播；以及資料量級基準
metadata: 
  node_type: memory
  type: project
  originSessionId: 8642351e-b98d-486e-85e5-a3f3659fc56e
---

KE engine 人工標註結論（屬於 [[project-ke-engine]]）：**不需全量人工標註，用 Human-in-the-loop bootstrapping（種子標註+自動傳播）**。

**必須人工的三個錨點**：
1. 形態編碼表 (L3 結構定義)——設計師一次性，每品類一張。
2. L2↔L3 校準集 (感性評分)——錨定 CLIP 避免語義漂移，參照論文約 120-160 人次 SD 評分。
3. 生物力學真值——足壓/3D足型/過度內旋/跟尖差，每 persona 一組量測。

**可自動（不人工）**：視覺風格分群、感性詞擴充 (LLM)、CLIP 初映射、L3→Mesh 生成、Persona Auditor 自動修正 token。

**重要風險**：Persona Auditor (page8-9) 是 LLM 模擬消費者，產出是合成標註非真人。研究結論最後仍需一次真人驗證里程碑（類比論文最後 20 人評分得 90% 符合度），否則是「AI 評 AI」外部效度不足。建議排在 Week7-10 Closed-Loop Auditing。

**論文資料量基準（每品類）**：造型樣本蒐100篩45張；形容詞蒐100→7組詞對；SD 實驗 120 人；硬規則：樣本數 > 形態要素類目數 (論文18類目用21樣本)。
