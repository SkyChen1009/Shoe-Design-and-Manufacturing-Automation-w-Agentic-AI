# Ontology 建構與驗證規劃（v1，2026-12-10）

> 本文件**只是規劃**，不含任何程式，也不修改既有 ontology。
> 依 `D:\KE engine\CLAUDE.md`：每一步實作前用中文說明並先徵求 Sky 同意。
> 原則（Sky 2026-12-10）：機制要簡單、容易驗證；只用常見指標；不用 SD、不算連結權重（不用 QTTI / rough set）。

---

## 0. 目的與範圍

| 要做 | 不做 |
|---|---|
| 把目前的兩層 ontology（Root → L2）補成感性工學 Type I 的三層：Root → L2 → **L3 設計元素** | 不算連結權重，連結只有「保留／刪除」 |
| 用**投票**驗證兩層連結：Root→L2、L2→L3 | 不用 SD 問卷評分 |
| 把投票時「為什麼不對」的理由回饋給 agent（閉環） | 不驗證 2D→3D 生成品質（另見 `part_ablation_spec.md`） |

依據：Nagamachi (1995) Type I 類別分類法——從 0 階感性概念一路往下拆，直到最底層能對應物理設計元素為止。

---

## 1. 目標結構

```mermaid
graph TD
  R["Root（5）<br/>classic · fashionable · minimal · sporty · retro"]
  R --> L2["L2 感性詞（25）<br/>每個 root 5 個，沿用現有 kansei_final_ontology.csv"]
  L2 --> L3["L3 設計元素（每個 L2 ≤ 3 個）<br/>item × category，例如 sole_height = thin"]
  L3 --> P["對應 6 個部件 + 整體配色<br/>upper · vamp · toe_box · counter · eyelet · sole · color"]
```

舉例（候選，尚未驗證）：

```mermaid
graph LR
  M[minimal] --> S[sleek]
  S --> E1["collar_height = low_top"]
  S --> E2["upper_construction = seamless"]
  S --> E3["branding = subtle"]
```

- L3 的 item 依 `agents/mesh/parts.py` 的 6 個部件劃分，再加上整體配色。
- 每個 item 只有 2–3 個 category，而且必須**看得出來**（能在圖或 3D 模型上指出來）。

---

## 2. 整體流程

```mermaid
flowchart TD
  A["步驟 1<br/>訂 L3 元素清單"] --> B["步驟 2<br/>產生候選連結"]
  B --> C["步驟 3<br/>投票（Y / N + 理由）"]
  C --> D["步驟 4<br/>計分：Y 比例、保留率、一致性"]
  D -->|保留| F["步驟 6<br/>定版 ontology"]
  D -->|刪除或討論| E["步驟 5<br/>理由回饋給 agent，<br/>換下一個候選"]
  E --> C
  E -. 最多重投 2 輪 .-> F
```

兩層用**同一套**投票和計分方式，只有評分者不同：

| 層級 | 問題範例 | 評分者 |
|---|---|---|
| Root → L2 | Is **sleek** part of what you mean by a **minimal** sneaker? | 專家 + 一般使用者 |
| L2 → L3 | Does a **low-top collar** make a minimal sneaker look more **sleek**? | 專家（設計知識） |

---

## 3. 各步驟

### 步驟 1：訂 L3 元素清單
- 以 6 個部件 + 整體配色為骨架，列出約 12 個 item、約 30 個 category。
- 清單先給專家看一次，每個 category 只問一題：「看得出來嗎？」（Y/N）。過半數 N 的 category 刪除。
- 產出：`data/ontology/design_elements.csv`（定案後才建立）。

### 步驟 2：產生候選連結
- 每個 L2 取 **3 個候選**，來源有兩種，在表格中分開標記：
  - `corpus`：評論語料中與該 L2 共現最多的元素（沿用 ontology.py 的分數）。
  - `admin`：語料證據不足時（例如 preppy、elegant、chic）由 Sky 從清單中手動挑選。
- 注意：句子共現只代表「常被一起提到」，不代表「這個元素讓鞋看起來像這個詞」。
  2026-12-10 的試跑（已移到 `_removed_20261210/`，僅供參考）出現過明顯矛盾的候選，例如
  minimal/sleek → layered overlays。這正是投票要篩掉的東西。

### 步驟 3：投票
- 每列一條連結；每位評分者填 **Y** 或 **N**，填 N 時可附一句理由（例如 `N - looks heavy`）。
- 建議人數（待 Sky 確認）：專家 ≥ 3 人（奇數，方便多數決）；Root → L2 另加一般使用者約 10 人。
- 題目只用英文、日常用語，和 R8（PLAIN）規則一致。

### 步驟 4：計分（只用三個常見指標）
見第 4 節。

### 步驟 5：回饋閉環
- 被刪除或需要討論的連結，連同所有 N 的理由，寫成一筆回饋給 agent：
  - L2 → L3：回饋給 Lead agent，生成時不再使用該元素來表達該 L2。
  - Root → L2：回饋給 translator，比照現有 `overrides.json` 的 banned 機制，不再提出這個詞。
- 刪除後由下一個候選遞補，**只重投遞補的連結**；最多 2 輪，之後仍不足 3 個就保留現有數量。

### 步驟 6：定版
- 產出最終三層表（Root, L2, L3_item, L3_category, source, Y 比例, 決定）。
- 現有 `kansei_final_ontology.csv` 在 Sky 同意前**不修改**。

---

## 4. 計分規則

```mermaid
flowchart LR
  V["一條連結的投票"] --> Y{"Y 比例"}
  Y -->|"≥ 2/3"| K[保留]
  Y -->|"≤ 1/3"| X["刪除 → 回饋"]
  Y -->|"介於中間"| T["討論 → Sky 決定"]
```

| 指標 | 回答的問題 | 規則 |
|---|---|---|
| 每條連結的 Y 比例 | 這條連結要不要留？ | ≥ 2/3 保留；≤ 1/3 刪除；中間討論 |
| 保留率 = 保留數 ÷ 候選數（全體、各 root、corpus / admin 分開） | **統計建出的 ontology 準不準？** | 建議門檻：每個 root ≥ 50%（待 Sky 確認）。低於門檻的 root 改由 Sky 手動挑選 |
| Fleiss' κ ＋ 平均一致率（兩者並列） | 評分者之間意見一致嗎？ | κ 依 Landis & Koch (1977) 判讀，≥ 0.41 為 moderate |

- κ 偏低時，代表題目或用詞不清楚，先改題目再投票，不直接判定 ontology 錯誤。
- κ 必須和一致率並列：答案大多集中在同一邊（例如大部分投 N）時，一致率很高、κ 卻可能很低（Feinstein & Cicchetti, 1990）。

---

## 5. 預計產出（定案後才建立）

| 檔案 | 內容 |
|---|---|
| `data/ontology/design_elements.csv` | L3 元素清單 |
| `data/ontology/poll_root_l2.csv`、`poll_l2_l3.csv` | 投票表（每位評分者一欄） |
| `data/ontology/poll_result.csv` | 每條連結的 Y 比例與決定 |
| `data/ontology/ontology_feedback.jsonl` | 刪除／討論的連結與理由，給 agent 讀 |
| `doc/eval/ontology_report.md` | 保留率、κ、一致率的報告 |

---

## 6. 待 Sky 決定

1. L3 元素清單的 item 數量（建議約 12 個）。
2. 評分人數：專家幾位？Root → L2 要不要加一般使用者？
3. 保留率門檻（建議每個 root ≥ 50%）。
4. 先做哪一層：建議先做 Root → L2，因為下層的連結建立在上層的詞上。

---

## 7. 參考文獻

- Nagamachi, M. (1995). Kansei Engineering: A new ergonomic consumer-oriented technology for product development. *IJIE* 15(1), 3–11. https://doi.org/10.1016/0169-8141(94)00052-5
- Fleiss, J. L. (1971). Measuring nominal scale agreement among many raters. *Psychological Bulletin* 76(5), 378–382. https://doi.org/10.1037/h0031619
- Landis, J. R., & Koch, G. G. (1977). The measurement of observer agreement for categorical data. *Biometrics* 33(1), 159–174. https://doi.org/10.2307/2529310
- Feinstein, A. R., & Cicchetti, D. V. (1990). High agreement but low kappa: I. The problems of two paradoxes. *J Clin Epidemiol* 43(6), 543–549. https://doi.org/10.1016/0895-4356(90)90158-L
