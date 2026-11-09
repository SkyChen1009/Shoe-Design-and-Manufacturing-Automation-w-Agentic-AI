"""
The Visual agent's tools, served to its live loop (runtime/agent.py).

Visual measures a shoe photo (extract_2d: silhouette + landmark readings +
the six components' appearance, cached) and records what can be used: the
APPEARANCE -- every component's shape, material (texture) and colour, 18
fields, required -- and the NUMBERS -- proportions, optional (admin,
2026-11-04). A photo Visual cannot read is replaced: Visual asks the
Translator for a photo LIKE IT, under the user's reading, with the user's
"Your take" picks and the photo itself as the examples, and measures that:
  appearance incomplete -> again until all 18 are there, no limit (admin:
                           "不要設定上限");
  numbers not usable    -> ONE round (admin: "數值失敗只試一輪"); a
                           replacement that measures takes the photo's place,
                           otherwise the photo stays and the proportions are
                           the corpus' averages.
Its verdicts are recorded in the session, where the Mesh agent reads them.
"""
import csv
import os
import sys

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
import agent as A  # noqa: E402
from mcp_server import tool  # noqa: E402

SID = os.environ.get("KANSEI_SESSION", "")


def _asset(asset):
    a = os.path.basename(asset)
    p = os.path.join(P.ASSETS, a)
    if not os.path.exists(p):
        raise FileNotFoundError(f"no asset {a}")
    return p


def _extract(asset, view):
    """The extraction (cached), or {"failed": why} when not even the shoe's
    outline could be read -- then every appearance field is missing."""
    import extract_2d as EX
    import acquire
    from openai import OpenAI
    path = _asset(asset)
    try:
        return EX.extract(path, OpenAI(api_key=acquire.load_key("OPENAI_API_KEY")),
                          view=(view or "near").lower())
    except Exception as e:
        return {"failed": f"{type(e).__name__}: {e}"[:300], "parameters": {}}


def source(asset):
    """Where a photo came from: its image-table row, or the replacement the
    Translator handed over in this session (never in the table)."""
    a = os.path.basename(asset)
    extra = (A.state(SID).get("exemplar_extras") or {}).get(a)
    if extra:
        return {k: extra.get(k) for k in ("root", "feature", "reading", "query", "title",
                                          "replaces")}
    with open(P.IMAGES_TSV, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r.get("Asset") == a:
                return {"root": r.get("L1"), "feature": r.get("L2"),
                        "reading": r.get("Reading") or None, "query": r.get("Query"),
                        "title": r.get("Title"), "shoes_in_photo": r.get("Shoe_Count")}
    return {}


def _replacement_task(asset, gaps, why_numbers=""):
    """The Translator's job for a photo Visual cannot read: a photo LIKE IT
    (the same feature, under THIS user's reading, a search like its own) that
    can be read -- every appearance field (`gaps`), or, with `why_numbers`,
    the proportions (one round)."""
    a = os.path.basename(asset)
    s = source(a)
    req = A.state(SID).get("design_request") or {}
    reading = req.get("reading") or s.get("reading")
    if gaps:
        parts = sorted({g.split(".")[0] for g in gaps})
        what = (f"its appearance: Visual could not read {', '.join(gaps)}, so these parts "
                f"must be clearly visible: {', '.join(parts)}. Keep going until one passes "
                "(no limit).")
    else:
        what = (f"its proportions: {why_numbers or 'they could not be measured'}. Find ONE "
                "shoe alone (never a pair, never worn), side or three-quarter view, the "
                "whole sole, heel and collar in frame. This is the ONE round for "
                "proportions (admin): if nothing passes, reply \"none\" -- do not search again.")
    return (
        "A replacement exemplar for the Mesh agent (Visual, admin rules 2026-11-04).\n"
        f"root: {s.get('root') or req.get('l1')}\nfeature: {s.get('feature')}\n"
        f"reading: {reading or '(none: generic)'}\n"
        f"the photo it replaces: {a} -- found with the query \"{s.get('query') or ''}\"\n"
        f"why: Visual cannot use {what}\n"
        f"The replacement must look LIKE THIS PHOTO and like the user's picks -- the same "
        f"colours, materials and kind of shoe -- but be one Visual can read. "
        f"`look_picks(root, reading, like=\"{a}\")` first (the picks, then this photo); "
        f"`new_pool(root, feature, reading, like=\"{a}\")` so vetting judges closeness to "
        "both; search like the query above, from what you see. Hand the one you choose "
        "over with `hand_exemplar` (never the image table, never the user's screen) and "
        "reply with its asset file name.")


@tool("Look at a photo (its cut-out, as the extraction sees it).",
      {"asset": "the asset file name"})
def look(asset):
    return {"asset": os.path.basename(asset), "_images": [_asset(asset)]}


@tool("""Measure a photo: the six components' shape, material (texture) and
colour (REQUIRED, 18 fields) and its proportions (landmarks read three times
by a vision model and checked against the silhouette; fractions of the shoe's
length; OPTIONAL). Cached. `view` is the vetting grade: full | near |
lateral. Returns `appearance_gaps` (the required fields it could not read --
empty means complete), `numbers_failed` when no proportion could be measured,
how much the three readings agreed (landmark_spread: 0 = all the same), the
readings rejected, what this view cannot show, and where the photo came from.""",
      {"asset": "the asset file name", "view?": "full | near | lateral (default near)"})
def extract(asset, view="near"):
    import extract_2d as EX
    ex = _extract(asset, view)
    out = {k: ex.get(k) for k in ("view", "facing", "landmark_spread", "readings_accepted",
                                  "readings_rejected", "unavailable_needs_other_view",
                                  "numbers_failed", "failed") if ex.get(k) is not None}
    out["parameters"] = ex.get("parameters") or {}
    out["appearance_gaps"] = EX.appearance_gaps(out["parameters"])
    out["source"] = source(asset)
    ov = ex.get("overlay")
    if ov and os.path.exists(os.path.join(P.ROOT, ov) if not os.path.isabs(ov) else ov):
        out["overlay"] = ov
    return out


@tool("""Look at the landmark overlay of a photo you extracted: where the
readings put the toe, heel, collar, eyelets and sole lines.""",
      {"asset": "the asset file name", "view?": "the view you extracted with"})
def look_overlay(asset, view="near"):
    ov = extract(asset, view).get("overlay")
    if not ov:
        raise FileNotFoundError("no overlay for this extraction (its numbers failed)")
    return {"_images": [ov if os.path.isabs(ov) else os.path.join(P.ROOT, ov)]}


@tool("""Record your verdict on a photo for the Mesh agent. The APPEARANCE
(18 fields) is counted here, not judged: complete -> the photo is a reference
for the design. `numbers_usable` is your judgement of its proportions (the
readings agree, the view shows the sole, the overlay is on the shoe; a pair
measures wrong). When the reply holds a `translator_job` -- the appearance is
incomplete (again until complete, no limit), or the numbers are not usable
(ONE round) -- `ask_agent("translator", translator_job)`, extract the photo
it hands over and record its verdict with `replaces`. A replacement that
can be read takes the photo's place.""",
      {"asset": "the asset file name",
       "numbers_usable": ("boolean", "trust its proportions"),
       "note": "why, in one sentence",
       "view?": "the view the extraction used",
       "replaces?": "the asset this photo replaces (one whose appearance was incomplete)"})
def verdict(asset, numbers_usable, note, view="near", replaces=None):
    import extract_2d as EX
    a = os.path.basename(asset)
    ex = _extract(a, view)
    gaps = EX.appearance_gaps(ex.get("parameters") or {})
    numbers = bool(numbers_usable) and not ex.get("numbers_failed") and not ex.get("failed")
    vis = A.state(SID).get("visual") or {}
    prev = vis.get(os.path.basename(replaces)) if replaces else None
    asked = (prev or {}).get("asked")              # why the replaced photo was replaced
    rec = {"usable": not gaps, "numbers_usable": numbers, "appearance_gaps": gaps,
           "note": str(note)[:300], "view": (view or "near").lower(),
           # one proportions round per chain of replacements
           "numbers_tried": bool((prev or {}).get("numbers_tried")) or asked == "numbers"}
    if replaces:
        rec["replaces"] = os.path.basename(replaces)
    if asked == "numbers" and (gaps or not numbers):
        # the one round failed: the replaced photo stays the reference and the
        # proportions are the corpus' averages (admin: "數值失敗只試一輪")
        rec["usable"] = False
        rec["note"] += " | the one proportions round failed: the replaced photo stays"
    elif prev is not None and rec["usable"]:
        prev["usable"] = False                     # the replacement takes its place
        prev["replaced_by"] = a
    reply = {"recorded": a, "reference": rec["usable"], "numbers_usable": numbers}
    if gaps and asked != "numbers":
        rec["asked"] = "appearance"
        reply.update(appearance_gaps=gaps, translator_job=_replacement_task(a, gaps),
                     next="ask_agent('translator', translator_job), then extract and "
                          "verdict the photo it hands over (replaces=this asset)")
    elif rec["usable"] and not numbers and not rec["numbers_tried"]:
        rec["asked"] = "numbers"
        why = ex.get("numbers_failed") or ex.get("failed") or str(note)
        reply.update(translator_job=_replacement_task(a, [], why),
                     next="ONE round: ask_agent('translator', translator_job); extract and "
                          "verdict what it hands over (replaces=this asset). It replies "
                          "\"none\" -> this photo stays, proportions from the corpus.")
    elif asked == "numbers" and not rec["usable"]:
        reply["next"] = (f"keep {rec['replaces']} as the reference; the proportions come "
                         "from the corpus' averages")
    vis[a] = rec
    if prev is not None:
        vis[rec["replaces"]] = prev
    A.update(SID, visual=vis)
    return reply
