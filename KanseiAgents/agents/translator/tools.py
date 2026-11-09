"""
The Translator agent's tools, served to its live loop (runtime/agent.py).

Translator judges the candidates Trend put in a pool (one vision call each,
image-vetting rules, closeness to the user's picks under a reading), applies
the Lead's measured checks, and commits the photo it chooses to the shared
image table. Which one, and whether to ask Trend for more, is its decision.
"""
import csv
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
import agent as A  # noqa: E402
import pools  # noqa: E402
from mcp_server import tool  # noqa: E402
import acquire  # noqa: E402
import image_vetting as T  # noqa: E402

SID = os.environ.get("KANSEI_SESSION", "")


def _client():
    from openai import OpenAI
    return OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))


def _rows():
    if not os.path.exists(P.IMAGES_TSV):
        return None, []
    with open(P.IMAGES_TSV, encoding="utf-8-sig") as f:
        rd = csv.DictReader(f, delimiter="\t")
        return rd.fieldnames, list(rd)


def _reading_ref(root, reading):
    """The user's picks and the rest of that poll set, as image bytes: what
    `vet_candidate` compares a candidate against (closeness)."""
    import poll as PL
    with open(os.path.join(PL.root_dir(root), "readings", reading + ".json"), encoding="utf-8") as f:
        r = json.load(f)
    n = r.get("poll_version", 1)
    return {"id": reading, "root": root,
            "positives": PL._images(root, r["positives"], n),
            "negatives": PL._images(root, r["negatives"], n)}


def _features(root):
    import poll as PL
    return PL.features_of(root)


@tool("""Start an empty candidate pool for one feature (path) of a root, under a
reading or generic. Give its id to Trend to fill. `like`: for Visual's
replacement job, the photo Visual could not measure -- vetting then judges
closeness to it as well as to the user's picks, so the replacement looks like
it.""",
      {"root": "the kansei root", "feature": "the feature (L2) word",
       "reading?": "the reading id, or omit for the generic images",
       "like?": "the asset file name the replacement must look like"})
def new_pool(root, feature, reading=None, like=None):
    if feature not in _features(root):
        raise ValueError(f"{feature!r} is not a feature of {root!r}: {_features(root)}")
    pid = pools.new(root, feature, reading)
    if like:
        like = os.path.basename(like)
        if not os.path.exists(os.path.join(P.ASSETS, like)):
            raise FileNotFoundError(f"no asset {like}")
        pl = pools.load(pid)
        pl["like"] = like
        pools.save(pid, pl)
    return {"pool": pid}


@tool("""A user's reading: what the root means and does not mean to them, and the
search queries written for each feature. Internal: never show it to the user.""",
      {"root": "the kansei root", "reading": "the reading id"})
def get_reading(root, reading):
    import poll as PL
    with open(os.path.join(PL.root_dir(root), "readings", reading + ".json"), encoding="utf-8") as f:
        r = json.load(f)
    return {k: r.get(k) for k in ("id", "means", "not_means", "queries")}


@tool("""The user's own picks on "Your take" (the poll photos they chose for
this reading) as images, with what the reading means and does not mean and
its queries: the EXAMPLES to search by (admin, 2026-11-04: search with the
picks as few-shot, not by the keyword alone) -- before every fill and every
replacement. Look at them, then write queries that find a shoe like them --
its colours, materials and kind. `like`: the photo Visual could not measure,
shown last -- the replacement should look like it.""",
      {"root": "the kansei root", "reading": "the reading id",
       "like?": "an asset file name to show after the picks"})
def look_picks(root, reading, like=None):
    import poll as PL
    with open(os.path.join(PL.root_dir(root), "readings", reading + ".json"), encoding="utf-8") as f:
        r = json.load(f)
    n = r.get("poll_version", 1)
    pos = [i for i in r.get("positives") or [] if os.path.exists(PL.pick_file(root, i, n))]
    imgs = [PL.pick_file(root, i, n) for i in pos]
    if not imgs:
        raise FileNotFoundError(f"no pick images for reading {reading}")
    out = {"picks": len(imgs), "means": r.get("means"), "not_means": r.get("not_means"),
           "queries": r.get("queries")}
    if r.get("notes"):      # the user's own words on a pick, by pick order (admin 2026-11-05)
        out["user_words_on_picks"] = {f"pick {pos.index(i) + 1}": t
                                      for i, t in r["notes"].items() if i in pos}
    if like and os.path.exists(os.path.join(P.ASSETS, os.path.basename(like))):
        imgs.append(os.path.join(P.ASSETS, os.path.basename(like)))
        out["last_image"] = "the photo to resemble (Visual could not measure it)"
    out["_images"] = imgs
    return out


@tool("""Hand a candidate that passed vetting to Visual as a replacement
exemplar (Visual's job, admin 2026-11-04). It goes to this session's design
only: NOT into the image table and NOT onto the user's screen. Returns the
asset file name -- reply with it, so Visual can measure it.""",
      {"pool": "the pool id", "cid": "the candidate id",
       "replaces": "the asset file name Visual could not read completely"})
def hand_exemplar(pool, cid, replaces):
    pl = pools.load(pool)
    c = next(c for c in pl["cands"] if c["cid"] == cid)
    v = c.get("verdict") or {}
    if not v.get("accept"):
        raise ValueError(f"{cid} did not pass vetting: {v.get('reject_reason')}")
    if not v.get("asset") or not os.path.exists(os.path.join(P.ASSETS, v["asset"])):
        raise FileNotFoundError(f"{cid} has no cut-out")
    extras = dict(A.state(SID).get("exemplar_extras") or {})
    extras[v["asset"]] = {"root": pl["root"], "feature": pl["feature"],
                          "reading": pl["reading"], "query": c.get("query"),
                          "url": c["url"], "title": c.get("title", "")[:90],
                          "view": v.get("view_quality") or "near",
                          "shoes_in_photo": v.get("shoe_count"),
                          "replaces": os.path.basename(replaces),
                          "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    A.update(SID, exemplar_extras=extras)
    c["handed_to_visual"] = True
    pools.save(pool, pl)
    return {"asset": v["asset"], "feature": pl["feature"], "reading": pl["reading"],
            "view": v.get("view_quality"), "replaces": os.path.basename(replaces)}


@tool("""Which features of a root have an image, under a reading or generic,
and those images (in the order listed) -- the set the one you look for
must differ from.""",
      {"root": "the kansei root", "reading?": "the reading id, or omit for generic"})
def feature_status(root, reading=None):
    _, rows = _rows()
    have = {r["L2"]: r["Asset"] for r in rows
            if r["L1"] == root and (r.get("Reading") or "") == (reading or "") and r.get("Asset")}
    order = [f for f in _features(root) if f in have]
    return {"features": {f: (f"has an image (/asset/{have[f]})" if f in have else "missing")
                         for f in _features(root)},
            "images_in_order": order,
            "_images": [os.path.join(P.ASSETS, have[f]) for f in order]}


@tool("""Judge every downloaded, not-yet-judged candidate in a pool: one vision
call each (cached) for photo quality, the root and feature words, and -- under
a reading -- closeness to the user's picks (1-5, below 4 rejected); then the
Lead's measured checks (whole shoe in frame, a shoe not a panel) and
uniqueness. Returns the candidates that passed, best facts first, and why the
others failed.""", {"pool": "the pool id"})
def vet_pool(pool):
    import review
    pl = pools.load(pool)
    todo = [c for c in pl["cands"] if c.get("reachable") and "verdict" not in c]
    row = {"L1": pl["root"], "L2": pl["feature"], "L3": ""}
    ref = _reading_ref(pl["root"], pl["reading"]) if pl["reading"] else None
    if pl.get("like"):
        # the photo to resemble counts as one more pick (its own cache key)
        with open(os.path.join(P.ASSETS, pl["like"]), "rb") as f:
            like = (f.read(), "image/png")
        ref = ref or {"id": "", "root": pl["root"], "positives": [], "negatives": []}
        ref = dict(ref, id=f"{ref['id']}+like={pl['like'][:12]}",
                   positives=list(ref["positives"]) + [like])
    client = _client()
    with ThreadPoolExecutor(max_workers=T.VET_WORKERS) as ex:
        res = list(ex.map(lambda c: T.vet_candidate(pools.cand_bytes(pool, c), client, row, ref),
                          todo))
    _, rows = _rows()
    hashes = [(r["Phash"], r["Image_URL"]) for r in rows if r.get("Phash")]
    for c, v in zip(todo, res):
        v = {k: x for k, x in v.items() if k != "bytes"}
        failed = [chk.__name__ for chk in review.CHECKS if chk(v.get("prune") or {})]
        if v.get("accept") and failed:
            v.update(accept=False, reject_reason="review:" + ",".join(failed))
        if v.get("accept"):
            dup = T.phash_is_duplicate(v.get("phash"), hashes)
            if dup:
                v.update(accept=False, reject_reason=f"looks the same as an image in use ({dup})")
        c["verdict"] = v
    pools.save(pool, pl)
    passed, why = [], {}
    for c in pl["cands"]:
        v = c.get("verdict")
        if not v:
            continue
        if v.get("accept"):
            passed.append({"cid": c["cid"], "title": c["title"], "closeness": v.get("closeness"),
                           "view": v.get("view_quality"), "gate_margin": v.get("gate_margin"),
                           "words_confirmed": v.get("words_confirmed"),
                           "committed": bool(c.get("committed"))})
        else:
            r = str(v.get("reject_reason") or v.get("reason") or "rejected").split(":")[0]
            why[r] = why.get(r, 0) + 1
    passed.sort(key=lambda p: (-(p["closeness"] or 0), {"full": 0, "near": 1, "lateral": 2}
                               .get(str(p["view"]).lower(), 3)))
    return {"judged_now": len(todo), "passed": passed, "failed_by_reason": why,
            "not_downloaded": sum(1 for c in pl["cands"] if not c.get("reachable"))}


@tool("Look at a candidate (its cut-out if it passed, else the downloaded photo).",
      {"pool": "the pool id", "cid": "the candidate id"})
def look(pool, cid):
    c = next(c for c in pools.load(pool)["cands"] if c["cid"] == cid)
    a = (c.get("verdict") or {}).get("asset")
    path = os.path.join(P.ASSETS, a) if a else pools.image_path(pool, cid)
    return {"cid": cid, "title": c["title"], "_images": [path]}


@tool("""Commit a candidate that passed to the shared image table as the
feature's image (under the pool's reading, or generic). With `replaces`: the
image now on that feature has its row dropped -- only now, once the
replacement is in -- and is banned, unless `too_alike` (the Lead found it too
like another feature's: a fine photo, so not banned).""",
      {"pool": "the pool id", "cid": "the candidate id",
       "replaces?": "the URL of the image this one replaces",
       "too_alike?": ("boolean", "the image replaced only looked like another feature's")})
def commit_image(pool, cid, replaces=None, too_alike=False):
    pl = pools.load(pool)
    c = next(c for c in pl["cands"] if c["cid"] == cid)
    v = c.get("verdict") or {}
    if not v.get("accept"):
        raise ValueError(f"{cid} did not pass vetting: {v.get('reject_reason')}")
    root, feat, reading = pl["root"], pl["feature"], pl["reading"] or ""
    row = {"L1": root, "L2": feat, "L3": ""}
    with T.image_table_lock("translator.commit"):
        fields, rows = _rows()
        if any(r["Image_URL"] == c["url"] for r in rows):
            raise ValueError("this image is already in the table")
        others = [r for r in rows if not (r["L2"] == feat and replaces and r["Image_URL"] == replaces)]
        line = acquire.model_line(c["title"])
        if line and line in T.root_lines([r for r in others if r["L2"] != feat], root, reading):
            raise ValueError(f"the shoe model {line!r} is already on {root!r}")
        if not replaces and any(r["L1"] == root and r["L2"] == feat
                                and (r.get("Reading") or "") == reading for r in rows):
            raise ValueError(f"{root}/{feat} already has an image here; pass `replaces` to swap it")
        if replaces and not too_alike:
            with open(T.EXCLUSIONS, "a", encoding="utf-8") as f:
                f.write(f"\n# rejected in the UI {time.strftime('%Y-%m-%d')} on {root}/{feat}\n"
                        f"{replaces}\n")
        if replaces:
            with open(P.IMAGES_TSV, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=fields, delimiter="\t", extrasaction="ignore")
                w.writeheader()
                w.writerows(others)
        acc = dict(v, query=c["query"], round=c.get("round", 1), title=c["title"][:90],
                   source=c.get("source", ""), reading=reading)
        new = not os.path.exists(P.IMAGES_TSV)
        with open(P.IMAGES_TSV, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter="\t")
            if new:
                w.writerow(T.OUT_FIELDS)
            w.writerow(T.table_row(row, acc))
    c["committed"] = True
    pools.save(pool, pl)
    # the user sees it at once -- unless it is not their reading's (a generic
    # exemplar the Lead had found for the Mesh agent: the screen stays)
    if (reading or None) != (A.state(SID).get("reading") or None):
        A.emit(SID, "ui", action="images", root=root, reading=reading or None,
               images={feat: f"/asset/{v['asset']}"})
    elif replaces:
        A.emit(SID, "ui", action="replaced", root=root, l2=feat, url=c["url"],
               u=f"/asset/{v['asset']}")
    else:
        A.emit(SID, "ui", action="images", root=root, reading=reading or None,
               images={feat: f"/asset/{v['asset']}"})
    return {"committed": f"{root}/{feat}", "reading": reading or None,
            "asset": f"/asset/{v['asset']}"}


@tool("""Score how strongly each of the five images (a reading's, or the root's
generic ones) carries its own feature word among its siblings (SD, comparative
ranking; ~15-20 vision calls, cached). Reference for the Mesh agent only.""",
      {"root": "the kansei root", "reading?": "the reading id, or omit for generic"})
def score_sd(root, reading=None):
    import sd_rank
    return sd_rank.score_scope(root, reading or "")
