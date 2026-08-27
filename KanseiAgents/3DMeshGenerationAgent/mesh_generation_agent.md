# 3D Mesh Generation Agent

## Mission description

Synthesis, not analysis. Everything upstream runs image → parameters; this agent
runs **kansei words → parameters → a printable model**. It takes the words the
user chose, the SD-scored exemplar images attached to those ontology nodes, and
the user's three foot measurements, and produces a concrete design spec scaled
onto a last that fits that specific foot.

The inversion is the whole of Kansei Engineering, and it is the last design step
before manufacturing.

**Created 2026-08-18.** Its skill previously declared `**Agent:** Kansei
Translator — the last step`, which described its position in the pipeline rather
than its owner. It performs no lookup, no placement and no adjudication; it is
its own agent, as Executive Plan 0717 has it.

## What is in this folder

```
3DMeshGenerationAgent/
├── mesh_generation_agent.md            this file
└── skills/
    └── mesh-design-spec/
        ├── SKILL.md
        ├── scripts/aggregate.py        exemplar aggregation (method A)
        ├── scripts/compose_design.py   the composer — words to a spec
        ├── scripts/repair_params.py    constraint repair on the raw aggregate
        ├── scripts/resolve_size.py     THE ONLY source of real-world scale
        ├── scripts/parametric_shoe.py  parametric solid construction
        ├── scripts/segment_mesh.py     6-component segmentation of a mesh
        ├── scripts/scale_mesh.py       scale onto the user's last
        ├── scripts/synthesize_image.py visual preview of a composed spec
        ├── scripts/verify_mesh.py      geometric verification of the result
        └── generated/                  composed specs, studies, previews
```

## Input contract

```
{
  paths:  [{l1, l2, l3}, ...],   // what the user confirmed in the interface
  bioparameters: {foot_length, foot_width, foot_height},
  exemplars: rows from kansei_target_images.tsv with SD scores and parameters
}
```

## Output contract

`kansei_design_spec.json` — a typed parameter document with a **provenance
record for every value**: which exemplar images produced it, by which method,
and whether `repair()` altered it.

## Two rules this agent is built around

1. **Scale comes from `resolve_size.py`, nowhere else.** Meshy returns a mesh in
   arbitrary units and will happily infer a size from the picture; that estimate
   must never override the foot the user measured.

2. **The 61 parameters are four different KINDS, and averaging across kinds is
   the failure mode the schema exists to prevent.** Aggregation is per kind,
   never one blanket mean.

Method A (exemplar aggregation) is what runs today. Method B (fit
parameters→SD across the corpus, then solve for the target) needs many images
per node and PPI-calibrated scores; with `TARGET_PER_PATH = 1`, a user picking
1 L1 + 2 L2 + 3 L3 has a sample of at most 6 images, which is far too few to fit
anything. B will replace A's averaging step without changing the interface.

## Boundaries

| | This agent | Neighbours |
|---|---|---|
| owns | inversion, aggregation, constraint repair, sizing, scaling, verification | — |
| consumes | parameters + schema from [Visual Design](../VisualDesignAgent/visual_design_agent.md); SD scores and paths from [Kansei Translator](../KanseiTranslatorAgent/kansei_translator_agent.md) | |
| does NOT | extract parameters from images, or generate the source mesh — Visual Design | |
| does NOT | judge whether an exemplar image belongs to a path — Kansei Translator | |
| downstream | the Additive Manufacturing agent in Executive Plan 0717 (constraint solver → CuraEngine → G-code) has no folder here yet | |

`compose_design.py` and `synthesize_image.py` add three sibling agents' script
directories to `sys.path` at import time — the vetting skill, the acquisition
skill, and mesh-parameter-extraction. Each borrowing is read-only; none of them
gives this agent ownership of the other side's data.
