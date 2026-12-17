# Your take 參考圖組重建：計劃（v2，2026-12-17，待 admin 核准）

> 依 `D:\KE engine\CLAUDE.md`：每一步用中文說明，並先徵求 admin 同意再執行。
> 本文件核准前不寫任何程式。**核准後全程由 agent 自動執行**，跑的過程不呈現任何東西，只呈現最後雙 AI 取得共識的結果（admin，2026-12-17）。

---

## 0. 目的

每個 root 的 Your take 目前有 25 張圖（5 組 × 5 張），現行做法有三個問題：
1. **沒有評估機制**：「像不像這個 root」只由 gpt-4o-mini 回答是或否；選哪 5 張由 Claude 只看文字描述決定；評估紀錄也沒有保存。
2. **每組張數不保證**：可能湊不滿 5 張。
3. **分群不精準**：同一組內顏色、形狀、材質混雜，會帶偏 2D 生成，因為設計的材質和顏色取自參考鞋。

**目標**：每個 root 有 5 群 × 5 張。同一群的**主色、形狀、材質都相同**；群與群之間**至少 2 個屬性不同**；群內 5 張在**細節與比例**上盡量多樣。每張圖、每個錨點都要經過 gpt-4o-mini 與 Claude 的共識判斷。

---

## 1. 已確認的決定（admin，2026-12-16～17）

| # | 決定 |
|---|---|
| 1 | 評審：**gpt-4o-mini × Claude**，都看圖。評審在工具內部另外呼叫，Translator agent 本身不當評審 |
| 2 | 共識：第一輪盲評，之後辯論**最多 3 輪**，仍不同意就淘汰，並記錄誰改了答案 |
| 3 | 典型度：和「及格線錨點圖」**兩兩比較**（正反順序各一次）。附錨點圖的 1–5 打分只用來除錯 |
| 4 | 典型度**只當下限**，群內不依典型度排序 |
| 5 | 錨點圖：**雙 AI 共識決定**，不經人工確認 |
| 6 | 分群依**屬性**（§3），不用 CLIP 向量 |
| 7 | 群與群之間至少 **2 個屬性**不同 |
| 8 | 群內多樣性看**細節與比例**，用去色後的影像向量算 Vendi |
| 9 | 某群不足 5 張：**補搜到足夠為止**，不准用不合格的圖湊數 |
| 10 | 花費上限每個 root **US$10**。這是唯一會中斷自動執行的情況：碰到上限就停下來請示 |
| 11 | **跑的過程不呈現任何東西**，只呈現最後的共識結果 |
| 12 | 不設人工驗證關卡。人工標註檔在結束時自動產生，之後再標 |
| 13 | 由 **Kansei Translator agent** 負責。Lead 派工，Trend 負責下載 |
| 14 | 向量計算在另一台（`.venv-eval`）。整個試跑在另一台進行 |
| 15 | 先做 retro，舊的 25 張保留 |
| 16 | 輪廓類型與材質：以 §3 草案為起點，**試跑中自動擴充**（§3.5） |
| 17 | 新增類別**全自動**，不需要 admin 確認，只在結果頁標示 |

---

## 2. 流程（agent 全自動，4 步）

**① 找圖並量測**
- Translator 為 root 寫搜尋詞；gpt-4o-mini 和 Claude 也各自提供一組。由 Trend 下載到候選池。
- 沿用現有的自動檢查：照片審查、去背、去重、Lead 的 L1/L2 檢查、同型號上限。
- 量測主色、配色、筒高、輪廓數值，見 §3。

**② 定錨點（每個 root 一次）**
- 兩個模型從候選池各推薦「很 {root}」、「剛好及格」、「不 {root}」各 2 張，並附理由。
- 交叉討論，最多 3 輪，每類共同決定 1 張。決定後就固定，後續補搜都用同一組錨點。
- 3 輪仍無共識的類別，從雙方推薦中換下一組候選重來。

**③ 雙模型評審**
- **典型度**：候選圖對「剛好及格」錨點，2 個模型 × 正反 2 種順序，共 4 次判斷。
  - 模型和自己兩次不一致 → 「不穩定」，淘汰。
  - 兩個模型各自穩定但彼此不同 → 辯論。
  - 兩個模型都判定「比錨點更 {root}」→ 通過。
- **屬性**：兩個模型各自判斷輪廓類型和材質。任一方答「不確定」或「其他」→ 不能進入任何群。
- **辯論**：只處理意見不同的項目，最多 3 輪。改答案時必須指出圖上看得到的特徵。全部記錄：誰改了答案、從什麼改成什麼、指出的特徵、改之前自己是否穩定。

**④ 分群、補圖、挑選、上線**
- Translator 判斷要用哪 5 個屬性組合；工具檢查兩兩之間至少 2 個屬性不同。
- 某群不足 5 張：依該群的屬性寫補搜詞，回到 ①③，補到足夠為止。
- 每群保留 **≥ 20 張**通過的圖，作為之後和 2D 生成對照的參考集。上線只需要 5 張。
- 每群挑 5 張，使去色後影像向量的 Vendi 分數最大。
- 驗證純度：每群 5 張的三個屬性必須完全一致，不一致就退回。通過後寫入新版資料夾，並產生**結果頁**和人工標註檔。

---

## 3. 屬性分類表

一群由「**主色 × 形狀 × 材質**」定義，形狀 = 筒高 + 輪廓類型。

### 3.1 主色（像素量測，不用模型）

- **量測範圍**：去背後的鞋身，**扣除下方的鞋底帶**，避免生膠底、白色大底干擾鞋面主色。
- **色名**：每個像素用 van de Weijer et al. (2009) 的 sRGB → 11 色名對照表歸類。
- **對照表檔案**：`agents/translator/w2c11.npy`（32768 個 RGB 區間 × 11 色名機率），取自原作者的 w2c 表（經 [NamedCurves](https://huggingface.co/spaces/davidserra9/NamedCurves) 的公開複本轉存）。
- **主色**：面積最大的色名。**配色**：第二大、且佔 ≥10% 的色名，只記錄、不用來分群。

| 色名 | 涵蓋 | 注意 |
|---|---|---|
| black | 黑、深炭灰 | |
| white | 白、偏白 | 米白／奶油色可能被歸到 white、yellow 或 brown；retro 常見，試跑時要回報分布 |
| grey | 淺灰到中灰、銀灰 | 金屬銀會因反光被拆成 grey 和 white |
| brown | 咖啡、駝色、焦糖、深卡其 | |
| red | 紅、酒紅 | |
| orange | 橘、鐵鏽橘 | |
| yellow | 黃、芥末黃 | |
| green | 綠、橄欖綠、墨綠 | |
| blue | 藍、海軍藍、天藍 | |
| purple | 紫 | |
| pink | 粉紅 | 這是鞋子的顏色分類，與「UI 不准粉紅」無關 |

### 3.2 筒高（雙模型共識；量測值只做核對）

| 類別 | 定義 |
|---|---|
| low | 鞋口在腳踝骨以下 |
| mid | 鞋口約在腳踝骨 |
| high | 鞋口高過腳踝骨 |

**實作時的調整（2026-12-17）**：原本要用輪廓量測，但用 retro 現有 25 張實測後發現，代理值（鞋身較高一端的高度 / 鞋長）把多數低筒鞋量成 0.34–0.45，會被歸成 mid，還有一張因去背誤差量出 2.18。所以改為：筒高由兩個評審判斷，並納入辯論；量測值寫入紀錄，在結果頁標出「量測與評審不一致」，並依評審的判斷統計量測值的分布，用來校正門檻（暫定 0.35 / 0.50）。

### 3.3 輪廓類型（雙模型共識）

| 類別 | 判斷特徵 |
|---|---|
| court / tennis | 平而薄的杯底、低矮輪廓、鞋面乾淨少拼接、圓鞋頭 |
| runner | 鞋跟較高的楔形中底、流線鞋頭、鞋面多層拼接（尼龍、麂皮、網布） |
| basketball | 厚實杯底、有填充的鞋口、多為中高筒，可能有魔鬼氈或腳踝帶 |
| skate | 寬版、厚舌片與填充鞋口、平底硫化底或杯底、鞋頭耐磨補強 |
| chunky / dad | 多層厚中底、鞋身大量疊層、整體笨重 |
| canvas plimsoll | 帆布鞋面、硫化橡膠底、圍條（foxing）、常有橡膠鞋頭 |
| slip-on | 無鞋帶，靠鬆緊帶或彈性側片穿脫 |
| other | 以上都不符合（登山風、厚底台、特殊結構等）。**不能成群**，因為內部組成太雜 |

### 3.4 材質（雙模型共識，判斷鞋面主要材質）

| 類別 | 判斷特徵 |
|---|---|
| smooth leather | 光滑或有細紋的皮革，含塗層皮 |
| suede / nubuck | 有絨毛感的起毛皮，表面不反光 |
| canvas / textile | 可見經緯織紋的布料 |
| mesh / knit | 有孔洞的網布或針織 |
| synthetic / patent | 高光澤漆皮、塑膠感合成皮、TPU 疊層 |
| uncertain | 無法從照片判斷，或兩種材質面積相當。**不能成群** |

- **主要材質** = 鞋面面積過半的材質。
- **群間差異**：主色、形狀、材質三項中至少 2 項不同。筒高或輪廓類型任一不同，就算形狀不同。

### 3.5 分類基準的來源，以及不在分類裡的處理

**只有顏色有明確的學術來源，其他三項是參考業界慣例擬的草案，沒有經過驗證。**

| 屬性 | 來源 | 可信度 |
|---|---|---|
| 主色 | van de Weijer et al., IEEE TIP 2009：英文 11 個基本色名，從真實網路圖片學出的 sRGB 對照表 | 高 |
| 筒高 | 業界通用說法；與 `agents/visual/feature_schema.csv` 的 `shoe_height: high\|mid\|low` 一致 | 類別可信；門檻 0.35 / 0.50 無來源，用試跑資料校正 |
| 輪廓類型 | 依零售常見鞋款分類擬定，未找到學術上公認的分類 | 低，未驗證 |
| 材質 | 依通用材質類別與業界鞋材慣例擬定 | 低，未驗證 |

較權威的參考是 ISO 19952:2025《Footwear — Vocabulary》的「鞋類材料」（3.1）與「鞋款類型」（3.4），但全文要付費，本輪不採用。

**判斷結果不在分類裡時：**
- 主色、筒高：一定落在某一類，但可能歸錯，例如米白。結果頁會回報分布。
- 輪廓類型、材質：兩個評審除了選類別，還要各寫 ≤6 字的**自由描述**（格式與 Visual 的 `extract_2d` 一致）。歸到 other 或 uncertain 的圖保留描述。
- **自動擴充**（全自動，不需人工確認）：
  1. 當 **≥ 8 張**圖的兩個評審描述指向同一種類型時，agent 提議新增類別；
  2. 兩個評審以辯論（最多 3 輪）確定新類別的名稱與判斷特徵；
  3. 只對 other 或 uncertain 的圖重新判斷是否屬於新類別。
- 新類別寫入 manifest 的分類表版本，並在結果頁標示「試跑中新增」。

---

## 4. 新的 kansei word（root）加入時

**現況**：Lead 在使用者第一次點選沒有 poll 的 root 時，才用舊方法建 set 1，不會跑新流程。

**改為**：
1. admin 透過 `vocabulary-curation` 加入或替換 root、新的分支建好之後，Translator **立刻在背景啟動** `reference-set-curation`。全程自動，不需要人工。
2. 狀態：`none → building → live`（中途只有 `paused_budget`，也就是碰到花費上限、等待請示）。
3. 建好之前**不顯示任何圖片**，連一般圖片也不給，以免使用者對這個字產生錯誤印象（admin，2026-12-17）。這個 root 在 UI 上**鎖住**並標示「準備中」，比照「無圖的 feature 鎖住」的現有做法。完成後 25 張一次出現。
4. 驗收測試（試跑前完成）：用測試 root 模擬「加入新字」，確認背景工作有啟動、狀態依序推進、`live` 之前這個 root 是鎖住的，而且不會給出任何圖片。

**retro 試跑的特殊處理**：舊版保留；新版完成後先呈現給 admin，admin 同意後才切換。之後新加入的 root 一完成就自動上線。

---

## 5. 實作內容

| # | 檔案 | 內容 |
|---|---|---|
| 1 | `agents/translator/reference_set.py`（新增） | 不呼叫模型的純函式：錨點判定合併、辯論終止、群間差異、純度、花費累計、色名量測、筒高量測 |
| 2 | `agents/translator/tools.py` | 新增 10 個工具（§6），規則由工具強制 |
| 3 | `agents/translator/skills/reference-set-curation/SKILL.md`（新增） | 步驟、需要判斷的地方（挑組合、寫補搜詞）、每條規則的理由、禁止事項、已知限制 |
| 4 | `agents/translator/agent.md` | skill 表格加一列；Lead／Translator／Trend 分工 |
| 5 | `agents/translator/skills/vocabulary-curation/SKILL.md` | 加入新 root 後啟動 `reference-set-curation` |
| 6 | `agents/lead/agent.md`、`agents/lead/skills/kansei-poll/SKILL.md`、UI template | root 為 `live` 時顯示新版；未完成時鎖住並標示「準備中」，不顯示任何圖片（改 template 後跑 `build_ui`） |
| 7 | `agents/translator/diversity_embed.py`（新增，在 `.venv-eval` 以子程序執行） | 去色後的影像向量，以及 Vendi 計算 |
| 8 | `agents/translator/selftest.py` | 第 1 項的離線測試、未載入 skill 時拒絕、新 root 模擬 |
| 9 | 結果頁與人工標註檔產生器 | 最後呈現用，見 §7 |

**讓 agent 知道細節的方式**：規則和量測寫在工具裡，由工具強制；步驟和理由寫在 SKILL.md；進度寫在 `data/poll_v2/<root>/state.json`，每次 run 一開始先讀。`load_skill` 被呼叫時在狀態檔記一筆，工具開頭先檢查，沒有就拒絕。

---

## 6. 工具清單（Translator；實作名稱）

| 工具 | 做什麼 | 強制的規則 |
|---|---|---|
| `curation_status(root)` | 狀態、花費、各步驟數量、可用的屬性組合、各群缺額、建議的下一步 | 每次 run 都先呼叫 |
| `refset_pool(root, aim)` | 建空的候選池，並取得兩個評審各自寫的搜尋詞（交給 Trend） | — |
| `vet_and_measure(pool)` | 現有的自動檢查（照片審查、去背、Lead 的 L1/L2、去重），加上主色、配色、筒高量測值 | 純量測，加上現有規則 |
| `choose_anchors(root)` | 雙模型在同一張編號拼圖上各推薦，交叉討論出 3 張錨點 | 最多 3 輪；錨點定了才能評審，之後不能改 |
| `judge(root)` | 典型度（2 模型 × 2 順序）加上屬性與除錯分數（兩個模型各一次，附三張錨點） | 固定次數；呼叫失敗最多重試一次，不會猜答案 |
| `debate(root)` | 處理意見不同的項目（典型度或任一屬性） | 最多 3 輪；改答案沒附圖上特徵就不算 |
| `outside_descriptions(root, attr)` | 歸到 other 或 uncertain 的圖和描述，讓 agent 看圖 | — |
| `expand_taxonomy(root, attr, name, features, members)` | agent 提議新類別，由雙模型決定 | ≥8 張；雙模型同意名稱，且兩者都確認 ≥8 個成員 |
| `propose_groups(root, groups)` | 登記 5 個組合 | 兩兩至少 2 個屬性不同 |
| `look_group(root, group)` | 看某群的成員，幫助寫補搜詞 | — |
| `pick_diverse(root)` | 每群用去色向量的 Vendi 挑 5 張 | 只從通過的圖中挑；同型號不重複 |
| `commit_set(root)` | 寫入新版、產生結果頁和人工標註檔 | 再驗一次純度；不覆蓋舊版 |

所有會花錢的呼叫都把費用累加到狀態檔，超過 US$10 時拒絕，並提示用 `request_approval` 請示。

**新版資料** `data/poll_v2/<root>/`：`manifest.json`（錨點、組合、每張圖的屬性、量測值、4 次典型度判斷、辯論紀錄、除錯打分、來源）、`group<k>/p1..p5.png`、`reference/`（每群 ≥20 張）、`state.json`、`result.html`。

---

## 7. 最後呈現的結果

`result.html`：一頁 5 群 × 5 張。
- 每群標示屬性組合、群內張數、參考集張數、Vendi 分數。
- 每張附上：典型度判斷（4 次）、屬性、主色色塊、筒高數值、辯論紀錄（有的話）、來源。
- 頁尾附整體統計：錨點 3 張、兩模型一致率（κ）、自我一致率、改答案次數與附和率、花費、淘汰原因分布。

**人工標註檔**（之後再標）：約 60 張圖的 retro 判定、材質、主色（含約 15 張其他 root 的圖），約 30 組三張圖的多樣性判斷，以及一致性計算腳本。

---

## 8. Checkpoints

| CP | 內容 |
|---|---|
| CP1 | admin 核准本計劃與 §3 分類表 |
| CP2 | 程式完成：離線測試、新 root 模擬測試。admin 同意後推上 GitHub |
| — | **另一台自動執行 retro**，過程不呈現（只有碰到花費上限會停） |
| CP3 | 呈現最後的共識結果（§7），由 admin 決定是否切換，以及是否做其他四個 root |

---

## 9. 已知限制

1. **共識不等於正確**：不同公司的模型錯誤也高度相關（Kim et al., ICML 2025）。完成人工標註前，無法證明判斷符合人的感受。錨點也由 AI 決定，所以「及格線」本身同樣未經人工驗證。
2. **去色向量的多樣性量法未驗證**：要等人工標註的三張圖判斷。
3. **搜尋來源偏差**：群的組成反映市場上在賣什麼（Torralba & Efros, CVPR 2011）。結果頁會列出品牌與來源分布。
4. **材質辨識困難**：只分粗類，並允許「不確定」。
5. **米白色可能被分散到不同色名**：試跑時回報。如果 retro 的米白鞋因此被拆散，再討論是否合併色名。
6. **輪廓類型與材質的分類表是未驗證的草案**（§3.5）。自動擴充的類別同樣只經過雙 AI 共識，沒有人工驗證。

---

## 參考文獻

- 多模態模型擔任評審：Chen et al., ICML 2024. https://arxiv.org/abs/2402.04788
- 評審偏差與位置偏差：Zheng et al., NeurIPS 2023. https://arxiv.org/abs/2306.05685
- 多模型評審團：Verga et al. 2024. https://arxiv.org/abs/2404.18796
- 多模型辯論：Du et al., ICML 2024. https://arxiv.org/abs/2305.14325
- 辯論中的附和：https://arxiv.org/pdf/2509.23055 、 https://arxiv.org/pdf/2509.05396
- 評審模型重跑不一致：https://arxiv.org/html/2510.27106 、 https://arxiv.org/abs/2412.12509
- 模型錯誤相關：Kim et al., ICML 2025. https://arxiv.org/abs/2506.07962
- 顏色命名：van de Weijer et al., IEEE TIP 2009. https://lear.inrialpes.fr/people/vandeweijer/color_names.html
- 材質辨識：https://arxiv.org/html/2603.17390 、 https://arxiv.org/html/2503.23062v3
- 資料集偏差：Torralba & Efros, CVPR 2011. https://people.csail.mit.edu/torralba/publications/datasets_cvpr11.pdf
- 感性工學代表樣本：https://www.aidic.it/cet/15/46/001.pdf 、 https://reference-global.com/article/10.2478/ftee-2024-0003?tab=article
- 感性評價的個人差異：Ishihara et al. 1999. https://www.jstage.jst.go.jp/article/kei1999/1/1/1_1_49/_article/-char/ja
- 典型度與新穎度：Hekkert et al. 2003. https://research.vu.nl/en/publications/most-advanced-yet-acceptable-typicality-and-novelty-as-joint-pred/
- 檢索結果多樣化：Agrawal et al., WSDM 2009. https://khoury.northeastern.edu/home/vip/teach/IRcourse/5_eval_userstudy/other_notes/diversifying-wsdm09.pdf
- Vendi Score：Friedman & Dieng, TMLR 2023. https://arxiv.org/abs/2210.02410
- 多樣範例與創意：Siangliulue et al., CSCW 2015. https://iis.seas.harvard.edu/papers/siangliulue15ideation.pdf
- Density / coverage：Naeem et al., ICML 2020. https://arxiv.org/abs/2002.09797
