# 部件級 Ablation 報告（第五輪：每個 root 兩雙、由 Your take 生成的十雙鞋，2026-12-23）

規格：`doc/eval/part_ablation_spec.md`；執行程式：`KanseiAgents/agents/eval/part_ablation/round5.py`（量測、ablation）與 `round5_summary.py`（本報告的表格與統計，只需要 numpy + scipy）。第四輪（三雙鞋）的報告移到 `round4_3shoes/REPORT.md`，更早幾輪仍在 `round1_point/`、`round2_rtilde/`、`round3_style/`、`yourtake/`。

## 0. 設定

- **鞋**：五個 root 各兩雙，共十雙。每雙都是在 UI 裡從同一組 Your take 的 1–4 張選圖生成，留下的條件是「比同 root 沒選的圖更像選圖」（`shoes.json` 的 checks）。
- **只看側視**：`i2d`（2D 設計圖）與 `r_side`（3D 模型側視渲染）。不做 3/4 視。
- **主要指標：機制 1**。R_p = cos(E(X), E(代表圖)) − cos(E(X 拿掉 p), E(代表圖))，代表圖 = 該組 5 張展示圖的 medoid（`representatives.json`）。E = base OpenCLIP ViT-L-14，polygon（LaMa）填補，K = 64 個增強取平均；區間是 64 個增強的 2.5–97.5%，是量測範圍，不是抽樣區間。另外 16 種設定（base / LoRA × 4 種填補 × 代表圖 / 選圖平均）各自排名，算每個部件拿第 1 名的次數，當成穩健度。
- **次要指標：text-CLIP LOO**。R_p = v(全部) − v(拿掉 p)，v = 5 組模板的 root 句減一般句；區間是 5 個模板的 BCa 95%（B = 2000）。CLIP 沒把原圖判成自己 root 的鞋，text 結果**只當參考**。
- **單位**：兩種指標都 ×10⁻³。粗體 = 區間整個 > 0；`#k` = 這張圖內的排名。不設門檻，不貼判定標籤。
- **第 8 雙（minimal_smooth，白帆布懶人鞋）用 5 部件分析**（Sky，12-23）：它沒有鞋帶，「eyelet」遮罩裡只有兩側鬆緊帶（約佔部件面積 1.5%）。鬆緊帶在每張圖都保留（和鞋帶一樣不填補），eyelet 不給值；排名、第 1 名次數、面積佔比都只在 5 個部件之間算；text Shapley 用 64 個 v(S) 重算成五人賽局 v5(S) = v(S ∪ 鬆緊帶)。其他 5 個部件的 LOO 不變（拿掉時鬆緊帶本來就在）。機制 1 的「全部拿掉」那列量測時鬆緊帶也拿掉了，維持原量測。這和第四輪 minimal_streamlined（沒有 eyelet）的處理方式相同。

## 1. 先檢查：CLIP 認不認得這雙鞋（決定 text 結果能不能用）

| # | 鞋 | 組 / 選圖 | r_side CLIP 判成（自己 root 機率） | text 結果 |
|---|---|---|---|---|
| 1 | retro_slim | set4 / p1 p2 p4 p5 | classic（retro 0.03） | 參考 |
| 2 | retro_slim | set3 / p1 p2 p5 | sporty（retro 0.03） | 參考 |
| 3 | classic_basic | set2 / p1 p2 p4 | classic（0.49） | 可用 |
| 4 | classic_elegant | set5 / p3 | minimal（classic 0.26） | 參考 |
| 5 | fashionable_narrow | set1 / p2 p4 p5 | minimal（fashionable 0.04） | 參考 |
| 6 | fashionable_cool | set4 / p2 p4 p5 | retro（fashionable 0.14） | 參考 |
| 7 | minimal_sleek | set2 / p1 p2 p3 | minimal（0.33） | 可用 |
| 8 | minimal_smooth | set5 / p3 | minimal（0.39） | 可用 |
| 9 | sporty_springy | set1 / p1 p2 p3 | sporty（0.82） | 可用 |
| 10 | sporty_grippy | set3 / p3 p4 p5 | sporty（0.62） | 可用 |

i2d 的判讀結果相同（自己 root 機率見 §3 的表）。**十雙裡有五雙 CLIP 認不出**：兩雙 retro、classic_elegant、兩雙 fashionable。這和 Your take 圖本身的情況一致：CLIP 只把 4/25 張 retro 與 3/25 張 fashionable Your take 照片判成自己的 root（`poll_recognition.json`）。所以本輪的主結果是機制 1（只跟代表圖比，不需要 CLIP 認得 root）；text LOO 只在五雙「可用」的鞋上當佐證。

## 2. 主結果：機制 1，3D 側視（r_side）

| # | 鞋 | upper 鞋面 | vamp 前幫 | toe_box 鞋頭 | counter 後跟 | eyelet 鞋帶孔片 | sole 鞋底 | #1 次數（/16） |
|---|---|---|---|---|---|---|---|---|
| 1 | retro_slim | -1 #6 | +4 #4 | -0 #5 | +20 #2 | **+16** #3 | **+54** #1 | sole 13, counter 3 |
| 2 | retro_slim | -7 #5 | +8 #2 | +6 #3 | -17 #6 | +0 #4 | **+41** #1 | sole 5, eyelet 4, vamp 3, counter 3, upper 1 |
| 3 | classic_basic | **+43** #3 | **+18** #4 | +9 #5 | -2 #6 | **+45** #2 | **+78** #1 | sole 12, upper 3, eyelet 1 |
| 4 | classic_elegant | **+45** #2 | **+20** #3 | -9 #6 | -1 #5 | +2 #4 | **+66** #1 | sole 10, upper 6 |
| 5 | fashionable_narrow | +18 #2 | +7 #4 | +8 #3 | +1 #5 | -4 #6 | **+76** #1 | sole 7, upper 6, counter 2, eyelet 1 |
| 6 | fashionable_cool | **+77** #1 | -4 #6 | **+24** #4 | **+69** #2 | +2 #5 | **+49** #3 | upper 15, counter 1 |
| 7 | minimal_sleek | **+154** #1 | +0 #5 | +5 #4 | -4 #6 | +5 #3 | **+96** #2 | upper 12, sole 4 |
| 8 | minimal_smooth | **+108** #2 | **+43** #3 | **+26** #5 | **+32** #4 | — | **+177** #1 | upper 12, sole 4 |
| 9 | sporty_springy | -12 #6 | **+17** #2 | +7 #3 | +3 #4 | -1 #5 | **+74** #1 | sole 12, upper 4 |
| 10 | sporty_grippy | **+143** #1 | -7 #6 | +2 #3 | -3 #4 | -3 #5 | +31 #2 | upper 16 |

### 2.1 每雙鞋哪個部件最重要

- **鞋面（upper）和鞋底（sole）幾乎總是前兩名**。主設定下鞋底在 7/10 雙排第 1（#1–5、#8、#9），鞋面在 3/10 雙排第 1（#6 fashionable_cool、#7 minimal_sleek、#10 sporty_grippy）；這三雙鞋底都排第 2 或第 3。
- **鞋面有明顯圖樣時鞋面贏，鞋面素的時候鞋底贏**（之前看圖的判讀）：例如 #6 的 Z 字條紋。鞋底贏的鞋，鞋面大多是素面或單色。這一點是目視判讀，沒有量化。
- **小部件（鞋頭 toe_box、鞋帶孔片 eyelet、後跟 counter）在主設定下從沒排第 1**。只有 #6 的後跟（+69）和 #3 的鞋帶孔片（+45）接近第 1。
- **穩健度**：16 種設定的第 1 名次數和主設定大多一致。不一致的是第 8 雙：主設定是鞋底第 1（+177 對鞋面 +108），但 16 種設定裡鞋面拿 12 次、鞋底 4 次，所以這雙鞋鞋面和鞋底的先後**不穩定**。#2 retro_slim 的第 1 名也很分散。
- **鞋底的效果最一致**：區間整個 > 0 的鞋，鞋底 9/10（唯一例外 #10 sporty_grippy +31），鞋面 6/10。

### 2.2 面積效應

| | Spearman ρ（面積佔比 vs R） | p |
|---|---|---|
| i2d，機制 1 | 0.50 | 7×10⁻⁵ |
| r_side，機制 1 | 0.60 | 5×10⁻⁷ |
| i2d，text LOO | 0.48 | 1×10⁻⁴ |
| r_side，text LOO | 0.50 | 6×10⁻⁵ |

（每張圖 59 個部件 × 鞋：9 雙 × 6 部件 + 第 8 雙 5 部件。）

部件面積和貢獻中度相關，但面積解釋不了全部：

- **鞋面 vs 鞋底，小的贏了 4/20 次**：i2d 的 #6 fashionable_cool（鞋底比較大，鞋面贏），以及 r_side 的 #3 classic_basic、#4 classic_elegant、#5 fashionable_narrow（鞋面比較大，鞋底贏）。
- **每單位面積的貢獻（R ÷ 面積佔比，十雙平均，r_side）**：sole 0.206、toe_box 0.168、vamp 0.153、upper 0.147、eyelet 0.099、counter 0.027。在兩個大部件之間，鞋底每單位面積的貢獻比鞋面高（i2d 也一樣：0.149 對 0.100）。小部件的比值是小數相除，鞋與鞋之間的差異很大，只當參考。

## 3. 佐證：text-CLIP LOO

LOO 的值很小（每個部件約 −5 到 +23，×10⁻³），方向大致和機制 1 一致：

- **r_side**：鞋面區間 > 0 有 8/10 雙，鞋底 7/10 雙；**只看五雙可用的鞋**時，鞋面 4/5（#3、#7、#9、#10），鞋底 2/5（#3、#9）。
- 可用的五雙中，鞋面在 r_side 排 LOO 第 1 的有四雙（#3、#7、#9、#10），比機制 1 更偏向鞋面。
- **第 8 雙的 r_side LOO 全部 ≤ 0**（−2.3 到 −0.2）：拿掉任何一個部件，CLIP 反而覺得它稍微更 minimal。它的機制 1 結果（跟代表圖比）不受影響。

#### r_side text LOO

| # | 鞋 | upper 鞋面 | vamp 前幫 | toe_box 鞋頭 | counter 後跟 | eyelet 鞋帶孔片 | sole 鞋底 | CLIP 判成 |
|---|---|---|---|---|---|---|---|---|
| 1 | retro_slim | -2.0 #3 | -3.0 #4 | -4.6 #6 | -3.2 #5 | -1.6 #2 | **+13.2** #1 | classic（0.03） 參考 |
| 2 | retro_slim | **+9.3** #2 | **+4.9** #5 | **+5.3** #4 | **+6.0** #3 | **+4.2** #6 | **+10.5** #1 | sporty（0.03） 參考 |
| 3 | classic_basic | **+23.3** #1 | **+6.6** #3 | -0.2 #6 | +0.6 #5 | +1.1 #4 | **+22.8** #2 | classic（0.49） |
| 4 | classic_elegant | **+11.1** #2 | +0.6 #6 | +0.8 #5 | +3.1 #3 | +1.7 #4 | **+13.3** #1 | minimal（0.26） 參考 |
| 5 | fashionable_narrow | **+13.5** #2 | **+5.0** #3 | **+1.9** #5 | -0.6 #6 | **+2.6** #4 | **+20.3** #1 | minimal（0.04） 參考 |
| 6 | fashionable_cool | **+15.6** #2 | +3.2 #5 | **+7.5** #3 | **+16.9** #1 | **+1.8** #6 | **+5.7** #4 | retro（0.14） 參考 |
| 7 | minimal_sleek | **+17.3** #1 | +0.6 #4 | -1.2 #5 | -1.4 #6 | **+1.9** #3 | +2.5 #2 | minimal（0.33） |
| 8 | minimal_smooth | -1.9 #3 | -2.0 #4 | -0.5 #2 | -0.2 #1 | — | -2.3 #5 | minimal（0.39） |
| 9 | sporty_springy | **+13.5** #1 | +1.2 #4 | +0.5 #5 | **+2.8** #3 | -0.1 #6 | **+6.0** #2 | sporty（0.82） |
| 10 | sporty_grippy | **+7.2** #1 | +1.2 #2 | +1.1 #3 | -0.4 #4 | -0.8 #5 | -1.4 #6 | sporty（0.62） |

#### i2d 機制 1（2D 設計圖）

| # | 鞋 | upper 鞋面 | vamp 前幫 | toe_box 鞋頭 | counter 後跟 | eyelet 鞋帶孔片 | sole 鞋底 | #1 次數（/16） |
|---|---|---|---|---|---|---|---|---|
| 1 | retro_slim | -33 #6 | -31 #5 | -15 #4 | -6 #3 | +5 #2 | +20 #1 | sole 14, toe_box 2 |
| 2 | retro_slim | -17 #5 | **+22** #2 | **+19** #3 | -24 #6 | -1 #4 | **+91** #1 | sole 10, vamp 3, toe_box 3 |
| 3 | classic_basic | **+79** #1 | +0 #5 | -4 #6 | +4 #4 | **+48** #3 | **+70** #2 | upper 10, sole 6 |
| 4 | classic_elegant | **+88** #1 | **+31** #3 | -13 #6 | -8 #5 | **+23** #4 | **+49** #2 | upper 8, sole 4, vamp 2, eyelet 2 |
| 5 | fashionable_narrow | **+48** #1 | +10 #2 | -7 #6 | +6 #4 | +1 #5 | +7 #3 | sole 9, upper 4, counter 2, vamp 1 |
| 6 | fashionable_cool | **+82** #1 | +8 #3 | +1 #6 | +1 #5 | +5 #4 | +27 #2 | upper 13, sole 3 |
| 7 | minimal_sleek | **+97** #1 | +4 #4 | +5 #3 | -7 #6 | +3 #5 | **+73** #2 | upper 14, sole 2 |
| 8 | minimal_smooth | +18 #2 | -9 #4 | -12 #5 | -8 #3 | — | **+79** #1 | upper 8, sole 6, vamp 2 |
| 9 | sporty_springy | -13 #6 | +4 #3 | +6 #2 | -4 #5 | -1 #4 | **+75** #1 | sole 12, upper 4 |
| 10 | sporty_grippy | **+92** #1 | -16 #6 | +7 #4 | +13 #3 | +7 #5 | **+54** #2 | upper 16 |

#### i2d text LOO

| # | 鞋 | upper 鞋面 | vamp 前幫 | toe_box 鞋頭 | counter 後跟 | eyelet 鞋帶孔片 | sole 鞋底 | CLIP 判成 |
|---|---|---|---|---|---|---|---|---|
| 1 | retro_slim | +2.7 #5 | **+3.5** #4 | -3.1 #6 | **+4.0** #3 | **+5.0** #2 | **+15.6** #1 | classic（0.02） 參考 |
| 2 | retro_slim | **+8.8** #2 | -0.2 #6 | +1.1 #5 | **+12.1** #1 | **+4.4** #4 | +6.5 #3 | sporty（0.03） 參考 |
| 3 | classic_basic | **+14.9** #2 | **+2.9** #4 | +0.6 #5 | +0.0 #6 | **+7.7** #3 | **+17.0** #1 | classic（0.50） |
| 4 | classic_elegant | **+13.9** #2 | **+2.1** #5 | +1.1 #6 | **+3.5** #4 | **+13.0** #3 | **+18.2** #1 | minimal（0.23） 參考 |
| 5 | fashionable_narrow | +0.2 #3 | -1.2 #5 | -0.5 #4 | **+5.5** #1 | -1.6 #6 | +0.7 #2 | minimal（0.01） 參考 |
| 6 | fashionable_cool | **+15.8** #1 | **+4.8** #4 | +2.8 #6 | **+9.8** #3 | **+3.4** #5 | **+14.3** #2 | retro（0.12） 參考 |
| 7 | minimal_sleek | **+7.8** #1 | **+3.6** #3 | -1.2 #6 | +0.9 #4 | -0.4 #5 | +4.7 #2 | minimal（0.70） |
| 8 | minimal_smooth | +1.6 #4 | **+6.3** #2 | -2.4 #5 | **+7.0** #1 | — | +5.9 #3 | minimal（0.65） |
| 9 | sporty_springy | +2.2 #1 | -2.4 #5 | -4.2 #6 | -0.5 #3 | +0.7 #2 | -2.2 #4 | sporty（0.81） |
| 10 | sporty_grippy | +1.8 #3 | +1.6 #4 | **+2.7** #2 | +0.7 #5 | +0.5 #6 | +5.4 #1 | sporty（0.66） |

## 4. 和之前口頭結果不同的地方（2026-12-23 核對）

這份報告的所有數字都由 `round5_summary.py` 直接從十個 `round5/<design>/ablation.json` 算出，`ablation.json` 記錄的排名（`R_rank`）也和重算結果一致。之前在對話中口頭報告的數字是從較早的 `summary_rows.json` 來的（原因不明，可能是較早一次的彙整），其中**16 種設定的第 1 名次數和 `ablation.json` 不一致**，以本報告為準（#1、#9、#10 兩邊相同或只差 1 次，未列）：

| # | 鞋 | 舊 `summary_rows.json`（r_side） | 本報告（r_side） |
|---|---|---|---|
| 2 | retro_slim | sole 13、counter 2、eyelet 1 | sole 5、eyelet 4、vamp 3、counter 3、upper 1 |
| 3 | classic_basic | sole 10、upper 5、eyelet 1 | sole 12、upper 3、eyelet 1 |
| 4 | classic_elegant | upper 7、sole 7、vamp 1、eyelet 1 | sole 10、upper 6 |
| 5 | fashionable_narrow | upper 7、counter 4、sole 3、vamp 1、eyelet 1 | sole 7、upper 6、counter 2、eyelet 1 |
| 6 | fashionable_cool | upper 16 | upper 15、counter 1 |
| 7 | minimal_sleek | upper 13、sole 3 | upper 12、sole 4 |
| 8 | minimal_smooth | upper 10、sole 5、vamp 1 | upper 12、sole 4 |

其他差異：

- 「鞋面 vs 鞋底，小的贏了」之前說 5/20 次，重算是 **4/20**（用舊檔重算也是 4）。
- 之前說只有兩雙 retro 被 CLIP 認不出，實際是**五雙**（§1）。所以「text LOO 鞋面 8/10、鞋底 7/10 顯著」要改成只看可用的五雙：鞋面 4/5、鞋底 2/5。
- 面積相關（0.50 / 0.60）、鞋底 9/10 顯著、鞋底每單位面積貢獻最高，這幾點不變。第 5 雙的最重要部件從鞋面變成**鞋底**。

## 5. 檔案

- `round5/summary.csv`、`round5/summary_rows.json`：每雙鞋 × 每張圖 × 每個部件一列（面積、機制 1 R 與區間、text LOO 與區間、text Shapley φ、第 1 名次數、CLIP 判讀）。
- `round5/stats.json`：本報告 §2.2、§3 的統計。
- `round5/<design>/ablation.json`、`mech1.csv`、`text.csv`、`context.csv`：每雙鞋的原始結果（四種填補、兩個模型、兩種參考）。
