# Orchestrator — the pipeline runs itself

> **The wiring — which node runs which agent's which skill — is declared once,
> in [`skill_map.py`](skill_map.py), and checked against the tree.**
> [`WORKFLOW.md`](WORKFLOW.md) is generated from it; do not edit that file by
> hand. The description below is the narrative; the map is the authority.
>
> ```bash
> python orchestrator/skill_map.py            # the whole wiring, as a table
> python orchestrator/skill_map.py --verify   # check it against the tree (free)
> python orchestrator/graph.py --map          # the same, from the graph's side
> ```
>
> `--verify` fails if a skill exists but is undeclared, if a node is renamed on
> one side only, or if a skill and a node disagree about each other. It also
> runs inside `selftest.py`.

`graph.py` sequences the four agents with LangGraph, so the pipeline no longer
needs a person deciding each step. Everything it calls is the same code the
manual commands call; what is new is the sequencing, the routing rules, and the
ability to stop and resume.

```powershell
cd "D:\KE engine\KanseiAgents"

python orchestrator\graph.py --branches heavy,comfortable   # named branches
python orchestrator\graph.py --all                          # all 41
python orchestrator\graph.py --word husky                   # place a NOVEL word
python orchestrator\graph.py --all --extract                # + design parameters
python orchestrator\graph.py --branches light --limit 5     # cap paths, for testing
python orchestrator\graph.py --branches heavy --dry-run     # plan only, spends nothing
python orchestrator\graph.py --resume --thread run-YYYYmmdd-HHMMSS
```

## The graph

Two entry points, one shared tail. `--word` places a novel word and then feeds
its new branch into exactly the same fill/measure/publish path a sweep uses —
placing a word and leaving its 25 leaves blank would be a half-finished job.

```
  --word ─► extend_word ──── not committed ─────────────────────┐
                 │ committed (queues its own new branch)        │
  --branches ─► plan ──── queue empty ────────────────────────► │
                 │                                              │
                 ▼                                              │
        ┌─► acquire_vet ──── error, or <2 images ──► advance    │
        │        │                                     ▲        │
        │        ▼                                     │        │
        │     measure ──── --extract ──► extract_params│        │
        │        │                            │        │        │
        │        └────────────────────────────┴───────►┤        │
        │                                              ▼        │
        │                                          publish      │
        │                                              │        │
        └────────────── more branches? ────────────────┤        │
                                       │ no            │        │
                                       ▼               ▼        ▼
                                    report ◄───────────────────┘
```

`publish` is INSIDE the loop. It used to run once, after the queue emptied, on
the theory that a rebuild cost about a minute. Measured on 2026-08-27 with 183
images embedded: **3.2 seconds**. A branch costs 20-50 minutes, so the rebuild
is noise — and running it per branch means a sweep that dies at hour 9 still
leaves every finished branch on the page instead of taking the run's entire
visible output with it. Which is exactly what happened on 2026-08-26.

| Node | Agent | What it does | Spends |
|---|---|---|---|
| `plan` | — | reads the ontology + committed TSV, builds the queue | nothing |
| `extend_word` | Translator | `server.place()` → interpret, Tier-A rescan, score vs 41 roots, R4–R9, `build_new_root()` if nothing fits → `commit_placement()` | corpus + LLM top-up |
| `acquire_vet` | Trend → Translator | `image_vetting.run(limit, start)` over the branch's row span | Serper + vision |
| `measure` | Translator | `sd_rank.rank(branch, commit=True)` — comparative SD | vision |
| `extract_params` | Visual Design | `extract_2d.extract()` per asset — the design parameters. Opt-in | vision (gpt-4o) |
| `advance` | — | pops the finished branch | nothing |
| `publish` | — | `build_ui.main()`, once per branch | nothing |
| `report` | — | writes `reports/run_*.json` and prints the summary | nothing |

**Not in the graph, on purpose:** Meshy reconstruction (30 credits per asset)
and the 3D Mesh Generation design spec. Both need a decision only a person can
make — which exemplar is worth reconstructing, and whose foot the last is built
for — so they stay click-driven in the UI (`/api/mesh`, `/api/design`). An
unattended sweep must not be able to spend credits by itself.

## No model decides the flow

Every routing decision is a threshold on a number the previous node measured:

```python
MIN_IMAGES_TO_RANK = 2      # a comparison needs two things to compare
LOW_FILL_RATE      = 0.60   # below this, the branch is flagged in the report
```

An LLM asked "should I rank now?" would add cost and a failure mode in exchange
for nothing — the rule is already known and checkable. The model calls all live
*inside* the agent scripts, where they judge images. The graph only sequences.

## Resumability

A `SqliteSaver` writes to `runs.sqlite` after every node. A sweep that dies at
hour 12 of 30 — Ctrl+C, crash, reboot, closed laptop — resumes at the last
completed node:

```powershell
python orchestrator\graph.py --resume --thread run-20260826-141251
```

Work already paid for is not paid for again. This was tested by killing a run
mid-`publish` and resuming it: the rank pass over 24 images was not repeated.

## Two things worth knowing

**`acquire_vet` skips completed paths for free.** A branch that is already full
costs about two seconds, so re-running a finished branch is harmless — the
`--all` sweep can be started, stopped and restarted freely.

**A branch that throws does not kill the sweep** — as of 2026-08-27 this is
actually true. It was written here before it was, and the gap cost a run: an
`except Exception` around the rank call does not catch `SystemExit`, which is a
`BaseException`, and `sd_rank` raised exactly that when a ranking failed. A
41-branch sweep died at branch 8 and sat silent for nine hours. `sd_rank` now
raises `RuntimeError`, `measure` catches `(Exception, SystemExit)`, and a
failed rank is recorded in the report's `errors` instead of vanishing.
`KeyboardInterrupt` is still not caught, so Ctrl+C still stops the run.

**Only one writer touches the image table at a time.** `image_vetting.run()`
appends to it and `sd_rank.rank(commit=True)` rewrites it whole, and neither
used to check for the other. On 2026-08-26 two sweeps ran concurrently: each
loaded the global-uniqueness set before the other had written anything, and 92
paths were committed twice, interleaved. `run()` reported "filled 24" and the
next node read 48 images. Both now take a PID lockfile
(`.kansei_images.lock`) for the whole operation; a second writer is refused
with a clear error, and a lock left behind by a dead process is taken over
automatically rather than wedging the pipeline.

**A rank that fails on every block usually means the API account is empty.**
`rank_axis_set` catches per-call exceptions and moves on, so a dead account
surfaces as `first block failed` with no mention of billing. Check that before
looking for a bug in the ranker.

## Report

`reports/run_*.json` holds every node event: fill rates, seconds per branch,
images ranked, distinct percentiles, and any errors. The one number to look at
per branch is **distinct percentiles** — if a rank pass produced ≤1 distinct
value across ≥2 images, the instrument has collapsed again and the run says so.
