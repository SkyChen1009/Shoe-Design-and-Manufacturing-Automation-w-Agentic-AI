---
name: project-yourtake-consensus-plan
description: Your take 參考圖組（5 群×5 張、雙模型共識）：計劃已核准、程式完成，retro 在另一台試跑；以交接文件為準
metadata:
  type: project
---

**以 `doc/eval/yourtake_consensus_handoff.md` 和 `doc/eval/yourtake_consensus_plan.md`（v2，admin 2026-12-17 核准）為準。** 這份只是摘要；兩者不一致時，以那兩份文件為準。不要依這份摘要自行延伸。

- 5 群 × 5 張。一群 = 主色（量測，van de Weijer 11 色名）× 形狀（筒高 + 輪廓類型，雙模型判斷）× 材質（雙模型判斷）；任兩群至少 2 項不同；群內依去色 CLIP 向量的 Vendi 分數挑選。
- 評審 gpt-4o-mini × Claude，agent 本身不當評審。典型度 = 和「剛好及格」錨點圖兩兩比較，2 模型 × 正反順序，只當下限；1–5 打分只用來除錯。辯論最多 3 輪，改答案必須指出圖上特徵。錨點由雙模型共識決定。
- 不在分類表的類型：≥8 張描述一致時自動新增類別，不需 admin 確認。不足 5 張的群補搜到足夠為止，不准湊數。每個 root 花費上限 US$10，這是唯一的中斷。過程不呈現任何東西，只呈現 result.html。
- 筒高：量測代理值不準（實測時低筒鞋量成 0.34–0.45），所以改由評審判斷，量測值只核對並記錄。
- 沒有 poll 的新 root：在背景建圖，UI 鎖住並標示 preparing，建好後一次出現。retro 有舊版，要等 admin 看過結果，執行 `switch` 才切換。其他 root 等 retro 結果確認後再做。
- 共識不等於符合人的感受；人工標註檔會自動產生，之後再標，不當作關卡。

**Why:** 舊版的 25 張沒有評估機制，組內顏色、形狀、材質混雜，會帶偏 2D 生成（設計的材質和顏色取自參考鞋）。
**How to apply:** 另一台機器只照交接文件執行 retro，並回報結果；不改規則、數字、提示詞，也不擴充範圍。
