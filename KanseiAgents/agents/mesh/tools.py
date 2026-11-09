"""
The Mesh agent's tools, served to its live loop (runtime/agent.py).

Mesh turns the user's chosen paths and size into a printable shoe: it picks
the exemplars, has Visual measure them, builds the brief, generates the design
image, has Meshy make the mesh, fits the user's last inside and cuts the
cavity. Every step reports what it measured; whether to accept, run a step
again differently, make a new design or ask the admin is Mesh's decision.

KANSEI_ADMIN_BLENDER=1 in .env (the admin checking): every cavity cut opens
Blender's window on the finished shoe. KANSEI_DRY_RUN=1: every paid step is refused.

PAID STEPS HAVE A HARD LIMIT (admin, 2026-10-30): at most MAX_DESIGNS design
images and MAX_DESIGNS meshes per selection. The tools refuse beyond that;
only the admin can allow more. A design whose mesh the cavity could not make
deliverable is not counted (admin, 2026-11-03: "如果是因為切出空腔的限制而無法
生成，可不限三次，可持續生成至3D model 完整生成出來").
"""
import csv
import json
import os
import sys
import time

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
import agent as A  # noqa: E402
from mcp_server import tool  # noqa: E402

SID = os.environ.get("KANSEI_SESSION", "")
MAX_DESIGNS = 3            # per selection (admin, 2026-10-30)
MAX_FITS = 4               # cavity runs per design (free, ~30 s each)
EXEMPLARS = 6              # the most a design draws on
LAST_OBJ = os.path.join(P.ROOT, "..", "shoe-last-template.obj")
OUTSOLES = os.path.join(P.GENERATED, "outsoles")   # <design>/cNN.png: outsole candidates
MAX_VIEW_SETS = 2          # sets of front / back / bottom views per design (paid)
OUTSOLE_FETCH = 20         # candidates downloaded per query (all a query returns: downloads are free)


def _req():
    r = A.state(SID).get("design_request")
    if not r:
        raise ValueError("no design has been requested in this session")
    return r


def _book():
    """This selection's designs: {"designs": [...], "images": n, "meshes": n}."""
    r = _req()
    return (A.state(SID).get("design_book") or {}).get(r["sig"]) or \
        {"designs": [], "images": 0, "meshes": 0}


def _save_book(b):
    st = A.state(SID)
    books = st.get("design_book") or {}
    books[_req()["sig"]] = b
    A.update(SID, design_book=books)


def feedback(sig=None):
    """The user's feedback on this selection's designs (developer mode, admin
    2026-11-05: "形狀、顏色、材質"), oldest first: [{design, stage ("2d": on
    its image, "3d": on its 3D model), shape, colour, material, time}] --
    kept by the server as it arrives."""
    sig = sig or _req()["sig"]
    return [f for f in A.state(SID).get("design_feedback") or [] if f.get("sig") == sig]


def _fb_line(f):
    parts = [f"{k}: {f[k]}" for k in ("shape", "colour", "material") if f.get(k)]
    seen = "the 3D model of " if f.get("stage") == "3d" else ""
    return f"- on {seen}{f.get('design') or 'the design'}: " + "; ".join(parts) if parts else ""


def feedback_block(fbs):
    """The feedback as one paragraph of the brief: the newest first, every
    earlier one still standing unless a newer one says otherwise."""
    lines = [x for x in (_fb_line(f) for f in reversed(fbs or [])) if x]
    if not lines:
        return ""
    return ("THE USER'S FEEDBACK on the designs shown to them (newest first; it overrides "
            "the references and the earlier wording where they conflict):\n" + "\n".join(lines))


def feature_notes():
    """The user's words on the features they chose (developer mode, admin
    2026-11-05: written under each chosen feature's image), oldest first."""
    r = _req()
    sel = set(r.get("l2") or [])
    return [f for f in A.state(SID).get("feature_feedback") or []
            if f.get("root") == r["l1"] and f.get("l2") in sel and f.get("text")]


def feature_block(notes):
    if not notes:
        return ""
    return ("THE USER'S OWN WORDS ON THE FEATURES THEY CHOSE (why they chose each; where a "
            "reference disagrees, follow the user):\n"
            + "\n".join(f"- {n['l2']}: {n['text']}" for n in notes))


def _start_parts(d):
    """The design's six parts, each on its own (developer mode, admin
    2026-11-05: for every design image; six paid images), in a background job
    of their own: Mesh goes on, and a Mesh run stopped for the user's
    feedback leaves them to finish."""
    import jobs
    if os.environ.get("KANSEI_DRY_RUN"):
        return None
    r = _req()
    return jobs.start("parts", f"parts_{d['id']}", design=d["id"], image=d["image_path"],
                      session=SID, root=r["l1"], sig=r["sig"])


def _finish(d, gen, client):
    """The photo check, the cut-out and the page for a new design image `gen`;
    the design is added to the book and its parts started."""
    from prune import prune
    import synthesize_image as SY
    verdict = SY.vet(gen["bytes"], client)
    d["photo_check"] = verdict.get("reject_reason") or "passed"
    if verdict.get("reject_reason") is None:
        png, pinfo = prune(gen["bytes"], background_uniform=True,
                           expect_shoes=verdict["shoe_count"])
        if png is None:
            d["photo_check"] = f"could not cut out: {pinfo.get('reason')}"
        else:
            d["asset_path"] = os.path.join(SY.OUT_DIR, d["id"] + ".pruned.png")
            with open(d["asset_path"], "wb") as f:
                f.write(png)
            _ui("design", image="/generated/" + os.path.basename(gen["path"]), design=d["id"])
    b = _book()
    b["designs"].append(d)
    _save_book(b)
    if d.get("asset_path"):
        _start_parts(d)
    return b


def _limit():
    """MAX_DESIGNS, plus one for each piece of feedback the user sent on a
    design (admin 2026-11-05: each one asks for the next design -- the
    user's own request, not Mesh's retry)."""
    return MAX_DESIGNS + int((A.state(SID).get("design_regen") or {}).get(_req()["sig"], 0))


def _cavity_failed(d):
    """Its mesh was fitted and no fit passed the delivery checks."""
    fits = d.get("fits") or []
    return bool(d.get("glb")) and bool(fits) and not any(f.get("deliverable") for f in fits)


def _used(b, what):
    """Design images or meshes counted against MAX_DESIGNS: not those of a
    design the cavity failed."""
    return b[what] - sum(1 for d in b["designs"] if _cavity_failed(d))


def _design(b, design):
    d = next((d for d in b["designs"] if d["id"] == design), None)
    if not d:
        raise ValueError(f"no design {design!r} in this selection: "
                         f"{[x['id'] for x in b['designs']]}")
    return d


def _last():
    from resolve_size import resolve, foot_for_size, medium_width
    r = _req()
    L = foot_for_size(float(r["us_size"]))
    return resolve(L, medium_width(L), r["collar"], "athletic")


def _ui(action, **kw):
    r = _req()
    A.emit(SID, "ui", action=action, root=r["l1"], sig=r["sig"], **kw)


def _admin_blender():
    """KANSEI_ADMIN_BLENDER=1 in the environment or in .env (an environment
    variable alone never reached a server started another way, 2026-11-03)."""
    import meshy_client
    return (meshy_client.load_key("KANSEI_ADMIN_BLENDER") or "").strip() not in ("", "0")


def _paid(what):
    """Refuse a paid step in a dry run (the admin's tests: KANSEI_DRY_RUN=1)."""
    if os.environ.get("KANSEI_DRY_RUN"):
        raise PermissionError(f"dry run: {what} is not made (it costs money)")


def _client():
    import acquire
    from openai import OpenAI
    return OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))


# ── the request and the exemplars ──────────────────────────────────────
@tool("""The design the user asked for: their words (root, features), their
reading, size and collar -- and what this selection has used of its limit
(design images and meshes, MAX 3 each; a design whose mesh failed the cavity's
delivery checks is not counted), the designs made so far, and Visual's
verdicts on the exemplars.""")
def get_request():
    b = _book()
    return {"request": _req(), "limit_per_selection": _limit(),
            "user_feedback": feedback(),
            "images_used": _used(b, "images"), "meshes_used": _used(b, "meshes"),
            "failed_at_the_cavity": sum(1 for d in b["designs"] if _cavity_failed(d)),
            "designs": b["designs"], "visual_verdicts": A.state(SID).get("visual") or {}}


@tool("""Candidate exemplars for this request: the image-table photos on the
chosen features, ranked -- an image of the user's reading before a generic
one, then three-quarter views (full, near, lateral). Each with its SD score
(how strongly it carries its feature word among its siblings; reference
only) and how many shoes the original photo showed (a pair measures wrong).
Replacements Visual had the Translator find in this session (admin
2026-11-04; in no table) are listed with `replaces`.""")
def exemplars():
    r = _req()
    sel = set(r.get("l2") or [])
    cand = []
    with open(P.IMAGES_TSV, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            if not row.get("Asset") or row["L1"] != r["l1"] or row["L2"] not in sel:
                continue
            if not os.path.exists(os.path.join(P.ASSETS, row["Asset"])):
                continue
            mine = 0 if r.get("reading") and row.get("Reading") == r["reading"] else 1
            if mine and row.get("Reading"):
                continue                   # another user's take
            view = (row.get("View_Quality") or "near").lower()
            cand.append((mine, {"full": 0, "near": 1, "lateral": 2}.get(view, 3), {
                "feature": row["L2"], "asset": row["Asset"], "view": view,
                "shoes_in_photo": row.get("Shoe_Count", ""),
                "of_this_reading": not mine, "sd_score": row.get("SD_Score", ""),
                "sd_rank": row.get("SD_Rank", ""), "title": row.get("Title", "")[:70]}))
    for a, e in (A.state(SID).get("exemplar_extras") or {}).items():
        if e.get("root") != r["l1"] or e.get("feature") not in sel \
                or not os.path.exists(os.path.join(P.ASSETS, a)):
            continue
        mine = 0 if e.get("reading") and e["reading"] == r.get("reading") else 1
        view = (e.get("view") or "near").lower()
        cand.append((mine, {"full": 0, "near": 1, "lateral": 2}.get(view, 3), {
            "feature": e["feature"], "asset": a, "view": view,
            "shoes_in_photo": e.get("shoes_in_photo", ""), "of_this_reading": not mine,
            "replaces": e.get("replaces"), "title": (e.get("title") or "")[:70]}))
    cand.sort(key=lambda x: (x[0], x[1]))
    return {"exemplars": [c for *_k, c in cand][:12]}


def _reading(r):
    """What the user's reading means and does not mean (their Your take), for
    the brief's colours and materials; None for a generic request."""
    if not r.get("reading"):
        return None
    import poll as PL
    p = os.path.join(PL.root_dir(r["l1"]), "readings", r["reading"] + ".json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    return {"means": d.get("means") or [], "not_means": d.get("not_means") or []}


@tool("Look at an exemplar photo, or at a design image you made.",
      {"asset?": "an exemplar asset file name", "design?": "a design id"})
def look(asset=None, design=None):
    if design:
        return {"design": design, "_images": [_design(_book(), design)["image_path"]]}
    p = os.path.join(P.ASSETS, os.path.basename(asset or ""))
    if not os.path.exists(p):
        raise FileNotFoundError(f"no asset {asset}")
    return {"asset": asset, "_images": [p]}


def _entries(assets):
    """(label, weight, params, numbers_usable) per asset whose APPEARANCE Visual
    found complete (admin 2026-11-04: shape, material and colour of all six
    components required; the numbers optional), in the order given (best
    first). Only entries with numbers_usable feed the proportions."""
    import extract_2d as EX
    vis = A.state(SID).get("visual") or {}
    ex, missing = [], []
    for a in assets:
        a = os.path.basename(a)
        v = vis.get(a)
        if not v:
            missing.append(a)
            continue
        if not v["usable"]:
            continue
        got = EX.extract(os.path.join(P.ASSETS, a), None, view=v["view"])  # cached by Visual
        ex.append((a, round(1.0 / (1 + 0.5 * len(ex)), 3), got.get("parameters") or {},
                   bool(v.get("numbers_usable", v["usable"]))))
    if missing:
        raise ValueError(f"Visual has not checked {missing}: ask it to extract them "
                         f"and record a verdict first")
    return ex


@tool("""Combine the parameters of the exemplars you chose (best first; each
must have Visual's 'usable' verdict) into one design: a weighted value per
parameter, the conflicts between exemplars, and how the result differs from
the corpus and from the designs made for other words.""",
      {"assets": ("array", "exemplar asset file names, best first, at most 6")})
def aggregate(assets):
    import aggregate as AG
    import diversity as DV
    from repair_params import repair
    entries = [e[:3] for e in _entries(list(assets)[:EXEMPLARS]) if e[3]]
    if not entries:
        raise ValueError("no exemplar among those has proportions Visual could trust: "
                         "generate_design uses the corpus' averages for them")
    params, rep = AG.aggregate(entries, corpus=AG.corpus_stats())
    params, repairs = repair(params, _req()["collar"])
    num = {k: v for k, v in params.items() if isinstance(v, (int, float))}
    return {"used": [e[0] for e in entries], "parameters": num,
            "conflicts": (rep or {}).get("conflicts", []), "repairs": repairs,
            "differentiation": AG.differentiation(entries),
            "vs_other_designs": DV.check(_req()["words"], num)}


# ── paid steps ─────────────────────────────────────────────────────────
@tool("""PAID (one image generation). Make a design image from the chosen
exemplars: the brief (words, proportions, the references' shared and own
features, materials and colours from the references) plus up to 3 exemplar
photos as references. The
image then faces the same photo checks as a crawled one and is cut out for
Meshy. `extra` adds one paragraph to the brief -- for a new attempt, say what
to change and why. Refused beyond 3 per selection, not counting designs
whose mesh failed the cavity's delivery checks. The user sees the image as
soon as it passes. Every exemplar whose appearance Visual found complete goes
as a reference, its six components' shape, material and colour written into
the brief with the user's reading; the proportions come from those whose
numbers Visual trusted, or else the corpus' averages (`parameters_from`).""",
      {"assets": ("array", "exemplar asset file names, best first (must have Visual's verdict)"),
       "extra?": "an added instruction for this attempt"})
def generate_design(assets, extra=""):
    import synthesize_image as SY
    import aggregate as AG
    from repair_params import repair
    _paid("a design image")
    b = _book()
    if _used(b, "images") >= _limit():
        raise PermissionError(f"this selection has used its {_limit()} design images "
                              f"(not counting those the cavity failed): "
                              f"use request_approval for more")
    r = _req()
    entries = _entries(list(assets)[:EXEMPLARS])
    if not entries:
        raise ValueError("no exemplar among those has a complete appearance: ask Visual "
                         "(it has the Translator find replacements until one has)")
    corpus = AG.corpus_stats()
    measured = [e[:3] for e in entries if e[3]]
    if measured:
        params, _rep = AG.aggregate(measured, corpus=corpus)
        source = "exemplars" + ("" if len(measured) == len(entries) else
                                f" ({len(measured)} of {len(entries)} measured; the others "
                                f"give their appearance only)")
    else:
        # no proportions to trust (minimal / streamlined, 2026-11-03: a pair, a
        # wrong overlay): the photos still give the look; the numbers are the
        # corpus' means
        params = {k: v[0] for k, v in corpus.items()}
        source = "corpus means (no exemplar measurable; the photos give the appearance)"
    refs = [os.path.join(P.ASSETS, e[0]) for e in entries]
    # appearance always; numbers only where Visual trusted them
    ref_params = [p if ok else {k: v for k, v in p.items() if not isinstance(v, (int, float))}
                  for _a, _w, p, ok in entries]
    params, _repairs = repair(params, r["collar"])
    last = _last()
    stem = ("design_" + "_".join(r["words"])[:48].replace(" ", "-")
            + time.strftime("_%Y%m%d-%H%M%S"))
    client = _client()
    b["images"] += 1                       # counted before the call: the money is spent
    _save_book(b)
    fbs = feedback()
    brief_extra = "\n\n".join(x for x in (extra or "", feature_block(feature_notes()),
                                          feedback_block(fbs)) if x)
    gen = SY.generate(r["words"], params, last, client, extra=brief_extra, stem=stem,
                      refs=refs, ref_params=ref_params, reading=_reading(r))
    d = {"id": stem, "image_path": gen["path"], "assets": [os.path.basename(x) for x in refs],
         "extra": extra or "", "feedback_used": len(fbs), "parameters_from": source,
         "parameters": {k: v for k, v in params.items() if isinstance(v, (int, float))}}
    b = _finish(d, gen, client)
    return {"design": stem, "photo_check": d["photo_check"], "parameters_from": source,
            "feedback_used": len(fbs),
            "images_left": _limit() - _used(b, "images"), "_images": [gen["path"]]}


ANALYSE = """The image is a sneaker design the user is looking at. They gave this
feedback on it -- by part of the design (shape, colour, material), on the 2D
image or on the 3D model built from it -- the newest first; a newer entry
overrides an older one where they disagree:
{feedback}

Turn the feedback into concrete edits of THIS image: for each component that
must change (upper, vamp and tongue, toe box, heel counter and collar,
eyelets and lacing, sole), what exactly it becomes -- the shape, the colour,
the material. Change nothing the user did not ask for. Then list what must
stay as it is.

Return JSON only: {{"changes": ["<component>: <what it becomes>", ...],
"keep": ["<what stays>", ...]}}"""


@tool("""PAID (one image generation). The user's feedback on a design they saw
(developer mode: its 2D image or its 3D model, under shape, colour and
material) -> the next design: THAT design changed as they asked, not a new
one from the references. Their feedback on it is analysed against the image
into concrete edits (`changes`, `keep`), and the design is drawn again with
those changes only. Then the same photo check as generate_design, the user
sees it at once, and its parts are made. Counts against the selection's
limit like generate_design (each piece of feedback gave the limit one more).
The outsole the revised design's views used is offered again
(`outsole_of_the_revised`): make_views can take it without a new search.""",
      {"design": "the design the user's feedback is on"})
def revise_design(design):
    import shutil
    import llm
    import synthesize_image as SY
    _paid("a design image")
    b = _book()
    if _used(b, "images") >= _limit():
        raise PermissionError(f"this selection has used its {_limit()} design images "
                              f"(not counting those the cavity failed): "
                              f"use request_approval for more")
    base = _design(b, design)
    fbs = [f for f in feedback() if f.get("design") == design]
    if not fbs:
        raise ValueError(f"the user gave no feedback on {design}: {[f.get('design') for f in feedback()]}")
    lines = "\n".join(x for x in (_fb_line(f) for f in reversed(fbs)) if x)
    try:
        with open(base["image_path"], "rb") as f:
            got = llm.ask_json(ANALYSE.format(feedback=lines), images=[(f.read(), "image/png")])
        changes = [str(x) for x in got.get("changes") or [] if str(x).strip()]
        keep = [str(x) for x in got.get("keep") or [] if str(x).strip()]
        analysed = True
    except Exception:
        changes, keep, analysed = [x[2:] for x in lines.splitlines()], [], False
    if not changes:
        changes = [x[2:] for x in lines.splitlines()]
    r = _req()
    stem = ("design_" + "_".join(r["words"])[:48].replace(" ", "-")
            + time.strftime("_%Y%m%d-%H%M%S"))
    client = _client()
    b["images"] += 1                       # counted before the call: the money is spent
    _save_book(b)
    gen = SY.revise(base["image_path"], changes, keep, client, stem)
    src = os.path.join(OUTSOLES, design)
    if os.path.isdir(src):                 # its outsole candidates, for make_views
        shutil.copytree(src, os.path.join(OUTSOLES, stem), dirs_exist_ok=True)
    d = {"id": stem, "image_path": gen["path"], "assets": base.get("assets") or [],
         "revised_from": design, "changes": changes, "keep": keep,
         "feedback_used": len(feedback()), "parameters_from": base.get("parameters_from"),
         "parameters": base.get("parameters") or {}, "outsoles": base.get("outsoles") or [],
         "extra": ""}
    b = _finish(d, gen, client)
    return {"design": stem, "revised_from": design, "photo_check": d["photo_check"],
            "changes": changes, "keep": keep, "analysed": analysed,
            "outsole_of_the_revised": (base.get("outsole") or {}).get("candidate"),
            "images_left": _limit() - _used(b, "images"), "_images": [gen["path"]]}


@tool("""Search outsoles for a design (Serper, two text queries -- the user's
kansei words + "sneaker outsole" / "sneaker sole bottom view"; never a
reverse image search: admin 2026-11-03). Each photo is cut from its
background, turned lengthwise and measured: `usable` when it is long and
narrow enough to be a sole seen from below. Returns them, usable first in
the order found, and a contact sheet: drop any with a brand logo or
lettering, or that is not a sole from below; choose the one whose kind of
sole suits the design. Run after generate_design, before make_views.""",
      {"design": "the design id"})
def find_outsoles(design):
    import acquire
    import outsole as OS
    from PIL import Image, ImageDraw
    b = _book()
    d = _design(b, design)
    if not d.get("asset_path"):
        raise ValueError(f"design {design} did not pass its photo check: {d['photo_check']}")
    r = _req()
    words = " ".join(list(r.get("l2") or []) + [r["l1"]])
    folder = os.path.join(OUTSOLES, design)
    os.makedirs(folder, exist_ok=True)
    key = acquire.load_key("SERPER_API_KEY")
    cands, seen = [], set()
    for q in (f"{words} sneaker outsole", f"{words} sneaker sole bottom view"):
        imgs, _cached = acquire.serper_search(q, key, num=20)
        metas = [{"url": i["imageUrl"], "title": i.get("title", ""), "source": i.get("source", ""),
                  "query": q} for i in imgs if i.get("imageUrl") and i["imageUrl"] not in seen]
        seen.update(m["url"] for m in metas)
        for m in acquire.fetch_batch(metas[:OUTSOLE_FETCH]):
            if not m.get("bytes"):
                continue
            n = f"c{len(cands) + 1:02d}"
            raw = os.path.join(folder, n + ".img")
            with open(raw, "wb") as f:
                f.write(m["bytes"])
            try:
                prep = OS.prepare(raw, os.path.join(folder, n + ".png"))
            except Exception as e:                     # an image PIL cannot read
                prep = {"usable": False, "reason": f"unreadable: {e}"}
            cands.append({"candidate": n, "title": m["title"][:80], "source": m["source"],
                          "url": m["url"], "query": q, "usable": prep["usable"],
                          "reason": prep.get("reason"), "aspect": prep.get("aspect")})
    cands.sort(key=lambda c: not c["usable"])
    usable = [c for c in cands if c["usable"]]
    tiles = []
    for c in usable[:16]:
        im = Image.open(os.path.join(folder, c["candidate"] + ".png"))
        im.thumbnail((300, 150))
        t = Image.new("RGB", (300, 175), "white")
        t.paste(im, (0, 0))
        ImageDraw.Draw(t).text((4, 157), c["candidate"], fill="black")
        tiles.append(t)
    out = {"design": design, "searched": words, "found": len(cands), "usable": len(usable),
           "candidates": cands}
    if tiles:
        sheet = os.path.join(folder, "candidates.png")
        S = Image.new("RGB", (300 * 4, 175 * ((len(tiles) + 3) // 4)), "white")
        for i, t in enumerate(tiles):
            S.paste(t, ((i % 4) * 300, (i // 4) * 175))
        S.save(sheet)
        out["_images"] = [sheet]
    b = _book()
    _design(b, design)["outsoles"] = cands
    _save_book(b)
    return out


@tool("""PAID (three image generations). The design seen from the front, from
behind and from below, for Meshy (admin 2026-11-03: multi-image-to-3D, so the
outsole and the back are not guessed from one side view). The view from below
takes its tread from the outsole you chose (find_outsoles), in the design's
own sole colours, its logos left out. FOR MESHY ONLY: the user never sees these
views. Look at what comes back: the same shoe in every view (shape, colours,
details), each whole on white, the tread from below; a view that is not the
same shoe -> run again with `extra` naming what differs. At most 2 sets per
design. Then make_mesh.""",
      {"design": "the design id", "outsole": "the chosen candidate from find_outsoles, e.g. c03",
       "extra?": "for a second set: what to keep the same"})
def make_views(design, outsole, extra=""):
    import synthesize_image as SY
    from prune import prune
    b = _book()
    d = _design(b, design)
    if not d.get("asset_path"):
        raise ValueError(f"design {design} did not pass its photo check: {d['photo_check']}")
    if d.get("glb"):
        raise PermissionError(f"{design} already has its mesh: views are made before make_mesh")
    c = next((c for c in d.get("outsoles") or [] if c["candidate"] == outsole), None)
    if not c or not c["usable"]:
        raise ValueError(f"{outsole} is not a usable outsole of {design}: run find_outsoles")
    if d.get("view_sets", 0) >= MAX_VIEW_SETS:
        raise PermissionError(f"{MAX_VIEW_SETS} sets of views already made for {design}")
    _paid("three view images")
    d["view_sets"] = d.get("view_sets", 0) + 1
    _save_book(b)
    client = _client()
    sole = os.path.join(OUTSOLES, design, outsole + ".png")
    views, shown = {}, []
    for v in SY.VIEWS:
        g = SY.generate_view(d["image_path"], v, client, design, outsole_png=sole, extra=extra)
        png, info = prune(g["bytes"], background_uniform=True, expect_shoes=1)
        if png is None:
            views[v] = {"image": g["path"], "cut_out": None, "problem": info.get("reason")}
        else:
            cut = os.path.splitext(g["path"])[0] + ".pruned.png"
            with open(cut, "wb") as f:
                f.write(png)
            views[v] = {"image": g["path"], "cut_out": cut}
        shown.append(g["path"])
    b = _book()
    d = _design(b, design)
    d["views"] = views
    d["outsole"] = {"candidate": outsole, "source": c["url"], "title": c["title"]}
    _save_book(b)
    return {"design": design, "outsole": outsole,
            "views": {v: (x["problem"] if x.get("problem") else "ok") for v, x in views.items()},
            "_images": [d["image_path"]] + shown}


@tool("""PAID (30 Meshy credits). Make the 3D mesh of a design whose photo
check passed, scaled to the user's last length -- from the design and its
views (make_views) when they are made: multi-image-to-3D, the design first;
from the design alone otherwise. Refused beyond 3 per selection, not counting
designs whose mesh failed the cavity's delivery checks. The user sees the 3D
model as soon as it is ready.""",
      {"design": "the design id"})
def make_mesh(design):
    import meshy_client
    from scale_mesh import scale_to_last
    b = _book()
    d = _design(b, design)
    if not d.get("asset_path"):
        raise ValueError(f"design {design} did not pass its photo check: {d['photo_check']}")
    if d.get("glb"):
        return {"design": design, "already": True, "glb_url": d["glb_url"]}
    _paid("a mesh")
    if _used(b, "meshes") >= _limit():
        raise PermissionError(f"this selection has used its {_limit()} meshes "
                              f"(not counting those the cavity failed): "
                              f"use request_approval for more")
    b["meshes"] += 1
    _save_book(b)
    images = [d["asset_path"]] + [x["cut_out"] for x in (d.get("views") or {}).values()
                                  if x.get("cut_out")]
    m = meshy_client.generate(images if len(images) > 1 else images[0], stem=design,
                              formats=("glb", "stl"), verbose=False)
    glb = m.get("files", {}).get("glb")
    if not glb:
        raise RuntimeError(f"Meshy returned no mesh: {str(m)[:200]}")
    d["glb"] = glb
    d["glb_url"] = f"/mesh/{os.path.basename(glb)}?v={m.get('task_id', '')}"
    out = {"design": design, "credits": m.get("credits"), "resumed": bool(m.get("resumed")),
           "from_views": len(images)}
    if m["files"].get("stl"):
        sc = scale_to_last(m["files"]["stl"], _last())
        out["physical_mm"], out["facets"] = sc.get("physical_mm"), sc.get("facets")
    b = _book()
    _design(b, design).update(glb=d["glb"], glb_url=d["glb_url"], mesh_views=len(images))
    _save_book(b)
    _ui("mesh", glb_url=d["glb_url"])
    return out


# ── free steps ─────────────────────────────────────────────────────────
@tool("""Carve the outsole's tread into a design's mesh (Blender, ~1 min, free;
admin 2026-11-03: "把紋路刻上去"). Meshy keeps the bottom view's outline but
leaves the sole's face flat: the lugs of the hidden bottom view stay on the
ground, the ground between them sinks 1.2 mm, a 4 mm rim stays whole. The
shoe's size does not change and the last's room is never reached. Run it
after make_mesh and BEFORE fit_cavity (the fit is cut from the carved mesh).
Returns what it measured and the carved underside to look at; ok False keeps
the mesh as Meshy made it.""",
      {"design": "the design id"})
def carve_tread(design):
    import tread
    from cavity import WALL_MM
    b = _book()
    d = _design(b, design)
    if not d.get("glb"):
        raise ValueError(f"design {design} has no mesh yet")
    if d.get("tread"):
        return {"design": design, "already": True, "tread": d["tread"]}
    if d.get("fits"):
        raise ValueError(f"design {design} is already fitted: the tread is carved before fit_cavity")
    view = ((d.get("views") or {}).get("bottom") or {}).get("image")
    if not view or not os.path.exists(view):
        raise ValueError(f"design {design} has no bottom view (make_views)")
    out = os.path.splitext(d["glb"])[0] + ".tread.glb"
    rep = tread.run(d["glb"], view, out, _last()["last_length_mm"] + 2 * WALL_MM)
    keep = {k: rep.get(k) for k in ("ok", "reason", "mask", "outline_iou", "view_flipped",
                                    "recessed_mm2", "ground_kept_share", "size_change_mm",
                                    "depth_mm", "rim_mm")}
    shown = [x for x in (rep.get("mask_preview"), os.path.splitext(out)[0] + ".bottom.png")
             if x and os.path.exists(x)]
    if not rep.get("ok"):
        return {"design": design, **keep, "mesh": "kept as Meshy made it", "_images": shown}
    b = _book()
    d = _design(b, design)
    d["glb_meshy"] = d["glb"]
    d["glb"] = out
    d["glb_url"] = f"/mesh/{os.path.basename(out)}?v={int(os.path.getmtime(out))}"
    d["tread"] = {k: keep[k] for k in ("outline_iou", "recessed_mm2", "ground_kept_share", "depth_mm")}
    _save_book(b)
    _ui("mesh", glb_url=d["glb_url"])
    return {"design": design, **keep, "_images": shown}


@tool("""Fit the user's last inside a design's mesh and cut the cavity
(Blender, ~30 s, free). The mesh is never stretched: the last is shrunk to
what the shoe holds with a 5 mm wall, length first. Returns how much of the
last fitted (length / width / height %), the walls that fail, holes punched
as eyelets, and whether the cut shoe is printable. `seat`: footbed (the last
stands on the design's footbed, default) or sole (15 mm above the bottom).
Up to 4 runs per design.""",
      {"design": "the design id", "seat?": "footbed | sole"})
def fit_cavity(design, seat="footbed"):
    import cavity
    b = _book()
    d = _design(b, design)
    if not d.get("glb"):
        raise ValueError(f"design {design} has no mesh yet")
    fits = d.setdefault("fits", [])
    if len(fits) >= MAX_FITS:
        raise PermissionError(f"{MAX_FITS} fits already run on {design}")
    r, last = _req(), _last()
    seat = seat if seat in ("footbed", "sole") else "footbed"
    out = os.path.join(P.MESHES, f"{design}.cavity_US{float(r['us_size']):g}_{r['collar']}_{seat}")
    rep = cavity.run(d["glb"], LAST_OBJ, out, size=float(r["us_size"]), collar=r["collar"],
                     seat=seat, last_mm=last["last_length_mm"])
    if _admin_blender() and os.path.exists(out + ".blend"):
        # the admin checking (admin, 2026-11-03): the cut shoe, whole, in Blender's
        # window on this machine -- never for a user (off unless .env says
        # KANSEI_ADMIN_BLENDER=1; read at every cut, no restart)
        try:
            import open_scene
            note = f"opened pid {open_scene.open_scene(out + '.blend').pid}"
        except Exception as e:            # no Blender here: the cut stands
            note = f"not opened: {e}"
        with open(os.path.join(P.DATA, "admin_blender.log"), "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {os.path.basename(out)}  {note}\n")
    lf = rep.get("last_fit") or {}
    fit = {"cavity": os.path.basename(out), "seat": seat, "tread_carved": bool(d.get("tread")),
           "printable": bool(rep.get("ok")), "reason": rep.get("reason"),
           "last_fitted_pct": {k: round(v * 100) for k, v in (lf.get("scale") or {}).items()},
           "last_mm_fitted": lf.get("last_mm_fitted"),
           "points_without_room": lf.get("points_without_room"),
           "body_breach": rep.get("body_breach"), "body_thin": rep.get("body_thin"),
           "min_wall_mm": rep.get("min_wall_mm"),
           "holes_punched_as_eyelets": len(rep.get("eyelet_holes") or []),
           "failing_cells": (rep.get("failing_cells") or [])[:6],
           "deliverable": bool(rep.get("deliverable")),
           "delivery_checks": rep.get("delivery_checks"),
           "fill_left_cm3": rep.get("fill_left_cm3"), "fill_left_where": rep.get("fill_left_where"),
           "foot_reached_share": rep.get("foot_reached_share")}
    v = int(os.path.getmtime(out + ".json"))
    name = os.path.basename(out)
    if os.path.exists(out + ".align.glb"):
        fit["align_url"] = f"/mesh/{name}.align.glb?v={v}"
    if "result_health" in rep and os.path.exists(out + ".glb"):
        fit["result_url"] = f"/mesh/{name}.glb?v={v}"
    b = _book()
    _design(b, design).setdefault("fits", []).append(fit)
    _save_book(b)
    return fit


@tool("""Look all the way round a design's mesh (a 360-degree contact sheet,
Blender, ~20 s): whether the outside is whole and still shows the words.""",
      {"design": "the design id"})
def look_mesh(design):
    import render_views
    d = _design(_book(), design)
    if not d.get("glb"):
        raise ValueError(f"design {design} has no mesh yet")
    return {"design": design, "_images": [render_views.run(d["glb"])]}


@tool("""Give the user this design as the result: its image, its 3D model, and
-- from the fit you choose -- the last inside the shoe and the shoe ready to
print. Records it among the designs (for telling later designs apart).
Only a fit whose delivery checks all pass (`deliverable` from fit_cavity) is
accepted: one closed piece, no breach, no fill left (admin 2026-11-05: thin
points, the way in and how far the last was scaled are not judged).""",
      {"design": "the design id", "cavity": "the fit's cavity name, from fit_cavity"})
def deliver(design, cavity):
    import diversity as DV
    b = _book()
    d = _design(b, design)
    fit = next((f for f in d.get("fits", []) if f["cavity"] == cavity), None)
    if fit is None:
        raise ValueError(f"no fit {cavity} on {design}: run fit_cavity first")
    if not fit.get("deliverable"):
        failed = [k for k, ok in (fit.get("delivery_checks") or {}).items() if not ok]
        raise PermissionError(f"{cavity} fails the delivery checks: {', '.join(failed) or 'not checked'}")
    _ui("spec", image="/generated/" + os.path.basename(d["image_path"]),
        glb_url=d.get("glb_url"), align_url=fit.get("align_url"),
        result_url=fit.get("result_url"))
    DV.record(_req()["words"], d["parameters"], stem=design)
    d["delivered"] = cavity
    _save_book(b)
    return {"delivered": design, "fit": cavity}


@tool("""Tell the user's screen that no design can be shown for this request,
with a short plain reason (the admin decides what happens next).""",
      {"reason": "for the user, plain English"})
def give_up(reason):
    _ui("design_failed", reason=str(reason)[:300])
    return "shown"
