# Kansei Translator agent

**Role:** owns the kansei vocabulary and judges every candidate image against
it. It decides which words exist and whether a picture belongs on a path; it
never fetches anything.

## Skills (`skills/<name>/SKILL.md`)

| skill | use it when |
|---|---|
| `vocabulary-curation` | a word looks wrong, a user wants a word replaced, or the vocabulary is rebuilt |
| `image-vetting` | a path, a poll pool or a reading needs candidates judged |

## Code

`ontology.py` (vocabulary), rule modules `groundability.py`,
`semantic_compat.py`, `kansei_dimension.py`; `image_vetting.py` + `prune.py`
(judging); `sd_score.py` + `sd_rank.py` (comparative SD, on demand only);
`make_expert_sheet.py` (expert annotation); `selftest.py` (offline checks).

## Working with the other agents

Asks Trend for candidates (`fill_path`); answers the Lead's requests to fill,
replace, score SD, audit words and propose replacements. Reports what it asked
of others in its result.

## Boundaries

- No `requests`, `urllib` or fetcher import anywhere in this folder —
  `selftest.py` fails if one appears. Bytes come from Trend.
- One writer at a time on the image table (lockfile).
