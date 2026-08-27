#### Trend & Market Intelligence Agent

> **Revised 2026-08-03 against the running system.** Changes from the previous
> version are marked **[REVISED]**, **[NEW]** or **[REMOVED]**.

- **Main mission**: it searches the web for one specific word at a time — never a broad, generic crawl — and brings back only the pages and pictures that actually talk about that word.
- **Main Strategy**: **keyword-scoped search** — like typing "husky sneaker" into a specific site's search bar, or Googling `site:runrepeat.com husky` — instead of reading the whole site again.
- **Only if that comes up short, go get fresh pages.** It runs a targeted search on each source, one at a time, in a ranked order. If a source blocks the request (this already happened with Reddit, FootLocker, and Amazon — all returned errors and were skipped), the agent automatically tries the next source instead of giving up.
- **[NEW] No source is ever retried after a failure within the same request.** The agent moves forward through tiers, never backward.

### Input / output contract **[NEW]**

```
IN   { target_word, scope: "cold_start"|"images_only", reason }
OUT  { target_word, text_corpus[], candidate_images[], base_freq, co_occurrence{} }
```

| Request from Translator | Handled by | Returns |
| --- | --- | --- |
| `{word, scope:"cold_start"}` | Tiers 0→1→2 → fetch-extract | corpus + images + base_freq + co-occurrence |
| `{word, scope:"images_only"}` | `market-intel-target-search` | candidate images only |

### Main Strategy

**Step 1**

- **Tier 0 — Per-source native search, config-driven.** **[REVISED] Each of the 10 whitelisted sources** (not 9) gets a config entry (`has_native_search: bool`, `search_url_template`). If a source has its own search bar, query that directly — most precise, stays within the whitelist. Sources 9 and 10 are Esquire and NiceKicks.
- **Tier 1 — Sitemap-based discovery.** If no native search, fetch the source's `sitemap.xml` once (cached locally), filter URLs by slug/title keyword match against the new word. Zero external API dependency.
- **Tier 2 — Scoped external search, as a last-resort candidate generator only.** `site:domain.com word` via a search API — but critically, every URL it returns still goes through the same mandatory Step 2 extraction below. The search engine never gets to *decide* relevance; it only proposes pages to check.

**[NEW] Escalation threshold:** each tier hands off as soon as it has **≥ 5 candidate URLs**. Tier 2 passes everything it finds regardless of count.

```
For each target word:
    Tier 0: each of 10 whitelisted sources' native search
        |── 200        → extract candidate URLs
        |── 403/503    → SKIP, next source
        |── timeout    → SKIP, next source
        v   candidates >= 5 → fetch-extract → RETURN
    Tier 1: sitemap keyword match
        v   total >= 5     → fetch-extract → RETURN
    Tier 2: scoped search API + Pinterest API (budget sources)
        v   fetch-extract on all candidates → RETURN
```

**Step 2 — Fetch, sentence-split, verify, extract.** This runs on every candidate URL from any tier:

1. Fetch + parse (requests + BeautifulSoup)
2. Sentence-tokenize (spaCy), keep only sentences containing the target word or its lemma.
3. For each surviving sentence, count co-occurrence among the found sentences of pages.
4. For each surviving sentence, walk the DOM for images within the same block (alt text / figcaption / paragraph proximity).

### **[NEW]** Image-source blocklist — measured, not assumed

These hosts appear constantly in image results and **never** return a usable
image; each costs one failed request to discover. They are skipped before
download, in both this agent and the target-image search:

```
tiktok.com   instagram.com   lookaside.instagram.com
cdn.trendhunterstatic.com    pinimg.com (hotlink-protected)
```

In a measured 5-path trace the blocklist accounted for **35 of ~200 rejections** —
requests that were previously spent to learn nothing.

### **[NEW]** A caution about Reddit as an image source

Reddit is already known to block *page* requests and gets skipped at Tier 0.
Its **images** can still surface through scoped image search, and one reached a
committed asset: a post from `r/productphotography` — a lighting-tutorial shot
staging two shoes at odd angles. It passed the automated background check and
then matted badly, producing a damaged asset.

Recommended: treat Reddit image results as out-of-scope for the design corpus.
Sneaker photos posted to discuss *photography technique* are not product
imagery, and nothing in the text pipeline can tell the difference.

### What This Agent Does NOT Do

- **Does not score or place words in the ontology.** That is the Kansei Translator's job. This agent only supplies raw data (sentences + images + co-occurrence counts).
- **Does not do broad crawls.** Every search is scoped to one specific word.
- **Does not fabricate data.** If no source has content about a word, it returns an empty corpus and the Translator handles the failure case.
- **Does not build or modify CSV files.** It returns structured data; the Translator commits.
- **[NEW] Does not vet images for design suitability.** It returns candidates. Whether an image is a usable single-subject product photo on a clean background is decided downstream by the Translator's vision gate — this agent has no view on it.


> **2026-08-18.** The `new_branch` scope and the `market-intel-extend-branch` skill were removed. They were never implemented, and `ui/server.py :: build_new_root()` documents the decision not to: only the entered word's branch is built, from cached co-occurrence plus LLM top-up, with the opposite pole recorded rather than crawled.
