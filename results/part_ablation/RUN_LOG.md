# 部件 Ablation 自動執行紀錄（RUN_LOG）

規格：`doc/eval/part_ablation_spec.md`。本次由 Sky 於 2026-12-08 授權自動執行（不在 CP 停下），
各關卡依規格提議值自動決定，所有改動、偏離規格之處、關卡決定、失敗與重試都記在這裡。
不 commit、不 push、不呼叫任何付費 API。

## 執行前已發生的改動（2026-12-07 ~ 12-08，交接時）

| 時間 | 類型 | 檔案 | 內容 | 原因 |
|---|---|---|---|---|
| 12-08 | 修正 | `KanseiAgents/agents/eval/part_ablation/setup_eval.ps1` | 檢查 Python 版本的迴圈在 `py -3.11` 前暫時改成 `$ErrorActionPreference = "Continue"` | 這台沒有 3.11；PowerShell 5.1 在 Stop 模式下把 py 的 stderr 當致命錯誤，腳本中止而沒試 3.12 |
| 12-08 | 新增 | `config.py` | 三雙鞋、部件、渲染與門檻設定、路徑（經 `runtime/paths.py`） | 規格 §3 |
| 12-08 | 新增 | `render.py` | Blender 背景渲染：SIL（剪影）/ EEVEE（中性三點燈、Standard）/ WORKBENCH；正交相機，scale/du/dv 對應 2D 相似變換 | 規格 §4 S1 |
| 12-08 | 新增 | `align.py` | 側視 yaw 搜尋（2° 全圈 → ±2° 每 0.5°）+ 2D 相似變換 IoU 最佳化；3/4 視圖 = 側視往鞋頭 45°、仰角 19.8° | 規格 §4 S1 |
| 12-08 | **偏離規格** | `align.py` | 對齊目標前景改從 `design.png` 切，而非 `.pruned.png` | pruning 會重新取景（pilot 鞋下移 24 px），遮罩會與設計圖錯位；兩者前景面積完全相同（390,683 px） |
| 12-08 | 新增 | `masks.py`（第一版） | PerSAM → Grounding DINO + SAM + DINOv2 備案 | 規格 §4 S2 |
| 12-08 | 結果 | pilot 遮罩（第一版） | 6 部件只有 sole 正確；upper/vamp/toe_box/counter 被 PerSAM 選成整雙鞋（96–98%），備案只切到碎片 | 鞋面五個部件同為深藍麂皮/尼龍，PerSAM 的相似度位置先驗分不出 |
| 12-08 | 探測 | `results/.../masks/probe_points.py` | 在解剖位置放正向點＋其他部件位置放負向點，SAM 能沿縫線切開各部件 | 作為改方法的依據 |
| 12-08 | **偏離規格（Sky 同意）** | `masks.py` | 遮罩方法改為「解剖位置點提示」：側視依剪影規則放點；3/4 視圖的點由 3D mesh 射線投影取得；SAM 多候選以 DINOv2 選最像部件圖者；PerSAM 保留給其合理的部件；鞋帶 → unassigned | Sky 2026-12-08 選擇 |

## 本次自動執行


時間為本機時鐘（2026-12-08）。

### S1 渲染與對齊（align.py，全部三雙）

| 時間 | 類型 | 內容 | 數值 |
|---|---|---|---|
| 01:02 | 結果 | pilot（retro_chic）側視對齊 | yaw 285.5°，IoU 0.9571；3/4 yaw 240.5°、仰角 19.8°；另渲染 Workbench 側視與 3/4（CP4） |
| ~01:07 | 結果 | minimal_light 側視對齊 | yaw 261.5°，IoU 0.9496；3/4 yaw 216.5° |
| 01:11 | 結果 | sporty_modern 側視對齊 | yaw 66.0°，IoU 0.9424（鞋頭朝右）；3/4 yaw 111.0° |
| 01:11 | 關卡 CP3 | IoU 停止門檻 0.85 | 三雙皆 ≥ 0.94，無「對齊不足」 |

### S2 部件遮罩（masks.py）：方法迭代，每一版都記錄

| 時間 | 類型 | 檔案 | 改動 | 原因 / 結果 |
|---|---|---|---|---|
| 01:12 | 修正 | `masks.py` | `SamPredictor.predict` 回傳 4 個值（per_segment_anything 版本），改解包 | 執行錯誤 |
| 01:12 | 修正 | `masks.py` | masks.json 寫出時加 `default=`，把 numpy bool/數值轉成 JSON | `Object of type bool is not JSON serializable` |
| 01:13 | 改方法 | `masks.py` | SAM 多候選改選「最大的合理候選」（不含其他部件定位點），DINOv2 相似度只記錄不用來選 | DINOv2 在同一種布料上分不出部件：pilot r_side 的 upper 被選成 5% 的小塊 |
| 01:14 | 新增 | `masks.py` `clean()` | 開運算 1、閉運算 2、補洞、去掉 < 0.2% 的碎塊 | 邊緣雜訊 |
| 01:14 | 新增 | `masks.py` `snap()` | 定位點若落在與 upper 主色 Lab 距離 > 35 的地方（例如飾條），沿該欄往下滑到距離 ≤ 25 | pilot 的 upper 定位點落在紅色飾條上 |
| 01:15 | 新增 | `masks.py` `palettes()/reassign()` | 未指派區塊若顏色只被一張部件圖的調色盤（k-means 8 色，Lab）覆蓋 ≥ 60% 且領先次高者 ≥ 30%，歸給該部件 | pilot 的紅/藍飾條印在 quarter 上卻成為未指派。**副作用**：i2d 的 collar 內襯與部分地面陰影也被歸入（見報告「遮罩存疑(d)」） |
| 01:17 | 結果 | pilot | i2d 合理（未指派 2.5%）；r_side upper 只有 5.2%、未指派 38.6%；r_34 未指派 28.6% | 渲染圖顏色較暗，調色盤對不到 |
| 01:19 | 改方法 | `masks.py` `interior_points()` | 從 i2d 最終遮罩取每部件最多 3 個內部點（距邊 ≥ 15 px，最遠點取樣），作為 r_side 的額外正向點（兩圖已對齊）；r_34 經 mesh 投影後使用 | r_side 未指派降到 12.1%，但 upper 仍破碎 |
| 01:21 | **偏離規格** | `masks.py` `transfer_aligned()/transfer_3d()`、`project.py` | **r_side 直接沿用 i2d 的標籤**（每個 r_side 前景像素取最近的 i2d 前景像素標籤）；**r_34 的每個前景像素（步距 2）從 3/4 相機打到 mesh，再投影到側視相機，若側視看得到同一點就取 r_side 標籤**，看不到的取 r_34 自己的 SAM 結果。各視角自己的 SAM 遮罩保留為對照（sam_iou） | 規格的 Δ_p 比的是「同一部件」在 2D 與 3D 的貢獻，部件定義必須一致；獨立切割的破碎差異會直接變成假的 Δ_p。pilot：r_side 未指派 0.4%、r_34 7.8%（87% 經 mesh 轉移） |
| 01:21 | 修正 | `project.py` | 未擊中時回傳也帶 `inside: False` | 反向投影時的 KeyError 防護 |
| 01:22 | 結果 | minimal / sporty（第一輪） | minimal 的 PerSAM sole 被拒 → 定位點的鞋底線用前景底部 → toe 點落在中底，toe_box = 整條鞋底；sporty 的 eyelet（relaxed）吃掉中段鞋面 | 單色鞋：部件只靠縫線區分 |
| 01:23 | 新增 | `masks.py` `find_sole()` | PerSAM 被拒時，用剪影底部 6% 高度的 3 個正向點（60% 高度負向點）找鞋底，**先找鞋底再放定位點** | minimal：sole 改為 bottom-band points，toe 點回到鞋頭 |
| 01:23 | 改方法 | `masks.py` `segment()` | relaxed（每個候選都含其他定位點）時改選**最小**的候選 | 最大的候選會吞掉鄰近部件 |
| 01:24 | 改方法 | `masks.py` `reassign()` | 調色盤重新指派：不可指派給 sole；只能指派給有接觸（3 px）的部件 | 單色鞋各部件調色盤相同 |
| 01:25 | 改方法 | `masks.py` `keep_seeded()` | 每個部件只保留含定位點/內部點的連通塊；sole 只留最大連通塊 | SAM 一個點會擴散到同布料的所有不相連區塊（minimal：toe_box 出現在 quarter 中間，白飾條被歸入 sole） |
| 01:25 | 結果（定稿） | 三雙 × 3 影像 | 未指派：pilot 2.5 / 0.4 / 6.0%；minimal 34.9 / 34.5 / 22.5%；sporty 22.5 / 22.5 / 28.2%（i2d / r_side / r_34）。r_34 經 mesh 轉移覆蓋：pilot 87%、minimal 47%、sporty 67% | 目視檢查全部疊圖，問題記為「遮罩存疑(d)」：sporty eyelet（中段網布一大塊）、sporty upper（只有後段飾條）、minimal vamp（鞋帶旁碎片）、minimal eyelet（小片）、pilot upper（含 collar 與飾條，規格 collar 屬 counter）、pilot sole（含少量地面陰影） |
| 01:25 | 決定 | pilot `masks/r_side_wb/` | Workbench 側視直接複製 r_side 的遮罩 | 同相機、同輪廓 |

### S3 評分（inpaint.py, score.py）

| 時間 | 類型 | 檔案 | 內容 |
|---|---|---|---|
| 01:26 | 新增 | `inpaint.py` | LaMa（big-lama TorchScript），遮罩外擴 15 px（橢圓核），只取外擴遮罩內的 LaMa 輸出。測試：1024² 一張 1.2 s（含暖機），GPU 0.96 GB |
| 01:27 | 新增 | `score.py` | 5 個 root 模板；64 子集 Shapley（精確、逐模板再平均，並檢查 Σφ = v(N) − v(∅)）；K = 20 同面積隨機連通區塊（前景內測地成長，最後一圈隨機截取到精確面積）；BCa（B = 2000，jackknife 逐一刪模板或刪隨機抽樣）；Δ_p 的 bootstrap 讓兩張影像共用模板抽樣（配對）、隨機抽樣各自重抽 |
| 01:27 | 實作決定 | `score.py` | 鞋帶與未指派像素在所有 v(S) 與隨機對照中保持原樣（不填補） |
| 01:27 | 實作決定 | `score.py` | head 分數 = 該 head 對 CLS 輸出的直接貢獻，經線性化的 ln_post 與 proj，除以完整影像嵌入的範數後與文字嵌入內積（即 s 的加法分解中該 head 的份額）。層號 0 起算（L22 = 第 23 個 block）。驗證：手算 L22 全部 head 加總與模型 attention 輸出最大差 1.4e-6 |
| 01:28 | 執行 | pilot 4 張影像量測開始 | |
| 01:39 | 結果 | pilot 4 張影像量測完成 | 每張 184 次 LaMa + CLIP，各約 51–55 s（另加隨機區塊生成）；全程 01:29:56–01:39:39（約 10 分鐘，含模型載入） |
| 01:41 | 執行 | `score.py analyse`（pilot） | 6 s；Shapley 效率檢查 Σφ = v(N) − v(∅) 通過 |

### 關卡決定（依規格提議值，自動）

| 時間 | 關卡 | 數值 | 決定 |
|---|---|---|---|
| 01:41 | **CP4** 渲染引擎 | pilot 側視 R̃_p 排序 EEVEE vs Workbench：Kendall τ = **0.467**（p = 0.272），門檻 0.8 | τ < 0.8 → 依規格**用 EEVEE**。註：引擎確實影響部件排序（Workbench 的 upper +10.7、eyelet +8.8；EEVEE 的 upper −0.7、eyelet +17.7，×10⁻³） |
| 01:41 | **CP5** δ | pilot 三張 EEVEE 影像 × 6 部件，各自 K = 20 個同面積隨機遮罩 R（模板平均）的變異數，平均後開根號：pooled SD = **0.00854** | **δ = 2 × 0.00854 = 0.0171**，三雙鞋共用 |
| 01:41 | 決定 | 是否繼續跑另兩雙 | 依授權直接繼續 |
| 01:42 | 執行 | minimal、sporty 量測開始（各 3 張影像） | |
| 01:51 | 結果 | minimal、sporty 量測完成 | 01:40:00–01:51:40（約 12 分鐘）；每張 184 次 LaMa + CLIP，51–54 s |
| 01:52 | 執行 | `score.py analyse`（全部） | δ 仍為 pilot 的 0.0171（只用 pilot 計算）；Shapley 效率檢查全部通過 |

### S4 報告（report.py）

| 時間 | 類型 | 檔案 | 內容 |
|---|---|---|---|
| 01:52 | 新增 | `report.py` | 表 A / 表 B（CSV + REPORT.md）、flags.csv、每張影像的 leave-one-out 拼圖 `scores/loo_sheet_<image>.png` |
| 01:52 | 實作決定 | `report.py` | 「遮罩存疑」的四條規則（a relaxed、b 該視角 SAM 與轉移遮罩 IoU < 0.3、c 3/4 視 mesh 轉移覆蓋 < 60%、d 目視）與「未指派高」（> 20%）都在**評分前**寫定；目視的 (d) 清單寫在 report.py 的 `MANUAL` |
| 01:53 | 新增 | `notes.md` | 讀完結果後的人工解讀（REPORT.md §6 會引用）；§5 判定規則未改 |
| 01:53 | 修正 | `report.py` | 拼圖標籤的「−」改成「w/o」（PIL 預設字型無此字元）；未指派表的鞋帶欄改名為「鞋帶（該視角 SAM 偵測）」 |
| 01:53 | 修正 | `run.py` | `--stage score` 量測後接著跑 `score.analyse()` |
| 01:53 | 清理 | `results/part_ablation/_lama_smoke.png` | 刪除 LaMa 冒煙測試圖 |

### 執行時間總計

- S1 對齊與渲染（三雙）：約 10 分鐘（01:02–01:11）
- S2 遮罩：每次全部重跑約 1 分鐘；方法迭代共 7 輪
- S3 量測：10 張影像 × 184 次 LaMa = 1,840 次，約 22 分鐘；分析 6 s
- S4 報告：< 10 s

### 本輪新增或修改的檔案（皆未 commit）

- `KanseiAgents/agents/eval/part_ablation/`：`config.py`、`render.py`、`align.py`、`project.py`、`masks.py`、`inpaint.py`、`score.py`、`report.py`、`run.py`（全部新增）；`setup_eval.ps1`（修改）
- `results/part_ablation/`：`REPORT.md`、`RUN_LOG.md`、`notes.md`、`scores.csv`、`delta.csv`、`heads.csv`、`table_A_side.csv`、`table_B_34.csv`、`flags.csv`、`checkpoints.json`、`_measure_*.log`，以及每雙鞋的 `side/`、`threequarter/`、`masks/`、`scores/`

### 沒做到 / 偏離

- CP2–CP5 依授權自動決定，未經 Sky 目視確認。
- 遮罩方法兩處偏離規格：(1) 改用解剖位置點提示（Sky 同意）；(2) R_side / R_34 的遮罩由 I_2D 標籤轉移而來，不是各自獨立切割（理由見上表 01:21）。
- 規格的 Grounded SAM + DINOv2 備案只在第一版用過，定稿未使用（DINOv2 分不出同布料的部件）。
- minimal、sporty 的部件遮罩品質不足（未指派 22–35%，多個「遮罩存疑」），無法用更多自動方法改善；需要人工修遮罩才能讓這兩雙的部件級結論可靠。

---

## 第二輪：遮罩修正 + 四組 benchmark（2026-12-08，Sky 要求「修正後給各種 benchmark 與完整報告」）

Sky 的選擇（02:1x）：benchmark 四組全做（遮罩方法、填補基準、渲染引擎、判定門檻）；遮罩修正方式 = **Claude 依縫線畫 polygon**（存成可重現的 JSON，標註者記為 Claude）。仍不 commit、不呼叫付費 API。

### 遮罩修正（annotate.py, polygons.json）

| 時間 | 類型 | 檔案 | 內容 | 原因 / 結果 |
|---|---|---|---|---|
| 02:2x | 新增 | `annotate.py` | `grid`（32 px 格線總圖）、`zoom`（局部 CLAHE 提亮、16 px 格線、標影像座標）、`build`（polygons.json → `masks_polygon/<image>/<part>.png`、laces.png、unassigned.png、masks.json、overlay） | 讓 Claude 讀座標畫 polygon，結果可重現 |
| 02:2x | 修正 | `annotate.py` `grid()` | 格線範圍夾在 < 1024 | x = 1024 時 IndexError |
| 02:3x–02:5x | 標註 | `polygons.json` | 九張圖（3 雙 × i2d / r_side / r_34）各自依該圖的縫線畫，**不互相轉移**；依序畫大片再畫小片（後畫覆蓋先畫），最後裁到前景。每張圖建完都看疊圖修正一到兩次（鞋底邊、collar 白色內襯、鞋舌、鞋帶邊） | 第一輪點提示在單色鞋上切錯 |
| 02:5x | 標註決定 | minimal | 鞋頭車線以前 = toe_box；鞋頭與 quarter 之間的小片 = vamp；鞋舌 = vamp；鞋眼片下緣車線到鞋帶 = eyelet；斜向車線之後的後段（含 collar 與後跟片）= counter；三條飾條所在的大片 = upper | 依可見縫線 |
| 02:5x | 標註決定 | **sporty（偏離：無縫線）** | 一體針織鞋面沒有裁片縫線，改依解剖位置：後跟杯到領口最低點 = counter；鞋眼列 = eyelet；最後一個鞋眼之前到 toe_box 之間 = vamp；鞋頭前約 16% = toe_box；其餘 = upper | 無縫線可依 |
| 02:5x | 標註決定 | retro | 白色 collar 內襯與後跟片 = counter（第一輪誤歸 upper）；麂皮鞋頭含下緣護片 = toe_box；尼龍前片到藍飾條前緣 = vamp；藍/紅飾條所在的尼龍 quarter = upper | 規格 collar 屬 counter |
| 02:5x | 結果 | 九張圖 | 未指派：i2d 2.2–4.7%（全是地面陰影），渲染圖 0–0.3%；鞋帶 2.3–20.7%（3/4 視的交叉鞋帶區含其下可見的鞋舌，整塊標 laces） | 疊圖總表 `masks_polygon_sheet.png` |
| 02:5x | 已知限制 | 3/4 視鞋帶 | 交叉鞋帶之間露出的鞋舌沒有逐條切開，整塊算 laces（不填補） | 逐條描太細，影響只在 vamp 面積略小 |

### Benchmark 實作（bench.py, inpaint.py, score.py, bench_report.py, bench_all.ps1）

| 時間 | 類型 | 檔案 | 內容 |
|---|---|---|---|
| 02:5x | 修改 | `score.py` | `measure()` / `load_image()` 加參數 `masks`（遮罩資料夾）與 `out`（分數資料夾），預設值與第一輪相同；`IMAGES` 加 `r_34_wb`。第一輪行為不變 |
| 02:5x | 新增 | `inpaint.py` | 三種基準填補，呼叫方式與 `Lama` 相同：`White`（純白）、`Mean`（外擴遮罩外 15 px 環帶的平均色，環帶在鞋上的部分優先）、`Blur`（高斯模糊 σ = 10 × 1024 / 224 ≈ 46 px，對應 Fong & Vedaldi 2017 在 224 px 用的 σ = 10） |
| 02:5x | 新增 | `bench.py` | 變體表 `VARIANTS`（每個只改一個設定）；`persam`（規格 S2 原文）；`wb`（Workbench 渲染）；`measure`；`analyse`（每變體自己的 δ、四種 δ 規則、與主結果比較：判定一致率、Cohen κ、Spearman ρ、每圖 Kendall τ、正負號一致、尺度比、遮罩 IoU） |
| 02:5x | 實作決定 | `bench.py` | 每個變體用**自己的**分數依規格 CP5 規則重算 δ（填補方法改變分數尺度）；主結果另算 1×/2×/3× SD 與每圖 δ |
| 02:5x | 實作決定 | `bench.py persam` | PerSAM「失敗」= 不合理（`masks.plausible`：佔鞋 0.5–45%、≥ 70% 在鞋上）；備案 Grounding DINO（文字 = 部件英文描述，box ≥ 0.20、前 5 框）→ SAM 框提示 3 候選 → 與部件圖 DINOv2 最像者；重疊給面積較小者；其餘未指派。完全照規格，不做第一輪的任何補救 |
| 02:5x | 結果 | `bench.py wb` | minimal、sporty 補渲染 Workbench 側視與 3/4（pilot 已有）；相機取自 align.json。Workbench 與 EEVEE 輪廓 IoU 0.99982–0.9999，polygon 遮罩直接複製到 `masks_polygon/r_side_wb`、`r_34_wb` |
| 02:5x | 結果 | `bench.py persam` | 規格方法在三雙鞋上都失敗：PerSAM 對鞋面部件幾乎都回傳整片鞋面，依「重疊給較小者」後大多只剩碎片；未指派 52–94%（見報告 §7.2） |
| 02:59 | 執行 | `bench_all.ps1` | 依序量測 polygon → wb → white → mean → blur → persam（point 沿用第一輪 `scores/`）。log：`bench/measure.log` |
| 03:0x | 整理 | `results/part_ablation/round1_point/` | 第一輪（點提示）的 REPORT.md、notes.md、scores/heads/delta/table_A/table_B/flags.csv、checkpoints.json、`_measure_*.log` 移到這裡（移動，未刪除）；圖檔路徑前加 `../` | 新的 REPORT.md 是完整報告，避免混淆 |
| 03:0x | 修改 | `config.py`、`score.py`、`report.py` | 新增 `config.ROUND1`；`score.analyse()` 與 `report.py` 的輸出改寫到 `round1_point/` | 重跑第一輪不會覆蓋新的完整報告 |
| 03:0x | 修改 | `run.py` | 新增 `--stage bench`（annotate build → persam → wb → 各變體量測 → analyse → 報告） | 一個指令重跑第二輪 |
| 03:0x | 新增 | `bench_report.py` | 完整報告產生器（表 A/B、規則摘出、benchmark 總表與各組細表、δ 敏感度、head、遮罩面積、檔案索引、遮罩總圖與 leave-one-out 總圖）；人工解讀放 `bench/discussion.md`，重跑不會被覆蓋 | |
| 03:0x | 修改 | `README.md`（part_ablation） | 加「Status (2026-12-08): round 2」一節 | 交接 |

### 第二輪量測與分析結果

| 時間 | 類型 | 檔案 | 內容 |
|---|---|---|---|
| 02:59–03:17 | 量測 | `scores_polygon/` | 9 張圖 × 184 張（含隨機遮罩），每張圖約 50 s（LaMa） |
| 03:17–03:30 | 量測 | `scores_wb/` | 6 張 Workbench 渲染圖，每張約 50 s |
| 03:30–03:54 | 量測 | `scores_white/`、`scores_mean/` | 每張圖 6–8 s |
| 03:54–04:10 | 量測 | `scores_blur/` | 每張圖約 40 s |
| 04:10–04:22 | 量測 | `scores_persam/` | 部分部件遮罩為空，所以有些圖少於 184 張（144 / 164） |
| 04:2x | 分析 | `bench.py analyse` | 輸出 `bench/cells.csv`、`delta.csv`、`heads.csv`、`mask_iou.csv`、`summary.csv`、`delta_sensitivity.csv`、`bench.json` |
| 04:2x | 結果 | δ | 各變體的 δ（×10⁻³）：polygon 17.34、point 17.08、persam 9.90、mean 12.32、blur 13.02、white 16.87、wb 15.96 |
| 04:2x | 結果 | 主結果 | 承載 4 格（retro r_side/r_34 鞋底、minimal i2d/r_side 鞋底），抵消 1 格（sporty r_side vamp），沒有「轉 3D 後消失」 |
| 04:2x | 結果 | benchmark | 與 polygon 的判定一致率：point 83%（κ 0.62）、blur 72%、white 70%、persam 62%（κ 0.11）、wb 61%、mean 57%；渲染引擎每圖 τ 0.07–0.73，都低於 CP4 的 0.8；δ 改成 1×SD 時判定一致 50%，改成 3×SD 時只剩 1 格承載 |
| 04:3x | 修改 | `bench_report.py` | 加 §6.1 跨變體穩健度表（`robust_table`） |
| 04:3x | 新增 | `bench/discussion.md` | 人工解讀（結論、各 benchmark、結論強度、限制），自動放進 REPORT.md §0 |
| 04:3x | 產出 | `results/part_ablation/REPORT.md` | 第二輪完整報告。未 commit、沒有呼叫任何付費 API |

### Excel 摘要表（2026-12-08 11:xx）

| 類型 | 檔案 | 內容 |
|---|---|---|
| 新增 | `results/part_ablation/ablation_report.xlsx` | 依 `bench/*.csv` 產生，共 11 張工作表：結論與說明、部件總覽、跨變體比較、Δ_2D對3D、Benchmark總表、δ敏感度、參數、全變體明細、Δ明細、遮罩IoU、AttentionHeads。判定一律用公式依「參數」表的 δ 計算，δ 倍數可調整。用 Excel 重算後檢查：4893 個公式、0 個錯誤；360 格在四種 δ 規則下的判定與 cells.csv 完全一致，Δ 判定的數量也與 delta.csv 相同 |
| 工具 | 暫存資料夾 `make_xlsx.py`、`pylib/openpyxl` | openpyxl 裝在暫存資料夾，沒有動到 `.venv-eval`；產生腳本沒有放進專案 |

## 第三輪：分數改正、不設門檻（2026-12-08 下午）

Sky 質疑「幾乎全是不影響」、「拿掉整雙鞋 CLIP 反而更高」、「隨便擦一塊比擦部件影響更大」。檢查結果如下。

### 檢查（暫存腳本 diag.py，數據存成 `bench/round2_check.json`）

| 項目 | 結果 |
|---|---|
| 舊分數（與 root 句的相似度）在六部件全拿掉時 | sporty 三張圖都上升（+13.6 到 +36.9 ×10⁻³）；與「a sneaker」的相似度也一起上升（+51 到 +76） |
| 六部件全拿掉的圖，CLIP 判成哪個 root | 9 張中 8 張判成 minimal：填補出來的是一雙「乾淨風格的鞋」（Sky 指正：不只是「乾淨的圖」） |
| 隨機擦一塊 > 擦部件 | 同一個原因：擦得越多越「乾淨」，與部件無關 |
| CLIP 認不認得原鞋 | sporty 0.67–0.78；retro 0.19–0.33（3/4 視判成 sporty）；minimal 0.14–0.28（三張都判成 sporty） |
| 結論 | 第二輪分數量的主要是「像不像乾淨的鞋」，判定不能用；這個問題在跑完整個 ablation 前沒有檢查到 |

### Sky 的決定

- 分數 = 與「帶 root 字的句子」的相似度 − 與「同一句去掉 root 字」的相似度，5 組配對模板（維持 5 個）
- 不設門檻、不貼判定標籤：只列效果、95% 區間與排名
- 完全拿掉同面積隨機遮罩對照
- CLIP 認不出 root 的鞋照算，但標註
- 主結果與全部 benchmark 重跑；舊結果移到另一個資料夾保留

### 變更

| 類型 | 檔案 | 內容 |
|---|---|---|
| 移動 | `round2_rtilde/` | 第二輪的 REPORT.md、bench/（13 個檔，資料夾本身被其他程序鎖住，所以逐檔移動）、ablation_report.xlsx、三雙鞋的 `scores_{polygon,persam,mean,blur,white,wb}/`；報告的相對連結仍有效 |
| 備份 | `round2_rtilde/code/` | 改動前的全部程式（含 report.py、舊 score.py），可重現第一、二輪 |
| 修改 | `score.py` | 改寫：配對模板 `PAIRS`；`Clip.text()` 回傳「root 句 − 原句」方向；`Clip.recognise()` 算原圖在 5 個 root 上的機率；`measure()` 不再做隨機遮罩，存 `p_roots`；統計改為 `ci()`（5 個模板 bootstrap BCa）與 `loo()`；刪除 judge、rtilde_ci、舊 delta_ci、random_region、analyse、run_all |
| 修改 | `config.py` | 加 `ROOTS`（取自 agents/translator/ontology.py）；刪除 `ROUND1` |
| 刪除 | `report.py` | 第一輪報告產生器，依賴舊分數；副本在 `round2_rtilde/code/` |
| 修改 | `bench.py` | 分數資料夾改成 `style_<variant>`（point 也重新量）；分析改成 R_p、區間、排名、Δ、六部件全拿掉的下降、root 機率；變體比較改為相關、正負號一致、排序 τ、第一名一致、尺度比；刪除 δ、判定、κ |
| 修改 | `bench_report.py` | 改寫成第三輪報告（分數檢查、表 A/B、排序、benchmark、方向表） |
| 修改 | `run.py` | stage 改為 render / masks / measure / report |
| 修改 | `bench_all.ps1` | 依序量 polygon、point、persam、mean、blur、white、wb |

### 自行檢查時發現的錯誤（已修正）

| 時間 | 問題 | 修正 |
|---|---|---|
| 16:3x | 看 leave-one-out 圖時發現：minimal 拿掉 eyelet 後鞋帶也不見了。填補遮罩外擴 15 px 蓋到了鞋帶，違反「鞋帶與未指派像素不填補」（第一、二輪都有這個問題） | `score.py`：填補後把原圖的 laces + unassigned 像素貼回。停掉已跑一半的量測（log 改名 `bench/measure_aborted_laces.log`），全部重跑 |

### 第三輪量測與結果

| 時間 | 類型 | 內容 |
|---|---|---|
| 16:32–16:50 | 量測 | `bench_all.ps1`：7 個變體共 60 張圖，每張 64 個子集，約 17–21 s/張（LaMa）；log 在 `bench/measure.log` |
| 16:5x | 分析 | `bench.py analyse` → `bench/cells.csv`、`images.csv`、`delta.csv`、`heads.csv`、`summary.csv`、`mask_iou.csv`、`bench.json` |
| 16:5x | 檢查 | retro、sporty 拿掉整雙鞋時，7 個變體的風格分數都下降（retro +26 到 +76、sporty +9 到 +54 ×10⁻³）；minimal 用 mean / blur / white 填補時，2D 拿掉整雙鞋反而更 minimal（−2 到 −8）。CLIP 把 minimal 三張原圖、retro 的 3/4 視判成 sporty |
| 16:5x | 檢查 | sporty 3D 側視的鞋底：單獨拿掉只降 +3.6，但 Shapley φ 是 16.7（最高），表示多個部件重複帶 sporty 感；報告兩者並列 |
| 17:0x | 修正 | `bench_report.py` §1 的敘述原本寫「root 句與 a sneaker 的相似度一起上升」，與表不符（retro 的 root 句相似度是下降），改成正確敘述 |
| 17:0x | 產出 | `bench/discussion.md`（解讀）、`REPORT.md`（第三輪完整報告）、`ablation_report.xlsx`（12 張工作表，無門檻、無判定；用 Excel 重算檢查：2454 個公式、0 個錯誤，排名公式 360 格與 Python 一致） |
| — | 主要結果 | retro：upper（φ 31.7 / 21.1 / 19.9）與 sole 前兩名，toe_box ≈ 0。sporty：sole 的 φ 在三張圖都第一，其次是 vamp。minimal：只有 sole 一致為正，拿掉 upper / eyelet 反而更 minimal。沒有部件轉 3D 後一致減弱。與主結果的 ρ：Workbench 0.84、white 0.81、point 0.70、blur 0.70、mean 0.59、persam 0.34 |
| — | 未做 | 沒有 commit；沒有呼叫任何付費 API |

## 2026-12-08 第四輪：換成 CLIP 認得出的鞋、三雙鞋比較

### Sky 的要求與決定

- 「若都判斷錯誤就應該重跑一雙新的鞋子出來，而不是就放著讓 CLIP 繼續錯下去」；另外要知道三雙鞋比較起來，哪些部件對該風格有多大程度的影響
- retro：換成既有的 `design_retro_colorful_20261105-233348`（第三輪 retro_chic 的 3/4 視被判成 sporty）
- minimal：在 UI 重新生成一雙（付費：gpt-image-2 + Meshy，Sky 同意）
- 構圖：維持現狀（鞋佔畫面 90–99%），把「留白讓 CLIP 偏 minimal」寫進限制
- 比較：三雙鞋各部件對自己 root 風格的影響大小並列

### 選鞋與生成

| 時間 | 類型 | 內容 |
|---|---|---|
| 17:xx | 檢查 | 現有 98 雙設計用 CLIP 判 root（scratchpad `recog.json`）；4 雙候選做 align 後看三張圖：retro_colorful 0.60 / 0.52 / 0.40（三張都判 retro）；minimal 沒有一雙三張都被認出（3/4 視都輸給 sporty 或 classic） |
| 18:0x | 生成 | 在 UI（127.0.0.1:5000）跑一次 minimal：Your take 用 CLIP 給 5 組參考圖打分，選 minimal 機率 ≥ 0.6 的 1:p2、1:p3、2:p1、4:p1、4:p2（3:p3、5:p5 也 ≥ 0.6，但是黑色針織鞋面，像跑鞋，不選）；feature 圖也用 CLIP 打分，選最高的 streamlined（0.69，與另兩雙的 colorful / modern 不同）；US M 9、low-top |
| 18:13 | 結果 | `design_minimal_streamlined_20261208-181344`：白色皮革無鞋帶 slip-on，後跟灰色麂皮片。2D 原圖 CLIP minimal 0.80；Meshy 模型 18:17 完成 |
| 18:2x | 檢查 | align IoU 0.953。CLIP：2D 0.80（minimal）、3D 側視 0.46（minimal）、3D 3/4 視 0.22（判成 sporty 0.29，fashionable 0.28，三者接近隨機）。26 雙舊 minimal 在 3/4 視也都認不出，判斷是 CLIP 對 3/4 視 minimal 的限制，不再花錢重生；報告中標註 |
| — | 注意 | 這雙鞋沒有鞋帶也沒有 eyelet：polygon 不畫 eyelet（面積 0），三雙鞋比較裡 minimal 的 eyelet 為空。部件圖生成器還是畫了一條 eyelet（實際不存在），只影響 point / persam benchmark |

### 變更

| 類型 | 檔案 | 內容 |
|---|---|---|
| 移動 | `round3_style/` | 第三輪的 REPORT.md、ablation_report.xlsx、bench/ 全部檔案；sporty 的 `style_*` 另複製一份到 `round3_style/sporty_scores/`（重量會覆蓋）。retro_chic、minimal_light 的資料夾留在原處不動 |
| 修改 | `config.py` | DESIGNS / PILOT 換成 retro_colorful、minimal_streamlined、sporty_modern（備份在 scratchpad `config.round3.py`） |
| 新增 | `polygons.json` | retro_colorful 與 minimal_streamlined 三張圖的縫線多邊形（Claude 依放大圖逐張畫）；2D 的鞋底只畫到大底底部，地面陰影留為未指派（與其他 2D 一致） |
| 修改 | `bench.py` | 新增 `across()`、`ratio_ci()`：每雙鞋 × 部件，三張圖平均的 φ、R、佔比（φ ÷ 六部件全拿掉的下降）與 BCa 區間、鞋內排名、跨鞋排名、兩雙鞋相減；`analyse()` 寫 `bench/across.csv`、`across_shoes.csv`、`across_pairs.csv` |
| 修改 | `bench_report.py` | 第四輪報告：§1 換鞋原因（讀 `round3_style/bench/images.csv`）、新 §4 三雙鞋比較，其餘節號 +1（備份在 scratchpad `bench_report.round3.py`） |
| 新增 | scratchpad `make_xlsx.py`、`xlsx_text.json` | Excel 改成第四輪：新增「三雙鞋比較」「比較明細」，「第二輪檢查」換成「換鞋原因」（讀 `round3_style/bench/images.csv`）；第三輪版本備份為 `make_xlsx.round3.py`、`xlsx_text.round3.json` |
| 修改 | `README.md`（part_ablation） | 只在檔尾新增「Status (2026-12-08): round 4」 |

### 第四輪量測與結果

| 時間 | 類型 | 內容 |
|---|---|---|
| 18:0x | 遮罩 | retro_colorful：polygon 三張（`annotate.py build`）、point（`masks.run`）、PerSAM、Workbench 渲染（剪影 IoU 0.9998）。PerSAM 多數部件失敗（與第三輪相同） |
| 18:15–18:31 | 量測 | retro_colorful、sporty 的 7 個變體（sporty 程式與輸入沒變，為一致重量）；log `bench/measure.log` |
| 18:2x | 修正 | 2D 的鞋底多邊形只畫到大底底部，讓地面陰影留為未指派（與其他 2D 一致）；retro_colorful 的 polygon 變體在 18:31 重量 |
| 18:2x–18:31 | 遮罩 | minimal_streamlined：polygon 三張（沒有 eyelet）、point（在全白鞋上大多失敗，還畫出不存在的鞋帶與鞋眼片）、PerSAM、Workbench（0.9999） |
| 18:32–18:38 | 量測 | minimal_streamlined 的 7 個變體；全程 0 個錯誤 |
| 18:4x | 修正 | `bench.across()`：主結果沒有的部件（minimal 的 eyelet）在所有變體都留空，避免 point / PerSAM 畫出的假 eyelet 進入比較 |
| 18:4x | 分析 | `bench.py analyse` → `bench/*.csv`（含新的 `across*.csv`）；`bench/discussion.md`（第四輪解讀）；`bench.py report` → `REPORT.md` |
| 18:5x | Excel | `ablation_report.xlsx`（14 張工作表）；用 Excel 重算：2789 個公式、0 個錯誤；「三雙鞋比較」的值與 Python 一致，各鞋 φ 合計 = 六部件全拿掉的下降（68.0 / 30.9 / 43.3） |
| — | 檢查 | 主結果九張圖拿掉六部件都下降；minimal 3/4 視的下降區間包含 0（+8.4 [−6.2, +23.0]），與 CLIP 認不出一致。Benchmark 與主結果的 ρ：blur 0.82、mean 0.82、white 0.79、Workbench 0.74、point 0.64、persam 0.14 |
| — | 主要結果 | 最依賴部件的是 retro（六部件合計 68，sporty 43、minimal 31）。三雙鞋的鞋底都是第一名且大小相近（約 20–23），佔比 minimal 64%、sporty 47%、retro 34%。retro 的 upper、counter、toe_box 明顯大於另兩雙（區間不含 0，各變體一致）。sporty 相對最依賴 vamp（換方法後不穩定）。minimal 除鞋底外單獨拿掉任何部件反而更 minimal |
| — | 花費 | 一次 UI 生成（gpt-image-2 設計圖 + 正/後/底視圖 + 六張部件圖，Meshy 一個模型）；Lead 走 Claude Pro 的 `claude -p` |
| — | 未做 | 沒有 commit |

### 2026-12-09：Shoe-CLIP 論文評估（計畫，未實作）

| 時間 | 類型 | 內容 |
|---|---|---|
| — | 閱讀 | 讀 Shoe-CLIP 論文（IEEE Access 2026）：pypdf 裝在 scratchpad `pylib`，沒有動到 `.venv-eval` |
| — | 盤點 | 側視訓練資料：VLM 判定為側視且已通過的網路圖 615 張（搜尋字詞多是性能語彙，幾乎沒有風格標籤）＋ UI 生成的設計圖 198 張；GPU 為 RTX 4060 Ti 8 GB |
| — | 決定 | 使用者：只用側視圖（2D 與 3D 側視渲染），不用 3/4 視角；主題仍是部件對風格的影響（不是 2D→3D 保真度） |
| — | 新增 | `notion_shoe_clip_evaluation.md`：可貼到 Notion 的階層式文件，內容包含論文概要、優勢、不能全用的原因、採用對照表、新評估機制、步驟與待決定事項 |
| — | 未做 | 沒有訓練、沒有花費、沒有 commit |
| — | 決定 | 使用者：部件影響改用「完整 − 只拿掉該部件」（不再用 Shapley 當主結果）；可用 Serper 補爬側視圖；不下載 UT Zappos50K（解析度低）；描述文字用 OpenAI 視覺模型產生；人工盲評先由使用者 1 人評分 |
| — | 檢查 | 第四輪 polygon 結果中 LOO 與 φ 的部件排名：三雙鞋的第一名都是 sole，ρ = 0.70（minimal）、0.83（retro）、0.83（sporty） |
| — | 新增 | `human_rating/`：盲評評分包。46 張側視圖（3 雙 × 2 視角 × 完整／單一部件拿掉／全拿掉；minimal 無 eyelet），加上 5 張隱藏重複，共 51 張，以 seed 20261209 打亂；每張評 retro / minimal / sporty（0–10 分）。包含 `評分表.xlsx`（Excel 重算：1 個公式、0 個錯誤）、`images/R01–R51.png`（同一雙鞋同一視角用相同的裁切框）、`key/key.csv`。產生腳本：scratchpad `make_rating.py` |
| — | 修改 | `notion_shoe_clip_evaluation.md`：6.2 改成「拿掉後掉多少」並說明為什麼不用 Shapley；6.3 加入評分包；第 7 節改成 Serper ＋ OpenAI，並說明「風格由誰標」；第 8 節勾選已定事項（舊版備份在 scratchpad `notion_shoe_clip_evaluation.v1.md`） |

### 2026-12-09：風格 CLIP 訓練資料（測試規模，使用者同意上限 10 美元）

| 時間 | 類型 | 內容 |
|---|---|---|
| — | 新增 | `KanseiAgents/agents/eval/style_clip/crawl.py`（Serper 搜尋＋下載、重用搜尋快取、VLM 篩選＋OpenAI 描述、費用帳本與 10 美元自動停止）與 `sideview.py`（本機 CLIP 側視預篩，取最高分的標籤，不設門檻）。輸出都在 `results/style_clip/train_data/`，沒有寫入共用的圖庫或 assets |
| — | 檢查 | 側視預篩對照現有圖庫的 VLM 視角：VLM 判側視的保留 72%，判斜側的篩掉 46% |
| — | 搜尋 | 新查詢 150 次（每種風格 × 5 個 L2 × 6 種句型；classic 多 2 輪）。第一輪後 Serper 額度用完，使用者更新金鑰後繼續；中間改用以前已付費、查詢含單一風格字的搜尋快取（免費） |
| — | 規則 | 只收 VLM 判為「側視、單隻鞋、通過篩選」的圖；描述由 gpt-4.1-mini 依論文模板逐部件撰寫，並盲判 5 選 1 的風格；**只有與搜尋字詞的風格一致才收**；投票圖（Your take）用網址和完全相同的雜湊排除 |
| — | 修正 | 試跑時投票圖排除用 phash 距離 ≤ 6，28 張中有 25 張其實是不同的鞋（去背後的側視鞋雜湊太接近）；改成網址比對加上雜湊完全相同，誤判的圖重新處理（篩選結果走快取，不重複付費）。舊紀錄備份在 `vet_log.pilot.jsonl` |
| — | 結果 | classic 60、minimal 60、sporty 60、retro 60、**fashionable 11**。fashionable 被 GPT 判為 classic 32、sporty 20，和搜尋字詞一致的極少 |
| — | 花費 | 約 6.58 美元（gpt-4o-mini 篩選約 1,300 次，佔大部分；gpt-4.1-mini 描述約 560 次；Serper 152 次以每次 3 credits 的上限估算） |
| — | 未做 | 尚未訓練；fashionable 的處理待使用者決定；沒有 commit |

### 2026-12-09：fashionable 改用 "fashion" 搜尋的試跑（使用者同意）

- 原因：fashionable 只收到 11/60。先前 70 張寫過描述的圖中，GPT 只判 11 張為 fashionable（classic 32、sporty 20、minimal 5、retro 2）。主因是 L2 詞把搜尋結果拉向其他風格（classy→classic、athletic→sporty）。
- 程式改動（`KanseiAgents/agents/eval/style_clip/crawl.py`，備份在 scratchpad `crawl.before_fashion.py`）：
  - 新增第 9 輪試跑查詢：`"{l2} fashion sneaker side view"`（5 個釘選 L2），以及兩個不帶 L2 的查詢：`"fashion sneaker side view"`、`"designer fashion sneaker side view"`。
  - 標籤仍是 fashionable，GPT 五選一的題目不變，必須答 fashionable 才收。
  - 搜尋迴圈抽成 `run_queries()`。
  - `vet` 加 `--only-round`，這次只篩第 9 輪的候選。
- 結果：
  - 7 次查詢 → 下載 52 張 → CLIP 判為側視 27 張 → VLM 通過 16 張 → 寫描述 15 張 → GPT 判為 fashionable 4 張（另有 1 張與已收的圖重複）。
  - 同意率 4/15＝27%（Wilson 95% CI 約 11%–52%）；先前 11/70＝16%（約 9%–26%）。兩個區間重疊，樣本太小，無法確定比較好。
  - 收進的 4 張都是設計感強的鞋：厚底、魔鬼氈帶、彩色波浪拼接、做舊厚底帆布。
  - 查詢 "classy fashion" 和 "narrow fashion" 都沒收到圖；收到圖的是 "cool fashion"（2 張）、"athletic fashion"（1 張）、"designer fashion"（1 張）。
- fashionable 目前 15/60。花費約 6.58 → 6.745 美元，這次約 0.16。
- 尚未決定是否繼續補；尚未訓練；沒有 commit。

### 2026-12-09：fashionable 用 "fashion" 繼續補（使用者同意補到 60）

- 程式：`crawl.py` 的 `FASHION_ROUNDS` 加入第 10–22 輪查詢（每輪是 5 個 L2 套用模板，加上 2 個不帶 L2 的查詢，例如 designer、luxury、runway、fashion house、fashion week）。備份在 scratchpad `crawl.before_fashion_fill.py`。逐輪執行的腳本在 scratchpad `fill_fashion.sh`。
- 進度：第 10–14 輪 15→27 張；第 15–22 輪 27→45 張。每輪收的張數遞減，最後幾輪每輪只收約 1 張。
- 第 9–22 輪合計：寫描述 172 張，GPT 判為 fashionable 34 張（20%，95% CI 約 14%–26%）。其餘判為 classic 65、sporty 34、minimal 24、retro 15。和用 "fashionable" 搜尋的 16% 差不多，看不出明顯改善。
- 收進的 34 張中，25 張來自不帶 L2 的查詢，只有 9 張來自帶 L2 的查詢（cool 5、futuristic 2、athletic 1、narrow 1、classy 0）。
- 抽看預覽（scratchpad `fashion_fill.png`）：
  - 大多是設計師款：厚底、老爹鞋、高筒綁帶、金屬或鱷魚皮材質。
  - 有幾張帶明顯的品牌印花（monogram）。
  - 約 4 張有淺灰矩形背景沒有去乾淨。
  - 有 1 張是露趾網布短靴，不算球鞋。
- fashionable 目前 45/60。花費約 8.38 美元（這次 7.22→8.38）。因為剩下的預算可能不夠補滿 15 張，所以先停下來問使用者。尚未訓練；沒有 commit。

### 2026-12-09：風格 CLIP LoRA 微調（使用者同意 fashionable 用 45 張訓練）

- 新程式：`KanseiAgents/agents/eval/style_clip/train.py`，在 `.venv-eval` 執行。有三個步驟：split、train、eval。
- 切分（seed 20261209）：每種風格 10 張測試、5 張驗證、其餘訓練（classic、minimal、retro、sporty 各 45 張；fashionable 30 張）。結果在 `results/style_clip/model/split.json`。
  - 測試集只用在最後的評估，不參與早停或任何選擇。
- 描述文字過長：描述範本中位數約 112 個 CLIP token，CLIP 只保留 77 個，原本會把鞋跟、鞋底那幾句截掉。
  - 改法：每筆文字都以 "The overall style is X." 開頭，後面接部件句子，加到 77 token 為止。訓練時每一步重新隨機排列部件句子，驗證時照原順序。
- 模型：open_clip ViT-L/14（laion2b）。LoRA rank 16、alpha 32，只加在兩個塔的 MLP 層，共 72 層、5.41M 個可訓練參數，其餘凍結。
  - 注意力的 out_proj 沒有包 LoRA：nn.MultiheadAttention 會直接讀它的權重，包了也不會生效。
  - 修正：LoRA 包裝需要提供 `weight` 屬性，因為 open_clip 會讀 mlp.c_fc.weight.dtype。第一次執行就是因此當掉。
- 訓練設定：AdamW、lr 1e-4（論文的 5e-6 是全參數微調用的）、wd 0.1、batch 32、OneCycle、bf16。圖片增強：水平翻轉，以及隨機裁切 0.85–1。
  - 早停 patience 7（同論文），看驗證集的對比 loss。
- 結果：驗證 loss 從 0.666 降到 0.395，最佳在第 14 輪，第 21 輪早停。
  - 顯示卡記憶體峰值 10.2GB，超過 8GB，有用到 Windows 共用記憶體，每輪約 70 秒，總共約 25 分鐘。
  - 權重在 `results/style_clip/model/lora.pt`，紀錄在 `train_log.json`、`train_console.log`。
- 測試集 50 張（每種風格 10 張）的風格分類正確率：

| 比對方式 | 原始 CLIP | 微調後 | 成對 McNemar（只有微調對／只有原始對，p） |
|---|---|---|---|
| 文字提示 "a photo of a {style} style sneaker" | 35/50 = 70%（CI 56–81%） | 37/50 = 74%（60–84%） | 5 / 3，p = 0.73 |
| Your take 投票圖的風格中心（每種 25 張） | 30/50 = 60%（46–72%） | 34/50 = 68%（54–79%） | 5 / 1，p = 0.22 |
| 訓練圖的風格中心 | 34/50 = 68%（54–79%） | 37/50 = 74%（60–84%） | 3 / 0，p = 0.25 |

- 解讀：三種比對方式微調後都略好，但差距在 50 張的雜訊範圍內，不顯著。這和論文一致：論文中原始 CLIP 的排序能力本來就不差，微調主要改善的是校準（MAE）。
  - 測試標籤是「搜尋字詞且 GPT 盲選同意」，所以這裡量的是和 GPT 標註的一致程度，不是和人的判斷一致。真正的驗證要等使用者完成盲評評分表。
- 結果檔：`results/style_clip/model/eval_test.json`，內含混淆矩陣和每張圖的預測。沒有新的 API 花費（仍約 8.38 美元）。沒有 commit。

### 2026-12-09：Your take 參考圖是否能分群（機制 1 可行性，只做分析）

- 問題：使用者提議先把參考圖分群，再用群內的代表圖（medoid）作為「接近程度」的比較對象。這次只檢查本專案的資料能不能做到。
- 方法：每種風格 25 張 Your take 投票圖，用原始 CLIP 和微調 CLIP 的影像向量計算餘弦距離。用 k-medoids（PAM，20 次隨機起點）分群，k 從 2 到 6，取平均輪廓係數（silhouette，Rousseeuw 1987）最高的 k。再做 200 次 bootstrap，看每群的代表圖被重新選中的比例。程式和結果在 `results/style_clip/analysis/poll_clusters.{py,json}`。
- 結果：
  - 各風格在各 k 下的平均輪廓係數只有 0.04–0.16。依 Kaufman & Rousseeuw（1990）的慣用解讀，0.25 以下屬於「沒有實質的分群結構」。
  - 最佳 k 在原始 CLIP 和微調 CLIP 之間不一致：classic 6 vs 5、minimal 5 vs 2、retro 2 vs 3。
  - 代表圖在 bootstrap 中被重新選中的比例只有 16%–64%。
  - 參考圖兩兩相似度：平均約 0.51–0.59，範圍約 0.31–0.90。
- 解讀：這 25 張圖是連續地散開，不是幾個清楚的群。用整張圖的 CLIP 向量分群後，選出的代表圖不穩定，資料稍有變動就會換一張。沒有修改任何檔案，也沒有花費。

### 2026-12-10：機制 1，部件消融改以 Your take 選圖為比較對象（使用者要求）

- 新程式：`KanseiAgents/agents/eval/part_ablation/yourtake.py`（在 `.venv-eval` 執行，約 3 分鐘，無花費）。輸出在 `results/part_ablation/yourtake/`：`effects.csv`、`per_pick.csv`、`context.csv`、`robustness.csv`、`yourtake.json`。
- Your take 選圖取自各設計 session 的 `poll_answer` 事件：retro_colorful 1 張（set1/p2，session 3cbc515b）；sporty_modern 2 張（set1/p2、set3/p3，session 222f8cef）；minimal_streamlined 5 張（set1/p2、set1/p3、set2/p1、set4/p1、set4/p2，session 313ebe63）。
- 檢查：三雙鞋的生成參考圖（prompt 的 REFERENCES，來自 feature 步驟的圖庫圖）都不是 Your take 選圖之一。
- 方法：
  - 只用 2D 設計圖（i2d），重用第四輪已存的拿掉部件圖（`style_<fill>/i2d/loo_*.png`、`all_parts_filled.png`），沒有重新填補。
  - 分數 s(X) = X 與各選圖 CLIP 影像向量餘弦相似度的平均；部件效果 R_p = s(完整) − s(拿掉 p)。
  - 所有圖都合成白底、裁到鞋子外框、補成正方形（拿掉部件的圖用完整圖的外框，確保成對）。
  - 變異：64 組測試時增強（翻轉＋裁切 0.85–1，同風格 CLIP 訓練），完整圖與拿掉部件的圖用同一組增強；報告平均與 2.5–97.5% 範圍（量測範圍，不是對參考圖抽樣的信賴區間）。
  - 對照欄（check）：s(X) 再減去與其他四種風格 100 張投票圖的平均相似度，去掉「仍像一雙完整的鞋」的成分。
  - 穩健性：填補方法 LaMa（主）／平均色／模糊／白色 × 原始 CLIP（主）／微調 CLIP，部件排名對主結果的 Spearman ρ。
  - 不設門檻。
- 結果（原始 CLIP、LaMa、64 組增強平均）：
  - retro：完整設計圖與選圖相似度 0.84（同風格未選的圖 0.58）。upper +0.089 第一、vamp +0.027 第二；六部件全拿掉 +0.445。跨填補 ρ 0.66–0.89。
  - minimal：0.73（未選 0.62）。sole +0.035 第一，其他部件都在 ±0.007 內；全拿掉 +0.310。跨填補 ρ 0.4–0.7。選圖 set2/p1 去背壞掉（只剩鞋底一角），sole 效果在這張是 −0.12，與其他四張（+0.04～+0.08）方向相反。
  - sporty：0.54（未選 0.51、其他風格 0.50），設計圖本來就不像選圖；全拿掉 +0.006（範圍 −0.025～+0.030），多數部件拿掉反而更像選圖。跨填補 ρ 0.2–0.3。這雙鞋的結果不可解讀。
- 注意：未增強的單次值有 2 格落在增強範圍外（retro vamp、minimal vamp），主結果改用增強平均。
- 沒有 commit。

### 2026-12-10：重生 sporty，完成 Your take 消融（使用者同意花費，Your take 由 Claude 代選）

- 原因：舊 sporty（11-06）和它的選圖幾乎不像（相似度 0.54，同風格未選的圖 0.51），六部件全拿掉也幾乎不變，結果無法解讀。
- 代選 Your take：在 sporty 25 張投票圖上算 CLIP 的 sporty 機率，看圖後選三張明確是跑鞋的：set4/p1（0.92）、set5/p3（0.61）、set1/p1（0.53）。沒選健走鞋 set1/p2、花朵鞋 set1/p5、魔鬼氈帶鞋 set3/p1。
- UI（127.0.0.1:5000，內建瀏覽器）：session `faea1213`；root sporty → Your take 1:p1、4:p1、5:p3 → feature 選 modern（五張 feature 圖和選圖的相似度：modern 0.66 最高，其他 0.54–0.60）→ US M 9、low-top → Generate。
- 結果：`design_sporty_modern_20261210-211546`，黑紅針織跑鞋，可見氣墊。它和選圖的相似度 0.66，同風格未選的圖 0.54，其他風格 0.53。Meshy 模型照 UI 流程自動排程；機制 1 只用 2D。
- 花費：一次 UI 生成（gpt-image-2 設計圖與附圖，Meshy 一個模型；feature 找圖用 Serper／OpenAI；Lead 走 Claude Pro）。
- 遮罩：`polygons.json` 新增這雙鞋 i2d 的多邊形（只畫 i2d；備份在 scratchpad `polygons.before_new_sporty.json`）。修過一次，讓鞋頭和 vamp 不要蓋到鞋底。面積：upper 25%、vamp 8%、toe_box 4%、counter 14%、eyelet 4%、sole 38%；鞋帶 4%；未指派 4%（地面陰影）。
- 程式（`yourtake.py`，第一版備份在 scratchpad `yourtake.run1.py`）：
  - PICKS 的 sporty 換成新鞋。
  - 新增 `EXTRA`：只在這支程式裡把新鞋加進 `C.DESIGNS`，`config.py` 和第四輪不受影響。
  - 新增 `prepare()`：用 annotate.build 建遮罩，再用 score.measure 對 i2d 跑 4 種填補。
  - 排名和穩健性改用 64 組增強的平均，不再用未增強的單次值。
- 舊結果移到 `yourtake/run1_old_sporty/`（只有輸出檔）。
- 結果（`yourtake/REPORT.md`）：
  - retro 在 8 種組合的第一名都是 upper（+0.086～+0.103）。
  - 新 sporty 在 8 種組合的第一名都是 sole（+0.039～+0.074），全拿掉 +0.140。
  - minimal 的第一名不穩定（sole、vamp、upper 輪流），只有全拿掉的下降（+0.14～+0.37）可信。
- 沒有 commit。

## Your take 消融結果整理成 Excel（2026-12-10）

- 新增 `yourtake/yourtake_ablation.xlsx`，共 8 張工作表：結論、主結果、8種組合、逐張選圖、相似度、圖片、全部數據、欄位說明。
- 「全部數據」放 `effects.csv` 的 168 列原始量測值（藍字）；其他表用公式查表（綠字）。排名、第一名、第一名次數、範圍都是公式，沒有門檻也沒有判定。
- 用 Excel 重算：687 個公式、0 個錯誤。核對結果：
  - 「主結果」21 列的效果和排名都和 `effects.csv` 的 R_mean、R_rank 一致。
  - 「逐張選圖」各列的平均和 R_value 的差都在 1e-7 以內。
  - 「結論」的數字和 `yourtake/REPORT.md` 相同。
- 用 PDF 輸出看過版面：「圖片」表放了設計圖、拿掉第一名部件的圖、六部件全拿掉的圖和各張選圖的縮圖。
- 產生腳本放在 scratchpad `make_yourtake_xlsx.py`（openpyxl 在 scratchpad `pylib`），沒有放進專案。
- RUN_LOG 備份在 scratchpad `RUN_LOG.before_yourtake_xlsx.md`。
- 沒有 commit。

## Excel 新增「消融圖」工作表（2026-12-10）

- `yourtake/yourtake_ablation.xlsx` 新增第 9 張工作表「消融圖」。三雙鞋各一個區塊，包含：
  - 原圖。
  - 「替換區」列：藍色標出實際被替換的像素，也就是部件遮罩外擴 15 px，再扣掉鞋帶與未指派區，和 `score.measure` 的做法相同。
  - 4 種填補（LaMa／平均色／模糊／白色）各一列，每列有 6 個單一部件拿掉的圖和六部件全拿掉的圖，共 105 張縮圖。
  - 每列圖下方用公式帶出該圖的效果（原始 CLIP）。
- minimal 沒有 eyelet，那一欄標「無此部件」。
- 用 Excel 重算：771 個公式、0 個錯誤。用 PDF 看過版面。
- 產生腳本：scratchpad `make_yourtake_xlsx.py`（上一版備份 `make_yourtake_xlsx.v1.py`），新增的區塊也另存成 `yt_ablation_block.py`。
- RUN_LOG 備份在 scratchpad `RUN_LOG.before_yourtake_xlsx2.md`。
- 沒有 commit。

### 2026-12-11：測試——機制 1 改用同風格投票圖分群的代表圖當比較對象（不進 pipeline）

- **使用者決定**：
  - 主結果用 12-09 的分群程序（原始 CLIP、k-medoids、k 取輪廓係數最高的值），另外加 200 次重抽樣。
  - 各群等權。
  - 排除 minimal 的 set2/p1。
  - 不做「和全部投票圖平均」的對照組。
  - 這只是測試，不加入目前的 pipeline。
- **新增（全部在 `test_medoid/`）**：
  - `medoid_test.py`（import `yourtake.py` 的框架、編碼器和增強，只讀不改）。
  - `effects.csv`、`bootstrap.csv`、`medoids.csv`、`per_medoid.csv`、`k_choice.csv`、`medoid_test.json`、`run.log`、`medoids.png`、`REPORT.md`。
  - 第一次執行後加入逐張代表圖拆解，再重跑一次；其他輸出和第一次完全相同。第一次的輸出移到 scratchpad `medoid_run1_identical/`，程式第一版備份在 scratchpad `medoid_test.v1.py`。
- **只讀取**：既有的消融圖 `<設計>/style_*/i2d/`、投票圖、`yourtake/effects.csv`（比較用）。`yourtake/`、Excel、`KanseiAgents/` 都沒有修改。沒有花費。
- **結果**：
  - 分群：retro k=4、sporty k=4、minimal k=2；輪廓係數 0.09–0.17；代表圖在重抽樣時被選回的比例只有 11%–57%。
  - 代表圖包含和該風格不同型的鞋，例如 retro 的高筒籃球鞋、sporty 的黑色工作鞋。
  - minimal 的 sole 是第一名（+0.043），重抽樣時有 92% 是第一，和 Your take 的結果一致。
  - retro、sporty 的單一部件效果大多 ≤ 0，第一名不穩定，部件排名和 Your take 結果的 Spearman ρ 分別是 −0.09 和 −0.14。
  - 拆解後發現：對和設計同型的代表圖，拿掉部件仍然是正效果（retro 對 set5/p2 的 upper +0.048）；對其他群則是負效果，等權平均後互相抵消。
- 沒有 commit。

### 2026-12-11：代表圖測試整理成 Excel；兩份 Excel 都加上「參考圖對照」

- **新增 `test_medoid/medoid_test.xlsx`**，共 11 張工作表：
  - 結論、參考圖對照、群成員、全部數據、主結果、重抽樣、逐張代表圖、4種填補、和YourTake比較、欄位說明。
  - 「和YourTake比較」的 Your take 數值抄自 `yourtake/effects.csv`（藍字，有註明來源）。
  - Excel 重算：519 個公式、0 個錯誤；「主結果」21 列的效果和排名都和 `effects.csv` 一致。
- **`yourtake/yourtake_ablation.xlsx` 新增「參考圖對照」**（第 2 張工作表）：
  - 2D 生成結果（`KanseiAgents/data/generated/designs/<設計>.png`，和消融用的 `side/i2d.png` 逐像素相同）和各張 Your take 選圖並排，附圖檔路徑、和設計的相似度、備註。
  - Excel 重算：774 個公式、0 個錯誤。
  - 改之前的版本備份在 scratchpad `yourtake_ablation.before_refs.xlsx`。
- **相似度的來源**：每張參考圖和設計的相似度由 scratchpad `ref_cos.py` 計算，結果在 `ref_cos.csv`（原始 CLIP、消融框架、未增強）。和 `context.csv`、`medoids.csv` 的差都在 0.002 以內（bf16 誤差）。
- **產生腳本**：scratchpad `make_medoid_xlsx.py`、`make_yourtake_xlsx.py`（上一版備份 `make_yourtake_xlsx.v2.py`）。
- **版面**：用 PDF 輸出檢查過。
- `test_medoid/REPORT.md` 的檔案清單補上 Excel。
- RUN_LOG 備份在 scratchpad `RUN_LOG.before_xlsx_refs.md`。
- 沒有花費，沒有 commit。

## 2026-12-23 第五輪報告與第四輪歸檔（雲端工作階段）

- **新增 `KanseiAgents/agents/eval/part_ablation/round5_summary.py`**：從十個 `round5/<design>/ablation.json` 重算每部件總表（`round5/summary.csv`、`summary_rows.json`）與跨鞋統計（`round5/stats.json`），只需要 numpy + scipy。
- **第 8 雙 minimal_smooth 改為 5 部件分析**（Sky 12-23）：eyelet 遮罩只有鬆緊帶；鬆緊帶保留不填補，排名、#1 次數、面積佔比只算 5 個部件，text Shapley 重算成五人賽局。
- **`REPORT.md` 改寫為第五輪報告**（只看側視、機制 1 為主、text LOO 只在 CLIP 認得的 5 雙當佐證）。核對時發現舊 `summary_rows.json` 的 16 設定 #1 次數和 `ablation.json` 不一致，以 `ablation.json` 為準，對照表在 REPORT §4。
- **第四輪歸檔到 `round4_3shoes/`**：`REPORT.md` 與 `bench/`（和第三輪 `round3_style/` 的做法相同）。三雙鞋的資料夾（`design_retro_colorful_*`、`design_minimal_streamlined_*`、`design_sporty_modern_*`）留在原位，因為量測程式從 `results/part_ablation/<design>/` 讀取。之後重跑 `bench.py` 會在原處建立新的 `bench/`。
- 沒有花費。
- **新增 `round5_xlsx.py`**：產生 `round5/round5_ablation.xlsx`（數字和圖片並排）。工作表：說明、鞋款、圖片總覽（十雙鞋的代表圖、選圖、2D 設計圖、3D 側視並排）、圖01–圖10（每雙鞋：該組 5 張參考圖標出代表圖與選圖；2D 與 3D 側視各一列：原圖、拿掉 6 個部件、全拿掉，圖下是機制 1 R、排名、#1 次數、text LOO、面積）、機制1／textLOO 矩陣、統計、全部數據。顏色沿用 `ablation_report.xlsx`。需要 openpyxl + pillow；設計圖與消融圖（`*.png`）只在桌機，雲端只能試跑版面，要在桌機產生完整版。
