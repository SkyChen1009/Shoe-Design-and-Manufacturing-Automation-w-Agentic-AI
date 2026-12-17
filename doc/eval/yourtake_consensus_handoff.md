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
| 11 | **主色用量測**：van de Weijer 11 色名（`w2c11.npy`），扣除鞋底下方 22% | 能量測的就不問模型 |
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
