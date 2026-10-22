# Trend & Market Intelligence agent

**Job:** find images on the web for one kansei path at a time — never a broad crawl.
It is the only agent that opens network connections; every other agent gets
bytes through it.

## Tools (code in this folder)

| file | what it does |
|---|---|
| `acquire.py` | `search_round(row, n)` builds the n-th query for a path and calls Serper image search (cached in `data/cache/serper/`); `fetch_batch()` downloads candidates in parallel, skipping blocked domains and already-used URLs; `load_key()` reads `.env` |

## Inputs → outputs

- **in:** a path `{L1, L2}` from the ontology, a round number, URLs to exclude
- **out:** candidate images `{url, bytes, mime, title, source}` — unjudged

## Boundaries

- Does **not** decide whether an image is good. That is the Translator's job.
- Search rounds widen step by step (`MAX_ROUNDS`); the caller stops as soon as
  a path is filled, so search spend tracks need, not a fixed budget.

## Data it owns

`data/cache/serper/` — raw search results, one JSON per query.

## Keys

`SERPER_API_KEY` in `KanseiAgents/.env` (several keys allowed; it rotates on quota).
