#### Kansei Translator agent

> **Revised 2026-08-03 against the running system.** Changes from the previous
> version are marked **[REVISED]**, **[NEW]** or **[REMOVED]**. Every number here
> was measured, not estimated.

- **Main mission**: The main interface where users input their Kansei word, then select the subnodes of the branch to clarify the design-feature path.
- **How to construct ontology**: It takes whatever words and pictures the search agent found and decides exactly where they belong in the ontology, using the same rules that built the map in the first place.
- **Existing ontology**: [Google Sheet](https://docs.google.com/spreadsheets/d/1tYk1LuciaJm5_itDr4fcjxBz4WxoiPrEIbXXeBlXsZM/edit?gid=1434731255#gid=1434731255) · live file `kansei_L1_final.csv`

    | Rank | Positive | Opposite | Axis | Freq_Positive | Freq_Opposite | Freq_Total |
    | --- | --- | --- | --- | --- | --- | --- |
    | 1 | light | heavy | both | 3120 | 1874 | 4994 |
    | 2 | comfortable | stiff | both | 2408 | 2399 | 4807 |
    | 3 | soft | hard | both | 2727 | 1341 | 4068 |
    | 4 | firm | cushioned | both | 2298 | 1160 | 3458 |
    | 5 | flexible | rigid | both | 1817 | 477 | 2294 |
    | 6 | thick | thin | both | 1266 | 681 | 1947 |
    | 7 | classic | trendy | aesthetic | 316 | 37 | 353 |
    | 8 | retro | futuristic | aesthetic | 237 | 38 | 275 |
    | 9 | chunky | slim | aesthetic | 147 | 27 | 174 |
    | 10 | narrow | roomy | aesthetic | 148 | 22 | 170 |
    | 11 | cool | warm | aesthetic | 78 | 73 | 151 |
    | 12 | natural | flat | aesthetic | 59 | 43 | 102 |
    | 13 | minimal | maximum | aesthetic | 56 | 40 | 96 |
    | 14 | stable | wobbly | performance | 2135 | 60 | 2195 |
    | 15 | durable | flimsy | performance | 1891 | 47 | 1938 |
    | 16 | easy | difficult | performance | 1403 | 92 | 1495 |
    | 17 | premium | cheap | performance | 772 | 575 | 1347 |
    | 18 | supportive | unstable | performance | 1014 | 182 | 1196 |
    | 19 | strong | weak | performance | 844 | 101 | 945 |
    | 20 | versatile | specialized | performance | 745 | 106 | 851 |
    | **21** | **beautiful** | **ugly** | **aesthetic** | **50** | **40** | **90** |

    **[REVISED] There are 21 pairs on disk, not 20.** Rank 21 `beautiful/ugly` was
    added at runtime by `kansei-build-new-root` during a novel-word search;
    `beautiful` carries 25 ontology rows, `ugly` carries none. This is the
    documented "auto-commit accumulates" behaviour, not corruption.
    **Decision pending:** keep it as the 21st pair, or delete it and return to 40 roots.

    **Measured size of the tree:**

    | | count |
    | --- | --- |
    | ontology paths (L1,L2,L3 rows) | **1,011** |
    | distinct words | **314** |
    | distinct L1 roots | **41** (40 from the 20 pairs + `beautiful`) |
    | distinct L2 / L3 words | 155 / 237 |
    | shape per root | 5 L2 × 5 L3 = **30 subnodes**, 25 rows |

    Rules:

    - A word can never be both a root and a child elsewhere (no duplicate roles). *(R4)*
    - Two opposite roots (comfortable vs. stiff) can never share the same child words — otherwise the map contradicts itself. *(R5)*
    - Every branch stays internally distinct — no repeats within one branch. *(R6)*
    - **[NEW]** **Single-pole roots suspend R5** until the opposite branch exists. `ugly` has no branch, so R5 cannot be evaluated for `beautiful`.
    - **[NEW]** **R7/R9 gate what ENTERS the ontology, never what the user types.** `tech` → `technical`, `fashion` → `fashionable`. Interpret, then proceed; say so when the input was changed.

- **User Interface**:
    - 使用者輸入一個感性語彙(L1)。
    - L1 感性語彙周圍生成五個L2 感性語彙，為L1 感性語彙的 subnode，使用者可以點選多個。
    - L2 感性語彙周圍再生成五個L3 感性語彙，為L2 感性語彙的 subnode，使用者可以點選多個。
    - 每個 root 共 30 個 subnode（5 L2 × 5 L3）。**[REVISED] 選取沒有上限** —— 原本的「30 subnode 選取上限」以及「L2 未選取前隱藏 L3」的限制都已移除。只有 ROOT 是單選，以維持單一軸線。
    - **[NEW]** 選完設計特徵後，使用者以下拉選單指定三個生理參數：**shoe length**（cm / size grading）、**shoe width**（cm / forefoot max）、**shoe height**（High / Mid / Low-top）。已實作於 `ui/template.html`（`#fLen` `#fWid` `#fHgt`）。
    - **[NEW]** 這三個參數是整個系統中**唯一的絕對尺度來源**。單張照片重建出的 mesh 沒有絕對尺寸，所有幾何參數都是比例；`global_scale_factor` 負責把比例模型放大到使用者指定的尺寸。
    - **[REVISED]** 介面是 **vanilla JS，不是 React** —— 為了讓 `kansei_studio.html` 單檔可開、免建置、免連網。
    - ~~Optional：讓使用者在六大設計特徵把subnode 的設計概念進行連結，之後給mesh agent。~~ **[REMOVED]** 改由 step 7 從重建幾何自動擷取。
    - 若找不到感性語彙：feedback 給 trend & market intelligence agent 即時 survey subnode 及圖片。

- **Agent workflow (What happens when someone types a brand-new word)**：

    1. **Lookup word(word)**
        - **[REVISED]** Exact match first. On a miss, **cosine similarity between sentence-transformer (or CLIP text encoder) embeddings**, accept top match if similarity > 0.75.
        - The previous wording said "semantic score using GPT-4 between embeddings" — a chat model does not return embeddings, so that was not runnable. CLIP is preferred because its text tower shares a space with its image tower, so the same encoder serves `clip_review` in step 7.
        - HIT: return existing tuples, STOP. MISS: continue.
    2. **Targeted crawl (target_word, scope="cold_start")**
        - Tier A: BeautifulSoup re-scan of cached 1,081 pages. Threshold: **≥ 20 sentences** or escalate.
        - Tier B (if needed): Search API ($40/mo) + ScrapeCreators Pinterest API ($47/mo), scoped by keyword → **Call Market Intelligence Agent**
        - returns `{target_word, text_corpus[], candidate_images[], base_freq, co_occurrence{}}`
    3. **Score placement (target_word, text_corpus, kansei_final_relevance.csv)**
        - PMI(Pointwise Mutual Information) × log2(frequency)
        - returns `{target_word, best_l1_root, relevance_score, is_new_root: bool}`
    4. **IF is_new_root is TRUE : mine_antonym(text_corpus)**
        - negation detection + same PMI score + rule validator
        - returns `{antonym_candidate, score}`
        - **[NEW]** The opposite pole is **recorded, not built** — a documented R5 exception.
    5. **For Each L1 and antonym**: crawl 5 kansei words per L2/L3 layer, extend the co-occurrence matrix incrementally, score against **all 41 roots** *(REVISED from 40)*, apply R4/R5, compare against each branch's current 5th-place cutoff, then test as L3 against each L2's cutoff, else route to the new-root pathway. **→ Call Market Intelligence Agent**
    6. **Validate structure (target_word, best_l1_root)** — R4/R5/R6 validator. PASS: continue | FAIL: demote to next-best branch or flag for review.

    7. **[REVISED — this step was previously a single line; it is the largest part of the running system]**
       **FOR EACH candidate_image:**

        **7a. Acquire and vet the image** (`kansei-image-vetting`) — *this whole stage was missing from the previous spec.*

        One Serper image query per ontology path, `FETCH_N = 20` candidates, up to **5 query rounds** that progressively drop specificity:

        | round | query |
        | --- | --- |
        | 1 | `{L3} {L2} {L1} sneaker` |
        | 2 | `{L3} {L2} {L1} shoe` |
        | 3 | `{L3} {L1} sneaker` |
        | 4 | `{L2} {L1} sneaker product photo` |
        | 5 | `{L1} sneaker three quarter view` |

        Six rules, each added because a real failure was found without it:

        1. **Global URL uniqueness** — one image can sit under exactly one path.
        2. **Reachability** — actually downloaded; 403 / non-image / <2 KB dropped. Plus a **domain blocklist** (tiktok, instagram, trendhunter, pinimg) that never return a usable image.
        3. **Agent V (vision gate)** — real product photo; **no human present**; **no text/graphic overlay**; **structure clear** (whole shoe, in focus, outline/sole/upper legible); **background clean**; camera angle recorded as `full` / `near` / `lateral` / `other`, only `other` rejected.
        4. **Perceptual-hash uniqueness** — catches the same photo re-hosted elsewhere.
        5. **Prune** — scene guard (mask covering >60% of frame = nothing isolated), trim to dominant subject, matte, square 1024×1024 PNG. This is the Meshy-ready asset.
        6. **Agent W / Agent S** — see 7b.

        **[REVISED] The three-quarter-view requirement has been REMOVED.** It existed on the argument that a side view gives too little depth. Meshy has since been shown in practice to infer that depth, so the gate moved off camera angle and onto structure clarity + clean background. `full` is still preferred for ranking.

        **[REVISED] The single-shoe requirement has been REMOVED.** `shoe_count` is recorded (and `Fused` flags a pair that forms one silhouette) but no longer rejects. It was discarding the largest pool of clean studio imagery — 7 of 8 retail pairs fuse into one silhouette — and it is the least reliable answer the vision model gives.

        **What still rejects:** human present (occlusion — no crop or denoiser recovers hidden geometry), text overlay, unclear structure, busy background, top-down/outsole/head-on/heel-on views, and the scene guard.

        **7b. Score the image against the path** (`sd_score.py`)

        - **Agent W ×3** — per word: `yes` / `no` / `n/a`, plus a 1–7 unipolar intensity. **Gate: ≥ 2 of the determinable words confirmed AND the L1 root not denied.** `n/a` words leave the denominator.
        - **Agent S ×3, blinded** — one 7-point bipolar semantic differential on the L1 axis only, shown the axis and the image but never the L2/L3 words. A median on the wrong side of zero is a hard reject — the only check that can actively *disprove* a match.
        - Rows record `Words_Unconfirmed` and `Gate_Margin`; unconfirmed (image, word) pairs stay **out of the scored set**.

        **7c. Generate geometry** (`mesh-parameter-extraction`) — **[NEW skill, previously absent from the repo entirely]**

        ```
        clip_review      CHEAP GATE FIRST — CLIP-ViT image/text similarity vs the node word
        meshy_generate   image-to-3D                              [needs MESHY_API_KEY]
        segment          6 components: sole, toe_box, eyelet, counter, upper, vamp
        measure          33 parameters, as PROPORTIONS
        ground_regions   2D bbox cross-check (OWL-ViT / Gemini)  → EXPERT ANNOTATION
        extract_direct   counts / lacing pattern / perforation via multimodal LLM
        ```

        **[REVISED] `clip_review` runs BEFORE the Meshy call, not after.** Meshy is the most expensive operation in the pipeline and CLIP is a cheap filter; filtering after paying is the wrong order.

        **[NEW] Parameters are stored as proportions, not measurements.** A mesh from one photograph has no absolute scale. Every geometric value is normalised by `shoe_length` or `shoe_width`; angles and counts are scale-free. The user's three bioparameters supply the absolute size.

        **33 parameters across 7 groups** (schema: `feature_schema.csv`):

        | group | n | parameters |
        | --- | --- | --- |
        | Global constraint | 6 | shoe length · shoe width · shoe height · global scale factor · minimum wall thickness · max overhang angle |
        | Sole | 6 | heel stack height · forefoot stack height · heel-to-toe drop · outsole thickness · rocker curvature radius · rocker curvature width |
        | Toe box | 4 | toe box height · toe box width · toe spring angle · taper angle |
        | Eyelet | 5 | pair count · spacing · vertical spacing · row offset diameter · lacing pattern |
        | Counter | 4 | counter height · curvature radius · wrap angle · ankle collar height |
        | Upper | 3 | panel count · perforation density · coverage height |
        | Vamp | 5 | instep curvature · vamp-to-toe angle · tongue width · tongue height · seam count |

        **22 of the 33 require expert annotation** — every value read off geometry. No automated measurement of them has been validated, and an unvalidated number is more dangerous than a missing one because everything downstream treats it as real. This is the **50 shoe 3D models** deliverable.

    8. **commit (word, l1_root, level, images[], relevance_score, antonym)**
        - append to the (L1_root, word, level) tuple table and `kansei_final_ontology.csv`
        - **[NEW] Known limitation:** committed rows do not survive `rebuild_final.py`, which regenerates from corpus alone. A manual-additions file that the rebuild merges is **not yet built**. This is how rank 21 came to exist.

---

### **[NEW]** Measured state — what has actually been run

| | result |
| --- | --- |
| Trial scope | first 5 ontology paths, all under `light → abundant` |
| Fill rate | **5 / 5** (was 0/5 before the v2 changes) |
| Cost | ~77 vision calls per attached image (the design estimate was 9–10) |
| Full sweep projection | ≈ **$80–200** and **30–50 hours** for 1,011 paths |
| `kansei_target_images.tsv` | **5 fully-vetted rows**, 22 columns; 104 legacy rows removed |
| Step 7 (Meshy) | **not run — blocked on `MESHY_API_KEY`** |

**Do not start the full sweep until a 20-path trial confirms the cost is worth it.**
A cheap lever exists: dropping Agents W and S from 3 instances to 1 removes ~57 of
the ~77 calls per image; the inference stays valid, the intervals just widen.

### **[NEW]** Open quality issue found by inspecting the images

`abundant` scored intensity **1/7 on every single-shoe image and 6/7 on every
two-shoe image**. It is registering *how much is in the frame*, not a property of
a shoe — and one shoe in the sample has `ABUNDANCE` embossed on its midsole,
which the rater appears to have read as text. Two of the five committed rows
attached on that confirmation.

Recommended: move `abundant` out of the scored set, and instruct Agent W to
ignore wording printed on the shoe (the vision gate already does this).
