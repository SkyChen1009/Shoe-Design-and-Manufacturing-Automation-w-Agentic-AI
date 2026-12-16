# 部件級 Ablation 實驗報告（自動執行，2026-12-08）

規格：`doc/eval/part_ablation_spec.md`；執行紀錄：`results/part_ablation/RUN_LOG.md`（本檔為第一輪報告，已移到 round1_point/；完整報告見上一層 REPORT.md）。
數值單位：R̃_p、Δ_p、φ_p 皆為 CLIP 餘弦相似度差 **×10⁻³**；CI 為 BCa 95%（B = 2000，seed 20261207）。

## 1. 跑了什麼

- 三雙鞋 × {2D 設計圖側視 I_2D、3D 側視 R_side、3D 3/4 視 R_34}，pilot 另加 Workbench 側視（CP4）。
- 每張影像：64 組 Shapley 子集（含 6 個 leave-one-out 與全保留）+ 每部件 K = 20 個同面積隨機連通遮罩，全部以 LaMa（遮罩外擴 15 px）填補，OpenCLIP ViT-L-14（LAION-2B）對 5 個只含 root 字的模板算相似度。
- 附屬：L22.H1（形狀）/ L22.H11（顏色）/ L23.H12（紋理）三個 head 的直接貢獻，見 `heads.csv`。

## 2. Checkpoint 決定（依規格提議值自動決定）

- **CP4 渲染引擎**：pilot 側視 EEVEE vs Workbench 的 R̃_p 排序 Kendall τ = **0.467**（p = 0.272，門檻 0.8）→ EEVEE（τ < 0.8：引擎影響排序，依規格用 EEVEE）。
  - EEVEE R̃_p ×10⁻³：upper -0.7、vamp +4.4、toe_box +3.3、counter +1.9、eyelet +17.7、sole +20.6
  - Workbench R̃_p ×10⁻³：upper +10.7、vamp +8.3、toe_box +1.8、counter -4.7、eyelet +8.8、sole +16.1
- **CP5 δ**：pilot 三張 EEVEE 影像 × 6 部件的同面積隨機遮罩 R（模板平均）之 pooled SD = 8.54×10⁻³ → **δ = 2 × SD = 17.08×10⁻³**，三雙鞋共用。
- 對齊 IoU（CP3，停止門檻 0.85）：retro_chic 0.957、minimal_light 0.950、sporty_modern 0.942（皆 ≥ 0.85，無「對齊不足」）。

## 3. 表 A：側視圖（2D 設計圖 vs 3D 側視渲染）

| 設計 | root | feature | 部件 | a_p 2D / 3D | R̃_p 2D [CI] | R̃_p 3D [CI] | Δ_p [CI] | φ_p 2D | φ_p 3D | 遮罩方法 | 判定 | 標記 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| retro_chic | retro | chic | upper | 38.3% / 38.4% | +18.1 [+9.9, +26.3] | -0.7 [-9.2, +6.6] | +18.8 [+7.7, +30.2] | +35.1 | +20.9 | point → i2d 標籤轉移（對齊） | 2D 無法判定 / 3D 不影響 | 遮罩存疑(d) |
| retro_chic | retro | chic | vamp | 8.6% / 8.6% | +3.9 [+0.6, +6.3] | +4.4 [+1.4, +9.3] | -0.5 [-5.3, +3.4] | +5.1 | +11.3 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | — |
| retro_chic | retro | chic | toe_box | 10.5% / 10.4% | -7.8 [-10.4, -4.3] | +3.3 [-1.1, +7.8] | -11.0 [-16.9, -4.2] | -0.7 | +9.6 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | — |
| retro_chic | retro | chic | counter | 14.0% / 14.0% | +12.0 [+8.7, +15.4] | +1.9 [-3.6, +7.9] | +10.0 [+5.2, +15.3] | +12.8 | +20.1 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | — |
| retro_chic | retro | chic | eyelet | 10.6% / 10.6% | +14.3 [+9.7, +19.2] | +17.7 [+11.9, +25.5] | -3.4 [-10.0, +3.5] | +29.8 | +45.4 | point → i2d 標籤轉移（對齊） | 2D 無法判定 / 3D 無法判定 | — |
| retro_chic | retro | chic | sole | 15.4% / 15.5% | +23.7 [+13.0, +32.9] | +20.6 [+12.1, +27.6] | +3.1 [-5.7, +10.6] | +29.0 | +41.4 | PerSAM → i2d 標籤轉移（對齊） | 2D 無法判定 / 3D 無法判定 | 遮罩存疑(d) |
| minimal_light | minimal | light | upper | 26.3% / 26.4% | -4.6 [-9.8, +1.3] | -4.7 [-9.9, +1.5] | +0.2 [-5.9, +7.2] | -31.7 | -18.5 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | 未指派高(35%) |
| minimal_light | minimal | light | vamp | 1.5% / 1.5% | -0.6 [-4.5, +2.0] | -1.1 [-3.5, +0.5] | +0.5 [-1.9, +2.5] | +0.4 | -2.3 | point (relaxed) → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | 低可見、未指派高(35%)、遮罩存疑(a)、遮罩存疑(b IoU 0.00)、遮罩存疑(d) |
| minimal_light | minimal | light | toe_box | 2.2% / 2.2% | -3.5 [-4.8, -2.2] | +3.4 [+2.1, +5.4] | -6.9 [-8.4, -5.1] | -7.4 | +7.1 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | 未指派高(35%) |
| minimal_light | minimal | light | counter | 4.0% / 3.8% | -3.3 [-5.6, +0.2] | +9.9 [+7.0, +13.7] | -13.2 [-16.5, -10.0] | -1.9 | +2.4 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | 未指派高(35%) |
| minimal_light | minimal | light | eyelet | 1.0% / 1.0% | -1.5 [-3.4, -0.1] | +1.1 [-0.1, +2.3] | -2.6 [-3.7, -1.6] | +1.9 | -0.0 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | 低可見、未指派高(35%)、遮罩存疑(b IoU 0.16)、遮罩存疑(d) |
| minimal_light | minimal | light | sole | 30.0% / 30.0% | +32.4 [+21.9, +41.9] | +26.5 [+21.8, +31.7] | +5.8 [-4.5, +13.1] | +0.5 | -4.5 | bottom-band points (PerSAM rejected) → i2d 標籤轉移（對齊） | 2D 承載 / 3D 承載 | 未指派高(35%) |
| sporty_modern | sporty | modern | upper | 3.4% / 3.4% | +4.5 [+2.4, +6.9] | +1.5 [-0.5, +4.3] | +3.0 [-0.2, +6.5] | +2.0 | -1.6 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | 未指派高(22%)、遮罩存疑(b IoU 0.28)、遮罩存疑(d) |
| sporty_modern | sporty | modern | vamp | 7.5% / 7.4% | +6.8 [+3.7, +10.7] | -5.9 [-10.2, -2.3] | +12.7 [+7.9, +18.5] | -4.6 | -13.6 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | 未指派高(22%) |
| sporty_modern | sporty | modern | toe_box | 3.4% / 3.3% | -12.8 [-21.9, -8.5] | -1.5 [-3.0, +0.4] | -11.4 [-21.1, -6.9] | -13.7 | -10.3 | point → i2d 標籤轉移（對齊） | 2D 無法判定 / 3D 不影響 | 未指派高(22%) |
| sporty_modern | sporty | modern | counter | 2.8% / 2.8% | -4.3 [-6.2, -2.6] | -3.4 [-4.9, -2.2] | -0.9 [-3.6, +1.3] | -1.7 | +0.6 | point → i2d 標籤轉移（對齊） | 2D 不影響 / 3D 不影響 | 未指派高(22%) |
| sporty_modern | sporty | modern | eyelet | 20.0% / 19.9% | +12.4 [+2.8, +20.0] | +7.7 [+2.9, +13.8] | +4.7 [-4.3, +13.4] | +0.3 | -15.4 | point (relaxed) → i2d 標籤轉移（對齊） | 2D 無法判定 / 3D 不影響 | 未指派高(22%)、遮罩存疑(a)、遮罩存疑(b IoU 0.06)、遮罩存疑(d) |
| sporty_modern | sporty | modern | sole | 40.5% / 40.5% | +25.7 [+10.3, +33.4] | +35.5 [+15.1, +44.7] | -9.7 [-17.5, -2.6] | -5.4 | -7.1 | PerSAM → i2d 標籤轉移（對齊） | 2D 無法判定 / 3D 無法判定 | 未指派高(22%) |

判定規則（§5，實驗前固定）：CI 完全 > +δ 承載；完全 < −δ 抵消；完全落在 [−δ, +δ] 不影響（該視角下）；其餘無法判定。「轉 3D 後 root 感消失」= 2D 承載且 Δ_p 的 CI 完全 > 0。

## 4. 表 B：3/4 視圖（只有 3D）

| 設計 | root | feature | 部件 | a_p | R̃_p 3D [CI] | φ_p 3D | 遮罩方法 | 判定 | 標記 |
|---|---|---|---|---|---|---|---|---|---|
| retro_chic | retro | chic | upper | 33.2% | +5.2 [-4.1, +12.8] | +4.3 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 遮罩存疑(d) |
| retro_chic | retro | chic | vamp | 9.2% | +3.5 [-1.1, +10.9] | +4.2 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | — |
| retro_chic | retro | chic | toe_box | 14.1% | +0.4 [-4.0, +6.8] | -6.7 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | — |
| retro_chic | retro | chic | counter | 5.2% | -3.8 [-5.4, -1.7] | +1.3 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | — |
| retro_chic | retro | chic | eyelet | 14.2% | +0.1 [-4.1, +5.5] | +16.0 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | — |
| retro_chic | retro | chic | sole | 12.4% | +24.8 [+19.5, +30.3] | +23.2 | r_side 標籤經 mesh 轉移，其餘 SAM | 承載 | 遮罩存疑(d) |
| minimal_light | minimal | light | upper | 18.3% | -8.0 [-10.9, -4.2] | -4.6 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 遮罩存疑(c 覆蓋 47%)、未指派高(22%) |
| minimal_light | minimal | light | vamp | 3.5% | +2.4 [+0.0, +4.9] | +0.6 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 遮罩存疑(a)、遮罩存疑(b IoU 0.08)、遮罩存疑(c 覆蓋 47%)、遮罩存疑(d)、未指派高(22%) |
| minimal_light | minimal | light | toe_box | 12.7% | -1.6 [-6.1, +2.5] | -12.5 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 遮罩存疑(c 覆蓋 47%)、未指派高(22%) |
| minimal_light | minimal | light | counter | 5.8% | -14.7 [-17.2, -10.4] | -2.2 | r_side 標籤經 mesh 轉移，其餘 SAM | 無法判定 | 遮罩存疑(c 覆蓋 47%)、未指派高(22%) |
| minimal_light | minimal | light | eyelet | 12.6% | +2.9 [-3.2, +8.6] | +15.2 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 遮罩存疑(c 覆蓋 47%)、遮罩存疑(d)、未指派高(22%) |
| minimal_light | minimal | light | sole | 23.1% | +13.0 [+7.6, +20.2] | +3.5 | r_side 標籤經 mesh 轉移，其餘 SAM | 無法判定 | 遮罩存疑(c 覆蓋 47%)、未指派高(22%) |
| sporty_modern | sporty | modern | upper | 2.5% | -0.4 [-1.5, +1.3] | -2.2 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 遮罩存疑(b IoU 0.22)、遮罩存疑(d)、未指派高(28%) |
| sporty_modern | sporty | modern | vamp | 9.0% | -5.8 [-9.2, -1.8] | -13.9 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 未指派高(28%) |
| sporty_modern | sporty | modern | toe_box | 5.0% | -2.2 [-3.5, -0.3] | -7.6 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 未指派高(28%) |
| sporty_modern | sporty | modern | counter | 0.6% | -2.0 [-3.0, -1.3] | -3.7 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 低可見、未指派高(28%) |
| sporty_modern | sporty | modern | eyelet | 19.8% | +6.6 [+1.1, +10.9] | -4.8 | r_side 標籤經 mesh 轉移，其餘 SAM | 不影響 | 遮罩存疑(a)、遮罩存疑(b IoU 0.03)、遮罩存疑(d)、未指派高(28%) |
| sporty_modern | sporty | modern | sole | 32.7% | +27.8 [+14.0, +39.3] | -3.3 | r_side 標籤經 mesh 轉移，其餘 SAM | 無法判定 | 未指派高(28%) |

## 5. 主要發現（規則自動摘出）

**retro_chic**（root = retro）
- 側視 2D 承載：無；側視 3D 承載：無
- 轉 3D 後 root 感消失（Δ_p CI > 0 且 2D 承載）：無
- 3/4 視 3D 承載：sole
- 抵消：無；側視下不影響：2D vamp、toe_box、counter / 3D upper、vamp、toe_box、counter

**minimal_light**（root = minimal）
- 側視 2D 承載：sole；側視 3D 承載：sole
- 轉 3D 後 root 感消失（Δ_p CI > 0 且 2D 承載）：無
- 3/4 視 3D 承載：無
- 抵消：無；側視下不影響：2D upper、vamp、toe_box、counter、eyelet / 3D upper、vamp、toe_box、counter、eyelet

**sporty_modern**（root = sporty）
- 側視 2D 承載：無；側視 3D 承載：無
- 轉 3D 後 root 感消失（Δ_p CI > 0 且 2D 承載）：無
- 3/4 視 3D 承載：無
- 抵消：無；側視下不影響：2D upper、vamp、counter / 3D upper、vamp、toe_box、counter、eyelet

## 6. 解讀（人工）

以下為讀完結果後的人工解讀；§5 判定規則本身沒有因結果而更動。

1. **依固定規則，只有鞋底（sole）被判為「承載 root 感」**：minimal 的 2D 與 3D 側視（+32.4 / +26.5），以及 retro 的 3/4 視（+24.8）。三雙鞋都**沒有**部件符合「轉 3D 後 root 感消失」（需要 2D 先判為承載）。
2. **δ = 17.1×10⁻³ 偏大**：同面積隨機遮罩放在鞋的不同位置，CLIP 分數本身就差很多，所以大量 10–25×10⁻³ 的效果落在「無法判定」。例如 retro 2D 的 upper（+18.1 [+9.9, +26.3]）、eyelet（+14.3）、sole（+23.7）的 CI 都完全 > 0，但下界沒超過 δ。
3. **Δ_p 的描述性型態**（CI 不跨 0，但因 2D 未達「承載」，不構成規則上的「消失」）：
   - retro 的 **upper**（quarter + 飾條 + collar）Δ = +18.8 [+7.7, +30.2]：2D 移除後 retro 分數明顯下降，3D 側視幾乎不變 → 3D 的 upper 可能沒有保留 2D 上的 retro 訊號。但 CP4 顯示 upper 在 Workbench 渲染下 R̃ = +10.7（EEVEE −0.7），這個結論**受渲染設定影響**，要保守看。
   - retro 的 **counter** Δ = +10.0 [+5.2, +15.3]；sporty 的 **vamp** Δ = +12.7 [+7.9, +18.5]：方向相同（3D 少了 root 貢獻）。
   - **toe_box 三雙都 Δ < 0**（−11.0、−6.9、−11.4）：2D 上移除鞋頭反而讓 root 分數上升（R̃ < 0），3D 上接近 0。三雙一致，但鞋頭在圖的邊緣，LaMa 填補會縮短鞋的輪廓，可能是填補造成的形狀改變而非鞋頭設計本身，需看 leave-one-out 圖判斷。
   - minimal 的 **counter** Δ = −13.2：3D 的後跟片比 2D 更帶 minimal 感。
4. **Shapley φ 與 leave-one-out 一致指向 eyelet 區與鞋底**：retro 側視 3D 的 φ 以 eyelet（+45.4，含鞋帶周圍）與 sole（+41.4）最高。
5. **3/4 視圖**：側視被遮住的部分（舌片、鞋頭頂面、eyelet 列）在 3/4 視沒有任何部件被判為承載；retro 的 eyelet 在 3/4 視 R̃ ≈ 0（側視 +17.7），表示它在側視的貢獻可能來自側面輪廓而非鞋眼本身。
6. **遮罩可信度**：retro 遮罩品質最好（未指派 ≤ 6%）；minimal 與 sporty 是單色鞋，部件只靠縫線分，未指派 22–35%，多個部件標「遮罩存疑」，這兩雙的部件級結論只能當參考。鞋底遮罩最可靠（各視角自己的 SAM 與轉移結果 IoU 0.82–0.98）。
7. **head 分析**：三個 head 的直接貢獻只佔 s 的一小部分，沒有任何 head 的 R̃_p 超過 δ；`heads.csv` 只作描述，不做判定。

## 7. 標記說明

- **遮罩存疑(a)**：i2d 上 SAM 只能選到同時含其他部件定位點的候選（relaxed），r_side / r_34 沿用 i2d 標籤，所以一併標記。
- **遮罩存疑(b IoU x)**：該視角自己用 SAM 切的遮罩與轉移來的遮罩 IoU < 0.3。
- **遮罩存疑(c 覆蓋 x)**：R_34 只有 x 的鞋面能經 mesh 對應回 R_side（< 60%），其餘用 R_34 自己的 SAM 結果。
- **遮罩存疑(d)**：目視疊圖時發現的問題（評分前記錄）：
  - sporty_modern / eyelet：目視：eyelet 遮罩是中段鞋面網布的一大塊，不是鞋眼片
  - sporty_modern / upper：目視：upper 只切到後段一條裝飾條，不是整片 quarter
  - minimal_light / vamp：目視：vamp 只切到鞋帶旁的碎片，前段鞋面大多未指派
  - minimal_light / eyelet：目視：eyelet 只切到鞋眼列上的小片
  - retro_chic / upper：目視：upper 含 collar 與兩條飾條（規格的 collar 屬 counter）
  - retro_chic / sole：目視：i2d 的 sole 含少量地面陰影
- **低可見**：a_p < 2%，照算；只有 CI 完全落在 ±δ 內才算「該視角下不影響」的證據。
- **未指派高(x)**：該影像有 x 的鞋面不屬於任何部件（> 20%）。未指派區與鞋帶在所有 v(S) 與隨機對照中都保持原樣。

## 8. 每張影像的遮罩方法、未指派面積

| 設計 | 影像 | 未指派 | 鞋帶（該視角 SAM 偵測） | 方法 |
|---|---|---|---|---|
| retro_chic | i2d | 2.5% | 0.0216 | PerSAM; point |
| retro_chic | r_side | 0.4% | 0.0031 | i2d labels transferred (aligned views) |
| retro_chic | r_34 | 6.0% | 0.0436 | r_side labels through the mesh (87% of fg), SAM elsewhere |
| retro_chic | r_side_wb | 同 r_side | | 與 r_side 同相機同輪廓，遮罩直接沿用 |
| minimal_light | i2d | 34.9% | 0.0065 | bottom-band points (PerSAM rejected); point; point (relaxed) |
| minimal_light | r_side | 34.5% | 0.0039 | i2d labels transferred (aligned views) |
| minimal_light | r_34 | 22.5% | 0.0059 | r_side labels through the mesh (47% of fg), SAM elsewhere |
| sporty_modern | i2d | 22.5% | 0.0044 | PerSAM; point; point (relaxed) |
| sporty_modern | r_side | 22.5% | 0.0044 | i2d labels transferred (aligned views) |
| sporty_modern | r_34 | 28.2% | 0.0272 | r_side labels through the mesh (67% of fg), SAM elsewhere |

## 9. 附圖

**retro_chic**：對齊疊圖 `../design_retro_chic_20261117-183857/side/align_overlay.png`；
- 2D 設計圖（側）：遮罩疊圖 `../design_retro_chic_20261117-183857/masks/overlay_i2d.png`；leave-one-out `../design_retro_chic_20261117-183857/scores/loo_sheet_i2d.png`
- 3D 側視（EEVEE）：遮罩疊圖 `../design_retro_chic_20261117-183857/masks/overlay_r_side.png`；leave-one-out `../design_retro_chic_20261117-183857/scores/loo_sheet_r_side.png`
- 3D 3/4 視（EEVEE）：遮罩疊圖 `../design_retro_chic_20261117-183857/masks/overlay_r_34.png`；leave-one-out `../design_retro_chic_20261117-183857/scores/loo_sheet_r_34.png`
- 3D 側視（Workbench，CP4 用）：leave-one-out `../design_retro_chic_20261117-183857/scores/loo_sheet_r_side_wb.png`

**minimal_light**：對齊疊圖 `../design_minimal_light_20261106-120358/side/align_overlay.png`；
- 2D 設計圖（側）：遮罩疊圖 `../design_minimal_light_20261106-120358/masks/overlay_i2d.png`；leave-one-out `../design_minimal_light_20261106-120358/scores/loo_sheet_i2d.png`
- 3D 側視（EEVEE）：遮罩疊圖 `../design_minimal_light_20261106-120358/masks/overlay_r_side.png`；leave-one-out `../design_minimal_light_20261106-120358/scores/loo_sheet_r_side.png`
- 3D 3/4 視（EEVEE）：遮罩疊圖 `../design_minimal_light_20261106-120358/masks/overlay_r_34.png`；leave-one-out `../design_minimal_light_20261106-120358/scores/loo_sheet_r_34.png`

**sporty_modern**：對齊疊圖 `../design_sporty_modern_20261106-145218/side/align_overlay.png`；
- 2D 設計圖（側）：遮罩疊圖 `../design_sporty_modern_20261106-145218/masks/overlay_i2d.png`；leave-one-out `../design_sporty_modern_20261106-145218/scores/loo_sheet_i2d.png`
- 3D 側視（EEVEE）：遮罩疊圖 `../design_sporty_modern_20261106-145218/masks/overlay_r_side.png`；leave-one-out `../design_sporty_modern_20261106-145218/scores/loo_sheet_r_side.png`
- 3D 3/4 視（EEVEE）：遮罩疊圖 `../design_sporty_modern_20261106-145218/masks/overlay_r_34.png`；leave-one-out `../design_sporty_modern_20261106-145218/scores/loo_sheet_r_34.png`

## 10. 附屬：attention head（不放主表）

| 設計 | 影像 | 部件 | shape L22.H1 | color L22.H11 | texture L23.H12 |
|---|---|---|---|---|---|
| retro_chic | i2d | upper | -1.9 [-2.3, -1.5] | +0.8 [-0.1, +1.5] | +0.3 [-0.1, +0.7] |
| retro_chic | i2d | vamp | -0.0 [-0.2, +0.2] | +0.7 [+0.5, +1.0] | +1.5 [+1.0, +1.9] |
| retro_chic | i2d | toe_box | -0.2 [-0.4, +0.1] | -0.2 [-0.6, +0.2] | +0.3 [+0.1, +0.5] |
| retro_chic | i2d | counter | +0.3 [+0.1, +0.5] | -0.6 [-0.8, -0.4] | +1.0 [+0.5, +1.4] |
| retro_chic | i2d | eyelet | +0.7 [+0.4, +1.0] | +0.3 [+0.1, +0.7] | -0.3 [-0.5, -0.1] |
| retro_chic | i2d | sole | -1.1 [-1.5, -0.7] | -0.4 [-0.5, -0.2] | +0.5 [-0.1, +0.9] |
| retro_chic | r_side | upper | -1.8 [-2.2, -1.4] | -0.2 [-0.8, +0.5] | -0.1 [-0.5, +0.6] |
| retro_chic | r_side | vamp | -0.0 [-0.2, +0.1] | +0.1 [-0.1, +0.4] | +0.6 [+0.2, +0.8] |
| retro_chic | r_side | toe_box | +0.2 [-0.0, +0.3] | +0.0 [-0.3, +0.4] | -0.1 [-0.4, +0.1] |
| retro_chic | r_side | counter | -0.5 [-0.7, -0.2] | -0.2 [-0.7, +0.3] | +0.3 [-0.0, +0.5] |
| retro_chic | r_side | eyelet | +0.6 [+0.2, +0.9] | +0.8 [+0.5, +1.2] | -0.4 [-0.6, -0.1] |
| retro_chic | r_side | sole | -1.7 [-2.0, -1.4] | +0.3 [-0.2, +0.7] | -0.0 [-0.2, +0.1] |
| retro_chic | r_34 | upper | -0.7 [-1.0, -0.4] | +0.5 [-0.4, +1.0] | -0.5 [-1.0, +0.3] |
| retro_chic | r_34 | vamp | +0.6 [+0.4, +0.9] | +0.4 [+0.1, +0.9] | +0.6 [+0.3, +1.0] |
| retro_chic | r_34 | toe_box | -1.2 [-1.7, -0.9] | +0.6 [+0.3, +1.0] | -0.3 [-0.5, -0.1] |
| retro_chic | r_34 | counter | -0.0 [-0.2, +0.3] | -0.6 [-0.7, -0.4] | +0.9 [+0.7, +1.1] |
| retro_chic | r_34 | eyelet | +1.1 [+0.9, +1.4] | +0.3 [-0.0, +0.5] | -0.3 [-0.5, -0.1] |
| retro_chic | r_34 | sole | -1.4 [-1.8, -1.1] | -0.5 [-1.0, -0.1] | -0.2 [-0.6, -0.0] |
| minimal_light | i2d | upper | -0.1 [-0.6, +0.3] | -0.3 [-0.8, +0.1] | -1.3 [-1.8, -1.0] |
| minimal_light | i2d | vamp | +0.7 [+0.0, +0.9] | +0.2 [+0.1, +0.3] | +0.8 [+0.6, +1.0] |
| minimal_light | i2d | toe_box | -0.2 [-0.3, -0.1] | +0.6 [+0.4, +1.0] | -0.0 [-0.1, +0.1] |
| minimal_light | i2d | counter | +0.3 [+0.2, +0.4] | -0.4 [-0.6, -0.3] | -0.5 [-0.7, -0.2] |
| minimal_light | i2d | eyelet | +0.3 [+0.1, +0.4] | +0.2 [+0.1, +0.4] | +0.1 [+0.0, +0.2] |
| minimal_light | i2d | sole | -0.4 [-0.9, +0.0] | -0.1 [-0.7, +0.4] | +0.3 [-0.0, +0.8] |
| minimal_light | r_side | upper | -0.1 [-0.4, +0.2] | -1.7 [-2.2, -1.2] | -0.4 [-0.9, +0.0] |
| minimal_light | r_side | vamp | -0.5 [-0.6, -0.4] | +0.7 [+0.5, +0.9] | +0.6 [+0.4, +0.7] |
| minimal_light | r_side | toe_box | -0.2 [-0.3, -0.1] | +0.3 [+0.2, +0.5] | +0.5 [+0.3, +0.6] |
| minimal_light | r_side | counter | +0.3 [+0.1, +0.6] | -0.7 [-1.0, -0.5] | -0.0 [-0.2, +0.1] |
| minimal_light | r_side | eyelet | +0.0 [+0.0, +0.1] | +0.3 [+0.2, +0.3] | +0.1 [-0.0, +0.2] |
| minimal_light | r_side | sole | +0.8 [+0.4, +1.1] | +1.5 [+0.9, +2.0] | +0.8 [+0.4, +1.3] |
| minimal_light | r_34 | upper | -0.3 [-0.6, +0.1] | +0.0 [-0.3, +0.5] | -1.2 [-1.7, -0.7] |
| minimal_light | r_34 | vamp | +0.1 [+0.0, +0.3] | +0.1 [-0.1, +0.2] | +0.6 [+0.4, +0.7] |
| minimal_light | r_34 | toe_box | +0.2 [-0.0, +0.5] | +0.7 [+0.3, +1.2] | -0.2 [-0.6, +0.1] |
| minimal_light | r_34 | counter | +0.3 [+0.2, +0.5] | -0.5 [-0.7, -0.2] | -0.2 [-0.5, -0.1] |
| minimal_light | r_34 | eyelet | +0.2 [-0.3, +0.5] | +0.1 [-0.2, +0.4] | +1.5 [+0.8, +1.9] |
| minimal_light | r_34 | sole | -2.0 [-2.6, -1.6] | -1.4 [-1.8, -0.8] | +0.0 [-0.6, +0.5] |
| sporty_modern | i2d | upper | -0.1 [-0.3, -0.0] | +0.1 [+0.0, +0.3] | +0.2 [+0.1, +0.4] |
| sporty_modern | i2d | vamp | +1.5 [+1.2, +1.8] | -0.2 [-0.4, -0.0] | -1.0 [-1.3, -0.7] |
| sporty_modern | i2d | toe_box | +0.4 [+0.1, +0.5] | +0.6 [+0.4, +0.8] | -0.1 [-0.3, +0.3] |
| sporty_modern | i2d | counter | -0.2 [-0.3, -0.0] | +0.1 [+0.0, +0.2] | -0.7 [-0.9, -0.5] |
| sporty_modern | i2d | eyelet | -0.2 [-0.5, +0.2] | -0.1 [-0.5, +0.2] | +0.9 [+0.6, +1.1] |
| sporty_modern | i2d | sole | +2.3 [+2.0, +2.7] | -0.2 [-0.5, +0.1] | -0.5 [-0.9, -0.0] |
| sporty_modern | r_side | upper | -0.1 [-0.3, -0.0] | +0.1 [-0.0, +0.3] | +0.1 [-0.1, +0.3] |
| sporty_modern | r_side | vamp | +0.0 [-0.2, +0.2] | -0.7 [-0.9, -0.3] | -0.2 [-0.4, +0.2] |
| sporty_modern | r_side | toe_box | -0.6 [-0.8, -0.4] | +0.1 [-0.0, +0.3] | -0.3 [-0.4, -0.1] |
| sporty_modern | r_side | counter | -0.5 [-0.7, -0.4] | +0.1 [-0.1, +0.2] | -0.0 [-0.2, +0.2] |
| sporty_modern | r_side | eyelet | +0.4 [-0.0, +0.8] | -0.1 [-0.7, +0.6] | +1.7 [+1.1, +2.3] |
| sporty_modern | r_side | sole | +1.0 [+0.6, +1.5] | +1.3 [+0.3, +1.7] | -0.7 [-1.5, +0.0] |
| sporty_modern | r_34 | upper | -0.0 [-0.1, +0.1] | -0.1 [-0.2, +0.0] | +0.4 [+0.3, +0.6] |
| sporty_modern | r_34 | vamp | -0.1 [-0.3, +0.1] | +0.0 [-0.2, +0.5] | -0.8 [-1.1, -0.1] |
| sporty_modern | r_34 | toe_box | -0.2 [-0.4, -0.0] | +0.3 [+0.2, +0.5] | -0.2 [-0.3, -0.1] |
| sporty_modern | r_34 | counter | -0.3 [-0.4, -0.2] | +0.1 [-0.1, +0.3] | +0.0 [-0.0, +0.1] |
| sporty_modern | r_34 | eyelet | -0.7 [-1.0, -0.3] | +1.3 [+0.8, +2.0] | +1.8 [+1.3, +2.4] |
| sporty_modern | r_34 | sole | +1.5 [+1.0, +2.1] | +1.5 [+1.1, +2.0] | -0.4 [-1.2, +0.2] |

## 11. 已知限制

1. 這是對評估器（CLIP）輸入的 ablation，不是對 2D→3D 生成器的 ablation；「轉換讓部件 root 感消失」需另以人工 ablation 驗證 CLIP 與人的感知一致。
2. inpaint 把部件換成「中性版本」，結果依賴 LaMa 填出的內容；leave-one-out 圖已保留供檢查。
3. 部件遮罩錯誤會直接傳到所有分數；鞋類部件無公開標註資料。單色鞋（minimal、sporty）的部件只靠縫線區分，遮罩品質明顯較差（見標記）。
4. 只有 3 雙鞋，CI 是單雙鞋內評估器的測量不確定性，不能推論到所有鞋。
5. 本輪未經 Sky 逐一確認 CP2–CP5：依指示以規格提議值自動決定，並在本報告與 RUN_LOG.md 記錄數值。
6. R_side 的遮罩取自 I_2D（兩者對齊、IoU ≥ 0.94），R_34 的遮罩經 mesh 從 R_side 轉來；同一部件在三張影像定義一致，但輪廓差異處（對齊誤差帶）的歸屬取最近的 I_2D 像素。
7. 頭部（head）分數是該 head 對最終嵌入的直接貢獻（ln_post 線性化），不含經後續層的間接效應。
