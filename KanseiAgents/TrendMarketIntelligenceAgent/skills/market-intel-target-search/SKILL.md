---
name: market-intel-target-search
description: The acquisition implementation for the whole system — Serper image search per ontology path, the tier-0 native page crawl, the domain blocklist, key rotation, and every download. Returns candidates WITH BYTES. Use whenever any agent needs bytes from the web; nothing else in the project is allowed to fetch.
---

# Market Intel: Target Search (the acquisition service)

**Agent:** [Trend & Market Intelligence](../../trend_market_intelligence_agent.md)
**Bundled script:** `scripts/acquire.py` — the single implementation. Its cache
of raw search results lives beside it in `cache_serper/`.
**Callers:** the Kansei Translator's `kansei-image-vetting`, `ui/server.py`, and
the Visual Design agent's `extract_2d.py`. All three import this module; none of
them opens a socket.

## Why this skill is named after the search

Because the search is here. The Translator's `kansei-image-vetting` drives the
per-path loop and decides whether a round was good enough, but every byte that
loop judges is fetched by this module. Reading the folder name is meant to
answer "where does the crawling actually happen" without opening a file.

## Public contract

| Call | Returns |
|---|---|
| `search_round(row, n, ring=)` | `(query, [meta])` for **round n only** — no download |
| `fetch_batch(metas, limit=, exclude=, on_skip=)` | candidates **with `bytes`** |
| `fetch(url)` | `(bytes, mime)`, raises on transport failure |
| `tier0_sentences(word, budget=)` | `(sentences, trace)` — the tier-0 page crawl |
| `build_queries(row)` / `is_blocked(url)` | query ladder / blocklist |
| `keyring()` / `load_key(name)` | Serper key rotation / shared `.env` access |
| `cache_axis_index()` | re-export of the cached-page index (reads, never fetches) |
| `kansei_root()` | the shared data root, found via the `.kansei_root` marker |

## Two load-bearing design rules

1. **It returns bytes, not URLs.** Returning URLs would force the caller to
   download in order to vet, putting fetching back on the adjudication side.
   This one choice is what makes the agent split real rather than nominal.

2. **`search_round` and `fetch_batch` are separate, and both are lazy.** A
   measured trace filled 3 of 5 paths on round 1, so an eager "run all 5 rounds
   and download everything" service would multiply search spend roughly
   fivefold for no gain. The caller decides whether the next round is worth
   paying for; this module never decides how many rounds are worth it.

## The query ladder

`"{L3} {L2} {L1} sneaker"` — most specific word first, root kansei axis last —
then progressively looser rounds, via `google.serper.dev/images`. Serper bills
per QUERY, not per result, so each round asks for a wide pool (`FETCH_N = 20`);
only the survivors of the reachability check ever cost the caller a vision call.

## Image blocklist — measured, not assumed

Skipped before download; each would otherwise cost one failed request to
discover. In a 5-path trace these accounted for **35 of ~200 rejections**.

```
tiktok.com   instagram.com   lookaside.instagram.com
cdn.trendhunterstatic.com    pinimg.com    reddit.com / redd.it
```

Reddit is blocked for pages at tier 0, but its **images** once reached the
pipeline through scoped search and one became a committed asset — an
`r/productphotography` lighting-tutorial shot staging two shoes at odd angles,
which then matted badly. Photos posted to discuss *photography technique* are
not product imagery, and nothing in the text pipeline can tell the difference.
Blocked on both paths now.

`pinimg.com` is on that list, which is why the Pinterest route described in
older plans has never run: it is hotlink protected. Treat the ScrapeCreators
$47/month line as withdrawn, not pending.

## What this skill does NOT do

- **Does not vet.** Whether a picture is a usable, well-framed subject on a
  clean background is `kansei-image-vetting`'s call. The blocklist is not a
  counter-example: a TikTok URL is skipped because it 403s, not because the
  picture would be bad.
- **Does not deduplicate against the committed dataset.** Global URL uniqueness
  and perceptual-hash uniqueness both depend on `kansei_target_images.tsv`,
  which this agent does not own and must not read. The caller passes `exclude`.
- **Does not write any CSV or TSV.**
