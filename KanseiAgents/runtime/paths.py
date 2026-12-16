"""
Every location in the project, defined once.

Agents keep code; `data/` keeps everything the pipeline reads or writes. Any
module reaches this file with the same four lines (walk up to `.kansei_root`,
add `runtime/` to sys.path, `import paths as P`). Importing it also puts every
agent folder on sys.path, so cross-agent imports are plain `import acquire`.
"""
import glob
import os
import shutil
import sys

RUNTIME = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(RUNTIME)                       # KanseiAgents/
REPO = os.path.dirname(ROOT)                          # the git checkout
ENV_DIR = ROOT                                        # .env lives here

# ── external files and programs ────────────────────────────────────────
LAST_OBJ = os.path.join(REPO, "shoe-last-template.obj")   # Git LFS, 121 MB


def _env_file(name):
    try:
        with open(os.path.join(ENV_DIR, ".env"), encoding="utf-8") as f:
            for line in f:
                k, _, v = line.strip().partition("=")
                if k.strip() == name and v.strip():
                    return v.strip().strip('"')
    except OSError:
        pass
    return None


def find_blender():
    """blender.exe: BLENDER_EXE (environment, then .env), then PATH, then the
    usual install folders. Never hard-code it in a script."""
    for name in ("BLENDER_EXE", "KE_BLENDER"):
        v = os.environ.get(name) or _env_file(name)
        if v:
            return v
    exe = shutil.which("blender")
    if exe:
        return exe
    for c in sorted(glob.glob(r"C:\Program Files\Blender Foundation\*\blender.exe"),
                    reverse=True) + [r"D:\Blender\blender.exe"]:
        if os.path.exists(c):
            return c
    return "blender"


BLENDER = find_blender()

# ── agents (code) ──────────────────────────────────────────────────────
AGENTS = os.path.join(ROOT, "agents")
LEAD = os.path.join(AGENTS, "lead")
TREND = os.path.join(AGENTS, "trend")
TRANSLATOR = os.path.join(AGENTS, "translator")
VISUAL = os.path.join(AGENTS, "visual")
MESH = os.path.join(AGENTS, "mesh")
UI = os.path.join(ROOT, "ui")

# ── data ───────────────────────────────────────────────────────────────
DATA = os.path.join(ROOT, "data")

ONTOLOGY_DIR = os.path.join(DATA, "ontology")
L1_CSV = os.path.join(ONTOLOGY_DIR, "kansei_L1_final.csv")
ONTOLOGY_CSV = os.path.join(ONTOLOGY_DIR, "kansei_final_ontology.csv")
FREQUENCY_CSV = os.path.join(ONTOLOGY_DIR, "kansei_final_frequency.csv")
RELEVANCE_CSV = os.path.join(ONTOLOGY_DIR, "kansei_final_relevance.csv")
ADJECTIVES_CSV = os.path.join(ONTOLOGY_DIR, "kansei_adjectives_discovered.csv")

IMAGES_DIR = os.path.join(DATA, "images")
IMAGES_TSV = os.path.join(IMAGES_DIR, "kansei_target_images.tsv")
COVERAGE_CSV = os.path.join(IMAGES_DIR, "kansei_image_coverage.csv")
EXCLUSIONS = os.path.join(IMAGES_DIR, "kansei_image_exclusions.txt")
REJECT_LOG = os.path.join(IMAGES_DIR, "kansei_target_search_rejects.jsonl")
FAILED_LOG = os.path.join(IMAGES_DIR, "kansei_target_search_failed.jsonl")
ASSETS = os.path.join(IMAGES_DIR, "assets")           # pruned, Meshy-ready PNGs

CORPUS = os.path.join(DATA, "corpus")                 # cached review pages (HTML)
POLL = os.path.join(DATA, "poll")                     # one folder per root: the shared
                                                      # poll set, its history, readings

CACHE = os.path.join(DATA, "cache")                   # paid-for API results
CACHE_SERPER = os.path.join(CACHE, "serper")
CACHE_VLM = os.path.join(CACHE, "vlm")
CACHE_SD = os.path.join(CACHE, "sd")
CACHE_ANCHOR = os.path.join(CACHE, "anchor")
CACHE_2D = os.path.join(CACHE, "extract_2d")
RULES = os.path.join(CACHE, "rules")                  # R4/R5/R7/R8 judgements

GENERATED = os.path.join(DATA, "generated")
DESIGNS = os.path.join(GENERATED, "designs")          # design images + index
MESHES = os.path.join(GENERATED, "meshes")
OVERLAYS = os.path.join(GENERATED, "overlays")

# ── agents at run time (machine-local, not in git) ─────────────────────
SESSIONS = os.path.join(DATA, "sessions")             # <sid>.json state, <sid>.events.jsonl
JOBS = os.path.join(SESSIONS, "jobs")                 # background work an agent started
REPORTS = os.path.join(SESSIONS, "reports")           # what an agent reports to the Lead
AGENT_RUNS = os.path.join(DATA, "agent_runs")         # every agent run's full transcript
APPROVALS = os.path.join(DATA, "approvals.jsonl")     # what the agents asked the admin

for _d in (LEAD, TREND, TRANSLATOR, VISUAL, MESH, RUNTIME):
    if _d not in sys.path:
        sys.path.insert(0, _d)
