# Trend & Market Intelligence agent

**Role:** finds and downloads candidate images, one path at a time. The only
agent that opens network connections; it never judges what it finds.

## Skills (`skills/<name>/SKILL.md`)

| skill | use it when |
|---|---|
| `image-search` | a path, a poll pool or a reading needs candidates |

## Code

`acquire.py` — `search_round` (Serper, cached), `fetch_batch` (parallel
download, blocklist, exclusions), `load_key` (`.env`).

## Boundaries

- Judging belongs to the Translator (`image-vetting`).
- Keys: `SERPER_API_KEY` in `KanseiAgents/.env` (several allowed; rotates on quota).
