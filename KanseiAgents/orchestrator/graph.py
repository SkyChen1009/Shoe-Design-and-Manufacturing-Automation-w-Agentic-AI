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

TWO ENTRY POINTS, ONE SHARED TAIL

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

The nodes map onto the agent folders, so the boundary the selftest enforces in
code is the boundary you see here:

    plan            reads the ontology and the committed TSV, picks the work
    extend_word     Translator, `server.place()` + `commit_placement()`
    acquire_vet     Trend acquires bytes -> Translator adjudicates them
    measure         Translator, comparative SD ranking over a whole branch
    extract_params  Visual Design, design parameters per asset (opt-in)
    advance         pops the finished branch -- the only place the queue moves
    publish         rebuilds the UI page from committed data, once per branch
    report          writes a run summary to reports/run_*.json

NOT IN THE GRAPH, ON PURPOSE. Meshy reconstruction (30 credits per asset) and
the 3D Mesh Generation design spec need a decision only a person can make --
which exemplar is worth reconstructing, and whose foot the last is built for --
so they stay click-driven in the UI (`/api/mesh`, `/api/design`). An unattended
sweep must not be able to spend credits by itself.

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

# The graph/agent/skill wiring lives in ONE declared, verified place. The nodes
# read it so that a run states which agent and which skill did the work, rather
# than that mapping existing only in prose that nothing checks.
#   python orchestrator/skill_map.py            the whole wiring
#   python orchestrator/skill_map.py --verify   checked against the tree, free
import skill_map                                            # noqa: E402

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
    """Decide what work exists. Reads only committed data, spends nothing."""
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
    """Trend acquires, Translator adjudicates. The expensive node."""
    branch = state["branches"][0]
    start, n = branch_spans()[branch]
    limit = state.get("limit") or n

    import image_vetting as IV
    print(f"\n=== acquire_vet: {branch}  rows {start}..{start + limit - 1} ===\n"
          f"    {skill_map.owner_label('acquire_vet')}")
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
    """Comparative SD ranking over the branch that was just filled."""
    branch = state["current"]
    import sd_rank
    print(f"\n=== measure: {branch} ===  {skill_map.owner_label('measure')}")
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
    """Rebuild the page so committed work is visible. Runs after EVERY branch.

    Measured at 3.2 s for 183 embedded images, against 20-50 minutes per
    branch, so the cost is noise and the benefit is that the page never lags
    the data by more than one branch -- including when a sweep dies partway.
    """
    print(f"\n=== publish: rebuilding the UI ===  "
          f"{skill_map.owner_label('publish')}")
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
    """Kansei Translator: place a novel word, and build it a root if it fits
    nowhere. This is the `--word` entry point.

    The heavy lifting is `server.place()`, which already implements the whole
    documented chain -- interpret, Tier-A corpus rescan, score against the 41
    roots, R4-R9 gates, and `build_new_root()` when nothing fits. Importing it
    rather than reimplementing keeps ONE placement engine; a second one would
    drift from the rules the UI enforces.

    Committing is ontology rows ONLY. `commit_placement` can also append images,
    but through a 9-column writer that predates the 28-column image schema --
    so images are left to `acquire_vet`, which owns that table.
    """
    word = (state.get("word") or "").strip().lower()
    print(f"\n=== extend_word: {word!r} ===\n"
          f"    {skill_map.owner_label('extend_word')}")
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
    """Visual Design: turn each committed asset on this branch into the design
    parameters. Vision only -- no Meshy credits are spent here.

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
    print(f"\n=== extract_params: {branch}, {len(rows)} asset(s) ===\n"
          f"    {skill_map.owner_label('extract_params')}")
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
    """Pop the finished branch. Kept as its own node so the queue is only ever
    mutated in one place -- a branch dropped twice would silently skip work."""
    rest = list(state["branches"][1:])
    return {"branches": rest, "done": [state["current"]], "current": None}


def report(state: RunState) -> dict:
    os.makedirs(REPORT_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(REPORT_DIR, f"run_{stamp}.json")
    elapsed = round(time.time() - (state.get("started") or time.time()), 1)
    # Every event carries the agent and the skill that produced it, so the
    # report answers "which agent did this work, with which skill" without
    # anyone re-deriving it from a node name. The mapping is skill_map's, and
    # skill_map is verified against the tree.
    events = [skill_map.stamp(e) for e in (state.get("events") or [])]
    doc = {"finished": stamp, "elapsed_seconds": elapsed,
           "branches_done": state.get("done") or [],
           "published": state.get("published") or 0,
           "errors": state.get("errors") or [],
           "events": events}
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
    ap.add_argument("--map", action="store_true",
                    help="print the graph / agent / skill wiring and exit")
    a = ap.parse_args()

    # --map answers "which agent's which skill does this node run, and which
    # skills does a sweep never touch". It reads only the declaration, so it
    # works with no keys, no data and no network.
    if a.map:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
        print(skill_map.render())
        return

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
