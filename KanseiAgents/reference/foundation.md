# Foundation: Data Assets and Code Modules

Referenced by skills across all four agents. This is background/system documentation, not a skill itself — read it when a skill body points here for schema or module detail.

## Folder layout

Restructured 2026-08-18: one top-level folder per agent, siblings under the
shared data root. Nothing about "who owns this file" is implicit any more.

```
KanseiAgents/                           the shared data root
├── .kansei_root                        marker file — every script walks up to it
├── .env                                SERPER_API_KEY, MESHY_API_KEY (shared secrets)
├── kansei_*.csv / *.tsv / *.jsonl      all instance data, see table below
├── crawl_manifest.json
├── reference/                          this folder — shared docs, loaded on demand
├── _backups/                           pre-restructure snapshot of every source file
│
├── KanseiTranslatorAgent/              ADJUDICATES: words, rules, images
│   ├── kansei_translator_agent.md
│   ├── ontology/                       lexicon, R7/R8/R9 gates, rebuild pipeline
│   └── skills/
│       ├── kansei-lookup-word/  kansei-score-placement/  kansei-validate-structure/
│       ├── kansei-build-new-root/  kansei-mine-antonym/  kansei-commit/
│       ├── kansei-studio-ui/
│       └── kansei-image-vetting/       scripts/image_vetting.py + cache_vlm/, cache_sd/, assets/
│
├── TrendMarketIntelligenceAgent/       ACQUIRES: the only agent that fetches
│   ├── trend_market_intelligence_agent.md
│   ├── crawler/                        fetcher.py, run_crawl.py, cache/ (1,081 pages, 916 MB)
│   └── skills/
│       ├── market-intel-target-search/ scripts/acquire.py + cache_serper/
│       ├── market-intel-tier0-native-search/  market-intel-tier2-scoped-search/
│       └── market-intel-fetch-extract/
│
├── VisualDesignAgent/                  image → mesh → parameters
│   ├── visual_design_agent.md
│   └── skills/mesh-parameter-extraction/   extract_2d.py, meshy_client.py, feature_schema.csv
│
├── 3DMeshGenerationAgent/              words → spec → printable model
│   ├── mesh_generation_agent.md
│   └── skills/mesh-design-spec/            aggregate.py, compose_design.py, resolve_size.py, ...
│
└── ui/                                 the runtime that wires the agents together
    ├── template.html                   interface source — edit this
    ├── build_ui.py                     regenerates the page from live CSVs
    ├── server.py                       Flask backend that EXECUTES the pipeline
    ├── kansei_studio.html              generated standalone page
    ├── kansei_studio.fragment.html     generated body-only, for publishing
    └── corpus_index.pkl                cached inverted index, ~2 min to rebuild
```

**`ui/` is deliberately not inside any agent folder.** `server.py` imports from
all four and owns none; it is the runtime, not a fifth agent.

**Why scripts live with their skill:** a skill directory is self-contained and
portable, so `image_vetting.py`, `acquire.py` and `extract_2d.py` each sit with
the skill that owns them, alongside their own caches. The Translator's shared
analysis modules (`rebuild_final.py`, `groundability.py`, `semantic_compat.py`,
`analyze.py`, ...) stay together in `KanseiTranslatorAgent/ontology/` because
several skills and the build pipeline all call them — duplicating those would
mean applying every future bugfix (like the R8 passthrough bug,
`ontology_state.md` item 3) in four or five places.

**How scripts find their data.** Every script walks *up* from its own location
until it finds the `.kansei_root` marker, and treats that directory as the data
root. It replaced counting parent directories
(`os.path.dirname(os.path.dirname(...))`), which broke the moment an agent
folder was inserted above the skills. Depth no longer matters, so a skill can be
moved between agents without touching a line of path code.

**Two things cross agent lines on purpose**, and both are read-only: the page
cache under `TrendMarketIntelligenceAgent/crawler/cache/` is written by the
Trend agent and read by the Translator's ontology scripts and the corpus index;
and `.env` sits at the root rather than inside Trend, because the Visual Design
agent needs `MESHY_API_KEY` and must not reach into a sibling.

## Data assets (all in `KanseiAgents\`)

| File | What it is | How it was built |
|---|---|---|
| `kansei_L1_final.csv` | 20 bipolar pairs (40 L1 root words), two-axis balanced | Bottom-up: 1,081 pages crawled → adjectives discovered via WordNet POS + gradability test → lemmatized → antonym-paired → performance/aesthetic axes derived separately (density-split at 4 aesthetic markers per 1k words) → merged with word-level de-dup + reserved aesthetic slots → 6 both + 7 aesthetic + 7 performance |
| `kansei_final_ontology.csv` | 986 rows, 38/40 branches × 31 nodes = up to 1,240 positions (currently 1,199 filled) by 310 distinct words | For each L1 root: rank all 1,661 candidate adjectives by `apply_reuse_penalty(balanced_score(L1, word), word, global_reuse)` → pick top 5 as L2 (enforcing R4/R5/R7/R8/R9) → for each L2: rank again anchored on L2 → pick top 5 as L3 (enforcing R4/R6/R7/R8/R9, checked against BOTH the L2 parent and the L1 grandparent) → 3-tier fallback chain if sparse. See `ontology_rules.md` for the full R4-R9 rule set and `build_pipeline.md` for how to regenerate this file end to end |
| `kansei_final_relevance.csv` | Top 10 balanced-score candidates per L1 root | Same scoring as ontology construction — the ranked candidate list from which L2/L3 were drawn |
| `kansei_target_images.tsv` | Per-ontology-path image results — one Serper.dev query per (L1,L2,L3) path, filtered to real product photos with zero image reuse (URL or perceptual-hash) across paths. **The only image table.** `kansei_images.tsv` and its opportunistic harvest were removed 2026-08-18: nothing read it | See the `kansei-image-vetting` skill |
| `kansei_adjectives_discovered.csv` | 1,661 candidate adjectives with corpus frequency (min_count=3) | Scanned all cached pages → kept tokens that: appear >= 3 times, are mostly lowercase (< 60% capitalized = not proper noun), and EITHER end in a standard adjective suffix (-able/-ive/-ic/-ous/-ful/-ish/-less/-y/-ent/-ant/-ary) OR end in -ed/-ing AND show gradable collocation (follows a degree adverb like "very/quite/really" OR precedes a product noun like "shoe/midsole/design") at least 3 times — the -ed/-ing collocation gate recovers real participial descriptors ("streamlined", "engineered") that the plain-suffix rule silently excluded. Filtered through STOPWORDS + DENY lists in `adjectives.py` |
| `semantic_compat_cache.json` (in `KanseiTranslatorAgent/ontology/`) | Cached LLM judgments for every (parent, child) word pair evaluated for Rule R8 | Grows across every `rebuild_final.py` / `semantic_compat.py` run; case-insensitive `parent\|child` keys, `true` = contradictory |
| `crawl_manifest.json` | Run metadata: pages per source, hits, sentences, kansei descriptions | Generated by `run_crawl.py` on each run |

## Code modules (`KanseiTranslatorAgent\ontology\`, except `fetcher.py`)

| Module | Role |
|---|---|
| `fetcher.py` (**now in `TrendMarketIntelligenceAgent/crawler/`**) | Source registry (10 sources + blocked list), polite HTTP with 1.5s delay, SHA1-hashed disk cache under `crawler/cache/`. Provides `build_cache_axis_index()` for density-based axis mapping. Reachable from the Translator side only through `acquire.cache_axis_index()`. |
| `analyze.py` | `html_to_text(html)` strips non-body elements. `count_l1(text)` counts exact occurrences of L1 surface forms (147 variants across 40 words). `cooccurrence_open(text, adj_vocab)` builds sentence-window co-occurrence between anchors and any discovered adjective. `corpus_units(text)` counts kansei-bearing sentences for the 12,400 target. |
| `adjectives.py` | `build(min_count=3)` scans all cached HTML, applies the suffix + -ed/-ing collocation-gated filter, emits `kansei_adjectives_discovered.csv`. Run before any rebuild to refresh the adjective vocabulary. |
| `derive_l1.py` | `load_corpus_freq(axis)` reads cached pages (optionally filtered by aesthetic-word density), counts token frequency + degree-adverb grading + pre-noun collocation. `extract_candidates()` applies all filters + lemmatization. `build_pairs()` uses WordNet + domain antonym map to form bipolar pairs ranked by combined frequency. One-time step — only re-run if the L1 root set itself needs to change. |
| `merge_axes.py` | `derive_axis("performance")` and `derive_axis("aesthetic")` produce separate pair rankings. `merge()` reserves aesthetic slots first, fills with performance, enforces word-level de-dup (no word in two pairs). One-time step, paired with `derive_l1.py`. |
| `groundability.py` | `is_groundable(word)` implements Rule R7 — see `ontology_rules.md`. |
| `semantic_compat.py` | `is_compatible(parent, child)` / `filter_compatible(parent, ranked_candidates)` implement Rule R8 — see `ontology_rules.md`. |
| `kansei_dimension.py` | `is_kansei_dimension(word)` / `filter_dimension(ranked_candidates)` implement Rule R9 — see `ontology_rules.md`. Static, human-reviewed `VALENCE_DENY`/`DIMENSION_OVERRIDE` lists resolve almost all current vocabulary instantly; an LLM call is only a fallback for genuinely new words. |
### Runtime (`KanseiAgents\ui\`)

| Module | Role |
|---|---|
| `server.py` | Flask backend that actually runs the placement pipeline against the cached corpus and live sources, importing the real rule modules rather than reimplementing them. Owns the inverted corpus index, `normalize_input()`, `build_new_root()`, and `/api/commit` — the only data-mutating endpoint in the project. Full contract and operational hazards in `runtime_api.md`. |
| `build_ui.py` | Reads the live CSVs and injects them into `template.html`, emitting a standalone page and a body-only fragment. **Re-run after every `rebuild_final.py`** or the interface silently drifts from the ontology. Drops image rows whose `(L1,L2,L3)` path no longer exists. |
| `template.html` | Interface source — edit this. The generated `kansei_studio*.html` are overwritten on every build. |

| `rebuild_final.py` | `scan()` builds the full co-occurrence matrix + base_freq. `balanced_score()` computes `PMI × log2(freq)`. `apply_reuse_penalty()` prevents a small set of generically-strong words from winning every branch. `build_ontology()` selects L2/L3 with R4-R9 enforcement + reuse-penalty-aware 3-tier fallback chain. **The main entry point for regenerating the ontology.** |

Bundled skill scripts — each used by exactly one skill, so each lives inside
that skill's own directory rather than here:

| Module | Lives at | Role |
|---|---|---|
| `image_vetting.py` | `KanseiTranslatorAgent/skills/kansei-image-vetting/scripts/` | Per-ontology-path image adjudication: the 5-rule vetting pipeline, prune, perceptual-hash dedup, attach. Produces `kansei_target_images.tsv`. Working caches (`cache_vlm/`, `cache_sd/`, `assets/`) sit alongside it. Was `target_search.py` until 2026-08-18 — a name that advertised a search it does not perform. |
| `acquire.py` | `TrendMarketIntelligenceAgent/skills/market-intel-target-search/scripts/` | The system's only fetcher: Serper query ladder, tier-0 native page search, downloads, domain blocklist, key rotation. Returns bytes, never URLs. Caches raw search results in `cache_serper/`. |
| `extract_2d.py` / `meshy_client.py` | `VisualDesignAgent/skills/mesh-parameter-extraction/scripts/` | 2D anchoring of the six components, and the Meshy image-to-3D client. The Meshy client is a network client, which is legal here and banned in `KanseiTranslatorAgent/`. |
| `aggregate.py` / `compose_design.py` / `resolve_size.py` … | `3DMeshGenerationAgent/skills/mesh-design-spec/scripts/` | Exemplar aggregation, constraint repair, sizing from the user's foot, scaling and verification. |

**Removed 2026-08-18:** `collect_images.py` (`kansei-image-association`) and
`audit_images.py` (`kansei-view-classification`). The first produced
`kansei_images.tsv`, which only the second read; the second ran on Gemini and
returned 0% across two stratified samples (33 and 158 images) with persistent
`429 RESOURCE_EXHAUSTED`, and `image_vetting.py`'s gpt-4o-mini pass had already
replaced it. Both scripts, their skills and the table are recoverable from
`_backups/pre_restructure_20260818-163648.zip`.
