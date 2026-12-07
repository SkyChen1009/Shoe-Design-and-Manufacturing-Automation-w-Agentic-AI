# Agentic AI-based Footwear Design & Manufacturing Automation 

## **Multi-Agent** Collaborative Framework for Kansei and Biomechanical Quantitative Translation Agent 

---

### Input 
- **Trend & Market Intelligence Agent**：Open Source Market data by surveying forum and shoe distributor's introductions, features and reviews.

- **Kansei Engineering Translator Agent**：Open Source Market data 

- *Dynamic Biomechanics Agent**：Shining EXScan 3D scanner 

### **Project Planning Frontend Deploy** Agent Skills 

1. Trend & Market Intelligence 
- Multimodal data mining
- Visual style clustering 

2. Kansei Engineering Translator 
- Image/text - image similarity comparisons
- Semantic Network
- reference: Autospark：Kansei Engineering and gen AIhttps://doi.org/10.1145/3654777.3676337

3. Dynamic Biomechanics 
- Access to foot's length and width then constrain to specfic shoe last in usual metrics.
- Print 3D physical shoe last with PLA and shoe with TPU

---

### Trend & Market for Kansei Engine Dataset

### **Database dimensions ：** 

1. 6 設計特徵：鞋底、鞋頭、鞋眼、後跟、鞋面和鞋幫。*
2. 感性語彙選定：利用爬蟲將最常出現在論壇或是鞋子介紹或評論的 20 組左右極端感性語彙。

### **Dataset sample ：** 
1. 文字資料量：依據：*AutoSpark* 用 1.4 萬條評論收斂 1,255 個詞的比例。一組L1、L2、L3 的感性語彙共31 * 2 = 62個，共20 組，因此有1240個感性語彙，需要12400 條文字資料與論壇資料。
2. 圖片資料庫總量(去背運動鞋純側視圖)：一組L1、L2、L3 的感性語彙共31 * 2 = 62個，共20 組，因此有1240個感性語彙，每一張都要有1~2張圖片，至多有2480張圖。由於一張球鞋照片是**多標籤矩陣**，一雙鞋可以同時擁有 *Modern* (L1)、*Technological* (L2)、*Cyberpunk* (L3) 的標籤，因此至多2480張圖。
3. 80% AI persona 自動化評分 - 1984 張：這批圖片直接由系統調用 VLM (Gemini-3) 扮演5個 AI Persona 進行 20 組詞彙的 1~7 分 SD 問卷模擬填答；並同步送入 CLIP-ViT 計算與 1240個（L1/L2/L3）文字向量的餘弦相似度，自動完成全資料庫的感性字圖映射。
4. 20% 專家校準與幾何特徵 Human annotation – 496 張 2D 圖片、 50 張 3D 模型：
   - 填寫真實的感性 SD 1~7 分問卷（主要目的：進行數量化類 Ⅰ 理論（Quantitative Class I） 迴歸運算，算出 6 大設計特徵對 L1/L2/L3 感性字彙的精確貢獻度權重，消除 AI 模擬的中間值偏誤）。
   - 除2D圖片外，也提供50張3D模型以針對 [鞋底、鞋頭、鞋眼、後跟、鞋面、鞋幫] 這 6 大特徵進行結構狀態的標註。
   - Outsource：https://datavlab.ai/solutions/fashion-image-annotation-services

--- 

## 3D Shoe Mesh Generative Agent (OA-GM Driven)

### Core Framework & Process
* **Condition Data (輸入與約束)**
  * **Kansei Design (感性設計)**：結合前端轉譯的感性意象。
  * **Biomechanic Data (生物力學數據)**：腳部掃描與壓力分佈數據。
* **Core Generative Engine (核心生成引擎)**
  * **Parametric Array (參數化陣列)**：進行鞋體結構的幾何重構。
  * **Footwear Mesh Engine (鞋類網格引擎)**：生成 3D 輸出網格。
* **Evaluator & Auditing (評估與審查系統)**
  * **AM Feasibility (增材製造可行性)**：評估 3D 列印結構可行性。
  * **Aesthetic Alignment (美學對齊)**：確保生成外觀符合感性設定。
  * **Footwear Structure (鞋體結構完整性)**：確保力學穩定度。
* **Convergence (收斂)**：多優化目標達成平衡後輸出最终 3D 模型。

> *Reference: Lyle Regenwetter, 2025, Bike-Bench: A Bicycle Design Benchmark for Generative Models with Objectives and Constraints, NeurIPS 2025*

---

## Persona Auditor Agent: Consumer Experience Evaluator

### Executive Summary & Workflow
1. **Appearance Auditing (外觀審查)**：審查生成鞋款之視覺幾何與色彩配置。
2. **Pressure & Heel-Toe Drop Tuning (壓力與跟尖差微調)**：針對目標使用者力學特徵進行合腳度校正。
3. **Automated Correction (自動化修正回饋)**：Agent 會自動發送設計修改 Token（Design Modification Token）回到前端 Kansei Agent，加入修改意見以調整或替換外觀。

### AI Persona Specification: The Over-Pronating Marathoner (目標客群角色設定)
* **Profile (基本輪廓)**：Mass 75 kg。
* **Biomechanical Profile (生物力學特徵)**：具備嚴重的低足弓病理特徵（Severe Low Arch pathology），且在步態轉換的年中期（mid-stance gait transitions）呈現慢性嚴重內旋（Severe Over-Pronation）。
* **Performance Expectation (性能需求)**：
  * 需要強烈的足弓支撐（medial longitudinal arch support）以穩定關節對齊。
  * 依據 2D 足底壓力數據優化前掌結構緩震（forefoot structural cushioning）。
  * 精準調整跟尖差（heel-toe drop）以修正步態力學。
* **Aesthetic & Material Bias (美學與材料偏好)**：偏好乾淨的幾何設計風格（clean geometric styling），且限制在 5 色以內的色彩搭配。

---

## End-to-End Execution: From Design to Hybrid Material Manufacturing

### Four-Step Manufacturing Process
1. **3D Foot Scanning & Physical Last Production (3D 腳部掃描與實體鞋楦製作)**：獲取腳部幾何數據並列印實體鞋楦。
2. **Mesh Synthesis & Solid CAD Conversion (網格合成與實體 CAD 轉換)**：將生成的 Mesh 優化網格轉換為可加工的 CAD 實體檔案。
3. **Automated Slicing & Direct On-Last Printing (自動切片與楦上直接列印)**：利用自動切片軟體，直接在製得的鞋楦上列印鞋體。
4. **Midsole-to-Upper Bonding & De-Lasting (中底與鞋面黏合與脫楦)**：完成複合材料黏合，並將實體鞋款自鞋楦取下。

### Material Validation Phase (製造材料驗證)
* **Current Phase (當前成熟增材製造材料)**：
  * **Shoe Last (鞋楦)**：採用 **PLA** 材料以提供足夠的結構剛性。
  * **Physical Shoe (實體鞋款)**：採用傾斜列印的 **TPU** 彈性材料。
  * **Necessity of Last (鞋楦必要性)**：因鞋類主體材料缺乏本質上的結構剛性，必須依賴鞋楦作為支撐基底。
* **Future Phase (未來整合方向)**：
  * 預計整合先進的多材料沉積技術（multi-material deposition），將聚酯纖維（polyester fibers）、功能性紡織品（functional textiles）與合成皮革（synthetic leather）融入自動化製造中。

---

## AM Pro-Agent: Manufacturing Process & Inverse Geometry

### Manufacturing Control Logic
1. **Mesh-to-CAD Conversion**：網格轉 CAD 模型。
2. **Last-Anchored Automated Slicing**：以鞋楦為基準錨點的自動化切片。
3. **Direct On-Last Printing**：楦上直接列印。
   * **In-suite monitoring**：經評估目前製程中監控（In-suite monitoring）為不可行（infeasible）。
   * **Error-Correction (誤差修正)**：採行後製修正邏輯，於產品製造完成後（after manufacture），對整體產品進行全面性校正。

---

## Agentic AI Agents Deployment Summary (系統架構與布署總覽)

多 Agent 協同架構共分為三大核心層級：

### 1. Data Orchestration Agents (數據編排層)
* **Trend Intelligence (趨勢智能)**：管理 500+ 3D 模型、10K+ 論壇評論數據。
* **Kansei Network (感性網路)**：提煉 20+ 感性核心節點、5K+ 圖文配對向量。
* **Foot Measurement (足部量測)**：透過 3D 掃描器獲取足長與足寬數據。
* **Memory Management (記憶管理)**：負責上述底層數據與知識庫調度。

### 2. Design Orchestration Agents (設計編排層)
* **3D Shoe Mesh Generative Agent**：結合感性語意與幾何約束，生成鞋網格。
* **Persona Assessment (用戶角色評估)**：進行美學與合腳度回饋（Aesthetic & Fit feedback）。

### 3. Implementation Agents (執行與製造層)
* **CAD Slicing Tool** & **Printing Tool**：執行增材製造（Additive Manufacturing）。
* **Feasibility Feedback**：提供可行性回饋至生成與設計層，形成閉環優化。