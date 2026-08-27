# Trend & Market Intelligence Agent — Visual Summary

*One word at a time. It fetches; it never judges.*

---

## 1. What this agent is

```mermaid
flowchart LR
    subgraph K["KANSEI TRANSLATOR"]
        T1[cached corpus<br/>1,081 pages]
        T2{enough<br/>evidence?}
    end
    subgraph M["TREND & MARKET INTELLIGENCE — the only module that fetches"]
        direction TB
        A[Tier 0<br/>native search]
        B[Tier 1<br/>sitemap]
        C[Tier 2<br/>scoped search API]
        A -->|"< 5"| B -->|"< 5"| C
    end
    T1 --> T2
    T2 -->|"yes"| DONE([never invoked])
    T2 -->|"no"| M
    M -->|"sentences + image BYTES"| K
```

**One sentence:** it turns a single word into pages and pictures, and has no
opinion about whether they are any good.

| Owns | Does not own |
|---|---|
| every HTTP call in the system | any placement or vetting decision |
| query ladder, domain blocklist, Serper | the ontology, the TSV, any CSV |
| `SERPER_API_KEY`, `.env at the data root` | `OPENAI_API_KEY` |
| `cache_serper` | `cache_vlm`, `cache_sd`, `assets/` |

> **It is never launched speculatively.** Only three triggers exist, and each
> means the Translator has already failed to answer from cache.

---

## 2. When it fires

| Trigger | Scope | Returns |
|---|---|---|
| Tier A cached rescan yields **<20 sentences** | `cold_start` | corpus + images + `base_freq` + co-occurrence |
| Path has no image, or a round came back empty | `images_only` | candidates **with bytes** |

```
IN   { target_word, antonym|null, scope, reason }
OUT  { target_word, text_corpus[], candidate_images[], base_freq, co_occurrence{} }
```

---

## 3. The tier ladder

```mermaid
flowchart TB
    S([target word]) --> T0[Tier 0 — native search<br/>10 endpoints / 9 domains]
    T0 --> Q0{≥ 5 candidates?}
    Q0 -->|yes| FX[[Step 2:<br/>fetch · split · verify · extract]]
    Q0 -->|no| T1[Tier 1 — sitemap.xml<br/>cached, keyword match on slug]
    T1 --> Q1{≥ 5 total?}
    Q1 -->|yes| FX
    Q1 -->|no| T2[Tier 2 — scoped search API<br/>site:domain.com word]
    T2 --> FX
    FX --> R([return to Translator])
```

> **No source is ever retried after a failure within the same request.**
> The agent moves forward through tiers, never backward.
> 403/503/timeout → skip, next source. Known blocked: **FootLocker,
> SneakerNews, Amazon**.

### Tier 0 sources — 10 endpoints across 9 domains

*RunRepeat appears twice (main + `/guides`), which is why "9 sources" and
"10 sources" were both circulating.*

| # | Source | # | Source |
|---|---|---|---|
| 1 | RunRepeat | 6 | Solereview |
| 2 | RunRepeat /guides | 7 | DoctorsOfRunning |
| 3 | Zappos | 8 | BelieveInTheRun |
| 4 | GearJunkie | 9 | Esquire |
| 5 | WearTesters | 10 | NiceKicks |

1.5 s polite delay · result links via each source's `link_pat` regex.

### Step 2 — runs on every candidate URL from any tier

1. Fetch + parse (requests + BeautifulSoup)
2. Sentence-tokenize (spaCy); keep only sentences containing the word or its lemma
3. Count co-occurrence — **extends** the matrix, new row/column, not a rebuild
4. Walk the DOM for images in the same block (alt / figcaption / proximity)

> **The search engine never decides relevance.** Tier 2 only *proposes* pages;
> every one still passes Step 2.

**Search-page chrome is filtered out.** A site echoes your query back — "no
results for X", "search results for X" — and harvesting that counts the site's
own furniture as evidence the word is used about shoes. That is how a nonsense
string comes back with a handful of "sentences".

---

## 4. The image contract

```mermaid
sequenceDiagram
    participant T as Kansei Translator
    participant A as acquire.py
    T->>A: search_round(path, round n)
    A-->>T: (query, [meta])  — search only, NO download
    loop while path unfilled
        T->>A: fetch_batch(metas[i:i+8], exclude=used_images)
        A-->>T: candidates WITH bytes
        Note over T: vet · prune · score · attach
    end
    Note over T: path filled? → stop. else → round n+1
```

| Call | Returns |
|---|---|
| `search_round(row, n, ring=)` | `(query, [meta])` for **round n only** |
| `fetch_batch(metas, limit=, exclude=, on_skip=)` | candidates **with `bytes`** |
| `fetch(url)` | `(bytes, mime)`, raises on transport failure |
| `tier0_sentences(word, budget=)` | `(sentences, trace)` |
| `build_queries(row)` / `is_blocked(url)` | ladder / blocklist |
| `keyring()` / `load_key(name)` | Serper rotation / `.env` |
| `cache_axis_index()` | cached-page index (reads cache, never fetches) |

### Two load-bearing design rules

**1. It returns bytes, not URLs.** Returning URLs would force the Translator to
download in order to vet — putting fetching straight back on the judging side.
This one choice is what makes the split real rather than nominal.

**2. Search and fetch are separate, and both are lazy.** A measured trace filled
3 of 5 paths on round 1. An eager "run all 5 rounds, download everything"
service would multiply search spend ~5× for no gain. **This agent serves the
round it is asked for and never decides how many rounds are worth it.**

### The query ladder it serves

| round | query | gives up |
|---|---|---|
| 1 | `{L3} {L2} {L1} sneaker` | — |
| 2 | `{L3} {L2} {L1} shoe` | — |
| 3 | `{L3} {L1} sneaker` | the middle term |
| 4 | `{L2} {L1} sneaker product photo` | the leaf |
| 5 | `{L1} sneaker three quarter view` | all but the root |

`FETCH_N = 20` — Serper bills **per query, not per result**, so a wide pool
costs nothing at the search API.

---

## 5. Blocklist — measured, not assumed

```
tiktok.com   instagram.com   lookaside.instagram.com
cdn.trendhunterstatic.com    pinimg.com    reddit.com / redd.it
```

**35 of ~200 rejections** in a 5-path trace — requests that were previously
spent to learn nothing.

> **This is not a quality judgement.** A TikTok URL is skipped because it
> returns 403, not because the picture would be bad. Quality is the Translator's
> call, always.

**Reddit** blocks pages at Tier 0, but its *images* reached the pipeline through
scoped search and one became a committed asset — an `r/productphotography`
lighting-tutorial shot staging two shoes at odd angles, which then matted badly.
Photos posted to discuss *photography technique* are not product imagery, and
no text-side rule can tell the difference. Now blocked on both paths.

**Pinterest / ScrapeCreators is withdrawn, not pending.** The tier-2 skill
describes it but gates it behind credentials that have never existed, so it has
never run — and `pinimg.com` is hotlink-protected, hence its place above.

---

## 6. What this agent does NOT do

| | |
|---|---|
| ❌ score or place words | that is `kansei-score-placement` |
| ❌ broad crawls | every search is scoped to one word |
| ❌ fabricate data | empty corpus in, empty corpus out |
| ❌ build or modify CSVs | it returns data; the Translator commits |
| ❌ vet images for design suitability | bytes only; the vision gate decides |
| ❌ decide how many rounds to run | only the Translator knows if the path filled |

---

## 7. Enforcement

`KanseiTranslatorAgent/skills/kansei-image-vetting/scripts/selftest.py` fails if **any** module
under `skills/kansei-*` directly imports a networking library or
`crawler/fetcher`. `acquire` is the one sanctioned door.

Free and deterministic, so the boundary cannot rot silently. When first run it
caught three real violations — a lingering `crawler/fetcher` import, a stale
cache path, and a doc comment whose line wrapped onto `import requests`.
