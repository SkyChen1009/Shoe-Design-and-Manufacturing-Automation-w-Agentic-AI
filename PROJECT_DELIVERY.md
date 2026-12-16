# Kansei Engine — Project Handover

**An agent-based pipeline that turns the words people use to describe shoes into a shoe you can print.**

NTHU PRL · rewritten 2026-10-22 · describes the tree at `D:\Sky\KE engine`

> **Who this is for.** A researcher joining or taking over the project. §1–§4
> describe what exists and why; §5 is the honest state; §6 is the plan.

---

## 1. The idea and the decisions that shaped it

The framework is for **rapid prototyping**: one pass from a feeling to a printed
shoe, not an endlessly iterated optimisation. Every simplification below follows
from that.

| Date | Decision | Consequence |
|---|---|---|
| 2026-10-22 | Keep **5 roots**: classic, fashionable, minimal, supportive (→ sporty 10-28), retro | 41 roots with opposite poles were dropped |
| 2026-10-22 | **One feature level** (L2), no antonyms | 5 × 5 = 25 paths; a path is `(root, L2)` |
| 2026-10-22 | Feature words must be **plain** for ordinary shoppers | rule R8; `rugged`, `rockered` and 6 others replaced |
| 2026-10-22 | LLM judgements on the **Claude Pro** login; images stay on OpenAI | `runtime/llm.py` calls `claude -p` |
| 2026-10-22 | **Every agent gets its own loop** (agentic orchestration) | planned, §6 step 5 |
| 2026-10-22 | The Lead agent **polls the user** with 5 contrasting images per root | planned, §6 step 4 |
| 2026-10-22 | **No feedback after printing** | the Printing agent ends at G-code |
| 2026-10-22 | Designs must not converge on one silhouette | contrast aggregation, collar caps, diversity check |
| 2026-10-27 | One vision call per candidate; first pass wins; no SD while filling | vetting ~130 → est. 15–20 judgments per image |
| 2026-10-27 | Poll images are the **same for every user**; refreshed only if a user picks none | superseded 2026-10-28 by fixed-order sets |
| 2026-10-27 | Images found through a user's reading go to the **shared** table, tagged with that reading | |
| 2026-10-27 | The user does not see how the system read their choice; no CLIP pre-filter by default | |
| 2026-10-27 | Feature words must be impressions, not measurements; retro: thin→vintage, puffy→colorful, flat→chic | R9 + overrides.json |
| 2026-10-27 | Image detail stays high; brand logos are not removed (save cost) | |
| 2026-10-28 | Rely less on the LLM's reading of style words; drop rules that do not affect parameter extraction | style passes on search-title or model evidence; background/overlay/confidence recorded only |
| 2026-10-28 | Rules renumbered R1–R10 with no gap; new **R10**: no opposite or near-synonym words in one branch | rebuild skips, swap refuses (`--force` = admin override), audit reports |
| 2026-10-28 | Words the **admin chose** are the admin's decision: rules advise, never replace them | `overrides.json → chosen` (retro: vintage, chic, colorful) |
| 2026-10-28 | Two roles: **admin** (owner) and **user** (end user). Fills, repairs, poll sets and SD spend without asking | `cost-and-consent` |
| 2026-10-28 | Several poll sets per root, **one fixed order** for every user, clearly different from each other; a user who picks none sees the next | `set<n>/`, up to 5; set 1 approved by the admin |
| 2026-10-28 | A root never fills with one shoe model (e.g. all Air Jordans); "Retro" in a model name is not style evidence | `acquire.model_line`, lesson L4 |
| 2026-10-28 | Three-quarter views first, for exemplars and extraction | `extract_2d` v6 |
| 2026-10-28 | SD scored after the search, as a reference for the Mesh agent only | `sd_rank.score_scope` |
| 2026-10-28 | Earlier designs and their diversity history cleared; the admin will set a new approach | moved to `_removed_20261022/designs_20261028/` |
| 2026-10-28 | Agents ask each other for help directly; the Lead dispatches and reviews | `agents/lead/agent.md` |
| 2026-10-28 | `supportive` replaced by **`sporty`** (its words were fit and firmness, not visible in a photo); fashionable classy+athletic, minimal sleek+streamlined, retro chunky+slim kept by the admin | `--root-candidates`; `overrides.json → forced` |
| 2026-10-28 | Admin swaps: classic everyday → preppy, sporty thick → modern; a poll set never shows two shoes of one model line (retro set 1 kept as an admin exception) | `overrides.json`; `poll.duplicate_lines` |
| 2026-10-28 | **Sneakers only**: a title naming a heel, loafer, Mary Jane, boot, sandal… is skipped before download | `acquire.not_sneaker` |

---

## 2. How a shoe gets made

```
 1  user picks a root ─► poll: picks which of 5 images match their meaning   (planned)
 2  Translator shows the root's 5 feature words; user picks some
 3  Trend searches images per path ─► Translator vets, prunes, dedupes
 4  Visual Design reads each exemplar's parameters (proportions)
 5  Mesh Generation aggregates them (pushed away from the average shoe),
    repairs impossible values, writes a brief, generates ONE design image
 6  Meshy reconstructs a mesh; it is scaled onto a last from the user's foot
 7  Printing: fit, printability check, slicing ─► G-code                       (planned)
```

Two rules hold throughout:

- **Millimetres come only from the user's foot** (`agents/mesh/resolve_size.py`), never from a photo or Meshy.
- **Every value records where it came from** — exemplar, repair or default.

---

## 3. The agents

| Agent | Folder | Owns | Talks to Claude / OpenAI |
|---|---|---|---|
| Trend & Market | `agents/trend` | search + download (`acquire.py`) | — |
| Kansei Translator | `agents/translator` | vocabulary (`ontology.py`), image judging (`image_vetting.py`), SD ranking | Claude for word rules; OpenAI for image judging |
| Visual Design | `agents/visual` | parameter extraction (`extract_2d.py`), Meshy (`meshy_client.py`) | OpenAI vision |
| 3D Mesh Generation | `agents/mesh` | aggregation, repair, design image, scaling, verification | OpenAI image generation |

Each folder has an `agent.md` (role, skills, boundaries) and its rules as
**agent skills** — `skills/<name>/SKILL.md` with a `name` and a `description`
of when to use it, in Anthropic's Agent Skills format. An agent keeps only the
catalogue in view and loads a skill's instructions when it does that job
(`runtime/skills.py`); `selftest.py` checks every skill is well-formed, that
every file it cites exists, and that the numbers it states match the code.

| agent | skills |
|---|---|
| Lead | `kansei-poll`, `work-review`, `cost-and-consent` (+ `lessons.md`) |
| Translator | `vocabulary-curation`, `image-vetting` |
| Trend | `image-search` |
| Visual | `parameter-extraction` |
| Mesh | `design-generation` |

### The vocabulary rules

| rule | check |
|---|---|
| R1 | a root is never a feature word |
| R2 | no repeats within a branch |
| R3 | depictable (WordNet + lists) |
| R4 | does not contradict its root (Claude) |
| R5 | names a design dimension, not sentiment (lists + Claude) |
| R6 | no word under two roots |
| R7 | is a facet of its root (Claude) |
| R8 | an ordinary shopper understands it, ≥ 4 on a 1–5 scale (Claude) |
| R9 | *advisory*: an impression, not a bare measurement, ≥ 4 on a 1–5 scale (Claude); flags only |
| R10 | no two words of one branch are opposite or the same design change (Claude per pair; fail-closed) |

Words the admin chose (`overrides.json → chosen`) are never flagged for
replacement: the rules advise, the admin decides.

**The admin can swap any feature word of any branch at any time.**
`ontology.py --candidates <root>` lists options (corpus words, plus Claude
suggestions checked by the same rules, each with its corpus evidence);
`--swap <root> old=new` applies the choice. Swaps are recorded in
`data/ontology/overrides.json`: the old word is banned for that root, and every
branch is pinned so a swap never changes a neighbouring branch. Rebuilds keep
both. The Lead agent must read this file and never re-propose a banned word.

Ranked by PMI(root, word) × log2(frequency) over the cached corpus. All Claude
judgements are cached in `data/cache/rules/`, so a rebuild repeats no calls.

### The 25 paths

| root | feature words |
|---|---|
| classic | clean, elegant, preppy, versatile, basic |
| fashionable | futuristic, classy, cool, athletic, narrow |
| minimal | flexible, smooth, sleek, streamlined, light |
| sporty | breathable, modern, bold, grippy, springy |
| retro | chunky, vintage, chic, slim, colorful |

---

## 4. Running it

See the [README](README.md) for setup and keys. In short:

```bash
cd KanseiAgents
python ui/build_ui.py && python ui/server.py      # the interface
python agents/translator/selftest.py               # offline regression test
python agents/translator/ontology.py               # rebuild the vocabulary
```

All locations are defined in `runtime/paths.py`; nothing else hard-codes a path.

---

## 5. Where it stands

### Working

| | |
|---|---|
| Vocabulary | 5 roots, 25 paths, all rules enforced, reproducible from the cache |
| Corpus | 1,081 cached review pages, ~70,500 usable sentences |
| Interface | builds and serves the 25-path tree |
| Design route | one image per design; repairs and diversity reported |
| Claude bridge | `runtime/llm.py`, verified on the Pro login |

### Gaps

| Gap | What it means |
|---|---|
| **No images on the new paths yet** | the image table was reset; the simplified vetting is ready but has not been run against the live APIs |
| **`fashionable` has thin evidence** | 24 corpus mentions; its feature words lean on the R7 judge more than on co-occurrence |
| **Flow is still rule-based** | `orchestrator/graph.py` routes by thresholds; the agent loops replace it (§6 step 5) |
| **Extracted heights read high** | three-quarter views vs. a side-view extractor; collar caps limit the damage |
| **Docker has no Claude login** | Claude-backed steps must run on a logged-in host |
| **Printing does not exist yet** | §6 step 6 |

---

## 6. The plan

| Step | Work | State |
|---|---|---|
| 1 | Stop designs converging on one silhouette | done |
| 2 | 5 roots × 5 plain feature words; Claude for word rules | done |
| — | Restructure into `agents/`, `data/`, `runtime/` | done |
| 3 | Simplify image vetting: one vision call per candidate; SD ranking only for the poll and the final pick | done |
| 4 | Lead agent poll (below) | next |
| 5 | Every agent runs its own loop (observe → decide → act → check), coordinated by the Lead; then remove `graph.py` | |
| 6 | Printing agent (below) | |

### Step 4 — the poll and few-shot search

1. **Poll sets, per root, in one order for every user.** A broad search for
   the root, vetted as usual; each image gets a one-line style description; 5
   images from 5 different style groups form a set. Every user starts at set
   1 (approved by the admin); a user who picks **none** is shown set 2, and so
   on, up to 5 sets — each built automatically, in the background, to look
   clearly different from the sets before it. After the last set the features
   show general images.
2. **Reading.** The picked images are positives, the rest negatives. Claude
   turns the difference into a short internal profile (what this user means by
   the root, and what they do not). It is not shown to the user.
3. **Search.** Trend writes each path's query from that profile instead of the
   fixed template (`acquire.search_round` gains a query override).
4. **Judging.** The single vetting call also receives the positives and
   negatives as thumbnails and rates how close the candidate is to the
   positives; a pass needs the existing checks plus a high closeness score.
5. **Storage.** Accepted images go to the shared image table with a tag naming
   the reading they were found under.

### Step 6 — from a mesh to a printed shoe

A straight line, run once per design. Problems found **before** slicing are fixed
inside the Printing agent; nothing is sent back after printing.

1. **Check the model is sealed** after every geometry operation — a model that is
   not watertight cannot be sliced. (`trimesh` + `manifold3d`.)
2. **Fit all three dimensions with Free-Form Deformation.** Today the mesh is
   scaled by one number, so only length is right. Put a 5 × 3 × 3 control grid at
   the anatomical stations in `last_grading.csv` (heel, heel-to-ball, ball ≈ 68 %,
   toe) and correct it until length, ball width and collar height are within
   2 mm. Classic FFD is ~40 lines of `numpy`; `PyGeM` is the library option.
3. **Cut the cavity by subtracting the last**, extended up through the collar.
   The interior is then foot-shaped by construction. If the subtraction breaks
   through the wall, the shoe is genuinely too small for that foot — report it.
4. **Make a left and a right**: keep the photographed half, reflect it across the
   centre plane, then mirror (and reverse triangle order, or the slicer sees it
   inside-out).
5. **Check printability**: wall ≥ 2 × line width, fits the bed, overhangs.
   Choose an orientation by scoring a few candidates on support volume and time.
   Decide the support strategy early — the cavity is one large internal overhang
   (dissolvable support, sole-down printing, or a two-part split).
6. **Slice with CuraEngine** from the command line; the agent writes the
   settings, not a slicer. TPU needs its own profile (direct drive, slow, careful
   retraction). Save the settings file and tool version with the G-code.

**Done when** a design slices without errors, gives sensible time and material
estimates, and a deliberately faulty model (too thin a wall) is caught before
slicing with a specific message.
