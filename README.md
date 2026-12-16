# Kansei Engine

**Turning the words people use to describe shoes into a shoe you can print.**

An agent-based pipeline for rapid footwear prototyping: Kansei Engineering for
design, then mesh → CAD → 3D printing. Research project · Precision Robotics Lab,
National Tsing Hua University.

---

## What it does

People describe shoes as *retro*, *minimal*, *supportive* — not in millimetres.
This pipeline connects those words to geometry:

```
  user picks a root word          classic · fashionable · minimal · supportive · retro
        │
        ▼
  poll: 5 contrasting images  →  the user shows what the word means to THEM   (planned)
        │
        ▼
  5 feature words per root    →  e.g. retro → chunky, vintage, chic, slim, colorful
        │
        ▼
  vetted reference images     →  one per path, judged and background-removed
        │
        ▼
  design parameters           →  measured as proportions, never millimetres
        │
        ▼
  a new design image + mesh   →  scaled onto a last built from the user's foot
        │
        ▼
  printable model + G-code    →  printed once; no post-print feedback loop    (planned)
```

The vocabulary is **5 roots × 5 feature words = 25 paths**, mined from 1,081
cached review pages and filtered so every word is a real, adjustable design
quality that an ordinary shopper understands.

---

## How it is built

Each agent owns one job. One agent fetches from the internet; a different one
judges what was fetched — a test fails the build if the judging agent can open a
network connection.

| Agent | Job | Never does |
|---|---|---|
| **Trend & Market** (`agents/trend`) | searches and downloads images for one path | judge anything |
| **Kansei Translator** (`agents/translator`) | owns the vocabulary; judges every word and image | open a network connection |
| **Visual Design** (`agents/visual`) | image → design parameters (and optionally a Meshy mesh) | decide if an image is usable |
| **3D Mesh Generation** (`agents/mesh`) | chosen words + foot size → design image → scaled mesh | extract parameters from photos |
| **Lead** *(planned)* | polls the user, dispatches the agents, decides the next step | — |
| **Printing** *(planned)* | fit, printability check, slicing to G-code | send feedback after printing |

Language-model judgements (word rules, planning) run on **Claude** through the
Claude Code CLI; image generation and image judging run on **OpenAI**.

### Repository layout

```
KanseiAgents/
├── agents/         one folder per agent: code, agent.md (role), skills/<name>/SKILL.md (rules)
├── runtime/        llm.py (Claude bridge) · paths.py (every location) · skills.py (skill loader)
├── data/           ontology/ · images/ · corpus/ · cache/ · generated/
├── ui/             server.py · build_ui.py · template.html
├── orchestrator/   graph.py — the rule-based runner, replaced by the Lead agent in step 5
└── Dockerfile · docker-compose.yml · requirements.txt
```

`data/corpus`, `data/images/assets`, `data/generated` and the API caches are
large and machine-local, so they are not in git.

---

## Quick start

**Requirements:** Python 3.12 or 3.13, the keys below, Claude Code logged in with
the project's Claude account (`claude` on PATH), Git LFS (for
`shoe-last-template.obj`) and Blender (for the cavity cut, renders and tread).

```bash
cd KanseiAgents
pip install -r requirements.txt
python -m nltk.downloader wordnet omw-1.4
cp ../.env.example .env          # then paste your keys

# 3D viewer used by the UI (git-ignored third-party bundle)
mkdir -p ui/vendor
curl -L -o ui/vendor/model-viewer.js https://unpkg.com/@google/model-viewer@4/dist/model-viewer.min.js

python ui/build_ui.py            # build the page from data/
python ui/server.py              # → http://127.0.0.1:5000
```

Every location is in `runtime/paths.py`. Blender is found through `BLENDER_EXE`
(environment or `.env`), then `PATH`, then `C:\Program Files\Blender Foundation\*`
and `D:\Blender`.

### Keys

| Key / login | Used for |
|---|---|
| `claude` CLI login | word rules R4/R5/R7–R10, poll readings and agent planning |
| `OPENAI_API_KEY` | image judging and design-image generation |
| `SERPER_API_KEY` | image search |
| `MESHY_API_KEY` | image-to-3D reconstruction (30 credits each, click-only) |

Browsing costs nothing. Searching, judging and generating spend money, and
3D reconstruction only ever runs on an explicit click.

### Common commands

```bash
cd KanseiAgents
python agents/translator/selftest.py          # free, offline — run after any change
python agents/translator/ontology.py          # rebuild the 25-path vocabulary
python orchestrator/graph.py --all --dry-run  # show the image-filling plan, spend nothing
```

### Docker

Kept for deploying on another machine. The image holds the code; `data/` and
`.env` are bind-mounted from the host.

```bash
cd KanseiAgents
docker compose build
docker compose up ui             # → http://127.0.0.1:5000 (host loopback only)
```

The container has no Claude login, so steps that call Claude (rebuilding the
vocabulary, and the planned agent loops) must run on a host that has one.

---

## Status and roadmap

See [`PROJECT_DELIVERY.md`](PROJECT_DELIVERY.md) for the full handover: the
decisions behind this layout, what works, the known gaps, and the plan for the
Lead agent, the agent loops and the Printing agent.

## Acknowledgements

Builds on ideas from *AutoSpark* (Kansei Engineering with generative AI) and
*BikeBench* (generative design with objectives and constraints).

## Contact

Precision Robotics Lab, National Tsing Hua University — `prl@gapp.nthu.edu.tw`
