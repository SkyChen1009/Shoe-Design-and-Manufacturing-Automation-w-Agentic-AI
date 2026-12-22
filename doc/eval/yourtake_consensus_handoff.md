# 交接：在另一台機器試跑 retro 的 Your take 參考圖組

> **給另一台機器上的 Claude Code：** 這份文件說明已經定案的決定，以及你在這台機器上**只能做的事**。
> 計劃全文：`doc/eval/yourtake_consensus_plan.md`（v2，admin 於 2026-12-17 核准）。
> 所有決定都已定案。**不要依自己的推論擴充、改良、補做或省略任何一項**。文件沒寫到的事，先停下來用中文問 admin。
> 依 `CLAUDE.md`：每一步都用中文向 admin 說明，並先取得同意；本文件明確寫「不必再問」的步驟除外。

---

## 1. 這次要做什麼（只有這些）

在這台機器（Win11、RTX 4060 Ti、repo 根目錄 `D:\Sky\KE engine`）上：

1. 預檢環境；
2. 在背景啟動 **retro 一個 root** 的參考圖組建置，**由 Translator agent 全自動執行**；
3. 建完後，把結果頁給 admin 看，並回報統計。

**不做：** 其他四個 root（classic、fashionable、minimal、sporty）、切換上線（`switch`）、人工標註、2D 生成的對照評估、commit 或 push。

---

## 2. 已定案的決定（不可更動）

| # | 決定 | 為什麼 |
|---|---|---|
| 1 | 每個 root 的 Your take = **5 群 × 5 張** | 會作為 Your take 的 5 組 |
| 2 | 一群 = 一個屬性組合：**主色 × 形狀（筒高 + 輪廓類型）× 材質**，5 張的三項完全相同 | 設計的顏色和材質取自參考鞋；組內混雜會把 2D 生成帶往不同方向 |
| 3 | 任兩群之間至少 **2 個屬性**不同 | 讓使用者的選擇真的有區別 |
| 4 | 群內 5 張依**細節與比例**的多樣性挑選（去色後 CLIP 向量，算 Vendi 分數） | 顏色在群內已經相同，多樣性應該來自其他特徵 |
| 5 | 評審：**gpt-4o-mini × Claude**，都看圖。評審在工具內部另外呼叫，**Translator agent 本身不當評審** | 原本只靠單一模型回答是或否，而且挑選時只看文字描述 |
| 6 | 典型度：和「剛好及格」錨點圖**兩兩比較**，兩個模型 × 正反 2 種順序。模型和自己不一致就是「不穩定」，淘汰 | 兩兩比較比打分更接近人的判斷；正反順序能抵銷位置偏差 |
| 7 | 典型度**只當下限**，不拿來排序 | admin 的決定 |
| 8 | 附錨點的 1–5 打分**只用來除錯**，不參與任何決定 | 打分的一致性差 |
| 9 | 意見不同才辯論，**最多 3 輪**。改答案時沒指出圖上的特徵就不算，仍不同意就淘汰 | 避免模型附和對方 |
| 10 | 錨點 3 張（很 retro、剛好及格、不 retro）由**雙模型共識**決定，不經人工確認 | admin 的決定：錨點只是 demo 用 |
| 11 | **主色用色名表**：van de Weijer 11 色名（`w2c11.npy`），扣除鞋底下方 22% | 色名表由真實照片學出（van de Weijer et al. 2009），每張照片結果穩定（2026-12-17 改寫理由：移除「能量測就量測」） |
| 12 | **筒高由雙模型判斷**，量測值只做核對並記錄 | 實測代理值不準：低筒鞋量成 0.34–0.45，還有異常值 2.18 |
| 13 | 輪廓類型 7 類加 other、材質 5 類加 uncertain（`reference_set.py` 的 `SHAPES`、`MATERIALS`）。other 或 uncertain **不能成群** | 分類表是未驗證的草案 |
| 14 | 分類表外的類型：≥8 張描述一致時，**自動新增類別**；雙模型同意名稱，且兩者都確認 ≥8 個成員 | admin 的決定：全自動，不需確認 |
| 15 | 某群不足 5 張就**補搜到足夠為止**，沒有輪數上限，**不准用不合格的圖湊數** | admin 的決定 |
| 16 | 每群目標保留 20 張參考圖，只記錄、不擋 | 之後和 2D 生成對照用 |
| 17 | 花費上限 **US$10**，碰到就停。這是**唯一**會中斷的情況 | admin 的決定 |
| 18 | 跑的過程**不呈現任何東西**給使用者或 admin，只呈現最後的結果頁 | admin 的決定 |
| 19 | 不設人工驗證關卡；人工標註檔在結束時自動產生，之後再標 | admin 的決定 |
| 20 | retro 的舊版保留，新版只寫到 `data/poll_v2/retro/`，**等 admin 看過結果再決定是否切換** | 試跑 |

這些規則都已經寫成程式強制（`KanseiAgents/agents/translator/reference_set.py`），**不要改程式裡的數字或規則**，包括：
- `GROUPS`、`PER_GROUP`、`MIN_DIFF`、`MAX_DEBATE`、`EXPAND_MIN`、`BUDGET`；
- 提示詞與分類表；
- 評審模型（`JUDGE_GPT`、`JUDGE_CLAUDE`）。

## 3. 已知限制

以下限制已寫進計劃和結果頁，你**只需如實回報，不要自己設法彌補**：
- 兩個模型有共識，不代表符合人的感受。
- 錨點也由 AI 決定。
- 去色向量的多樣性量法未驗證。
- 圖片來源有偏差。
- 米白色可能被分到不同色名。
- 筒高量測不準。

---

## 4. 執行步驟

### 4.0 取得程式（先問 admin）
```
cd "D:\Sky\KE engine"
git pull
git log -1 --oneline
```
確認在 `agentic-restructure` 分支、git status 乾淨，再繼續。

### 4.1 預檢（全部免費或幾乎免費）
以下指令都在 `D:\Sky\KE engine\KanseiAgents` 執行。`python` 指的是這台平常跑 server 的 Python，要能 import imagehash、flask、openai、scipy；**不是** `.venv-eval`。

1. 離線測試必須是 `ALL PASS`：
   ```
   python agents/translator/selftest.py
   ```
2. `.env` 裡有 `OPENAI_API_KEY` 和 `SERPER_API_KEY`。**只確認有沒有，不要印出內容。**
3. `claude` CLI 已登入：`claude -p "say ok"` 回覆 ok。
4. `.venv-eval` 和權重存在：
   - `..\.cache_eval\env.json` 的 `python` 路徑存在；
   - `..\.cache_eval\weights\open_clip_ViT-L-14_laion2b_s32b_b82k.bin` 存在。
5. retro 的舊 poll 存在：`data\poll\retro\manifest.json`。
6. 確認還沒開始過：
   ```
   python agents/translator/reference_set.py status retro
   ```
   這時應該顯示 `"vetted": 0`。如果不是 0，代表之前跑過；**不要刪除**，先問 admin。

**任何一項不過：停下來，用中文回報是哪一項、錯誤訊息是什麼。不要自己繞過去。**

### 4.2 啟動（預檢全過就啟動，不必再問）
```
python agents/translator/reference_set.py start retro
```
這會在背景啟動 job `refset_retro`，讓 Translator 一次接一次地執行，直到狀態離開 `building`。最多執行 40 次，每次最多 15 分鐘。整個過程可能要好幾個小時。

### 4.3 等待期間
- **只能**查看進度：
  ```
  python agents/translator/reference_set.py status retro
  ```
  另外可以讀 `data/sessions/jobs/refset_retro.json` 和 `.log`，以及 `data/agent_runs/<日期>/`。查看的頻率不要太高，例如每 20–30 分鐘一次。
- **不要介入 agent 的判斷**，包括：
  - 不幫它寫搜尋詞、不替它選組合；
  - 不手動改 `state.json`；
  - 不手動新增類別、不改錨點；
  - 不重跑或刪除任何候選。
- 不要開 UI 給使用者看，也不要用 `tell_user`。

### 4.4 會停下來的情況：一律只回報，不自己處理

| 狀況 | 怎麼看出來 | 你要做的 |
|---|---|---|
| 碰到花費上限 | status 是 `paused_budget` | 回報已花多少錢、`next` 寫什麼、各群缺幾張。**不要自己提高上限**；admin 同意後才執行 `reference_set.py budget retro <金額>`，再執行 `start retro` |
| job 出錯 | job 檔的 `state` 是 `error` | 回報 `reason`、log 最後幾行、最後一次 agent run 的檔名。如果看起來是程式錯誤，可以**提出**修正建議，但要等 admin 同意才改；修正也不能改動第 2 節的任何決定 |
| 40 次執行用完仍未完成 | `RuntimeError: not finished after 40 Translator runs` | 回報 status 和 `next`，等 admin 決定 |
| agent 一直被工具拒絕而停滯 | `agent_runs` 裡反覆出現同一個 PermissionError 或 ValueError | 回報拒絕的原因和次數，不要改規則讓它通過 |

### 4.5 完成時
status 變成 `ready_for_switch`（retro 有舊版，所以不會自動上線）。
1. 用瀏覽器開 `data/poll_v2/retro/result.html` 給 admin 看。說明一律用中文。
2. 用中文回報，**只回報事實**，不要加上你自己的評價或延伸建議：
   - 5 個群的屬性組合、各群的 Vendi 分數、參考圖張數（未滿 20 張的要列出）；
   - 錨點 3 張，以及錨點討論用了幾次；
   - 結果頁「Judges」區塊的數字：
     - 自我一致率、兩模型一致率與 κ；
     - 辯論次數、計入的改答案次數、沒附特徵而不計的改答案次數；
     - 屬性的一致比例；
     - 筒高量測與評審是否一致，以及各筒高的量測值分布；
   - 試跑中新增的類別（如果有）；
   - 花費（OpenAI、審查、Serper 的估計）和 Claude 呼叫次數；
   - 圖片來源網站的分布；
   - `data/poll_v2/retro/annotation/` 已產生。
3. **不要執行 `switch`**。切換與否、是否做其他 root，由 admin 在這台機器或另一台決定。

### 4.6 結果怎麼傳回
`data/poll_v2/retro/` 沒有被 git 忽略，但裡面是網路爬來的鞋圖，而 repo 是**公開**的，有版權疑慮。**commit 或 push 前一定要先問 admin**，由 admin 決定用 git 還是壓縮檔傳回。
- `data/cache/refset/`（評審快取）和 `data/cache/refset_embed/` 已被 git 忽略。
- 這兩個快取若要保留，也一樣問 admin。

---

## 5. 程式在哪裡（只供閱讀，不要改）

| 檔案 | 內容 |
|---|---|
| `KanseiAgents/agents/translator/reference_set.py` | 所有規則、評審呼叫、量測、分群、提交、結果頁、標註檔、背景 job |
| `KanseiAgents/agents/translator/diversity_embed.py` | 在 `.venv-eval` 執行：灰階 CLIP ViT-L/14 向量 |
| `KanseiAgents/agents/translator/w2c11.npy` | van de Weijer 色名對照表 |
| `KanseiAgents/agents/translator/skills/reference-set-curation/SKILL.md` | agent 的步驟、理由、禁止事項 |
| `KanseiAgents/agents/translator/tools.py`（檔尾） | 12 個工具 |
| `KanseiAgents/runtime/jobs.py` | job 類型 `refset` |
| `KanseiAgents/agents/lead/tools.py`、`ui/server.py`（`/api/roots`）、`ui/template.html` | 沒有 poll 的 root 鎖住；Lead 不再用舊方法建 set 1 |

## 6. 再說一次：不要做的事

- 不要改第 2 節任何決定、程式裡的數字、提示詞、分類表或評審模型。
- 不要做第 1 節範圍以外的事，包括其他 root、切換、人工標註、2D 對照評估，以及「順便優化」。
- 不要在過程中呈現圖片或中間結果，只呈現最後的結果頁。
- 不要提高花費上限。
- 不要刪除任何資料；需要清理時，移到暫存資料夾並告訴 admin。
- 不要 commit 或 push，除非 admin 明確同意。
- 不要把 `.env` 的內容、個人資料寫進任何檔案或輸出。

---

## 7. 補充（2026-12-17，admin 核准；與前文衝突時以本節為準）

### 7.1 自我迭代：完整才提交
- Translator 不自己判斷「做完了」。`commit_set` 要等 `self_review("refset", root)` 在**同一份**結果上通過才放行（`runtime/selfcheck.py`、`reference_set.py` 的 `CHECKS`）。沒過就依每項的 `fix` 修正、再審，不設輪數上限，只受花費上限限制。
- 檢查都在 Translator 之外執行（工具或兩個評審）。根據：外部回饋才能有效自我修正（Self-Refine、Reflexion；Huang et al. 2024、Kamoi et al. 2024），工具查證（CRITIC），檢查清單（TICK）。
- 檢查與放寬層級（門檻為暫定、未經人工校準，結果頁會標明）：

| 檢查 | 類型 | 根據 | 原定 | 放寬一級 |
|---|---|---|---|---|
| complete：5 群 × 5 張、群內屬性完全相同、都通過典型度、無錨點 | 硬（不放寬） | 決定 1、2、15 | — | — |
| group_difference | 軟 | 決定 3 | 每對 ≥2 項不同 | 最多 1 對只差 1 項（該對要過入侵者測試） |
| near_duplicates | 軟 | SemDeDup（Abbas et al. 2023） | 去色 CLIP 餘弦 < 0.95 | < 0.97 |
| separation | 軟 | 輪廓係數（Rousseeuw 1987），含色 CLIP | 每群 5/5 > 0 | 每群 4/5 > 0 |
| sources | 軟 | 資料集偏差（Torralba & Efros 2011） | 每群同站 ≤2 張 | ≤3 張 |
| intruder（付費） | 軟 | 入侵者測試（Chang et al. 2009） | 每個評審 3 題對 2 題 | 兩評審合計 6 題對 4 題 |
| holistic（付費） | 軟 | 工具查證（CRITIC）＋辯論的證據規則 | 兩評審沒有共同指出的問題 | 最多 1 個（記錄在結果頁） |

- **自動放寬**：只有「卡住」才准降一級——同一項連續 3 次修正沒有進步，或該群的補搜池連續 3 次找不到新成員。一次只降一級，硬條件永不放寬；每次放寬都記錄並顯示在結果頁「Relaxations」。根據：約束層級（Borning et al. 1992）、部分約束滿足（Freuder & Wallace 1992）、耐心停止準則（Prechelt 1998）。
- **教訓**：`add_lesson` 寫入 state 與 `data/lessons/refset.jsonl`，下一次執行與下一個 root 都會讀到（Reflexion）。同一套工具（`self_review`、`relax_check`、`add_lesson`）之後 Lead 也會用。
- 參考圖 20 張：**仍只是目標，不是必要條件**（決定 16 不變）。

### 7.2 不會自己停下來
- **Claude Pro 用量上限：等待 reset 後繼續，不是停止條件。** 評審碰到上限不計入候選圖的錯誤次數；agent 執行碰到上限不計入 40 次。等待期間 `status` 會出現 `waiting`（等到幾點）。
- 單次執行超過 15 分鐘：記一筆，接下一次繼續（計入 40 次）。agent 從 `curation_status` 的 `minutes_left` 看剩餘時間。
- 其他錯誤連續 3 次才讓 job 變成 `error`（每次間隔 5 分鐘）。
- 第 4.4 節的表格因此改為：用量上限一列不再需要回報處理，其他列不變。
- 跑的期間開啟防止睡眠（admin 同意）。

### 7.3 預檢補充
- 系統環境變數 `KANSEI_JUDGE_CLAUDE` 必須**沒有設定**（否則評審模型會被換掉）。
- 文件中的 `data/...` 都是相對於 `KanseiAgents/`。

### 7.4 在 UI 看結果
- 完成後（`ready_for_switch`）不切換上線，但 admin 可在 UI **開發者模式**的選 root 區塊勾選「Use the new set for retro in this session」，用新版 25 張走完整流程（Your take → reading → 2D → 3D）；旁邊有「result page」連結。使用者模式與其他 session 不受影響。
- 第 4.5 節第 1 步改為：開 UI 的開發者模式（預覽）與結果頁給 admin 看。
- **2026-12-23 移除**：五個 root 已於 12-22 切換上線（`data/poll` 即 v2），預覽已無對象，UI 勾選框與 `poll.preview_dir` 一併刪除（admin 同意，規則精簡）。之後重建某個 root 時，以 `data/poll_v2/<root>/result.html` 給 admin 看，切換後才在 UI 出現。


### 7.5 側視圖必須完整清楚（2026-12-18，admin 核准，硬條件）

每張 Your take 照片都必須看得到整雙鞋，而且鞋面側邊要清楚可見。後視、俯視、鞋頭正面、鞋底、被畫面切掉的局部特寫，一律不能成為群成員。起因：暫定結果裡第 5 群有一張只有後視圖的 Mexico 66 Deluxe，第 2 群有一張超出畫面的 Reebok Classic Leather；審查時只靠一個模型在十個問題裡給的一個視角標籤，後視被標成 lateral、特寫被標成 near。

- 判斷時最先做（`reference_set.judge_view`）。先量去背輪廓的寬高比，低於 0.75 直接不合格，不呼叫模型（retro 274 張裡寬高比在 0 到 0.75 之間的 16 張全是俯視、鞋頭正面或後視）。
- 其餘由兩個評審回答同一組聚焦問題：視角、整雙是否在畫面內、鞋面側邊是否清楚。兩邊都合格才通過；意見不一就辯論，辯論後仍不一致就淘汰。不合格的照片不再問典型度和屬性。
- 之前已經評審過的照片，由 `judge` 補做檢查。
- 自我檢查新增硬條件 `side_view`，不能放寬。
- 驗證：20 張已知答案的照片裡，13 張不合格的全部被擋下，7 張合格的有 6 張通過、1 張進入辯論。
- Lead 的 `lessons.md` 新增 L5。

### 7.6 預算與參考圖（2026-12-18，admin 核准）

- 預算原則上不擋：需要就提高，重點是完成度。job 因預算暫停時，直接用 `reference_set.py budget <root> <金額>` 提高後接著跑，事後回報 admin，不必先問。這取代第 5 節「不要提高預算」。retro 已由 US$10 提高到 US$15。
- 每群必須 5 張、參考圖目標 10 張（原為 20），10 張也遵守組內規則：同款最多 1 張、CLIP cosine < 0.95、同網站最多 4 張；由 `reference_photos` 在提交時挑選。
- 同款辨識清單（`agents/trend/acquire.py` 的 `MODEL_LINES`）新增 Terminator、B.Elite、Top Ten、rag & bone Retro Runner、無品牌的「574」；自我檢查的 `complete` 會再檢查一次挑出的 5 張是否同款（Lead lessons L6）。`reference_set.py reopen <root> <理由>` 可把已提交未 switch 的集合送回建置。

### 7.7 錨點可自動重選、GPT 位置偏誤修正（2026-12-21，admin 同意）

- **起因：** fashionable 的「邊界」錨點本身就很 fashionable（且來自 classic 舊題組），143 張只過 6 張，空轉 160 輪。
- **錨點規則：** 典型／邊界只能用該 root 自己的照片；定案前要過順序檢查（典型 > 邊界 > 不是）。四個 root 實測，只有 fashionable、minimal 沒過，正是卡住或通過率低的兩個。
- **自動重選：** Translator 用 `look_anchors` 看、`reset_anchors` 重選；證據為順序錯，或 30 張以上且通過率 < 10% 或 > 90%（門檻暫定）；每個 root 最多 3 次。已審照片只重做典型性比較，舊判斷留在 `typ_history`。
- **GPT 一致性：** 矛盾全是位置偏誤。改讀「1／2」的機率，兩種順序的 log-odds 取平均（Davidson & Beaver 1977；Wang et al. 2023）；|平均| < 1.0 視為沒有明確答案。120 張實測：有明確答案由 64% 升到 94%，左右翻轉重問 87% 同側；和 Claude 一致約 73%，分歧仍走辯論。
- **連續 4 輪沒有變化就停**，不再跑滿 40 輪。
- retro（live）與 classic（ready_for_switch）是用舊問法審的，未重做。

### 7.8 額度用完與放寬規則（2026-12-21）

- **OpenAI 額度用完**：API 回「no credits remaining」時，工具立刻停手並記下 `no_credit`；背景工作每 10 分鐘問一次，加值後自動接著跑，不計入執行次數。這時不扣任何照片、也不計費。原因：sporty 有 321 張照片在額度用完時被當成 `vlm_failed` 永久丟掉，agent 還誤判成「網路上找不到更多照片」。
- **呼叫失敗不等於照片不合格**：其他原因的失敗會再問，最多 3 次。工作啟動時會把以前因呼叫失敗而丟掉的照片放回待審（`reopen_failed_calls`）。
- **group_difference 的放寬現在用得到了**：放寬內容不變（最多 1 對只差 1 項，見 7.1 的表）。以前必須先有五組才能放寬，但 `propose_groups` 又不收不合規則的五組，所以永遠到不了（minimal 卡住的原因）。現在還沒有組別時，改看證據：滿 5 張的組合湊不出五組，而且最近 3 個搜尋池都沒有幫助（`_spread_stuck`）。

### 7.9 同一雙鞋不能出現兩次：改由兩個評審看圖比對（2026-12-21，admin 同意）

- **起因**：同款檢查只認得 `MODEL_LINES` 清單裡的名字，標題沒寫品牌或型號不在清單裡就漏掉。fashionable 有 1 組、minimal 有 3 組、classic 有 1 組出現同款。
- **做法**：挑五張時（`pick_five`）和自我檢查的硬條件 `complete` 都會讓兩個評審兩兩比對（`same_model`）；意見不一就辯論，最多 3 輪，仍不一致就當成同款。每一對只問一次，結果留在 `same_model`。參考圖也用同一條規則。
- **實測**：60 對裡有 4 對同款，Claude 全中且沒有誤判，GPT 中 3 對並誤判 3 對；加上辯論後，4 對全部抓到、誤判 0。retro 重查沒有同款。
- `reopen` 可加 `exclude=<照片 id>`，把 admin 不要顯示的照片排除。

### 7.10 每張顯示的照片都要是真實、乾淨、顏色正確的商品照（2026-12-22，admin 指示）

- **起因**：已完成的集合裡還有 Dreamstime 的圖庫插圖、magnific（Freepik）的圖庫照、eBay 上穿過的鞋、鞋盒入鏡、去背被吃掉，以及黑色組裡的深藍鞋、灰色組裡的白鞋。
- **規則先擋**：圖庫網站、圖庫字樣的標題、二手拍賣網站（eBay、Poshmark、Mercari 等），審圖時就不收，挑圖時也排除，不用呼叫模型。
- **兩個評審看每張要顯示的照片**（`fit_to_show`）：真實照片、乾淨的商品照、去背完整、鞋面主色等於該組顏色。意見不一就辯論；辯論後仍不一致則照常顯示，不讓單一評審否決。挑五張、參考圖和自我檢查的硬條件 `complete` 都用這條規則。
- **實測**：五個 root 已顯示的 100 張裡，辯論後判為「不行」的都是真的有問題。仍不一致的 2 張都是評審看錯，所以照常顯示。eBay 那張兩個評審都沒擋到，靠拍賣網站規則擋下。
- retro 雖已上線，也依此重建（同時用新問法重審）；新版完成後等 admin switch，舊版在那之前照常上線。
- 從此由 agent 自己找出並修正這類瑕疵，不再逐項請 admin 決定（admin 2026-12-22）。

### 7.11 classic 收尾時補的三個漏洞（2026-12-22）

- **款式不夠也能放寬**：一組照片夠多，但不同款少於 5 款，而且最近 3 次補圖都沒帶來新款（classic 灰色麂皮跑鞋補了 12 次仍只有 4 款）時，`group_difference` 也可以依已核准的方式放寬（一對組別只差 1 項），換成照片夠的組合。原本只有在「還沒分組」時才能放寬。
- **預算不是阻礙**：Translator 不准因為預算快用完就停下來等批准，只有工具真的拒絕才結束這一輪。驅動程式在剩不到 US$3 時就先提高預算（依 admin 2026-12-18 的原則）。
- **同系列的變化版算同款**：Lux、Premium、Vintage 等版本，不管有沒有打孔、條紋或 logo，都算同一款（classic 第 21、22 張都是 Stan Smith，評審只因為有沒有打孔就判成不同款）。
- 每個 root 完成後，admin 端會逐張看過照片；看到的瑕疵用 `reopen <root> "<原因>" exclude=<id>` 排除，再讓 Translator 補照片。
