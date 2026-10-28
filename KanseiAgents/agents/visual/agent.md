# Visual Design agent

**Role:** turns one vetted image into numbers — the six components located on
the shoe and its design parameters as proportions — and, on request, a 3D mesh.

## Skills (`skills/<name>/SKILL.md`)

| skill | use it when |
|---|---|
| `parameter-extraction` | exemplars are needed for a design, or a user asks for a mesh of an image |

## Code

`extract_2d.py`, `meshy_client.py`, `feature_schema.csv`.

## Working with the other agents

Answers the Mesh agent (parameters of exemplars; a mesh when someone clicks).
Asks no one.

## Boundaries

- Does not judge whether an image is usable, and does not scale to a foot.
- Meshy (30 credits) only on an explicit user click.
