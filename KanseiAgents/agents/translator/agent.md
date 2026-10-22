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

Ranking is PMI(root, word) × log2(freq). A contested word goes to the root it
scores highest under.

## Tools (code in this folder)

| file | what it does |
|---|---|
| `ontology.py` | rebuilds `data/ontology/*.csv` from `data/corpus/` |
| `image_vetting.py` | per path: asks Trend for candidates, judges each (one vision call), dedupes by perceptual hash, commits to `data/images/kansei_target_images.tsv` |
| `prune.py` | cuts one clean shoe out of a photo (background, framing) |
| `sd_score.py`, `sd_rank.py`, `sd_evaluate.py` | semantic-differential scoring and within-branch ranking |
| `make_expert_sheet.py` | the expert-annotation sheet for the delivered images |
| `selftest.py` | offline checks, including "no network imports in this folder" |

## Inputs → outputs

- **in:** candidate images from Trend; the corpus for rebuilds
- **out:** the ontology CSVs; committed images in `data/images/`

## Boundaries

- No `requests`, `urllib` or fetcher import anywhere in this folder — `selftest.py` fails if one appears.
- One writer at a time on the image table (PID lockfile).
