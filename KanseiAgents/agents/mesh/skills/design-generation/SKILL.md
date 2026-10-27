---
name: design-generation
description: Turn the user's chosen kansei paths and foot size into a new design image and a mesh scaled to that foot, keeping designs for different words visibly different. Use when the user asks for a design at the Spec step.
---

# Design generation

**Agent:** 3D Mesh Generation · **Code:** `agents/mesh/aggregate.py`,
`repair_params.py`, `synthesize_image.py`, `diversity.py`, `resolve_size.py`,
`scale_mesh.py`, `verify_mesh.py` · **Data:** `data/generated/designs/`

## Steps

1. **Exemplars** — the images on the chosen paths; images found under the
   user's poll reading come first (`/api/design` sends `reading`).
2. **Aggregate** (`aggregate.py`) per parameter kind, pushed **away from the
   corpus average** (`CONTRAST = 0.6`, kept inside the corpus range) — a plain
   mean converges every design on the average shoe.
3. **Repair** (`repair_params.py`) only what is physically impossible (negative
   drop, heights above the collar). Never clamp merely unusual values: that
   deletes the differences between designs. Every change is logged.
4. **Design image** (`synthesize_image.py`): ONE generated image per design
   (the seven-image component route was dropped to save cost). The brief leads
   with the design intent; the only fixed framing is what reconstruction needs
   — one shoe, side profile, plain background, no text or logos.
5. **Diversity** (`diversity.py`): distance from designs made for **other**
   words; below `MIN_DISTANCE` (0.08) the design is a near-duplicate. Today it
   is reported in the `/api/design` response (`diversity.too_similar`); the
   Mesh agent's loop (step 5) is to act on it — regenerate with stronger
   differentiation instead of accepting the near-duplicate.
6. **Mesh and size**: Meshy (click-only, `parameter-extraction`), then
   `scale_mesh` onto the last from `resolve_size`, then `verify_mesh`.

## Rules

- Millimetres come **only** from the user's foot (`resolve_size.py`) — never
  from a photo, Meshy or a default.
- Every value records where it came from: exemplar, repair or default.
