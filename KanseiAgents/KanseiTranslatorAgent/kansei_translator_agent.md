# Kansei Translator Agent

## Mission description

The main interface where users input a kansei word, then navigate the L1/L2/L3 ontology tree to clarify their design-feature path. When a word is not found in the existing ontology, the agent scores it for placement or escalates to the [Trend & Market Intelligence Agent](trend_market_intelligence_agent.md) for targeted crawling.

This file is the agent-level entry point. It does not contain skill instructions — each skill is a standalone `SKILL.md` under `skills/<name>/`, discovered by its YAML frontmatter `name`/`description` (that's the only part loaded at idle; the full body loads only when the skill is actually invoked). Shared background material that several skills reference lives in `../reference/`, loaded on demand rather than duplicated into every skill.

## What is in this folder

```
KanseiTranslatorAgent/
├── kansei_translator_agent.md          this file
├── ontology/                           how the tree is built and gated
│   ├── lexicon.py            the 20 bipolar L1 pairs + surface forms
│   ├── rebuild_final.py      rebuilds the ontology from the cached corpus
│   ├── derive_l1.py          bottom-up L1 derivation
│   ├── groundability.py      R7 gate      semantic_compat.py   R8 gate
│   ├── kansei_dimension.py   R9 gate      merge_axes.py        axis merge
│   └── adjectives.py / analyze.py        vocabulary discovery, text analysis
└── skills/
    ├── kansei-lookup-word/        kansei-score-placement/
    ├── kansei-validate-structure/ kansei-build-new-root/
    ├── kansei-mine-antonym/       kansei-commit/
    ├── kansei-image-vetting/      ← the vision gate, prune, phash, SD scoring
    └── kansei-studio-ui/
```

`ontology/` was `crawler/` until 2026-08-18. The name was a leftover: nine of
its eleven modules never fetched anything — they analysed pages someone else had
already fetched. The two that did fetch (`fetcher.py`, `run_crawl.py`) moved to
the Trend agent with the page cache, and what stayed is named for what it does.

**Four agents, four folders**, siblings under the shared data root:
[Kansei Translator](kansei_translator_agent.md) ·
[Trend & Market Intelligence](../TrendMarketIntelligenceAgent/trend_market_intelligence_agent.md) ·
[Visual Design](../VisualDesignAgent/visual_design_agent.md) ·
[3D Mesh Generation](../3DMeshGenerationAgent/mesh_generation_agent.md).

## Skills (see `skills/<name>/SKILL.md` for each)

| Skill | Trigger | Hands off to |
|---|---|---|
| `kansei-lookup-word` | Every user input — the entry point | HIT (any level): open the parent branch with the word preselected. MISS: `kansei-score-placement` |
| `kansei-score-placement` | Lookup miss | Fits somewhere → `kansei-validate-structure`. No fit / no signal / no evidence → `kansei-build-new-root` |
| `kansei-build-new-root` | The word cannot attach to any existing branch | Full 31-node root branch (corpus + LLM top-up) → `kansei-image-vetting` → `kansei-commit` (level `L1`) |
| `kansei-mine-antonym` | A new root needs its axis named | Opposite pole **recorded, not built** — a documented R5 exception |
| `kansei-validate-structure` | Any candidate insertion | Pass → `kansei-image-vetting` + `kansei-commit`. Fail → demote or flag for review |
| `kansei-image-vetting` | A path needs images — one new path or the whole ontology | Vetted, pruned, SD-scored rows appended to `kansei_target_images.tsv`. Acquisition delegated to the Trend agent |
| `kansei-commit` | Validation pass + images attached | Word is live, discoverable by `kansei-lookup-word` |
| `kansei-studio-ui` | Building, regenerating or changing the interface | Regenerated `kansei_studio.html` from live data |

**Where this agent stops.** Geometry is no longer its business. Once a path has
a vetted, SD-scored asset, the work hands off:

| Next agent | Skill | What it turns the asset into |
|---|---|---|
| [Visual Design](../VisualDesignAgent/visual_design_agent.md) | `mesh-parameter-extraction` | Mesh (Meshy image-to-3D), 6-component segmentation, the design parameters as proportions |
| [3D Mesh Generation](../3DMeshGenerationAgent/mesh_generation_agent.md) | `mesh-design-spec` | `kansei_design_spec.json` — parameters scaled onto a last built from the user's foot |

Both skills used to declare `**Agent:** Kansei Translator` while doing neither
lookup, placement, nor adjudication. Re-attributed 2026-08-18.

## THE AGENT BOUNDARY — this agent never fetches

**Migrated 2026-08-04.** This agent used to hold a Serper key, a download loop,
a domain blocklist and a query ladder; `ui/server.py` held a second private copy
of the tier-0 crawl. All of it moved to the
[Trend & Market Intelligence Agent](../TrendMarketIntelligenceAgent/trend_market_intelligence_agent.md).

**Renamed 2026-08-18.** The vetting skill was called `kansei-target-image-search`
and its module `target_search.py` — a name that advertised a search this agent
does not perform. It became `kansei-image-vetting` / `image_vetting.py`, and the
Trend agent's acquisition skill became `market-intel-target-search`, so the word
"search" now appears only on the side that actually opens sockets.

The line is **acquisition vs adjudication**. Everything here is a judgement:

| | This agent (Translator) | Trend & Market Intelligence |
|---|---|---|
| | **ADJUDICATES bytes** | **ACQUIRES bytes** |
| owns | vision gate, prune, phash, word/axis scoring, attach, commit | query ladder, blocklist, Serper, downloads, tier-0 search |
| caches | `cache_vlm/`, `cache_sd/`, `assets/` | `cache_serper/`, `crawler/cache/` |
| keys | `OPENAI_API_KEY` (via `acquire.load_key`) | `SERPER_API_KEY` |

**Trend is launched only when this agent genuinely needs it** — never on a path
the cached corpus can answer:

| Trigger | Scope |
|---|---|
| Tier A cached rescan yields **<20 sentences** | `cold_start` |
| A path has no image, or a round returned nothing usable | `images_only` |

There is no `new_branch` scope any more. A new L1 root is built here, by
`build_new_root()`, from cached co-occurrence plus LLM top-up — the antonym
branch is recorded, not crawled. The skill that promised a 62-node dual-root
crawl was removed 2026-08-18 as a capability that never existed.

### How the image loop works across the boundary

```
for round in 1..MAX_ATTACH_ROUNDS:
    query, metas = acquire.search_round(row, round)      # Trend: search only
    while path unfilled and metas remain:
        batch = acquire.fetch_batch(metas[i:i+8],        # Trend: download
                                    exclude=used_images)
        vet / prune / score / attach                     # Translator: judge
    if path filled: stop
```

Two properties are deliberate. **`exclude=used_images`** keeps global URL
uniqueness here, where the committed dataset lives — Trend neither owns nor
reads the TSV. And **the round loop stays on this side**, because only this
agent knows whether the path filled; a measured trace filled 3 of 5 paths on
round 1, so an acquirer that eagerly ran all five would multiply search spend
about fivefold for nothing.

### Enforcement

`skills/kansei-image-vetting/scripts/selftest.py` walks **every** `.py` file
under this agent's folder and fails if any of them imports `requests`, `urllib`
or `fetcher`. It keys on the folder, not on a `kansei-` name prefix, so renaming
a skill can no longer drop it out of coverage. Free and deterministic, so the
boundary cannot rot silently.

**One consequence worth noting:** `/api/images` in `ui/server.py` used to run a
single query and skip Agents W and S entirely, so an image added through the
interface entered the TSV under a weaker standard than one added by
`target_search.py` — two doors into the same dataset with different locks, and
nothing on the row recording which. It now walks the same ladder and applies the
same gates.

## Reference material (see `../reference/`)

| File | Contents |
|---|---|
| `../reference/foundation.md` | Folder layout, data asset schemas, code module descriptions |
| `../reference/ontology_rules.md` | R4-R9 rule definitions, the balanced scoring formula, the fallback chain |
| `../reference/build_pipeline.md` | The ordered, runnable pipeline that (re)builds the ontology from a raw corpus |
| `../reference/ontology_state.md` | Current ontology stats snapshot + notable bugs found/fixed |
| `../reference/runtime_api.md` | `ui/server.py` endpoints, the corpus-index contract, and its operational hazards |

---

## Runtime — from spec to running product

The skills above describe behaviour; `../ui/` is where it executes. `ui/` is
deliberately NOT inside any agent folder: `server.py` imports from four of them
and owns none, so it is the runtime that wires the agents together, not a fifth
agent.

| Layer | File | What it is |
|---|---|---|
| Interface | `../ui/template.html` → `../ui/build_ui.py` → `../ui/kansei_studio.html` | Skill 1 packaged as a product surface. Regenerate after every `rebuild_final.py`. |
| Engine | `../ui/server.py` | Actually runs placement: corpus rescan, R4–R9 gates, root building, per-path images, commit. **Holds no HTTP code of its own** — tier-0 page search and per-path image search both delegate to the Trend agent's `acquire`. |

```bash
cd KanseiAgents/ui
python build_ui.py     # regenerate the page from current CSVs
python server.py       # http://127.0.0.1:5000
```

Without the engine the page still works for everything already in the ontology, and says
so honestly when it cannot reach it — it never fabricates a placement.

### What a novel word does now

1. **Interpret, never reject.** R7/R9 gate what enters the ontology, not what the user
   types. `tech` → `technical`, `fashion` → `fashionable`.
2. **Resolve if possible.** If the interpreted form already exists, open that path.
3. **Place if the corpus supports it.** Score against 40 roots, gate through R4–R9, derive
   the node's children.
4. **Otherwise build it a root.** A full 31-node branch, corpus-ranked first, LLM top-up
   for the rest, every node still gated, provenance recorded per node.
5. **Use it immediately.** The branch is grafted in and the user lands in it — no
   confirmation button, no pipeline internals shown.
6. **Commit and fetch images in the background**, after the user is already working.

### Three limitations to weigh before relying on it

- **Committed rows do not survive `rebuild_final.py`**, which regenerates from corpus
  alone. Needs a manual-additions file the rebuild merges — not built.
- **Auto-commit accumulates.** Every novel search writes permanently; ten searches is
  ~250 rows, some model-inferred. Bounded by backup + revalidation + rollback, not
  prevented.
- **Single-pole roots suspend R5** until the opposite branch exists.

---

## VLM Image Scoring & the Self-Correcting Attach Loop

How an image earns the right to sit under an ontology node, and what the user's
20% expert annotation buys. Implementation: `skills/kansei-image-vetting/
scripts/sd_score.py` and `make_expert_sheet.py`.

### Two instruments, deliberately isomorphic

The VLM sheet and the expert sheet carry the same fields in the same scale,
because a calibration that compares them is only possible if they measure the
same thing the same way.

| | VLM (`sd_score.py`) | Expert (`make_expert_sheet.py`) |
|---|---|---|
| per-word verdict | `words_confirmed` / `_denied` / `_not_determinable` | `L1_visible` / `L2_visible` / `L3_visible` = `yes` / `no` / `n/a` |
| axis rating | `sd_score` integer −3…+3 | `sd_score_-3_to_+3` |
| axis definition | `sd_axis` = `light<->heavy` | `axis_negative` / `axis_positive` |
| confidence | `sd_confidence` 0–1 | (implicit; `comment` free text) |
| unusable | `accept=false` + `reject_reason` | `unusable_image` = `y` |

`n/a` exists in BOTH instruments on purpose. Functional vocabulary
(`breathable`, `durable`, `all-day`, `slip-resistant`) is real kansei language
that a photograph cannot settle. If only one instrument allowed that answer the
two rating sets would not be comparable at all.

### Flat inspection, not hierarchical

Each word of the path is checked INDEPENDENTLY — "is this shoe `heavy`?",
"is it `bulky`?" — with no attempt to verify the L1→L2→L3 relationship
structurally. An L2 image is checked on 2 words (L1 + L2); an L3 image on 3
(L1 + L2 + L3). Hierarchical verification was considered and dropped as
unnecessarily hard for no gain: the tree structure is already guaranteed by
R4–R9 at build time, so the image only has to match the words, not re-prove the
tree.

### Division of labour: flat inspection GATES, SD RANKS

They answer different questions and neither replaces the other.

| | Question | Applies at |
|---|---|---|
| Flat inspection | *Does this image belong on this node?* | every level |
| 7-point SD | *How strongly does it express the axis?* | **L1 only** — L2/L3 have no opposite pole |

Exemplar selection follows **intensity for roots, specificity for leaves**:

- **L1 node** → the eligible image with the largest `|sd_score|` in the correct
  direction. A `+3` heavy shoe communicates the pole better than a `+1`.
- **L3 leaf** → the eligible image confirming the MOST words, tie-broken by SD.
  At a leaf, specificity beats intensity.
- **Wrong pole is a hard reject at every level.** An image retrieved for `heavy`
  that scores −2 is disproven, not merely unconfirmed. This is the only check
  that can actively falsify a match rather than fail to confirm it.

### The self-correcting attach loop

An image that does not fully satisfy its path is not kept and shrugged at — the
agent goes back for another one.

```
target-search returns a candidate  (rules 1-5 already passed)
        |
        v
sd_score.score_path(image, L1, L2, L3)
        |
   determinable = words answered yes or no   (n/a excluded)
        |
        +-- >= MIN_CONFIRMED (2) determinable confirmed
        |   AND the L1 root not denied                  --> ATTACH, stop
        |
        +-- fewer than 2 confirmed, or the ROOT denied
        |        --> DISCARD image, next candidate in this query;
        |            when the query is exhausted, vary the query
        |            (round += 1) and search again
        |
        +-- round > MAX_ATTACH_ROUNDS (5)
                 --> leave the path EMPTY; display-time inheritance covers it
```

**The gate is ≥2 of 3, not all-of-3** (changed 2026-08-03, `sd_score.gate_decision`).
A measured 5-path trace under the old "every determinable word confirmed" rule
attached nothing: 3 of 3 images reaching this stage were rejected, each on a
single word. Three independent judgements about one photograph is a
near-impossible conjunction.

**The root clause is not decoration.** An image confirming `abundant` + `plush`
but denying `light` is a correct image of the WRONG BRANCH; without the clause
the ≥2 rule would attach it anyway.

**Relaxed attachment, not relaxed evidence.** Every attached row records
`Words_Unconfirmed` and `Gate_Margin`. Those (image, word) pairs stay OUT of the
scored set — node imagery, never a measurement of a word the image failed to show.

**There is no `partial_match` fallback.** An earlier draft of this document
described keeping the best partial match when the budget ran out; that was never
implemented and would defeat global uniqueness. Exhausting the budget leaves the
path empty, and the display-time inheritance below is what the user actually sees.

**`n/a` words are excluded from the requirement, and this is not optional.**
Requiring confirmation of a word no photograph can confirm makes the loop
non-terminating — it would re-search forever, burning Serper and vision calls
on a condition that cannot be met. A path whose words are ALL `n/a` is
unverifiable by image: the candidate is attached with `unverifiable=true` rather
than looped on.

**A retry budget is required for the same reason.** Serper returns a finite
candidate list per query; without a cap, a path the web simply cannot
illustrate would exhaust the list and then keep re-querying.

### Where the 80/20 sits

| Share | Rated by | Purpose |
|---|---|---|
| 100% | VLM | coverage — every accepted image scored |
| 20% | experts (stratified, with a double-rated overlap slice) | the gold set: ceiling, bias, per-word reliability |

The overlap slice is what makes human–human agreement computable. With one
rater per image you can measure VLM-vs-human but have no idea whether the
number is good, because you never established what two humans score.

### SD_Score and Score_Source — what they actually are

**`SD_Score` is continuous after calibration, not an integer.** Raw ratings are
integers on the 7-point scale (−3…+3) from both instruments. Step 5 fits a
per-axis linear correction `expert ≈ a + b·vlm` on the 20% and applies it to the
80%, which produces real values — `+1.8`, not `+2`.

**`Score_Source` is never `ppi` on an image row.** Prediction-Powered Inference
does not correct individual labels; it produces provably valid confidence
intervals for POPULATION-level quantities — means, quantiles, regression
coefficients — from abundant predictions plus a small gold set. There is no such
thing as "the PPI score of one image". So:

| File | Granularity | Score source | Interval |
|---|---|---|---|
| `kansei_image_scores.tsv` | one row per (image, node) | `expert` (the 20%) or `vlm_calibrated` (the 80%) | prediction interval from calibration residuals |
| `kansei_sd_estimates.tsv` | one row per aggregate (per node, per axis, per mapping coefficient) | `ppi` | **PPI confidence interval** |

PPI's key property is why it is worth the trouble: it assumes NOTHING about the
model supplying the predictions. The VLM may be miscalibrated, overconfident, or
underdispersed and the aggregate inference is still valid — the gold set absorbs
it. That is a far stronger guarantee than "we checked agreement and it looked
acceptable", and it is what makes the mapping coefficients defensible.

### Display-time inheritance — never show the user an empty node

When a leaf has no image that satisfies its own path (the re-search budget ran
out, or the web simply cannot illustrate that combination), the picker does NOT
show a gap. It walks UP the branch and renders an image from the node's own L2
subtree instead.

```
L3 leaf has an attached image?      -> show it
   else any image under the same L2 -> show that, marked "shows {L2}"
   else                             -> honest placeholder
```

Three properties make this safe rather than a lie:

- **Inheritance happens at DISPLAY time, not in the data.** Each image is still
  attached to exactly one (L1,L2,L3) path in `kansei_target_images.tsv`; global
  uniqueness is untouched. The UI borrows a picture, the dataset records nothing.
- **It only ever walks UP the branch the node already belongs to** — never
  sideways to a different branch. The picture is therefore always still correct
  for what the user is looking at, just less specific than the leaf.
- **Inherited images are marked** (`shows {L2}` on hover), so "less specific"
  can never be read as "verified".

**Readiness metrics count exact matches only.** The spec sheet's "paths with a
vetted image" figure ignores inherited images entirely — a display fallback must
never inflate a number that says how much of the ontology has actually been
imaged.

### Known limitation of a multi-agent VLM panel

Running N agents over the same image does NOT give N independent raters. Same
model and prompt produce correlated, low-variance ratings (documented as
variance underdispersion in the silicon-sampling literature), so the effective
sample size is far below N. Report ensemble spread as MODEL uncertainty, never
as perceptual variance across people. PPI is unaffected by this — which is
precisely why the gold set is not optional.

### Outcomes

1. **Per-node exemplar images**, ranked — the ontology picker shows the best
   available image per node, with fallbacks when a better one is claimed
   elsewhere (global uniqueness still applies).
2. **Calibrated SD scores** — the dependent variable for the design-feature
   mapping (Quantification Theory Type I / PLS).
3. **A per-word reliability table** — which of the 310 words are visually
   scorable at all. Words returning overwhelmingly `n/a` stay SELECTABLE in the
   ontology but leave the SCORED set.
4. **PPI-valid coefficients** for the feature→kansei mapping.

`Words_Shown` on each attached image records what it actually demonstrates, so
a node whose own word is `n/a` can still display a correct in-branch image
captioned "shows: heavy, bulky" — without the interface implying the photograph
proves something a photograph cannot.

---

## User Interface Flow

### The interface should use React to visualize the following Kansei nodes selection, with high quality style like shoe cutomization website. L1 should be a high-quality textbox (with 20 pairs Kansei nodes display on the page), and L2/L3 should be displayed like button with proper styling and transition, and all nodes should be displayed with target-searched image under the Kansei word (Always follow the path-based target-search rule). After choosing the design features, let user select their 3 bioparameters: shoe length(cm/ size grading), shoe width(cm/ forefoot max) and shoe height (choose whether is High/Mid/Low-top shoes) with drop-down menu. Overall, pack the UI into the skill 1.

> **Build note.** The three bioparameter dropdowns are implemented
> (`ui/template.html` → `#fLen`, `#fWid`, `#fHgt`). The page is **vanilla JS, not
> React** — a deliberate consequence of shipping it as a single self-contained
> `kansei_studio.html` that opens with no build step and no network. Revisit only
> if the interface needs component state that plain DOM cannot carry.
>
> **Withdrawn:** letting the user link subnodes to the 6 design features by hand
> before the mesh agent. Those features are now extracted from the reconstructed
> geometry by the [Visual Design agent](../VisualDesignAgent/skills/mesh-parameter-extraction/SKILL.md).
```
User types a word (e.g. "husky") as L1 Kansei word'
        |
        v
[kansei-lookup-word] ── HIT ──> show ontology tree path
        |                      L1 → 5 L2 subnodes with correspondent images (user selects)
        |                         → 5 L3 subnodes each (user selects) with correspondent images
        |                         → after confirming, let user choose shoe length(cm/ size grading), shoe width(cm/ forefoot max) and shoe height (choose whether is High/Mid/Low-top shoes) with drop-down menu.
        v                      
[kansei-score-placement]     DONE
        |
    Tier A rescan: found >= 20 sentences?
        |── YES ──> score against 40 branches
        |── NO  ──> REQUEST Market Intelligence ("cold_start")
        |           wait for {corpus, images, co_occurrence}
        |           resume scoring
        v
    Score result:
        |── fits as L2 ──> [validate-structure] ──> [image-association] ──> [commit]
        |── fits as L3 ──> [validate-structure] ──> [image-association] ──> [commit]
        |── no fit     ──> [kansei-mine-antonym]
                                |
                                v
                           new L1 pair proposed
                                |
                                v
                           BUILD the branch here (build_new_root)
                           wait for full branch data
                                |
                                v
                           [validate-structure] ──> [image-association] ──> [commit]
```

### Step 7 — from committed image to geometry

`commit` is not the end of the workflow. Every committed image is a candidate
for **[mesh-parameter-extraction](../VisualDesignAgent/skills/mesh-parameter-extraction/SKILL.md)**,
which is where kansei words finally become numbers:

```
committed asset PNG
   -> clip_review        cheap gate: CLIP image/text similarity vs the node word
   -> meshy_generate     image-to-3D                      [needs MESHY_API_KEY]
   -> segment 6 components   sole toe_box eyelet counter upper vamp
   -> measure                33 parameters, as PROPORTIONS
   -> ground_regions         2D bbox cross-check  -> EXPERT ANNOTATION
   -> extract_direct_params  counts / lacing pattern / perforation via VLM
   -> kansei_mesh_features.tsv
```

**The mesh supplies proportions; the user supplies scale.** A single photograph
carries no absolute size, so every geometric parameter is stored normalised by
`shoe_length` or `shoe_width`. The interface's three bioparameters — length,
width, high/mid/low-top — are the only absolute anchors in the system, and
`global_scale_factor` is what multiplies the proportional model up to them.

### Step 8 — synthesis: words to a printable spec

Steps 1–7 are **analysis** (image → parameters). The last step is **synthesis**
(kansei words → parameters), and the inversion is the whole of Kansei
Engineering. See [mesh-design-spec](../3DMeshGenerationAgent/skills/mesh-design-spec/SKILL.md).

```
selected words + SD-scored exemplars          user's foot (mm)
            |                                        |
   aggregate parameter vectors              build the LAST
   (weighted by SD · gate margin · round)   foot + toe allowance,
            |                               ball girth, heel-to-ball
   detect CONFLICTS between chosen words             |
            |                                        |
            +----------------> scale <---------------+
                                 |
                   validate manufacturability
                                 |
                        kansei_design_spec.json
```

**The 61 parameters are four different kinds and must not be pooled:** numeric
ratios and angles can be interpolated between exemplars; counts and enums are
*chosen*, never averaged; descriptors (texture, colour) are **not geometry at
all** and leave for manufacturing; and two "parameters" are printer constraints
that no kansei word may set.

**A foot is not a shoe is not a last.** `last_grading.csv` encodes the two facts
most often got wrong: toe allowance is functional rather than slack, and
`heel_to_ball` grades more slowly than total length — scale a small last
uniformly and the shoe creases behind the wearer's MTP joints.

Status: the schema (`feature_schema.csv`, 33 parameters) is written and usable;
the pipeline is blocked on the Meshy API key. Previously this step existed
nowhere in the repo — no skill, no schema, no parameter list.

---

## Loop with Trend & Market Intelligence Agent

| Trigger | Request sent | What comes back |
|---|---|---|
| Tier A cached rescan yields < 20 sentences | `{target_word, scope: "cold_start"}` | `{text_corpus[], candidate_images[], co_occurrence{}}` |
| New L1 root needs branch children | *no request* — `build_new_root()` derives them from cached co-occurrence plus LLM top-up | The antonym branch is recorded, not crawled (documented R5 exception) |
| Word placed but images are missing | `{target_word, scope: "images_only"}` | `{candidate_images[]}` |

See [trend_market_intelligence_agent.md](trend_market_intelligence_agent.md) for how each request is handled on that side.
