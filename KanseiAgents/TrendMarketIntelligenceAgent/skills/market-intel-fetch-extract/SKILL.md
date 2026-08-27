---
name: market-intel-fetch-extract
description: Fetch a candidate URL, cache it, sentence-split it, keep only sentences containing the target word, and extract co-occurrence counts and nearby images. Use this on every candidate URL produced by any of the three search tiers.
---

# Market Intel: Fetch, Sentence-Split, Verify, Extract

**Agent:** [Trend & Market Intelligence](../../trend_market_intelligence_agent.md)
**Trigger:** called on every candidate URL from either tier (`market-intel-tier0-native-search` or `market-intel-tier2-scoped-search`).

## Process

1. **Fetch + cache.** Download the page via `requests` (polite, 1.5s delay). Cache to `crawler/cache/` with URL hash. If already cached, read from disk.

2. **Parse.** Strip navigation/scripts/styles via BeautifulSoup. Extract body text.

3. **Sentence-tokenize.** Split text at sentence boundaries (`. ! ?`). Keep only sentences containing the target word or its lemma.
   - Example: target "husky" → keep sentences containing "husky", "huskier", "husky-looking".
   - Discard all other sentences — this agent is keyword-scoped, not broad.

4. **Co-occurrence counting.** For each surviving sentence:
   - Tokenize into the existing adjective vocabulary (1,661 words from `kansei_adjectives_discovered.csv`) + the 40 L1 words.
   - Count co-occurrence: `anchor_co[target_word][existing_word] += 1` for every existing vocabulary word in the same sentence.
   - This **extends** the existing co-occurrence matrix — new row/column, not a full rebuild.

5. **Compute base frequency:** `base_freq[target_word]` = total number of surviving sentences.

6. **Image extraction from context.** For each surviving sentence:
   - Walk the DOM to find `<img>` tags within the same block element (paragraph, figure, list item).
   - Extract: `{url, alt_text, context_snippet}` (the sentence text serves as the context).
   - Apply size filter (>= 200px) and appearance filter (no lab/measurement keywords).
   - These are the candidate images — tagged with the target word because the word literally appeared next to them.

## Output to Kansei Translator

```
{
  target_word,
  text_corpus: [surviving sentences],
  candidate_images: [{url, alt, context_snippet, source}],
  base_freq: sentence count,
  co_occurrence: {word: count}
}
```
