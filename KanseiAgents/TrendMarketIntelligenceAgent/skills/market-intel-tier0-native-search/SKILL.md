---
name: market-intel-tier0-native-search
description: Search the 10 whitelisted sneaker-review sources' own native search for one specific target word. Use this FIRST for every incoming word-search request, before any sitemap or external search fallback.
---

# Market Intel Tier 0 — Per-Source Native Search

**Agent:** [Trend & Market Intelligence](../../trend_market_intelligence_agent.md)
**Trigger:** every request starts here — this is the most precise and polite method.

## Process

1. Iterate through the 10 whitelisted sources in ranked order:

   | Priority | Source | Has native search | Search URL template |
   |---|---|---|---|
   | 1 | RunRepeat | Yes | `https://runrepeat.com/search?query={word}` |
   | 2 | RunRepeat /guides | Yes | `https://runrepeat.com/guides?q={word}` |
   | 3 | Zappos | Yes | `https://www.zappos.com/{word}` |
   | 4 | GearJunkie | Yes | `https://gearjunkie.com/?s={word}` |
   | 5 | WearTesters | Yes | `https://weartesters.com/?s={word}` |
   | 6 | Solereview | Yes | `https://www.solereview.com/?s={word}` |
   | 7 | DoctorsOfRunning | Yes | `https://www.doctorsofrunning.com/search?q={word}` |
   | 8 | BelieveInTheRun | Yes | `https://believeintherun.com/?s={word}` |
   | 9 | Esquire | Yes | `https://www.esquire.com/search/?q={word}+sneaker` |
   | 10 | NiceKicks | Yes | `https://www.nicekicks.com/?s={word}` |

2. For each source:
   - Fetch the search results page via `requests` with polite delay (1.5s minimum).
   - Extract result links matching the source's existing `link_pat` regex (from `crawler/fetcher.py`).
   - If the source returns 403/503 (known: FootLocker, SneakerNews, Amazon are blocked), **skip immediately** and try the next source. Do not retry or escalate.
3. Collect candidate URLs from all sources that responded.
4. Pass all candidate URLs to `market-intel-fetch-extract`.

## Exit condition

If >= 5 candidate URLs are found, proceed to `market-intel-fetch-extract`. If < 5, continue to `market-intel-tier2-scoped-search`. (There is no sitemap tier: it was specified, never implemented, and removed 2026-08-18.)
