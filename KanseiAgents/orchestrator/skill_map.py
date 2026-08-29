"""THE WIRING: which graph node runs which agent's which skill.

    python orchestrator/skill_map.py            # the whole wiring, as a table
    python orchestrator/skill_map.py --verify   # check it against the tree
    python orchestrator/skill_map.py --doc      # (re)write orchestrator/WORKFLOW.md

WHY THIS FILE EXISTS
The graph, the four agent charters, the 14 SKILL.md files and the delivery
document each described a piece of this wiring, and no two of them were
checkable against each other. "Does the Visual Design agent's skill actually run
in a sweep?" could only be answered by reading graph.py and following imports by
hand -- and the answer changed twice without any document noticing.

This module is the single declaration of that wiring, and `verify()` makes it a
CHECKED declaration rather than another description that can drift:

  * every agent folder, charter, skill folder and script named here must exist
  * every SKILL.md in the tree must be declared here -- a new skill nobody
    wired up is reported, not silently ignored
  * every node declared here must exist in graph.py, and every node in graph.py
    must be declared here -- so renaming a node breaks this, loudly
  * a skill claiming to run in the graph must name a node, and that node must
    name it back

It is free, offline and deterministic, like `selftest.py`, so there is no
excuse for not running it after touching a node or adding a skill.

WHAT "REACH" MEANS -- the question this file was built to answer
Not every skill is reachable from the orchestrator, and that is by design. Each
skill declares HOW it is reached:

  graph   an orchestrator node calls it -- it runs in an unattended sweep
  ui      only a click in the interface calls it. The two geometry skills are
          deliberately here: they spend Meshy credits and need a human to
          choose which shoe and whose foot. An unattended sweep must not be
          able to spend credits by itself.
  spec    a written specification with no code of its own, implemented inside
          another skill's script. Real, but not separately callable.
  tool    a standalone command-line utility (expert sheets, audits, the
          selftest). Never on an automatic path.
"""
from __future__ import annotations

import os
import re
import sys
from collections import namedtuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p

GRAPH_PY = os.path.join(SCRIPT_DIR, "graph.py")
WORKFLOW_MD = os.path.join(SCRIPT_DIR, "WORKFLOW.md")


# ── the four agents ────────────────────────────────────────────────────

Agent = namedtuple("Agent", "key name folder charter role")

AGENTS = {
    "trend": Agent(
        "trend", "Trend & Market Intelligence",
        "TrendMarketIntelligenceAgent",
        "trend_market_intelligence_agent.md",
        "ACQUIRES bytes -- the only component allowed to open a socket"),
    "translator": Agent(
        "translator", "Kansei Translator",
        "KanseiTranslatorAgent",
        "kansei_translator_agent.md",
        "ADJUDICATES bytes -- owns the ontology and every judgement"),
    "visual": Agent(
        "visual", "Visual Design",
        "VisualDesignAgent",
        "visual_design_agent.md",
        "picture -> mesh -> the design parameters, as proportions"),
    "meshgen": Agent(
        "meshgen", "3D Mesh Generation",
        "3DMeshGenerationAgent",
        "mesh_generation_agent.md",
        "SYNTHESIS -- chosen words + one person's foot -> a printable spec"),
}


# ── the graph's nodes, and what each one runs ──────────────────────────
# `agents` and `skills` are parallel in intent but not in length: acquire_vet
# crosses the agent boundary within one node, which is exactly the hand-off the
# architecture is built around, so it names both sides.

Node = namedtuple("Node", "name kind agents skills calls spends summary")

NODES = [
    Node("plan", "control", (), (),
         "branch_spans() + committed_counts()",
         "nothing",
         "Reads the ontology and the committed image table, builds the queue."),

    Node("extend_word", "work", ("translator",),
         ("kansei-lookup-word", "kansei-score-placement",
          "kansei-mine-antonym", "kansei-build-new-root",
          "kansei-validate-structure", "kansei-commit"),
         "server.place() -> server.commit_placement()",
         "corpus rescan + LLM top-up",
         "Places a NOVEL word. One call runs six skills in sequence: interpret "
         "and look up, score against the roots, mine an antonym, build a root "
         "if nothing fits, validate R4-R9, commit. Ontology rows only -- images "
         "are left to acquire_vet, which owns that table."),

    Node("acquire_vet", "work", ("trend", "translator"),
         ("market-intel-target-search", "kansei-image-vetting"),
         "image_vetting.run(limit, start)  ->  acquire.search_round() / fetch_batch()",
         "Serper searches + vision calls",
         "THE AGENT BOUNDARY, inside one node: Trend acquires the bytes, "
         "Translator adjudicates them. The round loop stays on the Translator "
         "side because only it knows whether the path filled."),

    Node("measure", "work", ("translator",),
         ("kansei-image-vetting",),
         "sd_rank.rank(branch, commit=True)",
         "vision calls",
         "Comparative SD ranking across one whole branch. Produces the "
         "within-branch position; the absolute rater it replaced collapsed."),

    Node("extract_params", "work", ("visual",),
         ("mesh-parameter-extraction",),
         "extract_2d.extract(asset, client)",
         "vision calls (gpt-4o)",
         "OPT-IN (--extract). The design parameters per asset. Vision only -- "
         "no Meshy credits are spent on this path."),

    Node("advance", "control", (), (),
         "state['branches'][1:]",
         "nothing",
         "Pops the finished branch. The only place the queue moves."),

    Node("publish", "work", ("translator",),
         ("kansei-studio-ui",),
         "build_ui.main()",
         "nothing",
         "Rebuilds the page from committed data. INSIDE the loop: 3.2 s "
         "against a branch's 20-50 minutes, so the page never lags by more "
         "than one branch even if the sweep dies."),

    Node("report", "control", (), (),
         "reports/run_*.json",
         "nothing",
         "Writes every node event, with the owning agent and skill stamped on "
         "it, plus fill rates, timings and errors."),
]

NODE_BY_NAME = {n.name: n for n in NODES}


# ── every skill in the tree, and how it is reached ─────────────────────

Skill = namedtuple("Skill", "name agent reach nodes impl note")

SKILLS = [
    # ---- Kansei Translator -------------------------------------------
    Skill("kansei-lookup-word", "translator", "graph", ("extend_word",),
          "ui/server.py :: locate_in_ontology(), normalize_input()",
          "Entry point for every user word. Interprets before looking up, so "
          "'tech' resolves to 'technical' rather than being rejected."),
    Skill("kansei-score-placement", "translator", "graph", ("extend_word",),
          "ui/server.py :: _place(), rank_children(), balanced_score()",
          "Scores a lookup miss against the roots; escalates to Trend only if "
          "the cached corpus yields under 20 sentences."),
    Skill("kansei-mine-antonym", "translator", "graph", ("extend_word",),
          "ui/server.py :: mine_antonym()",
          "Names the axis for a new root. The opposite pole is RECORDED, not "
          "built -- a documented R5 exception."),
    Skill("kansei-build-new-root", "translator", "graph", ("extend_word",),
          "ui/server.py :: build_new_root(), gated_children(), llm_propose_children()",
          "A full 31-node branch from cached co-occurrence plus LLM top-up. "
          "Model-proposed words pass the same R6-R9 gates."),
    Skill("kansei-validate-structure", "translator", "graph", ("extend_word",),
          "ui/server.py :: revalidate()",
          "R4-R9 re-run across the WHOLE file on every commit, not just the "
          "inserted rows."),
    Skill("kansei-commit", "translator", "graph", ("extend_word",),
          "ui/server.py :: commit_placement(), api_commit()",
          "Backup, append, revalidate, roll back on any violation."),
    Skill("kansei-image-vetting", "translator", "graph",
          ("acquire_vet", "measure"),
          "KanseiTranslatorAgent/skills/kansei-image-vetting/scripts/image_vetting.py",
          "The five-rule gate plus the comparative ranker. The most heavily "
          "exercised skill in the system."),
    Skill("kansei-studio-ui", "translator", "graph", ("publish",),
          "ui/build_ui.py + ui/template.html",
          "Regenerates the standalone page from live data."),

    # ---- Trend & Market Intelligence ---------------------------------
    Skill("market-intel-target-search", "trend", "graph", ("acquire_vet",),
          "TrendMarketIntelligenceAgent/skills/market-intel-target-search/scripts/acquire.py",
          "THE acquisition implementation for the whole system. The other "
          "three Trend skills are specifications of parts of this file."),
    Skill("market-intel-tier0-native-search", "trend", "spec", (),
          "TrendMarketIntelligenceAgent/skills/market-intel-target-search/scripts/acquire.py :: tier0_sentences()",
          "Spec: each source's own search, tried first. No separate script."),
    Skill("market-intel-tier2-scoped-search", "trend", "spec", (),
          "TrendMarketIntelligenceAgent/skills/market-intel-target-search/scripts/acquire.py :: serper_search(), search_round()",
          "Spec: scoped external search, only when tier 0 yields under 5."),
    Skill("market-intel-fetch-extract", "trend", "spec", (),
          "TrendMarketIntelligenceAgent/skills/market-intel-target-search/scripts/acquire.py :: fetch(), fetch_batch()",
          "Spec: fetch, sentence-split, co-occurrence. Returns BYTES, not URLs."),

    # ---- Visual Design ------------------------------------------------
    Skill("mesh-parameter-extraction", "visual", "graph", ("extract_params",),
          "VisualDesignAgent/skills/mesh-parameter-extraction/scripts/extract_2d.py",
          "Reachable from the graph ONLY via --extract, and only its vision "
          "half. Its meshy_client.py sibling spends 30 credits per asset and "
          "stays click-driven (/api/mesh)."),

    # ---- 3D Mesh Generation -------------------------------------------
    Skill("mesh-design-spec", "meshgen", "ui", (),
          "3DMeshGenerationAgent/skills/mesh-design-spec/scripts/compose_design.py",
          "NOT IN THE GRAPH, on purpose. Costs an image generation plus 30 "
          "Meshy credits and needs a person to choose the words and whose foot "
          "the last is built for. Reached only by /api/design."),
]

SKILL_BY_NAME = {s.name: s for s in SKILLS}

REACH_LABEL = {
    "graph": "orchestrator node",
    "ui":    "interface click only",
    "spec":  "specification (implemented elsewhere)",
    "tool":  "command-line utility",
}


# ── the graph's shape, in one place ────────────────────────────────────

WORKFLOW = """\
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
                                    report ◄───────────────────┘\
"""

ROUTING = [
    ("START -> extend_word | plan", "mode == 'word'"),
    ("extend_word -> acquire_vet | report", "the placement committed a branch"),
    ("plan -> acquire_vet | report", "the queue is non-empty"),
    ("acquire_vet -> measure | advance", "no error AND images >= MIN_IMAGES_TO_RANK (2)"),
    ("measure -> extract_params | advance", "the --extract flag"),
    ("extract_params -> advance", "unconditional"),
    ("advance -> publish", "unconditional"),
    ("publish -> acquire_vet | report", "branches remain in the queue"),
    ("report -> END", "unconditional"),
]


# ── lookups the graph itself uses at runtime ───────────────────────────

def owner(node_name):
    """('Trend & Market Intelligence -> Kansei Translator',
        'market-intel-target-search -> kansei-image-vetting') for a node.

    Returns ('orchestrator', '') for the control nodes, which belong to no
    agent -- they sequence, they do not do the work.
    """
    n = NODE_BY_NAME.get(node_name)
    if n is None or not n.agents:
        return ("orchestrator", "")
    return (" -> ".join(AGENTS[a].name for a in n.agents),
            " -> ".join(n.skills))


def owner_label(node_name):
    """One line naming who owns a node, for the console during a run."""
    who, what = owner(node_name)
    return f"[{who}" + (f" · {what}]" if what else "]")


def stamp(event):
    """Add `agent` and `skill` to a node event, so run_*.json records which
    agent and which skill produced every line of the report."""
    node = event.get("node")
    if node in NODE_BY_NAME:
        who, what = owner(node)
        event = dict(event)
        event["agent"] = who
        if what:
            event["skill"] = what
    return event


# ── verification ───────────────────────────────────────────────────────

def _graph_nodes():
    """Node names as they appear in graph.py, read from the source.

    Parsed rather than imported: importing graph.py pulls in langgraph and the
    whole agent stack, and this check must stay free and runnable anywhere.
    """
    with open(GRAPH_PY, encoding="utf-8") as f:
        return set(re.findall(r'g\.add_node\(\s*"([a-z_]+)"', f.read()))


def _disk_skills():
    """{skill name: agent key} for every SKILL.md actually in the tree."""
    found = {}
    for key, ag in AGENTS.items():
        base = os.path.join(ROOT_DIR, ag.folder, "skills")
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if os.path.exists(os.path.join(base, name, "SKILL.md")):
                found[name] = key
    return found


def verify(quiet=False):
    """Check the map against the tree. Returns a list of problems."""
    bad = []

    def check(ok, msg):
        if not ok:
            bad.append(msg)

    # 1. the agents themselves
    for key, ag in AGENTS.items():
        folder = os.path.join(ROOT_DIR, ag.folder)
        check(os.path.isdir(folder), f"agent folder missing: {ag.folder}")
        check(os.path.exists(os.path.join(folder, ag.charter)),
              f"charter missing: {ag.folder}/{ag.charter}")

    # 2. declared skills exist on disk, and their implementations do too
    disk = _disk_skills()
    for s in SKILLS:
        ag = AGENTS[s.agent]
        d = os.path.join(ROOT_DIR, ag.folder, "skills", s.name)
        check(os.path.exists(os.path.join(d, "SKILL.md")),
              f"declared skill has no SKILL.md: {ag.folder}/skills/{s.name}")
        check(disk.get(s.name) == s.agent,
              f"skill {s.name!r} is declared under {ag.name} but found under "
              f"{AGENTS[disk[s.name]].name if s.name in disk else 'nowhere'}")
        # the implementation path, when it names a file rather than functions
        path = s.impl.split(" ::")[0].split(" +")[0].strip()
        if path.endswith(".py") or path.endswith(".html"):
            check(os.path.exists(os.path.join(ROOT_DIR, path)),
                  f"{s.name}: implementation not found: {path}")

    # 3. no skill in the tree is undeclared -- a new skill nobody wired up
    for name, key in disk.items():
        check(name in SKILL_BY_NAME,
              f"skill on disk but NOT DECLARED in skill_map: "
              f"{AGENTS[key].folder}/skills/{name}")

    # 4. the node list matches graph.py in both directions
    declared, actual = {n.name for n in NODES}, _graph_nodes()
    for n in sorted(declared - actual):
        check(False, f"node {n!r} declared here but not in graph.py")
    for n in sorted(actual - declared):
        check(False, f"node {n!r} in graph.py but not declared here")

    # 5. nodes and skills agree about each other
    for n in NODES:
        for a in n.agents:
            check(a in AGENTS, f"node {n.name!r}: unknown agent {a!r}")
        for sk in n.skills:
            s = SKILL_BY_NAME.get(sk)
            check(s is not None, f"node {n.name!r}: unknown skill {sk!r}")
            if s:
                check(s.agent in n.agents,
                      f"node {n.name!r} runs {sk!r}, which belongs to "
                      f"{AGENTS[s.agent].name} -- not among the node's agents")
                check(n.name in s.nodes,
                      f"node {n.name!r} runs {sk!r}, but that skill does not "
                      f"name the node back")
        check(bool(n.agents) == (n.kind == "work"),
              f"node {n.name!r}: kind={n.kind} but agents={n.agents}")

    # 6. reach and nodes are consistent
    for s in SKILLS:
        if s.reach == "graph":
            check(bool(s.nodes), f"{s.name}: reach=graph but names no node")
            for nm in s.nodes:
                check(nm in NODE_BY_NAME, f"{s.name}: unknown node {nm!r}")
        else:
            check(not s.nodes,
                  f"{s.name}: reach={s.reach} but names nodes {s.nodes}")

    if not quiet:
        print(f"agents {len(AGENTS)} | nodes {len(NODES)} | skills {len(SKILLS)}"
              f" | SKILL.md on disk {len(disk)}")
        print("ALL PASS" if not bad else f"{len(bad)} PROBLEM(S):")
        for b in bad:
            print("  " + b)
    return bad


# ── rendering ──────────────────────────────────────────────────────────

def render_nodes():
    out = ["NODE            OWNER                                    SKILL",
           "─" * 100]
    for n in NODES:
        who, what = owner(n.name)
        out.append(f"{n.name:15} {who:40} {what or '—'}")
        out.append(f"{'':15} calls: {n.calls}")
        out.append(f"{'':15} spends: {n.spends}")
    return "\n".join(out)


def render_skills():
    out = []
    for key, ag in AGENTS.items():
        mine = [s for s in SKILLS if s.agent == key]
        out.append(f"\n{ag.name}  ({ag.folder})")
        out.append(f"  {ag.role}")
        for s in mine:
            where = ", ".join(s.nodes) if s.nodes else REACH_LABEL[s.reach]
            flag = {"graph": "✓", "ui": "▲", "spec": "·", "tool": "·"}[s.reach]
            out.append(f"    {flag} {s.name:34} {s.reach:6} {where}")
    out.append("\n  ✓ runs in an unattended sweep   "
               "▲ interface click only   · no separate code path")
    return "\n".join(out)


def render():
    return (f"KANSEI ENGINE — GRAPH / AGENT / SKILL WIRING\n{'=' * 100}\n\n"
            f"{WORKFLOW}\n\n{'─' * 100}\nNODES\n{'─' * 100}\n"
            f"{render_nodes()}\n\n{'─' * 100}\nROUTING\n{'─' * 100}\n"
            + "\n".join(f"  {e:44} when {w}" for e, w in ROUTING)
            + f"\n\n{'─' * 100}\nSKILLS BY AGENT\n{'─' * 100}"
            + render_skills())


def write_doc(path=WORKFLOW_MD):
    """Generate WORKFLOW.md so the one description of the graph is the one the
    code checks, not a second copy someone has to remember to update."""
    L = ["# Workflow — the graph, its agents, and their skills", "",
         "<!-- GENERATED by orchestrator/skill_map.py --doc. Do not edit by",
         "     hand: edit skill_map.py, which is verified against the tree. -->",
         "", "```", WORKFLOW, "```", "",
         "## Nodes", "",
         "| Node | Kind | Agent | Skill | Calls | Spends |",
         "|---|---|---|---|---|---|"]
    for n in NODES:
        who, what = owner(n.name)
        L.append(f"| `{n.name}` | {n.kind} | {who} | "
                 f"{', '.join(f'`{s}`' for s in n.skills) or '—'} | "
                 f"`{n.calls}` | {n.spends} |")
    L += ["", "### What each node is for", ""]
    for n in NODES:
        L.append(f"**`{n.name}`** — {n.summary}")
        L.append("")
    L += ["## Routing", "",
          "Every decision is a threshold on a number the previous node "
          "measured. No model decides the flow.", "",
          "| Edge | Taken when |", "|---|---|"]
    L += [f"| `{e}` | {w} |" for e, w in ROUTING]
    L += ["", "## Skills by agent", "",
          "`graph` = runs in an unattended sweep · "
          "`ui` = interface click only · "
          "`spec` = specification, implemented inside another skill's script",
          ""]
    for key, ag in AGENTS.items():
        L += [f"### {ag.name}", "", f"*{ag.role}*", "",
              f"Folder: `{ag.folder}/` · Charter: `{ag.charter}`", "",
              "| Skill | Reach | Runs at | Implementation |",
              "|---|---|---|---|"]
        for s in (x for x in SKILLS if x.agent == key):
            where = ", ".join(f"`{n}`" for n in s.nodes) or REACH_LABEL[s.reach]
            L.append(f"| `{s.name}` | {s.reach} | {where} | `{s.impl}` |")
        L.append("")
        for s in (x for x in SKILLS if x.agent == key):
            L.append(f"- **`{s.name}`** — {s.note}")
        L.append("")
    L += ["## Coverage", "",
          "What a sweep does and does not reach:", ""]
    by_reach = {}
    for s in SKILLS:
        by_reach.setdefault(s.reach, []).append(s)
    for reach in ("graph", "ui", "spec", "tool"):
        if reach not in by_reach:
            continue
        L.append(f"- **{REACH_LABEL[reach]}** ({len(by_reach[reach])}): "
                 + ", ".join(f"`{s.name}`" for s in by_reach[reach]))
    L += ["",
          "The **3D Mesh Generation agent has no node at all**, and the Visual "
          "Design agent is reachable only behind `--extract`. That is "
          "deliberate: both spend Meshy credits per asset and need a person to "
          "choose which shoe is worth reconstructing and whose foot the last is "
          "built for. An unattended sweep must not be able to spend credits by "
          "itself.", "",
          "Verify this file against the tree at any time, for free:", "",
          "```bash", "python orchestrator/skill_map.py --verify", "```", ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    return path


if __name__ == "__main__":
    # The diagram is drawn with box characters, and a Windows console (or a
    # redirect to a file) defaults to cp950 here, which cannot encode them.
    # Reconfigure rather than degrade the diagram to ASCII: the terminal is
    # the place this is read.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):        # very old Python, or a pipe
        pass
    if "--verify" in sys.argv:
        sys.exit(1 if verify() else 0)
    if "--doc" in sys.argv:
        print("wrote " + write_doc())
        sys.exit(0)
    print(render())
