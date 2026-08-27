# Kansei Engine — Dataset & I/O Summary

**Session dates:** 2026-07-06 through 2026-07-09
**Working directory:** `D:\KE engine`
**Scope:** Data acquisition + bottom-up Kansei lexicon derivation + ontology construction for the agent-based footwear design pipeline.
**Status:** Ontology v3 complete (40/40 branches, all rules enforced). Image collector revised (image-level tagging). Path-based image tagging pending.

---

## 1. Datasets Dug Out (INPUT)

### 1a. Text corpus — by origin

| Source | Type / Axis | Pages | Kansei-hits | Descriptions* |
|---|---|---:|---:|---:|
| RunRepeat | Expert review (perf) | 212 | 16,141 | 8,828 |
| RunRepeat /guides | Aesthetic guide | 289 | 26,693 | 17,229 |
| Zappos | Retailer + customer reviews | 300 | 6,060 | 3,255 |
| GearJunkie | Editorial | 34 | 2,472 | 1,607 |
| Solereview | Expert review | 15 | 996 | 708 |
| WearTesters | Expert review | 35 | 826 | 625 |
| DoctorsOfRunning | Expert review | 17 | 615 | 439 |
| BelieveInTheRun | Expert review | 16 | 373 | 307 |
| Esquire | Aesthetic guide | 19 | 519 | 294 |
| NiceKicks | Editorial | 49 | 97 | 33 |
| **TOTAL** | | **986** | **54,792** | **33,325** |

\* *"Description" = a sentence (>=4 words) containing >=1 kansei word — the unit that feeds the statistics.*

### 1b. Corpus totals

- **108,788** total sentences, **33,325** kansei descriptions = **269% of the 12,400 target**
- **1,081** cached pages, **842** discovered adjectives (cleaned), **51,597** co-occurrence sentences
- Two axes covered: **Performance** (978 pages) + **Aesthetic** (103 density-selected pages)

### 1c. Images

- **1,152** appearance images retained after filtering (was 14,431 before revision)
- Images tagged at **image-level context** (alt text + surrounding paragraph), not page-level
- **76/107** kansei words covered; 31 rare L3 words have zero images (see Section 6)

### 1d. Blocked sources (transparent, not fabricated)

Reddit (OAuth-only), FootLocker, SneakerNews, Amazon, ShoeMall — all returned 403/503 and were excluded.

---

## 2. Outputs Produced (OUTPUT)

### 2a. Data files (all in `D:\KE engine\`)

| File | Content | Rows |
|---|---|---|
| `kansei_L1_final.csv` | **FINAL merged two-axis 20 pairs (with axis label)** | 20 |
| `kansei_final_frequency.csv` | Merged-L1 frequency, ranked, axis-labeled | 20 |
| `kansei_final_ontology.csv` | **Ontology v3: L1->L2->L3 tree (40/40 branches, all rules enforced)** | 1,003 |
| `kansei_final_relevance.csv` | Balanced-score (PMI * log freq) relevance ranking | 400 |
| `kansei_axis_performance.csv` | Full performance-axis pair ranking | 39 |
| `kansei_axis_aesthetic.csv` | Full aesthetic-axis pair ranking | 13 |
| `kansei_images.tsv` | Appearance images (TSV, image-level tagging, small/lab shots removed) | 1,152 |
| `kansei_image_coverage.csv` | Per L1/L2/L3 word image count | 107 |
| `kansei_adjectives_discovered.csv` | Open-vocab adjectives + corpus frequency (rebuild input) | 842 |
| `crawl_manifest.json` | Run metadata / provenance | -- |

### 2b. Code -- reusable pipeline (`D:\KE engine\crawler\`)

| Module | Role |
|---|---|
| `lexicon.py` | 20 seed pairs / 40 L1 words + 147 surface-form variants |
| `fetcher.py` | Source registry (incl. aesthetic sources), polite HTTP, disk cache, axis index |
| `analyze.py` | HTML->text, exact frequency, sentence co-occurrence, corpus-unit counting |
| `adjectives.py` | Open adjective discovery + proper-noun filter + DENY list |
| `run_crawl.py` | Orchestrator -> data files + manifest |
| `derive_l1.py` | Bottom-up L1 derivation (WordNet POS + gradability + lemmatization + antonym pairing; density-based axis split) |
| `merge_axes.py` | Derive Performance + Aesthetic axes, merge into final 20 pairs |
| `rebuild_final.py` | **Ontology v3 builder** (balanced score + level-logic rules R4/R5/R6) |
| `collect_images.py` | **Image collector v3** (size filter + lab-shot filter + image-level context tagging) |

---

## 3. What Was Revised (Changelog)

### 3a. Ontology v1 -> v2 -> v3

**v1 (07-06): raw co-occurrence, assigned L1**
- L1 = 20 manually-assigned pairs, not data-derived
- L2/L3 = raw co-occurrence frequency -> highest-frequency words appear everywhere
- Problem: "comfortable" appeared as L2 under all 40 L1 roots, including its own opposite "stiff"
- Same image would show up regardless of which L1 the user entered

**v2 (07-07): bottom-up L1, PMI distinctiveness**
- L1 converted to fully corpus-derived (textbook KE methodology)
- L2/L3 selected by PMI instead of raw frequency
- Problem: pure PMI surfaced rare technical words ("torsionally", "longitudinally") that no consumer would type

**v3 (07-09, current): balanced score + level-logic enforcement**
- Scoring: `PMI * log2(frequency)` -- words must be BOTH distinctive AND commonly used
- Rule R4: L1 words (the 40 root words) NEVER appear as L2 or L3
- Rule R5: opposite L1 pairs (e.g. comfortable/stiff) do NOT share any L2 words
- Rule R6: all 31 nodes within one L1 branch are distinct
- Fallback chain: L2->word PMI -> L1->word PMI -> global-frequency fill, ensuring 40/40 branches complete
- Result: **1,003 rows, 40/40 branches at 31 nodes, 351 distinct words, zero R4/R5 violations**

### 3b. Image collector v1 -> v2 -> v3

**v1 (07-06): page-level tagging, no filtering**
- All images on a page tagged with ALL kansei words on that page
- No size filter -> 6,448 images under 200px (unannotatable)
- No appearance filter -> lab shots (heel stack, flexibility test, outsole hardness) included
- Avg 17 tags/image (meaningless -- every shoe photo tagged with every word)
- CSV delimiter: commas inside URLs broke links

**v2 (07-07): basic TSV fix, source-tagged**
- Switched to TSV format, added View/Product/Source columns
- Still page-level tagging (the core problem remained)

**v3 (07-08, current): image-level context tagging + filtering**
- Fix 1: Drop images < 200px width (46,011 removed)
- Fix 2: Drop lab/measurement/detail shots via URL + alt-text keyword filter (58,500 removed)
- Fix 3: Tag each image ONLY with kansei words in its **immediate context** (alt text, figcaption, surrounding paragraph) -- not the whole page
- Result: **1,152 images, avg 1.2 tags/image** (authentic image-description pairs)
- TSV format with clean tab-separated URLs (no comma-in-URL issue)

### 3c. L1 derivation: assigned -> bottom-up -> two-axis

**Phase 1 (07-06): assigned 20 pairs**
- Top-down: I pre-selected 20 pairs from web reading
- Biased toward aesthetic vocabulary (sleek, retro, minimalist)

**Phase 2 (07-06): bottom-up single-axis**
- Corpus-derived via WordNet POS + gradability test + lemmatization + antonym pairing
- Data confirmed 14/20 assigned words independently
- Problem: performance-biased (review sites produce comfort/support words, not style words)

**Phase 3 (07-07, current): two-axis merge**
- Performance-Kansei (978 pages) + Aesthetic-Kansei (103 density-selected pages) derived separately
- Axis split by **page-level aesthetic-word density** (>= 4/1000 words), not by source URL -- because RunRepeat guide pages were discovered to be 99.9% performance text despite being categorized as "aesthetic"
- Merged with word-level de-dup and reserved aesthetic slots
- Result: 6 both + 7 aesthetic + 7 performance = **20 balanced pairs**

### 3d. Node vs vocabulary clarification

User asked: "the ontology has 1,001 rows -- can 1,152 images cover 1,001 kansei words?"

Answer: the 1,003 rows are **tree paths** (L1->L2->L3), not distinct words. The ontology has **351 distinct words** filling **~1,240 node positions** (40 roots x 31 per branch). Words reuse across branches is the correct behavior -- "soft" being a child of multiple L1 roots means it bridges those kansei dimensions, which is exactly what a semantic network is.

Images need to cover the **351 distinct words**, not 1,240 positions. Current coverage: 76/107 words (the 107 from v2; now 351 with v3 -- coverage will be reassessed after path-based image tagging).

### 3e. Collision fix: opposite L1 branches no longer share words

User concern: "if I enter 'comfortable' as L1 and see Image_A, then enter 'stiff' (opposite) and navigate to L3='comfortable', I see the same Image_A -- contradictory."

Root cause: v1/v2 ontology had no exclusivity -- "comfortable" appeared as L2 under all 40 L1 roots.

Fix (v3):
- R4 prevents any L1 word from appearing as L2/L3 anywhere
- R5 prevents opposite L1 pairs from sharing L2 words
- Balanced scoring pushes each branch toward distinctive children
- Verified: comfortable branch L2 = {all-day, friendly, stylish, padded, breathable}; stiff branch L2 = {slip-resistant, wide, winter-ready, securely, excessive} -- **zero overlap**

---

## 4. FINAL merged two-axis L1 (20 pairs) -- `kansei_L1_final.csv`

| # | Positive | Opposite | Axis |
|---|---|---|---|
| 1 | comfortable | stiff | both |
| 2 | light | heavy | both |
| 3 | soft | hard | both |
| 4 | firm | cushioned | both |
| 5 | flexible | rigid | both |
| 6 | thick | thin | both |
| 7 | classic | trendy | aesthetic |
| 8 | retro | futuristic | aesthetic |
| 9 | chunky | slim | aesthetic |
| 10 | narrow | roomy | aesthetic |
| 11 | cool | warm | aesthetic |
| 12 | natural | flat | aesthetic |
| 13 | minimal | maximum | aesthetic |
| 14 | stable | wobbly | performance |
| 15 | durable | flimsy | performance |
| 16 | easy | difficult | performance |
| 17 | premium | cheap | performance |
| 18 | supportive | unstable | performance |
| 19 | strong | weak | performance |
| 20 | versatile | specialized | performance |

---

## 5. The I/O in one line

- **INPUT:** 1,081 cached pages across 10 sources (density-split into performance + aesthetic) -> **33,325 kansei descriptions + 1,152 appearance images**
- **OUTPUT:** 10 data files -> a **two-axis 20-pair L1 lexicon**, a **1,003-row ontology (40/40 full, R4/R5/R6 enforced, 351 distinct words)**, **balanced relevance rankings**, and an **image bank with image-level kansei tags**

---

## 6. Pipeline flow

```
[Open web sources]
   Performance:  RunRepeat / Zappos / WearTesters / Solereview / GearJunkie
                 DoctorsOfRunning / BelieveInTheRun / NiceKicks
   Aesthetic:    RunRepeat guides (289) / Esquire
        |  fetcher.py (registry + cache + axis index)
        v
[Raw HTML cache]  1,081 pages
        |  analyze.py (HTML->text, frequency, co-occurrence)
        |  adjectives.py (open-vocab discovery, DENY list, proper-noun filter)
        v
[Corpus]  108,788 sentences -> 33,325 kansei descriptions / 842 adjectives
        |  derive_l1.py (WordNet + gradability + lemmatize + antonym-pair)
        |  density-based axis split (>=4 aesthetic markers per 1k words)
        v
[Two axes]  Performance (978 pages) + Aesthetic (103 pages)
        |  merge_axes.py (word-level de-dup + reserved aesthetic slots)
        v
[Final L1]  20 pairs (6 both + 7 aesthetic + 7 performance)
        |  rebuild_final.py (balanced score = PMI * log freq)
        |  R4: no L1 word as L2/L3
        |  R5: no shared L2 between opposite L1 pairs
        |  R6: 31 distinct nodes per branch
        v
[Ontology v3]  1,003 rows / 40-40 branches / 351 distinct words
        |  collect_images.py (size >=200px + lab filter + image-level context tagging)
        v
[Image bank]  1,152 images / avg 1.2 tags per image / 76 of 107 old-vocab words covered
```

---

## 7. Open items

| Item | Status | Detail |
|---|---|---|
| Path-based image tagging | Pending | Tag images with (L1_root, word, level) tuples so same word under different L1 branches maps to different images |
| L3 quality cleaning | Pending | Some noise remains in L3 (documentary, hilly, containment); expand DENY list iteratively |
| Image coverage gap | Pending | 31 rare words have zero images; needs either relaxed context window or supplementary source (Pinterest API) |
| Pinterest API assessment | Done | Official API is free, clean, ideal for shoe appearance images + descriptions; requires app registration + OAuth demo (1-day setup). Third-party (py3-pinterest) works but violates TOS. |
| Fuller aesthetic coverage | Pending | Aesthetic axis auto-paired only 13 pairs; sleek/minimalist/iconic present in corpus but lack paired antonyms. Needs dedicated style corpora or JS-rendered fashion sites. |
| Notion write-up | Pending | Page update pending Notion re-auth (`/mcp`) |
| Blocked-source recovery | Pending | Reddit/Amazon require credentials |
| Next CLAUDE.md deliverables | Pending | AutoSpark-style UI, image background-removal + logo-removal, expert-annotation package (20% images + 50 3D models) |
