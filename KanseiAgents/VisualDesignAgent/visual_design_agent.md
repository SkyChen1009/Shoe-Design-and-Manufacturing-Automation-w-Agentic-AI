# Visual Design Agent

## Mission description

Turn a picture into geometry. This agent takes one vetted, pruned image asset —
a single shoe, clean background, already judged to belong to its ontology path —
and produces a 3D mesh plus a numeric description of the design: the six shoe
components located on the form, and the design parameters expressed as
**proportions** rather than millimetres.

It is the bridge between words and manufacturable geometry. Everything upstream
of here produces *words with pictures*; the project's actual goal needs
*numbers*, and this is the only step that crosses that gap.

**Created 2026-08-18.** The skill in this folder previously declared
`**Agent:** Kansei Translator` while performing none of that agent's work — no
lookup, no placement, no ontology adjudication. The Executive Plan 0717 lists
"3D reconstruction & generative model meshing" as its own agent; this folder and
[3D Mesh Generation](../3DMeshGenerationAgent/mesh_generation_agent.md) are that
role, split by what they consume.

## What is in this folder

```
VisualDesignAgent/
├── visual_design_agent.md              this file
└── skills/
    └── mesh-parameter-extraction/
        ├── SKILL.md
        ├── scripts/extract_2d.py       2D anchoring of the six components
        ├── scripts/meshy_client.py     Meshy image-to-3D API client
        ├── feature_schema.csv          the parameter schema, machine-readable
        ├── cache_2d/                   per-asset extraction results
        ├── overlays/                   rendered anchor overlays for inspection
        └── meshes/                     generated meshes + task ledger
```

## Input contract

```
{
  asset:  KanseiTranslatorAgent/skills/kansei-image-vetting/assets/<sha1>.png,
  path:   {l1, l2, l3},        // which ontology node the asset illustrates
  sd:     {score, confidence}  // the Translator's axis rating for the asset
}
```

The asset has already passed rules 1–6 on the Translator side: real product
photo, no human, no overlay, clean background, structure clear, unique by
perceptual hash, and on the right pole of its axis. This agent does not re-judge
any of that.

## Output contract

One row per (image, node) in `kansei_mesh_features.tsv`, plus the mesh itself
and the expert-annotation package for the 50-model deliverable. Parameters are
proportions of the shoe's own bounding form, so they survive rescaling onto any
last.

## Boundaries

| | This agent | Neighbours |
|---|---|---|
| owns | mesh generation, component segmentation, parameter extraction | — |
| does NOT | decide whether an image is usable — [Kansei Translator](../KanseiTranslatorAgent/kansei_translator_agent.md) | |
| does NOT | scale anything to a real foot — [3D Mesh Generation](../3DMeshGenerationAgent/mesh_generation_agent.md) | |
| network | `meshy_client.py` calls `api.meshy.ai` directly. **This is allowed here and banned in the Translator** — the no-networking invariant in `selftest.py` covers `KanseiTranslatorAgent/` only, which is precisely why this client lives on this side of the line. |
| keys | `MESHY_API_KEY`, read from the shared `.env` at the data root via `acquire.load_key()` |

`extract_2d.py` imports `prune._subject_mask` from the Translator's vetting
skill (shape analysis, no fetching) and `acquire.load_key` from the Trend agent
(file reading, no fetching). Both are read-only borrowings across a boundary,
not shared ownership.

## Known open issue

`malleable`'s extracted values run systematically ~2.2× inflated against the
reference anchoring. Two candidate causes are on the table: perspective
foreshortening in the source photographs, and a view mismatch — `VIEW_RANK` in
the vetting gate prefers three-quarter views and ranks pure lateral last, while
`COMPONENT_BOX_PROMPT` here explicitly anchors "a shoe photographed from the
side" and partitions the u-axis heel→toe, geometry that only holds for a lateral
view. Deferred by the user; recorded here so it is not rediscovered from
scratch.
