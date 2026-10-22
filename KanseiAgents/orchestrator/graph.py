"""LangGraph orchestration of the four Kansei agents.

    python orchestrator/graph.py --branches heavy,comfortable
    python orchestrator/graph.py --all                    # every branch
    python orchestrator/graph.py --word husky             # place a NOVEL word
    python orchestrator/graph.py --all --extract          # + design parameters
    python orchestrator/graph.py --branches light --limit 5     # cap, for testing
    python orchestrator/graph.py --branches heavy --dry-run     # spends nothing
    python orchestrator/graph.py --resume --thread <id>   # continue after a stop

WHAT THIS REPLACES
Until now the pipeline was driven by hand: run `image_vetting.py`, read the fill
rate, decide whether to rank, run `sd_rank.py`, decide whether to rebuild the
page, run `build_ui.py`. Every one of those decisions was a rule someone was
holding in their head. This file writes them down and executes them.

WHAT IT DOES NOT DO
It does not call an LLM to decide the flow. Every routing decision here is a
threshold on a number the previous node measured -- image count, commit success,
the --extract flag, queue length. A model deciding "should I rank now?" would add
cost and a failure mode in exchange for nothing, because the rule is already
known and checkable. The LLM calls all live INSIDE the agent scripts, where they
judge images; the graph only sequences them.

=======================================================================
THE GRAPH
=======================================================================

Two entry points, one shared tail.

    --word ---> extend_word ---- not committed --------------------+
                     | committed (queues its own new branch)       |
    --branches -> plan ---- queue empty ------------------------>  |
                     |                                             |
                     v                                             |
             +-> acquire_vet ---- error, or <2 images --> advance  |
             |       |                                     ^       |
             |       v                                     |       |
             |    measure ---- --extract --> extract_params |      |
             |       |                            |         |      |
             |       +----------------------------+-------->+      |
             |                                              |      |
             |                                              v      |
             |                                          publish    |
             |                                              |      |
             +--------------- more branches? ---------------+      |
                                        | no                       |
                                        v                          v
                                      report <--------------------+

`publish` sits INSIDE the loop, not after it. A rebuild costs 3.2 s against a
branch that costs 20-50 minutes, so the page stays at most one branch behind
and a sweep that dies partway still leaves its finished work on screen.

Placement feeds INTO the sweep: a new root arrives with 25 empty leaves, so
`extend_word` queues its own branch and the same fill/measure/publish path
finishes the job. Placing a word and leaving its leaves blank would be a
half-finished job.

=======================================================================
WHICH AGENT OWNS WHICH NODE, AND WHICH SKILL IT RUNS
=======================================================================

Every node below either belongs to exactly one agent, or is pure bookkeeping
that belongs to no agent at all. Nothing in this file judges a word or an
image; it only decides what runs next. `NODE_OWNERS` further down states the
same mapping as DATA, and `--graph` prints it and cross-checks it against the
nodes actually registered in `build()`, so a node added without an owner is
reported rather than silently unattributed.

  node            agent               skill(s) it runs        entry point
  ------------------------------------------------------------------------
  plan            (orchestrator)      --                      reads 2 files
  extend_word     Kansei Translator   lookup-word ->          server.place()
                                      score-placement ->      + server.
                                      [mine-antonym ->        commit_placement()
                                       build-new-root] ->
                                      validate-structure ->
                                      commit
                  ...and transitively Trend's tier0-native-search, but ONLY
                  when the cached corpus holds <20 sentences for the word
                  (server.market_intel_tier0)
  acquire_vet     Trend, THEN         market-intel-target-    image_vetting
                  Kansei Translator   search (Trend acquires  .run()
                                      bytes) -> kansei-       (imports Trend's
                                      image-vetting           `acquire`)
                                      (Translator judges)
  measure         Kansei Translator   kansei-image-vetting    sd_rank.rank()
                                      (its SD-ranking half)
  extract_params  Visual Design       mesh-parameter-         extract_2d
                                      extraction (the 2D      .extract()
                                      half only -- no Meshy)
  advance         (orchestrator)      --                      pops the queue
  publish         Kansei Translator   kansei-studio-ui        build_ui.main()
  report          (orchestrator)      --                      writes JSON

WHY acquire_vet NAMES TWO AGENTS. It is the one node that crosses the
project's central boundary: Trend ACQUIRES bytes, the Translator ADJUDICATES
them. The split is real, not nominal -- `image_vetting.py` imports Trend's
`acquire` module and holds no networking code of its own, and `selftest.py`
fails the build if any file under KanseiTranslatorAgent/ imports requests,
urllib or fetcher. This node is where the two halves meet, so it is the one
place both names belong.

SKILL COVERAGE: 13 of the project's 14 skills are reachable from this graph.
What is NOT, and why:

  mesh-design-spec        (3D Mesh Generation) -- the whole agent is absent
                          from the graph. Reachable only via /api/design.
  the Meshy half of       (Visual Design) -- extract_params runs the vision
  mesh-parameter-         extraction only. meshy_client.py is not called here.
  extraction              Reachable only via /api/mesh.

Both exclusions are the same deliberate rule: reconstruction costs 30 credits
per asset, and someone has to decide which exemplar is worth reconstructing
and whose foot the last is built for. Those are judgements a person makes, so
they stay click-driven in the UI. An unattended sweep must not be able to
spend credits by itself.

STATE IS DURABLE. A checkpointer writes to orchestrator/runs.sqlite after every
node, so a 30-hour sweep survives Ctrl+C, a crash, or a reboot: rerun with
--resume --thread <id> and it continues from the last completed node rather than
re-spending on work already paid for.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from typing import Annotated, TypedDict

# ── paths: same marker walk every agent script uses ────────────────────
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p

VETTING = os.path.join(ROOT_DIR, "KanseiTranslatorAgent", "skills",
                       "kansei-image-vetting", "scripts")
TREND = os.path.join(ROOT_DIR, "TrendMarketIntelligenceAgent", "skills",
                     "market-intel-target-search", "scripts")
UI = os.path.join(ROOT_DIR, "ui")
for p in (VETTING, TREND, UI):
    if p not in sys.path:
        sys.path.insert(0, p)

ONTOLOGY_CSV = os.path.join(ROOT_DIR, "kansei_final_ontology.csv")
IMAGES_TSV = os.path.join(ROOT_DIR, "kansei_target_images.tsv")
RUNS_DB = os.path.join(SCRIPT_DIR, "runs.sqlite")
REPORT_DIR = os.path.join(SCRIPT_DIR, "reports")

from langgraph.graph import StateGraph, START, END          # noqa: E402
from langgraph.checkpoint.sqlite import SqliteSaver         # noqa: E402

# Thresholds, in one place so the rules are visible rather than buried.
MIN_IMAGES_TO_RANK = 2      # routing: a comparison needs two things to compare
LOW_FILL_RATE = 0.60        # reporting: a branch below this is flagged, not
                            # retried -- a low fill rate means the search found
                            # nothing usable, and paying for the same queries
                            # again is the one response guaranteed not to help
# The page is rebuilt after EVERY branch, not once at the end. The comment that
# used to sit here claimed build_ui costs "about a minute", so per-branch
# rebuilds would waste an hour of a sweep. Measured on 2026-08-27 with 183
# images embedded: 3.2 seconds. At that price the argument inverts -- 41
# rebuilds cost roughly two minutes, and in exchange the page is never more
# than one branch behind. A sweep that dies at hour 9 (which is exactly what
# happened) then still leaves every finished branch visible, instead of
# throwing the whole run's visible output away with it.


# ── who owns each node ─────────────────────────────────────────────────
# The docstring's table as DATA, so it can be printed (`--graph`) and checked
# rather than only read. A comment drifts silently when a node is added; this
# does not, because print_graph() diffs it against the nodes build() actually
# registers and reports either direction of mismatch.
#
#   node -> (agent, [skills it runs], what it calls)
# `agent` is None for the three bookkeeping nodes that belong to no agent:
# they move the queue and write files, and never judge anything.
NODE_OWNERS = {
    "plan": (
        None, [],
        "reads kansei_final_ontology.csv + kansei_target_images.tsv"),
    "extend_word": (
        "Kansei Translator",
        ["kansei-lookup-word", "kansei-score-placement", "kansei-mine-antonym",
         "kansei-build-new-root", "kansei-validate-structure", "kansei-commit"],
        "ui/server.py :: place() + commit_placement()"),
    "acquire_vet": (
        # The boundary-crossing node: Trend gets the bytes, the Translator
        # decides whether they are usable. Named in call order.
        "Trend & Market Intelligence -> Kansei Translator",
        ["market-intel-target-search", "kansei-image-vetting"],
        "image_vetting.py :: run()  (imports the Trend agent's acquire.py)"),
    "measure": (
        "Kansei Translator",
        ["kansei-image-vetting"],
        "sd_rank.py :: rank(branch, commit=True)"),
    "extract_params": (
        "Visual Design",
        ["mesh-parameter-extraction"],
        "extract_2d.py :: extract()   -- vision only, no Meshy credits"),
    "advance": (
        None, [], "pops the finished branch off the queue"),
    "publish": (
        "Kansei Translator",
        ["kansei-studio-ui"],
        "ui/build_ui.py :: main()"),
    "report": (
        None, [], "writes reports/run_*.json"),
}

# Skills that exist in the project but that this graph deliberately never
# reaches. Printed by --graph so the gap is visible rather than assumed to be
# an oversight. Both cost Meshy credits and need a human decision first.
SKILLS_NOT_IN_GRAPH = {
    "mesh-design-spec": "3D Mesh Generation -- click-driven via /api/design",
    "mesh-parameter-extraction (Meshy half)":
        "Visual Design -- meshy_client.py, click-driven via /api/mesh",
}


def _append(a: list, b: list) -> list:
    return (a or []) + (b or [])


class RunState(TypedDict, total=False):
    mode: str                # "sweep" (branches) or "word" (a novel word)
    word: str | None         # the novel word, in "word" mode
    branches: list           # queue of branch names still to process
    done: Annotated[list, _append]
    current: str | None
    limit: int | None        # cap on paths per branch (None = the whole branch)
    extract: bool            # run VisualDesign parameter extraction after ranking
    vet: dict                # last acquire_vet result
    rank: dict               # last measure result
    place: dict              # last extend_word result
    events: Annotated[list, _append]
    started: float
    published: int
    errors: Annotated[list, _append]


# ── helpers ────────────────────────────────────────────────────────────

def branch_spans() -> dict:
    """{branch: (first_row_index, n_rows)} in ontology file order.

    `image_vetting.run` takes a start offset and a count, so a branch is
    addressed by its span rather than by name -- the script has no notion of
    branches, and teaching it one would duplicate the ontology reader.
    """
    with open(ONTOLOGY_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    spans: dict = {}
    for i, r in enumerate(rows):
        s = spans.setdefault(r["L1"], [i, 0])
        s[1] = i - s[0] + 1
    return {k: (v[0], v[1]) for k, v in spans.items()}


def committed_counts() -> dict:
    if not os.path.exists(IMAGES_TSV):
        return {}
    with open(IMAGES_TSV, encoding="utf-8-sig") as f:
        out: dict = {}
        for r in csv.DictReader(f, delimiter="\t"):
            out[r["L1"]] = out.get(r["L1"], 0) + 1
    return out


# ── nodes ──────────────────────────────────────────────────────────────

def plan(state: RunState) -> dict:
    """AGENT: none -- orchestrator bookkeeping.  SKILL: none.

    Decide what work exists. Reads only committed data, spends nothing.

    No agent owns this because it makes no judgement: it reads the ontology
    and the image table, and turns branch names into row spans.
    """
    spans = branch_spans()
    have = committed_counts()
    queue = [b for b in (state.get("branches") or []) if b in spans]
    unknown = [b for b in (state.get("branches") or []) if b not in spans]

    lines = [f"{len(queue)} branch(es) queued"]
    for b in queue:
        start, n = spans[b]
        lines.append(f"   {b:16} rows {start}-{start + n - 1}  "
                     f"({have.get(b, 0)}/{n} already committed)")
    if unknown:
        lines.append(f"   !! not in the ontology, skipped: {unknown}")
    print("\n".join(lines))

    return {"branches": queue,
            "started": state.get("started") or time.time(),
            "events": [{"node": "plan", "queued": queue, "unknown": unknown}],
            "errors": [f"unknown branch: {b}" for b in unknown]}


def acquire_vet(state: RunState) -> dict:
    """AGENT: Trend & Market Intelligence, THEN Kansei Translator.
    SKILL:  market-intel-target-search  ->  kansei-image-vetting

    Trend acquires, Translator adjudicates. The expensive node, and the only
    one that spans two agents.

    One call, `image_vetting.run()`, drives both halves, because the round
    loop belongs on the judging side: only the Translator knows whether a path
    filled, and an acquirer that eagerly ran all five rounds would multiply
    search spend about fivefold for nothing. Inside that call, per round:

        acquire.search_round() / fetch_batch()   Trend    -- opens the sockets
        vet / prune / phash / word gate          Translator -- judges the bytes

    `image_vetting.py` imports Trend's `acquire` and holds no networking code
    of its own; selftest.py fails if that ever stops being true. So the two
    skills named above really are two agents, not one agent with two labels.
    """
    branch = state["branches"][0]
    start, n = branch_spans()[branch]
    limit = state.get("limit") or n

    import image_vetting as IV
    print(f"\n=== acquire_vet: {branch}  rows {start}..{start + limit - 1} ===")
    t0 = time.time()
    try:
        res = IV.run(limit=limit, start=start)
    except Exception as e:                          # a branch must not kill the sweep
        res = {"error": f"{type(e).__name__}: {e}"}
    res = dict(res or {})
    res.update(branch=branch, seconds=round(time.time() - t0, 1))
    return {"current": branch, "vet": res,
            "events": [{"node": "acquire_vet", **res}],
            "errors": [f"{branch}: {res['error']}"] if res.get("error") else []}


def measure(state: RunState) -> dict:
    """AGENT: Kansei Translator.  SKILL: kansei-image-vetting (SD-ranking half).

    Comparative SD ranking over the branch that was just filled.

    Same skill as `acquire_vet`'s second half, a different script: vetting
    decides whether an image belongs on a node at all, ranking then orders the
    images already accepted on one branch. Both are adjudication, so both sit
    under the same skill and the same agent.
    """
    branch = state["current"]
    import sd_rank
    print(f"\n=== measure: {branch} ===")
    t0 = time.time()
    try:
        res = sd_rank.rank(branch, commit=True)
    # SystemExit is named explicitly: it is a BaseException, so `except
    # Exception` lets it through. On 2026-08-27 a `raise SystemExit` inside
    # sd_rank killed the 41-branch sweep at branch 8 -- nine hours of silence
    # from a guard that was supposed to make one branch survivable. sd_rank now
    # raises RuntimeError, and this catch is the second lock on the same door.
    # KeyboardInterrupt is deliberately NOT caught: Ctrl+C must still stop.
    except (Exception, SystemExit) as e:
        res = {"branch": branch, "n": 0, "distinct": 0,
               "meta": {"error": f"{type(e).__name__}: {e}"}}
        print(f"  MEASURE FAILED, branch skipped: {type(e).__name__}: {e}")
    out = {"branch": branch, "n": res.get("n", 0),
           "distinct": res.get("distinct", 0),
           "seconds": round(time.time() - t0, 1)}
    # The number worth alarming on: a rank pass that produced ONE distinct
    # percentile has told us nothing, exactly as the absolute rater did.
    if out["n"] >= MIN_IMAGES_TO_RANK and out["distinct"] <= 1:
        out["warning"] = "instrument produced no variance"
    # A rank that threw used to leave no trace in the report at all -- the run
    # looked clean while a branch had no percentiles. Carry the failure out.
    err = (res.get("meta") or {}).get("error")
    if err:
        out["error"] = err
    return {"rank": out, "events": [{"node": "measure", **out}],
            "errors": ([f"{branch} measure: {err}"] if err else [])
                     + ([f"{branch}: {out['warning']}"] if out.get("warning") else [])}


def publish(state: RunState) -> dict:
    """AGENT: Kansei Translator.  SKILL: kansei-studio-ui.

    Rebuild the page so committed work is visible. Runs after EVERY branch.

    `ui/` is not an agent -- it is the runtime that wires four of them
    together. But the page itself is a Translator deliverable (kansei-studio-ui
    names ui/template.html and ui/build_ui.py as its files), so this node is
    attributed there.

    Measured at 3.2 s for 183 embedded images, against 20-50 minutes per
    branch, so the cost is noise and the benefit is that the page never lags
    the data by more than one branch -- including when a sweep dies partway.
    """
    print("\n=== publish: rebuilding the UI ===")
    t0 = time.time()
    import build_ui
    cwd, argv = os.getcwd(), sys.argv
    try:
        os.chdir(UI)                     # build_ui resolves siblings from cwd
        # build_ui.main() runs its own argparse, so in-process it would read
        # THIS program's arguments and exit on `--branches`. Hand it a clean
        # argv rather than refactoring a script that is correct on its own.
        sys.argv = ["build_ui.py"]
        build_ui.main()
        ok = True
    except SystemExit as e:              # argparse/exit inside the callee
        print(f"build_ui exited: {e}")
        ok = (e.code in (0, None))
    except Exception as e:
        print(f"build_ui failed: {type(e).__name__}: {e}")
        ok = False
    finally:
        sys.argv = argv
        os.chdir(cwd)
    return {"published": (state.get("published") or 0) + 1,
            "events": [{"node": "publish", "ok": ok,
                        "seconds": round(time.time() - t0, 1)}],
            "errors": [] if ok else ["build_ui failed"]}


def extend_word(state: RunState) -> dict:
    """AGENT: Kansei Translator.  SKILLS: six of its eight, in this order:

        kansei-lookup-word        interpret the input, then look it up
                                  ("tech" -> "technical"). Never rejects what
                                  the user typed -- R7/R9 gate what may become
                                  a NODE, not what a person may say.
             |  found? -> return, nothing to place
             v  not found
        kansei-score-placement    Tier-A rescan of the cached corpus, then
                                  score against the 41 roots through R4-R9
             |  fits -> straight to validate
             v  fits nowhere
        kansei-mine-antonym       name the axis for a new root (the opposite
                                  pole is RECORDED, not built -- documented
                                  R5 exception)
             v
        kansei-build-new-root     develop a full 31-node branch from cached
                                  co-occurrence + LLM top-up
             v
        kansei-validate-structure re-run R4-R9 over the WHOLE file
             v
        kansei-commit             append rows, or roll back to the backup

    Place a novel word, and build it a root if it fits nowhere. This is the
    `--word` entry point.

    ONE TRANSITIVE CROSSING INTO ANOTHER AGENT: if the cached corpus holds
    fewer than 20 sentences for the word, `server.market_intel_tier0()` calls
    the Trend agent's `market-intel-tier0-native-search` for more. That is the
    only network access on this path, it is the Translator ASKING rather than
    fetching, and it happens on a cold word only -- a word the corpus can
    already answer never triggers it.

    The heavy lifting is `server.place()`, which already implements the whole
    documented chain -- interpret, Tier-A corpus rescan, score against the 41
    roots, R4-R9 gates, and `build_new_root()` when nothing fits. Importing it
    rather than reimplementing keeps ONE placement engine; a second one would
    drift from the rules the UI enforces. `place()` tags every step of its
    trace with the skill name that produced it, so a run can be audited
    against the list above rather than trusted.

    Committing is ontology rows ONLY. `commit_placement` can also append images,
    but through a 9-column writer that predates the 28-column image schema --
    so images are left to `acquire_vet`, which owns that table.
    """
    word = (state.get("word") or "").strip().lower()
    print(f"\n=== extend_word: {word!r} ===")
    import server                                  # loads the corpus, ~4 s
    if not server.ONTO.tree:
        server.ONTO.load()
    if not server.CORPUS.ready:
        server.CORPUS.build()

    try:
        res = server.place(word)
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
        return {"place": {"word": word, "error": err},
                "events": [{"node": "extend_word", "word": word, "error": err}],
                "errors": [f"{word}: {err}"]}

    level = res.get("level")
    l1 = res.get("l1") or (res.get("root") or {}).get("word") or word
    print(f"  status={res.get('status')}  level={level}  l1={l1}")

    committed = None
    if res.get("status") in ("placed", "new_root") and level:
        payload = {"word": word, "level": level, "l1": l1,
                   "groups": res.get("groups"), "children": res.get("children"),
                   "parent_l2": res.get("parent_l2"),
                   "cooccur": res.get("cooccur", 0), "score": res.get("score", 0),
                   "antonym": res.get("antonym", ""),
                   "axis": res.get("axis", "aesthetic")}
        committed = server.commit_placement(payload)
        print(f"  commit: {committed}")

    out = {"word": word, "status": res.get("status"), "level": level, "l1": l1,
           "committed": bool(committed and committed.get("ok")),
           "rows_added": (committed or {}).get("rows_added", 0),
           "reason": (committed or {}).get("reason")}
    # A brand-new root has no images, so the sweep half of this graph is queued
    # for it immediately -- placing a word and leaving its 25 leaves blank would
    # be a half-finished job.
    queue = [l1] if out["committed"] else []
    return {"place": out, "branches": queue,
            "events": [{"node": "extend_word", **out}],
            "errors": [] if out["committed"] or not level
                      else [f"{word}: commit failed ({out['reason']})"]}


def extract_params(state: RunState) -> dict:
    """AGENT: Visual Design.  SKILL: mesh-parameter-extraction (2D half only).

    Turn each committed asset on this branch into the design parameters.
    Vision only -- no Meshy credits are spent here.

    HALF a skill, deliberately. mesh-parameter-extraction covers both the 2D
    anchoring (extract_2d.py, one vision call) and the image-to-3D
    reconstruction (meshy_client.py, 30 credits). Only the first is called
    here. The second needs a person to choose which exemplar is worth
    reconstructing, so it stays on the /api/mesh button.

    Opt-in (`--extract`), because it costs a gpt-4o call per asset and the
    parameters are not needed until geometry is. Already-extracted assets are
    served from `cache_2d/`, so re-running is cheap.
    """
    branch = state["current"]
    sys.path.insert(0, os.path.join(ROOT_DIR, "VisualDesignAgent", "skills",
                                    "mesh-parameter-extraction", "scripts"))
    import extract_2d as EX
    from openai import OpenAI
    import acquire
    client = OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))

    import image_vetting as IV
    with open(IMAGES_TSV, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t")
                if r["L1"] == branch and r.get("Asset")]
    print(f"\n=== extract_params: {branch}, {len(rows)} asset(s) ===")
    ok, failed = 0, []
    t0 = time.time()
    for r in rows:
        path = os.path.join(IV.ASSETS, r["Asset"])
        if not os.path.exists(path):
            failed.append(f"{r['L3']}: asset missing")
            continue
        try:
            EX.extract(path, client)
            ok += 1
        except Exception as e:
            failed.append(f"{r['L3']}: {type(e).__name__}")
    out = {"branch": branch, "extracted": ok, "failed": len(failed),
           "seconds": round(time.time() - t0, 1)}
    print(f"  extracted {ok}/{len(rows)}")
    return {"events": [{"node": "extract_params", **out}],
            "errors": [f"{branch} extract: {x}" for x in failed[:5]]}


def advance(state: RunState) -> dict:
    """AGENT: none -- orchestrator bookkeeping.  SKILL: none.

    Pop the finished branch. Kept as its own node so the queue is only ever
    mutated in one place -- a branch dropped twice would silently skip work."""
    rest = list(state["branches"][1:])
    return {"branches": rest, "done": [state["current"]], "current": None}


def report(state: RunState) -> dict:
    """AGENT: none -- orchestrator bookkeeping.  SKILL: none.

    Write the run summary. The one number worth reading per branch is
    `distinct percentiles`: <=1 distinct value across >=2 images means the
    ranking instrument resolved nothing, exactly as the absolute rater used to.
    """
    os.makedirs(REPORT_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(REPORT_DIR, f"run_{stamp}.json")
    elapsed = round(time.time() - (state.get("started") or time.time()), 1)
    doc = {"finished": stamp, "elapsed_seconds": elapsed,
           "branches_done": state.get("done") or [],
           "published": state.get("published") or 0,
           "errors": state.get("errors") or [],
           "events": state.get("events") or []}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"\n{'=' * 62}\nRUN COMPLETE  {elapsed / 60:.1f} min")
    print(f"branches: {', '.join(doc['branches_done']) or '(none)'}")
    for e in doc["events"]:
        if e["node"] == "acquire_vet":
            fr = e.get("fill_rate")
            flag = "  << LOW" if (fr is not None and fr < LOW_FILL_RATE) else ""
            print(f"  {e.get('branch', '?'):16} filled {e.get('filled', 0)}"
                  f"/{(e.get('filled', 0) + e.get('empty', 0) + e.get('partial', 0))}"
                  f"  {'' if fr is None else f'({fr:.0%})'}  "
                  f"{e.get('seconds', 0)}s{flag}")
        elif e["node"] == "measure":
            print(f"  {e.get('branch', '?'):16} ranked {e.get('n', 0)} images, "
                  f"{e.get('distinct', 0)} distinct percentiles")
    if doc["errors"]:
        print(f"\n{len(doc['errors'])} problem(s):")
        for x in doc["errors"]:
            print(f"  - {x}")
    print(f"\nreport: {path}")
    return {"events": [{"node": "report", "path": path}]}


# ── routing ────────────────────────────────────────────────────────────

def after_vet(state: RunState) -> str:
    """Rank only if there is now something to compare."""
    branch = state["current"]
    have = committed_counts().get(branch, 0)
    if state.get("vet", {}).get("error"):
        return "advance"                       # broken branch: do not pay for a rank
    if have < MIN_IMAGES_TO_RANK:
        print(f"  (skipping measure: {branch} has {have} image(s), "
              f"need {MIN_IMAGES_TO_RANK})")
        return "advance"
    return "measure"


def after_publish(state: RunState) -> str:
    """The page is rebuilt after every branch, so publish is the loop's hinge:
    back for the next branch, or on to the report when the queue is empty."""
    return "acquire_vet" if state["branches"] else "report"


def after_measure(state: RunState) -> str:
    return "extract_params" if state.get("extract") else "advance"


def entry(state: RunState) -> str:
    """`--word` starts at placement; `--branches` / `--all` start at planning.

    Placement feeds INTO the sweep: a new root arrives with 25 empty leaves,
    and `extend_word` queues its own branch so the same fill/measure/publish
    path finishes the job.
    """
    return "extend_word" if state.get("mode") == "word" else "plan"


def build(checkpointer=None):
    """Wire the nodes together. The whole topology is these 10 edges:

        from            to                        when
        ------------------------------------------------------------------
        START           extend_word | plan        --word, or --branches/--all
        extend_word     acquire_vet | report      committed? / could not
        plan            acquire_vet | report      queue non-empty / empty
        acquire_vet     measure | advance         >=2 images / error or fewer
        measure         extract_params | advance  --extract / not
        extract_params  advance                   always
        advance         publish                   always
        publish         acquire_vet | report      branches left / none
        report          END                       always

    Every condition above is a plain comparison on a number or flag the
    previous node measured. There is no model in the routing path.
    """
    g = StateGraph(RunState)
    g.add_node("plan", plan)
    g.add_node("extend_word", extend_word)
    g.add_node("acquire_vet", acquire_vet)
    g.add_node("measure", measure)
    g.add_node("extract_params", extract_params)
    g.add_node("advance", advance)
    g.add_node("publish", publish)
    g.add_node("report", report)

    g.add_conditional_edges(START, entry,
                            {"extend_word": "extend_word", "plan": "plan"})
    # a word that could not be committed has no branch to fill, so it goes
    # straight to the report rather than sweeping an empty queue
    g.add_conditional_edges(
        "extend_word", lambda s: "acquire_vet" if s["branches"] else "report",
        {"acquire_vet": "acquire_vet", "report": "report"})
    g.add_conditional_edges(
        "plan", lambda s: "acquire_vet" if s["branches"] else "report",
        {"acquire_vet": "acquire_vet", "report": "report"})
    g.add_conditional_edges("acquire_vet", after_vet,
                            {"measure": "measure", "advance": "advance"})
    g.add_conditional_edges("measure", after_measure,
                            {"extract_params": "extract_params",
                             "advance": "advance"})
    g.add_edge("extract_params", "advance")
    g.add_edge("advance", "publish")
    g.add_conditional_edges("publish", after_publish,
                            {"acquire_vet": "acquire_vet", "report": "report"})
    g.add_edge("report", END)
    return g.compile(checkpointer=checkpointer)


def print_graph():
    """Print the node -> agent -> skill map, and verify it is not stale.

    Answers "is this skill really run by the agent I think owns it?" without
    reading the source, and, because it diffs NODE_OWNERS against the nodes
    build() actually registers, it fails loudly if someone adds a node and
    forgets to say who owns it. `--graph` spends nothing and touches no data.
    """
    registered = set(build().get_graph().nodes) - {"__start__", "__end__"}
    documented = set(NODE_OWNERS)

    print("\nNODE -> AGENT -> SKILL\n" + "=" * 72)
    # Iterate NODE_OWNERS itself rather than a hand-written list of node
    # names: a second list would be one more thing to forget to update, which
    # is the drift this function exists to catch. NODE_OWNERS is declared in
    # execution order and dicts preserve it, so the order is free.
    for node, (agent, skills, call) in NODE_OWNERS.items():
        print(f"\n  {node}")
        print(f"      agent : {agent or '(orchestrator bookkeeping)'}")
        print(f"      skill : {', '.join(skills) if skills else '--'}")
        print(f"      calls : {call}")

    print("\n\nSKILLS THIS GRAPH NEVER REACHES\n" + "=" * 72)
    for skill, why in SKILLS_NOT_IN_GRAPH.items():
        print(f"  {skill}\n      {why}")
    print("\n  Both need a human decision and cost Meshy credits, so an\n"
          "  unattended sweep is not allowed to trigger them.")

    print("\n\nPER-AGENT NODE COUNT\n" + "=" * 72)
    per_agent: dict = {}
    for node, owner in NODE_OWNERS.items():
        # acquire_vet names two agents, so it counts once for each side of
        # the boundary it crosses.
        for name in (owner[0] or "(orchestrator)").split(" -> "):
            per_agent.setdefault(name, []).append(node)
    for agent, nodes in sorted(per_agent.items()):
        print(f"  {agent:38} {len(nodes)}  ({', '.join(nodes)})")
    print("\n  3D Mesh Generation appears nowhere above: none of its work is\n"
          "  in this graph. That is the design, not an omission.")

    print("\n\nCONSISTENCY CHECK\n" + "=" * 72)
    missing = registered - documented          # a node nobody claimed
    extra = documented - registered            # documented but not registered
    if missing:
        print(f"  !! registered but unattributed: {sorted(missing)}"
              "\n     add it to NODE_OWNERS")
    if extra:
        print(f"  !! in NODE_OWNERS but not in the graph: {sorted(extra)}")
    if not missing and not extra:
        print(f"  OK -- all {len(registered)} registered nodes have an owner.")
    return 1 if (missing or extra) else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--branches", help="comma-separated branch names")
    ap.add_argument("--all", action="store_true", help="every branch in the ontology")
    ap.add_argument("--word", help="place a NOVEL word, build it a root if it "
                                   "fits nowhere, then fill and measure it")
    ap.add_argument("--extract", action="store_true",
                    help="also run Visual Design parameter extraction per branch")
    ap.add_argument("--limit", type=int, help="cap paths per branch (testing)")
    ap.add_argument("--thread", default=None, help="run id (for --resume)")
    ap.add_argument("--resume", action="store_true",
                    help="continue the run named by --thread")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the plan and the graph, spend nothing")
    ap.add_argument("--graph", action="store_true",
                    help="print which agent and skill owns each node, and "
                         "check the map is current; spends nothing")
    a = ap.parse_args()

    # --graph answers a question about the code, not about a run, so it is
    # handled before any argument validation: it needs no branches and no word.
    if a.graph:
        raise SystemExit(print_graph())

    mode = "word" if a.word else "sweep"
    if a.all:
        branches = list(branch_spans())
    elif a.branches:
        branches = [b.strip() for b in a.branches.split(",") if b.strip()]
    elif a.word or a.resume:
        branches = []
    else:
        ap.error("give --branches, --all, --word, or --resume")

    thread = a.thread or time.strftime("run-%Y%m%d-%H%M%S")

    if a.dry_run:
        spans, have = branch_spans(), committed_counts()
        print(f"thread {thread}   mode={mode}")
        if mode == "word":
            print(f"\nword: {a.word!r}")
            print("  already in the ontology?  "
                  f"{'YES -- placement would resolve it, not build a root' if a.word in spans else 'no'}")
            print("  route: extend_word -> (if committed) acquire_vet -> measure"
                  f"{' -> extract_params' if a.extract else ''}"
                  " -> advance -> publish -> report")
            print("\nnothing spent (dry run)")
            return
        print(f"\n{'branch':16} {'rows':>12} {'committed':>10}")
        for b in branches:
            if b not in spans:
                print(f"{b:16} {'NOT IN ONTOLOGY':>23}")
                continue
            s, n = spans[b]
            print(f"{b:16} {f'{s}-{s + n - 1}':>12} {have.get(b, 0):>7}/{n}")
        print("\nroute, per branch: acquire_vet -> [measure]"
              + (" -> extract_params" if a.extract else "")
              + " -> advance -> publish -> (next branch)")
        print("       plan -> ...loop... -> report")
        print("nothing spent (dry run)")
        return

    with SqliteSaver.from_conn_string(RUNS_DB) as saver:
        app = build(saver)
        # LangGraph counts every node visit, so the ceiling is per-branch node
        # count x branches. With publish inside the loop that is 5 (acquire_vet,
        # measure, extract_params, advance, publish) + plan + report = 207 for a
        # 41-branch --extract sweep, which the old limit of 200 would have cut
        # off two branches from the end. 500 leaves room for a bigger ontology.
        cfg = {"configurable": {"thread_id": thread}, "recursion_limit": 500}
        print(f"thread {thread}   (resume with: --resume --thread {thread})\n")
        state = None if a.resume else {"mode": mode, "word": a.word,
                                       "branches": branches, "limit": a.limit,
                                       "extract": bool(a.extract),
                                       "started": time.time()}
        app.invoke(state, cfg)


if __name__ == "__main__":
    main()
