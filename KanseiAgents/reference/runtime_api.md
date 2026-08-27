# Runtime API — `ui/server.py`

The execution backend for the Kansei Studio interface. A static page can *show* the agent
pipeline but cannot *run* it: Tier A rescans 1,081 cached pages, the market-intelligence
tiers make live HTTP calls, and R8/R9 need model calls. This server does all of it,
importing the real rule modules rather than reimplementing them — so a word placed here
obeys exactly the same gates as one placed by `rebuild_final.py`.

```bash
cd KanseiAgents/ui
python server.py        #  http://127.0.0.1:5000
```

First start builds a corpus index (~2 min) and caches it to `ui/corpus_index.pkl`.
Delete that file to force a rebuild after the corpus changes.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | serves `kansei_studio.html` |
| GET | `/api/health` | `{ready, sentences, tokens, branches}` |
| POST | `/api/place` | `{word}` → runs the full placement pipeline |
| POST | `/api/images` | `{paths:[[l1,l2,l3],…]}` → vetted per-path images |
| POST | `/api/commit` | writes to the ontology CSVs — **the only mutating endpoint** |

### `/api/place` result shapes

| Shape | Meaning |
|---|---|
| `{ok:true, resolved:true, existing_paths, repaired_to}` | word (or its interpreted form) already in the tree |
| `{ok:true, level:"L2"\|"L3", l1, parent_l2, children, path}` | placed under an existing root |
| `{ok:true, new_root:true, word, groups, nodes, llm_l2, llm_l3, antonym}` | developed as a new root |
| `{ok:false, reason}` | `not_a_descriptor` \| `no_antonym` \| `error` |

Every shape carries `trace[]` — an ordered list of `{skill, phase, status, detail}` plus
optional `ranked[]`, `sources[]`, `rejected[]`. The interface deliberately does not render
it (see `kansei-studio-ui`); it exists for debugging and for any future console.

## The corpus index

Inverted index `token → {sentence ids}` over every token, but a sentence is **counted
only if it contains at least one vocabulary word** — precisely the gate
`rebuild_final.scan()` uses.

**This is not a detail.** Indexing every sentence gives 117,720; the vocab gate gives
**71,017**, matching the build exactly. PMI divides by `n_sents`, so an index built the
other way makes every live score incomparable to the stored 5th-place cutoffs it gets
tested against — a word would place differently here than it did in the ontology.

## Two correctness properties that were bugs first

**Harvested sentences are rolled back per request.** Market-intelligence results are
folded into the live index so the word can be scored, then removed in a `finally` block.
Left in, they inflate `n_sents` for every subsequent request — the same word placed
differently depending on what had been searched before it (`sculptural` became a root in
one run and an L2 under `easy` in the next). Verified: the index returns to 71,017 after
every call.

**`threaded=False`.** The index is shared mutable state and a request temporarily adds to
it. Concurrent requests would compute PMI against each other's temporary evidence.

## Market-intelligence Tier 0

Queries six whitelisted sources; non-200 and timeouts are skipped, never retried.

Harvested sentences require a **whole-word** match and are filtered against search-page
boilerplate (`no results`, `search results for`, `did you mean`, …). Without this, a
site's own search chrome echoes the query back and gets counted as evidence — the
nonsense string `zzzq` came back with 7 "sentences". After the filter it scores zero
against all 40 roots and the pipeline correctly refuses to place it.

## `/api/commit`

Handles `level` of `L1`, `L2`, or `L3`.

1. timestamped backup of `kansei_final_ontology.csv` (and `kansei_L1_final.csv` for `L1`)
2. append rows — L1: 25, L2: 5 (one per child), L3: 1
3. `L1` also appends the axis row to `kansei_L1_final.csv`
4. **re-run R4–R9 across the whole file**, not just the insert
5. any violation → restore the backup, return `{ok:false, rolled_back:true, violations}`
6. reload the in-memory ontology

Required fields are `word`, `level`, `l1`. A new-root result carries **none of
`level`/`l1`** — the caller must supply `level:"L1"` and `l1:word` explicitly. Omitting
them returns `missing_fields`.

## Known limitations

- **Committed rows do not survive a rebuild.** `rebuild_final.py` regenerates the ontology
  from the corpus alone, erasing anything added through this API. Persisting them needs a
  manual-additions file the rebuild merges — not yet built.
- **Auto-commit is a pollution vector.** The UI commits every novel word silently, so ten
  exploratory searches are ~250 permanent rows, some model-inferred. Backup + revalidation
  + rollback limit the damage but do not prevent accumulation. A corpus-evidence threshold
  or a review queue would.
- **Single-pole roots break R5 by design** — see `kansei-build-new-root`.
- **Frequencies recorded for a new root are the post-rollback values**, so a word with no
  cached-corpus presence commits as `Freq_Positive = 0`. Honest, but it means the L1 row's
  frequency columns are not comparable to the originally-derived 20 pairs.
