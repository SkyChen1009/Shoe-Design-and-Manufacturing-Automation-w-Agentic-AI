# Kansei Engine

**Turning the words people use to describe shoes into a shoe you can print.**

An agent-based pipeline for footwear design and manufacturing automation.
Research project · Precision Robotics Lab, National Tsing Hua University.

---

## What it does

People do not describe shoes in millimetres. They say a shoe looks *chunky*,
feels *soft*, seems *cheap*. **Kansei Engineering** is the discipline that
connects those impressions to numbers a factory can build from.

This project automates that translation end to end:

```
   "I want a chunky, cushioned shoe"
              │
              ▼
   ①  a vocabulary of shoe words, mined from real reviews
              │           41 branches · 1,011 paths · 315 words
              ▼
   ②  one vetted photograph attached to each word combination
              │           every candidate checked, most rejected
              ▼
   ③  those photos ranked against each other on their scale
              │
              ▼
   ④  measurements extracted as proportions, never millimetres
              │
              ▼
   ⑤  a design scaled onto a last built from YOUR foot
              │
              ▼
   ⑥  a printable model                          ← next stage, see Roadmap
```

Two problems make this hard, and the architecture exists to solve them:

- **Which words are allowed?** "Amazing" tells you nothing you could build;
  "cushioned" tells you a lot. An explicit rule set decides what enters the
  vocabulary.
- **Which pictures are allowed?** A search for "soft sneaker" returns diagrams,
  adverts, shoes on feet, and the same photo copied across ten shops. Every
  candidate goes through five checks and most are thrown away.

---

## How it is built

Four independent agents, each owning one job and forbidden from doing the
others. The central rule:

> **One agent goes and gets things from the internet.
> A different agent decides whether they are any good.**

| Agent | Job | Never does |
|---|---|---|
| **Trend & Market Intelligence** | searches the web, downloads pages and images | judge anything, write data files |
| **Kansei Translator** | owns the word tree; judges every word and image | open a network connection |
| **Visual Design** | photograph → 3D shape → 33 measurements | decide if an image is usable |
| **3D Mesh Generation** | chosen words + your foot → a design spec | extract measurements from images |

An **orchestrator** (LangGraph) runs all four unattended, saves progress after
every step, and resumes after a crash. No language model decides the flow —
every routing decision is a plain numeric comparison. The model calls happen
*inside* the steps, where images are being judged.

The separation is enforced by an automated test, not by convention: it scans
every file in the judging agent and fails if any of them can open a socket.

---

## Quick start

**Requirements:** Python 3.13+ and the API keys below.

```bash
git clone https://github.com/<your-username>/kansei-engine.git
cd kansei-engine/KanseiAgents

pip install -r requirements.txt

cp ../.env.example ../.env     # then paste your keys into ../.env

# start the interface
cd ui && python server.py      # → http://127.0.0.1:5000
```

Or with Docker, which pins the whole environment:

```bash
cd KanseiAgents
docker compose up ui           # → http://127.0.0.1:5000
```

### Keys

| Key | Used for | Where to get one |
|---|---|---|
| `OPENAI_API_KEY` | every vision and language call | [platform.openai.com](https://platform.openai.com) |
| `SERPER_API_KEY` | web and image search | [serper.dev](https://serper.dev) |
| `MESHY_API_KEY` | image-to-3D reconstruction | [meshy.ai](https://meshy.ai) |

Browsing the interface costs nothing. Only searching, judging and
reconstructing spend money, and the reconstruction steps need an explicit
click — an unattended run can never spend 3D credits by itself.

### Common commands

```bash
cd KanseiAgents

# rebuild the interface page after the data changes
python ui/build_ui.py

# free, offline test — run this after any change
python KanseiTranslatorAgent/skills/kansei-image-vetting/scripts/selftest.py

# which node runs which agent's which skill, and what a sweep never reaches
python orchestrator/skill_map.py             # the wiring, as a table
python orchestrator/skill_map.py --verify    # check it against the tree

# fill the word tree with images automatically (this spends money)
python orchestrator/graph.py --all --dry-run         # show the plan, cost nothing
python orchestrator/graph.py --branches soft --limit 5
python orchestrator/graph.py --resume --thread <id>  # continue after a stop
```

---

## What is in this repository

✅ **Committed** — all agent code, the orchestrator, the interface, every
specification document, and the project's actual output data: the word tree
(`kansei_final_ontology.csv`), the vetted image table
(`kansei_target_images.tsv`), and the vocabulary tables.

🚫 **Not committed** — about 1.9 GB of machine-local data, excluded by
`.gitignore`:

| Not included | Size | How to get it |
|---|---|---|
| Crawled web corpus (1,081 pages) | 916 MB | re-crawl, or copy from the lab machine |
| Processed image assets (1,595 PNGs) | 755 MB | re-download from the URLs in the image table |
| Generated meshes and design images | 190 MB | regenerated on demand |
| API response caches | ~30 MB | rebuilt as you go (a cache miss just costs a call) |
| `model-viewer.js` (3D preview widget) | 1.7 MB | `curl -o KanseiAgents/ui/vendor/model-viewer.js https://unpkg.com/@google/model-viewer/dist/model-viewer.min.js` |
| Reference papers and slide decks | 60 MB | third-party copyright; not redistributed |

**So a fresh clone will not reproduce the full pipeline immediately.** It *will*
run the interface, rebuild the page (image data is re-fetched from the URLs
recorded in the table), and run the offline tests. Filling new branches needs
keys; reading the existing corpus needs the page cache.

---

## Current status

| | |
|---|---|
| Word tree | **41** branches · **1,011** paths · **315** words |
| Text corpus | **1,081** pages · ~**71,000** usable sentences |
| Vetted photographs | **177**, covering **8** of 41 branches |
| Automation | full unattended runs, resumable, with reports |
| Interface | working; never invents an answer when the engine is unreachable |
| 3D reconstruction | implemented, **untested end to end** (needs a Meshy key) |

The main gap is coverage: 8 of 41 branches have images. Closing it is budget and
waiting time, not engineering — the automation for it works.

---

## Roadmap — from a mesh to a printable shoe

Today the geometry stage produces a shape that is **the right length and nothing
else**: sizing multiplies every coordinate by one number, so width and collar
height are measured but never made correct. Three pieces are needed next, and
each is planned in detail in [`PROJECT_DELIVERY.md` §7](PROJECT_DELIVERY.md).

**1 · Make it fit the person**
Use Free-Form Deformation to hit all three target dimensions instead of just
length — locally, so the forefoot widens without dragging the heel with it.
Then cut a real cavity by **subtracting the last** (the foot-shaped form the
system already computes) rather than by offsetting the surface inward, so the
inside of the shoe is foot-shaped by construction. Then mirror it into a
matching left and right.

**2 · Check it does not hurt**
Align the customer's own foot scan inside the shoe. Start with a clearance map
— pure geometry, no solver, seconds to run, and it catches most fit problems.
Then add contact stress analysis (FEBio or CalculiX, both scriptable) with a
feedback loop: when peak stress is too high, change a *parameter* and rebuild,
never patch the mesh.

**3 · Print it**
Do not write a slicer. Hand the model to **CuraEngine** through its command-line
API and let it do the path planning and slicing. The agent's real job is
everything before that: check the model is sealed, check walls are thicker than
the nozzle can print, and search a few orientations — scoring them partly on the
high-stress regions found in step 2, which is where the two stages connect.

Two agents from the original six-agent plan (Design Evaluation, Additive
Manufacturing) are exactly steps 2 and 3, and are not started.

---

## Documentation

| Document | What is in it |
|---|---|
| **[`PROJECT_DELIVERY.md`](PROJECT_DELIVERY.md)** | **Start here.** Full handover: how everything works, current state, and the detailed plan for the next stage |
| [`Executive Plan 0717.md`](Executive%20Plan%200717.md) | the original six-agent research plan |
| `KanseiAgents/reference/OPERATIONS.md` | how to run it, every error and what it means |
| `KanseiAgents/reference/ontology_rules.md` | the rules deciding which words are allowed |
| `KanseiAgents/reference/runtime_api.md` | server endpoints |
| **`KanseiAgents/orchestrator/WORKFLOW.md`** | **the graph in one place** — every node, its agent, its skill, and the routing rules. Generated from `skill_map.py`, which is verified against the tree |
| `KanseiAgents/orchestrator/README.md` | how the agents are sequenced |
| `KanseiAgents/README.md` | running it in Docker |
| `<Agent>/<agent_name>.md` | one charter per agent (4 files) |
| `<Agent>/skills/<name>/SKILL.md` | one per capability (14 files) |

---

## Repository layout

```
KanseiAgents/
├── TrendMarketIntelligenceAgent/   fetches from the web
├── KanseiTranslatorAgent/          the word tree + image judging
├── VisualDesignAgent/              photo → 3D shape → measurements
├── 3DMeshGenerationAgent/          words + foot → design spec
├── orchestrator/                   runs the four agents unattended
├── ui/                             the web interface and its engine
├── reference/                      shared background documents
└── kansei_*.csv / *.tsv            the output data tables
```

---

## Acknowledgements

Builds on ideas from *AutoSpark* (Kansei Engineering with generative AI) and
*BikeBench* (generative design with objectives and constraints). Tactile
feedback work is planned in collaboration with XJTLU.

## Contact

Precision Robotics Lab, National Tsing Hua University — `prl@gapp.nthu.edu.tw`
