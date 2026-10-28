---
name: image-search
description: Find candidate images on the web for one path at a time and download them for judging; keep one shoe model per root; write better queries when a search keeps failing. Use whenever a path, a poll pool or a reading needs candidates.
---

# Image search

**Agent:** Trend & Market Intelligence · **Code:** `agents/trend/acquire.py`
(`search_round`, `fetch_batch`, `build_queries`, `model_line`) ·
**Data:** `data/cache/serper/`

## Scope

One path (or one root, for a poll pool) at a time — never a broad crawl. This
agent finds and downloads; it **never judges** an image. Judging is the
Translator's `image-vetting`.

## Queries

- Default ladder for a path `(root, L2)`, 3 rounds, every round keeps both
  words (an image can only pass if a word shows, so a round that drops one
  wastes the search):
  `"{L2} {root} sneaker"` → `"{L2} {root} shoe"` → `"{L2} {root} sneaker product photo"`.
- Under a user reading, use the reading's own queries instead
  (`search_round(..., queries=[...])`), written by Claude from the user's
  picks: 3–7 words, the feature word plus "sneaker" or "shoe", no brands. The
  root is already in what the picks mean, so these may leave it out.
- A later poll set uses Claude's queries for kinds of the root the earlier
  sets did not show (`kansei-poll`).
- Serper bills per **query**, not per result: take 20 results per query, and a
  later round runs only if the earlier one filled nothing.

## One shoe model per root

`model_line(title)` reads a known model line from the result's title, family
level (every Jordan is one line; `MODEL_LINES`). A root never fills with one
model: a second shoe of a line already on the root is skipped before download
(`image-vetting`, lesson L4). When one model not in the list floods a root,
add it to `MODEL_LINES`.

## Sneakers only

The project designs sneakers. `not_sneaker(title)` skips a result whose title
names another kind of shoe (heel, loafer, Mary Jane, boot, sandal…) before
download, logged `not_sneaker:<kind>`. Queries always say "sneaker". (On
2026-10-28 a "retro … shoe" query put two heels into retro's poll set 2.)

## Known traps

- In sneaker retail "Retro" mostly means a re-release (Air Jordan "Retro"),
  so `retro …` searches are flooded with Jordans — the model-line cap handles
  it; "Retro"/"Classic" inside a model name are not style evidence.
- Editorial round-ups (Vogue, GQ, WSJ, NYT…) return collages and lifestyle
  shots that fail vetting; product pages pass more often.
- The browser shows Google's cached thumbnails; we download the original from
  the shop, and some shops block it (403/429). Those are skipped, not retried.
  Blocked domains (`DOMAIN_BLOCKLIST`) are skipped before downloading.

## When a path keeps failing

Look at the rejection reasons in `data/images/kansei_target_search_rejects.jsonl`
before searching again. If they are photo problems (people, lineups), add
"product photo" to the query; if they are style problems, write a query from a
different angle; if they are `same_model_line`, write a query that avoids that
kind of shoe. Extra rounds may run without asking (`cost-and-consent`), but
stop after 3 more and report.
