# Kansei Translator agent

**Job:** own the kansei ontology and judge images against it. It decides which
words exist and whether a picture belongs on a path; it never fetches anything.

## The ontology

5 roots, 5 L2 words each, no antonyms, no L3 (decided 2026-10-22). A path is
`(root, L2)`. Built from the cached review corpus by `ontology.py`:

| rule | check | how |
|---|---|---|
| R4 | a root is never an L2 word | set check |
| R6 / R10 | no word twice in a branch, or across roots | set check |
| R7 | the word is depictable | `groundability.py` (WordNet + lists) |
| R8 | the word does not contradict its root | `semantic_compat.py` (Claude, cached) |
| R9 | the word names a design dimension, not sentiment | `kansei_dimension.py` (Claude, cached) |
| R11 | the word is a facet of its root | `ontology.py` (Claude, cached) |
| R12 | an ordinary shopper understands it (≥ 4 on a 1–5 scale) | `ontology.py` (Claude, cached) |
| R13 | *advisory*: an impression, not a bare measurement (≥ 4 on 1–5) | `ontology.py` (Claude, cached); flags only |

**User swaps.** The user may replace any feature word at any time:
`ontology.py --audit` (R13 flags), `--candidates <root>` (options with
evidence), `--swap <root> old=new`. Decisions live in
`data/ontology/overrides.json` — banned words per root, and pinned branches
that rebuilds keep. Never re-propose a banned word; a swap never changes
another branch.

Ranking is PMI(root, word) × log2(freq). A contested word goes to the root it
scores highest under.

## Tools (code in this folder)

| file | what it does |
|---|---|
| `ontology.py` | rebuilds `data/ontology/*.csv` from `data/corpus/` |
| `image_vetting.py` | per path (up to 3 search rounds): **one vision call per candidate** answers the photo checks and the word checks together; the first candidate that passes is attached, after a perceptual-hash duplicate check. `fill_path()` serves both the batch run and the UI's replace button |
| `prune.py` | cuts one clean shoe out of a photo (background, framing) |
| `sd_score.py`, `sd_rank.py` | comparative SD ranking within a branch — run **on demand** only (poll, final pick), never while filling |
| `make_expert_sheet.py` | the expert-annotation sheet for the delivered images |
| `selftest.py` | offline checks, including "no network imports in this folder" |

## Inputs → outputs

- **in:** candidate images from Trend; the corpus for rebuilds
- **out:** the ontology CSVs; committed images in `data/images/`

## The image rule

Only what breaks parameter extraction rejects (relaxed 2026-10-28): a candidate
passes when it is a real product photo, with no person, the whole shoe legible,
a side profile, not a lineup, the shoe the main subject, **and** it can be
pruned to one clean shoe. Background, overlays and model confidence are
recorded only.

Style (`word_gate()`): the search asked for these exact words, so the search is
the main evidence and the vision model a sanity check — pass when the model
confirms at least one of root / L2 **or** the result title contains one; reject
only when the model denies both, or there is no evidence at all.

The cache keeps the model's raw answer and re-applies the current rules on
every read, so changing a rule never pays for the same judgement twice.

## Boundaries

- No `requests`, `urllib` or fetcher import anywhere in this folder — `selftest.py` fails if one appears.
- One writer at a time on the image table (PID lockfile).
