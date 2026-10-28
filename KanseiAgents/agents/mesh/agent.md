# 3D Mesh Generation agent

**Role:** synthesis — the user's chosen paths and foot size become a new design
image and a mesh scaled to that foot.

## Skills (`skills/<name>/SKILL.md`)

| skill | use it when |
|---|---|
| `design-generation` | the user asks for a design at the Spec step |

## Code

`aggregate.py`, `repair_params.py`, `synthesize_image.py`, `diversity.py`,
`resolve_size.py` + `last_grading.csv`, `scale_mesh.py`, `segment_mesh.py`,
`verify_mesh.py`.

## Working with the other agents

Asks Visual for exemplar parameters; reads the Translator's SD scores beside
each exemplar as a reference; answers the Lead's design requests.

## Boundaries

- Millimetres come only from the user's foot (`resolve_size.py`).
- Does not extract parameters from photos (Visual) or judge images (Translator).
