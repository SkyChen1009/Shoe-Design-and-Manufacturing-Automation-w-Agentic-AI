以下是看完第四輪結果後的解讀。分數定義、填補與比較方式都沿用第三輪（重跑前決定，沒有因結果更動）；本輪只換了 retro 與 minimal 兩雙鞋，並加上三雙鞋的並列比較（§4）。不設門檻：下面只描述大小、方向、區間與排名，數值單位 ×10⁻³。

### 0.1 先檢查：CLIP 認不認得、拿掉整雙鞋是否下降

- **retro_colorful**：三張圖都被判成 retro（0.60 / 0.52 / 0.40，隨機猜是 0.20）。第三輪的 retro_chic 3/4 視被判成 sporty，這個問題已解決。
- **minimal_streamlined**（新生成）：2D 0.80、3D 側視 0.46，都判成 minimal；**3D 3/4 視仍認不出**（minimal 0.22，sporty 0.29、fashionable 0.28，三者接近隨機）。現有 26 雙 minimal 在 3/4 視也都認不出，看來是 CLIP 對 3/4 視 minimal 的限制，不再花錢重生。**minimal 的 3/4 視結果只當參考**。
- **sporty**：三張都認得出（0.67 / 0.70 / 0.78）。
- 主結果九張圖，六個部件全拿掉後風格分數都下降（retro +62 到 +79、minimal +8 到 +52、sporty +32 到 +54）；只有 minimal 3/4 視的下降區間包含 0（+8.4 [−6.2, +23.0]），與它認不出 minimal 一致。下降幅度都比原圖分數大（÷ 原圖：retro 161%、minimal 126%、sporty 209%）：全拿掉後的填補圖比「一般的鞋」更不像該 root。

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
