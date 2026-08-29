# Kansei Engine — Project Handover

**An agent-based pipeline that turns the words people use to describe shoes into a shoe you can print.**

NTHU PRL · written 2026-08-27 · describes the tree at `D:\KE engine`

> **Who this is for.** A researcher joining or taking over the project. Part One
> explains what has been built and why. **Part Two (§7) is the work plan for the
> next stage** — getting from a rough 3D mesh to a model that can actually be
> printed and worn. If you are here to continue the geometry work, read §6 for
> the current state and then go straight to §7.

---

## Table of contents

**Part One — what exists**
1. [The idea in one page](#1-the-idea-in-one-page)
2. [How a shoe gets made, start to finish](#2-how-a-shoe-gets-made-start-to-finish)
3. [The four agents](#3-the-four-agents)
4. [The orchestrator — running it without a human](#4-the-orchestrator--running-it-without-a-human)
5. [The interface, and how to run everything](#5-the-interface-and-how-to-run-everything)
6. [Where the project stands today](#6-where-the-project-stands-today)

**Part Two — what happens next**

7. [**From a mesh to a printable shoe — the work plan**](#7-from-a-mesh-to-a-printable-shoe--the-work-plan)
   - [7.1 Fit the shoe to the person (FFD, cavity, left/right pair)](#71-step-one--fit-the-shoe-to-the-person)
   - [7.2 Check it does not hurt (foot alignment and stress feedback)](#72-step-two--check-it-does-not-hurt)
   - [7.3 Print it (slicer API, not our own slicer)](#73-step-three--print-it)
   - [7.4 How the three fit together](#74-how-the-three-fit-together)
8. [Other open issues](#8-other-open-issues)
9. [Where to look for what · glossary](#9-where-to-look-for-what)

---

# Part One — what exists

## 1. The idea in one page

Ordinary people do not describe shoes in engineering terms. They say a shoe
looks *chunky*, feels *soft*, seems *cheap*. Designers work in millimetres.
**Kansei Engineering** is the discipline that connects the two: it takes the
words customers actually use and turns them into numbers a factory can build.

This project automates that translation for footwear, end to end, and adds the
manufacturing half:

```
what someone says            ──►  "I want a chunky, cushioned shoe"
    a vocabulary of shoe words ──►  organised into a structured tree
    real photographs           ──►  one vetted example picture per word
    measurements               ──►  proportions read off those pictures
    the customer's own foot     ──►  a design scaled to fit them
    a printer                  ──►  (next stage) an actual printed shoe
```

Two things make this hard, and they are what the architecture is built around.

**First: which words are allowed.** Not every adjective is a design direction.
"Amazing" tells you nothing you could build; "cushioned" tells you a great deal.
The system has an explicit set of rules deciding what may enter the vocabulary,
and they were tightened repeatedly as bad words got through.

**Second: which pictures are allowed.** A word is useless without an example.
But an image search for "soft sneaker" returns diagrams, adverts, shoes on
people's feet, and the same photo copied across ten shopping sites. The system
puts every candidate image through a series of checks and throws most of them
away.

Everything else follows from doing those two jobs carefully.

### Why it is built as separate "agents"

The work is split into four independent components, each with a job it owns and
a list of things it is not allowed to do. The most important rule is:

> **One component goes and gets things from the internet. A different one
> decides whether they are any good.**

These two used to be tangled together, and the result was that neither could be
tested or run on its own. They are now separated, and a small automated test
checks the separation has not quietly broken — it scans every file in the
"judging" component and fails if any of them contains code that could open a
network connection.

### The six-agent plan, and what is actually built

The project plan (`Executive Plan 0717.md`) describes six agents. **Four are
built and running. Two are not started** — and the second of those is where §7
picks up.

| # | Agent | What it is for | Status |
|---|---|---|---|
| 1 | Trend & Market Intelligence | finds pages and pictures on the web | **built** |
| 2 | Kansei Translator | owns the word tree; judges every image | **built** |
| 3 | Visual Design | picture → 3D shape + measurements | **built** |
| 4 | 3D Mesh Generation | chosen words + your foot → a design | **built** |
| 5 | Design Evaluation | does it fit? does it hurt? | **not started → §7.2** |
| 6 | Additive Manufacturing | slicing and printing | **not started → §7.3** |

Diagrams of all six are in `Six-Agent Figures/`.

---

## 2. How a shoe gets made, start to finish

```
   ┌─ 1. VOCABULARY ────────────────────────────────────────────────┐
   │  Crawl sneaker reviews and forums. Pull out the adjectives     │
   │  ordinary buyers use. Organise them into a three-level tree:   │
   │                                                                 │
   │      heavy  (a broad quality, paired with its opposite: light)  │
   │        └─ bulky  (a way of being heavy)                         │
   │             └─ stacked  (a specific version of bulky)           │
   │                                                                 │
   │  41 top-level branches · 1,011 complete paths · 315 words       │
   └─────────────────────────────────────────────────────────────────┘
                                  ▼
   ┌─ 2. PICTURES ───────────────────────────────────────────────────┐
   │  For each path, search for a photo, then judge it: is it a real │
   │  shoe? clean background? right camera angle? not a duplicate?   │
   │  does it actually look heavy AND bulky AND stacked?             │
   │  Most candidates fail. The survivors get attached to that path. │
   └─────────────────────────────────────────────────────────────────┘
                                  ▼
   ┌─ 3. RANKING ────────────────────────────────────────────────────┐
   │  Show the model all the pictures on one branch side by side and │
   │  ask it to put them in order, lightest to heaviest. This gives  │
   │  each picture a position on that branch's scale.                │
   └─────────────────────────────────────────────────────────────────┘
                                  ▼
   ┌─ 4. THE CUSTOMER ───────────────────────────────────────────────┐
   │  In the web interface: type a word, browse the tree, pick the   │
   │  qualities you want, enter your foot length, width, and whether │
   │  you want a low, mid or high top.                               │
   └─────────────────────────────────────────────────────────────────┘
                                  ▼
   ┌─ 5. MEASUREMENTS ───────────────────────────────────────────────┐
   │  Turn the chosen pictures into a 3D shape, split it into six    │
   │  parts (sole, toe box, eyelets, heel counter, upper, vamp), and │
   │  measure it. All measurements are stored as PROPORTIONS, never  │
   │  millimetres — a photo has no size information in it.           │
   └─────────────────────────────────────────────────────────────────┘
                                  ▼
   ┌─ 6. THE DESIGN ─────────────────────────────────────────────────┐
   │  Combine the measurements from every picture the customer's     │
   │  words point to, resolve contradictions, and scale the result   │
   │  onto a "last" — the foot-shaped form a shoe is built around —  │
   │  computed from their actual foot.                               │
   └─────────────────────────────────────────────────────────────────┘
                                  ▼
   ╔═ 7. PRINTABLE ══════════════════════════════════════════════════╗
   ║  NOT BUILT YET. Make the shape fit properly, hollow it out so a ║
   ║  foot goes in, make a left and a right, check it does not hurt, ║
   ║  and hand it to a slicer.                            ► §7       ║
   ╚═════════════════════════════════════════════════════════════════╝
```

**One rule runs through the whole chain:** a photograph has no size in it. Every
proportion comes from pictures; every millimetre comes from the customer's foot.
Those two sources are never mixed up, and the code enforces it — the 3D
reconstruction service will happily guess a real-world size from a photo, and
that guess is deliberately thrown away.

---

## 3. The four agents

Each agent is a folder with a short charter document, a set of *skills* (one
folder each, describing one capability), and the code that implements them.
There are 14 skills in total.

---

### 3.1 Trend & Market Intelligence — the one that goes online

**Folder:** `KanseiAgents/TrendMarketIntelligenceAgent/`

Its job is to fetch things: web pages about a particular word, and candidate
photographs. **It is the only part of the whole system allowed to make a network
connection.**

It searches for **one word at a time**, never broadly. It tries the shoe-review
sites' own search first, because those results are the most relevant, and only
falls back to a general search API when that comes up short. If a site refuses
the request, it moves on to the next one and never comes back to retry.

It has already collected the corpus everything else reads: **1,081 web pages,
916 MB**, which yield about **71,000 usable sentences**.

**What it deliberately does not do:** decide whether a word is any good, decide
whether a picture is usable, write to any of the project's data files, or do
broad untargeted crawls.

One design detail worth knowing, because it prevents a whole class of bug: it
returns **the actual image data**, not a link to it. A link that works for the
downloader and fails for the checker five minutes later is a problem nobody can
debug. Handing over the bytes removes the possibility.

---

### 3.2 Kansei Translator — the one that judges

**Folder:** `KanseiAgents/KanseiTranslatorAgent/`
This is the biggest and most developed part of the system.

It owns the **word tree** and every decision about it. When someone types a word:

- if the word is already in the tree, open it;
- if not, score it against the existing branches using the collected text, and
  put it where the evidence says it belongs;
- if it fits nowhere, build it a whole new branch of its own.

It also owns the **image judging**. Every candidate picture goes through five
checks, arranged cheapest-first so expensive checks run on fewer images:

1. **Has this exact picture already been used elsewhere?** Checked before
   downloading anything.
2. **Does it actually download?** Broken links are dropped, never recorded.
3. **Is it a real photo of a shoe, from a usable angle?** One vision-model call
   answers both. This is the strictest filter by far.
4. **Is it a copy of a picture we already have?** A "perceptual fingerprint"
   catches the same photo re-hosted on a different site at a different size.
5. **Does it actually show the words?** The model is asked, for each word on the
   path, whether the picture shows it.

Three lessons are baked into check 5, each learned by watching it fail:

- **Requiring all three words to be confirmed rejected everything.** A trial run
  attached zero pictures out of five, each rejected on a single word. It now
  needs **two of three** — three independent judgements about one photograph all
  agreeing is close to impossible.
- **But the top-level word may never be *denied*.** A picture that shows
  "abundant" and "plush" while clearly *not* being "light" is a good photo of
  the *wrong branch*. That check is what stops it being accepted.
- **Some words cannot be settled by a photograph at all** — "breathable",
  "durable", "slip-resistant". The model is allowed to answer "can't tell", and
  those answers are excluded from the requirement. Without this the system would
  search forever for a picture that proves something a picture cannot prove.

**Ranking, not rating.** Asking the model to score one picture alone from −3 to
+3 was tried and it collapsed: 27 pictures in a row all scored exactly 2. A
measurement that is always the same number is useless. Asking it to *order*
several pictures from the same branch works, because comparing is something the
model can genuinely do. So the scores are positions within a branch — this shoe
reads heavier than that one — and are not comparable between branches.

**The 20% expert annotation.** The model scores every picture; human experts
score a fifth of them, on a form with **exactly the same fields and the same
scale**. That is not a formality — you can only calibrate two instruments
against each other if they measure the same thing the same way. Some pictures
are scored by two experts, which is the only way to know whether human raters
even agree with each other. Without that, "the model agrees with the human 70%
of the time" is a number with no meaning attached.

**Never show an empty box.** If a specific combination has no picture, the
interface borrows one from higher up the same branch and **labels it as
borrowed**. It never borrows sideways from a different branch, it never writes
the borrowed picture into the data, and the project's "how much is covered"
statistics ignore borrowed images completely.

---

### 3.3 Visual Design — picture to shape

**Folder:** `KanseiAgents/VisualDesignAgent/`

Takes one approved photograph and produces a 3D shape plus numbers. It sends the
picture to **Meshy**, a commercial image-to-3D service, then splits the result
into the six shoe components and measures 33 parameters.

**Every measurement is a proportion**, e.g. "the heel stack is 11.8% of the shoe
length", never "the heel stack is 31 mm". This is the only thing that lets one
photograph's design be re-used at any size.

*Known problem:* on one branch (`malleable`) the extracted numbers come out
about 2.2× too large. The likely cause is a mismatch of viewpoint — the image
checker prefers three-quarter-angle photos, while the measuring code assumes a
straight-from-the-side photo. Recorded so the next person does not rediscover it
from scratch.

---

### 3.4 3D Mesh Generation — words to a design

**Folder:** `KanseiAgents/3DMeshGenerationAgent/`

Everything before this point runs *picture → numbers*. This agent runs the other
way: *chosen words → numbers → a shape*. That reversal is the actual point of
Kansei Engineering, and it is the last design step before manufacturing.

It takes the words the customer chose, gathers the measurements from all the
pictures attached to those words, combines them, resolves contradictions between
words that disagree, and scales the result onto a **last** built from the
customer's foot.

Two rules it is built around:

1. **Real-world size comes from one place only** — the module that turns the
   customer's foot measurements into last dimensions. Nothing else is allowed to
   introduce a millimetre.
2. **The parameters are four different kinds of thing and must not be averaged
   together.** Ratios and angles can be blended between examples. Counts and
   categories (how many eyelets, which lacing pattern) must be *chosen*, never
   averaged — 5.4 eyelets is not a design. Surface descriptors like colour and
   texture are not geometry at all. And a couple of the "parameters" are printer
   limits that no customer word is allowed to change.

**A foot is not a shoe is not a last.** Two facts here are the ones most often
got wrong, and both are already handled: the extra length in front of the toes
is *functional* (the foot lengthens and the toes spread when you walk, so a shoe
cut to bare foot length fits standing still and hurts walking), and the distance
from heel to the ball of the foot does **not** grow at the same rate as total
length. Scale a small shoe up uniformly and it creases in the wrong place.

Every value in the output records **where it came from** — which photographs
produced it, by which method, and whether it was later adjusted to satisfy a
constraint.

---

## 4. The orchestrator — running it without a human

**Folder:** `KanseiAgents/orchestrator/`

> **Which node runs which agent's which skill is declared in one place —
> `orchestrator/skill_map.py` — and checked against the tree.**
> `orchestrator/WORKFLOW.md` is generated from it and is the single description
> of the graph. Run `python orchestrator/skill_map.py` for the table, or
> `--verify` to prove it still matches the code (free, offline, and part of
> `selftest.py`).

Filling the whole tree with pictures means tens of hours of work: search, judge,
rank, rebuild the page, move to the next branch, repeat. That used to be a
person running commands and deciding what to do next. The orchestrator is those
decisions, written down and executed.

```
   plan  ──►  get and judge pictures  ──►  rank them  ──►  rebuild the page  ──┐
     ▲                                                                          │
     └──────────────────  next branch, if any  ◄────────────────────────────────┘
                                    │ none left
                                    ▼
                            write a run report
```

Four things about it are worth understanding:

**No AI decides the flow.** Every branching decision is a plain numeric
comparison — how many pictures came back, did the commit succeed, is the queue
empty. Asking a language model "should I rank now?" would add cost and a new way
to fail, in exchange for nothing, because the rule is already known. The AI
calls all happen *inside* the steps, where pictures are being judged. The
orchestrator only decides the order.

**It can be stopped and resumed.** Progress is saved after every single step. A
30-hour run that dies at hour 12 — crash, reboot, closed laptop — restarts from
where it stopped and does not pay again for finished work.

**One bad branch does not kill the run.** This was written down as true before it
actually was, and the gap cost a real run: a failure inside the ranking step
escaped the error handling and killed a 41-branch job at branch 8, which then
sat silent for nine hours. It is now genuinely caught, and the failure is
recorded in the run report instead of vanishing.

**The steps that spend money on a person's behalf are deliberately excluded.**
3D reconstruction costs credits per shoe, and someone has to decide which shoe
is worth reconstructing and whose foot it is for. Those stay behind a button in
the interface. An unattended overnight job must not be able to spend credits by
itself — which is also why the Docker setup keeps the automated sweep behind an
explicit command instead of starting it along with everything else.

---

## 5. The interface, and how to run everything

**Folder:** `KanseiAgents/ui/` — this is *not* a fifth agent; it is the program
that wires the four agents together and puts a web page in front of them.

The customer-facing page lets you type a word, browse the tree with a photo
under every option, multi-select the qualities you want, and enter your foot
length, foot width and collar height. The page is a **single self-contained HTML
file** with every image embedded in it, so it opens with no installation and no
internet. It is **generated** from a template plus the live data — edit the
template, never the generated file.

Behind it is a small server that does the real work: placing new words, fetching
and judging pictures on demand, and the two 3D buttons.

```powershell
# start it  (about 4 seconds)
cd "D:\KE engine\KanseiAgents\ui"; python server.py
#  then open http://127.0.0.1:5000

# regenerate the page after the data changes
python build_ui.py

# a free, offline test that catches broken logic — run after any change
python ..\KanseiTranslatorAgent\skills\kansei-image-vetting\scripts\selftest.py

# fill the tree automatically (this one spends money)
cd "D:\KE engine\KanseiAgents"
python orchestrator\graph.py --all --dry-run          # shows the plan, costs nothing
python orchestrator\graph.py --branches soft --limit 5
python orchestrator\graph.py --resume --thread <id>   # continue after a stop
```

There is also a Docker setup, so the whole environment can be reproduced on
another machine with nothing installed but Docker. It has been checked for
correctness but **never actually built** — the Docker service was not running on
the development machine. Expect one or two small problems on the first build.

Full operating instructions, including every error message and what it means:
`KanseiAgents/reference/OPERATIONS.md`.

### What the two 3D buttons do

| | **Reconstruct** | **Design** |
|---|---|---|
| the question | what does *this photo* look like in 3D, at my size? | what would a shoe that embodies *these words* look like? |
| input | one approved photograph | the combined measurements from everything you selected |
| cost | 30 reconstruction credits (cached, so the same photo is free after the first time) | one image generation **plus** 30 credits, every time |
| time | 1–2 minutes | 2–4 minutes |

The "Design" route generates a brand-new image and then reconstructs *that*.
Importantly, the generated image goes through **the same image checks as a
photograph found on the web** — a synthetic image is cheap to produce and easy
to trust too much, so it gets no free pass.

---

## 6. Where the project stands today

### Built and working

| | |
|---|---|
| Word tree | **41** branches · **1,011** complete paths · **315** distinct words |
| Text corpus | **1,081** pages · **916 MB** · ~**71,000** usable sentences |
| Approved photographs | **177**, across **8** of the 41 branches · **1,595** processed image files (755 MB) |
| Ranked pictures | **90** carry a within-branch position |
| Automation | full unattended runs, resumable, with reports |
| Interface | works standalone; never invents an answer when the server is unreachable |

### The honest gaps

| Gap | What it means in practice |
|---|---|
| **Only 8 of 41 branches have pictures** | most of the vocabulary has no examples yet, so most of it cannot feed the geometry stage. This is money and waiting time, not engineering — the automation to fix it exists and works |
| **Reconstruction is untested end to end** | blocked on a Meshy API key. The measurement schema is written and usable |
| **Words added through the interface are lost on a full rebuild** | the rebuild regenerates from the text corpus alone. Needs a "manual additions" file that the rebuild merges back in |
| **Every new word is saved permanently and automatically** | ten exploratory searches leave roughly 250 permanent rows behind, some of them AI-proposed rather than observed. Needs a review step before saving |
| **Two branches are thin** (`wobbly`, `specialized`) | not enough source material about those words. Needs a targeted crawl for those two specifically |
| **Agents 5 and 6 do not exist** | **this is what §7 is about** |

---

# Part Two — what happens next

## 7. From a mesh to a printable shoe — the work plan

### What we have, and what is missing

Today the geometry stage ends with a 3D shape that is **the right length and
nothing else**. Specifically, the current sizing code takes the shape's longest
dimension, works out what number would make it equal the customer's last length,
and multiplies *every* coordinate by that one number.

That single fact has three consequences, and they are exactly the three things
that need building:

| What is wrong now | What is needed |
|---|---|
| Width and collar height are *measured and reported*, but never *made correct*. A wide-footed customer only gets a wide shoe if the original photo happened to show one. | **§7.1** — deform the shape properly so all three dimensions hit their targets |
| The shape is a **surface with nothing inside it**. Printed as-is you would get a solid shoe-shaped brick. There is no space for a foot. | **§7.1** — cut a foot-shaped cavity |
| There is one shoe, not a pair. | **§7.1** — mirror it into a matching left and right |
| Nothing checks whether the shoe presses painfully on the foot. | **§7.2** — align the customer's foot model and check the pressure |
| Nothing turns the shape into printer instructions. | **§7.3** — hand it to a slicer through its API |

One clarification, because it matters for planning: there are **two routes** to a
3D shape in the system, and they are in different states.

- The **reconstruction route** (photo → Meshy → shape) produces a surface only,
  with no interior. This is the route that needs all of §7.1.
- The **parametric route** (measurements → shape, built directly from numbers)
  already produces a hollow shell with a wall of a specified thickness. But its
  interior is simply the outer surface pushed inward by a fixed amount — it is
  shoe-shaped, not foot-shaped.

**Both routes should end up sharing the same cavity method** (§7.1b) rather than
having two different ideas about what the inside of a shoe is.

---

### 7.1 Step one — fit the shoe to the person

Three deliverables: correct dimensions, a real cavity, and a left/right pair.

---

#### 7.1a — Fit all three dimensions with Free-Form Deformation

**The problem.** Scaling everything by one number is the only tool available
today. If the customer's foot is wide, we cannot make the shoe wider without
also making it longer and taller by the same ratio, which then breaks the length
we already got right.

Simply stretching along each axis separately (length ×1.0, width ×1.15, height
×0.95) is the obvious next idea and it is not good enough either. It stretches
*everything* — round eyelets become ovals, the curve of the toe flattens, and
the heel gets as wide as the forefoot even though it is the forefoot that needed
the room.

**The approach: Free-Form Deformation (FFD).** Put the shoe inside an imaginary
box divided by a grid of control points. Move the control points; every point on
the shoe follows smoothly, in proportion to how close it is to each one. It is
the standard technique for reshaping a model without wrecking its details
(Sederberg & Parry, 1986), and it has three properties that matter here:

- **It is local.** Move only the control points near the ball of the foot and the
  forefoot widens while the heel stays put — which is precisely the fitting
  requirement, since it is the ball girth that determines whether a shoe fits.
- **It is smooth.** No seams, no creases, no sudden steps in the surface.
- **It does not change the model's structure.** Nothing is cut or joined, so a
  shape that was sealed stays sealed. That matters a lot for §7.3.

**How to build it:**

1. **Build the control grid around the last, not around the bounding box.**
   Place the divisions at the anatomically meaningful positions along the shoe:
   the back of the heel, the heel-to-ball point, the ball of the foot (about 68%
   of the length from the heel), and the toe. Those positions are already
   tabulated per shoe size in `last_grading.csv`. Aligning the grid to them means
   the control points you move are the ones that correspond to the measurements
   you are trying to hit. A 5 × 3 × 3 grid is a sensible starting point.
2. **Take the targets from the existing sizing module.** It already converts the
   customer's foot into last length, ball girth and collar height. Do not compute
   sizes anywhere else.
3. **Solve for the control point positions.** Deform, measure, correct, repeat.
   There are only about three numbers to hit, so a few iterations of a simple
   correction loop is enough — no optimiser needed. The measuring code already
   exists and already reports width at the ball position specifically, rather
   than a meaningless bounding-box maximum.
4. **Hold the printer constraints fixed.** Minimum wall thickness and sole
   thickness are printer limits, not design choices. Either lock the control
   points nearest the ground, or re-check thickness afterwards and repair.

**Tools:** plain `numpy` is genuinely sufficient — classic FFD is about forty
lines of maths. If you would rather use a library, `PyGeM` implements FFD
directly. `trimesh` is worth adding regardless for the checking and repair work
in the next two sections.

**Done when:** measured length, ball width and collar height are all within
**2 mm** of target; the surface has no self-intersections; and a before/after
picture shows the toe curve and eyelet shapes visually intact.

---

#### 7.1b — Cut the cavity so a foot fits

**The problem.** The reconstruction is a *surface*. It looks like a shoe from
outside and is completely undefined inside. Send it to a printer and it prints
solid.

**Two ways to hollow it, and a clear recommendation.**

*Option A — offset the surface inwards.* The generic approach: build a second
surface a few millimetres inside the first and join them at the collar. It is
easy to describe and there are libraries for it. But the cavity you get is
**shoe-shaped**, not foot-shaped, and it fails wherever the shoe is thinner than
twice the wall thickness — typically at the thin edges of the sole, where the
inner and outer surfaces cross over each other and produce a broken model.

*Option B — subtract the last. **This is the recommended approach.*** The last is
the foot-shaped form that shoes are built around, and **the system already
computes one** from the customer's measurements, including the functional toe
allowance and the correct heel-to-ball proportion. So:

```
   the shoe shape (outside)
        minus
   the last, plus an opening extended upward through the collar
        equals
   a shoe whose interior is exactly the space the foot needs
```

This is better than Option A for a reason worth stating plainly: the cavity ends
up **correct by construction** rather than approximately correct by offsetting.
It also reuses code that already exists and is already trusted for sizing.

**How to build it:**

1. **Turn the last into a solid.** The lofting code in the parametric route
   already builds a closed shape from cross-sections along the last — the same
   technique applies, and the dimensions come from the existing size table.
2. **Position it inside the shoe.** Heel of the last to the heel of the shoe,
   ball of the last at the shoe's ball position. Both landmarks are already
   located by the existing measurement code.
3. **Extend an opening upward from the ankle** through the collar, so the
   subtraction produces a shoe you can actually get a foot into rather than a
   sealed void.
4. **Subtract, then check the walls.** After subtracting, verify minimum
   thickness everywhere — particularly the sole under the ball and the upper at
   the collar. **If the subtraction breaks through the surface, the shoe is
   genuinely too small for that foot.** That is a real result to report to the
   customer, not a bug to patch around.
5. **Unify the two routes.** Replace the parametric route's fixed-offset inner
   surface with this same last-subtraction, so both routes agree about what the
   inside of a shoe is.

**Tools:** `trimesh` with the `manifold3d` backend handles the subtraction and
the sealed-model checks. `Open3D` and Blender's Python API are alternatives.
Whichever you pick, **check the result is sealed and watertight after every
boolean operation** — these operations are the single most common source of
broken models, and a model that is not sealed cannot be sliced.

**Done when:** the model is verifiably sealed; wall thickness is at or above the
printer minimum everywhere; the cavity's internal length and ball girth match the
last within tolerance; and a cross-section rendering visibly shows a foot-shaped
void with an opening at the top.

---

#### 7.1c — Make a left and a right

**Two separate problems here, and they get confused.**

**Mirroring is the easy one.** A left shoe is a right shoe reflected. Negate one
axis and reverse the triangle ordering so the surfaces still face outward
(forgetting the second half is the classic mistake — the model looks fine and is
inside-out to the slicer).

**Making the model worth mirroring is the real work.** A reconstruction from a
single photograph has seen only one side of the shoe. The other side is the
service's best guess, and it is often visibly worse. Mirroring a model whose two
halves disagree just spreads the guesswork around.

So before mirroring: find the shoe's centre plane, **keep the half that was
actually photographed, and reflect it across that plane** to replace the invented
half. Averaging the two halves is the other option, but reflection is more honest
— one half is evidence and the other is not, and averaging quietly mixes them.

**One caveat to record for later.** A real shoe is *not* internally symmetric —
the inside edge (arch side) and outside edge differ, deliberately. Reflecting one
half produces a symmetric shoe, which is a reasonable and very common
simplification for a first printed prototype, but it is a simplification. If
medial/lateral asymmetry becomes a requirement, it should be added afterwards as
explicit parameters, not recovered from the photo.

**Also worth doing:** ask for **both** feet in the interface. Most people's feet
differ by several millimetres, and the whole point of this pipeline is that each
shoe is made for one specific person. The size module already accepts
measurements per foot; the interface currently asks only once.

**Done when:** `left.stl` and `right.stl` both come out sealed, correctly
oriented, mirror images of each other, and each matching its own foot's
measurements.

---

### 7.2 Step two — check it does not hurt

**The goal.** Take the customer's own scanned foot, place it inside the shoe we
just built, and find out whether the shoe presses on it too hard. If it does,
change the design and try again — automatically.

This is Agent 5 in the project plan, and it does not exist yet.

**Build it in two stages, cheap one first.** The full analysis is expensive and
fiddly; a much simpler check answers most of the question in seconds, and should
be built first so there is something working end to end early.

---

#### Stage 1 — the clearance map (build this first)

No physics. Just geometry: for every point on the foot, how far away is the
nearest part of the shoe?

1. **Align the foot to the shoe** using the landmarks both already have — heel
   centre, the two ball-width points, the toe tip — then refine the alignment
   with a standard registration algorithm (ICP). Using the same landmarks the
   sizing code uses keeps the two consistent by construction.
2. **Compute the distance from the foot surface to the shoe's inner surface**,
   signed so that negative means the shoe is pressing into the foot.
3. **Report it as a coloured map** plus a list of the worst points.

Even this alone catches most fit problems, and it needs no material data, no
solver and no licences. Pay particular attention to the four places shoes
classically hurt: the two ball-of-foot joints, the bone on the inside of the
arch, and the base of the little toe.

**Output:** a fit report (worst interference, worst looseness, where) and an
image. **Done when:** feeding it a deliberately undersized shoe produces
interference at the ball, and a correctly sized one does not.

---

#### Stage 2 — actual stress analysis

Now the physics. This is what produces a genuine stress distribution.

**What you need to decide before writing any code — and these are the real work
items, not the meshing:**

| Decision | Notes |
|---|---|
| **Material data** | Flexible filament (TPU) is the realistic choice for a wearable printed shoe. It is a rubber-like material, so it needs a hyperelastic model (Ogden or Mooney-Rivlin), not a simple stiffness number. Either run a tensile test on a printed sample, or take published values and **say clearly in the results that they are published values, not measured ones**. Printed parts are also weaker along the layer direction than across it — worth noting even if not modelled at first. |
| **Load cases** | At minimum: standing (half body weight), and the push-off phase of walking (roughly 2.5× body weight through the ball of the foot). Consider a third: putting the shoe on, which strains the collar more than walking does. |
| **The foot: rigid or soft?** | A rigid foot is far easier and gives conservative (pessimistic) answers. A soft-tissue foot is much more realistic and much more work. **Start rigid.** |
| **Solver** | **FEBio** is purpose-built for biomechanics, handles contact and rubber-like materials, is free, and is scriptable. **CalculiX** is the other free scriptable option. Commercial packages work too if the lab has licences — but scriptability is what makes this an *agent* rather than a person clicking. |

**The loop, which is the actual deliverable:**

```
   shoe + foot ──► align ──► solve ──► peak pressure and stress
                                              │
                          within limits ──────┴────── too high
                                │                        │
                             accept                 change a PARAMETER
                                                         │
                                    ┌────────────────────┘
                                    ▼
                       thicken the wall in that region /
                       soften it (less dense infill) /
                       widen the FFD grid there  ──► rebuild ──► repeat
```

**The most important design rule for this loop:** when the stress is too high,
change a **parameter and rebuild**, never edit the triangles directly. A patched
mesh has no record of why it is shaped the way it is, and the whole system is
built on every number knowing where it came from.

**Use the same message format as the printing feedback in §7.3.** The project
plan already describes a "modification token" sent back from manufacturing to
the design stage. A fit problem and a printing problem should speak the same
language — `{where, what is wrong, what to change, by how much}` — so the mesh
agent has one inbox, not two.

**One honesty requirement.** A printed shell is not a shoe with foam and fabric.
This analysis tells you whether *the printed shell* is structurally sound and
where it presses hardest. It does **not** predict comfort. Connecting stress
numbers to how a shoe actually feels needs the tactile feedback data described in
the project plan; until that exists, present these results as a structural and
fit check, not a comfort score.

**Done when:** a run produces a stress distribution over the shoe and a pressure
map over the foot; a deliberately too-tight design is flagged; and one automatic
adjustment cycle demonstrably reduces the peak.

---

### 7.3 Step three — print it

**The principle: do not write a slicer.** Turning a 3D model into printer
instructions — layers, paths, supports, speeds — is a solved, deterministic
problem with mature open-source implementations. The agent's job is to *decide
the settings and call the tool*, not to reimplement it.

This is Agent 6 in the project plan, and it does not exist yet.

**Which tool.**

| Option | Why |
|---|---|
| **CuraEngine** *(recommended)* | The engine underneath Ultimaker Cura, usable entirely from the command line, every setting overridable per call. Already named in the project plan. |
| **PrusaSlicer console mode** | Good fallback. Its configuration files are plain text, which makes them easy to store, diff and reproduce. |
| **Bambu Studio CLI** | Only if the lab's printer is a Bambu. |

Whichever is chosen, the calling pattern is the same: the agent writes a settings
file, calls the program on the model, and gets printer instructions back. Both
the settings file and the tool version must be saved with the output, or the
print is not reproducible.

**The agent's real job is what happens *before* slicing.** A slicer will happily
accept a broken model and produce broken output. Check first:

1. **Is the model sealed?** No gaps, no inside-out surfaces, no edges shared by
   the wrong number of faces. Do this check after every operation in §7.1 as
   well, not just here.
2. **Are the walls thick enough?** A wall must be at least about twice the
   printer's line width, or the slicer silently drops it and you print a hole.
3. **Does it fit the printer?**
4. **What overhangs are there, and can they be supported?** — see below.

**Orientation is the biggest decision, and it deserves a real search.** How the
shoe sits on the print bed determines print time, how much support material is
wasted, and how strong the result is (printed parts split along their layers,
so the layer direction should not line up with where the shoe bends). Try a few
candidate orientations, score each on support volume, estimated time, and
whether the layers run badly through the regions §7.2 identified as
high-stress — **that scoring is the natural place where the stress analysis and
the printing stage connect**, and is worth building deliberately rather than
leaving the two stages unaware of each other.

**Two practical warnings, each worth a week if discovered late:**

- **The cavity is one enormous internal overhang.** Supports inside a shoe are
  the single hardest practical problem in printing one, because you have to get
  them out afterwards through the collar opening. Realistic options: dissolvable
  support material, printing sole-down and accepting some sag at the collar, or
  splitting the shoe into two parts and joining them after printing. Decide this
  early — it affects the geometry decisions in §7.1.
- **Flexible filament does not print like normal filament.** TPU needs a
  direct-drive extruder, prints slowly, and reacts badly to the retraction
  settings that work fine for rigid plastics. The default profile will not work.

**Outputs:** the printer instruction file, plus a job record (settings used,
orientation chosen, estimated time and material, support strategy) so that a
print can be reproduced or explained later.

**And when it fails,** the agent should not just report failure — it should send
back a structured description of what to change, in the same format as §7.2, so
the design can be regenerated with the manufacturing constraint respected while
keeping the customer's original design intent. **That feedback path is what
closes the loop** between design and manufacturing, and it is the thing that
makes this a pipeline rather than a sequence of separate programs.

**Done when:** a shoe from §7.1 slices without errors, produces sensible time and
material estimates, and a deliberately faulty model (too thin a wall) is caught
*before* slicing with a specific, actionable message.

---

### 7.4 How the three fit together

They are mostly sequential, but not strictly — a few things can and should be
built in parallel.

```
  §7.1a  FFD sizing ──┐
                      ├──► §7.1b cavity ──┬──► §7.1c left/right pair
                      │                    │
                      │                    ├──► §7.2 stage 1: clearance map
                      │                    │         (needs only the cavity)
                      │                    │              │
                      │                    │              ▼
                      │                    │      §7.2 stage 2: stress + loop
                      │                    │              │
                      └────────────────────┴──────────────┴──► §7.3 slice & print
                                                                     │
       ◄──────────── change requests come back here ─────────────────┘
```

**Do these first, in this order, and you always have something working:**

| Order | Task | Why first |
|---|---|---|
| 1 | Sealed-model checking (from §7.3's pre-flight list) | needed to know whether anything else worked. Half a day, and it makes every later step debuggable |
| 2 | §7.1b cavity by subtracting the last | the single biggest gap — without it nothing downstream is meaningful |
| 3 | §7.1a FFD sizing | makes the shoe actually fit the customer, which is the project's premise |
| 4 | §7.2 stage 1 clearance map | cheap, no solver, no licences, and it validates 2 and 3 |
| 5 | §7.1c mirroring | small task, and you need a pair before printing anything wearable |
| 6 | §7.3 slicing through CuraEngine | first physical output |
| 7 | §7.2 stage 2 stress analysis and the feedback loop | the largest single item; do it once the rest of the chain runs end to end |

**Two decisions to settle before writing code**, because they are hard to change
later:

1. **The feedback message format**, shared by §7.2 and §7.3. Both stages send
   change requests to the same place, so agree the format once.
2. **The support strategy for the cavity** (§7.3). It constrains how the cavity
   and the collar opening should be shaped in §7.1b.

**Two things to preserve from the existing design**, because they were learned
the hard way and are easy to break:

- **Millimetres come from the customer's foot and nowhere else.** Not from the
  reconstruction service, not from the photograph, not from a slicer default.
- **Every number records where it came from.** When the stress loop or the print
  check changes a value, the record should say so. It is what makes a result
  explainable six months later.

---

## 8. Other open issues

Outside the geometry work, these are the known problems, ranked by how much they
would hurt.

| Issue | Impact | The fix |
|---|---|---|
| Only 8 of 41 branches have pictures | most of the vocabulary cannot reach the geometry stage | run the automated sweep — it works; this is budget and time |
| Words added through the interface are erased by a full rebuild | data loss on rebuild | a "manual additions" file merged during the rebuild |
| Every searched word is saved automatically and permanently | the tree slowly fills with AI-proposed words | require corpus evidence, or add a review queue |
| `malleable` measurements ~2.2× too large | one branch's geometry is untrustworthy | resolve the side-view / three-quarter-view mismatch (§3.3) |
| Two thin branches (`wobbly`, `specialized`) | incomplete tree | a targeted crawl for those two words; adjusting thresholds was tried and did not help |
| Docker image never built | first build unverified | build it once and fix whatever appears |
| Reconstruction untested end to end | §7 is blocked on it | supply the Meshy API key and run one shoe through |

---

## 9. Where to look for what

| Question | File |
|---|---|
| What is each agent responsible for? | `<AgentFolder>/<agent_name>.md` — four short charters |
| What exactly does one capability do? | `<AgentFolder>/skills/<skill-name>/SKILL.md` — 14 of them |
| What are the rules for which words are allowed? | `reference/ontology_rules.md` |
| What is currently in the word tree? | `reference/ontology_state.md` |
| How do I run it, and what does this error mean? | `reference/OPERATIONS.md` |
| What does the server expose? | `reference/runtime_api.md` |
| How do I rebuild the whole tree from raw text? | `reference/build_pipeline.md` |
| How are images scored and calibrated against experts? | `reference/scoring_workflow.md` |
| How are the agents sequenced? | `orchestrator/README.md` |
| How do I run it in a container? | `KanseiAgents/README.md` |
| What was the original plan? | `Executive Plan 0717.md` (six agents), `Executive Plan 0706.md` |

### Glossary

| Term | Meaning |
|---|---|
| **Kansei** | the affective, subjective impression a product gives. Kansei Engineering turns those impressions into engineering parameters |
| **L1 / L2 / L3** | the three levels of the word tree: a broad quality, a way of being that quality, a specific version of it |
| **Last** | the foot-shaped form a shoe is built around. Not the same shape as a foot, and not the same shape as a shoe |
| **Ball girth** | the circumference around the widest part of the foot, at the toe joints. The measurement that decides whether a shoe fits |
| **Biteline** | the line where the sole ends and the upper begins — findable automatically as the widest point of a cross-section |
| **SD (semantic differential)** | rating something on a scale between two opposites, e.g. light ←→ heavy |
| **FFD (Free-Form Deformation)** | reshaping a 3D model by moving control points on a grid around it, so the model follows smoothly |
| **Watertight / sealed** | a model with no gaps or holes, enclosing a definite volume. Required before slicing |
| **Slicing** | converting a 3D model into layer-by-layer printer instructions |
| **TPU** | flexible, rubber-like printing filament — the realistic material for a wearable printed shoe |

---

## In one paragraph

Four working agents turn everyday shoe vocabulary into geometry: one fetches
from the web, one judges every word and every picture against explicit rules,
one measures approved photographs into proportions, and one reverses the whole
thing to turn a customer's chosen words plus their own foot into a design. An
orchestrator runs all four unattended and can be stopped and resumed. What is
missing is the last stretch: the shape needs to be **properly fitted to the
customer rather than just scaled to length**, it needs a **foot-shaped cavity so
a foot fits inside**, it needs to come as a **left and a right**, it needs a
**check that it does not press painfully** on that person's foot, and it needs to
be **handed to a slicer through its API** rather than sliced by anything we
write. Those five things are §7, in the order they should be built.
