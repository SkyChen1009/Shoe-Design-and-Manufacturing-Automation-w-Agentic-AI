---
name: project-kansei-crawler
description: KE engine 感性語彙爬蟲的架構、資料來源、bottom-up L1 推導結果與「效能 vs 美學」語料偏誤發現
metadata: 
  node_type: memory
  type: project
  originSessionId: a92fbdaf-7119-4dae-9864-d7d106d8030e
---

KE engine 感性語彙爬蟲系統（`D:\Sky\KE engine\crawler\`）。

**模組**：lexicon.py（20 對/40 L1 種子詞 + 147 變體）、fetcher.py（來源註冊表 + 快取，可續跑）、analyze.py（HTML→text、精確詞頻、句窗共現、corpus_units 計數）、adjectives.py（開放形容詞發現 + 大寫比例濾除專有名詞）、run_crawl.py（主控，輸出 5 CSV + manifest）、derive_l1.py（bottom-up L1 推導）。

**可用來源**（2026-07-06 驗證）：RunRepeat、WearTesters、Zappos（含顧客評論）、NiceKicks、Solereview、GearJunkie、DoctorsOfRunning、BelieveInTheRun。**被擋**：Reddit（全面 403，需 OAuth）、FootLocker、SneakerNews、Amazon、ShoeMall。

**語料規模**：778 頁、28,987 詞頻命中、6,733 圖、**16,653 條感性描述（達 12,400 目標的 134%）**。「description」定義 = 含 ≥1 感性詞的句子（≥4 詞）。

**關鍵發現（重要）**：bottom-up 推導（WordNet POS + 可分級搭配濾網 + 詞形還原 + 反義配對）產出的 top 20 幾乎全是**觸覺/舒適類**（soft/hard, firm/cushioned, flexible/rigid, warm/cool），**缺大部分美學詞**（sleek, retro, minimalist, bold, colorful）。
**Why**：語料來源多為效能評測站（RunRepeat/WearTesters/DoctorsOfRunning），談「感受」而非「外觀」。原本指派的 40 詞偏美學（top-down），語料偏效能（bottom-up），兩者互補、單獨都不完整。資料獨立確認了 13 個指派詞。
**How to apply**：若要平衡美學詞，需加入時尚/街頭風格語料（Hypebeast、Highsnobiety、GQ sneaker、品牌行銷頁）。決策點：純 bottom-up（20 全來自資料）／混合（效能來自資料+美學補足）／分兩軸（Performance Kansei + Aesthetic Kansei 各自 top-N）。

**輸出檔**（皆在 D:\Sky\KE engine）：kansei_pairs_ranked.csv、kansei_l1_frequency.csv、kansei_ontology_l1_l2_l3.csv、kansei_relevance_ranked.csv（PMI 式相關度）、kansei_images.csv、kansei_L1_derived.csv、kansei_L1_candidates.csv、kansei_L1_crosscheck.csv、crawl_manifest.json。**最終兩軸**：kansei_L1_final.csv（20 對，6 both+7 aesthetic+7 performance）、kansei_axis_performance.csv、kansei_axis_aesthetic.csv、kansei_final_frequency.csv、kansei_final_ontology.csv（1000 列，40/40 枝全滿 31 節點）、kansei_final_relevance.csv。人可讀總結：Kansei_Dataset_IO_Summary.md。

**兩軸實作細節**：軸別分類**依頁面美學詞密度**（AESTHETIC_MARKERS 每千字命中）而非來源——因為 RunRepeat guide 頁其實仍是效能文本（中位美學密度僅 0.8/1k）。門檻 4.0/1k → 103 美學頁 / 978 效能頁。合併時字級去重（同一詞不可出現在兩對）+ 保留美學槽位。程式：derive_l1.py（select_axis_files/DOMAIN_ANTONYMS 已擴充美學反義）、merge_axes.py、rebuild_final.py。
**兩軸限制**：美學軸只自動配出 13 對；語料中存在但未配成對的美學詞（sleek/minimalist/iconic）因反義稀少而漏掉。要完整美學覆蓋需專門時尚語料（Hypebeast/Highsnobiety 需 JS render，或品牌行銷頁）。最終語料 986 頁、33,325 描述（269% of 12,400）、6,149 圖。

**節點 vs 詞彙釐清**：1240 = 樹節點位置（40 L1 × 31）；由較少的distinct詞跨枝重複填充（如 soft 同時是多個 L1 的子節點），這正是感性語意網路的本質。619 distinct 形容詞足以填 1240 個重複位置。

詳見 [[project-ke-engine]]。
