# Visual Design agent

**Job:** turn one vetted image into numbers — the six shoe components located on
the form and the design parameters as **proportions** of the shoe, so they
survive rescaling onto any foot. Optionally reconstruct a 3D mesh with Meshy.

## Tools (code in this folder)

| file | what it does |
|---|---|
| `extract_2d.py` | `extract(asset)` → landmarks, component boxes and the parameter set, three vision readings per landmark with a median; cached in `data/cache/extract_2d/` keyed by asset + `EXTRACT_VERSION` |
| `meshy_client.py` | image → 3D mesh via Meshy (30 credits each); task ids are recorded before waiting so a crash never pays twice |
| `feature_schema.csv` | the 61 parameters, their kind (ratio, angle, count, enum, descriptor) and consumer |

## Inputs → outputs

- **in:** a pruned asset from `data/images/assets/`
- **out:** a parameter dict; meshes in `data/generated/meshes/`, overlays in `data/generated/overlays/`

## Boundaries

- Does not judge whether an image is usable (Translator) or scale anything to a real foot (Mesh).
- Meshy spends credits, so it only runs on an explicit request.

## Known issue

Heights read high on three-quarter views (the extractor assumes a side view);
`agents/mesh/repair_params.py` caps what is impossible for the chosen collar.
