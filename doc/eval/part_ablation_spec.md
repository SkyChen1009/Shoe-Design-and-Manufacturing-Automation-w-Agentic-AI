# 部件級 Ablation 實驗：實作規格（v1，2026-12-07）

> 給 VS Code 的 Claude Code 讀的交接文件。依 `D:\Sky\KE engine\CLAUDE.md`：**每一步用中文說明並先徵求 Sky 同意再執行**。
> 理論與文獻背景見 Claude Doc「Kansei Engine 評估 survey」議題二第 6 節：
> https://claude.ai/code/artifact/e5547974-78a0-4c75-8fc5-1124c1ac31ec

---

## 0. 實驗目的（只做這件事）

用 inpaint 把鞋的 6 個部件逐一（與組合）換成中性版本，量 CLIP 對 **root 字** 的相似度掉多少，
回答兩個問題：

1. **側視圖**：每個部件在 2D 設計圖與 3D mesh 渲染上各貢獻多少 root 感？轉成 3D 後哪個部件的 root 感消失了（Δ_p）？
2. **3/4 視圖**：在 3D 上，側視被遮住的部件（例如舌片、toe box 頂面、eyelet）是否其實承載 root 感？

**這一輪不做**（避免混淆實驗意圖，Sky 2026-12-07 決定）：feature 字評分、非目標對照字、無材質（R_geo）渲染、
make_views 的 front/back/bottom 三張參考視圖、人工評分、回饋路由。

---

## 1. 已確認的決定（Sky 2026-12-07）

| # | 決定 |
|---|---|
| 1 | 遮罩填補用 **LaMa**（不用 SD inpainting：它需要文字提示，可能把風格畫回去）。語意 = 「把該部件換成中性版本」，不是「讓部件消失」 |
| 2 | 2D 參考只用**設計圖本身（側視圖）** |
| 3 | 視圖 = **側視圖 + 3/4 視圖，兩者分數分開呈現**。2D 設計圖只有側視，所以 Δ_p 只在側視圖計算；3/4 只做 3D 內部分析 |
| 4 | 評估渲染改用 **EEVEE + 中性燈光**；試跑時同時渲染 Workbench，比較部件排序後再定案（見 §6 CP4） |
| 5 | CLIP = **OpenCLIP ViT-L-14，LAION-2B 預訓練**。理由：Gandelsman et al. (ICLR 2024) 的 head 角色（L22.H1 形狀、L22.H11 顏色、L23.H12 紋理）是在 ViT-L 上標出的 |
| 6 | 只用 **root 字**。feature 只記錄在表格，不評分 |
| 7 | 三雙鞋，root 與 feature 皆不同（見 §2） |
| 8 | 部件遮罩以 `parts.py` 生成的部件圖為參考；先試 PerSAM，失敗再用備案（見 §4 S2）。切法由 Claude 判斷 |
| 9 | 低可見度部件照算；只有 CI 完全落在 ±δ 內才記為「側視下不影響 root 感」的證據（見 §5） |

---

## 2. 資料

| 設計 | root | feature |
|---|---|---|
| `design_minimal_light_20261106-120358` | minimal | light |
| `design_retro_chic_20261117-183857` | retro | chic ← **試跑（pilot）用這雙** |
| `design_sporty_modern_20261106-145218` | sporty | modern |

每雙鞋用到的檔案（路徑相對於 `KanseiAgents/data/generated/`）：

- 設計圖：`designs/<design>.png`（側視，1024×1024）；去背版 `designs/<design>.pruned.png`
- 部件圖：`designs/parts/<design>/{upper,vamp,toe_box,counter,eyelet,sole}.png`（白底、**攤平的版型片**，姿態與組裝後不同）
- Mesh：`meshes/<design>.glb`（Meshy 直接輸出、帶材質）。**不要用** `.cavity_*` / `.align` / `.scaled` 版本：那些是後處理，不是 2D→3D 轉換的直接結果

6 個部件定義沿用 `agents/mesh/parts.py` 的 `PARTS`：upper（quarters）、vamp（含 tongue）、toe_box、counter（含 collar）、eyelet、sole。

---

## 3. 程式結構與環境

```
KanseiAgents/agents/eval/part_ablation/
  requirements-eval.txt   # 獨立環境，不動主 pipeline 的 requirements.txt
  config.py               # 三雙鞋、視角、門檻、prompt 模板、隨機種子
  render.py               # Blender（runtime/paths.py 的 BLENDER，可用 BLENDER_EXE 覆寫；headless）EEVEE/Workbench 渲染
  align.py                # 側視相機對齊（剪影 IoU 最佳化）
  masks.py                # 部件遮罩：PerSAM → 備案
  inpaint.py              # LaMa
  score.py                # OpenCLIP 相似度、R_p、隨機面積對照、Shapley
  report.py               # CSV + 總表 markdown + 疊圖
  run.py                  # 依 checkpoint 分段執行：--stage render|masks|score|report
results/part_ablation/<design>/{side,threequarter}/...
```

- 建議獨立 venv（主 pipeline 是 CPython 3.13、無 torch）。Python 版本與 torch/CUDA 版本請 Claude Code 先在 Sky 的機器上確認相容性再裝。
- 需要的模型權重：OpenCLIP ViT-L-14（LAION-2B）、LaMa（big-lama）、SAM（PerSAM 用）、備案用 Grounded SAM 與 DINOv2。**下載前列出檔名、來源、大小，徵求同意。**
- 所有隨機性（隨機遮罩）固定種子，寫進 `config.py`。

---

## 4. 流程

### S1 渲染（render.py, align.py）

- **側視圖**：相機須對齊設計圖。以 `<design>.pruned.png` 的前景剪影為目標，最佳化 mesh 的 yaw / scale / 平移，使渲染剪影與設計圖剪影的 IoU 最大。輸出對齊 IoU；**IoU < 0.85 時停下來給 Sky 看**（門檻為提議值）。
- **3/4 視圖**：外側前方 45°、仰角約 20°（與 `render_views.py` 的 elevation 0.36 一致）。
- 背景白色、1024×1024、EEVEE、中性三點燈。pilot 另外輸出同視角的 Workbench 版本（只用於 CP4）。
- 每張圖輸出 `image.png` 與前景遮罩 `fg.png`。

### S2 部件遮罩（masks.py）

對每張評估影像 X ∈ {I_2D(側), R_side, R_34}，產生 6 個互斥的部件遮罩 M_p：

1. **首選 PerSAM**：參考影像 = 部件圖；參考遮罩 = 部件圖的非白前景。在 X 上切出同一部件。
2. **備案**（PerSAM 對某部件失敗時）：Grounded SAM 以部件名稱為文字提示產生候選遮罩 → 每個候選裁切後與部件圖算 DINOv2 特徵相似度 → 取最相似者。
3. 後處理：遮罩限制在鞋的前景內；部件間重疊時依面積較小者優先；不屬於任何部件的像素（鞋帶等）標為 `unassigned`，報告其面積比例。
4. 記錄每個部件用了哪種方法（PerSAM / 備案）。
5. **可見面積** a_p = |M_p| / |前景|。

> 「攤平版型 vs 組裝後彎曲」的差距比 PerSAM 原本處理的換姿勢情境大，所以 S2 結果**一定要經 CP2 由 Sky 目視確認**。

### S3 評分（inpaint.py, score.py）

- **相似度**：s(X) = cos(E_img(X), E_txt(t))，E 為 OpenCLIP ViT-L-14。
- **prompt**：只含 root 字的 5 個模板，例如
  `"An image of a sneaker with {root} design"`, `"A photo of a {root} sneaker"`, `"A {root} style shoe"`, `"A product photo of a {root} sneaker"`, `"A sneaker that looks {root}"`。
  模板的變異用來估計 CI；每個模板都只含 root 字（符合決定 6）。
- **填補**：LaMa，遮罩先外擴 15 px（提議值）避免邊緣殘留。
- **Leave-one-out**：R_p(X) = s(X) − s(LaMa(X, M_p))
- **同面積隨機對照**：對每個 p，在前景內產生 K = 20 個面積等於 |M_p| 的隨機連通區塊 M'，
  R̃_p(X) = R_p(X) − mean_{M'} [ s(X) − s(LaMa(X, M')) ]
- **Shapley（交互作用）**：特徵 = 6 個部件，v(S) = s(只保留 S 中的部件、其餘全部 LaMa 填補)。
  2⁶ = 64 種組合，精確計算：
  φ_p = Σ_{S ⊆ N\{p}} |S|!(6−|S|−1)!/6! · [v(S∪{p}) − v(S)]
- **Δ_p（只在側視）**：Δ_p = R̃_p(I_2D) − R̃_p(R_side)
- **附屬輸出**（不放主表）：同一套 R̃_p 改用 shape / color / texture head（L22.H1 / L22.H11 / L23.H12）的輸出計算，寫到 `heads.csv`。
- **不確定性**：對「prompt 模板 × 隨機對照抽樣」做 bootstrap（B = 2000），報 95% CI；建議用 BCa 區間（percentile 區間在小樣本下涵蓋率不足）。
  **注意**：這個 CI 只代表「同一雙鞋上評估器的測量雜訊」，三雙鞋是 pilot，不能推論到所有鞋。

### S4 報告（report.py）

輸出兩張分開的表（決定 3）：

**表 A：側視圖**（每雙鞋 × 6 部件）

| 設計 | root | feature | 部件 | 可見面積 a_p (2D / 3D) | R̃_p 2D [CI] | R̃_p 3D [CI] | Δ_p [CI] | φ_p 2D | φ_p 3D | 遮罩方法 | 判定 |

**表 B：3/4 視圖**（只有 3D）

| 設計 | root | feature | 部件 | 可見面積 a_p | R̃_p 3D [CI] | φ_p 3D | 遮罩方法 | 判定 |

另附：每張影像的部件遮罩疊圖、每個部件 leave-one-out 的 inpaint 結果圖、`unassigned` 面積、側視對齊 IoU。

---

## 5. 判定規則（實驗前固定，不可看完結果再改）

| 判定 | 條件 |
|---|---|
| **承載 root 感** | R̃_p 的 95% CI 完全 > +δ |
| **抵消 root 感** | R̃_p 的 95% CI 完全 < −δ |
| **不影響 root 感（該視角下）** | R̃_p 的 95% CI 完全落在 [−δ, +δ] 內（等價判定，TOST 邏輯） |
| **無法判定** | 其他情況（CI 跨過 ±δ） |
| **轉 3D 後 root 感消失（只限側視）** | 2D 判定為「承載」，且 Δ_p 的 95% CI 完全 > 0 |
| **低可見度標記** | a_p < 2%（提議值）時加註「低可見」，照樣計算；只有符合上面「不影響」條件，才記為「該視角下不影響 root 感」的證據 |

- **δ 的決定方式**：在 pilot 鞋上，用同面積隨機遮罩的 R 分布估計雜訊，δ = 2 × 其標準差（提議）。**pilot 後由 Sky 確認數值，再跑其他兩雙**；三雙鞋共用同一個 δ。
- 結論的範圍一律寫明視角，例如「側視下不影響」，不寫成「不影響風格」。

---

## 6. Checkpoints（每個都要停下來給 Sky 看、取得同意）

| CP | 內容 | Sky 要確認什麼 |
|---|---|---|
| CP1 | 環境與模型權重清單 | 安裝哪些套件、下載哪些權重（檔名、來源、大小） |
| CP2 | pilot 鞋 3 張影像的部件遮罩疊圖 | 遮罩切得對不對；哪個部件要改用備案 |
| CP3 | 側視對齊結果（疊圖 + IoU） | 3D 側視是否與設計圖同角度 |
| CP4 | 渲染引擎檢查：pilot 側視 EEVEE vs Workbench 的 R̃_p 排序（Kendall τ） | 用哪個引擎（提議：τ ≥ 0.8 表示影響小，兩者皆可；否則用 EEVEE） |
| CP5 | pilot 完整結果 + 提議的 δ | δ 數值；是否繼續跑另外兩雙 |
| CP6 | 三雙鞋的表 A、表 B | 最終結果 |

---

## 7. 計算量估計（每張影像）

- Shapley 64 組（其中已含 6 個 leave-one-out 與全保留）
- 隨機對照 6 部件 × 20 = 120
- 合計約 184 次 LaMa + 184 × 5 模板的 CLIP 文字比對（影像只需編碼一次）
- 每雙鞋 3 張影像（I_2D 側、R_side、R_34），pilot 多 1 張 Workbench → 三雙共約 1,800 次 LaMa。在 GPU 上屬分鐘級（估計值，以實測為準）。

---

## 8. 已知限制（報告中要寫出）

1. 這是對**評估器（CLIP）輸入**的 ablation，不是對 2D→3D 生成器的 ablation；「轉換讓部件 root 感消失」的推論，需另以人工 ablation 驗證 CLIP 與人的感知一致（下一階段）。
2. inpaint 把部件換成「中性版本」，結果依賴 LaMa 填出的內容；疊圖要保留供檢查。
3. 部件遮罩錯誤會直接傳到所有分數；鞋類部件無公開標註資料。
4. 只有 3 雙鞋，CI 是單雙鞋內的測量不確定性。

---

## 參考文獻

- AutoSpark（patch-inversion 公式 (1)）：Chen et al., UIST '24. https://doi.org/10.1145/3654777.3676337
- 遮擋敏感度：Zeiler & Fergus, ECCV 2014. https://arxiv.org/abs/1311.2901
- LaMa：Suvorov et al., WACV 2022. https://arxiv.org/abs/2109.07161
- 生成式填補作為歸因的反事實：Chang et al. (FIDO), ICLR 2019. https://arxiv.org/abs/1807.08024 ；Agarwal & Nguyen, ACCV 2020. https://arxiv.org/abs/1910.04256
- 基準選擇的影響：Sturmfels, Lundberg & Lee, Distill 2020. https://distill.pub/2020/attribution-baselines
- 隨機對照：Hooker et al. (ROAR), NeurIPS 2019. https://arxiv.org/abs/1806.10758 ；Adebayo et al., NeurIPS 2018. https://arxiv.org/abs/1810.03292
- Shapley / SHAP：Lundberg & Lee, NeurIPS 2017. https://arxiv.org/abs/1705.07874
- CLIP head 角色：Gandelsman, Efros & Steinhardt, ICLR 2024. https://arxiv.org/abs/2310.05916
- PerSAM：Zhang et al., ICLR 2024. https://arxiv.org/abs/2305.03048
- Grounded SAM：Ren et al., 2024. https://arxiv.org/abs/2401.14159
- 秩相似度 RBO：Webber, Moffat & Zobel, ACM TOIS 2010. https://doi.org/10.1145/1852102.1852106
- 等價檢定 TOST：Lakens 2017. https://pmc.ncbi.nlm.nih.gov/articles/PMC5502906
- 不顯著 ≠ 沒有效果：Altman & Bland, BMJ 1995. https://doi.org/10.1136/bmj.311.7003.485
- Bootstrap 區間在小樣本的涵蓋率：Hesterberg 2015. https://arxiv.org/abs/1411.5279
