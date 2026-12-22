# 部件級 Ablation 報告（第四輪：換成 CLIP 認得出的鞋、三雙鞋比較，2026-12-08）

規格：`doc/eval/part_ablation_spec.md`；執行紀錄：`results/part_ablation/RUN_LOG.md`。前幾輪保留在 `round1_point/`（點提示遮罩）、`round2_rtilde/`（分數有誤）、`round3_style/`（同一套分數、舊的 retro / minimal 鞋，CLIP 認不出，見 §1）。

數值單位：R_p、Δ_p、φ_p 都是風格分數的差 **×10⁻³**。R_p > 0 = 拿掉這個部件後 root 風格下降（這個部件帶 root 感）。區間是 5 個模板的 BCa 95% bootstrap（B = 2000，seed 20261207），只描述模板間的差異。**本輪不設任何門檻、不貼判定標籤**，每張圖內另列部件排名（#1 = 拿掉後風格降最多）。

## 0. 解讀

以下是看完第四輪結果後的解讀。分數定義、填補與比較方式都沿用第三輪（重跑前決定，沒有因結果更動）；本輪只換了 retro 與 minimal 兩雙鞋，並加上三雙鞋的並列比較（§4）。不設門檻：下面只描述大小、方向、區間與排名，數值單位 ×10⁻³。

### 0.1 先檢查：CLIP 認不認得、拿掉整雙鞋是否下降

- **retro_colorful**：三張圖都被判成 retro（0.60 / 0.52 / 0.40，隨機猜是 0.20）。第三輪的 retro_chic 3/4 視被判成 sporty，這個問題已解決。
- **minimal_streamlined**（新生成）：2D 0.80、3D 側視 0.46，都判成 minimal；**3D 3/4 視仍認不出**（minimal 0.22，sporty 0.29、fashionable 0.28，三者接近隨機）。現有 26 雙 minimal 在 3/4 視也都認不出，看來是 CLIP 對 3/4 視 minimal 的限制，不再花錢重生。**minimal 的 3/4 視結果只當參考**。
- **sporty**：三張都認得出（0.67 / 0.70 / 0.78）。
- 主結果九張圖，六個部件全拿掉後風格分數都下降（retro +62 到 +79、minimal +8 到 +52、sporty +32 到 +54）。下降幅度都比原圖分數大（÷ 原圖：retro 161%、minimal 126%、sporty 209%）：全拿掉後的填補圖比「一般的鞋」更不像該 root。

### 0.2 三雙鞋比較：哪些部件對自己的風格影響多大（§4）

用 Shapley φ（六個部件一起帶來的風格，公平分給每個部件）、三張圖平均。佔比 = φ ÷ 這雙鞋六部件全拿掉的下降。

| 部件 | retro_colorful | minimal_streamlined | sporty_modern |
|---|---|---|---|
| upper | **16.0**（24%）#2 | 2.1（7%）#3 | 3.7（9%）#4 |
| vamp | 6.5（10%）#5 | 5.3（17%）#2 | **9.0**（21%）#2 |
| toe_box | **7.5**（11%）#4 | 1.8（6%）#5 | 1.3（3%）#6 |
| counter | **11.9**（18%）#3 | 2.0（6%）#4 | 6.8（16%）#3 |
| eyelet | 2.7（4%）#6 | —（沒有這個部件） | 2.2（5%）#5 |
| sole | **23.3**（34%）#1 | 19.7（64%）#1 | 20.2（47%）#1 |
| 六部件合計 | 68.0 | 30.9 | 43.3 |

- **整體最依賴部件的是 retro**：六部件合計 68，是 sporty（43）的 1.6 倍、minimal（31）的 2.2 倍。而且 retro 的部件在所有變體（polygon、point、mean、blur、white、Workbench）幾乎都是正的：upper、vamp、toe_box、counter、sole 各 17 格全正，eyelet 17 格中 14 格正。每個部件都帶 retro 感。
- **鞋底在三雙鞋裡都是第一名，而且絕對大小差不多**（retro 23、minimal 20、sporty 20；兩兩相減的區間都包含 0）。差別在佔比：minimal 的風格有 64% 落在鞋底（其他部件都很小），sporty 47%，retro 只有 34%（其他部件也分走很多）。鞋底面積也最大（minimal 三張平均約 35%），面積與影響不能完全分開，見 0.4。
- **upper、counter、toe_box 是 retro 特有的**：retro 減另外兩雙的差，upper +12 到 +14、counter +5 到 +10、toe_box +6，區間都不含 0；換方法（point、mean、blur、white）retro 的 upper 與 counter 仍是三雙中最大。對應的是 retro_colorful 的紅白 S/Z 飾條鞋身、紅色後跟領口與海軍藍麂皮鞋頭。
- **vamp 是 sporty 相對最依賴的部件**（9.0，比 minimal 多 3.7 [1.0, 6.3]、比 retro 多 2.5 [0.2, 4.9]），在 sporty 鞋內排第二。但換方法後不穩定（point、mean、blur、white 下最大的都不是 sporty），只能當方向參考。
- **minimal 除了鞋底，單獨拿掉任何一個部件反而更 minimal**（3D 側視：upper −5.8、toe_box −5.9、counter −7.3，區間不含 0）：拿掉＝更簡化。但 Shapley 值仍是小正值（2 左右），表示這些部件和其他部件一起時還是撐著「這是一雙 minimal 鞋」，只是貢獻很小。minimal 的風格幾乎全由鞋底（白色平底杯底）與整體外形帶來。

### 0.3 每雙鞋內部（§5–§7）

- **retro**：依 φ，sole > upper > counter 在三張圖都一樣（依單獨拿掉的 R，3/4 視 counter 升到第二）。upper 與 counter 轉 3D 後減弱（Δ = +5.0、+7.9，區間不含 0），eyelet 在 3D 反而更強（−3.4）。
- **minimal**：2D 的 sole φ 31.8 最大；3D 側視依 R 排名 vamp 第一、sole 第二（依 φ 則 sole 16.9 > vamp 8.0）。toe_box、counter、upper 轉 3D 後 minimal 感減弱（Δ +4 到 +9）。
- **sporty**：sole 三張都是 φ 第一；vamp、counter 在 3D 比 2D 更帶 sporty 感（Δ −7.7、−5.2），sole 轉 3D 後減弱（+8.9）。

### 0.4 限制

- **鞋底效果混著面積與外形**：拿掉鞋底後整個鞋的輪廓都變了，CLIP 看到的不只是鞋底的顏色材質。三雙鞋鞋底的 φ 都在 20 左右，不能直接讀成「鞋底設計很重要」。
- **minimal 只有 5 個部件**（無鞋帶 slip-on），佔比的分母不同；它的 3/4 視 CLIP 認不出。
- **構圖會影響 CLIP**：留白越多越偏 minimal、越不偏 sporty。本輪維持原構圖（與設計圖相同），沒有替 CLIP 調構圖。
- **遮罩是 Claude 依縫線畫的**；minimal 全白鞋的縫線很淡，upper / vamp 的分界是依鞋舌鬆緊帶位置估的。規格的 PerSAM 遮罩在 minimal 上幾乎全部失敗（與主結果 ρ = 0.14），不採用。
- 區間只反映 5 個模板之間的差異，不是對「其他鞋」的推論；三雙鞋各只有一雙。

## 1. 為什麼換鞋（第四輪）

第三輪（`round3_style/`）已把分數改成「root 句 − 去掉 root 字的句子」並拿掉門檻與隨機對照（第二輪的錯誤見 `round2_rtilde/` 與 `round3_style/REPORT.md` §1）。但第三輪的原圖檢查顯示 CLIP 認不出其中兩雙鞋的 root：

| 第三輪的設計 | root | 影像 | 自己 root 的機率（5 選 1） | CLIP 判成 |
|---|---|---|---|---|
| retro_chic_20261117-183857 | retro | 2D 設計圖 | 0.33 | retro |
| retro_chic_20261117-183857 | retro | 3D 側視 | 0.30 | retro |
| retro_chic_20261117-183857 | retro | 3D 3/4 視 | 0.19 | sporty |
| minimal_light_20261106-120358 | minimal | 2D 設計圖 | 0.20 | sporty |
| minimal_light_20261106-120358 | minimal | 3D 側視 | 0.28 | sporty |
| minimal_light_20261106-120358 | minimal | 3D 3/4 視 | 0.14 | sporty |
| sporty_modern_20261106-145218 | sporty | 2D 設計圖 | 0.67 | sporty |
| sporty_modern_20261106-145218 | sporty | 3D 側視 | 0.70 | sporty |
| sporty_modern_20261106-145218 | sporty | 3D 3/4 視 | 0.78 | sporty |

Sky 的決定（2026-12-08）：認錯的鞋不留著讓 CLIP 繼續錯下去，改用 CLIP 認得出的鞋。
- **retro**：換成既有的 `design_retro_colorful_20261105-233348`（三張圖在各種構圖下都被判成 retro，有 3D 模型與部件圖）。
- **minimal**：既有 26 雙 minimal 沒有一雙三張圖都被認出，所以在 UI 重新生成一雙 `design_minimal_streamlined_20261208-181344`（Your take 選 CLIP 判 minimal 機率 ≥ 0.6 的參考鞋、排除兩雙針織鞋；feature 選 CLIP 最像 minimal 的 streamlined）。這雙是無鞋帶的 slip-on，**沒有 eyelet**，所以 minimal 只有 5 個部件。
- **sporty**：不變（`design_sporty_modern_20261106-145218`）。
- 構圖不變（鞋佔畫面 90–99%）：測試顯示留白越多 CLIP 越偏 minimal、越不偏 sporty，改構圖等於替 CLIP 調答案。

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
- 對齊 IoU（CP3）：retro_colorful 0.955、minimal_streamlined 0.953、sporty_modern 0.942。
- Benchmark（每組只改一個設定）：遮罩 point / persam；填補 mean / blur / white；渲染 Workbench。

## 3. 分數檢查：CLIP 認不認得原鞋、拿掉整雙鞋時風格是否下降

| 設計 | root | 影像 | 原圖風格分數 | 自己 root 的機率（5 選 1） | CLIP 認得出 | 六部件全拿掉的下降 [CI] |
|---|---|---|---|---|---|---|
| retro_colorful | retro | 2D 設計圖 | +51.2 | 0.60 | 是 | +78.8 [+57.7, +130.4] |
| retro_colorful | retro | 3D 側視 | +42.6 | 0.52 | 是 | +62.4 [+49.0, +87.8] |
| retro_colorful | retro | 3D 3/4 視 | +32.6 | 0.40 | 是 | +62.7 [+43.9, +84.8] |
| minimal_streamlined | minimal | 2D 設計圖 | +44.1 | 0.80 | 是 | +52.0 [+33.2, +74.8] |
| minimal_streamlined | minimal | 3D 側視 | +20.3 | 0.46 | 是 | +32.3 [+17.5, +47.0] |
| minimal_streamlined | minimal | 3D 3/4 視 | +9.2 | 0.22 | 否（判成 sporty） | +8.4 [-6.2, +23.0] |
| sporty_modern | sporty | 2D 設計圖 | +21.2 | 0.67 | 是 | +32.4 [+19.4, +56.6] |
| sporty_modern | sporty | 3D 側視 | +16.1 | 0.70 | 是 | +43.7 [+31.4, +56.0] |
| sporty_modern | sporty | 3D 3/4 視 | +24.8 | 0.78 | 是 | +53.7 [+37.4, +70.8] |

機率隨機猜是 0.20。CLIP 認不出 root 的圖，部件結果只當參考。

## 4. 三雙鞋比較：哪些部件對自己的風格影響多大（主要答案）

每雙鞋用自己的 root 句量（retro 鞋量 retro 感、minimal 鞋量 minimal 感……），三張圖（2D、3D 側視、3D 3/4 視）平均；φ_p = Shapley 值（六個部件一起帶來的風格，公平分給每個部件），R_p = 只拿掉這個部件時的下降；佔比 = φ_p ÷ 這雙鞋六個部件全部拿掉的下降（六個部件的佔比加起來 = 100%）。單位 ×10⁻³，括號是模板 BCa 95% 區間。

**整雙鞋**：

| 設計 | root | 原圖風格分數（三張平均） | 六部件全拿掉的下降 | 下降 ÷ 原圖分數 |
|---|---|---|---|---|
| retro_colorful | retro | +42.1 [+29.7, +51.9] | +68.0 [+50.8, +95.8] | 161% [134%, 193%] |
| minimal_streamlined | minimal | +24.5 [+18.7, +30.6] | +30.9 [+15.1, +47.7] | 126% [69%, 210%] |
| sporty_modern | sporty | +20.7 [+13.9, +26.7] | +43.3 [+30.3, +59.9] | 209% [164%, 273%] |

「下降 ÷ 原圖分數」接近或超過 100%：這雙鞋的 root 感幾乎全由六個部件帶來（拿掉後連鞋子的外形都不剩 root 感）。

**部件 × 鞋（φ_p，主結果）**：每格 = φ_p [CI]；佔比；在這雙鞋內的排名；部件面積佔鞋（三張圖平均，供對照：面積大不等於影響大）。

| 部件 | retro_colorful（retro） | minimal_streamlined（minimal） | sporty_modern（sporty） |
|---|---|---|---|
| upper | +16.0 [+11.1, +21.6]；24%；#2；面積 24% | +2.1 [+0.6, +4.5]；7%；#3；面積 13% | +3.7 [-2.8, +8.7]；9%；#4；面積 26% |
| vamp | +6.5 [+4.4, +9.4]；10%；#5；面積 17% | +5.3 [+2.5, +12.7]；17%；#2；面積 34% | +9.0 [+6.3, +13.1]；21%；#2；面積 10% |
| toe_box | +7.5 [+2.8, +11.4]；11%；#4；面積 16% | +1.8 [-0.2, +5.0]；6%；#5；面積 7% | +1.3 [-1.8, +4.2]；3%；#6；面積 4% |
| counter | +11.9 [+8.3, +18.7]；18%；#3；面積 14% | +2.0 [-1.3, +5.3]；6%；#4；面積 12% | +6.8 [+4.3, +9.7]；16%；#3；面積 9% |
| eyelet | +2.7 [+1.1, +4.3]；4%；#6；面積 9% | —（沒有這個部件） | +2.2 [+0.6, +4.1]；5%；#5；面積 4% |
| sole | +23.3 [+17.6, +29.4]；34%；#1；面積 15% | +19.7 [+11.5, +28.7]；64%；#1；面積 35% | +20.2 [+15.4, +26.4]；47%；#1；面積 39% |

**同一個部件，哪雙鞋最依賴它**（φ_p 由大到小；括號是佔比）：

| 部件 | φ_p 由大到小 |
|---|---|
| upper | retro_colorful +16.0（24%） > sporty_modern +3.7（9%） > minimal_streamlined +2.1（7%） |
| vamp | sporty_modern +9.0（21%） > retro_colorful +6.5（10%） > minimal_streamlined +5.3（17%） |
| toe_box | retro_colorful +7.5（11%） > minimal_streamlined +1.8（6%） > sporty_modern +1.3（3%） |
| counter | retro_colorful +11.9（18%） > sporty_modern +6.8（16%） > minimal_streamlined +2.0（6%） |
| eyelet | retro_colorful +2.7（4%） > sporty_modern +2.2（5%） |
| sole | retro_colorful +23.3（34%） > sporty_modern +20.2（47%） > minimal_streamlined +19.7（64%） |

**兩雙鞋相減**（同一個部件，φ_p(A) − φ_p(B)，模板配對）：

| 部件 | A − B | 差 [CI] |
|---|---|---|
| upper | retro_colorful − minimal_streamlined | +13.9 [+9.7, +19.4] |
| upper | retro_colorful − sporty_modern | +12.2 [+10.3, +14.4] |
| upper | minimal_streamlined − sporty_modern | -1.6 [-5.8, +5.2] |
| vamp | retro_colorful − minimal_streamlined | +1.2 [-1.5, +4.0] |
| vamp | retro_colorful − sporty_modern | -2.5 [-4.9, -0.2] |
| vamp | minimal_streamlined − sporty_modern | -3.7 [-6.3, -1.0] |
| toe_box | retro_colorful − minimal_streamlined | +5.7 [+2.9, +9.1] |
| toe_box | retro_colorful − sporty_modern | +6.3 [+2.3, +12.1] |
| toe_box | minimal_streamlined − sporty_modern | +0.6 [-3.0, +7.1] |
| counter | retro_colorful − minimal_streamlined | +10.0 [+6.2, +12.7] |
| counter | retro_colorful − sporty_modern | +5.1 [+3.2, +9.8] |
| counter | minimal_streamlined − sporty_modern | -4.9 [-7.2, -2.6] |
| eyelet | retro_colorful − sporty_modern | +0.5 [-0.9, +1.7] |
| sole | retro_colorful − minimal_streamlined | +3.6 [-1.9, +8.7] |
| sole | retro_colorful − sporty_modern | +3.1 [-0.4, +6.5] |
| sole | minimal_streamlined − sporty_modern | -0.6 [-8.3, +9.4] |

**換方法還是同一雙鞋最依賴嗎**（每個變體下，各部件 φ_p 最大的鞋）：

| 部件 | polygon | point | persam | mean | blur | white |
|---|---|---|---|---|---|---|
| upper | retro_colorful | retro_colorful | retro_colorful | retro_colorful | retro_colorful | retro_colorful |
| vamp | sporty_modern | retro_colorful | minimal_streamlined | retro_colorful | retro_colorful | retro_colorful |
| toe_box | retro_colorful | retro_colorful | retro_colorful | minimal_streamlined | retro_colorful | retro_colorful |
| counter | retro_colorful | retro_colorful | retro_colorful | retro_colorful | retro_colorful | retro_colorful |
| eyelet | retro_colorful | sporty_modern | retro_colorful | retro_colorful | retro_colorful | retro_colorful |
| sole | retro_colorful | retro_colorful | sporty_modern | retro_colorful | retro_colorful | retro_colorful |

各變體的完整數值在 `bench/across.csv`；兩兩相減在 `bench/across_pairs.csv`。

## 5. 表 A：側視（主結果）

| 設計 | root | 部件 | 面積 2D / 3D | R_p 2D [CI] 排名 | R_p 3D 側視 [CI] 排名 | Δ_p = 2D − 3D [CI] | φ_p 2D | φ_p 3D |
|---|---|---|---|---|---|---|---|---|
| retro_colorful | retro | upper | 29.6% / 26.9% | +30.3 [+22.3, +38.9] #2 | +25.4 [+19.3, +32.1] #2 | +5.0 [+2.9, +7.4] | +19.6 | +12.4 |
| retro_colorful | retro | vamp | 14.6% / 16.0% | +9.6 [+6.4, +13.6] #4 | +10.3 [+4.9, +14.3] #4 | -0.7 [-2.9, +1.5] | +7.7 | +4.5 |
| retro_colorful | retro | toe_box | 10.6% / 13.1% | +5.7 [-0.9, +11.9] #5 | +6.2 [+2.0, +10.3] #6 | -0.6 [-2.9, +2.5] | +7.3 | +7.1 |
| retro_colorful | retro | counter | 16.1% / 14.7% | +20.6 [+16.5, +27.2] #3 | +12.7 [+7.4, +22.0] #3 | +7.9 [+4.9, +13.7] | +12.4 | +10.7 |
| retro_colorful | retro | eyelet | 7.6% / 7.8% | +5.4 [+3.1, +10.7] #6 | +8.8 [+3.8, +12.6] #5 | -3.4 [-4.9, -0.7] | +4.4 | +3.6 |
| retro_colorful | retro | sole | 17.8% / 16.8% | +34.0 [+27.1, +47.0] #1 | +33.3 [+27.5, +39.4] #1 | +0.7 [-2.5, +8.2] | +27.4 | +24.0 |
| minimal_streamlined | minimal | upper | 15.3% / 10.3% | -1.9 [-4.3, -0.1] #5 | -5.8 [-7.8, -3.8] #3 | +3.9 [+1.3, +5.4] | +5.9 | +3.6 |
| minimal_streamlined | minimal | vamp | 30.0% / 35.4% | +0.4 [-3.0, +6.2] #4 | +3.0 [-1.7, +12.0] #1 | -2.6 [-7.6, -0.3] | +8.6 | +8.0 |
| minimal_streamlined | minimal | toe_box | 4.8% / 4.6% | +1.8 [+0.7, +3.4] #2 | -5.9 [-7.4, -4.8] #4 | +7.7 [+5.6, +8.8] | +2.9 | +1.9 |
| minimal_streamlined | minimal | counter | 9.9% / 12.8% | +1.4 [-1.6, +4.6] #3 | -7.3 [-11.1, -4.4] #5 | +8.7 [+4.0, +15.4] | +2.8 | +2.0 |
| minimal_streamlined | minimal | eyelet | 0.0% / 0.0% | — — | — — | — | — | — |
| minimal_streamlined | minimal | sole | 39.5% / 36.9% | +8.4 [-2.5, +20.9] #1 | +0.1 [-2.2, +3.2] #2 | +8.3 [-1.5, +19.9] | +31.8 | +16.9 |
| sporty_modern | sporty | upper | 25.9% / 25.1% | -4.6 [-15.2, -0.3] #6 | -2.1 [-12.6, +2.9] #6 | -2.5 [-7.8, -0.6] | +1.6 | +4.6 |
| sporty_modern | sporty | vamp | 9.3% / 9.4% | +2.4 [-0.2, +6.9] #2 | +10.1 [+7.0, +15.9] #1 | -7.7 [-9.9, -5.4] | +5.8 | +11.7 |
| sporty_modern | sporty | toe_box | 4.3% / 4.5% | -4.2 [-14.7, +3.2] #5 | -1.0 [-12.2, +4.7] #5 | -3.1 [-5.2, -0.3] | -0.0 | +0.7 |
| sporty_modern | sporty | counter | 7.3% / 8.4% | -2.0 [-8.1, +2.0] #4 | +3.1 [+1.8, +4.4] #3 | -5.2 [-10.1, -1.5] | +1.7 | +7.8 |
| sporty_modern | sporty | eyelet | 4.0% / 4.2% | +0.2 [-0.7, +1.5] #3 | +0.2 [-0.5, +1.2] #4 | -0.0 [-1.0, +2.6] | +0.6 | +2.2 |
| sporty_modern | sporty | sole | 40.1% / 43.9% | +12.4 [+7.7, +23.3] #1 | +3.6 [-5.1, +9.5] #2 | +8.9 [+2.5, +15.3] | +22.8 | +16.7 |

Δ_p > 0：這個部件在 2D 比在 3D 更帶 root 感（轉 3D 後減弱）；< 0：3D 更強。

## 6. 表 B：3/4 視（只有 3D）

| 設計 | root | 部件 | 面積 | R_p [CI] 排名 | φ_p |
|---|---|---|---|---|---|
| retro_colorful | retro | upper | 16.9% | +12.6 [+7.5, +17.7] #4 | +15.9 |
| retro_colorful | retro | vamp | 19.2% | +14.0 [+8.8, +26.4] #3 | +7.3 |
| retro_colorful | retro | toe_box | 23.6% | +5.0 [+2.0, +8.0] #6 | +8.2 |
| retro_colorful | retro | counter | 12.0% | +17.6 [+12.7, +27.7] #2 | +12.7 |
| retro_colorful | retro | eyelet | 11.6% | +5.9 [+3.8, +9.1] #5 | +0.2 |
| retro_colorful | retro | sole | 9.6% | +21.5 [+16.6, +29.0] #1 | +18.4 |
| minimal_streamlined | minimal | upper | 12.9% | -4.3 [-5.9, -2.6] #2 | -3.2 |
| minimal_streamlined | minimal | vamp | 35.1% | -5.2 [-8.2, -1.1] #4 | -0.6 |
| minimal_streamlined | minimal | toe_box | 10.6% | -4.9 [-6.6, -3.4] #3 | +0.7 |
| minimal_streamlined | minimal | counter | 12.3% | -10.7 [-14.1, -5.7] #5 | +1.2 |
| minimal_streamlined | minimal | eyelet | 0.0% | — — | — |
| minimal_streamlined | minimal | sole | 29.0% | -1.3 [-4.7, +3.9] #1 | +10.3 |
| sporty_modern | sporty | upper | 26.8% | +0.4 [-7.2, +5.5] #6 | +5.0 |
| sporty_modern | sporty | vamp | 12.7% | +5.8 [+1.2, +10.9] #3 | +9.6 |
| sporty_modern | sporty | toe_box | 4.5% | +2.3 [-2.5, +5.7] #4 | +3.1 |
| sporty_modern | sporty | counter | 10.8% | +5.8 [+3.4, +9.5] #2 | +11.0 |
| sporty_modern | sporty | eyelet | 4.3% | +1.2 [-0.1, +2.3] #5 | +3.7 |
| sporty_modern | sporty | sole | 32.1% | +12.3 [+7.5, +14.7] #1 | +21.2 |

## 7. 每張圖的部件排序（主結果）

| 設計 | 影像 | 拿掉後風格下降，由大到小 |
|---|---|---|
| retro_colorful | 2D 設計圖 | sole +34.0 > upper +30.3 > counter +20.6 > vamp +9.6 > toe_box +5.7 > eyelet +5.4 |
| retro_colorful | 3D 側視 | sole +33.3 > upper +25.4 > counter +12.7 > vamp +10.3 > eyelet +8.8 > toe_box +6.2 |
| retro_colorful | 3D 3/4 視 | sole +21.5 > counter +17.6 > vamp +14.0 > upper +12.6 > eyelet +5.9 > toe_box +5.0 |
| minimal_streamlined | 2D 設計圖 | sole +8.4 > toe_box +1.8 > counter +1.4 > vamp +0.4 > upper -1.9 |
| minimal_streamlined | 3D 側視 | vamp +3.0 > sole +0.1 > upper -5.8 > toe_box -5.9 > counter -7.3 |
| minimal_streamlined | 3D 3/4 視 | sole -1.3 > upper -4.3 > toe_box -4.9 > vamp -5.2 > counter -10.7 |
| sporty_modern | 2D 設計圖 | sole +12.4 > vamp +2.4 > eyelet +0.2 > counter -2.0 > toe_box -4.2 > upper -4.6 |
| sporty_modern | 3D 側視 | vamp +10.1 > sole +3.6 > counter +3.1 > eyelet +0.2 > toe_box -1.0 > upper -2.1 |
| sporty_modern | 3D 3/4 視 | sole +12.3 > counter +5.8 > vamp +5.8 > toe_box +2.3 > eyelet +1.2 > upper +0.4 |

leave-one-out 總圖：`<design>/style_polygon/loo_sheet_<image>.png`。

## 8. Benchmark 總表（每個變體 vs 主結果）

ρ / r = 同一格 R_p 的 Spearman / Pearson 相關；正負號一致 = 兩者 R_p 同號的比例；τ = 每張圖 6 個部件排序的 Kendall τ 平均；第一名一致 = 每張圖拿掉後下降最多的部件相同的比例；尺度比 = |R_p| 中位數（變體 / 主結果）。

| 變體 | 改了什麼 | 格數 | ρ | r | 正負號一致 | τ | 第一名一致 | 尺度比 |
|---|---|---|---|---|---|---|---|---|
| point | 遮罩：點提示（第一輪） | 51 | 0.64 | 0.73 | 75% | 0.46 | 67% | 0.54 |
| persam | 遮罩：規格 PerSAM→Grounded SAM | 47 | 0.14 | 0.07 | 74% | 0.01 | 11% | 0.47 |
| mean | 填補：周圍平均色 | 51 | 0.82 | 0.77 | 78% | 0.47 | 33% | 1.04 |
| blur | 填補：高斯模糊 | 51 | 0.82 | 0.85 | 80% | 0.43 | 44% | 0.90 |
| white | 填補：白色 | 51 | 0.79 | 0.83 | 82% | 0.41 | 33% | 1.06 |
| wb | 渲染：Workbench | 34 | 0.74 | 0.80 | 76% | 0.63 | 50% | 1.15 |

## 9. 各變體的方向（每格 R_p 的正負）

比較 polygon、point、mean、blur、white，3D 影像再加 wb（persam 遮罩大多失敗，不列）。

| 設計 | 影像 | 部件 | R_p > 0 的變體數 | R_p 範圍 | 各變體 R_p |
|---|---|---|---|---|---|
| retro_colorful | i2d | upper | 5 / 5 | +5.7 ~ +30.6 | polygon +30.3、point +5.7、mean +17.4、blur +30.6、white +20.6 |
| retro_colorful | i2d | vamp | 5 / 5 | +0.7 ~ +9.6 | polygon +9.6、point +6.1、mean +0.7、blur +7.3、white +5.5 |
| retro_colorful | i2d | toe_box | 5 / 5 | +5.7 ~ +11.2 | polygon +5.7、point +9.3、mean +10.0、blur +11.2、white +11.0 |
| retro_colorful | i2d | counter | 5 / 5 | +4.3 ~ +20.6 | polygon +20.6、point +20.1、mean +4.3、blur +14.0、white +6.7 |
| retro_colorful | i2d | eyelet | 4 / 5 | -0.3 ~ +16.0 | polygon +5.4、point -0.3、mean +10.0、blur +16.0、white +6.0 |
| retro_colorful | i2d | sole | 5 / 5 | +13.4 ~ +34.0 | polygon +34.0、point +26.3、mean +13.4、blur +25.3、white +24.9 |
| retro_colorful | r_side | upper | 6 / 6 | +3.9 ~ +25.5 | polygon +25.4、point +3.9、mean +19.5、blur +24.4、white +17.0、wb +25.5 |
| retro_colorful | r_side | vamp | 6 / 6 | +3.2 ~ +16.5 | polygon +10.3、point +3.2、mean +9.7、blur +16.5、white +12.9、wb +11.8 |
| retro_colorful | r_side | toe_box | 6 / 6 | +3.0 ~ +12.4 | polygon +6.2、point +3.0、mean +8.3、blur +12.4、white +8.7、wb +6.6 |
| retro_colorful | r_side | counter | 6 / 6 | +9.9 ~ +21.1 | polygon +12.7、point +21.1、mean +9.9、blur +10.0、white +13.7、wb +15.0 |
| retro_colorful | r_side | eyelet | 5 / 6 | -1.2 ~ +9.0 | polygon +8.8、point -1.2、mean +5.8、blur +6.0、white +9.0、wb +7.0 |
| retro_colorful | r_side | sole | 6 / 6 | +14.9 ~ +33.3 | polygon +33.3、point +23.1、mean +14.9、blur +28.6、white +23.8、wb +26.0 |
| retro_colorful | r_34 | upper | 6 / 6 | +2.9 ~ +25.3 | polygon +12.6、point +2.9、mean +16.8、blur +25.3、white +17.6、wb +11.1 |
| retro_colorful | r_34 | vamp | 6 / 6 | +3.1 ~ +18.4 | polygon +14.0、point +3.1、mean +17.2、blur +10.5、white +18.4、wb +11.0 |
| retro_colorful | r_34 | toe_box | 6 / 6 | +3.3 ~ +9.7 | polygon +5.0、point +6.6、mean +3.3、blur +4.8、white +9.7、wb +5.3 |
| retro_colorful | r_34 | counter | 6 / 6 | +5.0 ~ +17.6 | polygon +17.6、point +8.2、mean +15.2、blur +5.0、white +7.3、wb +15.8 |
| retro_colorful | r_34 | eyelet | 5 / 6 | -2.3 ~ +5.9 | polygon +5.9、point -2.3、mean +1.7、blur +3.8、white +3.0、wb +5.1 |
| retro_colorful | r_34 | sole | 6 / 6 | +13.9 ~ +26.5 | polygon +21.5、point +14.0、mean +13.9、blur +24.2、white +26.5、wb +14.9 |
| minimal_streamlined | i2d | upper | 4 / 5 | -1.9 ~ +3.5 | polygon -1.9、point +1.1、mean +0.9、blur +3.5、white +2.9 |
| minimal_streamlined | i2d | vamp | 5 / 5 | +0.4 ~ +7.2 | polygon +0.4、point +7.2、mean +1.0、blur +2.3、white +7.0 |
| minimal_streamlined | i2d | toe_box | 5 / 5 | +1.8 ~ +10.0 | polygon +1.8、point +4.0、mean +9.0、blur +6.0、white +10.0 |
| minimal_streamlined | i2d | counter | 4 / 5 | -4.4 ~ +8.6 | polygon +1.4、point -4.4、mean +2.4、blur +3.0、white +8.6 |
| minimal_streamlined | i2d | eyelet | 1 / 1 | +4.1 ~ +4.1 | point +4.1 |
| minimal_streamlined | i2d | sole | 5 / 5 | +5.0 ~ +20.2 | polygon +8.4、point +5.0、mean +20.2、blur +12.9、white +5.3 |
| minimal_streamlined | r_side | upper | 3 / 6 | -5.8 ~ +6.5 | polygon -5.8、point -2.0、mean +1.9、blur +5.1、white -1.0、wb +6.5 |
| minimal_streamlined | r_side | vamp | 4 / 6 | -1.8 ~ +6.7 | polygon +3.0、point +4.0、mean -1.8、blur +3.4、white -1.4、wb +6.7 |
| minimal_streamlined | r_side | toe_box | 3 / 6 | -5.9 ~ +4.2 | polygon -5.9、point +1.6、mean +1.8、blur +4.2、white -3.2、wb -4.3 |
| minimal_streamlined | r_side | counter | 2 / 6 | -7.3 ~ +3.0 | polygon -7.3、point -4.3、mean -3.8、blur -1.0、white +0.6、wb +3.0 |
| minimal_streamlined | r_side | eyelet | 1 / 1 | +7.3 ~ +7.3 | point +7.3 |
| minimal_streamlined | r_side | sole | 5 / 6 | -0.6 ~ +18.3 | polygon +0.1、point +12.3、mean -0.6、blur +8.9、white +2.0、wb +18.3 |
| minimal_streamlined | r_34 | upper | 2 / 6 | -4.3 ~ +4.4 | polygon -4.3、point -0.6、mean +0.6、blur -0.4、white -2.8、wb +4.4 |
| minimal_streamlined | r_34 | vamp | 1 / 6 | -8.8 ~ +5.3 | polygon -5.2、point -2.6、mean -8.8、blur -5.1、white -5.8、wb +5.3 |
| minimal_streamlined | r_34 | toe_box | 2 / 6 | -7.0 ~ +0.6 | polygon -4.9、point -4.3、mean +0.1、blur +0.6、white -1.6、wb -7.0 |
| minimal_streamlined | r_34 | counter | 0 / 6 | -10.7 ~ -4.2 | polygon -10.7、point -4.9、mean -5.1、blur -4.4、white -7.9、wb -4.2 |
| minimal_streamlined | r_34 | eyelet | 1 / 1 | +8.5 ~ +8.5 | point +8.5 |
| minimal_streamlined | r_34 | sole | 1 / 6 | -10.6 ~ +9.8 | polygon -1.3、point -0.5、mean -6.2、blur -10.6、white -5.1、wb +9.8 |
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

## 10. Benchmark 1：遮罩方法

疊圖：`bench/masks_polygon_sheet.png`（主）、`bench/masks_point_sheet.png`、`bench/masks_persam_sheet.png`。

與 polygon 的 IoU（每部件三張圖平均）：

| 設計 | 方法 | upper | vamp | toe_box | counter | eyelet | sole | 平均 |
|---|---|---|---|---|---|---|---|---|
| retro_colorful | point | 0.24 | 0.02 | 0.57 | 0.29 | 0.11 | 0.29 | 0.25 |
| retro_colorful | persam | 0.00 | 0.00 | 0.00 | 0.00 | 0.46 | 0.00 | 0.08 |
| minimal_streamlined | point | 0.11 | 0.22 | 0.58 | 0.48 | 0.00 | 0.87 | 0.38 |
| minimal_streamlined | persam | 0.01 | 0.03 | 0.00 | 0.00 | 0.00 | 0.82 | 0.14 |
| sporty_modern | point | 0.09 | 0.41 | 0.43 | 0.25 | 0.19 | 0.89 | 0.38 |
| sporty_modern | persam | 0.00 | 0.00 | 0.00 | 0.00 | 0.12 | 0.00 | 0.02 |

規格 PerSAM 遮罩的方法與面積：

| 設計 | 影像 | upper | vamp | toe_box | counter | eyelet | sole | 未指派 |
|---|---|---|---|---|---|---|---|---|
| retro_colorful | i2d | PerSAM 8% | none 0% | GSAM 14% | GSAM 2% | GSAM 10% | none 0% | 65% |
| retro_colorful | r_side | PerSAM 11% | none 0% | GSAM 3% | GSAM 14% | PerSAM 16% | PerSAM 0% | 57% |
| retro_colorful | r_34 | PerSAM 0% | PerSAM 15% | PerSAM 0% | PerSAM 0% | GSAM 10% | PerSAM 0% | 74% |
| minimal_streamlined | i2d | GSAM 0% | GSAM 0% | GSAM 3% | GSAM 0% | GSAM 0% | GSAM 39% | 57% |
| minimal_streamlined | r_side | GSAM 9% | GSAM 3% | GSAM 10% | GSAM 0% | GSAM 0% | PerSAM 26% | 52% |
| minimal_streamlined | r_34 | GSAM 0% | GSAM 1% | GSAM 0% | GSAM 0% | GSAM 14% | PerSAM 29% | 55% |
| sporty_modern | i2d | GSAM 2% | none 0% | GSAM 2% | GSAM 40% | GSAM 2% | PerSAM 0% | 54% |
| sporty_modern | r_side | PerSAM 0% | PerSAM 0% | PerSAM 0% | PerSAM 0% | PerSAM 42% | PerSAM 0% | 58% |
| sporty_modern | r_34 | PerSAM 0% | PerSAM 0% | PerSAM 31% | PerSAM 0% | PerSAM 2% | PerSAM 0% | 68% |

| 設計 | 影像 | 部件 | polygon R_p 排名 | point R_p 排名 | persam R_p 排名 |
|---|---|---|---|---|---|
| retro_colorful | i2d | upper | +30.3 #2（30%） | +5.7 #5（7%） | +5.6 #2（8%） |
| retro_colorful | i2d | vamp | +9.6 #4（15%） | +6.1 #4（5%） | —（0%） |
| retro_colorful | i2d | toe_box | +5.7 #5（11%） | +9.3 #3（9%） | +4.4 #3（14%） |
| retro_colorful | i2d | counter | +20.6 #3（16%） | +20.1 #2（20%） | +3.6 #4（2%） |
| retro_colorful | i2d | eyelet | +5.4 #6（8%） | -0.3 #6（1%） | +9.5 #1（10%） |
| retro_colorful | i2d | sole | +34.0 #1（18%） | +26.3 #1（34%） | —（0%） |
| retro_colorful | r_side | upper | +25.4 #2（27%） | +3.9 #3（7%） | +7.2 #2（11%） |
| retro_colorful | r_side | vamp | +10.3 #4（16%） | +3.2 #4（5%） | —（0%） |
| retro_colorful | r_side | toe_box | +6.2 #6（13%） | +3.0 #5（9%） | -1.0 #5（3%） |
| retro_colorful | r_side | counter | +12.7 #3（15%） | +21.1 #2（20%） | +6.2 #3（14%） |
| retro_colorful | r_side | eyelet | +8.8 #5（8%） | -1.2 #6（1%） | +11.3 #1（16%） |
| retro_colorful | r_side | sole | +33.3 #1（17%） | +23.1 #1（34%） | +0.1 #4（0%） |
| retro_colorful | r_34 | upper | +12.6 #4（17%） | +2.9 #5（4%） | -0.8 #6（0%） |
| retro_colorful | r_34 | vamp | +14.0 #3（19%） | +3.1 #4（11%） | +4.4 #1（15%） |
| retro_colorful | r_34 | toe_box | +5.0 #6（24%） | +6.6 #3（10%） | +0.0 #3（0%） |
| retro_colorful | r_34 | counter | +17.6 #2（12%） | +8.2 #2（10%） | -0.2 #5（0%） |
| retro_colorful | r_34 | eyelet | +5.9 #5（12%） | -2.3 #6（7%） | +3.7 #2（10%） |
| retro_colorful | r_34 | sole | +21.5 #1（10%） | +14.0 #1（26%） | -0.1 #4（0%） |
| minimal_streamlined | i2d | upper | -1.9 #5（15%） | +1.1 #5（4%） | -2.5 #6（0%） |
| minimal_streamlined | i2d | vamp | +0.4 #4（30%） | +7.2 #1（7%） | +11.7 #3（0%） |
| minimal_streamlined | i2d | toe_box | +1.8 #2（5%） | +4.0 #4（7%） | +4.3 #5（3%） |
| minimal_streamlined | i2d | counter | +1.4 #3（10%） | -4.4 #6（8%） | +12.2 #2（0%） |
| minimal_streamlined | i2d | eyelet | —（0%） | +4.1 #3（18%） | +10.8 #4（0%） |
| minimal_streamlined | i2d | sole | +8.4 #1（39%） | +5.0 #2（35%） | +15.6 #1（39%） |
| minimal_streamlined | r_side | upper | -5.8 #3（10%） | -2.0 #5（3%） | -4.7 #6（9%） |
| minimal_streamlined | r_side | vamp | +3.0 #1（35%） | +4.0 #3（7%） | +0.2 #3（3%） |
| minimal_streamlined | r_side | toe_box | -5.9 #4（5%） | +1.6 #4（6%） | -4.2 #5（10%） |
| minimal_streamlined | r_side | counter | -7.3 #5（13%） | -4.3 #6（8%） | +0.1 #4（0%） |
| minimal_streamlined | r_side | eyelet | —（0%） | +7.3 #2（18%） | +1.0 #2（0%） |
| minimal_streamlined | r_side | sole | +0.1 #2（37%） | +12.3 #1（35%） | +2.8 #1（26%） |
| minimal_streamlined | r_34 | upper | -4.3 #2（13%） | -0.6 #3（5%） | +6.1 #4（0%） |
| minimal_streamlined | r_34 | vamp | -5.2 #4（35%） | -2.6 #4（9%） | +9.1 #2（1%） |
| minimal_streamlined | r_34 | toe_box | -4.9 #3（11%） | -4.3 #5（13%） | +3.1 #5（0%） |
| minimal_streamlined | r_34 | counter | -10.7 #5（12%） | -4.9 #6（3%） | +6.2 #3（0%） |
| minimal_streamlined | r_34 | eyelet | —（0%） | +8.5 #1（13%） | +21.1 #1（14%） |
| minimal_streamlined | r_34 | sole | -1.3 #1（29%） | -0.5 #2（31%） | -2.4 #6（29%） |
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

## 11. Benchmark 2：填補方法

範例（每雙鞋 2D 拿掉 upper）：`bench/fill_examples.png`

| 設計 | 影像 | 部件 | polygon R_p 排名 | mean R_p 排名 | blur R_p 排名 | white R_p 排名 |
|---|---|---|---|---|---|---|
| retro_colorful | i2d | upper | +30.3 #2 | +17.4 #1 | +30.6 #1 | +20.6 #2 |
| retro_colorful | i2d | vamp | +9.6 #4 | +0.7 #6 | +7.3 #6 | +5.5 #6 |
| retro_colorful | i2d | toe_box | +5.7 #5 | +10.0 #3 | +11.2 #5 | +11.0 #3 |
| retro_colorful | i2d | counter | +20.6 #3 | +4.3 #5 | +14.0 #4 | +6.7 #4 |
| retro_colorful | i2d | eyelet | +5.4 #6 | +10.0 #4 | +16.0 #3 | +6.0 #5 |
| retro_colorful | i2d | sole | +34.0 #1 | +13.4 #2 | +25.3 #2 | +24.9 #1 |
| retro_colorful | r_side | upper | +25.4 #2 | +19.5 #1 | +24.4 #2 | +17.0 #2 |
| retro_colorful | r_side | vamp | +10.3 #4 | +9.7 #4 | +16.5 #3 | +12.9 #4 |
| retro_colorful | r_side | toe_box | +6.2 #6 | +8.3 #5 | +12.4 #4 | +8.7 #6 |
| retro_colorful | r_side | counter | +12.7 #3 | +9.9 #3 | +10.0 #5 | +13.7 #3 |
| retro_colorful | r_side | eyelet | +8.8 #5 | +5.8 #6 | +6.0 #6 | +9.0 #5 |
| retro_colorful | r_side | sole | +33.3 #1 | +14.9 #2 | +28.6 #1 | +23.8 #1 |
| retro_colorful | r_34 | upper | +12.6 #4 | +16.8 #2 | +25.3 #1 | +17.6 #3 |
| retro_colorful | r_34 | vamp | +14.0 #3 | +17.2 #1 | +10.5 #3 | +18.4 #2 |
| retro_colorful | r_34 | toe_box | +5.0 #6 | +3.3 #5 | +4.8 #5 | +9.7 #4 |
| retro_colorful | r_34 | counter | +17.6 #2 | +15.2 #3 | +5.0 #4 | +7.3 #5 |
| retro_colorful | r_34 | eyelet | +5.9 #5 | +1.7 #6 | +3.8 #6 | +3.0 #6 |
| retro_colorful | r_34 | sole | +21.5 #1 | +13.9 #4 | +24.2 #2 | +26.5 #1 |
| minimal_streamlined | i2d | upper | -1.9 #5 | +0.9 #5 | +3.5 #3 | +2.9 #5 |
| minimal_streamlined | i2d | vamp | +0.4 #4 | +1.0 #4 | +2.3 #5 | +7.0 #3 |
| minimal_streamlined | i2d | toe_box | +1.8 #2 | +9.0 #2 | +6.0 #2 | +10.0 #1 |
| minimal_streamlined | i2d | counter | +1.4 #3 | +2.4 #3 | +3.0 #4 | +8.6 #2 |
| minimal_streamlined | i2d | eyelet | — | — | — | — |
| minimal_streamlined | i2d | sole | +8.4 #1 | +20.2 #1 | +12.9 #1 | +5.3 #4 |
| minimal_streamlined | r_side | upper | -5.8 #3 | +1.9 #1 | +5.1 #2 | -1.0 #3 |
| minimal_streamlined | r_side | vamp | +3.0 #1 | -1.8 #4 | +3.4 #4 | -1.4 #4 |
| minimal_streamlined | r_side | toe_box | -5.9 #4 | +1.8 #2 | +4.2 #3 | -3.2 #5 |
| minimal_streamlined | r_side | counter | -7.3 #5 | -3.8 #5 | -1.0 #5 | +0.6 #2 |
| minimal_streamlined | r_side | eyelet | — | — | — | — |
| minimal_streamlined | r_side | sole | +0.1 #2 | -0.6 #3 | +8.9 #1 | +2.0 #1 |
| minimal_streamlined | r_34 | upper | -4.3 #2 | +0.6 #1 | -0.4 #2 | -2.8 #2 |
| minimal_streamlined | r_34 | vamp | -5.2 #4 | -8.8 #5 | -5.1 #4 | -5.8 #4 |
| minimal_streamlined | r_34 | toe_box | -4.9 #3 | +0.1 #2 | +0.6 #1 | -1.6 #1 |
| minimal_streamlined | r_34 | counter | -10.7 #5 | -5.1 #3 | -4.4 #3 | -7.9 #5 |
| minimal_streamlined | r_34 | eyelet | — | — | — | — |
| minimal_streamlined | r_34 | sole | -1.3 #1 | -6.2 #4 | -10.6 #5 | -5.1 #3 |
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

## 12. Benchmark 3：渲染引擎（EEVEE vs Workbench）

| 設計 | 視角 | 部件 | EEVEE R_p [CI] 排名 | Workbench R_p [CI] 排名 |
|---|---|---|---|---|
| retro_colorful | 3D 側視 | upper | +25.4 [+19.3, +32.1] #2 | +25.5 [+19.6, +36.5] #2 |
| retro_colorful | 3D 側視 | vamp | +10.3 [+4.9, +14.3] #4 | +11.8 [+7.7, +16.9] #4 |
| retro_colorful | 3D 側視 | toe_box | +6.2 [+2.0, +10.3] #6 | +6.6 [+0.5, +15.9] #6 |
| retro_colorful | 3D 側視 | counter | +12.7 [+7.4, +22.0] #3 | +15.0 [+9.4, +29.3] #3 |
| retro_colorful | 3D 側視 | eyelet | +8.8 [+3.8, +12.6] #5 | +7.0 [+4.6, +10.0] #5 |
| retro_colorful | 3D 側視 | sole | +33.3 [+27.5, +39.4] #1 | +26.0 [+19.6, +33.6] #1 |
| retro_colorful | 3D 3/4 視 | upper | +12.6 [+7.5, +17.7] #4 | +11.1 [+7.1, +13.8] #3 |
| retro_colorful | 3D 3/4 視 | vamp | +14.0 [+8.8, +26.4] #3 | +11.0 [+6.1, +19.9] #4 |
| retro_colorful | 3D 3/4 視 | toe_box | +5.0 [+2.0, +8.0] #6 | +5.3 [+2.8, +7.9] #5 |
| retro_colorful | 3D 3/4 視 | counter | +17.6 [+12.7, +27.7] #2 | +15.8 [+11.4, +26.6] #1 |
| retro_colorful | 3D 3/4 視 | eyelet | +5.9 [+3.8, +9.1] #5 | +5.1 [+1.9, +9.1] #6 |
| retro_colorful | 3D 3/4 視 | sole | +21.5 [+16.6, +29.0] #1 | +14.9 [+12.6, +20.2] #2 |
| minimal_streamlined | 3D 側視 | upper | -5.8 [-7.8, -3.8] #3 | +6.5 [+3.2, +15.5] #3 |
| minimal_streamlined | 3D 側視 | vamp | +3.0 [-1.7, +12.0] #1 | +6.7 [-0.1, +16.2] #2 |
| minimal_streamlined | 3D 側視 | toe_box | -5.9 [-7.4, -4.8] #4 | -4.3 [-7.5, -1.6] #5 |
| minimal_streamlined | 3D 側視 | counter | -7.3 [-11.1, -4.4] #5 | +3.0 [+0.9, +6.9] #4 |
| minimal_streamlined | 3D 側視 | eyelet | — — | — — |
| minimal_streamlined | 3D 側視 | sole | +0.1 [-2.2, +3.2] #2 | +18.3 [+11.4, +32.0] #1 |
| minimal_streamlined | 3D 3/4 視 | upper | -4.3 [-5.9, -2.6] #2 | +4.4 [-0.6, +8.4] #3 |
| minimal_streamlined | 3D 3/4 視 | vamp | -5.2 [-8.2, -1.1] #4 | +5.3 [+1.7, +10.2] #2 |
| minimal_streamlined | 3D 3/4 視 | toe_box | -4.9 [-6.6, -3.4] #3 | -7.0 [-11.3, -2.8] #5 |
| minimal_streamlined | 3D 3/4 視 | counter | -10.7 [-14.1, -5.7] #5 | -4.2 [-7.2, +1.4] #4 |
| minimal_streamlined | 3D 3/4 視 | eyelet | — — | — — |
| minimal_streamlined | 3D 3/4 視 | sole | -1.3 [-4.7, +3.9] #1 | +9.8 [+4.2, +19.0] #1 |
| sporty_modern | 3D 側視 | upper | -2.1 [-12.6, +2.9] #6 | +2.3 [-4.3, +12.6] #3 |
| sporty_modern | 3D 側視 | vamp | +10.1 [+7.0, +15.9] #1 | +6.5 [-0.4, +19.6] #2 |
| sporty_modern | 3D 側視 | toe_box | -1.0 [-12.2, +4.7] #5 | +0.8 [-10.4, +7.2] #6 |
| sporty_modern | 3D 側視 | counter | +3.1 [+1.8, +4.4] #3 | +2.1 [+0.3, +5.2] #4 |
| sporty_modern | 3D 側視 | eyelet | +0.2 [-0.5, +1.2] #4 | +0.9 [-0.1, +3.0] #5 |
| sporty_modern | 3D 側視 | sole | +3.6 [-5.1, +9.5] #2 | +15.6 [+8.0, +29.4] #1 |
| sporty_modern | 3D 3/4 視 | upper | +0.4 [-7.2, +5.5] #6 | -0.2 [-6.1, +9.0] #6 |
| sporty_modern | 3D 3/4 視 | vamp | +5.8 [+1.2, +10.9] #3 | +11.7 [+5.6, +28.5] #2 |
| sporty_modern | 3D 3/4 視 | toe_box | +2.3 [-2.5, +5.7] #4 | +0.4 [-9.3, +7.0] #5 |
| sporty_modern | 3D 3/4 視 | counter | +5.8 [+3.4, +9.5] #2 | +10.1 [+6.6, +17.8] #3 |
| sporty_modern | 3D 3/4 視 | eyelet | +1.2 [-0.1, +2.3] #5 | +1.1 [-0.7, +5.8] #4 |
| sporty_modern | 3D 3/4 視 | sole | +12.3 [+7.5, +14.7] #1 | +13.5 [+9.2, +17.9] #1 |

每張圖 6 個部件排序的 Kendall τ：retro_colorful 3D 側視 τ = +1.00；retro_colorful 3D 3/4 視 τ = +0.60；minimal_streamlined 3D 側視 τ = +nan；minimal_streamlined 3D 3/4 視 τ = +nan；sporty_modern 3D 側視 τ = +0.47；sporty_modern 3D 3/4 視 τ = +0.73

## 13. 附屬：attention head（主結果）

| 設計 | 影像 | 部件 | shape L22.H1 | color L22.H11 | texture L23.H12 |
|---|---|---|---|---|---|
| retro_colorful | i2d | upper | +0.1 [-0.2, +0.2] | +0.3 [-0.0, +0.7] | +3.5 [+2.4, +4.7] |
| retro_colorful | i2d | vamp | -0.1 [-0.2, -0.0] | +0.1 [-0.2, +0.4] | +1.5 [+1.0, +2.2] |
| retro_colorful | i2d | toe_box | -0.3 [-0.4, -0.1] | -1.1 [-1.6, -0.9] | +0.9 [+0.7, +1.2] |
| retro_colorful | i2d | counter | -0.2 [-0.3, -0.0] | +0.8 [+0.7, +1.1] | +2.4 [+1.4, +3.5] |
| retro_colorful | i2d | eyelet | -0.3 [-0.5, -0.2] | +0.2 [-0.2, +0.7] | +0.6 [+0.3, +0.8] |
| retro_colorful | i2d | sole | +0.3 [+0.1, +0.5] | +1.3 [+1.1, +1.6] | +1.1 [+0.7, +1.4] |
| retro_colorful | r_side | upper | -0.2 [-0.4, -0.1] | +1.7 [+1.6, +2.0] | +2.5 [+1.8, +3.4] |
| retro_colorful | r_side | vamp | +0.6 [+0.4, +0.8] | +0.4 [-0.0, +0.9] | +1.3 [+0.6, +1.9] |
| retro_colorful | r_side | toe_box | -0.4 [-0.6, -0.3] | -0.3 [-0.5, -0.1] | +0.6 [+0.5, +0.7] |
| retro_colorful | r_side | counter | +0.1 [+0.1, +0.3] | -0.0 [-0.3, +0.2] | +1.2 [+0.7, +1.6] |
| retro_colorful | r_side | eyelet | -0.1 [-0.2, -0.1] | +0.3 [+0.0, +1.0] | +0.8 [+0.5, +1.2] |
| retro_colorful | r_side | sole | -0.3 [-0.6, +0.0] | +1.4 [+1.0, +1.9] | +0.8 [+0.7, +1.0] |
| retro_colorful | r_34 | upper | +0.8 [+0.6, +1.4] | +1.4 [+0.7, +2.1] | +2.0 [+1.1, +3.8] |
| retro_colorful | r_34 | vamp | +0.8 [+0.6, +1.1] | +0.8 [+0.6, +1.2] | +1.5 [+1.2, +1.7] |
| retro_colorful | r_34 | toe_box | +0.8 [+0.6, +1.1] | -0.7 [-0.7, -0.6] | +0.3 [+0.0, +0.5] |
| retro_colorful | r_34 | counter | +0.8 [+0.6, +1.1] | +0.7 [+0.4, +1.0] | +1.2 [+0.9, +1.7] |
| retro_colorful | r_34 | eyelet | +0.0 [-0.1, +0.1] | -0.2 [-0.5, +0.4] | +1.0 [+0.7, +1.4] |
| retro_colorful | r_34 | sole | +0.6 [+0.4, +1.0] | +0.9 [+0.7, +1.1] | +0.8 [+0.6, +0.8] |
| minimal_streamlined | i2d | upper | -0.4 [-0.6, -0.3] | -0.3 [-0.5, -0.1] | -0.9 [-1.2, -0.5] |
| minimal_streamlined | i2d | vamp | -0.3 [-0.8, -0.1] | +0.6 [+0.4, +0.9] | +0.3 [+0.1, +0.4] |
| minimal_streamlined | i2d | toe_box | +0.1 [+0.0, +0.3] | +0.1 [+0.1, +0.3] | -0.1 [-0.2, -0.1] |
| minimal_streamlined | i2d | counter | -0.3 [-0.5, -0.1] | -1.0 [-1.3, -0.2] | -0.8 [-1.6, -0.2] |
| minimal_streamlined | i2d | sole | -2.4 [-3.4, -1.4] | +0.5 [-0.1, +1.3] | +0.0 [-0.2, +0.3] |
| minimal_streamlined | r_side | upper | +0.2 [+0.1, +0.5] | -0.3 [-0.6, -0.0] | -0.8 [-1.3, -0.5] |
| minimal_streamlined | r_side | vamp | +1.1 [+0.9, +1.5] | -0.2 [-0.5, +0.1] | +1.1 [+0.7, +1.5] |
| minimal_streamlined | r_side | toe_box | +0.7 [+0.4, +1.0] | -0.3 [-0.4, +0.0] | -0.4 [-0.7, -0.3] |
| minimal_streamlined | r_side | counter | +0.4 [+0.2, +0.6] | -0.6 [-1.0, -0.3] | -1.4 [-1.7, -1.0] |
| minimal_streamlined | r_side | sole | +0.6 [+0.1, +1.0] | +0.5 [-0.0, +1.0] | +0.2 [-0.2, +0.8] |
| minimal_streamlined | r_34 | upper | +0.1 [+0.0, +0.2] | -0.4 [-0.5, -0.3] | -0.2 [-0.4, -0.1] |
| minimal_streamlined | r_34 | vamp | +0.4 [+0.3, +0.5] | +0.1 [-0.2, +0.5] | -0.8 [-1.1, -0.6] |
| minimal_streamlined | r_34 | toe_box | +0.0 [-0.2, +0.3] | +0.4 [+0.1, +1.0] | -0.9 [-1.1, -0.7] |
| minimal_streamlined | r_34 | counter | +0.3 [+0.1, +0.4] | -0.3 [-0.5, -0.1] | -1.2 [-1.5, -1.0] |
| minimal_streamlined | r_34 | sole | +0.4 [-0.1, +0.9] | +0.9 [+0.2, +1.5] | -0.0 [-0.3, +0.9] |
| sporty_modern | i2d | upper | +0.0 [-0.1, +0.2] | +0.1 [-0.4, +0.7] | +0.3 [-0.3, +0.7] |
| sporty_modern | i2d | vamp | +0.1 [+0.1, +0.2] | +0.3 [+0.1, +0.5] | +0.2 [+0.1, +0.3] |
| sporty_modern | i2d | toe_box | -0.3 [-0.5, -0.2] | +0.3 [+0.2, +0.4] | -0.2 [-0.5, +0.3] |
| sporty_modern | i2d | counter | -0.1 [-0.2, -0.0] | +0.2 [-0.0, +0.4] | -0.2 [-0.3, +0.2] |
| sporty_modern | i2d | eyelet | +0.0 [-0.0, +0.0] | +0.0 [-0.0, +0.1] | -0.0 [-0.2, +0.0] |
| sporty_modern | i2d | sole | +0.5 [+0.2, +0.8] | +0.2 [-0.1, +0.3] | +0.5 [-0.1, +1.1] |
| sporty_modern | r_side | upper | -0.2 [-0.6, +0.1] | +0.7 [+0.3, +1.5] | +0.5 [+0.1, +0.9] |
| sporty_modern | r_side | vamp | -0.0 [-0.1, +0.0] | +0.8 [+0.6, +1.2] | +0.4 [+0.2, +0.6] |
| sporty_modern | r_side | toe_box | -0.0 [-0.1, +0.0] | +0.4 [+0.3, +0.6] | -0.2 [-0.5, +0.0] |
| sporty_modern | r_side | counter | -0.0 [-0.1, +0.0] | +0.2 [-0.1, +0.5] | -0.4 [-0.8, +0.1] |
| sporty_modern | r_side | eyelet | +0.0 [+0.0, +0.0] | -0.1 [-0.2, -0.1] | -0.0 [-0.1, +0.1] |
| sporty_modern | r_side | sole | +0.6 [+0.3, +1.0] | +0.6 [+0.0, +1.6] | +0.5 [+0.3, +0.6] |
| sporty_modern | r_34 | upper | -0.2 [-0.4, +0.0] | +0.6 [+0.2, +1.4] | +0.9 [+0.4, +1.2] |
| sporty_modern | r_34 | vamp | +0.0 [-0.1, +0.1] | +0.5 [+0.2, +1.0] | +0.2 [+0.0, +0.4] |
| sporty_modern | r_34 | toe_box | -0.3 [-0.6, -0.2] | +0.1 [-0.1, +0.2] | +0.1 [-0.0, +0.4] |
| sporty_modern | r_34 | counter | -0.2 [-0.3, -0.0] | +0.3 [-0.0, +0.8] | -0.1 [-0.3, +0.1] |
| sporty_modern | r_34 | eyelet | -0.1 [-0.2, -0.1] | +0.4 [+0.2, +0.7] | +0.1 [-0.0, +0.4] |
| sporty_modern | r_34 | sole | +1.2 [+0.7, +1.6] | +0.6 [+0.1, +1.6] | +1.1 [+0.6, +1.7] |

## 14. 遮罩面積（polygon）

| 設計 | 影像 | upper | vamp | toe_box | counter | eyelet | sole | laces | 未指派 |
|---|---|---|---|---|---|---|---|---|---|
| retro_colorful | i2d | 29.6% | 14.6% | 10.6% | 16.1% | 7.6% | 17.8% | 3.7% | 0.0% |
| retro_colorful | r_side | 26.9% | 16.0% | 13.1% | 14.7% | 7.8% | 16.8% | 4.8% | 0.0% |
| retro_colorful | r_34 | 16.9% | 19.2% | 23.6% | 12.0% | 11.6% | 9.6% | 7.1% | 0.0% |
| minimal_streamlined | i2d | 15.3% | 30.0% | 4.8% | 9.9% | 0.0% | 39.5% | 0.0% | 0.6% |
| minimal_streamlined | r_side | 10.3% | 35.4% | 4.6% | 12.8% | 0.0% | 36.9% | 0.0% | 0.0% |
| minimal_streamlined | r_34 | 12.9% | 35.1% | 10.6% | 12.3% | 0.0% | 29.0% | 0.0% | 0.0% |
| sporty_modern | i2d | 25.9% | 9.3% | 4.3% | 7.3% | 4.0% | 40.1% | 4.5% | 4.7% |
| sporty_modern | r_side | 25.1% | 9.4% | 4.5% | 8.4% | 4.2% | 43.9% | 4.5% | 0.0% |
| sporty_modern | r_34 | 26.8% | 12.7% | 4.5% | 10.8% | 4.3% | 32.1% | 8.7% | 0.0% |

未指派幾乎全是 2D 設計圖上的地面陰影。

## 15. 檔案

- 數值：`bench/cells.csv`（所有變體每格）、`bench/images.csv`（每張圖的分數檢查與 root 機率）、`bench/delta.csv`、`bench/heads.csv`、`bench/summary.csv`、`bench/mask_iou.csv`、`bench/across*.csv`（三雙鞋比較）
- 分數與 leave-one-out 圖：`<design>/style_<variant>/<image>.npz`、`<image>/loo_*.png`、`all_parts_filled.png`
- Excel 摘要：`ablation_report.xlsx`
- 程式：`KanseiAgents/agents/eval/part_ablation/`：score.py（分數）、bench.py（變體與分析）、bench_report.py（本報告）、bench_all.ps1（一次量完所有變體）
