# Trend & Market Intelligence Agent

## Mission description

Search the web for one specific word at a time — never a broad, generic crawl —
and bring back only the pages and pictures that actually talk about that word.
This agent is the [Kansei Translator](../KanseiTranslatorAgent/kansei_translator_agent.md)'s
data supplier: it fires only when the Translator cannot find enough evidence in
the cached corpus.

**It is also the only part of the system permitted to open a socket.** Every
network call any agent makes goes through `acquire.py` in this folder.

## What is in this folder

```
TrendMarketIntelligenceAgent/
├── trend_market_intelligence_agent.md      this file
├── crawler/
│   ├── fetcher.py        source registry + polite HTTP + disk cache
│   ├── run_crawl.py      the bulk corpus crawl driver
│   └── cache/            1,081 cached pages, 916 MB — the corpus everything reads
└── skills/
    ├── market-intel-target-search/         ★ the implementation
    │   ├── scripts/acquire.py              search + download + blocklist + keys
    │   └── cache_serper/                   raw search results, cached per query
    ├── market-intel-tier0-native-search/   spec: per-source native search
    ├── market-intel-tier2-scoped-search/   spec: scoped external search
    └── market-intel-fetch-extract/         spec: fetch → split → co-occurrence
```

Three of the four skills are **specifications**; `market-intel-target-search` is
where they are actually implemented. `acquire.tier0_sentences()` is tier 0,
`acquire.serper_search()` / `search_round()` is tier 2, and
`acquire.fetch()` / `fetch_batch()` is fetch-extract.

**`crawler/cache/` is acquired here and read by others.** The Translator's
ontology scripts and `ui/server.py`'s corpus index both read those 1,081 pages.
That is the one asset that cannot be split cleanly, so ownership is stated
rather than pretended away: this agent writes it, everyone else reads it, and
`acquire.cache_axis_index()` exists so a reader never has to import `fetcher`.

**Keys live at the data root**, in `KanseiAgents/.env` (`SERPER_API_KEY`,
`MESHY_API_KEY`), not in this folder — the Visual Design agent needs a key from
it and must not have to reach inside a sibling agent. `acquire.load_key()` is
the one reader.

## Input contract

A structured request from the Kansei Translator Agent:
```
{
  target_word: string,          // the word to search for
  scope: "cold_start" | "images_only",
  reason: string                // why the Translator needs this
}
```

## Output contract

```
{
  target_word: string,
  text_corpus: string[],        // sentences containing the word
  candidate_images: [{url, alt, context_snippet, source, bytes}],
  base_freq: number,            // sentence count for the word
  co_occurrence: {word: count}  // co-occurrence with existing vocab
}
```

## THE AGENT BOUNDARY — this agent owns every network call

**Migrated 2026-08-04.** Before that, the Kansei Translator held a Serper key, a
download loop, a domain blocklist and a query ladder, and `ui/server.py` had
grown a second private copy of the tier-0 crawl. The two agents could not be
reasoned about or run independently.

The line is **acquisition vs adjudication**:

| | Trend & Market Intelligence | Kansei Translator |
|---|---|---|
| | **ACQUIRES bytes** | **ADJUDICATES bytes** |
| owns | query ladder, blocklist, Serper, downloads, tier-0 page search | vision gate, prune, phash, word/axis scoring, attach, commit |
| caches | `cache_serper/`, `crawler/cache/` | `cache_vlm/`, `cache_sd/`, `assets/` |
| keys | reads the shared `.env` | — |

See `skills/market-intel-target-search/SKILL.md` for the full public contract of
`acquire.py` and the two design rules (returns bytes not URLs; lazy per-round)
that make the split real rather than nominal.

### Enforcement

`KanseiTranslatorAgent/skills/kansei-image-vetting/scripts/selftest.py` walks
**every** `.py` file under `KanseiTranslatorAgent/` and fails if any of them
imports `requests`, `urllib`, or `fetcher`. `acquire` is the one sanctioned
door. The check is free and deterministic, so the boundary cannot rot silently.
It also asserts that `cache_serper/` sits under this agent and that both sides
resolve the same data root.

## Skills

| Skill | Trigger | Exit condition |
|---|---|---|
| `market-intel-tier0-native-search` | Every request starts here | >= 5 candidate URLs → `market-intel-fetch-extract`. Else → `market-intel-tier2-scoped-search` |
| `market-intel-tier2-scoped-search` | Tier 0 yielded < 5 candidates | All results → `market-intel-fetch-extract` regardless of count |
| `market-intel-fetch-extract` | Every candidate URL from either tier | Returns `{text_corpus, candidate_images, base_freq, co_occurrence}` to the Translator |
| `market-intel-target-search` | Any request for bytes, from any agent | Search results / images **with bytes**. **Implementation: `scripts/acquire.py`** |

**No source is ever retried after a failure within the same request. The agent
moves forward through tiers, not backward.**

```
For each target word:
    Tier 0: try each whitelisted source's native search
        |── 200        → extract candidate URLs
        |── 403/503    → SKIP, next source
        |── timeout    → SKIP, next source
        v
    If candidates >= 5 → fetch-extract → RETURN
        v
    Tier 2: scoped search API
        v
    fetch-extract on all candidates → RETURN
```

### Two tiers, not three (changed 2026-08-18)

The plan called for a Tier 1 that keyword-matched each source's `sitemap.xml`
between the two tiers above. It was specified in full and never written — the
string `sitemap` appears in no `.py` file in the project — so the skill was
removed rather than left standing as a capability that does not exist. If it is
ever wanted, the spec is recoverable from
`_backups/pre_restructure_20260818-163648.zip`.

**A `market-intel-extend-branch` skill was removed the same day**, for a
stronger reason than "unimplemented". It promised to crawl a new L1 root, its
antonym, and all five L2 children of each — 62 nodes. The runtime deliberately
does not do that. `ui/server.py :: build_new_root()` builds only the entered
word's branch, from cached co-occurrence plus LLM top-up, and its docstring
records why: *"a full second branch is a large crawl, and the user asked for the
entered root to be usable now."* The opposite pole is recorded, not developed —
the same documented R5 exception `kansei-mine-antonym` describes. Branch
extension is a Translator operation that occasionally asks this agent for
sentences; it was never a crawl of its own.

---

## Loop with the Kansei Translator

| Request from Translator | Which skill handles it | What it returns |
|---|---|---|
| `{word, scope: "cold_start"}` | Tier 0 → Tier 2 → `market-intel-fetch-extract` | `{text_corpus[], images[], base_freq, co_occurrence}` |
| `{word, scope: "images_only"}` | `market-intel-target-search` | `{candidate_images[]}` **with bytes** |

The Translator triggers this agent only when the cached corpus cannot answer:

| Trigger | Scope |
|---|---|
| Tier A cached rescan yields **< 20 sentences** (`MIN_SENTENCES`) | `cold_start` |
| A path has no image, or a round returned nothing usable | `images_only` |

## What this agent does NOT do

- **Does not score or place words in the ontology.** That is the Translator's
  job. This agent supplies raw data only.
- **Does not do broad crawls.** Every search is scoped to one specific word.
- **Does not fabricate data.** No content for a word means an empty corpus, and
  the Translator handles the failure case.
- **Does not build or modify CSV/TSV files.**
- **Does not vet images for design suitability.** It returns candidates with
  bytes; whether a picture is usable is the Translator's vision gate.
- **Does not decide how many rounds to run.** It serves the round it is asked
  for. Escalation is the Translator's call, because only the Translator knows
  whether the path filled.
