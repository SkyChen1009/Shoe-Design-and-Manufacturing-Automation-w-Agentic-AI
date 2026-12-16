# 部件級 Ablation 報告（第三輪：風格分數、不設門檻，2026-12-08）

規格：`doc/eval/part_ablation_spec.md`；執行紀錄：`results/part_ablation/RUN_LOG.md`。前兩輪保留在 `round1_point/`（點提示遮罩）與 `round2_rtilde/`（polygon 遮罩 + 四組 benchmark，分數有誤，見 §1）。

數值單位：R_p、Δ_p、φ_p 都是風格分數的差 **×10⁻³**。R_p > 0 = 拿掉這個部件後 root 風格下降（這個部件帶 root 感）。區間是 5 個模板的 BCa 95% bootstrap（B = 2000，seed 20261207），只描述模板間的差異。**本輪不設任何門檻、不貼判定標籤**，每張圖內另列部件排名（#1 = 拿掉後風格降最多）。

## 0. 解讀

以下是看完結果後的解讀。分數的定義、填補方法、比較方式都是在重跑前就決定的（見 §1），沒有因結果更動。本輪不設門檻，所以下面只描述大小、方向與排名；哪個效果「算大」，由讀者判斷。

### 0.1 分數本身先過了檢查

- **retro 與 sporty**：七個變體中，六個部件全拿掉後風格分數都下降（retro +26 到 +76、sporty +9 到 +54，×10⁻³）。第二輪的錯誤（拿掉整雙鞋分數反而上升）已經消失。
- **minimal**：polygon 主結果下，全拿掉也會下降（+19 到 +28）。但換成平均色、模糊或白色填補時，2D 圖全拿掉後反而**更** minimal（−2 到 −8），因為「拿掉」本身就是簡化。再加上 CLIP 把三張 minimal 原圖都判成 sporty（自己 root 的機率 0.14–0.28，亂猜是 0.20），**minimal 的部件結果只能當參考**。
- **retro 3/4 視**也被判成 sporty（0.19），解讀時要保守。sporty 三張都認得出（0.67–0.78）。

### 0.2 每雙鞋哪些部件帶 root 感（主結果）

數值是拿掉後的下降 R_p；括號是 Shapley φ_p，也就是把「整雙鞋拿掉的下降」公平分給六個部件的值。兩者都依 2D / 3D 側視 / 3D 3/4 視的順序。

- **retro**：最穩定、最容易解讀。
  - upper（有紅藍飾條的鞋身）：R +25.6 / +21.0 / +15.4（φ 31.7 / 21.1 / 19.9）。
  - sole（膠底）：R +13.5 / +21.4 / +16.2（φ 16.1 / 18.0 / 12.4）。
  - upper 和 sole 是前兩名。vamp、counter、eyelet 也都帶 retro 感，3D 上各約 +7 到 +17。
  - toe_box（麂皮鞋頭）幾乎是 0。
  - 除了 toe_box，每個部件在 3D 側視都是正值。
- **sporty**：鞋底（厚發泡中底）是主要來源。
  - sole 的 φ 在三張圖都是第一（22.8 / 16.7 / 21.2）。
  - 3D 側視只拿掉 sole 時下降很小（+3.6，區間跨 0），但 φ 很大。這表示其他部件也撐著 sporty 感，單獨拿掉鞋底會被其他部件補上；看 φ 比看單獨拿掉更準。
  - 其次是 vamp（前幫網布）：3D +10.1 / +5.8。
  - upper、toe_box 的 R 稍負或接近 0。
- **minimal**：只有鞋底一致為正：sole +18.7 / +10.6 / −6.3（φ 22.4 / 16.7 / 6.4）。
  - 拿掉 upper（有三條車線的鞋身）或 eyelet 會讓鞋更 minimal（2D 各 −10.8）。這和直覺一致：那些車線和鞋眼是細節，拿掉更簡潔。
  - 但它也是「拿掉 = 簡化」的偏差，無法和部件本身的風格分開。

### 0.3 2D → 3D（Δ = 2D − 3D 側視）

- 沒有任何部件「轉 3D 後 root 感一致減弱」：沒有一個部件的 Δ 在多數變體都 > 0。
- retro 的 vamp、counter、eyelet 的 Δ 在多數變體都是負的（3D 更帶 retro 感）。retro 整雙鞋拿掉的下降則是 2D 69.9 對 3D 56.7，3D 略弱。
- minimal 的 counter（−4 到 −11）、eyelet（−6 到 −11，point / persam 例外）Δ 多為負：3D 上這兩個部件比較不像「多餘細節」。
- sporty 的 sole Δ 方向在各變體不一致。

### 0.4 各組 benchmark 結果有多穩

| 變體 | 與主結果的 ρ | 每張圖第一名相同 | 解讀 |
|---|---|---|---|
| 渲染 Workbench | 0.84 | 50% | 數值相關最高；第一名常在 upper / sole 之間交換 |
| 填補 白色 | 0.81 | 44% | 白鞋底（minimal）的效果會被低估 |
| 遮罩 point、填補 blur | 0.70 | 56%、78% | point 遮罩在單色鞋上切錯；blur 保留顏色、只拿掉形狀紋理 |
| 填補 平均色 | 0.59 | 56% | |
| 遮罩 persam | 0.34 | — | 遮罩大多失敗，結果不能解讀 |

各變體一致的結論：
- retro 的 upper 與 sole 為正
- sporty 的 sole 為正
- minimal 2D 與側視的 sole 為正
- minimal 的 upper 為負

部件之間的細部排序會隨方法改變。

### 0.5 限制

- **沒有隨機對照**（依 Sky 的決定），所以 R_p 含面積效果：鞋底、鞋身面積最大（各占 18–44%），本來就容易有較大的下降。表中列出每個部件的面積，比較時請一併看。
- 區間只有 5 個模板，反映的是「換句話說」的差異，不是不同鞋或不同觀察者的差異；三雙鞋各只有一雙。
- 「拿掉」不是「換成中性版本」：LaMa 補出來的是比較乾淨的表面。這對 minimal 的方向有系統性影響，對 retro、sporty 的影響已由分數設計大致扣除（拿掉整雙鞋時一律下降）。
- polygon 遮罩是 Claude 畫的。sporty 沒有縫線，部件邊界依解剖位置劃分。
- 第一、二輪的填補都把鞋帶一起擦掉了（違反「鞋帶不填補」），本輪已修正，所以和舊數字不能直接比。

## 1. 為什麼重做：第二輪的分數有誤

第二輪的分數是影像與「a retro sneaker」這類句子的 CLIP 相似度。檢查後發現它主要量到的是「像不像一雙乾淨風格的鞋」，不是 root 風格：

六個部件全部拿掉後（第二輪的 LaMa 填補圖）：

| 設計 | 影像 | root 句相似度的變化 | 「a sneaker」相似度的變化 | CLIP 判成哪個 root |
|---|---|---|---|---|
| retro | 2D 設計圖 | -15.1 | +51.7 | sporty |
| retro | 3D 側視 | -21.1 | +40.9 | minimal |
| retro | 3D 3/4 視 | -16.6 | +31.5 | minimal |
| minimal | 2D 設計圖 | -104.0 | -78.9 | minimal |
| minimal | 3D 側視 | -92.5 | -59.8 | minimal |
| minimal | 3D 3/4 視 | +30.1 | +49.4 | minimal |
| sporty | 2D 設計圖 | +36.9 | +76.1 | minimal |
| sporty | 3D 側視 | +13.6 | +61.9 | minimal |
| sporty | 3D 3/4 視 | +24.9 | +76.2 | minimal |

- 拿掉整雙鞋後，sporty 三張圖對 root 句的相似度反而上升；9 張圖中有 7 張對「a sneaker」的相似度上升，而且 8 張被判成 minimal：填補出來的是一雙「乾淨風格的鞋」，CLIP 看它比原鞋更像一般的鞋。舊分數混進了這個成分。
- 同面積隨機擦一塊，看起來比擦掉部件影響更大，也是同一個原因：擦掉的面積越大，鞋越「乾淨」，與部件無關。
- 所以第二輪的承載／抵消判定（例如「sporty vamp 抵消」）不能用。

本輪的改法（2026-12-08 與 Sky 確認）：
1. **分數** = 影像與「帶 root 字的句子」的相似度 − 與「同一句去掉 root 字」的相似度（5 組配對，見 §2），扣掉「像一張鞋子照片／乾淨的鞋」的成分。
2. **不設門檻**：只列效果、區間與排名，不分承載／抵消／不影響。
3. **拿掉同面積隨機遮罩對照**：R_p 直接是拿掉部件後的分數下降。
4. **標註 CLIP 認不出 root 的鞋**：每張原圖列出 CLIP 在 5 個 root 中判給自己 root 的機率（§3）。

## 2. 設定

| # | 帶 root 字 | 去掉 root 字 |
|---|---|---|
| 1 | An image of a sneaker with {root} design | An image of a sneaker |
| 2 | A photo of a {root} sneaker | A photo of a sneaker |
| 3 | A {root} style shoe | A shoe |
| 4 | A product photo of a {root} sneaker | A product photo of a sneaker |
| 5 | A sneaker that looks {root} | A sneaker |

- 主結果 = polygon 遮罩（Claude 依縫線畫，`polygons.json`）+ LaMa 填補（遮罩外擴 15 px）+ EEVEE 渲染；鞋帶與未指派像素不填補。
- 64 個部件子集全部量（精確 Shapley）；OpenCLIP ViT-L-14 LAION-2B。
- 對齊 IoU（CP3）：retro_chic 0.957、minimal_light 0.950、sporty_modern 0.942。
- Benchmark（每組只改一個設定）：遮罩 point / persam；填補 mean / blur / white；渲染 Workbench。

## 3. 分數檢查：CLIP 認不認得原鞋、拿掉整雙鞋時風格是否下降

| 設計 | root | 影像 | 原圖風格分數 | 自己 root 的機率（5 選 1） | CLIP 認得出 | 六部件全拿掉的下降 [CI] |
|---|---|---|---|---|---|---|
| retro_chic | retro | 2D 設計圖 | +32.7 | 0.33 | 是 | +69.9 [+53.6, +87.5] |
| retro_chic | retro | 3D 側視 | +29.7 | 0.30 | 是 | +56.7 [+38.6, +75.0] |
| retro_chic | retro | 3D 3/4 視 | +19.9 | 0.19 | 否（判成 sporty） | +52.7 [+33.5, +73.9] |
| minimal_light | minimal | 2D 設計圖 | +19.0 | 0.20 | 否（判成 sporty） | +27.4 [+11.7, +53.4] |
| minimal_light | minimal | 3D 側視 | +24.5 | 0.28 | 否（判成 sporty） | +27.6 [+10.1, +47.4] |
| minimal_light | minimal | 3D 3/4 視 | +5.9 | 0.14 | 否（判成 sporty） | +18.9 [-6.6, +44.3] |
| sporty_modern | sporty | 2D 設計圖 | +21.2 | 0.67 | 是 | +32.4 [+19.2, +60.7] |
| sporty_modern | sporty | 3D 側視 | +16.1 | 0.70 | 是 | +43.7 [+32.5, +56.0] |
| sporty_modern | sporty | 3D 3/4 視 | +24.8 | 0.78 | 是 | +53.7 [+36.7, +71.6] |

機率隨機猜是 0.20。CLIP 認不出 root 的圖，部件結果只當參考。

## 4. 表 A：側視（主結果）

| 設計 | root | 部件 | 面積 2D / 3D | R_p 2D [CI] 排名 | R_p 3D 側視 [CI] 排名 | Δ_p = 2D − 3D [CI] | φ_p 2D | φ_p 3D |
|---|---|---|---|---|---|---|---|---|
| retro_chic | retro | upper | 31.9% / 32.0% | +25.6 [+2.2, +35.0] #1 | +21.0 [+5.6, +30.1] #2 | +4.6 [+1.3, +8.4] | +31.7 | +21.1 |
| retro_chic | retro | vamp | 12.5% / 12.2% | +10.1 [+8.2, +11.8] #3 | +16.7 [+14.0, +19.0] #3 | -6.6 [-9.1, -5.1] | +7.6 | +6.0 |
| retro_chic | retro | toe_box | 9.4% / 9.7% | +3.6 [+1.5, +9.0] #6 | -0.7 [-2.2, +1.1] #6 | +4.3 [+2.3, +7.8] | +2.3 | -1.9 |
| retro_chic | retro | counter | 13.8% / 17.5% | +10.0 [+6.2, +13.9] #4 | +13.6 [+10.2, +19.5] #4 | -3.7 [-6.1, -1.8] | +9.1 | +5.9 |
| retro_chic | retro | eyelet | 6.3% / 5.5% | +4.2 [+1.2, +9.4] #5 | +12.9 [+9.8, +21.6] #5 | -8.7 [-11.1, -6.4] | +3.1 | +7.6 |
| retro_chic | retro | sole | 17.9% / 17.7% | +13.5 [+9.8, +17.7] #2 | +21.4 [+16.1, +28.8] #1 | -7.9 [-11.4, -6.2] | +16.1 | +18.0 |
| minimal_light | minimal | upper | 27.6% / 29.9% | -10.8 [-12.0, -10.1] #5 | -8.3 [-12.9, -4.8] #6 | -2.5 [-5.2, +1.8] | +0.1 | -4.1 |
| minimal_light | minimal | vamp | 3.0% / 2.8% | +3.4 [+0.7, +6.6] #2 | +1.5 [+0.9, +2.1] #4 | +1.9 [-0.3, +4.4] | +0.2 | -0.2 |
| minimal_light | minimal | toe_box | 3.2% / 4.6% | +2.3 [+0.8, +3.9] #3 | +4.4 [+2.6, +6.0] #3 | -2.1 [-5.1, +0.5] | +2.6 | +5.9 |
| minimal_light | minimal | counter | 19.8% / 14.9% | -3.5 [-8.0, +2.1] #4 | +5.1 [-0.2, +9.7] #2 | -8.6 [-14.1, -4.2] | +5.8 | +10.5 |
| minimal_light | minimal | eyelet | 9.0% / 7.4% | -10.8 [-12.3, -10.0] #6 | -2.0 [-7.0, +0.7] #5 | -8.8 [-11.5, -6.0] | -3.7 | -1.2 |
| minimal_light | minimal | sole | 32.2% / 35.6% | +18.7 [+12.5, +29.1] #1 | +10.6 [+0.6, +21.6] #1 | +8.0 [+1.9, +11.8] | +22.4 | +16.7 |
| sporty_modern | sporty | upper | 25.9% / 25.1% | -4.6 [-14.9, -0.3] #6 | -2.1 [-14.6, +2.9] #6 | -2.5 [-7.8, -0.6] | +1.6 | +4.6 |
| sporty_modern | sporty | vamp | 9.3% / 9.4% | +2.4 [-0.1, +7.5] #2 | +10.1 [+6.9, +17.4] #1 | -7.7 [-9.9, -5.4] | +5.8 | +11.7 |
| sporty_modern | sporty | toe_box | 4.3% / 4.5% | -4.2 [-14.0, +3.4] #5 | -1.0 [-12.6, +4.3] #5 | -3.1 [-5.2, -0.3] | -0.0 | +0.7 |
| sporty_modern | sporty | counter | 7.3% / 8.4% | -2.0 [-8.4, +2.0] #4 | +3.1 [+1.6, +4.4] #3 | -5.2 [-10.2, -1.5] | +1.7 | +7.8 |
| sporty_modern | sporty | eyelet | 4.0% / 4.2% | +0.2 [-0.6, +1.5] #3 | +0.2 [-0.5, +1.3] #4 | -0.0 [-0.9, +2.6] | +0.6 | +2.2 |
| sporty_modern | sporty | sole | 40.1% / 43.9% | +12.4 [+7.6, +23.3] #1 | +3.6 [-5.1, +9.3] #2 | +8.9 [+2.1, +15.2] | +22.8 | +16.7 |

Δ_p > 0：這個部件在 2D 比在 3D 更帶 root 感（轉 3D 後減弱）；< 0：3D 更強。

## 5. 表 B：3/4 視（只有 3D）

| 設計 | root | 部件 | 面積 | R_p [CI] 排名 | φ_p |
|---|---|---|---|---|---|
| retro_chic | retro | upper | 25.6% | +15.4 [+3.0, +22.8] #2 | +19.9 |
| retro_chic | retro | vamp | 16.1% | +9.0 [+7.1, +11.5] #4 | +7.6 |
| retro_chic | retro | toe_box | 14.4% | +2.0 [-0.2, +6.2] #6 | +0.5 |
| retro_chic | retro | counter | 10.1% | +11.4 [+7.5, +15.5] #3 | +6.1 |
| retro_chic | retro | eyelet | 7.0% | +7.1 [+4.5, +11.3] #5 | +6.2 |
| retro_chic | retro | sole | 13.2% | +16.2 [+12.8, +22.5] #1 | +12.4 |
| minimal_light | minimal | upper | 19.4% | +0.4 [-4.6, +6.9] #2 | +2.1 |
| minimal_light | minimal | vamp | 4.5% | -3.2 [-5.5, -0.1] #4 | +0.6 |
| minimal_light | minimal | toe_box | 13.4% | +6.0 [+3.3, +9.1] #1 | +6.7 |
| minimal_light | minimal | counter | 10.8% | -9.3 [-12.0, -6.8] #6 | +2.9 |
| minimal_light | minimal | eyelet | 5.3% | -1.0 [-2.6, +0.3] #3 | +0.0 |
| minimal_light | minimal | sole | 25.7% | -6.3 [-8.9, -4.4] #5 | +6.4 |
| sporty_modern | sporty | upper | 26.8% | +0.4 [-6.9, +5.5] #6 | +5.0 |
| sporty_modern | sporty | vamp | 12.7% | +5.8 [+1.2, +10.3] #3 | +9.6 |
| sporty_modern | sporty | toe_box | 4.5% | +2.3 [-1.8, +5.8] #4 | +3.1 |
| sporty_modern | sporty | counter | 10.8% | +5.8 [+3.4, +9.5] #2 | +11.0 |
| sporty_modern | sporty | eyelet | 4.3% | +1.2 [-0.1, +2.2] #5 | +3.7 |
| sporty_modern | sporty | sole | 32.1% | +12.3 [+8.2, +14.7] #1 | +21.2 |

## 6. 每張圖的部件排序（主結果）

| 設計 | 影像 | 拿掉後風格下降，由大到小 |
|---|---|---|
| retro_chic | 2D 設計圖 | upper +25.6 > sole +13.5 > vamp +10.1 > counter +10.0 > eyelet +4.2 > toe_box +3.6 |
| retro_chic | 3D 側視 | sole +21.4 > upper +21.0 > vamp +16.7 > counter +13.6 > eyelet +12.9 > toe_box -0.7 |
| retro_chic | 3D 3/4 視 | sole +16.2 > upper +15.4 > counter +11.4 > vamp +9.0 > eyelet +7.1 > toe_box +2.0 |
| minimal_light | 2D 設計圖 | sole +18.7 > vamp +3.4 > toe_box +2.3 > counter -3.5 > upper -10.8 > eyelet -10.8 |
| minimal_light | 3D 側視 | sole +10.6 > counter +5.1 > toe_box +4.4 > vamp +1.5 > eyelet -2.0 > upper -8.3 |
| minimal_light | 3D 3/4 視 | toe_box +6.0 > upper +0.4 > eyelet -1.0 > vamp -3.2 > sole -6.3 > counter -9.3 |
| sporty_modern | 2D 設計圖 | sole +12.4 > vamp +2.4 > eyelet +0.2 > counter -2.0 > toe_box -4.2 > upper -4.6 |
| sporty_modern | 3D 側視 | vamp +10.1 > sole +3.6 > counter +3.1 > eyelet +0.2 > toe_box -1.0 > upper -2.1 |
| sporty_modern | 3D 3/4 視 | sole +12.3 > counter +5.8 > vamp +5.8 > toe_box +2.3 > eyelet +1.2 > upper +0.4 |

leave-one-out 總圖：`<design>/style_polygon/loo_sheet_<image>.png`。

## 7. Benchmark 總表（每個變體 vs 主結果）

ρ / r = 同一格 R_p 的 Spearman / Pearson 相關；正負號一致 = 兩者 R_p 同號的比例；τ = 每張圖 6 個部件排序的 Kendall τ 平均；第一名一致 = 每張圖拿掉後下降最多的部件相同的比例；尺度比 = |R_p| 中位數（變體 / 主結果）。

| 變體 | 改了什麼 | 格數 | ρ | r | 正負號一致 | τ | 第一名一致 | 尺度比 |
|---|---|---|---|---|---|---|---|---|
| point | 遮罩：點提示（第一輪） | 54 | 0.70 | 0.77 | 65% | 0.42 | 56% | 0.81 |
| persam | 遮罩：規格 PerSAM→Grounded SAM | 50 | 0.34 | 0.28 | 74% | 0.21 | 33% | 0.31 |
| mean | 填補：周圍平均色 | 54 | 0.59 | 0.68 | 72% | 0.48 | 56% | 0.74 |
| blur | 填補：高斯模糊 | 54 | 0.70 | 0.72 | 76% | 0.50 | 78% | 0.80 |
| white | 填補：白色 | 54 | 0.81 | 0.81 | 83% | 0.53 | 44% | 1.09 |
| wb | 渲染：Workbench | 36 | 0.84 | 0.86 | 75% | 0.51 | 50% | 0.81 |

## 8. 各變體的方向（每格 R_p 的正負）

比較 polygon、point、mean、blur、white，3D 影像再加 wb（persam 遮罩大多失敗，不列）。

| 設計 | 影像 | 部件 | R_p > 0 的變體數 | R_p 範圍 | 各變體 R_p |
|---|---|---|---|---|---|
| retro_chic | i2d | upper | 5 / 5 | +13.8 ~ +40.4 | polygon +25.6、point +40.4、mean +22.1、blur +13.9、white +13.8 |
| retro_chic | i2d | vamp | 4 / 5 | -0.4 ~ +10.1 | polygon +10.1、point +9.0、mean -0.4、blur +5.1、white +1.5 |
| retro_chic | i2d | toe_box | 3 / 5 | -4.0 ~ +3.6 | polygon +3.6、point -2.2、mean -4.0、blur +3.4、white +2.7 |
| retro_chic | i2d | counter | 4 / 5 | -0.1 ~ +18.2 | polygon +10.0、point +18.2、mean -0.1、blur +3.3、white +11.9 |
| retro_chic | i2d | eyelet | 4 / 5 | -0.4 ~ +4.2 | polygon +4.2、point +3.3、mean -0.4、blur +2.9、white +1.8 |
| retro_chic | i2d | sole | 4 / 5 | -2.3 ~ +21.1 | polygon +13.5、point +21.1、mean -2.3、blur +13.5、white +21.1 |
| retro_chic | r_side | upper | 6 / 6 | +4.4 ~ +27.3 | polygon +21.0、point +23.3、mean +22.1、blur +4.4、white +11.9、wb +27.3 |
| retro_chic | r_side | vamp | 6 / 6 | +7.8 ~ +19.1 | polygon +16.7、point +9.2、mean +7.8、blur +9.3、white +19.1、wb +16.1 |
| retro_chic | r_side | toe_box | 3 / 6 | -0.7 ~ +5.5 | polygon -0.7、point +5.1、mean -0.1、blur +4.7、white -0.4、wb +5.5 |
| retro_chic | r_side | counter | 6 / 6 | +5.7 ~ +23.2 | polygon +13.6、point +23.2、mean +5.7、blur +9.3、white +15.7、wb +19.9 |
| retro_chic | r_side | eyelet | 6 / 6 | +2.0 ~ +14.6 | polygon +12.9、point +14.6、mean +2.0、blur +4.2、white +8.8、wb +5.6 |
| retro_chic | r_side | sole | 6 / 6 | +14.4 ~ +24.5 | polygon +21.4、point +14.4、mean +15.1、blur +21.0、white +24.5、wb +20.6 |
| retro_chic | r_34 | upper | 6 / 6 | +6.8 ~ +19.2 | polygon +15.4、point +17.2、mean +19.2、blur +6.8、white +12.0、wb +18.5 |
| retro_chic | r_34 | vamp | 6 / 6 | +2.6 ~ +13.7 | polygon +9.0、point +6.7、mean +2.6、blur +6.0、white +6.3、wb +13.7 |
| retro_chic | r_34 | toe_box | 4 / 6 | -2.5 ~ +4.6 | polygon +2.0、point -1.5、mean +2.2、blur +3.5、white +4.6、wb -2.5 |
| retro_chic | r_34 | counter | 5 / 6 | -3.6 ~ +11.9 | polygon +11.4、point +8.1、mean -3.6、blur +1.5、white +11.6、wb +11.9 |
| retro_chic | r_34 | eyelet | 6 / 6 | +0.4 ~ +10.2 | polygon +7.1、point +10.2、mean +0.4、blur +2.0、white +5.6、wb +8.5 |
| retro_chic | r_34 | sole | 6 / 6 | +8.7 ~ +17.6 | polygon +16.2、point +15.2、mean +8.7、blur +14.1、white +17.6、wb +12.5 |
| minimal_light | i2d | upper | 1 / 5 | -11.0 ~ +4.4 | polygon -10.8、point +4.4、mean -2.6、blur -8.1、white -11.0 |
| minimal_light | i2d | vamp | 4 / 5 | -2.1 ~ +9.4 | polygon +3.4、point -2.1、mean +1.9、blur +3.9、white +9.4 |
| minimal_light | i2d | toe_box | 5 / 5 | +2.3 ~ +7.1 | polygon +2.3、point +7.1、mean +4.3、blur +3.3、white +3.8 |
| minimal_light | i2d | counter | 1 / 5 | -3.5 ~ +1.2 | polygon -3.5、point +1.2、mean -2.9、blur -3.2、white -3.2 |
| minimal_light | i2d | eyelet | 1 / 5 | -10.8 ~ +0.1 | polygon -10.8、point +0.1、mean -0.0、blur -2.5、white -6.3 |
| minimal_light | i2d | sole | 5 / 5 | +6.6 ~ +18.7 | polygon +18.7、point +13.1、mean +16.0、blur +17.2、white +6.6 |
| minimal_light | r_side | upper | 0 / 6 | -13.3 ~ -0.4 | polygon -8.3、point -0.4、mean -5.1、blur -2.7、white -6.1、wb -13.3 |
| minimal_light | r_side | vamp | 5 / 6 | -1.3 ~ +12.5 | polygon +1.5、point +0.7、mean +1.7、blur +6.0、white +12.5、wb -1.3 |
| minimal_light | r_side | toe_box | 6 / 6 | +0.4 ~ +6.9 | polygon +4.4、point +6.9、mean +0.4、blur +1.5、white +5.2、wb +3.1 |
| minimal_light | r_side | counter | 6 / 6 | +1.9 ~ +7.6 | polygon +5.1、point +4.8、mean +2.6、blur +7.6、white +6.5、wb +1.9 |
| minimal_light | r_side | eyelet | 5 / 6 | -2.0 ~ +6.5 | polygon -2.0、point +1.0、mean +5.5、blur +6.5、white +4.4、wb +0.7 |
| minimal_light | r_side | sole | 6 / 6 | +4.0 ~ +22.5 | polygon +10.6、point +4.0、mean +20.1、blur +22.5、white +13.3、wb +11.7 |
| minimal_light | r_34 | upper | 1 / 6 | -9.6 ~ +0.4 | polygon +0.4、point -9.6、mean -6.7、blur -5.3、white -4.2、wb -3.4 |
| minimal_light | r_34 | vamp | 3 / 6 | -3.2 ~ +0.7 | polygon -3.2、point +0.3、mean -0.3、blur +0.5、white +0.7、wb -2.4 |
| minimal_light | r_34 | toe_box | 4 / 6 | -2.2 ~ +6.8 | polygon +6.0、point +6.8、mean -0.0、blur -2.2、white +4.4、wb +2.7 |
| minimal_light | r_34 | counter | 1 / 6 | -9.3 ~ +1.4 | polygon -9.3、point -4.5、mean -5.0、blur -1.3、white -9.2、wb +1.4 |
| minimal_light | r_34 | eyelet | 3 / 6 | -3.9 ~ +5.6 | polygon -1.0、point +5.6、mean +1.8、blur +1.7、white -2.0、wb -3.9 |
| minimal_light | r_34 | sole | 3 / 6 | -6.3 ~ +5.8 | polygon -6.3、point +0.3、mean +5.7、blur +5.8、white -1.8、wb -1.5 |
| sporty_modern | i2d | upper | 1 / 5 | -7.1 ~ +0.5 | polygon -4.6、point +0.5、mean -7.1、blur -4.1、white -1.3 |
| sporty_modern | i2d | vamp | 3 / 5 | -0.2 ~ +5.5 | polygon +2.4、point -0.1、mean +5.5、blur +4.3、white -0.2 |
| sporty_modern | i2d | toe_box | 2 / 5 | -5.4 ~ +3.0 | polygon -4.2、point -5.4、mean +2.0、blur +3.0、white -1.1 |
| sporty_modern | i2d | counter | 2 / 5 | -2.0 ~ +3.2 | polygon -2.0、point -0.8、mean -0.8、blur +1.0、white +3.2 |
| sporty_modern | i2d | eyelet | 2 / 5 | -4.0 ~ +2.9 | polygon +0.2、point +2.9、mean -2.4、blur -1.4、white -4.0 |
| sporty_modern | i2d | sole | 5 / 5 | +0.6 ~ +12.4 | polygon +12.4、point +6.9、mean +8.5、blur +5.5、white +0.6 |
| sporty_modern | r_side | upper | 1 / 6 | -3.4 ~ +2.3 | polygon -2.1、point -0.3、mean -0.2、blur -3.4、white -0.5、wb +2.3 |
| sporty_modern | r_side | vamp | 5 / 6 | -1.1 ~ +10.1 | polygon +10.1、point -1.1、mean +8.2、blur +5.1、white +7.2、wb +6.5 |
| sporty_modern | r_side | toe_box | 4 / 6 | -1.0 ~ +5.0 | polygon -1.0、point -0.1、mean +4.0、blur +5.0、white +1.4、wb +0.8 |
| sporty_modern | r_side | counter | 6 / 6 | +0.2 ~ +5.0 | polygon +3.1、point +0.2、mean +4.7、blur +3.9、white +5.0、wb +2.1 |
| sporty_modern | r_side | eyelet | 2 / 6 | -3.7 ~ +0.9 | polygon +0.2、point -0.5、mean -0.2、blur -3.7、white -2.9、wb +0.9 |
| sporty_modern | r_side | sole | 6 / 6 | +3.6 ~ +15.6 | polygon +3.6、point +7.0、mean +6.4、blur +9.0、white +11.9、wb +15.6 |
| sporty_modern | r_34 | upper | 4 / 6 | -0.9 ~ +9.8 | polygon +0.4、point -0.9、mean +7.7、blur +3.3、white +9.8、wb -0.2 |
| sporty_modern | r_34 | vamp | 5 / 6 | -2.8 ~ +12.5 | polygon +5.8、point -2.8、mean +12.5、blur +8.5、white +9.1、wb +11.7 |
| sporty_modern | r_34 | toe_box | 5 / 6 | -2.1 ~ +6.2 | polygon +2.3、point -2.1、mean +5.9、blur +4.5、white +6.2、wb +0.4 |
| sporty_modern | r_34 | counter | 6 / 6 | +0.7 ~ +10.1 | polygon +5.8、point +0.7、mean +6.5、blur +8.2、white +5.7、wb +10.1 |
| sporty_modern | r_34 | eyelet | 4 / 6 | -2.7 ~ +1.5 | polygon +1.2、point +1.5、mean +0.1、blur -0.3、white -2.7、wb +1.1 |
| sporty_modern | r_34 | sole | 6 / 6 | +7.9 ~ +13.5 | polygon +12.3、point +7.9、mean +10.8、blur +11.2、white +8.3、wb +13.5 |

## 9. Benchmark 1：遮罩方法

疊圖：`bench/masks_polygon_sheet.png`（主）、`bench/masks_point_sheet.png`、`bench/masks_persam_sheet.png`。

與 polygon 的 IoU（每部件三張圖平均）：

| 設計 | 方法 | upper | vamp | toe_box | counter | eyelet | sole | 平均 |
|---|---|---|---|---|---|---|---|---|
| retro_chic | point | 0.65 | 0.56 | 0.75 | 0.68 | 0.42 | 0.81 | 0.65 |
| retro_chic | persam | 0.00 | 0.00 | 0.24 | 0.00 | 0.39 | 0.88 | 0.25 |
| minimal_light | point | 0.40 | 0.00 | 0.68 | 0.33 | 0.03 | 0.87 | 0.39 |
| minimal_light | persam | 0.00 | 0.00 | 0.00 | 0.00 | 0.02 | 0.32 | 0.06 |
| sporty_modern | point | 0.09 | 0.41 | 0.43 | 0.25 | 0.19 | 0.89 | 0.38 |
| sporty_modern | persam | 0.00 | 0.00 | 0.00 | 0.00 | 0.12 | 0.00 | 0.02 |

規格 PerSAM 遮罩的方法與面積：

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

| 設計 | 影像 | 部件 | polygon R_p 排名 | point R_p 排名 | persam R_p 排名 |
|---|---|---|---|---|---|
| retro_chic | i2d | upper | +25.6 #1（32%） | +40.4 #1（38%） | -0.0 #5（0%） |
| retro_chic | i2d | vamp | +10.1 #3（12%） | +9.0 #4（9%） | +11.2 #2（5%） |
| retro_chic | i2d | toe_box | +3.6 #6（9%） | -2.2 #6（11%） | -0.6 #6（0%） |
| retro_chic | i2d | counter | +10.0 #4（14%） | +18.2 #3（14%） | -0.0 #4（0%） |
| retro_chic | i2d | eyelet | +4.2 #5（6%） | +3.3 #5（11%） | +2.3 #3（7%） |
| retro_chic | i2d | sole | +13.5 #2（18%） | +21.1 #2（15%） | +15.8 #1（15%） |
| retro_chic | r_side | upper | +21.0 #2（32%） | +23.3 #1（38%） | +1.7 #4（2%） |
| retro_chic | r_side | vamp | +16.7 #3（12%） | +9.2 #5（9%） | +5.1 #2（6%） |
| retro_chic | r_side | toe_box | -0.7 #6（10%） | +5.1 #6（10%） | -2.9 #6（0%） |
| retro_chic | r_side | counter | +13.6 #4（18%） | +23.2 #2（14%） | +1.6 #5（0%） |
| retro_chic | r_side | eyelet | +12.9 #5（6%） | +14.6 #3（11%） | +2.7 #3（2%） |
| retro_chic | r_side | sole | +21.4 #1（18%） | +14.4 #4（15%） | +10.3 #1（17%） |
| retro_chic | r_34 | upper | +15.4 #2（26%） | +17.2 #1（33%） | +1.1 #5（4%） |
| retro_chic | r_34 | vamp | +9.0 #4（16%） | +6.7 #5（9%） | +10.1 #2（4%） |
| retro_chic | r_34 | toe_box | +2.0 #6（14%） | -1.5 #6（14%） | +3.2 #3（16%） |
| retro_chic | r_34 | counter | +11.4 #3（10%） | +8.1 #4（5%） | -0.9 #6（0%） |
| retro_chic | r_34 | eyelet | +7.1 #5（7%） | +10.2 #3（14%） | +2.7 #4（11%） |
| retro_chic | r_34 | sole | +16.2 #1（13%） | +15.2 #2（12%） | +17.8 #1（13%） |
| minimal_light | i2d | upper | -10.8 #5（28%） | +4.4 #3（26%） | +0.9 #2（4%） |
| minimal_light | i2d | vamp | +3.4 #2（3%） | -2.1 #6（2%） | —（0%） |
| minimal_light | i2d | toe_box | +2.3 #3（3%） | +7.1 #2（2%） | +3.3 #1（1%） |
| minimal_light | i2d | counter | -3.5 #4（20%） | +1.2 #4（4%） | -0.2 #4（0%） |
| minimal_light | i2d | eyelet | -10.8 #6（9%） | +0.1 #5（1%） | +0.2 #3（1%） |
| minimal_light | i2d | sole | +18.7 #1（32%） | +13.1 #1（30%） | —（0%） |
| minimal_light | r_side | upper | -8.3 #6（30%） | -0.4 #6（26%） | +9.5 #1（7%） |
| minimal_light | r_side | vamp | +1.5 #4（3%） | +0.7 #5（1%） | -0.6 #6（0%） |
| minimal_light | r_side | toe_box | +4.4 #3（5%） | +6.9 #1（2%） | +0.6 #4（1%） |
| minimal_light | r_side | counter | +5.1 #2（15%） | +4.8 #2（4%） | +3.8 #3（1%） |
| minimal_light | r_side | eyelet | -2.0 #5（7%） | +1.0 #4（1%） | -0.5 #5（1%） |
| minimal_light | r_side | sole | +10.6 #1（36%） | +4.0 #3（30%） | +7.3 #2（35%） |
| minimal_light | r_34 | upper | +0.4 #2（19%） | -9.6 #6（18%） | +3.9 #1（0%） |
| minimal_light | r_34 | vamp | -3.2 #4（5%） | +0.3 #3（3%） | -1.2 #4（4%） |
| minimal_light | r_34 | toe_box | +6.0 #1（13%） | +6.8 #1（13%） | -2.0 #5（1%） |
| minimal_light | r_34 | counter | -9.3 #6（11%） | -4.5 #5（6%） | -1.1 #3（0%） |
| minimal_light | r_34 | eyelet | -1.0 #3（5%） | +5.6 #2（13%） | +3.8 #2（16%） |
| minimal_light | r_34 | sole | -6.3 #5（26%） | +0.3 #4（23%） | —（0%） |
| sporty_modern | i2d | upper | -4.6 #6（26%） | +0.5 #3（3%） | -2.1 #5（2%） |
| sporty_modern | i2d | vamp | +2.4 #2（9%） | -0.1 #4（7%） | —（0%） |
| sporty_modern | i2d | toe_box | -4.2 #5（4%） | -5.4 #6（3%） | -0.0 #4（2%） |
| sporty_modern | i2d | counter | -2.0 #4（7%） | -0.8 #5（3%） | +7.4 #1（40%） |
| sporty_modern | i2d | eyelet | +0.2 #3（4%） | +2.9 #2（20%） | +0.2 #3（2%） |
| sporty_modern | i2d | sole | +12.4 #1（40%） | +6.9 #1（41%） | +2.6 #2（0%） |
| sporty_modern | r_side | upper | -2.1 #6（25%） | -0.3 #4（3%） | +0.0 #5（0%） |
| sporty_modern | r_side | vamp | +10.1 #1（9%） | -1.1 #6（7%） | +0.4 #3（0%） |
| sporty_modern | r_side | toe_box | -1.0 #5（4%） | -0.1 #3（3%） | -0.5 #6（0%） |
| sporty_modern | r_side | counter | +3.1 #3（8%） | +0.2 #2（3%） | +2.0 #2（0%） |
| sporty_modern | r_side | eyelet | +0.2 #4（4%） | -0.5 #5（20%） | +11.1 #1（42%） |
| sporty_modern | r_side | sole | +3.6 #2（44%） | +7.0 #1（40%） | +0.4 #4（0%） |
| sporty_modern | r_34 | upper | +0.4 #6（27%） | -0.9 #4（3%） | +0.1 #3（0%） |
| sporty_modern | r_34 | vamp | +5.8 #3（13%） | -2.8 #6（9%） | +0.0 #5（0%） |
| sporty_modern | r_34 | toe_box | +2.3 #4（5%） | -2.1 #5（5%） | +11.2 #1（31%） |
| sporty_modern | r_34 | counter | +5.8 #2（11%） | +0.7 #3（1%） | +0.0 #4（0%） |
| sporty_modern | r_34 | eyelet | +1.2 #5（4%） | +1.5 #2（20%） | +1.6 #2（2%） |
| sporty_modern | r_34 | sole | +12.3 #1（32%） | +7.9 #1（33%） | -0.0 #6（0%） |

## 10. Benchmark 2：填補方法

範例（每雙鞋 2D 拿掉 upper）：`bench/fill_examples.png`

| 設計 | 影像 | 部件 | polygon R_p 排名 | mean R_p 排名 | blur R_p 排名 | white R_p 排名 |
|---|---|---|---|---|---|---|
| retro_chic | i2d | upper | +25.6 #1 | +22.1 #1 | +13.9 #1 | +13.8 #2 |
| retro_chic | i2d | vamp | +10.1 #3 | -0.4 #3 | +5.1 #3 | +1.5 #6 |
| retro_chic | i2d | toe_box | +3.6 #6 | -4.0 #6 | +3.4 #4 | +2.7 #4 |
| retro_chic | i2d | counter | +10.0 #4 | -0.1 #2 | +3.3 #5 | +11.9 #3 |
| retro_chic | i2d | eyelet | +4.2 #5 | -0.4 #4 | +2.9 #6 | +1.8 #5 |
| retro_chic | i2d | sole | +13.5 #2 | -2.3 #5 | +13.5 #2 | +21.1 #1 |
| retro_chic | r_side | upper | +21.0 #2 | +22.1 #1 | +4.4 #5 | +11.9 #4 |
| retro_chic | r_side | vamp | +16.7 #3 | +7.8 #3 | +9.3 #2 | +19.1 #2 |
| retro_chic | r_side | toe_box | -0.7 #6 | -0.1 #6 | +4.7 #4 | -0.4 #6 |
| retro_chic | r_side | counter | +13.6 #4 | +5.7 #4 | +9.3 #3 | +15.7 #3 |
| retro_chic | r_side | eyelet | +12.9 #5 | +2.0 #5 | +4.2 #6 | +8.8 #5 |
| retro_chic | r_side | sole | +21.4 #1 | +15.1 #2 | +21.0 #1 | +24.5 #1 |
| retro_chic | r_34 | upper | +15.4 #2 | +19.2 #1 | +6.8 #2 | +12.0 #2 |
| retro_chic | r_34 | vamp | +9.0 #4 | +2.6 #3 | +6.0 #3 | +6.3 #4 |
| retro_chic | r_34 | toe_box | +2.0 #6 | +2.2 #4 | +3.5 #4 | +4.6 #6 |
| retro_chic | r_34 | counter | +11.4 #3 | -3.6 #6 | +1.5 #6 | +11.6 #3 |
| retro_chic | r_34 | eyelet | +7.1 #5 | +0.4 #5 | +2.0 #5 | +5.6 #5 |
| retro_chic | r_34 | sole | +16.2 #1 | +8.7 #2 | +14.1 #1 | +17.6 #1 |
| minimal_light | i2d | upper | -10.8 #5 | -2.6 #5 | -8.1 #6 | -11.0 #6 |
| minimal_light | i2d | vamp | +3.4 #2 | +1.9 #3 | +3.9 #2 | +9.4 #1 |
| minimal_light | i2d | toe_box | +2.3 #3 | +4.3 #2 | +3.3 #3 | +3.8 #3 |
| minimal_light | i2d | counter | -3.5 #4 | -2.9 #6 | -3.2 #5 | -3.2 #4 |
| minimal_light | i2d | eyelet | -10.8 #6 | -0.0 #4 | -2.5 #4 | -6.3 #5 |
| minimal_light | i2d | sole | +18.7 #1 | +16.0 #1 | +17.2 #1 | +6.6 #2 |
| minimal_light | r_side | upper | -8.3 #6 | -5.1 #6 | -2.7 #6 | -6.1 #6 |
| minimal_light | r_side | vamp | +1.5 #4 | +1.7 #4 | +6.0 #4 | +12.5 #2 |
| minimal_light | r_side | toe_box | +4.4 #3 | +0.4 #5 | +1.5 #5 | +5.2 #4 |
| minimal_light | r_side | counter | +5.1 #2 | +2.6 #3 | +7.6 #2 | +6.5 #3 |
| minimal_light | r_side | eyelet | -2.0 #5 | +5.5 #2 | +6.5 #3 | +4.4 #5 |
| minimal_light | r_side | sole | +10.6 #1 | +20.1 #1 | +22.5 #1 | +13.3 #1 |
| minimal_light | r_34 | upper | +0.4 #2 | -6.7 #6 | -5.3 #6 | -4.2 #5 |
| minimal_light | r_34 | vamp | -3.2 #4 | -0.3 #4 | +0.5 #3 | +0.7 #2 |
| minimal_light | r_34 | toe_box | +6.0 #1 | -0.0 #3 | -2.2 #5 | +4.4 #1 |
| minimal_light | r_34 | counter | -9.3 #6 | -5.0 #5 | -1.3 #4 | -9.2 #6 |
| minimal_light | r_34 | eyelet | -1.0 #3 | +1.8 #2 | +1.7 #2 | -2.0 #4 |
| minimal_light | r_34 | sole | -6.3 #5 | +5.7 #1 | +5.8 #1 | -1.8 #3 |
| sporty_modern | i2d | upper | -4.6 #6 | -7.1 #6 | -4.1 #6 | -1.3 #5 |
| sporty_modern | i2d | vamp | +2.4 #2 | +5.5 #2 | +4.3 #2 | -0.2 #3 |
| sporty_modern | i2d | toe_box | -4.2 #5 | +2.0 #3 | +3.0 #3 | -1.1 #4 |
| sporty_modern | i2d | counter | -2.0 #4 | -0.8 #4 | +1.0 #4 | +3.2 #1 |
| sporty_modern | i2d | eyelet | +0.2 #3 | -2.4 #5 | -1.4 #5 | -4.0 #6 |
| sporty_modern | i2d | sole | +12.4 #1 | +8.5 #1 | +5.5 #1 | +0.6 #2 |
| sporty_modern | r_side | upper | -2.1 #6 | -0.2 #6 | -3.4 #5 | -0.5 #5 |
| sporty_modern | r_side | vamp | +10.1 #1 | +8.2 #1 | +5.1 #2 | +7.2 #2 |
| sporty_modern | r_side | toe_box | -1.0 #5 | +4.0 #4 | +5.0 #3 | +1.4 #4 |
| sporty_modern | r_side | counter | +3.1 #3 | +4.7 #3 | +3.9 #4 | +5.0 #3 |
| sporty_modern | r_side | eyelet | +0.2 #4 | -0.2 #5 | -3.7 #6 | -2.9 #6 |
| sporty_modern | r_side | sole | +3.6 #2 | +6.4 #2 | +9.0 #1 | +11.9 #1 |
| sporty_modern | r_34 | upper | +0.4 #6 | +7.7 #3 | +3.3 #5 | +9.8 #1 |
| sporty_modern | r_34 | vamp | +5.8 #3 | +12.5 #1 | +8.5 #2 | +9.1 #2 |
| sporty_modern | r_34 | toe_box | +2.3 #4 | +5.9 #5 | +4.5 #4 | +6.2 #4 |
| sporty_modern | r_34 | counter | +5.8 #2 | +6.5 #4 | +8.2 #3 | +5.7 #5 |
| sporty_modern | r_34 | eyelet | +1.2 #5 | +0.1 #6 | -0.3 #6 | -2.7 #6 |
| sporty_modern | r_34 | sole | +12.3 #1 | +10.8 #2 | +11.2 #1 | +8.3 #3 |

## 11. Benchmark 3：渲染引擎（EEVEE vs Workbench）

| 設計 | 視角 | 部件 | EEVEE R_p [CI] 排名 | Workbench R_p [CI] 排名 |
|---|---|---|---|---|
| retro_chic | 3D 側視 | upper | +21.0 [+5.6, +30.1] #2 | +27.3 [+16.4, +34.4] #1 |
| retro_chic | 3D 側視 | vamp | +16.7 [+14.0, +19.0] #3 | +16.1 [+11.5, +21.0] #4 |
| retro_chic | 3D 側視 | toe_box | -0.7 [-2.2, +1.1] #6 | +5.5 [+2.2, +8.7] #6 |
| retro_chic | 3D 側視 | counter | +13.6 [+10.2, +19.5] #4 | +19.9 [+12.3, +28.8] #3 |
| retro_chic | 3D 側視 | eyelet | +12.9 [+9.8, +21.6] #5 | +5.6 [+2.9, +12.6] #5 |
| retro_chic | 3D 側視 | sole | +21.4 [+16.1, +28.8] #1 | +20.6 [+13.7, +35.6] #2 |
| retro_chic | 3D 3/4 視 | upper | +15.4 [+3.0, +22.8] #2 | +18.5 [+11.2, +22.8] #1 |
| retro_chic | 3D 3/4 視 | vamp | +9.0 [+7.1, +11.5] #4 | +13.7 [+10.0, +17.9] #2 |
| retro_chic | 3D 3/4 視 | toe_box | +2.0 [-0.2, +6.2] #6 | -2.5 [-4.6, +1.9] #6 |
| retro_chic | 3D 3/4 視 | counter | +11.4 [+7.5, +15.5] #3 | +11.9 [+6.0, +18.0] #4 |
| retro_chic | 3D 3/4 視 | eyelet | +7.1 [+4.5, +11.3] #5 | +8.5 [+6.8, +10.9] #5 |
| retro_chic | 3D 3/4 視 | sole | +16.2 [+12.8, +22.5] #1 | +12.5 [+9.5, +17.5] #3 |
| minimal_light | 3D 側視 | upper | -8.3 [-12.9, -4.8] #6 | -13.3 [-15.8, -11.9] #6 |
| minimal_light | 3D 側視 | vamp | +1.5 [+0.9, +2.1] #4 | -1.3 [-2.2, +0.3] #5 |
| minimal_light | 3D 側視 | toe_box | +4.4 [+2.6, +6.0] #3 | +3.1 [+1.8, +3.9] #2 |
| minimal_light | 3D 側視 | counter | +5.1 [-0.2, +9.7] #2 | +1.9 [-1.9, +9.9] #3 |
| minimal_light | 3D 側視 | eyelet | -2.0 [-7.0, +0.7] #5 | +0.7 [-2.4, +4.4] #4 |
| minimal_light | 3D 側視 | sole | +10.6 [+0.6, +21.6] #1 | +11.7 [+3.6, +23.5] #1 |
| minimal_light | 3D 3/4 視 | upper | +0.4 [-4.6, +6.9] #2 | -3.4 [-8.2, +4.3] #5 |
| minimal_light | 3D 3/4 視 | vamp | -3.2 [-5.5, -0.1] #4 | -2.4 [-6.3, +1.7] #4 |
| minimal_light | 3D 3/4 視 | toe_box | +6.0 [+3.3, +9.1] #1 | +2.7 [-0.4, +8.3] #1 |
| minimal_light | 3D 3/4 視 | counter | -9.3 [-12.0, -6.8] #6 | +1.4 [-1.8, +5.1] #2 |
| minimal_light | 3D 3/4 視 | eyelet | -1.0 [-2.6, +0.3] #3 | -3.9 [-5.9, -1.5] #6 |
| minimal_light | 3D 3/4 視 | sole | -6.3 [-8.9, -4.4] #5 | -1.5 [-6.9, +8.1] #3 |
| sporty_modern | 3D 側視 | upper | -2.1 [-14.6, +2.9] #6 | +2.3 [-4.5, +12.3] #3 |
| sporty_modern | 3D 側視 | vamp | +10.1 [+6.9, +17.4] #1 | +6.5 [-0.4, +18.1] #2 |
| sporty_modern | 3D 側視 | toe_box | -1.0 [-12.6, +4.3] #5 | +0.8 [-10.1, +7.2] #6 |
| sporty_modern | 3D 側視 | counter | +3.1 [+1.6, +4.4] #3 | +2.1 [+0.4, +5.3] #4 |
| sporty_modern | 3D 側視 | eyelet | +0.2 [-0.5, +1.3] #4 | +0.9 [-0.1, +2.9] #5 |
| sporty_modern | 3D 側視 | sole | +3.6 [-5.1, +9.3] #2 | +15.6 [+8.3, +31.2] #1 |
| sporty_modern | 3D 3/4 視 | upper | +0.4 [-6.9, +5.5] #6 | -0.2 [-6.1, +9.0] #6 |
| sporty_modern | 3D 3/4 視 | vamp | +5.8 [+1.2, +10.3] #3 | +11.7 [+5.4, +27.4] #2 |
| sporty_modern | 3D 3/4 視 | toe_box | +2.3 [-1.8, +5.8] #4 | +0.4 [-9.4, +7.0] #5 |
| sporty_modern | 3D 3/4 視 | counter | +5.8 [+3.4, +9.5] #2 | +10.1 [+6.6, +17.8] #3 |
| sporty_modern | 3D 3/4 視 | eyelet | +1.2 [-0.1, +2.2] #5 | +1.1 [-0.7, +6.1] #4 |
| sporty_modern | 3D 3/4 視 | sole | +12.3 [+8.2, +14.7] #1 | +13.5 [+9.2, +17.7] #1 |

每張圖 6 個部件排序的 Kendall τ：retro_chic 3D 側視 τ = +0.73；retro_chic 3D 3/4 視 τ = +0.60；minimal_light 3D 側視 τ = +0.73；minimal_light 3D 3/4 視 τ = -0.20；sporty_modern 3D 側視 τ = +0.47；sporty_modern 3D 3/4 視 τ = +0.73

## 12. 附屬：attention head（主結果）

| 設計 | 影像 | 部件 | shape L22.H1 | color L22.H11 | texture L23.H12 |
|---|---|---|---|---|---|
| retro_chic | i2d | upper | +0.1 [-0.1, +0.4] | +0.3 [-0.4, +0.7] | +2.9 [+1.8, +3.5] |
| retro_chic | i2d | vamp | +0.3 [+0.2, +0.4] | +0.9 [+0.7, +1.2] | +1.6 [+0.7, +2.2] |
| retro_chic | i2d | toe_box | -0.1 [-0.2, +0.1] | -0.2 [-0.5, +0.2] | +1.1 [+0.7, +1.3] |
| retro_chic | i2d | counter | -0.0 [-0.2, +0.2] | -1.0 [-1.7, -0.6] | +0.3 [+0.1, +0.6] |
| retro_chic | i2d | eyelet | +0.1 [+0.1, +0.2] | +0.4 [+0.2, +0.9] | +0.6 [+0.5, +0.8] |
| retro_chic | i2d | sole | +0.5 [+0.1, +0.7] | -0.7 [-1.1, -0.4] | +0.5 [+0.2, +0.8] |
| retro_chic | r_side | upper | +0.3 [+0.1, +0.6] | -0.5 [-1.2, +0.6] | +1.4 [+0.6, +1.8] |
| retro_chic | r_side | vamp | +0.3 [+0.1, +0.4] | +0.2 [-0.1, +0.7] | +1.8 [+0.9, +2.2] |
| retro_chic | r_side | toe_box | +0.0 [-0.2, +0.1] | -0.5 [-0.8, -0.2] | +0.1 [+0.0, +0.2] |
| retro_chic | r_side | counter | +0.3 [+0.2, +0.5] | +0.4 [+0.1, +0.7] | +0.6 [+0.4, +0.8] |
| retro_chic | r_side | eyelet | +0.1 [+0.0, +0.1] | +0.5 [+0.4, +0.7] | +0.4 [+0.3, +0.6] |
| retro_chic | r_side | sole | -0.0 [-0.2, +0.2] | +0.0 [-0.4, +0.7] | +0.3 [+0.0, +0.6] |
| retro_chic | r_34 | upper | +0.5 [+0.4, +0.9] | -0.2 [-0.8, +0.4] | +2.0 [+0.9, +2.7] |
| retro_chic | r_34 | vamp | +0.7 [+0.6, +0.8] | +0.5 [+0.2, +1.1] | +1.0 [+0.4, +1.4] |
| retro_chic | r_34 | toe_box | -0.2 [-0.6, -0.0] | -0.8 [-1.3, -0.4] | +0.5 [+0.4, +0.6] |
| retro_chic | r_34 | counter | +0.8 [+0.6, +1.3] | -0.4 [-0.6, -0.3] | +0.7 [+0.3, +1.1] |
| retro_chic | r_34 | eyelet | +0.3 [+0.2, +0.4] | +0.1 [-0.1, +0.4] | +0.3 [+0.2, +0.5] |
| retro_chic | r_34 | sole | +0.4 [+0.2, +0.5] | -1.0 [-1.4, -0.8] | +0.1 [-0.1, +0.4] |
| minimal_light | i2d | upper | -0.0 [-0.2, +0.2] | +0.3 [-0.2, +0.8] | +0.1 [-1.0, +0.9] |
| minimal_light | i2d | vamp | +0.1 [+0.1, +0.2] | +0.1 [-0.2, +0.3] | +0.2 [+0.0, +0.4] |
| minimal_light | i2d | toe_box | -0.0 [-0.1, +0.1] | +0.6 [+0.5, +0.9] | -0.3 [-0.5, -0.1] |
| minimal_light | i2d | counter | +0.2 [+0.1, +0.4] | +0.4 [+0.3, +0.5] | -0.5 [-0.7, -0.3] |
| minimal_light | i2d | eyelet | +0.0 [-0.1, +0.2] | +0.1 [+0.0, +0.4] | +0.6 [+0.5, +0.7] |
| minimal_light | i2d | sole | +0.1 [-0.1, +0.5] | +1.3 [+0.8, +2.0] | -0.7 [-1.2, -0.3] |
| minimal_light | r_side | upper | -0.3 [-0.6, -0.1] | -0.5 [-1.2, +0.1] | +0.5 [-0.5, +1.4] |
| minimal_light | r_side | vamp | -0.2 [-0.4, -0.1] | +0.0 [-0.2, +0.1] | -0.1 [-0.1, +0.0] |
| minimal_light | r_side | toe_box | +0.3 [+0.2, +0.3] | +0.5 [+0.3, +0.6] | -0.2 [-0.4, +0.1] |
| minimal_light | r_side | counter | +0.5 [+0.3, +0.8] | +0.2 [+0.1, +0.3] | -0.6 [-1.1, -0.1] |
| minimal_light | r_side | eyelet | -0.1 [-0.2, +0.1] | -0.1 [-0.3, +0.1] | +0.3 [+0.2, +0.4] |
| minimal_light | r_side | sole | +1.1 [+0.9, +1.3] | +0.4 [-0.4, +1.1] | -1.1 [-1.8, -0.7] |
| minimal_light | r_34 | upper | -0.0 [-0.1, +0.1] | +2.9 [+2.4, +4.4] | +0.9 [-0.3, +2.2] |
| minimal_light | r_34 | vamp | +0.2 [+0.1, +0.4] | +0.5 [+0.4, +1.0] | +0.2 [+0.1, +0.5] |
| minimal_light | r_34 | toe_box | -0.3 [-0.3, -0.1] | +2.0 [+1.7, +2.7] | -0.0 [-0.2, +0.1] |
| minimal_light | r_34 | counter | +0.4 [+0.2, +0.5] | +0.2 [-0.2, +0.6] | -0.8 [-1.0, -0.6] |
| minimal_light | r_34 | eyelet | +0.1 [+0.0, +0.2] | +0.6 [+0.5, +0.9] | -0.1 [-0.4, +0.1] |
| minimal_light | r_34 | sole | +0.2 [+0.0, +0.4] | +0.8 [+0.3, +1.4] | -0.6 [-0.9, -0.4] |
| sporty_modern | i2d | upper | +0.0 [-0.1, +0.2] | +0.1 [-0.4, +0.7] | +0.3 [-0.3, +0.7] |
| sporty_modern | i2d | vamp | +0.1 [+0.1, +0.2] | +0.3 [+0.1, +0.5] | +0.2 [+0.1, +0.3] |
| sporty_modern | i2d | toe_box | -0.3 [-0.5, -0.2] | +0.3 [+0.2, +0.5] | -0.2 [-0.5, +0.2] |
| sporty_modern | i2d | counter | -0.1 [-0.2, -0.0] | +0.2 [-0.0, +0.4] | -0.2 [-0.3, +0.2] |
| sporty_modern | i2d | eyelet | +0.0 [-0.0, +0.0] | +0.0 [-0.0, +0.1] | -0.0 [-0.2, +0.0] |
| sporty_modern | i2d | sole | +0.5 [+0.3, +0.8] | +0.2 [-0.1, +0.3] | +0.5 [-0.1, +1.2] |
| sporty_modern | r_side | upper | -0.2 [-0.6, +0.1] | +0.7 [+0.3, +1.6] | +0.5 [+0.1, +0.9] |
| sporty_modern | r_side | vamp | -0.0 [-0.1, +0.0] | +0.8 [+0.6, +1.2] | +0.4 [+0.2, +0.6] |
| sporty_modern | r_side | toe_box | -0.0 [-0.1, +0.0] | +0.4 [+0.3, +0.6] | -0.2 [-0.6, +0.0] |
| sporty_modern | r_side | counter | -0.0 [-0.1, +0.0] | +0.2 [-0.1, +0.5] | -0.4 [-0.8, +0.2] |
| sporty_modern | r_side | eyelet | +0.0 [+0.0, +0.0] | -0.1 [-0.2, -0.1] | -0.0 [-0.1, +0.1] |
| sporty_modern | r_side | sole | +0.6 [+0.3, +1.0] | +0.6 [+0.0, +1.5] | +0.5 [+0.3, +0.6] |
| sporty_modern | r_34 | upper | -0.2 [-0.4, +0.0] | +0.6 [+0.2, +1.4] | +0.9 [+0.5, +1.2] |
| sporty_modern | r_34 | vamp | +0.0 [-0.1, +0.2] | +0.5 [+0.2, +1.0] | +0.2 [-0.0, +0.4] |
| sporty_modern | r_34 | toe_box | -0.3 [-0.5, -0.2] | +0.1 [-0.1, +0.2] | +0.1 [-0.0, +0.4] |
| sporty_modern | r_34 | counter | -0.2 [-0.3, -0.0] | +0.3 [-0.1, +0.8] | -0.1 [-0.3, +0.1] |
| sporty_modern | r_34 | eyelet | -0.1 [-0.2, -0.1] | +0.4 [+0.2, +0.7] | +0.1 [-0.0, +0.4] |
| sporty_modern | r_34 | sole | +1.2 [+0.8, +1.7] | +0.6 [+0.1, +2.0] | +1.1 [+0.6, +1.7] |

## 13. 遮罩面積（polygon）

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

未指派幾乎全是 2D 設計圖上的地面陰影。

## 14. 檔案

- 數值：`bench/cells.csv`（所有變體每格）、`bench/images.csv`（每張圖的分數檢查與 root 機率）、`bench/delta.csv`、`bench/heads.csv`、`bench/summary.csv`、`bench/mask_iou.csv`、`bench/round2_check.json`（第二輪的檢查）
- 分數與 leave-one-out 圖：`<design>/style_<variant>/<image>.npz`、`<image>/loo_*.png`、`all_parts_filled.png`
- Excel 摘要：`ablation_report.xlsx`
- 程式：`KanseiAgents/agents/eval/part_ablation/`：score.py（分數）、bench.py（變體與分析）、bench_report.py（本報告）、bench_all.ps1（一次量完所有變體）
