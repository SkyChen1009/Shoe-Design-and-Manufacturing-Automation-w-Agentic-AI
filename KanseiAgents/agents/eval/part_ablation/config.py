"""Part ablation: every fixed choice in one place (doc/eval/part_ablation_spec.md).

Runs in .venv-eval (setup_eval.ps1); locations come from runtime/paths.py so
nothing here hard-codes a drive.
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "runtime"))
import paths as P  # noqa: E402

REPO = P.REPO
CACHE = os.path.join(REPO, ".cache_eval")              # weights, PerSAM, env.json
RESULTS = os.path.join(REPO, "results", "part_ablation")


def _env():
    try:
        with open(os.path.join(CACHE, "env.json"), encoding="utf-8-sig") as f:
            return json.load(f)
    except OSError:
        return {}


# Blender: KE_BLENDER / BLENDER_EXE, then env.json, then runtime/paths.py
BLENDER = (os.environ.get("KE_BLENDER") or os.environ.get("BLENDER_EXE")
           or _env().get("blender") or P.BLENDER)
PERSAM = _env().get("persam") or os.path.join(CACHE, "third_party", "Personalize-SAM")
WEIGHTS = os.path.join(CACHE, "weights")
HF = os.path.join(CACHE, "hf")

# ── data (spec §2) ─────────────────────────────────────────────────────
DESIGNS = {
    "design_retro_colorful_20261105-233348": ("retro", "colorful"),   # pilot (round 4: CLIP reads retro in all 3 images)
    "design_minimal_streamlined_20261208-181344": ("minimal", "streamlined"),   # round 4: generated in the UI (no eyelet)
    "design_sporty_modern_20261106-145218": ("sporty", "modern"),
}
PILOT = "design_retro_colorful_20261105-233348"
PARTS = ("upper", "vamp", "toe_box", "counter", "eyelet", "sole")   # agents/mesh/parts.py
ROOTS = ("classic", "fashionable", "minimal", "sporty", "retro")    # agents/translator/ontology.py


def design_png(d):
    return os.path.join(P.DESIGNS, d + ".png")


def pruned_png(d):
    return os.path.join(P.DESIGNS, d + ".pruned.png")


def part_png(d, part):
    return os.path.join(P.DESIGNS, "parts", d, part + ".png")


def mesh_glb(d):
    """Meshy's own output; never the .cavity_* / .align / .scaled versions."""
    return os.path.join(P.MESHES, d + ".glb")


def out_dir(d, *sub):
    p = os.path.join(RESULTS, d, *sub)
    os.makedirs(p, exist_ok=True)
    return p


# ── S1 rendering (spec §4) ─────────────────────────────────────────────
RES = 1024
SEARCH_RES = 256              # silhouette search resolution
YAW_COARSE = 2.0              # degrees, full turn
YAW_FINE = 0.5                # degrees, +-YAW_COARSE around the best
ELEV_34 = math.degrees(math.atan(0.36))   # ~19.8 deg, as render_views.py
AZ_34 = 45.0                  # front-lateral three-quarter
IOU_STOP = 0.85               # below this the alignment goes to Sky (CP3)
BG_WHITE = 246                # a design-image pixel this bright in every channel,
                              # connected to the border, is background

# ── S2 masks ───────────────────────────────────────────────────────────
PART_WHITE = 240              # part sheets: the piece is the non-white foreground

SEED = 20261207
