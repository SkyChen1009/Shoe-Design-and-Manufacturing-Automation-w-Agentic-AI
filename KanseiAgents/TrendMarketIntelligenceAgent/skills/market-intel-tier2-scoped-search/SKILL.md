---
name: market-intel-tier2-scoped-search
description: Last-resort scoped external search (site:-scoped search API queries + Pinterest) for a target word, used only when Tier 0 and Tier 1 combined still yield fewer than 5 candidate URLs. Never a broad open-web search.
---

# Market Intel Tier 2 — Scoped External Search (Last Resort)

**Agent:** [Trend & Market Intelligence](../../trend_market_intelligence_agent.md)
**Trigger:** `market-intel-tier0-native-search` yielded fewer than 5 candidate URLs.

## Process

1. Use a search API (SerpAPI / Google Custom Search / Bing Web Search) with scoped queries:
   ```
   site:runrepeat.com "{target_word}" sneaker
   site:zappos.com "{target_word}" shoe
   ```
   One query per whitelisted domain. No open-web search — always scoped to known sources.

2. Additionally, if Pinterest API credentials exist:
   - Query Pinterest search: `"{target_word} sneaker"`, limit 20 pins.
   - Pinterest is image-first: each pin returns `{image.original.url, title, description}`.
   - These go directly to the image pool (`market-intel-target-search`) AND their descriptions go to the text pool (`market-intel-fetch-extract`).

3. **Every URL returned by search still goes through `market-intel-fetch-extract`.** The search engine never decides relevance — it only proposes pages to check.

## Budget

Search API ($40/month) + ScrapeCreators Pinterest API ($47/month) — only invoked when Tier 0+1 are insufficient.
