# 3D Mesh Generation agent

**Job:** synthesis — the user's chosen kansei words plus their foot size become a
new design image, then a mesh scaled to that foot. Everything upstream goes
image → parameters; this agent goes words → parameters → shoe.

## Tools (code in this folder)

| file | what it does |
|---|---|
| `aggregate.py` | combines the exemplars' parameters per kind (weighted mean, mode, collected), pushed **away from the corpus average** so designs for different words do not converge |
| `repair_params.py` | fixes only physically impossible values (negative drop, heights above the collar), and logs every change |
| `synthesize_image.py` | writes the design brief from the parameters and generates one image (OpenAI image model), then vets and prunes it like any photo |
| `diversity.py` | distance from designs already made for other words; flags near-duplicates |
| `resolve_size.py` + `last_grading.csv` | the user's foot → last dimensions; the **only** source of real-world scale |
| `scale_mesh.py`, `segment_mesh.py`, `verify_mesh.py` | scale a mesh to the last, split it into components, check it against the spec |

## Inputs → outputs

- **in:** chosen paths `{L1, L2}`, foot length / width / collar, exemplar images on those paths
- **out:** design image + brief in `data/generated/designs/`, a scaled mesh, a verification report

## Boundaries

- Millimetres come from the user's foot, never from a photo or from Meshy.
- Every value records where it came from (exemplar, repair, default).
