"""
Per-path target image search: one Serper.dev image query per ontology row,
filtered so that ONLY real, three-quarter-view product photos survive, and
NO image is ever attached to more than one ontology node.

Query template: "{L3} {L2} {L1} sneaker" -- most specific word first, root
kansei axis last, so the search engine sees the full descriptive chain.

Three rules enforced (per user correction, 2026-07-23 -- the first version
of this script violated all three):
  1. GLOBAL UNIQUENESS: an image URL already attached to one (L1,L2,L3)
     node can never be attached to another node. Enforced with a global
     `used_images` set seeded from any existing output (resume-safe) and
     grown in-memory during the run, checked BEFORE any candidate is
     downloaded or classified (cheapest check first).
  2. REACHABILITY: every candidate is actually downloaded with browser-like
     headers before being trusted. 403/404/timeout/non-image responses are
     dropped, never persisted. (The corpus-crawl side of this pipeline
     already does this via fetcher.py; this script previously skipped it.)
  3. VIEW + AUTHENTICITY: a single vision-model call per surviving
     candidate answers two questions on the ACTUAL PIXELS -- is this a
     photo of a real physical shoe (not a diagram/screenshot/lifestyle
     scene/icon/multi-shoe collage), AND is the camera angle three-quarter
     / isometric (toe + side + top of the upper visible together, not a
     pure lateral/top/bottom/front/back shot). Both must be true to keep.

Uses OpenAI's vision API (gpt-4o-mini) rather than Gemini: an earlier pass
at this exact isometric-view check (audit_images.py, see kansei_images_
audit_log.jsonl) hit 429 RESOURCE_EXHAUSTED on the Gemini free tier across
two stratified samples (33 and 158 images, 0% success both times) -- that
quota problem is why this script uses a different provider.

AGENT BOUNDARY (2026-08-04). This module ADJUDICATES; it never fetches.
Acquisition -- query construction, the domain blocklist, Serper, downloads --
moved to the Trend & Market Intelligence agent's `acquire` module and is
imported across the boundary. The caches split the same way:

  market-intel-target-search/cache_serper/  -- raw search results (THEIRS)
  kansei-image-vetting/cache_vlm/           -- vetting verdicts   (OURS)
  kansei-image-vetting/cache_sd/            -- path scores        (OURS)
  kansei-image-vetting/assets/              -- pruned PNGs        (OURS)

The rule is enforced by `selftest.py`: no module under KanseiTranslatorAgent/
may directly import a networking library (requests / urllib) or the crawler's
`fetcher`.

A FOURTH rule was added 2026-07-24 after user spot-check found visual
duplicates surviving rule 1 -- the same physical photo re-hosted at a
different URL (resized, re-cropped, different CDN/retailer mirror) has a
different URL string, so exact-URL dedup misses it entirely:
  4. VISUAL UNIQUENESS: every accepted image gets a perceptual hash
     (`imagehash.phash`, 64-bit, robust to resize/recompress/minor crop).
     A candidate is rejected if its hash is within PHASH_THRESHOLD Hamming
     distance of ANY previously accepted image's hash, regardless of URL.
     This is checked sequentially against a global, ever-growing hash list
     -- it cannot be pre-cached per-URL like the VLM check, since whether
     an image is "new" depends on everything accepted before it in this
     run. Note this catches re-hosted copies of the SAME photo; it does
     NOT catch a genuinely different photo (different angle/lighting) of
     the same physical shoe model -- that would need product-identity
     matching, which is out of scope here.

PIPELINE v2 (2026-08-03) -- driven by a measured 5-path trace, not estimate.
The trace attached 0 of 5 paths across 33 vision calls. Three changes, each
lifting a different ceiling (see reference/pipeline_changes_v2.md):

  2. VIEW IS NOW GRADED, NOT BOOLEAN. ~14 of 21 candidates died on the
     three-quarter check -- the single largest filter. `view_quality` in
     {full, near, lateral, other}, recorded on every row.

     v2.1 tightened this to `full` only, because `near` turned out to be the
     model's default answer (65 of 101, against 1 for `full`).

     v2.2 RELAXED IT AGAIN, and this time on downstream evidence rather than
     on argument. The three-quarter requirement existed because a side view
     was believed to give Meshy too little depth. The user has since
     reconstructed exactly these cases in Meshy successfully -- it denoises
     and infers the missing depth. An upstream rule whose whole justification
     was a downstream failure must yield once the downstream stops failing.
     `full`, `near` and `lateral` are all accepted; `view_rank` keeps `full`
     preferred for exemplar ranking. Only `other` (top-down, outsole, head-on,
     heel-on) is rejected -- those show no side profile, and the profile is
     the silhouette that gets mirrored to make the opposite shoe.

     What replaced the angle as the gate is what actually governs the
     reconstruction: `structure_clear` (whole shoe, in frame, in focus,
     outline/sole/upper each legible) and `background_clean`.

  3. SUPPLY, NOT STRICTNESS, IS THE REAL LIMIT.
     a. FETCH_N 10 -> 20. Serper bills per QUERY, not per result, so this
        doubles the candidate pool at zero extra search cost; only the
        survivors of rules 1-2 ever cost a vision call.
     b. DOMAIN_BLOCKLIST -- hosts that never return a usable image (403 or
        text/html) are skipped BEFORE the download that would fail.
     c. Cross-query re-search finally consumes MAX_ATTACH_ROUNDS = 5. When
        every candidate of one query fails, the query is varied and retried.
        Later rounds deliberately drop specificity, so `Attach_Round` is
        recorded on the row: a round-4 image confirms fewer words BY
        CONSTRUCTION and must rank below a round-1 image for the same node.

OPERATIONAL NOTE: changing VLM_PROMPT does NOT invalidate cache_vlm -- stale
entries are served as if current. ARCHIVE cache_vlm whenever the prompt gains
or loses a field (cache_vlm_v1_2field/ and cache_vlm_v2_boolview/ are two such
archives).
"""
import os
import re
import sys
import csv
import json
import time
import contextlib
import base64
import hashlib
import imagehash
from io import BytesIO
from PIL import Image
from concurrent.futures import ThreadPoolExecutor
from prune import prune
from sd_score import (score_words, measure_axis, leaf_evidence,
                      MAX_ATTACH_ROUNDS)

# Layout: KanseiAgents/KanseiTranslatorAgent/skills/kansei-image-vetting/scripts/
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)                    # this skill's own folder
AGENT_DIR = os.path.dirname(os.path.dirname(SKILL_DIR))    # KanseiTranslatorAgent/

# Shared data root: walk up to the `.kansei_root` marker, so this file does not
# care how deeply its agent folder nests it.
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p

# ── THE AGENT BOUNDARY ─────────────────────────────────────────────────
# This module ADJUDICATES; it never fetches. Every network operation lives in
# the Trend & Market Intelligence agent's `acquire` module, which is imported
# here across the boundary rather than reimplemented. The search this file
# drives is real, and it happens over there: see
# TrendMarketIntelligenceAgent/skills/market-intel-target-search/.
#
# `selftest.py` enforces the rule by grep: no module anywhere under
# KanseiTranslatorAgent/ may directly import a networking library or the
# crawler's `fetcher`. If you find yourself needing one of those here, the code
# belongs on the other side of this import.
_TREND_SCRIPTS = os.path.join(ROOT_DIR, "TrendMarketIntelligenceAgent",
                              "skills", "market-intel-target-search", "scripts")
if _TREND_SCRIPTS not in sys.path:
    sys.path.insert(0, _TREND_SCRIPTS)
import acquire  # noqa: E402  -- the Trend agent's acquisition service
CACHE_VLM = os.path.join(SKILL_DIR, "cache_vlm")
ASSETS = os.path.join(SKILL_DIR, "assets")       # pruned, Meshy-ready PNGs
os.makedirs(CACHE_VLM, exist_ok=True)
os.makedirs(ASSETS, exist_ok=True)

ONTOLOGY_CSV = os.path.join(ROOT_DIR, "kansei_final_ontology.csv")
OUT_TSV = os.path.join(ROOT_DIR, "kansei_target_images.tsv")

# URLs banned from ever being attached again, one per line, `#` for comments.
# Rule 1 (global uniqueness) seeds `used_images` from the committed TSV, so
# DELETING a row to force a refetch also frees its URL — and the same rejected
# image is usually still the top search hit, so it gets re-attached immediately.
# This file is what makes "refetch this path" actually mean something.
EXCLUSIONS = os.path.join(ROOT_DIR, "kansei_image_exclusions.txt")
REJECT_LOG = os.path.join(ROOT_DIR, "kansei_target_search_rejects.jsonl")
FAILED_LOG = os.path.join(ROOT_DIR, "kansei_target_search_failed.jsonl")

# ── one writer at a time ───────────────────────────────────────────────
# The table is APPENDED by `run()` and REWRITTEN whole by `sd_rank.rank()`,
# neither of which used to check whether anyone else was doing the same thing.
# On 2026-08-26 two sweeps ran at once and both filled `soft`, `hard`, `firm`
# and `cushioned`: each loaded `used_images` before the other had written
# anything, so the global-uniqueness rule could not see the other's rows and
# 92 paths were committed twice, interleaved. `run()` reported "filled 24" and
# the very next node read 48 images -- silent, and it corrupted the branch that
# the ranker then measured.
#
# A PID lockfile, not a flock: this has to hold across Windows and POSIX, and
# it has to survive the case that actually happens here -- a sweep killed with
# its lock still on disk. A lock whose PID is gone is stale and gets taken over,
# so a crash does not require the user to delete a file by hand.
LOCK_PATH = os.path.join(ROOT_DIR, ".kansei_images.lock")


def _owner_id():
    """Who 'this process' is, for the purpose of checking a PID.

    A PID only means something inside the namespace that issued it. Docker
    changed that from a technicality into a live hazard: the compose file
    bind-mounts the project, so a container and the host write the SAME lock
    file while keeping SEPARATE PID namespaces. Without this, a container
    looking at a lock held by host PID 72820 finds no such process, calls the
    lock stale, takes it over -- and the double-write this lock exists to
    prevent is back, now across the mount.

    The hostname is the discriminator: Docker gives each container the container
    id as its hostname, so host != container and container != container, while
    two processes in the same place agree.
    """
    import socket
    return f"{os.name}:{socket.gethostname()}"


def _pid_alive(pid):
    """True if `pid` is a live process. False also when we cannot tell."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return False
        ctypes.windll.kernel32.CloseHandle(h)
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True          # exists, owned by someone else
    return True


@contextlib.contextmanager
def image_table_lock(what="write"):
    """Refuse to start rather than silently double-write the image table."""
    me = _owner_id()
    while True:
        try:
            fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()}\n{what}\n{time.time()}\n{me}\n".encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                parts = open(LOCK_PATH, encoding="utf-8").read().split("\n")
                held = int(parts[0])
                held_what = parts[1] if len(parts) > 1 else "?"
                # Locks written before the owner field existed have none; treat
                # that as "not mine", which is the safe reading.
                held_by = parts[3] if len(parts) > 3 and parts[3].strip() else ""
            except Exception:
                held, held_what, held_by = -1, "?", ""

            if held_by != me:
                # Cannot check liveness across a PID namespace, and guessing
                # wrong corrupts the table. Refuse, and say how to clear it.
                raise RuntimeError(
                    f"{os.path.basename(OUT_TSV)} is locked by PID {held} "
                    f"({held_what}) belonging to {held_by or 'an unknown owner'}, "
                    f"and this process is {me}. A PID from another machine or "
                    f"container cannot be checked from here, so the lock is left "
                    f"alone rather than risk two writers. If you are certain "
                    f"nothing is running, delete {LOCK_PATH} by hand.")
            if _pid_alive(held):
                raise RuntimeError(
                    f"{os.path.basename(OUT_TSV)} is locked by PID {held} "
                    f"({held_what}), which is still running. Two writers "
                    f"double-commit paths without either noticing -- wait for "
                    f"it, or stop it first. (lock: {LOCK_PATH})")
            print(f"  stale lock from dead PID {held}, taking it over")
            os.unlink(LOCK_PATH)
    try:
        yield
    finally:
        try:
            os.unlink(LOCK_PATH)
        except FileNotFoundError:
            pass

# Acquisition settings now live with the acquirer. Re-exported by name so the
# rest of this module (and the trace) read one source of truth.
FETCH_N = acquire.FETCH_N
TARGET_PER_PATH = 1   # images to keep per ontology node, once validated
MAX_GATE_ERRORS = 5   # consecutive word-gate infrastructure failures before the
                      # run gives up. Not 1: one malformed response or dropped
                      # connection is ordinary and the next candidate works. Not
                      # 100: a dead API would then burn a Serper search on every
                      # path in the ontology to produce nothing at all.

VLM_MODEL = "gpt-4o-mini"
MIN_CONFIDENCE = 0.6
VET_WORKERS = 8  # parallel VLM calls per batch (I/O-bound, big wall-clock win).
MIN_POOL = 3     # gate-passing candidates to accumulate BEFORE choosing between
                 # them. Set 2026-08-21 after a measured A/B: comparing within a
                 # single chunk of 8 produced `Chunk_Considered = 1` on all five
                 # test paths and zero rejections for losing the comparison --
                 # roughly one candidate in eight clears the W gate, so a chunk
                 # rarely holds two. The pool now spans chunks. Raising this
                 # buys a better choice and costs W calls in direct proportion;
                 # 1 restores the old first-acceptable-wins behaviour exactly.
                 # Also the batch size asked of the acquirer, so a path that
                 # fills on candidate 1 never pays to download all 20.
PHASH_THRESHOLD = 6  # max Hamming distance (of 64 bits) to count as "same image"

VLM_SUPPORTED_MIME = {"image/png", "image/jpeg", "image/jpg", "image/gif", "image/webp"}

# VIEW, v2.2 -- RELAXED on downstream evidence.
#
# v1/v2 rejected `lateral` on the argument that a pure side view carries no
# depth, so a mesh built from one would have wrong proportions. That argument is
# now SUPERSEDED: the user has reconstructed these cases successfully in Meshy,
# which denoises and infers the missing depth. An upstream rule justified by a
# downstream failure has to yield when the downstream stops failing.
#
# So the gate moves off the CAMERA ANGLE and onto what actually governs a good
# reconstruction: is the structure legible, and is the background clean. View is
# still recorded, because `full` remains PREFERABLE for exemplar ranking -- it is
# simply no longer a requirement.
#
# `other` (pure top-down, outsole, head-on, heel-on) stays rejected: those show
# no side profile at all, and the profile is the silhouette being mirrored to
# make the opposite shoe. Flip this one tuple if that turns out to be wrong too.
VIEW_ACCEPT = ("full", "near", "lateral")
VIEW_ALL = ("full", "near", "lateral", "other")
VIEW_RANK = {"full": 0, "near": 1, "lateral": 2, "other": 3}  # lower = preferred

# v2.1: a multi-shoe frame is TRIMMED to its dominant shoe rather than rejected
# (see prune.py). Retail photos of a PAIR were the second-largest filter and are
# the best imagery in the corpus -- two complete, unoccluded shoes on white.
TRIM_MULTI = True

# v2.3: THE COUNT NO LONGER GATES (user decision, 2026-08-03).
#
# `shoe_count` is still asked for, still recorded on every row, and still drives
# trimming -- it simply cannot reject a candidate any more. Two measurements led
# here: 7 of 8 retail pairs are a single fused silhouette under Layer A, so the
# count was rejecting the largest pool of clean studio imagery in the corpus;
# and the count itself is the one V answer observed to be factually wrong (a
# pair staged one-behind-the-other came back as 1).
#
# Honest consequence: an asset containing two fused shoes reconstructs as a
# two-shoe object, so its PROPORTIONS describe that object and not a shoe. This
# is why `Shoe_Count` stays on the row -- the scored set can still be filtered to
# `Shoe_Count == 1` later without re-running anything.
SINGLE_SHOE_REQUIRED = False
MAX_SHOE_COUNT = 4   # only consulted when SINGLE_SHOE_REQUIRED is True

# TSV schema. Rows are appended across runs, so a change here triggers the
# one-time migration in ensure_schema() rather than silently writing rows that
# no longer line up with the header.
OUT_FIELDS = [
    "L1", "L2", "L3", "Query", "Image_URL", "Title", "Source", "Confidence",
    "Phash", "Asset", "SD_Score", "SD_Confidence", "Words_Shown", "Words_NA",
    "Intensities",
    # ── v2 ────────────────────────────────────────────────────────────────
    "Words_Unconfirmed",  # words the photo did NOT confirm -> out of the scored set
    "Gate_Margin",        # n_confirmed / n_determinable
    "View_Quality",       # full | near
    "Attach_Round",       # 1..5; higher = a less specific query found it
    # ── v2.1 ──────────────────────────────────────────────────────────────
    "Shoe_Count",         # shoes counted in the ORIGINAL frame
    "Trimmed",            # 1 = asset was cropped out of a multi-shoe frame
    # ── v2.3 ──────────────────────────────────────────────────────────────
    "Fused",              # 1 = >1 shoe counted but they form ONE silhouette, so
                          # the asset shows them together. Kept, not rejected --
                          # filter on this to recover a strict single-shoe set
    # ── v2.4 ──────────────────────────────────────────────────────────────
    "SD_Evidence",        # the form features the SD rater actually read. The
                          # mesh step consumes SD_Score as its kansei value, so
                          # the reason behind the number has to travel with it
                          # -- a score with no stated evidence cannot be audited
    "SD_Spread",          # max-min across rater instances = MODEL noise
    # ── v3 (2026-08-19) ───────────────────────────────────────────────────
    "Chunk_Considered",   # gate-passing candidates this row was chosen FROM.
                          # 1 means there was no choice to make, so a run where
                          # this column is all 1s has silently reverted to the
                          # old first-acceptable-wins behaviour
    "Leaf_Evidence",      # the winning ranking key: [n_confirmed, L3, L2, L1]
                          # intensity. Makes the choice auditable after the fact
                          # -- without it, "why this photo" is unanswerable
    # ── v4 (2026-08-21): the comparative measurement ──────────────────────
    "SD_Rank",            # position on its OWN branch, 1 = most `neg` pole.
    "SD_Percentile",      # 0..1 within the branch. THIS is the graded value for
                          # a feature->kansei fit. `SD_Score` stays for the
                          # record but is a constant +2 on every row measured by
                          # the absolute rater, so it can carry no regression.
                          # Ordinal and WITHIN-BRANCH: comparable down a branch,
                          # never across two branches
]

VLM_PROMPT = """You are vetting a candidate image for a footwear design ontology.
Answer about the ACTUAL PIXELS. Count and describe what is there; do not assume
the image is a clean product photo just because it was returned by a search.

1. COUNT: how many separate shoes are visible in the frame? Answer with an
   INTEGER. A pair shown as two shoes is 2. A lineup of five is 5. One shoe
   alone is 1. Count shoes worn on feet too.

   Look carefully for a second shoe placed BEHIND or overlapping the first --
   catalogue photos often stage a pair almost in line, so it reads at a glance
   as one shoe. Two outsoles, two heel tabs, two toe caps, or a second set of
   laces means the answer is 2, not 1.

2. HUMAN: is any part of a person visible -- a foot, ankle, leg, sock, hand,
   or a whole body? Answer true even if only a little skin or trouser hem shows.

3. OVERLAY: does the image carry added text or graphics ON TOP of the
   photograph -- a headline, price, promotional wording, watermark, arrow,
   badge, or a collage frame? Answer true for any marketing banner or
   advertisement layout. Ignore small branding printed ON the shoe itself.

4. PRODUCT: is this a photo of a real, physical shoe/sneaker as the main
   subject -- NOT a diagram, chart, screenshot, icon/logo, size chart,
   3D render, lifestyle scene where the shoe is incidental, or a
   collage/comparison showing multiple different shoes side by side?

5. STRUCTURE: is the shoe's structure clearly readable? Say true only if the
   WHOLE shoe is in frame, in focus, evenly lit, and its outline, sole and
   upper can each be made out. Say false for motion blur, heavy shadow, an
   extreme close-up of one detail, a shoe cut off by the frame edge, or a shoe
   partly hidden behind another object.

6. BACKGROUND: is the background clean -- a plain studio white/grey/flat colour
   or a simple gradient -- rather than a textured room, street, floor pattern,
   shelf, or busy scene?

7. VIEW: which single label best describes the camera angle?
   "full"    three-quarter / isometric: the toe, the side profile, AND the
             top of the upper are ALL clearly visible together in one shot
   "near"    three-quarter but shallow: the top of the upper is only
             partly visible, or the angle sits close to a pure side view
             while still showing some depth
   "lateral" a pure side / lateral view: the side profile, squarely on
   "other"   pure top-down, pure bottom/outsole, pure front/head-on, or
             pure rear/heel-on -- no side profile at all

   Most catalogue photographs are "near". Reserve "full" for a genuinely
   angled, three-surface view. Answer honestly; all of the first three are
   acceptable, so there is nothing to be gained by flattering the image.

8. FRAMING: does the shoe dominate the frame, rather than being a small element
   in a wider scene?

9. LOGO: is a brand logo or brand wordmark clearly legible on the shoe?

Respond with ONLY a JSON object, no markdown, no explanation:
{"shoe_count": <integer>, "has_human": <true/false>, "has_overlay": <true/false>,
 "is_product_photo": <true/false>, "structure_clear": <true/false>,
 "background_clean": <true/false>, "view_quality": "full|near|lateral|other",
 "shoe_dominates": <true/false>, "has_logo": <true/false>,
 "confidence": <0.0-1.0>}
"""


def load_rows():
    with open(ONTOLOGY_CSV, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load_exclusions():
    """URLs that must never be attached again, whatever the search returns."""
    out = set()
    if os.path.exists(EXCLUSIONS):
        with open(EXCLUSIONS, encoding="utf-8") as f:
            for line in f:
                line = line.split("#")[0].strip()
                if line:
                    out.add(line)
    return out


def _hash(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


# ── delegated to the Trend agent ───────────────────────────────────────
# Query construction, the blocklist, Serper and every download now live in
# `acquire`. These aliases keep existing callers (ui/server.py, ui/trace_run.py)
# working without each of them learning the boundary; they are one line each and
# deliberately contain no logic.
build_query = acquire.build_query
build_queries = acquire.build_queries
is_blocked = acquire.is_blocked
load_key = acquire.load_key          # reads crawler/.env -- file I/O, not network


def v_verdict(vlm):
    """The Agent V gate, as ONE PURE FUNCTION over the model's raw answer.

    Returns the normalised fields plus `reject_reason` (None means accept).

    Split out of vet_candidate deliberately. This logic has failed silently
    twice -- once when `result.update()` copied an explicit field list and threw
    the rule-5a answers away, once when the view grade collapsed onto `near` --
    and both times nothing could check it without a network call, an API key and
    real money. It is now testable for free; see scripts/selftest.py.
    """
    view = str(vlm.get("view_quality", "")).strip().lower()
    if view not in VIEW_ALL:
        # a pre-v2 cached answer, or a model that ignored the enum: fall back to
        # the old boolean rather than rejecting on a vocabulary mismatch
        legacy = vlm.get("is_three_quarter_view")
        view = ("full" if legacy else "lateral") if legacy is not None else "other"

    try:
        shoe_count = int(vlm.get("shoe_count"))
    except (TypeError, ValueError):
        # asking for a COUNT rather than "is there exactly one?" is the whole
        # point (the leading yes/no question was answered `true` for a pair worn
        # on someone's feet). A missing count is a failed answer, not a 1.
        shoe_count = -1

    bg_clean = bool(vlm.get("background_clean", vlm.get("background_uniform", True)))

    f = {
        "is_product_photo": bool(vlm.get("is_product_photo")),
        "view_quality": view,
        "view_rank": VIEW_RANK.get(view, 9),   # for exemplar ranking, not gating
        # kept as a derived alias so existing consumers (server.py, the UI, the
        # reject log) keep reading one field; it now means "view was accepted"
        "is_three_quarter_view": view in VIEW_ACCEPT,
        "confidence": float(vlm.get("confidence", 0) or 0),
        "shoe_count": shoe_count,
        "has_human": bool(vlm.get("has_human", False)),
        "has_overlay": bool(vlm.get("has_overlay", False)),
        "structure_clear": bool(vlm.get("structure_clear", True)),
        "background_clean": bg_clean,
        # derived aliases, kept for consumers that read the old field names
        "single_shoe": (shoe_count == 1),
        "background_uniform": bg_clean,
        "shoe_dominates": bool(vlm.get("shoe_dominates", True)),
        "has_logo": bool(vlm.get("has_logo", False)),
    }

    # First failing clause is named, so the reject log says WHICH filter is
    # costing candidates instead of dumping a row of booleans.
    #
    # v2.2 ordering reflects what the reconstruction actually needs, now that
    # Meshy has been shown to handle the camera angle itself:
    #   ONE SHOE, WHOLE AND LEGIBLE, ON A CLEAN BACKGROUND.
    # The angle is recorded and ranked, not required.
    #
    # `has_human` still comes before the count. A pair worn on feet fails for
    # OCCLUSION, not for being two shoes -- no crop recovers the geometry hidden
    # behind a sock or a trouser hem, and Meshy would infer it, not observe it.
    if not f["is_product_photo"]:
        r = "not_product_photo"
    elif f["has_human"]:
        r = "worn_or_human_present"
    elif f["has_overlay"]:
        r = "text_or_graphic_overlay"
    elif not f["structure_clear"]:
        r = "structure_unclear"
    elif not f["background_clean"]:
        r = "background_not_clean"
    elif view not in VIEW_ACCEPT:
        r = f"view:{view}"
    elif SINGLE_SHOE_REQUIRED and shoe_count < 1:
        r = f"no_shoe_counted:{shoe_count}"
    elif SINGLE_SHOE_REQUIRED and shoe_count > 1 and not TRIM_MULTI:
        r = f"multiple_shoes:{shoe_count}"
    elif shoe_count > MAX_SHOE_COUNT:
        # THE LINEUP CAP SURVIVES THE COUNT RELAXATION, deliberately.
        # v2.3 stopped the count gating because retail PAIRS were the largest
        # pool of clean studio imagery being thrown away. A lineup is not a
        # pair: `hydrophobic/clean` attached a rank of FIVE shoes receding into
        # the distance, each at a different scale and angle. There is no
        # dominant subject to reconstruct, and the proportions such an asset
        # yields describe a row of shoes, not a shoe.
        # So: any count is fine up to MAX_SHOE_COUNT (a pair plus a spare);
        # beyond that the frame is a product range, not a product.
        r = f"lineup:{shoe_count}_shoes"
    elif not f["shoe_dominates"]:
        r = "shoe_not_dominant"
    elif f["confidence"] < MIN_CONFIDENCE:
        r = f"low_confidence:{f['confidence']:.2f}"
    else:
        r = None

    f["reject_reason"] = r
    return f


def classify_image(image_bytes, mime, client):
    b64 = base64.b64encode(image_bytes).decode()
    resp = client.chat.completions.create(
        model=VLM_MODEL,
        messages=[{
            "role": "user",
            "content": [
                {"type": "text", "text": VLM_PROMPT},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
            ],
        }],
        max_tokens=260,
    )
    text = resp.choices[0].message.content.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def vet_candidate(cand, vlm_client, _legacy_client=None):
    """Vet ONE already-downloaded candidate. Cached by URL.

    Takes a candidate dict from `acquire.fetch_batch` -- `{url, bytes, mime,
    reachable, ...}` -- NOT a URL. That signature change is the whole migration
    in miniature: this function used to fetch, and now it only judges.

    Backward compatible: passing `(url, session, client)` still works, because
    ui/server.py and older callers do that. The session is ignored and the bytes
    are requested from the acquirer instead, so even the legacy path no longer
    fetches from this side of the boundary.
    """
    if isinstance(cand, str):                      # legacy (url, session, client)
        url = cand
        vlm_client = _legacy_client if _legacy_client is not None else vlm_client
        cand = None
    else:
        url = cand["url"]

    cache_path = os.path.join(CACHE_VLM, f"{_hash(url)}.json")
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            return json.load(f)

    result = {"url": url}
    if cand is None:
        cand = (acquire.fetch_batch([{"url": url, "title": "", "source": "",
                                      "round": 1, "query": ""}]) or [None])[0]
        if cand is None:
            result.update(reachable=False, reason="unreachable: blocked_or_skipped")
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(result, f)
            return result

    if not cand.get("reachable"):
        result.update(reachable=False, reason=cand.get("reason", "unreachable"))
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(result, f)
        return result

    img_bytes, mime = cand["bytes"], cand["mime"]

    if mime not in VLM_SUPPORTED_MIME:
        result.update(reachable=True, reason=f"unsupported_format: {mime}")
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(result, f)
        return result

    try:
        vlm = classify_image(img_bytes, mime, vlm_client)
    except Exception as e:
        result.update(reachable=True, reason=f"vlm_failed: {e}")
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(result, f)
        return result

    try:
        phash = str(imagehash.phash(Image.open(BytesIO(img_bytes))))
    except Exception as e:
        result.update(reachable=True, reason=f"corrupt_image: {e}")
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(result, f)
        return result

    result.update(reachable=True, phash=phash)
    result.update(v_verdict(vlm))            # the gate itself -- pure, testable
    result["accept"] = result["reject_reason"] is None

    # Rule 5(b-d): prune to a single centred subject for image-to-3D. A prune
    # failure rejects the candidate -- an asset that cannot be framed cleanly
    # would hand Meshy wrong FRAMING, and bad framing misleads it about scale in
    # a way it cannot recover (unlike camera angle, which it handles).
    if result["accept"]:
        png, pinfo = prune(img_bytes,
                           background_uniform=result.get("background_uniform", True),
                           expect_shoes=result["shoe_count"])
        result["prune"] = pinfo
        if png is None:
            result["accept"] = False
            result["reject_reason"] = "prune:" + str(pinfo.get("reason"))
        else:
            name = hashlib.sha1(url.encode()).hexdigest() + ".png"
            with open(os.path.join(ASSETS, name), "wb") as af:
                af.write(png)
            result["asset"] = name
            result["subject_frac"] = pinfo.get("subject_frac")
            result["trimmed"] = pinfo.get("trimmed", False)
            result["fused"] = pinfo.get("fused", False)
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(result, f)
    return result


def phash_is_duplicate(phash_hex, used_phashes):
    """Compare against every previously accepted hash. O(n) per call but
    Hamming distance on a 64-bit int is a few CPU cycles -- fine up to
    tens of thousands of accepted images."""
    h = imagehash.hex_to_hash(phash_hex)
    for existing_hex, existing_url in used_phashes:
        if h - imagehash.hex_to_hash(existing_hex) <= PHASH_THRESHOLD:
            return existing_url
    return None


def backfill_phashes(existing_rows, session=None):
    """One-time migration: rows written before the phash column existed
    need their hash computed once (re-fetches the image via the acquirer; cheap
    for the handful of legacy rows, and each is only ever migrated once)."""
    changed = False
    for r in existing_rows:
        if r.get("Phash"):
            continue
        try:
            img_bytes, _mime = acquire.fetch(r["Image_URL"])
            r["Phash"] = str(imagehash.phash(Image.open(BytesIO(img_bytes))))
        except Exception as e:
            r["Phash"] = ""  # leave blank; won't participate in dedup, but stays in output
            print(f"  [migrate] could not backfill phash for {r['Image_URL'][:70]}: {e}")
        changed = True
    return changed


def ensure_schema(rows, fieldnames):
    """Rewrite OUT_TSV under the CURRENT header when the file on disk predates
    a schema change.

    This matters more than it looks: rows are APPENDED across runs, and the
    header is only written when the file does not exist. Without this, a run
    after a schema change writes 19-column rows under a 9-column header, and
    every consumer reads them through `csv.DictReader` -- which would silently
    map `Asset` into the `Phash` column rather than fail. A timestamped .bak is
    taken first, matching the convention used elsewhere in the project.
    """
    if set(fieldnames or []) == set(OUT_FIELDS):
        return False
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if os.path.exists(OUT_TSV):
        import shutil
        shutil.copy2(OUT_TSV, f"{OUT_TSV}.{stamp}.bak")
    with open(OUT_TSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=OUT_FIELDS, delimiter="\t",
                           extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in OUT_FIELDS})
    added = [c for c in OUT_FIELDS if c not in (fieldnames or [])]
    print(f"schema migration: {len(rows)} rows rewritten, added {added} "
          f"(backup: {os.path.basename(OUT_TSV)}.{stamp}.bak)")
    return True


def run(limit=None, start=0):
    """Fill a span of ontology paths with vetted images.

    The lock is held for the WHOLE call, not just the writes: `used_images` and
    `done_paths` are read once at the top and decide every later skip, so a
    second run that starts anywhere inside this window is working from a
    snapshot that is already wrong. That is precisely how 92 paths got
    committed twice on 2026-08-26.
    """
    with image_table_lock("image_vetting.run"):
        return _run(limit=limit, start=start)


def _run(limit=None, start=0):
    from openai import OpenAI

    # Search credentials belong to the acquirer; this side only checks that the
    # supplier is usable before starting, so a 1,000-path run does not discover
    # a missing key on path 1.
    ring = acquire.keyring()
    if not ring.current:
        raise SystemExit("SERPER_API_KEY not found in environment or crawler/.env")
    if len(ring.keys) > 1:
        print(f"serper: {len(ring.keys)} active key(s) loaded, will rotate on quota")
    openai_key = acquire.load_key("OPENAI_API_KEY")
    if not openai_key:
        raise SystemExit("OPENAI_API_KEY not found in environment or crawler/.env")
    vlm_client = OpenAI(api_key=openai_key)

    rows = load_rows()[start:]
    if limit:
        rows = rows[:limit]

    used_images = load_exclusions()     # banned URLs seed rule 1 directly
    if used_images:
        print(f"exclusions: {len(used_images)} URL(s) permanently banned")
    used_phashes = []  # list of (phash_hex, url), grows as images are accepted
    done_paths = set()
    file_exists = os.path.exists(OUT_TSV)
    if file_exists:
        with open(OUT_TSV, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f, delimiter="\t")
            fieldnames = reader.fieldnames
            existing = list(reader)
        if existing and "Phash" not in (fieldnames or []):
            print(f"migrating {len(existing)} legacy rows: backfilling perceptual hashes...")
            backfill_phashes(existing)
        ensure_schema(existing, fieldnames)
        path_counts = {}
        for r in existing:
            used_images.add(r["Image_URL"])
            if r.get("Phash"):
                used_phashes.append((r["Phash"], r["Image_URL"]))
            key = (r["L1"], r["L2"], r["L3"])
            path_counts[key] = path_counts.get(key, 0) + 1
        done_paths = {k for k, c in path_counts.items() if c >= TARGET_PER_PATH}

    out_f = open(OUT_TSV, "a" if file_exists else "w", newline="", encoding="utf-8-sig")
    writer = csv.writer(out_f, delimiter="\t")
    if not file_exists:
        writer.writerow(OUT_FIELDS)

    reject_f = open(REJECT_LOG, "a", encoding="utf-8")
    fail_f = open(FAILED_LOG, "a", encoding="utf-8")

    total = len(rows)
    n_paths_filled, n_paths_partial, n_paths_empty, n_paths_skipped = 0, 0, 0, 0
    n_gate_errors = 0     # CONSECUTIVE word-gate infrastructure failures, across
                          # paths -- reset by any real verdict. See MAX_GATE_ERRORS.

    for i, row in enumerate(rows, 1):
        path_key = (row["L1"], row["L2"], row["L3"])
        if path_key in done_paths:
            n_paths_skipped += 1
            continue

        kept = 0
        query, attach_round = None, 0
        # v2 change 3c: walk the re-search ladder. Each round is a DIFFERENT
        # query for the same path; the round ends as soon as the path fills, so
        # rounds 2-5 cost nothing on a path that succeeds on round 1.
        for attach_round in range(1, MAX_ATTACH_ROUNDS + 1):
            # ASK THE TREND AGENT FOR THIS ROUND ONLY. Nothing here fetches; the
            # laziness is the point -- a measured trace filled 3 of 5 paths on
            # round 1, so eagerly acquiring all 5 rounds would multiply the
            # search spend roughly fivefold for no gain.
            try:
                query, metas = acquire.search_round(row, attach_round, ring=ring)
            except RuntimeError as e:
                fail_f.write(json.dumps({"path": path_key, "round": attach_round,
                                          "error": str(e)}) + "\n")
                fail_f.flush()
                print(f"[{i}/{total}] SEARCH_FAIL r{attach_round} -> {e}")
                break
            if query is None:
                break                       # ladder exhausted for this path

            def _skipped(url, reason, _pk=path_key):
                reject_f.write(json.dumps({"path": _pk, "url": url,
                                            "reason": reason}) + "\n")

            # Acquire and vet in CHUNKS of VET_WORKERS, not all at once. Vetting
            # all FETCH_N=20 up front would spend 20 vision calls on a path that
            # attaches on candidate 1 -- with 5 rounds, 100 calls per empty path.
            # A chunk is requested only if the previous one left the path
            # unfilled, which keeps the wall-clock win and caps the waste at one
            # chunk. `used_images` is passed as `exclude` because global URL
            # uniqueness depends on the committed dataset, which the acquirer
            # neither owns nor reads.
            pos = 0
            pool_ = []          # gate-passers, ACROSS chunks -- see best-of-pool
            while kept < TARGET_PER_PATH and pos < len(metas):
                batch = acquire.fetch_batch(metas[pos:pos + VET_WORKERS],
                                            exclude=used_images, on_skip=_skipped)
                pos += VET_WORKERS
                # An empty chunk must NOT `continue`: the pool it would skip
                # past may already hold gate-passers, and if this was the last
                # chunk the loop then exits and drops them unattached.
                results = []
                if batch:
                    with ThreadPoolExecutor(max_workers=VET_WORKERS) as pool:
                        results = list(pool.map(
                            lambda c: vet_candidate(c, vlm_client), batch))

                # ── Rule 6: WORD inspection, on EVERY survivor of this chunk ──
                # Scored on the PRUNED asset, not the raw download -- the rating
                # must describe the image the user will be shown.
                #
                # BEST-OF-POOL (2026-08-19, widened 2026-08-21). This used to
                # attach the FIRST candidate that cleared the gate and break, so
                # two candidates were never compared and "best describes this
                # path" was not an operation the pipeline performed. Measured
                # consequence over 27 committed rows: 1 confirmed all three path
                # words, and the word that failed was L2 or L3 every single time
                # -- images that described the branch, not the path.
                #
                # The first fix compared candidates within ONE chunk of 8, and
                # measured nothing: a 5-path A/B logged `Chunk_Considered = 1` on
                # every path and zero `not_best_in_chunk` rejections. About one
                # candidate in eight clears the W gate, so a chunk almost never
                # holds two to choose between -- the ranking was correct and
                # inert.
                #
                # So the pool now spans chunks: keep fetching and scoring until
                # MIN_POOL gate-passers have accumulated, and only then choose.
                # This costs more W calls per path, which is the price of the
                # comparison actually happening.
                for img, result in zip(batch, results):
                    url = img["url"]
                    if not result.get("accept"):
                        reason = (result.get("reason") or result.get("reject_reason")
                                  or "v_gate")
                        reject_f.write(json.dumps({"path": path_key, "url": url,
                                                    "round": attach_round,
                                                    "reason": reason}) + "\n")
                        continue
                    if url in used_images:
                        continue  # a dup within this batch

                    phash = result.get("phash")
                    dup_of = phash_is_duplicate(phash, used_phashes) if phash else None
                    if dup_of:
                        reject_f.write(json.dumps({
                            "path": path_key, "url": url, "round": attach_round,
                            "reason": f"visual_duplicate_of:{dup_of}",
                        }) + "\n")
                        continue

                    asset = result.get("asset")
                    # THE GATE FAILS CLOSED. Both branches below used to let a
                    # candidate through unexamined: an exception produced
                    # `accept: True`, and a candidate with no pruned asset was
                    # never scored at all. Both commit rows carrying
                    # `Leaf_Evidence [0,0,0,0]` -- an image attached to a path on
                    # the strength of nothing, which is the exact outcome this
                    # gate exists to prevent. Two such rows reached the table on
                    # 2026-08-27, when the OpenAI account ran out of credit.
                    #
                    # "Not verified" and "verified as wrong" are both reasons not
                    # to attach, but they are logged separately: the rejects file
                    # still tells you which one happened.
                    w, gate_error = None, None
                    if not asset:
                        gate_error = "no_asset"   # nothing to score, and nothing
                                                  # to show the user either
                    else:
                        try:
                            with open(os.path.join(ASSETS, asset), "rb") as af:
                                w = score_words(af.read(), "image/png",
                                                row["L1"], row["L2"], row["L3"],
                                                vlm_client)
                        except Exception as e:
                            gate_error = f"w_error:{type(e).__name__}:{str(e)[:120]}"

                    if gate_error:
                        n_gate_errors += 1
                        reject_f.write(json.dumps({
                            "path": path_key, "url": url, "round": attach_round,
                            "reason": "gate_unavailable:" + gate_error,
                        }) + "\n")
                        # A gate that cannot run does not get better by being
                        # asked 900 more times. Grinding on would spend a Serper
                        # search and five vetting rounds per path in order to
                        # mark the whole ontology EMPTY, so give up loudly
                        # instead. The orchestrator catches this per branch.
                        if n_gate_errors >= MAX_GATE_ERRORS:
                            raise RuntimeError(
                                f"word gate failed {n_gate_errors} times in a "
                                f"row (last: {gate_error}). Nothing is being "
                                f"verified, so nothing is being committed. If "
                                f"this is a 429, check the API account's credit "
                                f"balance.")
                        continue
                    n_gate_errors = 0             # a real verdict resets it

                    if not w.get("accept"):
                        # >=2 of 3 determinable words confirmed, root not denied
                        # (see sd_score.gate_decision). Falling short moves to
                        # the next candidate of this query; exhausting them moves
                        # to the next ROUND, which MAX_ATTACH_ROUNDS budgets.
                        reject_f.write(json.dumps({
                            "path": path_key, "url": url, "round": attach_round,
                            "reason": "sd:" + str(w.get("reject_reason")),
                        }) + "\n")
                        continue
                    ev = leaf_evidence(w or {}, row["L1"], row["L2"], row["L3"])
                    pool_.append((ev, img, result, w, asset, phash))

                # Choose only once there is something to choose BETWEEN: either
                # MIN_POOL candidates have accumulated, or this round's pool is
                # exhausted and waiting longer would just mean attaching nothing.
                #
                # The winner, and only the winner, is measured by Agent S. S is
                # blinded and must stay independent of selection, so it runs
                # strictly AFTER the choice -- and one rating per path is cheaper
                # than one per gate-passing candidate.
                if pool_ and (len(pool_) >= MIN_POOL or pos >= len(metas)):
                    pool_.sort(key=lambda t: t[0], reverse=True)
                    ev, img, result, w, asset, phash = pool_[0]
                    url = img["url"]
                    sd = dict(w or {})
                    if asset:
                        try:
                            with open(os.path.join(ASSETS, asset), "rb") as af:
                                sd.update(measure_axis(af.read(), "image/png",
                                                        row["L1"], vlm_client))
                        except Exception as e:
                            sd["sd_skipped"] = f"s_error:{type(e).__name__}"
                    for _ev, _img, *_ in pool_[1:]:
                        reject_f.write(json.dumps({
                            "path": path_key, "url": _img["url"],
                            "round": attach_round,
                            "reason": f"not_best_in_chunk:{list(_ev)}<{list(ev)}",
                        }) + "\n")

                    writer.writerow([row["L1"], row["L2"], row["L3"], query, url,
                                      img.get("title", ""), img.get("source", ""),
                                      f"{result['confidence']:.2f}", phash or "",
                                      asset or "",
                                      (sd or {}).get("sd_score", ""),
                                      f"{(sd or {}).get('sd_confidence', 0):.2f}",
                                      ",".join((sd or {}).get("words_confirmed", [])),
                                      ",".join((sd or {}).get("words_not_determinable", [])),
                                      json.dumps((sd or {}).get("intensities", {})),
                                      ",".join((sd or {}).get("words_unconfirmed", [])),
                                      (sd or {}).get("gate_margin", ""),
                                      result.get("view_quality", ""),
                                      attach_round,
                                      result.get("shoe_count", ""),
                                      1 if result.get("trimmed") else 0,
                                      1 if result.get("fused") else 0,
                                      (sd or {}).get("sd_evidence", ""),
                                      (sd or {}).get("sd_spread", ""),
                                      len(pool_),
                                      json.dumps(list(ev))])
                    out_f.flush()
                    used_images.add(url)
                    if phash:
                        used_phashes.append((phash, url))
                    kept += 1
                    # losers do not carry over: they were compared for THIS slot
                    pool_ = []

            reject_f.flush()
            if kept >= TARGET_PER_PATH:
                break

        reject_f.flush()
        if kept >= TARGET_PER_PATH:
            n_paths_filled += 1
            status = "FILLED"
        elif kept > 0:
            n_paths_partial += 1
            status = "PARTIAL"
        else:
            n_paths_empty += 1
            status = "EMPTY"

        if i % 25 == 0 or i == total or status != "FILLED":
            # `query` is the round the path ENDED on -- the one that filled it,
            # or the last one tried before giving up
            print(f"[{i}/{total}] {status:8} r{attach_round} {query!r} "
                  f"-> kept {kept}/{TARGET_PER_PATH}")

    out_f.close()
    reject_f.close()
    fail_f.close()
    print("\n=== TARGET SEARCH DONE ===")
    print(f"paths processed: {total}, filled: {n_paths_filled}, partial: {n_paths_partial}, "
          f"empty: {n_paths_empty}, already-done/skipped: {n_paths_skipped}")
    denom = n_paths_filled + n_paths_partial + n_paths_empty
    if denom:
        print(f"fill rate: {n_paths_filled}/{denom} = {n_paths_filled / denom:.0%}  "
              f"(FETCH_N={FETCH_N}, up to {MAX_ATTACH_ROUNDS} query rounds per path)")
    print(f"output: {OUT_TSV}")
    print(f"rejects (dedup/unreachable/view/product fails): {REJECT_LOG}")
    print(f"search failures: {FAILED_LOG}")

    # Returned as well as printed, so an orchestrator can branch on the outcome
    # instead of scraping stdout. The CLI ignores it.
    return {"processed": total, "filled": n_paths_filled,
            "partial": n_paths_partial, "empty": n_paths_empty,
            "skipped": n_paths_skipped,
            "fill_rate": (n_paths_filled / denom) if denom else None}


if __name__ == "__main__":
    import sys
    limit = None
    start = 0
    for a in sys.argv[1:]:
        if a.startswith("--start="):
            start = int(a.split("=")[1])
        else:
            limit = int(a)
    run(limit=limit, start=start)
