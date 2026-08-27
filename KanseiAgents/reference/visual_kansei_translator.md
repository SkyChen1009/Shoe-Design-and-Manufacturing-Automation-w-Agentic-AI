# Kansei Translator Agent — Visual Summary

*Placement, vetting and measurement. It decides; it never fetches.*

---

## 1. What this agent is

```mermaid
flowchart LR
    subgraph T["KANSEI TRANSLATOR — adjudicates"]
        direction TB
        A[Place words<br/>in the ontology]
        B[Judge whether an image<br/>belongs on a node]
        C[Turn images into<br/>measurable geometry]
    end
    subgraph M["TREND & MARKET INTEL — acquires"]
        direction TB
        D[Search + download<br/>pages and images]
    end
    T -.->|"only when the cached<br/>corpus is insufficient"| M
    M -.->|"sentences + image BYTES"| T
```

**One sentence:** everything after the bytes arrive is this agent's job.

| Owns | Does not own |
|---|---|
| R4–R9 rules, PMI scoring, branch building | any HTTP call |
| Agents V / W / S, prune, phash | the Serper key, the query ladder, the blocklist |
| `cache_vlm`, `cache_sd`, `assets/` | `cache_serper` |
| `kansei_final_ontology.csv`, `kansei_target_images.tsv` | — |

> **Enforced, not just stated.** `selftest.py` fails if any module under
> `skills/kansei-*` directly imports a networking library or `crawler/fetcher`.

---

## 2. The word workflow

```mermaid
flowchart TB
    U([user types a word]) --> L1{lookup<br/>cosine > 0.75}
    L1 -->|HIT| OPEN[open branch,<br/>word preselected]
    L1 -->|MISS| C{cached corpus<br/>≥ 20 sentences?}
    C -->|no| MI[[Trend agent<br/>cold_start]]
    MI --> S
    C -->|yes| S[score placement<br/>PMI × log2 freq ÷ reuse]
    S --> R{R4→R5→R6→R7→R8→R9}
    R -->|clears L2 cutoff| L2I[insert as L2]
    R -->|clears L3 cutoff| L3I[insert as L3]
    R -->|clears neither| NR[new root]
    NR --> ANT[mine antonym<br/>opposite RECORDED, not built]
    ANT --> BR[build 31-node branch<br/>corpus first, LLM top-up]
    BR --> MI2[[build_new_root<br/>corpus + LLM top-up]]
    L2I --> V[validate R4–R9]
    L3I --> V
    MI2 --> V
    V --> IMG[image pipeline →]
    OPEN --> BIO[3 bioparameters:<br/>length / width / height]
```

**Interpret, never reject.** R7/R9 gate what enters the ontology, not what the
user types. `tech` → `technical`, and the change is shown to them.

---

## 3. The six rules

| Rule | Prevents | Note |
|---|---|---|
| **R4** | a word being both a root and a child | all roots excluded pre-scoring |
| **R5** | opposite roots sharing **any** node, **any** level | hard invariant — never relaxed to force a fill. Suspended for single-pole roots |
| **R6** | repeats inside one branch | a word *may* recur in a non-opposite branch |
| **R7** | non-descriptors (adverbs, jargon, emotion) | word-level → evaluate once, before any branch loop |
| **R8** | contradicting the parent **or grandparent** | LLM-judged; catches `narrow → appealing → wide` |
| **R9** | pure sentiment (`amazing`, `awful`) | static reviewed list — 3 zero-shot passes gave 206/120/158, unstable |

```
balanced_score(L1, c) = PMI(L1, c) × log₂(freq(c))
final = balanced_score ÷ (1 + 0.5 × global_reuse[c])
```

| candidate | PMI | freq | raw | reuse | final |
|---|---|---|---|---|---|
| all-day | 3.4 | 592 | 22.2 | 12 branches | **3.2** |
| cushiony | 2.1 | 180 | 15.8 | 0 | **15.8** |

Fill fallback: **Tier 1** (co-occ ≥2) → **Tier 2** (≥1) → **Tier 3** (global,
freq floor 1). Tiers widen co-occurrence; **R5 is never touched.**

---

## 4. The image pipeline

```mermaid
flowchart TB
    R[round n] --> SR[[acquire.search_round<br/>TREND — search only]]
    SR --> FB[[acquire.fetch_batch<br/>TREND — returns BYTES]]
    FB --> V{{Agent V ×1<br/>vision gate}}
    V --> H[R4 perceptual hash]
    H --> P[R5 prune → 1024²]
    P --> W{{Agent W ×3<br/>word verdicts}}
    W -->|gate pass| SS{{Agent S ×3<br/>blinded SD}}
    W -->|fail| NX[next candidate]
    SS -->|wrong pole| NX
    SS --> AT[(ATTACH)]
    NX --> MORE{path filled?}
    MORE -->|no, batch left| FB
    MORE -->|no, round left| R
```

**The round loop lives here, not in the acquirer** — only this agent knows
whether the path filled. A trace filled 3 of 5 paths on round 1, so an eager
acquirer would multiply search spend ~5× for nothing.

**`exclude=used_images` is passed outward** — global URL uniqueness depends on
the committed dataset, which Trend neither owns nor reads.

### Agent roster

| Agent | Job | Instances | Aggregation |
|---|---|---|---|
| **V** | product / view / structure / background / count | 1 | none |
| **W** | `yes`/`no`/`n/a` + 1–7 intensity per word | **3** | majority vote; ties → `n/a` |
| **S** | 7-point bipolar on the L1 axis **only** | **3** | median; spread = model noise |
| **E** | human | 1–2 on the 20% | ~30% double-rated |

*Instances = the same prompt sent N times, aggregated. **Not** N independent
raters — same model, same prompt, correlated errors.*

### The gate

```
determinable = words answered yes or no        (n/a leaves the denominator)
PASS ⟺ |confirmed| ≥ min(2, |determinable|)  AND  L1 root not denied
```

| Rule | Status | Why |
|---|---|---|
| three-quarter view | **dropped** | Meshy infers depth |
| single shoe | **dropped** | 7/8 retail pairs fuse; least reliable V field |
| human present | enforced | occlusion is unrecoverable |
| overlay / structure / background | enforced | these replaced camera angle |

---

## 5. Geometry — 33 parameters, 6 components

```mermaid
flowchart LR
    A[asset PNG] --> B[clip_review<br/>CHEAP GATE FIRST]
    B --> C[Meshy image-to-3D<br/>MESHY_API_KEY]
    C --> D[segment 6 components]
    D --> E[33 params<br/>as PROPORTIONS]
    E --> F[ground_regions<br/>→ EXPERT ×22]
    F --> G[(kansei_mesh_features.tsv)]
```

| group | n | group | n |
|---|---|---|---|
| Global constraint | 6 | Counter | 4 |
| Sole | 6 | Upper | 3 |
| Toe box | 4 | Vamp | 5 |
| Eyelet | 5 | | |

> **A mesh from one photograph has no absolute scale.** Every geometric value is
> a ratio of `shoe_length` or `shoe_width`. The user's three bioparameters are
> the only absolute anchor in the entire system.

`clip_review` runs **before** Meshy — cheap filter, expensive generator.

---

## 6. Measurement

```
100%  VLM-scored              → coverage
 20%  expert gold set         → ceiling, bias, per-word reliability
      └─ 30% double-rated     → human–human agreement
```

| Stage | Answers |
|---|---|
| Human–human ICC(2,k) | the ceiling |
| VLM–human ICC | the achieved level |
| Keep/drop per axis | ≈80% of ceiling → scored; below → expert-only |
| Calibrate `expert ≈ a + b·vlm` | removes systematic bias; output continuous |
| PPI | valid CIs for **population** quantities only |

`Score_Source` is `expert` or `vlm_calibrated` on an image row; **`ppi` only ever
on an aggregate row** — there is no PPI score of one image.

---

## 7. Measured state

| | |
|---|---|
| Trial | first 5 paths, `light → abundant` |
| Fill rate | **5/5** (was 0/5) |
| Cost | ~77 vision calls per attached image (est. 9–10) |
| Sweep projection | **$80–200**, **30–50 h** for 1,011 paths |
| Committed | 5 vetted rows, 22 columns |
| Geometry | **not run** — needs the Meshy key |

**W is the budget, not the cheap gate:** 53 candidates × 3 calls = 159 of 309.
Dropping W and S to single-instance removes ~57 of ~77 per image.

---

## 8. Open issues

| Issue | Status |
|---|---|
| **`abundant` measures frame contents** — 1/7 on every single-shoe image, 6/7 on every two-shoe one; one shoe has `ABUNDANCE` on its midsole | should leave the scored set |
| 21st L1 pair `beautiful/ugly` added at runtime, 25 child rows | keep or delete — your call |
| Committed rows don't survive `rebuild_final.py` | merge file not built |
| Auto-commit accumulates (~250 rows / 10 searches) | backup + rollback, not prevention |
| Fused pairs describe two shoes | `Shoe_Count` + `Fused` make it filterable |
