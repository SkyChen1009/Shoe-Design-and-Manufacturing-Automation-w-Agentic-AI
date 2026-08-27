# Automated Build Pipeline

The ordered sequence of scripts that build/rebuild `kansei_final_ontology.csv` from a raw corpus. Every step is idempotent and cache-backed, so re-running the whole pipeline after a code change costs API calls only for genuinely new (word, word) pairs or (image) candidates — everything already resolved is read from disk.

Step 1 runs from `TrendMarketIntelligenceAgent/crawler/` — it is the only step that fetches. Steps 2-6b run from `KanseiTranslatorAgent/ontology/`, which holds the shared analysis modules. Step 7 runs from its own skill's `scripts/` folder. See `foundation.md` for the full layout and why scripts sit where they do.

| # | Step | Command | Produces | One-time or every rebuild? |
|---|---|---|---|---|
| 1 | Crawl corpus | `python run_crawl.py` (from `TrendMarketIntelligenceAgent/crawler/`) | `TrendMarketIntelligenceAgent/crawler/cache/*.html` (1,081 pages), `crawl_manifest.json` | One-time, or whenever more source pages are wanted (see `market-intel-*` skills for targeted re-crawls) |
| 2 | Discover adjectives | `python adjectives.py` (from `KanseiTranslatorAgent/ontology/`) | `kansei_adjectives_discovered.csv` | Every rebuild (cheap, no API calls — pure corpus scan) |
| 3 | Derive L1 root pairs | `python derive_l1.py` then `python merge_axes.py` (from `KanseiTranslatorAgent/ontology/`) | `kansei_axis_*.csv` → `kansei_L1_final.csv` | One-time — only re-run if the 40 L1 root words themselves need to change (rare; changes the whole tree's shape) |
| 4 | Build ontology (R4-R9) | `python rebuild_final.py` (from `KanseiTranslatorAgent/ontology/`) | `kansei_final_ontology.csv`, `kansei_final_frequency.csv`, `kansei_final_relevance.csv` | Every rebuild. Prints a report: row count, branches at 31/31, distinct words, R4/R5 violation count, plus a `WARNING` line for any branch that fell short of 31 nodes. **This is the main step** — R7 (`groundability.py`), R8 (`semantic_compat.py`), and R9 (`kansei_dimension.py`) are all called from inside it automatically, so a clean run here already implies all three audits passed for every word actually selected. |
| 5 | Audit R7 (groundability) | `python groundability.py` (from `KanseiTranslatorAgent/ontology/`) | Console report only | Verification pass — confirms 0 non-groundable words across the CURRENT ontology file. |
| 6 | Audit R8 (semantic contradictions) | `python semantic_compat.py` (from `KanseiTranslatorAgent/ontology/`) | Console report + grows `semantic_compat_cache.json` | Verification pass — re-checks every (L1,L2), (L2,L3), AND (L1,L3) pair in the current ontology file. Should report 0 after step 4; if not, the fix is almost always in `rebuild_final.py`'s candidate-filtering logic, not a one-off data patch. |
| 6b | Audit R9 (kansei dimension) | `python kansei_dimension.py` (from `KanseiTranslatorAgent/ontology/`) | Console report + grows `kansei_dimension_cache.json` | Verification pass — re-checks every L2/L3 word in the current ontology file against the static `VALENCE_DENY`/`DIMENSION_OVERRIDE` lists. Should report 0. If a genuinely new word looks miscategorized, don't just re-prompt the LLM — review it by hand and add it to the appropriate static list in `kansei_dimension.py` (see that file's docstring for why). |
| 7 | Per-path image vetting | `python scripts/image_vetting.py [N] [--start=K]` (from `KanseiTranslatorAgent/skills/kansei-image-vetting/`) | `kansei_target_images.tsv` | See the `kansei-image-vetting` skill. Resumable. Requires `SERPER_API_KEY` and `OPENAI_API_KEY` (reads the shared `.env` at the data root if not in the environment). Step 7 used to be an opportunistic harvest into `kansei_images.tsv`; that step and its table were removed 2026-08-18 because nothing downstream read them. |

**Typical full-rebuild invocation after changing a rule (R4-R9) or the discovery filters:**
```bash
cd KanseiAgents/crawler
python adjectives.py && python rebuild_final.py && python groundability.py && python semantic_compat.py && python kansei_dimension.py
```
The last three calls should all report zero violations; if any doesn't, do not proceed to skill usage or to step 8 — fix the rule logic and re-run steps 4-6b until clean (rebuild → audit → if nonzero, fix the SELECTION code, not the data → rebuild → audit again).

## Step 9 — regenerate the interface

```bash
cd KanseiAgents/ui
python build_ui.py          # embeds images as data URIs; --no-embed keeps remote URLs
```

The page embeds a snapshot of the ontology, so this **must** follow any rebuild or the
interface drifts from the data it claims to show.

## Step 10 — run the live engine (optional)

```bash
cd KanseiAgents/ui
python server.py            # http://127.0.0.1:5000
```

Needed only for the novel-word path: placing a word the ontology does not contain,
developing a new root, acquiring per-path images, and committing. Without it the page
still works for everything already in the ontology and says so honestly when it cannot
reach the engine. See `runtime_api.md`.
