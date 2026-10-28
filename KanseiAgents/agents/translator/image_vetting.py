"""
Fill each ontology path with one vetted image. One vision call per candidate.

    python agents/translator/image_vetting.py [limit] [--start=N]

FLOW, PER PATH (root, L2)
  for round in 1..MAX_ATTACH_ROUNDS:            query from the Trend agent
      candidates, VET_WORKERS at a time:         downloaded by the Trend agent
          URL already used anywhere?   skip      (global uniqueness, free)
          ONE vision call answers
              the photo checks           v_verdict()   product photo, no person,
                                                       legible whole shoe, side
                                                       profile, not a lineup
              the style check            word_gate()   search title or model shows
                                                       a word; not both denied
          prune to one clean shoe        local
          perceptual-hash duplicate?     local
      the FIRST candidate that passes is attached; the path is done

Simplified 2026-10-27 (user decision): the separate 3-call word gate, the
best-of-3 pool and the per-image SD rating were removed -- they made up ~95% of
the vision calls (measured: up to ~130 judgments per committed image). SD
ranking now runs only on demand (sd_rank.py), for the poll and the final pick.

AGENT BOUNDARY
This module JUDGES; it never fetches. Search and download live in the Trend
agent (`agents/trend/acquire.py`), and `selftest.py` fails if any file in this
folder imports a networking library.

The same `fill_path()` serves the batch run and the UI's replace-image button,
so both doors into the image table apply exactly the same rules.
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

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Every location comes from runtime/paths.py; importing it also puts every
# agent folder on sys.path.
_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
ROOT_DIR = P.ROOT

# ── THE AGENT BOUNDARY ─────────────────────────────────────────────────
# This module ADJUDICATES; it never fetches. Every network operation lives in
# the Trend & Market Intelligence agent's `acquire` module, which is imported
# here across the boundary rather than reimplemented. The search this file
# drives is real, and it happens over there: see
# agents/trend/.
#
# `selftest.py` enforces the rule by grep: no module anywhere under
# agents/translator/ may directly import a networking library or the
# crawler's `fetcher`. If you find yourself needing one of those here, the code
# belongs on the other side of this import.
AGENT_DIR = P.TRANSLATOR
import acquire  # noqa: E402  -- the Trend agent's acquisition service
CACHE_VLM = P.CACHE_VLM
ASSETS = P.ASSETS                                # pruned, Meshy-ready PNGs
os.makedirs(CACHE_VLM, exist_ok=True)
os.makedirs(ASSETS, exist_ok=True)

ONTOLOGY_CSV = P.ONTOLOGY_CSV
OUT_TSV = P.IMAGES_TSV

# URLs banned from ever being attached again, one per line, `#` for comments.
# Rule 1 (global uniqueness) seeds `used_images` from the committed TSV, so
# DELETING a row to force a refetch also frees its URL — and the same rejected
# image is usually still the top search hit, so it gets re-attached immediately.
# This file is what makes "refetch this path" actually mean something.
EXCLUSIONS = P.EXCLUSIONS
REJECT_LOG = P.REJECT_LOG
FAILED_LOG = P.FAILED_LOG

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
MAX_ATTACH_ROUNDS = 3  # query rounds per path; 72% of past images came on round 1
MAX_GATE_ERRORS = 5    # consecutive failed vision calls before the run gives up:
                       # one bad response is ordinary, five in a row is usually
                       # an empty API account, and grinding on would spend a
                       # search on every remaining path to commit nothing
VLM_MODEL = "gpt-4o-mini"
VET_VERSION = 5        # in the cache key; bump when the prompt or a rule changes
CLOSENESS_MIN = 4      # with a user reading: 1-5 closeness to the chosen poll
                       # images that a candidate needs to pass
VET_WORKERS = 4        # candidates judged in parallel. The first pass wins, so a
                       # bigger batch mostly buys calls whose answer is not needed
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
    # ── v5 (2026-10-27): the poll ─────────────────────────────────────────
    "Reading",            # id of the user reading (poll answer) this image was
                          # found under; empty = the generic, poll-free search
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
{word_question}
Respond with ONLY a JSON object, no markdown, no explanation:
{{"shoe_count": <integer>, "has_human": <true/false>, "has_overlay": <true/false>,
 "is_product_photo": <true/false>, "structure_clear": <true/false>,
 "background_clean": <true/false>, "view_quality": "full|near|lateral|other",
 "shoe_dominates": <true/false>, "has_logo": <true/false>,
 "confidence": <0.0-1.0>{word_json}}}
"""

WORD_QUESTION = """
10. WORDS: judge each word as a description of THIS shoe, from the pixels only:
    "yes"  the shoe clearly shows it
    "no"   the shoe clearly shows the opposite, or something incompatible
    "n/a"  a photograph cannot settle it
    Words: {words}
"""


REFS_PREAMBLE = """You will see {total} images. The FIRST {n_pos} show shoes this
user chose as what "{root}" means to them; the next {n_neg} were shown to the
user and NOT chosen. The LAST image is the candidate, and every question below
is about the LAST image.

"""

CLOSENESS_QUESTION = """
11. CLOSENESS: how close is the candidate's style to the CHOSEN reference
    shoes rather than the not-chosen ones? 5 = clearly like the chosen ones,
    3 = in between, 1 = clearly like the not-chosen ones.
"""

STYLE_QUESTION = """
12. STYLE: describe the shoe's style in at most 12 plain words (era, silhouette,
    materials, colour) -- no brand or model names.
"""


def build_prompt(words=None, refs=None, root=None, style=False):
    """The vetting prompt. One call answers every question asked of it:
    the photo checks always; the word checks with `words`; closeness to a
    user's poll picks with `refs` = (n_positive, n_negative); a short style
    line with `style` (used when building poll sets)."""
    extra_q, extra_j = "", ""
    if words:
        keys = ", ".join(f'"{w}": "yes|no|n/a"' for w in words)
        extra_q += WORD_QUESTION.format(words=", ".join(f'"{w}"' for w in words))
        extra_j += f', "words": {{{keys}}}'
    if refs:
        extra_q += CLOSENESS_QUESTION
        extra_j += ', "closeness": <1-5>'
    if style:
        extra_q += STYLE_QUESTION
        extra_j += ', "style": "<at most 12 words>"'
    body = VLM_PROMPT.format(word_question=extra_q, word_json=extra_j)
    if refs:
        n_pos, n_neg = refs
        body = REFS_PREAMBLE.format(total=n_pos + n_neg + 1, n_pos=n_pos,
                                    n_neg=n_neg, root=root or "this word") + body
    return body


def _in_title(word, title):
    """`word` appears in the search result's title (old-school ~ old school) --
    and not merely as part of a model's name: in "Air Jordan 4 Retro" or
    "Reebok Classic Leather" the word names a release, not a look
    (acquire.RELEASE_WORDS; admin, 2026-10-28)."""
    if word.lower() in acquire.RELEASE_WORDS and acquire.model_line(title):
        return False
    t = " " + re.sub(r"[^a-z]+", " ", (title or "").lower()) + " "
    return (" " + re.sub(r"[^a-z]+", " ", word.lower()).strip() + " ") in t


def word_gate(vlm, root, feature, title=""):
    """The style rule, as ONE PURE FUNCTION. RELAXED 2026-10-28 (user decision).

    The search already asked for these exact words, and a result that carries
    them almost always shows them; a vision model's reading of a STYLE word
    ("vintage", "retro") is the weaker evidence -- it rejected plain retro
    product shots as "not retro" and new vintage-style shoes as "not vintage".
    So the model is a sanity check, not the judge:

      reject  when the model says BOTH words clearly do not apply
      pass    when the model confirms at least one word, OR the result's
              title contains at least one (the search's own evidence)
      reject  otherwise -- no evidence of the style at all

    With no `feature` (a poll set, root only) the same logic runs on the root.
    """
    got = {str(k).lower(): str(v).strip().lower()
           for k, v in ((vlm or {}).get("words") or {}).items()}
    words = [w for w in (root, feature) if w]
    verdict = {w: got.get(w.lower(), "n/a") for w in words}
    confirmed = [w for w in words if verdict[w] == "yes"]
    in_title = [w for w in words if _in_title(w, title)]
    if all(verdict[w] == "no" for w in words):
        reason = "style_denied:" + "+".join(words)
    elif confirmed or in_title:
        reason = None
    else:
        reason = "no_style_evidence"
    determinable = [w for w in words if verdict[w] in ("yes", "no")]
    return {"words": verdict,
            "words_confirmed": confirmed,
            "words_unconfirmed": [w for w in words if w not in confirmed],
            "words_na": [w for w in words if verdict[w] == "n/a"],
            "words_in_title": in_title,
            "gate_margin": (round(len(confirmed) / len(determinable), 2)
                            if determinable else 0.0),
            "reject_reason": reason}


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
    # RELAXED 2026-10-28 (user decision): a rule rejects only if it breaks
    # extracting the shoe's parameters. A busy background or a caption does
    # not -- prune() isolates the shoe, and if it cannot, prune itself rejects.
    # Overlay, background and the model's confidence are recorded, not gated.
    elif not f["structure_clear"]:
        r = "structure_unclear"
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
    else:
        r = None

    f["reject_reason"] = r
    return f


def classify_image(image_bytes, mime, client, words=None, reading=None, style=False):
    """One vision call. Temperature 0, so the same image gets the same answer.

    With `reading` ({"root", "positives", "negatives"}: lists of (bytes, mime))
    the user's poll picks go in first as LOW-detail thumbnails (~2,800 tokens
    each on gpt-4o-mini), then the candidate at full detail.
    """
    b64 = base64.b64encode(image_bytes).decode()
    content, refs = [], None
    if reading:
        pos, neg = reading["positives"], reading["negatives"]
        refs = (len(pos), len(neg))
        for rb, rm in list(pos) + list(neg):
            content.append({"type": "image_url", "image_url": {
                "url": f"data:{rm};base64,{base64.b64encode(rb).decode()}",
                "detail": "low"}})
    prompt = build_prompt(words, refs=refs,
                          root=(reading or {}).get("root"), style=style)
    content = ([{"type": "text", "text": prompt}] + content
               + [{"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}])
    resp = client.chat.completions.create(
        model=VLM_MODEL, temperature=0,
        messages=[{"role": "user", "content": content}],
        max_tokens=380,
    )
    text = resp.choices[0].message.content.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


_RAW_FIELDS = ("shoe_count", "has_human", "has_overlay", "is_product_photo",
               "structure_clear", "background_clean", "view_quality",
               "shoe_dominates", "has_logo", "confidence", "words",
               "closeness", "style")


def _cached_raw(entry):
    """The model's raw answer from a cache entry. Entries written before
    2026-10-28 stored only the decision, so the answer is rebuilt from the
    normalised fields they kept (same names)."""
    if "raw" in entry:
        return entry["raw"]
    if "view_quality" not in entry:
        return None                       # an error entry: never judged
    return {k: entry[k] for k in _RAW_FIELDS if k in entry}


def vet_candidate(cand, vlm_client, row=None, reading=None, style=False):
    """Judge ONE downloaded candidate with ONE vision call. Cached.

    The cache keeps the model's RAW answer; the decision is re-derived from it
    with the current rules every time, so relaxing or tightening a rule never
    pays for the same judgement twice. A call is made only when there is no
    answer yet, or the cached one lacks something this call needs (word
    verdicts, closeness, style).

    `cand` comes from `acquire.fetch_batch`: {url, bytes, mime, title, ...}.
    `row` ({L1, L2}) adds the style words; `reading` adds closeness to a user's
    poll picks; `style` asks for a one-line style description.
    """
    url = cand["url"]
    words = [w for w in (row["L1"], row.get("L2", "")) if w] if row else None
    # Key format: url::words[::r=<reading>][::style]::v<n>. The optional parts
    # appear only when used, so a plain path judgement keeps the key it had
    # before readings existed and its paid-for answer stays reachable.
    key = _hash(url + "::" + ("|".join(words) if words else "-")
                + (f"::r={reading['id']}" if reading else "")
                + ("::style" if style else "") + f"::v{VET_VERSION}")
    cache_path = os.path.join(CACHE_VLM, f"{key}.json")

    entry = None
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            entry = json.load(f)
        if entry.get("reason") and "view_quality" not in entry and "raw" not in entry:
            return entry                  # unreachable / unsupported / corrupt
    raw = _cached_raw(entry) if entry else None
    need = (raw is None
            or (words and "words" not in raw)
            or (reading and "closeness" not in raw)
            or (style and "style" not in raw))

    if need:
        if not cand.get("reachable"):
            out = {"url": url, "reachable": False,
                   "reason": cand.get("reason", "unreachable")}
            _write(cache_path, out)
            return out
        img_bytes, mime = cand["bytes"], cand["mime"]
        if mime not in VLM_SUPPORTED_MIME:
            out = {"url": url, "reachable": True, "reason": f"unsupported_format: {mime}"}
            _write(cache_path, out)
            return out
        try:
            raw = classify_image(img_bytes, mime, vlm_client, words, reading, style)
        except Exception as e:
            # not cached: a failed call says nothing about the image
            return {"url": url, "reachable": True, "reason": f"vlm_failed: {e}"}
        # a field the model left out is stored empty, so the next read does
        # not mistake "answered without it" for "never asked" and pay again
        if words:
            raw.setdefault("words", {})
        if reading:
            raw.setdefault("closeness", 0)
        if style:
            raw.setdefault("style", "")
        try:
            phash = str(imagehash.phash(Image.open(BytesIO(img_bytes))))
        except Exception as e:
            out = {"url": url, "reachable": True, "reason": f"corrupt_image: {e}"}
            _write(cache_path, out)
            return out
        _write(cache_path, {"url": url, "raw": raw, "phash": phash})
    else:
        phash = entry.get("phash")
    return decide(cand, raw, phash, row, reading, style)


def _write(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def decide(cand, raw, phash, row=None, reading=None, style=False):
    """Apply today's rules to a model answer. Pure apart from prune()."""
    result = {"url": cand["url"], "reachable": True, "phash": phash}
    result.update(v_verdict(raw))
    if result["reject_reason"] is None and row:
        g = word_gate(raw, row["L1"], row.get("L2", ""), cand.get("title", ""))
        result.update({k: v for k, v in g.items() if k != "reject_reason"})
        result["reject_reason"] = g["reject_reason"]
    if reading:
        try:
            result["closeness"] = int(raw.get("closeness"))
        except (TypeError, ValueError):
            result["closeness"] = 0
        if result["reject_reason"] is None and result["closeness"] < CLOSENESS_MIN:
            result["reject_reason"] = f"not_this_users_reading:{result['closeness']}"
    if style:
        result["style"] = str(raw.get("style") or "")[:120]
    result["accept"] = result["reject_reason"] is None

    # prune to a single centred subject; a shoe that cannot be isolated would
    # mislead the parameter extraction and Meshy, so a prune failure rejects
    if result["accept"]:
        if not cand.get("bytes"):
            result.update(accept=False, reject_reason="prune:no_bytes")
            return result
        png, pinfo = prune(cand["bytes"],
                           background_uniform=result.get("background_uniform", True),
                           expect_shoes=result["shoe_count"])
        result["prune"] = pinfo
        if png is None:
            result["accept"] = False
            result["reject_reason"] = "prune:" + str(pinfo.get("reason"))
        else:
            name = hashlib.sha1(cand["url"].encode()).hexdigest() + ".png"
            with open(os.path.join(ASSETS, name), "wb") as af:
                af.write(png)
            result["asset"] = name
            result["trimmed"] = pinfo.get("trimmed", False)
            result["fused"] = pinfo.get("fused", False)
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


def table_row(row, acc):
    """One image-table row in OUT_FIELDS order. The SD and pool columns stay
    in the schema (other tools read it) but are no longer filled here."""
    v = {
        "L1": row["L1"], "L2": row["L2"], "L3": row.get("L3", ""),
        "Query": acc.get("query", ""), "Image_URL": acc["url"],
        "Title": acc.get("title", ""), "Source": acc.get("source", ""),
        "Confidence": f"{acc.get('confidence') or 0:.2f}",
        "Phash": acc.get("phash", ""), "Asset": acc.get("asset", ""),
        "Words_Shown": ",".join(acc.get("words_confirmed", [])),
        "Words_NA": ",".join(acc.get("words_na", [])),
        "Words_Unconfirmed": ",".join(acc.get("words_unconfirmed", [])),
        "Gate_Margin": acc.get("gate_margin", ""),
        "View_Quality": acc.get("view_quality", ""),
        "Attach_Round": acc.get("round", ""),
        "Shoe_Count": acc.get("shoe_count", ""),
        "Trimmed": 1 if acc.get("trimmed") else 0,
        "Fused": 1 if acc.get("fused") else 0,
        "Reading": acc.get("reading", ""),
    }
    return [v.get(k, "") for k in OUT_FIELDS]


def fill_path(row, client, used_urls, used_hashes, ring=None, want=TARGET_PER_PATH,
              log=None, errors=None, reading=None, queries=None, style=False,
              used_lines=None):
    """Find up to `want` images for one path. Returns the accepted candidates.

    `used_urls` / `used_hashes` are updated in place, so a caller filling many
    paths keeps every image globally unique. `log(path, url, round, reason)`
    receives each rejection; `errors` is a one-item list counting consecutive
    failed vision calls across paths. `reading` (a user's poll answer, see
    agents/lead/poll.py) adds the closeness check; `queries` replaces the
    template search ladder. `used_lines` is the set of model lines already on
    this ROOT (acquire.model_line), updated in place: a second shoe of one line
    is skipped before it is downloaded, so a root never fills with one model.
    """
    errors = errors if errors is not None else [0]
    path = (row["L1"], row["L2"])
    out = []
    for rnd in range(1, MAX_ATTACH_ROUNDS + 1):
        if len(out) >= want:
            break
        query, metas = acquire.search_round(row, rnd, ring=ring, queries=queries)
        if query is None:
            break                                   # ladder exhausted
        keep = []
        for m in metas:
            kind = acquire.not_sneaker(m.get("title"))
            line = acquire.model_line(m.get("title"))
            why = (f"not_sneaker:{kind}" if kind else
                   f"same_model_line:{line}" if used_lines is not None
                   and line and line in used_lines else "")
            if why:
                if log:
                    log(path, m.get("url", ""), rnd, why)
                continue
            keep.append(m)
        metas = keep
        pos = 0
        while len(out) < want and pos < len(metas):
            batch = acquire.fetch_batch(
                metas[pos:pos + VET_WORKERS], exclude=used_urls,
                on_skip=(lambda u, r: log(path, u, rnd, r)) if log else None)
            pos += VET_WORKERS
            if not batch:
                continue
            with ThreadPoolExecutor(max_workers=VET_WORKERS) as pool:
                results = list(pool.map(
                    lambda c: vet_candidate(c, client, row, reading, style), batch))
            for cand, res in zip(batch, results):
                url = cand["url"]
                reason = res.get("reason") or ""
                if reason.startswith("vlm_failed"):
                    errors[0] += 1
                    if errors[0] >= MAX_GATE_ERRORS:
                        raise RuntimeError(
                            f"{errors[0]} vision calls failed in a row (last: "
                            f"{reason[:160]}). If this is a 429, check the API "
                            f"account's credit balance.")
                else:
                    errors[0] = 0
                if not res.get("accept"):
                    if log:
                        log(path, url, rnd, res.get("reject_reason") or reason or "rejected")
                    continue
                if url in used_urls:
                    continue
                line = acquire.model_line(cand.get("title"))
                if used_lines is not None and line and line in used_lines:
                    continue                   # one of this batch already took it
                dup = phash_is_duplicate(res.get("phash"), used_hashes)
                if dup:
                    if log:
                        log(path, url, rnd, f"visual_duplicate_of:{dup}")
                    continue
                used_urls.add(url)
                used_hashes.append((res.get("phash"), url))
                if used_lines is not None and line:
                    used_lines.add(line)
                out.append(dict(res, query=query, round=rnd,
                                title=cand.get("title", "")[:90],
                                source=cand.get("source", ""),
                                reading=(reading or {}).get("id", "")))
                if len(out) >= want:
                    break
    return out


def root_lines(rows, root, reading=""):
    """Model lines already committed on one root, for `fill_path(used_lines=)`.
    Generic rows and each reading's rows are separate sets: a user's take is
    its own five images."""
    return {acquire.model_line(r.get("Title")) for r in rows
            if r["L1"] == root and (r.get("Reading") or "") == (reading or "")} - {""}


def _run(limit=None, start=0):
    from openai import OpenAI

    ring = acquire.keyring()
    if not ring.current:
        raise SystemExit("SERPER_API_KEY not found in the environment or .env")
    openai_key = acquire.load_key("OPENAI_API_KEY")
    if not openai_key:
        raise SystemExit("OPENAI_API_KEY not found in the environment or .env")
    client = OpenAI(api_key=openai_key)

    rows = load_rows()[start:]
    if limit:
        rows = rows[:limit]

    used_urls = load_exclusions()
    used_hashes, done, existing = [], set(), []
    exists = os.path.exists(OUT_TSV)
    if exists:
        with open(OUT_TSV, encoding="utf-8-sig") as f:
            rd = csv.DictReader(f, delimiter="\t")
            fields, existing = rd.fieldnames, list(rd)
        ensure_schema(existing, fields)
        counts = {}
        for r in existing:
            used_urls.add(r["Image_URL"])
            if r.get("Phash"):
                used_hashes.append((r["Phash"], r["Image_URL"]))
            if r.get("Reading"):
                continue          # a reading's image does not fill the generic path
            counts[(r["L1"], r["L2"])] = counts.get((r["L1"], r["L2"]), 0) + 1
        done = {k for k, c in counts.items() if c >= TARGET_PER_PATH}

    tally = {"filled": 0, "empty": 0, "skipped": 0}
    errors = [0]
    lines = {}                          # root -> model lines on its generic paths
    with open(OUT_TSV, "a" if exists else "w", newline="", encoding="utf-8-sig") as out_f, \
         open(REJECT_LOG, "a", encoding="utf-8") as rej_f, \
         open(FAILED_LOG, "a", encoding="utf-8") as fail_f:
        writer = csv.writer(out_f, delimiter="\t")
        if not exists:
            writer.writerow(OUT_FIELDS)

        def log(path, url, rnd, reason):
            rej_f.write(json.dumps({"path": path, "url": url, "round": rnd,
                                    "reason": reason}) + "\n")

        for i, row in enumerate(rows, 1):
            if (row["L1"], row["L2"]) in done:
                tally["skipped"] += 1
                continue
            try:
                if row["L1"] not in lines:
                    lines[row["L1"]] = root_lines(existing, row["L1"])
                got = fill_path(row, client, used_urls, used_hashes, ring=ring,
                                log=log, errors=errors, used_lines=lines[row["L1"]])
            except RuntimeError as e:
                if "vision calls failed" in str(e):
                    raise
                fail_f.write(json.dumps({"path": [row["L1"], row["L2"]],
                                         "error": str(e)}) + "\n")
                got = []
            for acc in got:
                writer.writerow(table_row(row, acc))
            out_f.flush()
            rej_f.flush()
            status = "FILLED" if got else "EMPTY"
            tally["filled" if got else "empty"] += 1
            r = got[0]["round"] if got else "-"
            print(f"[{i}/{len(rows)}] {status:6} {row['L1']}/{row['L2']}  round {r}")

    n = tally["filled"] + tally["empty"]
    print(f"\nfilled {tally['filled']}/{n}, already done {tally['skipped']}")
    return {"processed": len(rows), "filled": tally["filled"], "partial": 0,
            "empty": tally["empty"], "skipped": tally["skipped"],
            "fill_rate": (tally["filled"] / n) if n else None}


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
