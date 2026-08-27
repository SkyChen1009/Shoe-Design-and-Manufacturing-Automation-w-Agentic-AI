"""
Meshy image-to-3D client.

WHAT MESHY CAN AND CANNOT DO -- read this before wiring anything to it.

Meshy generates a mesh FROM AN IMAGE. It cannot be driven by the 61 numeric
parameters. So the chain is NOT "parameters -> mesh"; it is:

    exemplar image -> Meshy -> mesh (arbitrary scale)
                             -> measure the 61 parameters off it
                             -> SCALE to the user's last (absolute mm)
                             -> validate wall thickness against the printer

The parameters are MEASURED and VALIDATED, not authored. Authoring a shoe from
numbers needs a parametric CAD model, which this is not. What makes the output
"physical and true" is step 3: the mesh is scaled onto a last built from the
user's foot, so every millimetre is real even though the shape came from a photo.

`auto_size` IS DELIBERATELY OFF. Meshy will happily estimate a real-world size
from the picture; that estimate must never override the foot the user measured.
Scale comes from resolve_size.py, nowhere else.

This module lives in the Visual Design agent, outside KanseiTranslatorAgent/
on purpose: the agent-boundary invariant in selftest.py bans networking imports
there, and this is a network client. `mesh-design-spec` imports it across that
line.

API verified against docs.meshy.ai 2026-08-06.
Cost: 30 credits per task; +10 with texture guidance. Failed tasks refund.
"""
import os
import re
import json
import time
import base64
import hashlib
import requests

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
# Shared data root: walk up to the `.kansei_root` marker, so this file does not
# care how deeply its agent folder nests it.
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p
ENV_DIR = ROOT_DIR                    # `.env` is shared at the data root
MESH_DIR = os.path.join(SKILL_DIR, "meshes")
os.makedirs(MESH_DIR, exist_ok=True)
TASKS_FILE = os.path.join(MESH_DIR, "_tasks.jsonl")   # submitted task ids

BASE = "https://api.meshy.ai/openapi/v1/image-to-3d"
TERMINAL = ("SUCCEEDED", "FAILED", "CANCELED")
POLL_SECONDS = 5
POLL_TIMEOUT = 900          # 15 min; generation is typically 1-3


def load_key(name="MESHY_API_KEY"):
    v = os.environ.get(name)
    if v:
        return v
    p = os.path.join(ENV_DIR, ".env")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.lstrip().startswith("#"):
                    continue
                m = re.match(rf"^\s*{name}\s*=\s*(.+?)\s*$", line)
                if m:
                    return m.group(1).strip('"').strip("'")
    return None


def _headers(key):
    return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def submit(image_bytes, mime="image/png", key=None, *,
           target_formats=("glb", "stl"), should_texture=True,
           should_remesh=True, target_polycount=60000, topology="triangle",
           remove_lighting=True, image_enhancement=True):
    """Create an image-to-3D task. Returns the task id.

    `stl` is requested because it is the printable format; `glb` because it is
    what a viewer and a measurement pass want. `auto_size` is not passed at all
    -- its default is False and that is what we need.
    """
    key = key or load_key()
    if not key:
        raise RuntimeError("MESHY_API_KEY not found in environment or crawler/.env")
    b64 = base64.b64encode(image_bytes).decode()
    payload = {
        "image_url": f"data:{mime};base64,{b64}",
        "target_formats": list(target_formats),
        "should_texture": should_texture,
        "should_remesh": should_remesh,
        "target_polycount": target_polycount,
        "topology": topology,
        "remove_lighting": remove_lighting,
        "image_enhancement": image_enhancement,
        "origin_at": "bottom",      # a printable part sits on the bed
    }
    r = requests.post(BASE, headers=_headers(key), json=payload, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"meshy submit {r.status_code}: {r.text[:300]}")
    return r.json().get("result") or r.json().get("id")


def image_digest(image_bytes):
    """The identity of a request to Meshy is the IMAGE, not the name given to it."""
    return hashlib.sha256(image_bytes).hexdigest()


def _remember(stem, task_id, digest=None):
    """Record the task id the instant it exists.

    The credits are spent at SUBMIT. If the process then dies -- a DNS blip
    during polling is enough -- the work is finished on Meshy's side and
    completely unreachable from here without the id. Observed exactly that:
    `NameResolutionError` mid-poll on a task that had already SUCCEEDED with 30
    credits consumed.
    """
    if not stem:
        return
    try:
        with open(TASKS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps({"stem": stem, "task_id": task_id,
                                "digest": digest,
                                "at": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")
    except Exception:
        pass


def find_task(digest):
    """The most recent task recorded for THIS EXACT IMAGE, if any.

    KEYED ON CONTENT, NOT NAME. This used to look up by `stem`, which is derived
    from the kansei words -- so regenerating with the same words returned the
    PREVIOUS task and the newly designed image was never sent. The user saw a
    fresh design image paired with the old mesh, and nothing in the output said
    so, because a resumed task honestly reports 0 credits.

    A name is a label someone chose; a digest is what was actually submitted.
    Only the digest can answer "have I already paid for a mesh of this picture?"
    Rows written before digests were recorded carry `digest: null` and are
    therefore never matched -- they can still be recovered by hand from the
    file, but they can no longer silently satisfy a new request.
    """
    if not digest or not os.path.exists(TASKS_FILE):
        return None
    hit = None
    with open(TASKS_FILE, encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("digest") and r.get("digest") == digest:
                hit = r.get("task_id")
    return hit


def get(task_id, key=None, retries=4):
    """Fetch a task, tolerating transient network failure.

    A poll is a READ. Letting one failed read abort a paid generation was the
    bug: the task was fine, the DNS lookup was not.
    """
    key = key or load_key()
    last = None
    for attempt in range(retries):
        try:
            r = requests.get(f"{BASE}/{task_id}", headers=_headers(key), timeout=60)
            if r.status_code >= 400:
                raise RuntimeError(f"meshy get {r.status_code}: {r.text[:300]}")
            return r.json()
        except requests.RequestException as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"meshy get failed after {retries} attempts: {last}")


def wait(task_id, key=None, timeout=POLL_TIMEOUT, on_progress=None):
    """Poll until terminal. Returns the finished task object.

    Transient poll failures are survivable and do NOT end the wait -- only the
    overall timeout does. Anything else throws away work already paid for.
    """
    key = key or load_key()
    started = time.time()
    last, fails = None, 0
    while time.time() - started < timeout:
        try:
            t = get(task_id, key)
            fails = 0
        except RuntimeError as e:
            fails += 1
            if fails >= 6:
                raise RuntimeError(
                    f"meshy unreachable for ~{fails * POLL_SECONDS}s while task "
                    f"{task_id} was running. It is probably still fine: "
                    f"resume with meshy_client.get({task_id!r}). Original: {e}")
            time.sleep(POLL_SECONDS * 2)
            continue
        status, prog = t.get("status"), t.get("progress")
        if on_progress and (status, prog) != last:
            on_progress(status, prog)
            last = (status, prog)
        if status in TERMINAL:
            return t
        time.sleep(POLL_SECONDS)
    raise TimeoutError(f"meshy task {task_id} still {last} after {timeout}s. "
                       f"Resume with meshy_client.get({task_id!r})")


def download(task, fmt="stl", dest_dir=MESH_DIR, stem=None, retries=3):
    """Fetch one generated format to disk. Returns the path.

    Retried for the same reason polling is: the mesh is already paid for, and a
    transient failure here would discard it.
    """
    urls = task.get("model_urls") or {}
    url = urls.get(fmt)
    if not url:
        raise RuntimeError(f"task has no {fmt!r} output; has {sorted(urls)}")
    r = None
    for attempt in range(retries):
        try:
            r = requests.get(url, timeout=300)
            r.raise_for_status()
            break
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise RuntimeError(f"download {fmt} failed after {retries}: {e}")
            time.sleep(3 * (attempt + 1))
    stem = stem or task.get("id", "mesh")
    path = os.path.join(dest_dir, f"{stem}.{fmt}")
    with open(path, "wb") as f:
        f.write(r.content)
    return path


def generate(image_path, stem=None, formats=("glb", "stl"), key=None,
             verbose=True, resume=True):
    """One asset -> mesh files on disk. Costs 30 credits.

    `resume` first checks whether a task was already submitted for this stem and
    is still usable. Re-submitting after a crash spends another 30 credits for a
    mesh that already exists.
    """
    stem = stem or os.path.splitext(os.path.basename(image_path))[0]
    with open(image_path, "rb") as f:
        data = f.read()
    digest = image_digest(data)

    if resume:
        prior = find_task(digest)
        if prior:
            try:
                t = get(prior, key)
                if t.get("status") in ("PENDING", "IN_PROGRESS", "SUCCEEDED"):
                    if verbose:
                        print(f"  resuming task {prior} ({t.get('status')}) "
                              f"— same image, not re-submitting")
                    tid = prior
                    return _finish(tid, t, formats, stem, key, verbose,
                                   already=True, digest=digest)
            except Exception:
                pass                      # unreachable prior task: submit fresh

    mime = "image/png" if image_path.lower().endswith(".png") else "image/jpeg"
    tid = submit(data, mime, key, target_formats=formats)
    _remember(stem, tid, digest)          # BEFORE any wait: the credits are spent
    if verbose:
        print(f"  task {tid} submitted")

    def _p(status, prog):
        if verbose:
            print(f"    {status} {prog}%")

    t = wait(tid, key, on_progress=_p)
    return _finish(tid, t, formats, stem, key, verbose)


def _finish(tid, t, formats, stem, key, verbose, already=False, digest=None):
    """Wait out a resumed task if needed, then download. Shared by both paths."""
    if t.get("status") in ("PENDING", "IN_PROGRESS"):
        def _p(status, prog):
            if verbose:
                print(f"    {status} {prog}%")
        t = wait(tid, key, on_progress=_p)
    if t.get("status") != "SUCCEEDED":
        err = (t.get("task_error") or {}).get("message", "")
        raise RuntimeError(f"meshy task {tid} {t.get('status')}: {err}")
    out = {}
    for fmt in formats:
        try:
            out[fmt] = download(t, fmt, stem=stem)
        except Exception as e:
            if verbose:
                print(f"    ! {fmt}: {e}")
    return {"task_id": tid, "files": out,
            "credits": 0 if already else t.get("consumed_credits"),
            "resumed": already, "digest": digest,
            "thumbnail": t.get("thumbnail_url")}


if __name__ == "__main__":
    import sys, json
    if len(sys.argv) < 2:
        raise SystemExit("usage: meshy_client.py <asset.png> [--confirm]\n"
                         "  costs 30 Meshy credits per run")
    if "--confirm" not in sys.argv:
        raise SystemExit("refusing to spend credits without --confirm")
    print(json.dumps(generate(sys.argv[1]), indent=2))
