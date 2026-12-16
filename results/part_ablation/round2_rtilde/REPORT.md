# 部件級 Ablation 完整報告（遮罩修正 + 四組 benchmark，2026-12-08）

規格：`doc/eval/part_ablation_spec.md`；執行紀錄：`results/part_ablation/RUN_LOG.md`；第一輪（點提示遮罩）的報告移到 `results/part_ablation/round1_point/REPORT.md`。
數值單位：R̃_p、Δ_p、φ_p 皆為 CLIP 餘弦相似度差 **×10⁻³**；CI 為 BCa 95%（B = 2000，seed 20261207）。

## 0. 結論摘要與解讀

以下是讀完結果後的人工解讀。§5 的判定規則、δ 的算法、各 benchmark 的設定，都在看結果之前就固定了，沒有因結果更動。

### 0.1 主結果（polygon 遮罩 + LaMa + EEVEE）

1. **鞋底（sole）是唯一穩定承載 root 感的部件。**
   - 依規則判為承載的格：retro 的 3D 側視（+27.5）與 3/4 視（+27.0），minimal 的 2D 與 3D 側視（+28.4、+38.8）。
   - 九張圖的鞋底 R̃ 全部 > 0，在 polygon、point、mean、blur、white、wb 六個變體也全部 > 0（§6.1）。
   - sporty 的鞋底 R̃ 也有 +16 到 +29，但 CI 很寬（例如 3D 側視 [+9.5, +40.4]），所以判為「無法判定」。
2. **三雙鞋都沒有部件符合「轉 3D 後 root 感消失」。**
   - 這條規則要求該部件在 2D 先判為承載。
   - 唯一在 2D 承載的是 minimal 的鞋底，但它的 Δ = −10.4 [−20.3, −2.7]，方向相反：3D 的鞋底比 2D 更 minimal。
3. **唯一的「抵消」是 sporty 3D 側視的 vamp（−25.3 [−30.1, −21.5]）。** 拿掉鞋頭前段後，CLIP 反而覺得這雙鞋更 sporty。
   - 這個方向在所有變體都成立：六個變體的 R̃ 都 < 0（−6 到 −35），其中三個判為抵消。
   - 3/4 視也一律為負。
   - 2D 上只有 −11.0，所以 Δ = +14.3 [+9.8, +18.8]：在 3D 上，這塊鞋面拉低 sporty 感的程度比 2D 大。
4. **Δ_p 的描述性型態。** 下面這些 CI 不跨 0，但 2D 都沒有達到「承載」，所以在規則上不算「消失」：
   - **minimal 的 counter**：Δ 在六種方法下都 < 0（−7.4 到 −13.2）。3D 的後跟片比 2D 更帶 minimal 感，是最一致的 2D/3D 差異。
   - **sporty 的 sole**：Δ 在 polygon、point、mean、blur、white 都 < 0（−6.4 到 −17.7）。3D 的厚中底更有 sporty 感。
   - **sporty 的 upper**：Δ 在 polygon、mean、blur、white 都 > 0（+9.5 到 +17.0）。2D 鞋面的 sporty 訊號在 3D 上變弱，是「轉 3D 後減弱」最一致的候選。
   - **sporty 的 vamp**：Δ 在 polygon、point、white 都 > 0（+12.7 到 +17.7）；mean、blur 的 CI 跨 0。
   - **retro 的 counter（含白色 collar）**：Δ = +20.5 [+15.0, +25.7]，是主結果裡最大的 Δ。但它只在 LaMa、白色填補與第一輪點提示時為正；換成 mean 或 blur 就消失。所以這個 Δ **取決於填補方法**，不能當作結論。

### 0.2 四組 benchmark 告訴我們什麼

1. **遮罩方法：結論對遮罩品質中度敏感；規格原文的 PerSAM 方法不可用。**
   - **point 與 polygon 比較**：判定一致 83%，κ 0.62，ρ 0.67。主要結論（鞋底承載）相同。
   - 個別部件差異很大：單色鞋的點提示遮罩與 polygon 的 IoU 只有 0.38–0.39。例如 sporty 的 vamp，用 polygon 是 −25.3（抵消），用 point 只有 −5.9，因為第一輪的 vamp 切到的是另一塊。
   - 第一輪 minimal 和 sporty 的部件級數字不應再使用。
   - **規格原文的 PerSAM → Grounded SAM**：在三雙鞋上都失敗。PerSAM 對同材質的鞋面部件幾乎都回傳整片鞋面，依「重疊給較小者」處理後大多只剩碎片：未指派 52–94%，與 polygon 的平均 IoU 只有 0.02–0.25，κ = 0.11。它的判定不能解讀，例如 sporty r_side 的 eyelet 遮罩其實是 42% 的鞋面。
   - 一個附帶觀察：retro i2d 的 persam「vamp」其實是紅色飾條（5%），R̃ = +13.2，以它自己的 δ 判為承載。這暗示飾條本身可能帶 retro 訊號；在 polygon 定義中，飾條屬於整片 upper（+5.8）。
2. **填補方法：影響和遮罩差不多大，而且 LaMa 不是「中性」的。**
   - 與 LaMa 比較，判定一致率 57–72%，κ 0.22–0.42。mean 的一致率最低，無法判定也最多（21 格）。
   - 從 `bench/fill_examples.png` 可以看到，LaMa 補大片部件時常補成淡色或白色的模糊塊，把旁邊白色中底的顏色帶進來，而不是「同材質的中性版本」。
   - 填補顏色與部件本身相近時，效果會被低估。例如 minimal 的白鞋底用白色填補，3D 側視只剩 +7.8，LaMa 則是 +38.8。
   - blur 保留部件的顏色、只拿掉形狀與紋理。在 blur 下鞋底效果最大（minimal 2D/3D：+44.7 / +53.4），表示鞋底的 root 訊號主要來自**形狀與紋理**，不只是顏色。
   - 不受填補方法影響的只有：鞋底為正、sporty 的 vamp 為負、minimal 的 counter Δ 為負（§6.1）。
3. **渲染引擎：數值相關高，但部件排序不穩。**
   - EEVEE 與 Workbench 的 R̃ 相關 ρ = 0.73（各變體中最高），正負號一致 81%。
   - 但判定一致只有 61%，κ 0.25。每張圖的部件排序 Kendall τ 在 0.07–0.73 之間，全都低於規格 CP4 的 0.8 門檻。
   - 例如 retro 3D 側視的 upper：EEVEE +6.5，Workbench +19.4。minimal 3D 側視的 counter：EEVEE +6.9，Workbench −10.4。
   - 依規格仍用 EEVEE。但「3D 上某部件是否帶 root 感」有一部分取決於材質與光影的呈現方式。
4. **判定門檻 δ：承載的數量幾乎由 δ 決定。**
   - δ = 1×SD 時：承載 10、抵消 3。
   - δ = 2×SD（規格）時：承載 4、抵消 1。
   - δ = 3×SD 時：只剩 minimal 3D 側視的鞋底一格承載。
   - 1×SD 與 2×SD 的判定一致率只有 50%。改用「每張圖自己的 SD」時一致 87%，承載與抵消的格數完全相同（4 / 1）。
   - 唯一在 1×、2×、3× 與每圖 δ 下都承載的，是 minimal 3D 側視的鞋底。

### 0.3 可以怎麼說（結論強度）

- **可以說**：在這三雙鞋上，鞋底是 CLIP 判斷 root 風格最依賴的部件。這個結論不受遮罩方法、填補方法、渲染引擎影響，只有承載的格數會隨 δ 改變。sporty 的鞋頭前段（vamp）在 3D 上會拉低 sporty 感。
- **只能描述、不能下結論**：其他部件的承載、不影響或消失，以及大多數 Δ_p。它們的判定在四組 benchmark 中常常改變。
- **沒有證據支持**「2D 上承載 root 感的部件在轉 3D 後消失」：沒有任何一格符合。

### 0.4 限制

- polygon 是 Claude 依影像畫的，不是鞋類專家標註。sporty 沒有縫線，部件邊界是依解剖位置的約定。3/4 視圖交叉鞋帶之間露出的鞋舌，整塊算在鞋帶內。
- 只有 3 雙鞋、每雙 5 個模板。CI 主要受模板間差異影響，所以很寬；要讓「消失」的判定有機會成立，需要更多設計或模板。
- 大片部件用 LaMa 填補時不是中性的（見 0.2 第 2 點）。同面積隨機遮罩對照的位置在鞋內部，比較少碰到輪廓；鞋底、鞋頭這類輪廓部件被移除時，鞋的外形改變比較大，效果可能被高估。
- persam benchmark 完全照規格原文執行，沒有加入第一輪 CP2 之後的補救，代表的是「規格方法本身」的結果。

## 1. 這一輪做了什麼

- **遮罩修正**：第一輪的自動點提示遮罩在單色鞋（minimal、sporty）上切錯（未指派 22–35%，多個部件只切到碎片）。這一輪改由 Claude 依每張圖自己的縫線畫 polygon（`polygons.json`，可重現；標註者記為 Claude），九張圖（3 雙 × i2d / r_side / r_34）各自標，不互相轉移。sporty 是一體針織鞋面、沒有裁片縫線，邊界依解剖位置（後跟杯到領口最低點 = counter；最後一個鞋眼之前 = vamp；鞋頭前 ~16% = toe_box）。鞋帶標成 laces（不填補，規格的 unassigned）。疊圖總表：`bench/masks_polygon_sheet.png`（第一輪點提示：`bench/masks_point_sheet.png`；規格 PerSAM：`bench/masks_persam_sheet.png`）。
- **主結果** = polygon 遮罩 + LaMa + EEVEE（其餘設定與規格相同：64 個 Shapley 子集、K = 20 個同面積隨機連通遮罩、5 個 root 模板、OpenCLIP ViT-L-14 LAION-2B）。
- **四組 benchmark**（每組只改一個設定，其餘同主結果）：
  1. 遮罩方法：polygon（主）vs 第一輪點提示（point，沿用第一輪分數）vs 規格原文的 PerSAM → Grounded SAM + DINOv2（persam）。
  2. 填補方法：LaMa（主）vs 周圍 15 px 平均色（mean）vs 高斯模糊 σ = 46 px（blur，等於 CLIP 224 px 輸入上的 σ = 10，Fong & Vedaldi 2017）vs 純白（white）。隨機對照用同一種填補。
  3. 渲染引擎：EEVEE（主）vs Workbench（wb），三雙鞋 × 側視與 3/4 視，相機與 EEVEE 相同（輪廓 IoU ≥ 0.9998），遮罩直接沿用。
  4. 判定門檻 δ：1× / 2×（規格）/ 3× pooled SD，加上「每張圖用自己的隨機遮罩 SD」的 δ。

## 2. 固定設定

- δ（規格 CP5 規則：pilot 三張圖 × 6 部件同面積隨機遮罩 R 的 pooled SD × 2，三雙共用）：主結果 SD = 8.67×10⁻³ → **δ = 17.34×10⁻³**。各 benchmark 變體用同一條規則以自己的分數重算 δ（填補方法改變了分數尺度，用同一個 δ 不公平），數值見 §8。
- 對齊 IoU（CP3，門檻 0.85）：retro_chic 0.957、minimal_light 0.950、sporty_modern 0.942。
- 判定規則（§5，實驗前固定，未因結果更動）：CI 完全 > +δ 承載；完全 < −δ 抵消；完全落在 [−δ, +δ] 不影響（該視角下）；其餘無法判定。「轉 3D 後 root 感消失」= 2D 承載且 Δ_p 的 CI 完全 > 0。a_p < 2% 標低可見。

## 3. 表 A：側視圖（主結果：polygon + LaMa + EEVEE）

| 設計 | root | 部件 | a_p 2D / 3D | R̃_p 2D [CI] | R̃_p 3D [CI] | Δ_p [CI] | φ_p 2D | φ_p 3D | 判定 | 標記 |
|---|---|---|---|---|---|---|---|---|---|---|
| retro_chic | retro | upper | 31.9% / 32.0% | +5.8 [-6.4, +13.3] | +6.5 [-5.9, +15.0] | -0.7 [-8.9, +8.5] | +10.5 | +8.9 | 2D 不影響 / 3D 不影響 | — |
| retro_chic | retro | vamp | 12.5% / 12.2% | +2.9 [-1.2, +7.2] | +12.2 [+8.4, +17.1] | -9.3 [-15.0, -4.7] | -1.5 | +0.6 | 2D 不影響 / 3D 不影響 | — |
| retro_chic | retro | toe_box | 9.4% / 9.7% | -1.3 [-3.9, +1.9] | -7.5 [-11.3, -3.7] | +6.2 [+1.6, +11.5] | -12.3 | -8.5 | 2D 不影響 / 3D 不影響 | — |
| retro_chic | retro | counter | 13.8% / 17.5% | +14.6 [+10.9, +18.6] | -6.0 [-10.9, -1.3] | +20.5 [+15.0, +25.7] | +4.0 | -5.5 | 2D 無法判定 / 3D 不影響 | — |
| retro_chic | retro | eyelet | 6.3% / 5.5% | +2.5 [-2.1, +5.6] | +15.1 [+12.4, +18.6] | -12.6 [-16.2, -9.4] | +0.4 | +8.6 | 2D 不影響 / 3D 無法判定 | — |
| retro_chic | retro | sole | 17.9% / 17.7% | +26.8 [+14.3, +35.7] | +27.5 [+19.6, +34.8] | -0.8 [-10.3, +6.1] | +14.0 | +17.1 | 2D 無法判定 / 3D 承載 | — |
| minimal_light | minimal | upper | 27.6% / 29.9% | +1.0 [-3.6, +6.1] | -0.8 [-6.0, +5.3] | +1.8 [-5.9, +7.9] | +7.0 | -0.9 | 2D 不影響 / 3D 不影響 | — |
| minimal_light | minimal | vamp | 3.0% / 2.8% | +2.7 [+0.6, +4.5] | +0.1 [-1.4, +1.5] | +2.6 [+0.7, +4.6] | +16.4 | +8.5 | 2D 不影響 / 3D 不影響 | — |
| minimal_light | minimal | toe_box | 3.2% / 4.6% | +0.8 [-0.7, +2.0] | +1.7 [-0.3, +4.3] | -0.9 [-3.4, +1.9] | +16.8 | +15.3 | 2D 不影響 / 3D 不影響 | — |
| minimal_light | minimal | counter | 19.8% / 14.9% | -5.9 [-9.6, +0.9] | +6.9 [+2.9, +13.2] | -12.8 [-16.1, -9.3] | +14.8 | +28.3 | 2D 不影響 / 3D 不影響 | — |
| minimal_light | minimal | eyelet | 9.0% / 7.4% | -5.6 [-15.2, +1.8] | +5.8 [+1.1, +9.0] | -11.4 [-21.6, -5.7] | +21.9 | +8.1 | 2D 不影響 / 3D 不影響 | — |
| minimal_light | minimal | sole | 32.2% / 35.6% | +28.4 [+20.0, +34.6] | +38.8 [+33.3, +45.5] | -10.4 [-20.3, -2.7] | +27.0 | +33.1 | 2D 承載 / 3D 承載 | — |
| sporty_modern | sporty | upper | 25.9% / 25.1% | +14.8 [+10.0, +22.1] | +5.4 [-4.8, +12.4] | +9.5 [+2.3, +18.3] | -4.9 | -0.9 | 2D 無法判定 / 3D 不影響 | — |
| sporty_modern | sporty | vamp | 9.3% / 9.4% | -11.0 [-14.4, -6.9] | -25.3 [-30.1, -21.5] | +14.3 [+9.8, +18.8] | -8.0 | -9.3 | 2D 不影響 / 3D 抵消 | — |
| sporty_modern | sporty | toe_box | 4.3% / 4.5% | -9.7 [-17.0, -3.1] | -19.7 [-24.1, -15.2] | +10.0 [+5.2, +13.8] | -4.3 | -9.3 | 2D 不影響 / 3D 無法判定 | — |
| sporty_modern | sporty | counter | 7.3% / 8.4% | -7.3 [-14.3, -3.3] | -7.1 [-9.4, -4.8] | -0.2 [-5.8, +4.6] | -7.5 | -3.7 | 2D 不影響 / 3D 不影響 | — |
| sporty_modern | sporty | eyelet | 4.0% / 4.2% | -2.0 [-3.7, +0.0] | -0.9 [-2.7, +0.1] | -1.1 [-3.2, +1.6] | +1.7 | +2.6 | 2D 不影響 / 3D 不影響 | — |
| sporty_modern | sporty | sole | 40.1% / 43.9% | +16.3 [+1.0, +25.7] | +28.7 [+9.5, +40.4] | -12.4 [-21.2, -3.2] | -13.9 | +6.9 | 2D 無法判定 / 3D 無法判定 | — |

## 4. 表 B：3/4 視圖（只有 3D）

| 設計 | root | 部件 | a_p | R̃_p 3D [CI] | φ_p 3D | 判定 | 標記 |
|---|---|---|---|---|---|---|---|
| retro_chic | retro | upper | 25.6% | +5.1 [-7.2, +13.4] | +3.2 | 不影響 | — |
| retro_chic | retro | vamp | 16.1% | +1.8 [-3.4, +6.3] | +4.7 | 不影響 | — |
| retro_chic | retro | toe_box | 14.4% | -0.3 [-5.8, +5.1] | -10.1 | 不影響 | — |
| retro_chic | retro | counter | 10.1% | +3.6 [+0.4, +7.0] | -1.1 | 不影響 | — |
| retro_chic | retro | eyelet | 7.0% | +1.7 [-0.8, +4.6] | +3.0 | 不影響 | — |
| retro_chic | retro | sole | 13.2% | +27.0 [+22.1, +33.5] | +16.9 | 承載 | — |
| minimal_light | minimal | upper | 19.4% | +7.6 [+3.7, +11.5] | -3.7 | 不影響 | — |
| minimal_light | minimal | vamp | 4.5% | -7.1 [-9.8, -4.1] | -3.2 | 不影響 | — |
| minimal_light | minimal | toe_box | 13.4% | +2.6 [-1.8, +5.8] | -10.7 | 不影響 | — |
| minimal_light | minimal | counter | 10.8% | -16.5 [-20.7, -11.2] | -9.1 | 無法判定 | — |
| minimal_light | minimal | eyelet | 5.3% | +0.5 [-2.9, +3.0] | -2.7 | 不影響 | — |
| minimal_light | minimal | sole | 25.7% | +11.7 [+3.8, +21.9] | -0.8 | 無法判定 | — |
| sporty_modern | sporty | upper | 26.8% | +2.9 [-0.6, +7.8] | -6.3 | 不影響 | — |
| sporty_modern | sporty | vamp | 12.7% | -10.7 [-17.3, -6.5] | -12.3 | 不影響 | — |
| sporty_modern | sporty | toe_box | 4.5% | -2.5 [-5.0, +0.6] | -3.7 | 不影響 | — |
| sporty_modern | sporty | counter | 10.8% | -8.4 [-11.2, -5.3] | -9.3 | 不影響 | — |
| sporty_modern | sporty | eyelet | 4.3% | -5.7 [-7.3, -3.9] | -0.9 | 不影響 | — |
| sporty_modern | sporty | sole | 32.1% | +26.2 [+10.1, +37.5] | +7.6 | 無法判定 | — |

## 5. 規則摘出（主結果）

**retro_chic**（root = retro）
- 側視 2D 承載：無；側視 3D 承載：sole；3/4 視承載：sole
- 轉 3D 後 root 感消失：無
- 抵消：2D 無 / 3D 無 / 3/4 無
- 無法判定：2D counter、sole / 3D eyelet / 3/4 無

**minimal_light**（root = minimal）
- 側視 2D 承載：sole；側視 3D 承載：sole；3/4 視承載：無
- 轉 3D 後 root 感消失：無
- 抵消：2D 無 / 3D 無 / 3/4 無
- 無法判定：2D 無 / 3D 無 / 3/4 counter、sole

**sporty_modern**（root = sporty）
- 側視 2D 承載：無；側視 3D 承載：無；3/4 視承載：無
- 轉 3D 後 root 感消失：無
- 抵消：2D 無 / 3D vamp / 3/4 無
- 無法判定：2D upper、sole / 3D toe_box、sole / 3/4 sole

## 6. Benchmark 總表（每個變體 vs 主結果，同一批 design × image × part）

一致率 = 四類判定完全相同的比例；κ = Cohen's kappa；ρ = R̃ 的 Spearman 相關；τ = 每張圖 6 個部件排序的 Kendall τ 平均；尺度比 = |R̃| 中位數（變體 / 主結果）；承載數 = 判為承載的格數（主結果 / 變體）。

| 變體 | 改了什麼 | 格數 | δ ×10⁻³ | 判定一致 | κ | ρ | τ | 正負號一致 | 尺度比 | 承載數 主/變體 | 變體無法判定 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| point | 遮罩：點提示（第一輪） | 54 | 17.1 | 83% | 0.62 | 0.67 | 0.56 | 69% | 0.73 | 4 / 3 | 12 |
| persam | 遮罩：規格 PerSAM→Grounded SAM | 50 | 9.9 | 62% | 0.11 | 0.27 | 0.13 | 62% | 0.41 | 3 / 8 | 5 |
| mean | 填補：周圍平均色 | 54 | 12.3 | 57% | 0.22 | 0.63 | 0.61 | 67% | 1.01 | 4 / 5 | 21 |
| blur | 填補：高斯模糊 | 54 | 13.0 | 72% | 0.42 | 0.48 | 0.39 | 59% | 0.89 | 4 / 6 | 13 |
| white | 填補：白色 | 54 | 16.9 | 70% | 0.36 | 0.56 | 0.44 | 69% | 1.08 | 4 / 5 | 10 |
| wb | 渲染：Workbench | 36 | 16.0 | 61% | 0.25 | 0.73 | 0.51 | 81% | 1.27 | 3 / 2 | 12 |

### 6.1 跨變體穩健度（每個 design × 影像 × 部件）

比較的變體：polygon、point、mean、blur、white，3D 影像再加 wb（persam 遮罩大多失敗，不列入）。列出 R̃ 在所有變體正負號都相同、且至少一個變體判為承載或抵消的格。

| 設計 | 影像 | 部件 | 方向 | 承載/抵消的變體數 | R̃ 範圍 | 各變體判定 |
|---|---|---|---|---|---|---|
| retro_chic | i2d | sole | + | 1 / 5 | +4.3 ~ +26.8 | polygon:無法判定、point:無法判定、mean:不影響、blur:承載、white:無法判定 |
| retro_chic | r_side | sole | + | 3 / 6 | +16.7 ~ +27.5 | polygon:承載、point:無法判定、mean:無法判定、blur:承載、white:承載、wb:無法判定 |
| retro_chic | r_34 | sole | + | 3 / 6 | +11.5 ~ +27.0 | polygon:承載、point:承載、mean:無法判定、blur:無法判定、white:承載、wb:無法判定 |
| minimal_light | i2d | sole | + | 4 / 5 | +24.1 ~ +44.7 | polygon:承載、point:承載、mean:承載、blur:承載、white:無法判定 |
| minimal_light | r_side | sole | + | 5 / 6 | +7.8 ~ +53.4 | polygon:承載、point:承載、mean:承載、blur:承載、white:不影響、wb:承載 |
| sporty_modern | i2d | sole | + | 2 / 5 | +14.7 ~ +27.2 | polygon:無法判定、point:無法判定、mean:承載、blur:無法判定、white:承載 |
| sporty_modern | r_side | vamp | − | 3 / 6 | -35.1 ~ -5.9 | polygon:抵消、point:不影響、mean:無法判定、blur:無法判定、white:抵消、wb:抵消 |
| sporty_modern | r_side | sole | + | 3 / 6 | +24.7 ~ +38.9 | polygon:無法判定、point:無法判定、mean:承載、blur:承載、white:承載、wb:無法判定 |
| sporty_modern | r_34 | sole | + | 4 / 6 | +26.2 ~ +42.5 | polygon:無法判定、point:無法判定、mean:承載、blur:承載、white:承載、wb:承載 |

## 7. Benchmark 1：遮罩方法

### 7.1 遮罩與 polygon 的 IoU（polygon 當參考）

| 設計 | 方法 | upper | vamp | toe_box | counter | eyelet | sole | 平均 |
|---|---|---|---|---|---|---|---|---|
| retro_chic | point | 0.65 | 0.56 | 0.75 | 0.68 | 0.42 | 0.81 | 0.65 |
| retro_chic | persam | 0.00 | 0.00 | 0.24 | 0.00 | 0.39 | 0.88 | 0.25 |
| minimal_light | point | 0.40 | 0.00 | 0.68 | 0.33 | 0.03 | 0.87 | 0.39 |
| minimal_light | persam | 0.00 | 0.00 | 0.00 | 0.00 | 0.02 | 0.32 | 0.06 |
| sporty_modern | point | 0.09 | 0.41 | 0.43 | 0.25 | 0.19 | 0.89 | 0.38 |
| sporty_modern | persam | 0.00 | 0.00 | 0.00 | 0.00 | 0.12 | 0.00 | 0.02 |

### 7.2 規格 PerSAM 遮罩的方法與面積

| 設計 | 影像 | upper | vamp | toe_box | counter | eyelet | sole | 未指派 |
|---|---|---|---|---|---|---|---|---|
| retro_chic | i2d | GSAM 0% | GSAM 5% | GSAM 0% | GSAM 0% | GSAM 7% | PerSAM 15% | 72% |
| retro_chic | r_side | GSAM 2% | GSAM 6% | GSAM 0% | GSAM 0% | GSAM 2% | PerSAM 17% | 73% |
| retro_chic | r_34 | PerSAM 4% | GSAM 4% | GSAM 16% | GSAM 0% | GSAM 11% | PerSAM 13% | 52% |
| minimal_light | i2d | GSAM 4% | none 0% | GSAM 1% | GSAM 0% | GSAM 1% | none 0% | 94% |
| minimal_light | r_side | GSAM 7% | GSAM 0% | GSAM 1% | GSAM 1% | GSAM 1% | PerSAM 35% | 56% |
| minimal_light | r_34 | GSAM 0% | GSAM 4% | GSAM 1% | GSAM 0% | GSAM 16% | none 0% | 78% |
| sporty_modern | i2d | GSAM 2% | none 0% | GSAM 2% | GSAM 40% | GSAM 2% | PerSAM 0% | 54% |
| sporty_modern | r_side | PerSAM 0% | PerSAM 0% | PerSAM 0% | PerSAM 0% | PerSAM 42% | PerSAM 0% | 58% |
| sporty_modern | r_34 | PerSAM 0% | PerSAM 0% | PerSAM 31% | PerSAM 0% | PerSAM 2% | PerSAM 0% | 68% |

### 7.3 R̃_p 與判定：polygon / point / persam

| 設計 | 影像 | 部件 | polygon R̃ 判定 | point R̃ 判定 | persam R̃ 判定 |
|---|---|---|---|---|---|
| retro_chic | i2d | upper | +5.8 不影響（32%） | +18.1 無法判定（38%） | -0.3 不影響（0%） |
| retro_chic | i2d | vamp | +2.9 不影響（12%） | +3.9 不影響（9%） | +13.2 承載（5%） |
| retro_chic | i2d | toe_box | -1.3 不影響（9%） | -7.8 不影響（11%） | +2.6 不影響（0%） |
| retro_chic | i2d | counter | +14.6 無法判定（14%） | +12.0 不影響（14%） | -0.2 不影響（0%） |
| retro_chic | i2d | eyelet | +2.5 不影響（6%） | +14.3 無法判定（11%） | +1.3 不影響（7%） |
| retro_chic | i2d | sole | +26.8 無法判定（18%） | +23.7 無法判定（15%） | +29.1 承載（15%） |
| retro_chic | r_side | upper | +6.5 不影響（32%） | -0.7 不影響（38%） | -1.0 不影響（2%） |
| retro_chic | r_side | vamp | +12.2 不影響（12%） | +4.4 不影響（9%） | +6.2 不影響（6%） |
| retro_chic | r_side | toe_box | -7.5 不影響（10%） | +3.3 不影響（10%） | -2.1 不影響（0%） |
| retro_chic | r_side | counter | -6.0 不影響（18%） | +1.9 不影響（14%） | -1.6 不影響（0%） |
| retro_chic | r_side | eyelet | +15.1 無法判定（6%） | +17.7 無法判定（11%） | +4.1 不影響（2%） |
| retro_chic | r_side | sole | +27.5 承載（18%） | +20.6 無法判定（15%） | +26.7 承載（17%） |
| retro_chic | r_34 | upper | +5.1 不影響（26%） | +5.2 不影響（33%） | +0.7 不影響（4%） |
| retro_chic | r_34 | vamp | +1.8 不影響（16%） | +3.5 不影響（9%） | +8.8 無法判定（4%） |
| retro_chic | r_34 | toe_box | -0.3 不影響（14%） | +0.4 不影響（14%） | -4.4 不影響（16%） |
| retro_chic | r_34 | counter | +3.6 不影響（10%） | -3.8 不影響（5%） | -1.9 不影響（0%） |
| retro_chic | r_34 | eyelet | +1.7 不影響（7%） | +0.1 不影響（14%） | +7.9 無法判定（11%） |
| retro_chic | r_34 | sole | +27.0 承載（13%） | +24.8 承載（12%） | +28.4 承載（13%） |
| minimal_light | i2d | upper | +1.0 不影響（28%） | -4.6 不影響（26%） | -4.8 不影響（4%） |
| minimal_light | i2d | vamp | +2.7 不影響（3%） | -0.6 不影響（2%） | — 無遮罩（0%） |
| minimal_light | i2d | toe_box | +0.8 不影響（3%） | -3.5 不影響（2%） | -0.9 不影響（1%） |
| minimal_light | i2d | counter | -5.9 不影響（20%） | -3.3 不影響（4%） | -0.7 不影響（0%） |
| minimal_light | i2d | eyelet | -5.6 不影響（9%） | -1.5 不影響（1%） | -0.4 不影響（1%） |
| minimal_light | i2d | sole | +28.4 承載（32%） | +32.4 承載（30%） | — 無遮罩（0%） |
| minimal_light | r_side | upper | -0.8 不影響（30%） | -4.7 不影響（26%） | +2.6 不影響（7%） |
| minimal_light | r_side | vamp | +0.1 不影響（3%） | -1.1 不影響（1%） | +8.9 無法判定（0%） |
| minimal_light | r_side | toe_box | +1.7 不影響（5%） | +3.4 不影響（2%） | -1.9 不影響（1%） |
| minimal_light | r_side | counter | +6.9 不影響（15%） | +9.9 不影響（4%） | +1.6 不影響（1%） |
| minimal_light | r_side | eyelet | +5.8 不影響（7%） | +1.1 不影響（1%） | +2.3 不影響（1%） |
| minimal_light | r_side | sole | +38.8 承載（36%） | +26.5 承載（30%） | +38.9 承載（35%） |
| minimal_light | r_34 | upper | +7.6 不影響（19%） | -8.0 不影響（18%） | -1.4 不影響（0%） |
| minimal_light | r_34 | vamp | -7.1 不影響（5%） | +2.4 不影響（3%） | -2.7 不影響（4%） |
| minimal_light | r_34 | toe_box | +2.6 不影響（13%） | -1.6 不影響（13%） | -5.5 不影響（1%） |
| minimal_light | r_34 | counter | -16.5 無法判定（11%） | -14.7 無法判定（6%） | -4.8 不影響（0%） |
| minimal_light | r_34 | eyelet | +0.5 不影響（5%） | +2.9 不影響（13%） | +12.9 無法判定（16%） |
| minimal_light | r_34 | sole | +11.7 無法判定（26%） | +13.0 無法判定（23%） | — 無遮罩（0%） |
| sporty_modern | i2d | upper | +14.8 無法判定（26%） | +4.5 不影響（3%） | -3.0 不影響（2%） |
| sporty_modern | i2d | vamp | -11.0 不影響（9%） | +6.8 不影響（7%） | — 無遮罩（0%） |
| sporty_modern | i2d | toe_box | -9.7 不影響（4%） | -12.8 無法判定（3%） | +4.1 不影響（2%） |
| sporty_modern | i2d | counter | -7.3 不影響（7%） | -4.3 不影響（3%） | +31.2 承載（40%） |
| sporty_modern | i2d | eyelet | -2.0 不影響（4%） | +12.4 無法判定（20%） | -1.5 不影響（2%） |
| sporty_modern | i2d | sole | +16.3 無法判定（40%） | +25.7 無法判定（41%） | +7.0 不影響（0%） |
| sporty_modern | r_side | upper | +5.4 不影響（25%） | +1.5 不影響（3%） | +0.2 不影響（0%） |
| sporty_modern | r_side | vamp | -25.3 抵消（9%） | -5.9 不影響（7%） | +1.3 不影響（0%） |
| sporty_modern | r_side | toe_box | -19.7 無法判定（4%） | -1.5 不影響（3%） | -1.7 不影響（0%） |
| sporty_modern | r_side | counter | -7.1 不影響（8%） | -3.4 不影響（3%） | +0.5 不影響（0%） |
| sporty_modern | r_side | eyelet | -0.9 不影響（4%） | +7.7 不影響（20%） | +37.8 承載（42%） |
| sporty_modern | r_side | sole | +28.7 無法判定（44%） | +35.5 無法判定（40%） | +1.0 不影響（0%） |
| sporty_modern | r_34 | upper | +2.9 不影響（27%） | -0.4 不影響（3%） | +0.8 不影響（0%） |
| sporty_modern | r_34 | vamp | -10.7 不影響（13%） | -5.8 不影響（9%） | -0.4 不影響（0%） |
| sporty_modern | r_34 | toe_box | -2.5 不影響（5%） | -2.2 不影響（5%） | +21.2 承載（31%） |
| sporty_modern | r_34 | counter | -8.4 不影響（11%） | -2.0 不影響（1%） | -0.3 不影響（0%） |
| sporty_modern | r_34 | eyelet | -5.7 不影響（4%） | +6.6 不影響（20%） | +10.3 無法判定（2%） |
| sporty_modern | r_34 | sole | +26.2 無法判定（32%） | +27.8 無法判定（33%） | +0.0 不影響（0%） |

## 8. Benchmark 2：填補方法

範例（每雙鞋 i2d 去掉 upper）：`bench/fill_examples.png`

| 變體 | 填補 | pooled SD ×10⁻³ | δ ×10⁻³ |
|---|---|---|---|
| polygon | lama | 8.67 | 17.34 |
| mean | mean | 6.16 | 12.32 |
| blur | blur | 6.51 | 13.02 |
| white | white | 8.43 | 16.87 |

| 設計 | 影像 | 部件 | polygon R̃ 判定 | mean R̃ 判定 | blur R̃ 判定 | white R̃ 判定 |
|---|---|---|---|---|---|---|
| retro_chic | i2d | upper | +5.8 不影響 | +19.7 無法判定 | -0.4 不影響 | +5.3 不影響 |
| retro_chic | i2d | vamp | +2.9 不影響 | -2.7 不影響 | -2.7 不影響 | +4.7 不影響 |
| retro_chic | i2d | toe_box | -1.3 不影響 | -4.7 不影響 | -4.7 不影響 | +0.6 不影響 |
| retro_chic | i2d | counter | +14.6 無法判定 | -1.4 不影響 | -7.0 不影響 | +17.4 無法判定 |
| retro_chic | i2d | eyelet | +2.5 不影響 | +2.7 不影響 | +1.2 不影響 | +0.7 不影響 |
| retro_chic | i2d | sole | +26.8 無法判定 | +4.3 不影響 | +19.1 承載 | +13.5 無法判定 |
| retro_chic | r_side | upper | +6.5 不影響 | +14.8 無法判定 | -2.5 不影響 | -2.9 不影響 |
| retro_chic | r_side | vamp | +12.2 不影響 | -2.0 不影響 | -6.3 不影響 | +14.9 無法判定 |
| retro_chic | r_side | toe_box | -7.5 不影響 | -1.8 不影響 | -1.0 不影響 | -10.4 不影響 |
| retro_chic | r_side | counter | -6.0 不影響 | +2.0 不影響 | -4.5 不影響 | +2.2 不影響 |
| retro_chic | r_side | eyelet | +15.1 無法判定 | -1.1 不影響 | +5.5 不影響 | +11.7 不影響 |
| retro_chic | r_side | sole | +27.5 承載 | +16.7 無法判定 | +25.0 承載 | +25.3 承載 |
| retro_chic | r_34 | upper | +5.1 不影響 | +7.7 不影響 | -10.4 無法判定 | +6.1 不影響 |
| retro_chic | r_34 | vamp | +1.8 不影響 | -9.0 無法判定 | -8.1 無法判定 | +4.0 不影響 |
| retro_chic | r_34 | toe_box | -0.3 不影響 | -8.2 無法判定 | +0.2 不影響 | -1.7 不影響 |
| retro_chic | r_34 | counter | +3.6 不影響 | -4.5 不影響 | -5.3 不影響 | +9.5 不影響 |
| retro_chic | r_34 | eyelet | +1.7 不影響 | +0.5 不影響 | -2.0 不影響 | +6.9 不影響 |
| retro_chic | r_34 | sole | +27.0 承載 | +22.3 無法判定 | +11.5 無法判定 | +23.9 承載 |
| minimal_light | i2d | upper | +1.0 不影響 | +13.5 無法判定 | +6.4 無法判定 | +2.0 不影響 |
| minimal_light | i2d | vamp | +2.7 不影響 | -5.3 不影響 | -7.2 不影響 | -0.3 不影響 |
| minimal_light | i2d | toe_box | +0.8 不影響 | +7.3 不影響 | +2.2 不影響 | -1.2 不影響 |
| minimal_light | i2d | counter | -5.9 不影響 | -4.2 不影響 | -5.5 不影響 | +6.0 不影響 |
| minimal_light | i2d | eyelet | -5.6 不影響 | -12.5 無法判定 | -17.5 無法判定 | -11.3 無法判定 |
| minimal_light | i2d | sole | +28.4 承載 | +38.1 承載 | +44.7 承載 | +24.1 無法判定 |
| minimal_light | r_side | upper | -0.8 不影響 | +1.3 不影響 | +7.1 無法判定 | -0.3 不影響 |
| minimal_light | r_side | vamp | +0.1 不影響 | -4.6 不影響 | +1.4 不影響 | +4.4 不影響 |
| minimal_light | r_side | toe_box | +1.7 不影響 | +3.2 不影響 | +1.1 不影響 | +5.8 不影響 |
| minimal_light | r_side | counter | +6.9 不影響 | +7.0 無法判定 | +5.1 不影響 | +13.4 無法判定 |
| minimal_light | r_side | eyelet | +5.8 不影響 | +5.7 不影響 | -0.8 不影響 | -2.9 不影響 |
| minimal_light | r_side | sole | +38.8 承載 | +27.7 承載 | +53.4 承載 | +7.8 不影響 |
| minimal_light | r_34 | upper | +7.6 不影響 | +9.0 無法判定 | +8.6 不影響 | +6.7 不影響 |
| minimal_light | r_34 | vamp | -7.1 不影響 | -4.1 不影響 | +2.4 不影響 | -0.8 不影響 |
| minimal_light | r_34 | toe_box | +2.6 不影響 | +4.4 不影響 | +3.5 不影響 | +6.8 不影響 |
| minimal_light | r_34 | counter | -16.5 無法判定 | -8.0 無法判定 | -12.4 無法判定 | +1.2 不影響 |
| minimal_light | r_34 | eyelet | +0.5 不影響 | -7.0 不影響 | -0.4 不影響 | -4.1 不影響 |
| minimal_light | r_34 | sole | +11.7 無法判定 | +14.3 無法判定 | +16.6 無法判定 | +6.5 不影響 |
| sporty_modern | i2d | upper | +14.8 無法判定 | +6.6 無法判定 | +8.2 無法判定 | -9.2 無法判定 |
| sporty_modern | i2d | vamp | -11.0 不影響 | -6.5 無法判定 | -4.7 無法判定 | -4.0 不影響 |
| sporty_modern | i2d | toe_box | -9.7 不影響 | -0.4 不影響 | +4.8 不影響 | +4.6 不影響 |
| sporty_modern | i2d | counter | -7.3 不影響 | +12.9 無法判定 | +7.0 不影響 | +14.2 無法判定 |
| sporty_modern | i2d | eyelet | -2.0 不影響 | +4.4 不影響 | +5.6 不影響 | -9.5 不影響 |
| sporty_modern | i2d | sole | +16.3 無法判定 | +27.2 承載 | +14.7 無法判定 | +23.4 承載 |
| sporty_modern | r_side | upper | +5.4 不影響 | -8.7 無法判定 | -6.6 無法判定 | -26.2 抵消 |
| sporty_modern | r_side | vamp | -25.3 抵消 | -11.5 無法判定 | -9.0 無法判定 | -21.7 抵消 |
| sporty_modern | r_side | toe_box | -19.7 無法判定 | -13.6 無法判定 | +0.2 不影響 | -3.6 不影響 |
| sporty_modern | r_side | counter | -7.1 不影響 | +0.8 不影響 | -0.6 不影響 | +8.4 不影響 |
| sporty_modern | r_side | eyelet | -0.9 不影響 | +15.2 無法判定 | +3.5 不影響 | -10.0 不影響 |
| sporty_modern | r_side | sole | +28.7 無法判定 | +38.9 承載 | +32.4 承載 | +29.8 承載 |
| sporty_modern | r_34 | upper | +2.9 不影響 | -4.2 不影響 | +6.5 不影響 | -5.3 不影響 |
| sporty_modern | r_34 | vamp | -10.7 不影響 | -6.2 無法判定 | -1.8 不影響 | -5.7 不影響 |
| sporty_modern | r_34 | toe_box | -2.5 不影響 | -6.0 不影響 | +7.7 不影響 | +9.7 不影響 |
| sporty_modern | r_34 | counter | -8.4 不影響 | -4.8 無法判定 | -2.7 不影響 | +11.4 無法判定 |
| sporty_modern | r_34 | eyelet | -5.7 不影響 | +0.4 不影響 | -6.0 不影響 | -13.9 無法判定 |
| sporty_modern | r_34 | sole | +26.2 無法判定 | +39.1 承載 | +29.2 承載 | +31.7 承載 |

## 9. Benchmark 3：渲染引擎（EEVEE vs Workbench）

| 設計 | 視角 | 部件 | a_p | EEVEE R̃ [CI] | EEVEE 判定 | Workbench R̃ [CI] | Workbench 判定 |
|---|---|---|---|---|---|---|---|
| retro_chic | 3D 側視 | upper | 32.0% | +6.5 [-5.9, +15.0] | 不影響 | +19.4 [+10.4, +28.2] | 無法判定 |
| retro_chic | 3D 側視 | vamp | 12.2% | +12.2 [+8.4, +17.1] | 不影響 | +14.5 [+10.3, +18.5] | 無法判定 |
| retro_chic | 3D 側視 | toe_box | 9.7% | -7.5 [-11.3, -3.7] | 不影響 | -8.2 [-12.2, -5.4] | 不影響 |
| retro_chic | 3D 側視 | counter | 17.5% | -6.0 [-10.9, -1.3] | 不影響 | -10.6 [-15.8, -5.4] | 不影響 |
| retro_chic | 3D 側視 | eyelet | 5.5% | +15.1 [+12.4, +18.6] | 無法判定 | +2.0 [-0.4, +4.1] | 不影響 |
| retro_chic | 3D 側視 | sole | 17.7% | +27.5 [+19.6, +34.8] | 承載 | +23.1 [+10.8, +28.9] | 無法判定 |
| retro_chic | 3D 3/4 視 | upper | 25.6% | +5.1 [-7.2, +13.4] | 不影響 | +15.0 [+9.5, +21.6] | 無法判定 |
| retro_chic | 3D 3/4 視 | vamp | 16.1% | +1.8 [-3.4, +6.3] | 不影響 | +8.8 [+5.0, +13.4] | 不影響 |
| retro_chic | 3D 3/4 視 | toe_box | 14.4% | -0.3 [-5.8, +5.1] | 不影響 | -13.5 [-16.7, -10.2] | 無法判定 |
| retro_chic | 3D 3/4 視 | counter | 10.1% | +3.6 [+0.4, +7.0] | 不影響 | +1.3 [-2.0, +5.6] | 不影響 |
| retro_chic | 3D 3/4 視 | eyelet | 7.0% | +1.7 [-0.8, +4.6] | 不影響 | +4.2 [+1.9, +7.3] | 不影響 |
| retro_chic | 3D 3/4 視 | sole | 13.2% | +27.0 [+22.1, +33.5] | 承載 | +20.9 [+13.8, +25.4] | 無法判定 |
| minimal_light | 3D 側視 | upper | 29.9% | -0.8 [-6.0, +5.3] | 不影響 | -1.5 [-7.4, +5.3] | 不影響 |
| minimal_light | 3D 側視 | vamp | 2.8% | +0.1 [-1.4, +1.5] | 不影響 | +1.0 [-1.7, +4.4] | 不影響 |
| minimal_light | 3D 側視 | toe_box | 4.6% | +1.7 [-0.3, +4.3] | 不影響 | +1.1 [-1.6, +3.5] | 不影響 |
| minimal_light | 3D 側視 | counter | 14.9% | +6.9 [+2.9, +13.2] | 不影響 | -10.4 [-17.0, -5.2] | 無法判定 |
| minimal_light | 3D 側視 | eyelet | 7.4% | +5.8 [+1.1, +9.0] | 不影響 | -2.1 [-6.7, +3.2] | 不影響 |
| minimal_light | 3D 側視 | sole | 35.6% | +38.8 [+33.3, +45.5] | 承載 | +26.3 [+19.4, +35.9] | 承載 |
| minimal_light | 3D 3/4 視 | upper | 19.4% | +7.6 [+3.7, +11.5] | 不影響 | +5.4 [+0.9, +10.4] | 不影響 |
| minimal_light | 3D 3/4 視 | vamp | 4.5% | -7.1 [-9.8, -4.1] | 不影響 | -5.6 [-8.2, -2.5] | 不影響 |
| minimal_light | 3D 3/4 視 | toe_box | 13.4% | +2.6 [-1.8, +5.8] | 不影響 | -3.7 [-7.8, +0.8] | 不影響 |
| minimal_light | 3D 3/4 視 | counter | 10.8% | -16.5 [-20.7, -11.2] | 無法判定 | +2.9 [+0.3, +6.9] | 不影響 |
| minimal_light | 3D 3/4 視 | eyelet | 5.3% | +0.5 [-2.9, +3.0] | 不影響 | -1.4 [-5.4, +2.1] | 不影響 |
| minimal_light | 3D 3/4 視 | sole | 25.7% | +11.7 [+3.8, +21.9] | 無法判定 | +8.0 [-1.0, +12.5] | 不影響 |
| sporty_modern | 3D 側視 | upper | 25.1% | +5.4 [-4.8, +12.4] | 不影響 | -9.6 [-16.1, -3.1] | 無法判定 |
| sporty_modern | 3D 側視 | vamp | 9.4% | -25.3 [-30.1, -21.5] | 抵消 | -35.1 [-40.9, -27.7] | 抵消 |
| sporty_modern | 3D 側視 | toe_box | 4.5% | -19.7 [-24.1, -15.2] | 無法判定 | -8.0 [-16.8, -3.7] | 無法判定 |
| sporty_modern | 3D 側視 | counter | 8.4% | -7.1 [-9.4, -4.8] | 不影響 | -10.2 [-13.9, -6.0] | 不影響 |
| sporty_modern | 3D 側視 | eyelet | 4.2% | -0.9 [-2.7, +0.1] | 不影響 | +6.7 [+4.5, +11.3] | 不影響 |
| sporty_modern | 3D 側視 | sole | 43.9% | +28.7 [+9.5, +40.4] | 無法判定 | +24.7 [+2.6, +39.2] | 無法判定 |
| sporty_modern | 3D 3/4 視 | upper | 26.8% | +2.9 [-0.6, +7.8] | 不影響 | +5.1 [+0.2, +12.0] | 不影響 |
| sporty_modern | 3D 3/4 視 | vamp | 12.7% | -10.7 [-17.3, -6.5] | 不影響 | -19.9 [-25.4, -15.2] | 無法判定 |
| sporty_modern | 3D 3/4 視 | toe_box | 4.5% | -2.5 [-5.0, +0.6] | 不影響 | -13.9 [-19.6, -8.7] | 無法判定 |
| sporty_modern | 3D 3/4 視 | counter | 10.8% | -8.4 [-11.2, -5.3] | 不影響 | -9.6 [-15.0, -4.5] | 不影響 |
| sporty_modern | 3D 3/4 視 | eyelet | 4.3% | -5.7 [-7.3, -3.9] | 不影響 | -0.2 [-2.7, +2.5] | 不影響 |
| sporty_modern | 3D 3/4 視 | sole | 32.1% | +26.2 [+10.1, +37.5] | 無法判定 | +42.5 [+21.1, +56.8] | 承載 |

每張圖 6 個部件 R̃ 排序的 Kendall τ（EEVEE vs Workbench；規格 CP4 門檻 0.8）：retro_chic 3D 側視 τ = +0.47；retro_chic 3D 3/4 視 τ = +0.73；minimal_light 3D 側視 τ = +0.07；minimal_light 3D 3/4 視 τ = +0.47；sporty_modern 3D 側視 τ = +0.60；sporty_modern 3D 3/4 視 τ = +0.73

## 10. Benchmark 4：判定門檻 δ 的敏感度（主結果）

| 規則 | 承載 | 抵消 | 不影響 | 無法判定 | 與 2×SD 一致 |
|---|---|---|---|---|---|
| δ = 1×SD | 10 | 3 | 20 | 21 | 50% |
| δ = 2×SD | 4 | 1 | 39 | 10 | 100% |
| δ = 3×SD | 1 | 0 | 46 | 7 | 80% |
| δ = 2×SD（每張圖自己的） | 4 | 1 | 34 | 15 | 87% |

| 設計 | 影像 | 該圖 SD ×10⁻³ | 該圖 δ | 判定與共用 δ 不同的部件 |
|---|---|---|---|---|
| retro_chic | 2D 設計圖（側） | 7.55 | 15.11 |  |
| retro_chic | 3D 側視 | 9.50 | 19.01 | eyelet:不影響 |
| retro_chic | 3D 3/4 視 | 8.84 | 17.67 |  |
| minimal_light | 2D 設計圖（側） | 6.95 | 13.90 | eyelet:無法判定 |
| minimal_light | 3D 側視 | 6.13 | 12.27 | counter:無法判定 |
| minimal_light | 3D 3/4 視 | 6.74 | 13.49 |  |
| sporty_modern | 2D 設計圖（側） | 6.47 | 12.95 | vamp:無法判定、toe_box:無法判定、counter:無法判定 |
| sporty_modern | 3D 側視 | 7.63 | 15.26 |  |
| sporty_modern | 3D 3/4 視 | 6.15 | 12.29 | vamp:無法判定 |

判定會隨 δ 改變的格：

| 設計 | 影像 | 部件 | R̃ [CI] | 1×SD | 2×SD | 3×SD | 每圖 δ |
|---|---|---|---|---|---|---|---|
| retro_chic | i2d | upper | +5.8 [-6.4, +13.3] | 無法判定 | 不影響 | 不影響 | 不影響 |
| retro_chic | i2d | counter | +14.6 [+10.9, +18.6] | 承載 | 無法判定 | 不影響 | 無法判定 |
| retro_chic | i2d | sole | +26.8 [+14.3, +35.7] | 承載 | 無法判定 | 無法判定 | 無法判定 |
| retro_chic | r_side | upper | +6.5 [-5.9, +15.0] | 無法判定 | 不影響 | 不影響 | 不影響 |
| retro_chic | r_side | vamp | +12.2 [+8.4, +17.1] | 無法判定 | 不影響 | 不影響 | 不影響 |
| retro_chic | r_side | toe_box | -7.5 [-11.3, -3.7] | 無法判定 | 不影響 | 不影響 | 不影響 |
| retro_chic | r_side | counter | -6.0 [-10.9, -1.3] | 無法判定 | 不影響 | 不影響 | 不影響 |
| retro_chic | r_side | eyelet | +15.1 [+12.4, +18.6] | 承載 | 無法判定 | 不影響 | 不影響 |
| retro_chic | r_side | sole | +27.5 [+19.6, +34.8] | 承載 | 承載 | 無法判定 | 承載 |
| retro_chic | r_34 | upper | +5.1 [-7.2, +13.4] | 無法判定 | 不影響 | 不影響 | 不影響 |
| retro_chic | r_34 | sole | +27.0 [+22.1, +33.5] | 承載 | 承載 | 無法判定 | 承載 |
| minimal_light | i2d | counter | -5.9 [-9.6, +0.9] | 無法判定 | 不影響 | 不影響 | 不影響 |
| minimal_light | i2d | eyelet | -5.6 [-15.2, +1.8] | 無法判定 | 不影響 | 不影響 | 無法判定 |
| minimal_light | i2d | sole | +28.4 [+20.0, +34.6] | 承載 | 承載 | 無法判定 | 承載 |
| minimal_light | r_side | counter | +6.9 [+2.9, +13.2] | 無法判定 | 不影響 | 不影響 | 無法判定 |
| minimal_light | r_side | eyelet | +5.8 [+1.1, +9.0] | 無法判定 | 不影響 | 不影響 | 不影響 |
| minimal_light | r_34 | upper | +7.6 [+3.7, +11.5] | 無法判定 | 不影響 | 不影響 | 不影響 |
| minimal_light | r_34 | vamp | -7.1 [-9.8, -4.1] | 無法判定 | 不影響 | 不影響 | 不影響 |
| minimal_light | r_34 | counter | -16.5 [-20.7, -11.2] | 抵消 | 無法判定 | 不影響 | 無法判定 |
| minimal_light | r_34 | sole | +11.7 [+3.8, +21.9] | 無法判定 | 無法判定 | 不影響 | 無法判定 |
| sporty_modern | i2d | upper | +14.8 [+10.0, +22.1] | 承載 | 無法判定 | 不影響 | 無法判定 |
| sporty_modern | i2d | vamp | -11.0 [-14.4, -6.9] | 無法判定 | 不影響 | 不影響 | 無法判定 |
| sporty_modern | i2d | toe_box | -9.7 [-17.0, -3.1] | 無法判定 | 不影響 | 不影響 | 無法判定 |
| sporty_modern | i2d | counter | -7.3 [-14.3, -3.3] | 無法判定 | 不影響 | 不影響 | 無法判定 |
| sporty_modern | i2d | sole | +16.3 [+1.0, +25.7] | 無法判定 | 無法判定 | 不影響 | 無法判定 |
| sporty_modern | r_side | upper | +5.4 [-4.8, +12.4] | 無法判定 | 不影響 | 不影響 | 不影響 |
| sporty_modern | r_side | vamp | -25.3 [-30.1, -21.5] | 抵消 | 抵消 | 無法判定 | 抵消 |
| sporty_modern | r_side | toe_box | -19.7 [-24.1, -15.2] | 抵消 | 無法判定 | 不影響 | 無法判定 |
| sporty_modern | r_side | counter | -7.1 [-9.4, -4.8] | 無法判定 | 不影響 | 不影響 | 不影響 |
| sporty_modern | r_side | sole | +28.7 [+9.5, +40.4] | 承載 | 無法判定 | 無法判定 | 無法判定 |
| sporty_modern | r_34 | vamp | -10.7 [-17.3, -6.5] | 無法判定 | 不影響 | 不影響 | 無法判定 |
| sporty_modern | r_34 | counter | -8.4 [-11.2, -5.3] | 無法判定 | 不影響 | 不影響 | 不影響 |
| sporty_modern | r_34 | sole | +26.2 [+10.1, +37.5] | 承載 | 無法判定 | 無法判定 | 無法判定 |

## 11. 附屬：attention head（主結果，不放主表）

| 設計 | 影像 | 部件 | shape L22.H1 | color L22.H11 | texture L23.H12 |
|---|---|---|---|---|---|
| retro_chic | i2d | upper | -0.5 [-1.0, -0.1] | -0.0 [-0.5, +0.5] | +0.8 [+0.5, +1.2] |
| retro_chic | i2d | vamp | +0.2 [-0.0, +0.4] | +0.8 [+0.5, +1.0] | +0.8 [+0.3, +1.1] |
| retro_chic | i2d | toe_box | -0.8 [-1.0, -0.7] | +0.2 [-0.1, +0.6] | +0.6 [+0.4, +0.8] |
| retro_chic | i2d | counter | +0.2 [-0.0, +0.4] | -0.7 [-1.2, -0.3] | -0.3 [-0.5, -0.0] |
| retro_chic | i2d | eyelet | +0.2 [-0.0, +0.4] | -0.0 [-0.3, +0.4] | -0.2 [-0.4, -0.1] |
| retro_chic | i2d | sole | -0.6 [-1.0, -0.3] | +0.1 [-0.3, +0.4] | +0.5 [-0.0, +0.8] |
| retro_chic | r_side | upper | -0.1 [-0.4, +0.1] | -0.9 [-1.3, -0.1] | -0.1 [-0.5, +0.4] |
| retro_chic | r_side | vamp | -0.1 [-0.3, +0.1] | +0.3 [-0.0, +0.7] | +0.7 [+0.2, +1.0] |
| retro_chic | r_side | toe_box | +0.3 [+0.2, +0.5] | -0.3 [-0.4, -0.1] | +0.1 [-0.2, +0.2] |
| retro_chic | r_side | counter | -0.1 [-0.3, +0.1] | -0.1 [-0.5, +0.4] | +0.1 [-0.2, +0.2] |
| retro_chic | r_side | eyelet | +0.2 [+0.1, +0.4] | +0.8 [+0.5, +1.0] | -0.0 [-0.2, +0.1] |
| retro_chic | r_side | sole | -1.1 [-1.5, -0.9] | +0.5 [-0.1, +0.9] | +0.1 [-0.1, +0.3] |
| retro_chic | r_34 | upper | -0.4 [-0.7, -0.1] | -0.6 [-0.9, -0.2] | +0.2 [-0.4, +0.7] |
| retro_chic | r_34 | vamp | +0.6 [+0.4, +0.8] | -0.2 [-0.5, +0.1] | +0.3 [-0.0, +0.5] |
| retro_chic | r_34 | toe_box | -1.7 [-1.9, -1.4] | -0.2 [-0.8, +0.2] | -0.3 [-0.6, -0.1] |
| retro_chic | r_34 | counter | +0.3 [-0.0, +0.9] | -0.3 [-0.5, -0.0] | +0.6 [+0.3, +0.8] |
| retro_chic | r_34 | eyelet | +0.7 [+0.5, +1.0] | -0.1 [-0.2, +0.1] | -0.2 [-0.3, -0.0] |
| retro_chic | r_34 | sole | -0.9 [-1.2, -0.4] | -0.7 [-1.2, -0.4] | -0.1 [-0.5, +0.1] |
| minimal_light | i2d | upper | -0.3 [-0.7, +0.2] | +0.2 [-0.5, +0.8] | -0.8 [-1.4, -0.4] |
| minimal_light | i2d | vamp | +0.3 [+0.1, +0.4] | +0.1 [-0.1, +0.3] | +0.3 [+0.1, +0.6] |
| minimal_light | i2d | toe_box | +0.2 [+0.0, +0.3] | +0.3 [+0.1, +0.5] | -0.1 [-0.2, +0.0] |
| minimal_light | i2d | counter | -0.0 [-0.4, +0.3] | -0.7 [-1.1, -0.4] | -0.9 [-1.6, -0.5] |
| minimal_light | i2d | eyelet | +0.3 [-0.7, +0.7] | +0.7 [+0.5, +0.9] | +2.7 [+2.2, +3.5] |
| minimal_light | i2d | sole | -0.3 [-0.8, +0.2] | -0.9 [-1.2, -0.4] | -0.3 [-0.6, +0.1] |
| minimal_light | r_side | upper | -0.9 [-1.3, -0.6] | -0.2 [-0.9, +0.5] | -0.5 [-1.4, +0.1] |
| minimal_light | r_side | vamp | -0.4 [-0.6, -0.2] | +0.3 [-0.0, +0.5] | +0.1 [-0.1, +0.3] |
| minimal_light | r_side | toe_box | +0.8 [+0.6, +1.0] | +0.3 [+0.1, +0.6] | +0.8 [+0.5, +1.1] |
| minimal_light | r_side | counter | +0.3 [-0.0, +0.7] | -1.2 [-1.6, -0.8] | +0.0 [-0.3, +0.5] |
| minimal_light | r_side | eyelet | -0.6 [-0.9, -0.3] | -0.4 [-0.7, -0.1] | +1.5 [+1.0, +2.0] |
| minimal_light | r_side | sole | -0.1 [-0.5, +0.2] | +0.7 [+0.1, +1.2] | +0.1 [-0.3, +0.5] |
| minimal_light | r_34 | upper | -0.1 [-0.4, +0.1] | +1.5 [+0.6, +2.6] | -0.1 [-0.8, +0.6] |
| minimal_light | r_34 | vamp | +0.2 [+0.0, +0.4] | +0.4 [-0.0, +0.7] | +0.0 [-0.2, +0.3] |
| minimal_light | r_34 | toe_box | +0.1 [-0.2, +0.3] | -0.2 [-0.5, +0.3] | +0.0 [-0.3, +0.4] |
| minimal_light | r_34 | counter | +0.3 [+0.1, +0.6] | -1.0 [-1.3, -0.7] | -0.8 [-1.0, -0.5] |
| minimal_light | r_34 | eyelet | +0.7 [+0.5, +0.8] | -0.3 [-0.5, -0.1] | -0.7 [-0.9, -0.5] |
| minimal_light | r_34 | sole | -2.0 [-3.0, -1.6] | -1.9 [-2.2, -1.5] | -0.1 [-0.6, +0.5] |
| sporty_modern | i2d | upper | +0.1 [-0.2, +0.5] | +0.6 [-0.1, +1.3] | -0.3 [-0.8, +0.2] |
| sporty_modern | i2d | vamp | +0.4 [+0.1, +0.6] | +0.6 [+0.4, +0.8] | +0.1 [-0.1, +0.4] |
| sporty_modern | i2d | toe_box | -0.2 [-0.4, -0.0] | +0.2 [-0.0, +0.4] | -0.4 [-0.7, +0.1] |
| sporty_modern | i2d | counter | -0.3 [-0.6, -0.2] | +0.7 [+0.6, +0.9] | +0.3 [-0.0, +0.7] |
| sporty_modern | i2d | eyelet | +0.1 [-0.1, +0.2] | +0.3 [+0.1, +0.5] | +0.2 [-0.2, +0.5] |
| sporty_modern | i2d | sole | +0.6 [+0.1, +1.0] | -0.1 [-0.4, +0.5] | -1.3 [-1.9, -0.9] |
| sporty_modern | r_side | upper | +0.2 [-0.3, +0.6] | +0.4 [-0.2, +1.1] | +0.7 [+0.4, +1.2] |
| sporty_modern | r_side | vamp | +0.1 [-0.2, +0.3] | +0.2 [-0.0, +0.5] | -0.0 [-0.3, +0.4] |
| sporty_modern | r_side | toe_box | -0.1 [-0.2, +0.1] | -0.0 [-0.3, +0.2] | -0.3 [-0.6, +0.0] |
| sporty_modern | r_side | counter | -0.1 [-0.3, +0.1] | +0.2 [-0.2, +0.5] | -0.9 [-1.2, -0.4] |
| sporty_modern | r_side | eyelet | +0.1 [-0.0, +0.3] | -0.1 [-0.3, +0.1] | +0.4 [+0.3, +0.6] |
| sporty_modern | r_side | sole | +0.4 [+0.1, +0.8] | +1.5 [+0.6, +2.2] | -0.1 [-0.8, +0.5] |
| sporty_modern | r_34 | upper | -0.6 [-1.0, -0.2] | +0.4 [+0.0, +1.0] | +0.1 [-0.3, +0.6] |
| sporty_modern | r_34 | vamp | +0.4 [+0.1, +0.8] | -0.6 [-0.9, -0.4] | -0.7 [-1.1, -0.4] |
| sporty_modern | r_34 | toe_box | -0.6 [-0.8, -0.4] | +0.1 [-0.1, +0.3] | -0.3 [-0.5, +0.0] |
| sporty_modern | r_34 | counter | -0.3 [-0.6, -0.0] | +0.3 [-0.0, +0.7] | +0.8 [+0.4, +1.2] |
| sporty_modern | r_34 | eyelet | -0.0 [-0.2, +0.1] | +0.2 [+0.0, +0.4] | +0.7 [+0.5, +1.0] |
| sporty_modern | r_34 | sole | +2.2 [+1.7, +2.7] | +1.9 [+1.2, +2.5] | +0.1 [-0.5, +0.8] |

## 12. 遮罩面積（polygon）

| 設計 | 影像 | upper | vamp | toe_box | counter | eyelet | sole | laces | 未指派 |
|---|---|---|---|---|---|---|---|---|---|
| retro_chic | i2d | 31.9% | 12.5% | 9.4% | 13.8% | 6.3% | 17.9% | 6.1% | 2.2% |
| retro_chic | r_side | 32.0% | 12.2% | 9.7% | 17.5% | 5.5% | 17.7% | 5.4% | 0.0% |
| retro_chic | r_34 | 25.6% | 16.1% | 14.4% | 10.1% | 7.0% | 13.2% | 13.2% | 0.3% |
| minimal_light | i2d | 27.6% | 3.0% | 3.2% | 19.8% | 9.0% | 32.2% | 2.3% | 2.9% |
| minimal_light | r_side | 29.9% | 2.8% | 4.6% | 14.9% | 7.4% | 35.6% | 4.9% | 0.1% |
| minimal_light | r_34 | 19.4% | 4.5% | 13.4% | 10.8% | 5.3% | 25.7% | 20.8% | 0.1% |
| sporty_modern | i2d | 25.9% | 9.3% | 4.3% | 7.3% | 4.0% | 40.1% | 4.5% | 4.7% |
| sporty_modern | r_side | 25.1% | 9.4% | 4.5% | 8.4% | 4.2% | 43.9% | 4.5% | 0.0% |
| sporty_modern | r_34 | 26.8% | 12.7% | 4.5% | 10.8% | 4.3% | 32.1% | 8.7% | 0.0% |

未指派幾乎全是 2D 設計圖上的地面陰影（渲染圖沒有陰影，未指派 ≈ 0）。

## 13. 檔案

- 每格數值：`bench/cells.csv`（所有變體）、`bench/delta.csv`（Δ_p）、`bench/heads.csv`、`bench/summary.csv`、`bench/delta_sensitivity.csv`、`bench/mask_iou.csv`、`bench/bench.json`
- 遮罩：`<design>/masks_polygon/`（主）、`<design>/masks/`（第一輪點提示）、`<design>/masks_persam/`（規格 PerSAM）；各有 overlay_<image>.png
- 分數與 leave-one-out 圖：`<design>/scores_<variant>/<image>.npz` 與 `<image>/loo_*.png`；主結果的總圖 `<design>/scores_polygon/loo_sheet_<image>.png`
- 程式：`KanseiAgents/agents/eval/part_ablation/`：annotate.py（polygon）、bench.py（benchmark）、bench_report.py（本報告）、bench_all.ps1（一次跑完所有 benchmark 分數）
