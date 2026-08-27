# Agentic AI-based Footwear Design & Manufacturing Automation 

## **Multi-Agent** Collaborative Framework for Kansei and Biomechanical Quantitative Translation Agent 

### **Project Planning Frontend Deploy** Agent Skills 

1. Trend & Market Intelligence 
- Multimodal data mining
- Visual style clustering 

2. Kansei Engineering Translator 
- Semantic Network
- ontology construction
- Image/text - image similarity comparisons

3. Inquiry for feet size 
- Access to foot's length, width and shoe height by inquiring customer.

---
#### Kansei Translator Agent

- Main mission：The main interface users input their Kansei word, then select the subnode of the branch to clearify the design features path.
- How to construct ontology：It takes whatever words and pictures the search agent found and decides exactly where they belong in the ontology, using the same rules that built the map in the first place.
    - Existing ontology：https://docs.google.com/spreadsheets/d/1tYk1LuciaJm5_itDr4fcjxBz4WxoiPrEIbXXeBlXsZM/edit?gid=1434731255#gid=1434731255
        
        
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
        
        Rules：
        
        - A word can never be both a root and a child elsewhere (no duplicate roles).
        - Two opposite roots (comfortable vs. stiff) can never share the same child words — otherwise the map contradicts itself.
        - Every branch stays internally distinct — no repeats within one branch.
- User Interface：
    - 使用者輸入一個感性語彙(L1)。
    - L1 感性語彙周圍生成五個L2 感性語彙，為L1 感性語彙的subnode，使用者可以點選多個。
    - L2 感性語彙周圍再生成五個L3 感性語彙，為L2 感性語彙的subnode，使用者可以點選多個。
    - 截至目前已生成30個subnode，使用者可以選擇多個subnodes。
    - 若找不到感性語彙：feedback 給trend & market intelligent agent 即時survey subnode 及圖片。
        
- Agent workflow(What happens when someone types a brand-new word)：
    1. **Lookup word(word)**
        - CLIP text encoder / sentence-transformers cosine similarity
        - HIT: return existing tuples, STOP
        - MISS: continue
    2. **Targeted crawl (target_word, scope="cold_start")**
        - Tier A: BeautifulSoup re-scan of cached 1,081 pages
        - **Tier B (if needed): Search API ($40 USD/month) + ScrapeCreators Pinterest API ($47 USD/month) , scoped by keyword → Call Market Intelligence Agent**
        - returns {target_word, text_corpus[], candidate_images[]}
    3. **Score placement (target_word, text_corpus, kansei_final_relevance.csv)**
        - PMI(Pointwise Mutual Information) × log2(frequency) script
        - returns {target_word, best_l1_root, relevance_score, is_new_root: bool}
    4. **IF is_new_root is TRUE : mine_antonym(text_corpus)**
        - negation detection + same PMI score + rule validator
        - returns {antonym_candidate, score}
    5. **For Each L1 and antonym：**
        - Principles：Crawl 5 kansei words per L2/L3 layer in branch
        - How to extand new branch by target crawling **→ Call Market Intelligence Agent**
            - Targeted-crawl HTML (Tier A cached rescan + Tier B live)
            ↓ strip to text, split to sentences
            - Small sentence set: ONLY sentences containing the new word (e.g. "husky" → maybe 40–200 sentences, not 51,597)
            ↓ for each sentence, count co-occurrence between the new word and every EXISTING vocabulary word appearing in the same sentence
            - Incremental co-occurrence: anchor_co[new_word][existing_word] += count
            (this EXTENDS the existing matrix — new row/column, not a rebuild)
            ↓
            - base_freq[new_word] = sentence count from the new corpus
            ↓ score against ALL 40 L1 roots (not just one presumed branch — the crawl targets the WORD, not a branch; the word's best-fit branch is exactly what scoring determines): score(L1_i, new_word) = PMI(L1_i, new_word) * log2(base_freq[new_word])
            for i = 1..40
            ↓ apply R4 (reject if new_word == any L1 root string)
            ↓ apply R5 (reject if new_word already sits as L2/L3 under L1_i's opposite root)
            ↓ compare each surviving score against L1_i's CURRENT 5th-place L2 score (the existing top-5 cutoff for that branch)
            - If score(L1_i, new_word) > cutoff for some branch → candidate L2 insertion
            ↓ ELSE, test as L3: for each L2 child under branches where new_word scored respectably (even if below the L2 cutoff), compute: score(L2_j, new_word) = PMI(L2_j, new_word) * log2(base_freq[new_word])
            ↓ apply R6 (unique within that L2's branch)
            ↓ compare against L2_j's current top-5 L3 cutoff
            - If it clears → candidate L3 insertion
            ↓ If it clears NEITHER at any L1 or L2 → not a fit anywhere in the existing tree → route to new-L1-root pathway (antonym mining, etc.)
    6. **Validate structure (target_word, best_l1_root)**
        - R4/R5/R6 rule validator
            - A word can never be both a root and a child elsewhere (no duplicate roles).
            - Two opposite roots (comfortable vs. stiff) can never share the same child words — otherwise the map contradicts itself.
            - Every branch stays internally distinct — no repeats within one branch.
        - PASS: continue | FAIL: demote to next-best branch or flag for review
    7. **FOR EACH candidate_image:**
        1. https://www.meshy.ai/s/fNgQhS 對每個圖片進行3D模型的生成並進行6 Parameters 標註(不包含尺寸)
        2. Segment 6 components and extract the propotion of the following information：
        - Global constraint
            1. Shoe length
            2. Shoe width
            3. Shoe height
            4. Global scale factor
            5. Minimum wall thickness
            6. Max overhang angle
        - sole
            1. Heel stack height
            2. Forefoot stack height
            3. Heel-to-toe drop
            4. Outsole thickness
            5. Rocker curvature radius 
            6. Rocker curvature Width
        - Toe box
            1. Toe box height
            2. Toe box width
            3. Toe spring angle
            4. Taper angle
        - Eyelet
            1. Pair count
            2. Spacing
            3. Vertical spacing
            4. Row offset Diameter
            5. Lacing pattern
        - Counter
            1. Counter height
            2. Curvature radius
            3. Wrap angle
            4. Ankle collar height
        - Upper
            1. Panel count
            2. Perforation density
            3. Coverage height
        - Vamp
            1. Instep curvature
            2. Vamp-to-toe angle
            3. Tongue width
            4. Tongue height
            5. Seam count
        3. clip_review(image, demoted_word) → CLIP-ViT similarity, drop below threshold
        4. ground_regions(image, 6_features) → Grounding OWL-ViT or Gemini bbox → Annotation from experts is needed.
        5. extract_direct_params(crops) → multimodal LLM (GPT-4V/Gemini/Opus 4.5)
    8. **commit (demoted_word, l1_root, level, images[], relevance_score, antonym)**
        - append to (L1_root, word, level) tuple table
        - append to kansei_final_ontology.csv

#### Trend & Market Intelligence Agent

- Main mission： it searches the web for one specific word at a time — never a broad, generic crawl — and brings back only the pages and pictures that actually talk about that word.
- Main Strategy：**keyword-scoped search** — like typing "husky sneaker" into a specific site's search bar, or Googling `site:runrepeat.com husky` — instead of reading the whole site again.
- **Only if that comes up short, go get fresh pages.** It runs a targeted search on each source, one at a time, in a ranked order. If a source blocks the request (this already happened with Reddit, FootLocker, and Amazon — all returned errors and were skipped), the agent automatically tries the next source on the list instead of giving up.
- Main Strategy
    
    **Step 1**
    
    - **Tier 0 (new) — Per-source native search, config-driven.** Each of 9 whitelisted sources gets a config entry (`has_native_search: bool`, `search_url_template`). If a source has its own search bar, query that directly — most precise, stays within your existing whitelist.
    - **Tier 1 — Sitemap-based discovery.** If no native search, fetch the source's `sitemap.xml` once (cached locally), filter URLs by slug/title keyword match against the new word. Zero external API dependency.
    - **Tier 2 — Scoped external search, as a last resort candidate generator only.** `site:domain.com word` via a search API — but critically, every URL it returns still goes through the same mandatory Step 2 extraction below. The search engine never gets to *decide* relevance; it only proposes pages to check.
    
    **Step 2 — Fetch, sentence-split, verify, extract.** This runs on every candidate URL from any tier:
    
    1. Fetch + parse (requests + BeautifulSoup)
    2. Sentence-tokenize (spaCy), keep only sentences containing the target word or its lemma.
    3. For each surviving sentence, count co-occurrence among the found sentence of pages.
    4. For each surviving sentence, walk the DOM for images within the same block (alt text/figcaption/paragraph proximity).

#### Inquiry for feet size

- 3 questions need to be asked：

| Parameter | Purpose |
| --- | --- |
| Shoe length (mm / size grading) | Sets bounding box, drives print-bed fit check |
| Shoe width (forefoot max) | Bounding box |
| Shoe height (ground to collar top) | Bounding box, print orientation |

#### 3D reconstruction & generative model meshing agent

- Main mission：Analyze assigned images into parametric data, then generate local and global mesh.
- reference：https://vevenom.github.io/pytorchgeonodes/

##### Phase 1 — Crops → Direct Parameters (per component)

For each of the 6 region crops (sole, toe box, eyelet, heel counter, upper, vamp), route by parameter type, using the mapping table established earlier:

- **Countable/categorical parameters** (eyelet pair count, lacing pattern, taper angle category, panel count, seam count) — extracted directly from the crop via VLM classification/counting, with a confidence score attached.
- **Continuous parameters** (rocker curvature, stack heights, wrap angle, etc.) — **not** extracted here. The crop itself is retained as a fitting target, per last turn's finding that no inversion model exists for this without a paired training set.

##### Phase 2 — Fill in the Continuous Parameters (render-and-compare, per feature)

This is the PyTorchGeoNodes-style loop run independently per feature rather than on the whole shoe at once — which matters practically: rebuilding and rendering all 30 parameters together every iteration is far more expensive than optimizing one feature's 4–7 parameters against its own crop:

1. **Constrain Solver pre-check** (matches diagram's box, positioned before generation) — apply the Kansei-style validity rules and the AM feasibility floor/ceiling (min wall thickness, max overhang) to reject nonsensical starting points before any optimization begins.
2. **Per-feature GP + Bayesian Optimization loop**: propose candidate continuous values for *that feature only* → build just that feature's local CAD geometry (fast, partial build) → render it from the same camera angle/crop convention as the reference → CLIP-score against the reference crop → update the GP → repeat until convergence or budget exhausted.
3. Repeat independently for all 6 features. Sole and eyelet, say, converge on separate tracks with no cross-talk during fitting.

Output: the complete 30-parameter dataset — direct-set values from Phase 1, fitted values from Phase 2, each tagged with its source and confidence.

##### Phase 3 — Local Component Geometry (matches your "Feature Level Geometry generation" branch)

Here's where dependency order in the diagram matters and needs to be respected, not flattened: Sole, Toe box, Upper, and Heel counter can build independently and in parallel, since nothing about their geometry depends on another feature. But Eyelet placement needs the Upper's surface and the span between Toe box and Heel counter already fixed — it can't be built in isolation. Vamp needs the Eyelet rows already placed, since the vamp panel fills the space between them. The diagram already encodes this correctly (Sole/Toe box/Upper/Heel → Eyelet → Vamp); the implementation needs to honor it, not just call all 6 builders independently and hope the edges happen to line up.

##### Phase 4 — Whole-Shoe Assembly

- Boolean union of the 6 local solids, in the same dependency order, followed by a watertight/manifold check — a naive union of independently-built parts risks gaps or self-intersections at the seams (toe box–vamp, vamp–eyelet-row, heel counter–upper), which is exactly the kind of geometric infeasibility BikeBench's own closed-form checks exist to catch in bicycle frames.
- each feature gets tessellated *on its own*, using CadQuery's tessellate call (which invokes OpenCascade's BRepMesh algorithm under the hood) at a **coarse** tolerance — this render only needs to look right for a CLIP similarity score, not be manufacturing-accurate, and it runs many times per feature during the fitting loop, so speed matters more than precision here.

##### Phase 5 — Mesh + Export (matches "Mesh Construction" / "Export Geometry STL")

- Tessellate the assembled solid to OBJ (Kansei/CLIP scoring), export STEP natively from the CAD solid (machining reference, print-ready CAD per your md table), and route to Blender via MCP for STL (3D printing agent) — all from the one assembled solid, no separate rebuild per format.
- This is the critical sequencing point: OpenCascade's boolean union (`.union()` / `.fuse()`) operates on the exact B-rep/NURBS representation, trimming and merging shared faces mathematically precisely. Doing the union at the mesh level instead — concatenating 6 separate triangle meshes and trying to stitch the seams — is the fragile path: duplicate vertices, non-manifold edges, and small gaps at every part boundary (toe box–vamp, vamp–eyelet row, heel counter–upper) are common failure modes of mesh-level boolean operations, and they're exactly the kind of geometric infeasibility that would fail a watertight check before printing.

##### Phase 6 — Visual Mesh and Tactile Wrap-up Feedback Loop

- Tactile feedback from custom-made shoe supported by XJTLU：aiming for comfortableness of size and wearable function, the shoe will adapt to the mesh outcome by actuator.
- Virtual Try-On：aiming for virtual assessment whether user likes the mesh or not — AR based with mobile device and mesh the 3D model on users’ feet. User is allowed to feedback both functional and visual satisfaction.
- Dataset containing tactile and visual feedback will be sent to mesh agent for further modification and remesh the 3D model. Repeat the loop workflow until reach user’s satisfaction

#### Additive Manufacturing Agent

- Upon receiving an STL model, the AM Agent first invokes the **Manufacturing Constraint Solver**, which evaluates whether the model satisfies fundamental additive manufacturing requirements. The solver examines both geometric and process-related constraints, including:
    - Minimum wall thickness
    - Maximum unsupported overhang angle
    - Bridge length
    - Feature resolution relative to nozzle diameter
    - Printable volume
    - Material-specific constraints (e.g., TPU flexibility)
    - Structural stability for wearable footwear
- If the geometry contains manufacturability issues, the agent optionally performs **Topology Optimization**. Instead of altering the overall shoe aesthetics, topology optimization focuses on improving structural performance while maintaining the intended design semantics. AI-assisted optimization can adjust local wall thickness, redistribute material, introduce lattice structures, reinforce high-stress regions, or reduce unsupported overhangs to improve printability without significantly changing the shoe's appearance.
- After manufacturability has been verified, the AM Agent automatically generates a **printing configuration profile**. Rather than manually selecting slicing parameters, the agent produces a complete set of CuraEngine configuration parameters according to the optimized geometry, printer profile, and material properties. Typical parameters include:
    - Layer height
    - Wall line count
    - Infill density
    - Infill pattern (e.g., Gyroid)
    - Printing orientation
    - Support generation
    - Support type (Tree or Normal)
    - Support overhang angle
- These parameters are then passed directly to **CuraEngine CLI**, which performs slicing, support generation, toolpath planning, and G-code generation. By utilizing CuraEngine as an external execution tool, the AM Agent avoids reimplementing deterministic slicing algorithms while maintaining compatibility with industrial additive manufacturing workflows.
- The generated G-code is subsequently executed by the calibrated 3D printer. Since printer calibration (e.g., nozzle offset, extrusion multiplier, flow rate, and machine-specific preprocessing) has been completed beforehand, the AM Agent assumes a standardized manufacturing environment and focuses on design-dependent process planning.
- If the printed object satisfies all evaluation criteria, the manufacturing workflow is completed successfully. However, if defects or manufacturability issues are detected, the AM Agent does not simply report failure. Instead, it generates a structured **Manufacturing Modification Token**, which encapsulates actionable design revisions for the upstream Mesh Generation Agent. Typical modification tokens include:
    - Increase local wall thickness
    - Reduce unsupported overhang angle
    - Increase heel thickness
    - Increase fillet radius
    - Reinforce thin structures
    - Modify lattice density
- Rather than directly modifying the geometry itself, the AM Agent sends these manufacturing-aware modification tokens back to the **Mesh Generation Agent**, allowing the geometric design to be regenerated while preserving the original Kansei-driven design intent. The updated mesh is then re-evaluated through the manufacturing pipeline, establishing a **closed-loop optimization process** between geometric generation and additive manufacturing.