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
from collections import Counter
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


# ── the Your take reference set (skill reference-set-curation; plan
#    doc/eval/yourtake_consensus_plan.md, admin 2026-12-17) ──────────────
# Every rule is enforced in reference_set.py; these tools refuse what breaks
# one. The judges are separate calls with fixed prompts -- never judge a
# photo yourself here.
import reference_set as RS  # noqa: E402
import common_tools  # noqa: E402
import selfcheck  # noqa: E402

SKILL = "reference-set-curation"


def _rs(root):
    if SKILL not in common_tools.LOADED:
        raise PermissionError(f"load_skill({SKILL!r}) first: it says how this job is done")
    st = RS.load(root)
    if st["status"] != "building":
        raise PermissionError(f"{root}: status {st['status']!r}, nothing to build "
                              "(paused_budget: request_approval; the admin raises the budget)")
    return st


def _done(st, out):
    RS.save(st)
    return out


@tool("""Where the reference set of a root stands: status, budget and spending,
vetted / judged / passed counts, pending debates, photos outside the
categories, the attribute combos available, the groups and how short each
is, where the self-review stands, the lessons earlier runs wrote, the
minutes left in this run, and the next step the state suggests. Call it
first in every run.""",
      {"root": "the kansei root"})
def curation_status(root):
    if SKILL not in common_tools.LOADED:
        raise PermissionError(f"load_skill({SKILL!r}) first: it says how this job is done")
    s = RS.summary(RS.load(root))
    return dict(s, next=RS.next_step(s), minutes_left=common_tools.run_minutes_left(),
                lessons=[x["text"] for x in selfcheck.shared_lessons(common_tools.LESSONS, "refset", 8)])


@tool("""Start an empty pool for the reference set and get the two judges'
own queries for it. `group` (1-5) when topping a group up: the search aims at
its combo, and the self-review counts whether the group's top-ups still find
anything. `aim`: free words for a search of the root as a whole. Give Trend
the pool id with your queries AND the judges' queries.""",
      {"root": "the kansei root", "group?": ("integer", "the group this top-up is for"),
       "aim?": "what this search is for, when it is not a group's top-up"})
def refset_pool(root, group=None, aim=""):
    st = _rs(root)
    if group:
        g = st["groups"][int(group) - 1]
        aim = RS.label(g).replace("|", " ")
    pid = pools.new(root, "_refset", "refset")
    st["pools"].append(pid)
    if group:
        st.setdefault("pool_group", {})[pid] = RS.label(g)
    q = RS.judge_queries(st, aim or "")
    RS.log(st, "pool", pool=pid, aim=aim or "", judge_queries=q)
    return _done(st, {"pool": pid, "judge_queries": q})


@tool("""Run the existing gates on what Trend downloaded into a reference-set
pool (photo checks and cut-out, the Lead's measured checks, duplicates) and
measure each passing photo's colours and cut ratio. Up to `limit` (default 24)
per call; call again while photos are left.""",
      {"pool": "the pool id", "limit?": ("integer", "default 24")})
def vet_and_measure(pool, limit=24):
    pl = pools.load(pool)
    st = _rs(pl["root"])
    if pool not in st["pools"]:
        raise ValueError(f"{pool} is not a reference-set pool of {pl['root']}")
    try:
        return RS.vet_pool(st, pool, limit or 24)
    finally:
        RS.save(st)


@tool("""Both judges propose two anchors per kind (strong, borderline, not) on
one numbered sheet of vetted photos (plus a few of other roots), then agree on
one per kind in up to 3 rounds. A kind they agree on is fixed at once; call
again for another sheet for the kinds still open. Needs 10+ vetted photos.
Strong and borderline must be this root's own photos. Once all three are
agreed they are checked against each other (strong > borderline > not); a kind
that fails is refused and chosen from another sheet. They then hold unless
reset_anchors shows they do not separate the photos.""",
      {"root": "the kansei root"})
def choose_anchors(root):
    st = _rs(root)
    if st["anchors"]:
        raise ValueError(f"anchors are fixed already: {st['anchors']}")
    try:
        out = RS.choose_anchors(st)
    finally:
        RS.save(st)
    return out


@tool("""Choose the borderline anchor again, because it does not separate the
photos: nearly none pass (it is itself strongly <root>, so nothing beats it) or
nearly all do. Your decision; the tool checks the evidence: the anchors are not
in order (strong > borderline > not), or 30+ photos judged and under 10% or over
90% passed. At most 3 resets per root. A low pass rate with a
good borderline anchor means the searches were wrong, not the anchor: look at
the anchor and a few failed photos (`look_anchors`) first. Every photo is then
compared again; shape, material, cut and side view are kept.""",
      {"root": "the kansei root", "reason": "what you saw in the anchor and the photos"})
def reset_anchors(root, reason):
    st = _rs(root)
    try:
        return RS.reset_anchors(st, reason)
    finally:
        RS.save(st)


@tool("""Look at the three anchors (strong, borderline, not) and up to 6 photos
that did not pass, to tell whether the anchor or the search is at fault.""",
      {"root": "the kansei root"})
def look_anchors(root):
    st = _rs(root)
    if not st["anchors"]:
        raise PermissionError("no anchors are fixed: choose_anchors")
    an = RS.anchor_paths(st)
    out = [k for k, c in st["cands"].items() if not c.get("anchor")
           and (c.get("typ") or {}).get("verdict") in ("fail", "unstable", "split_dropped")][:6]
    n, rate = RS.pass_rate(st)
    return {"order": list(RS.ANCHOR_KINDS) + [f"did not pass: {k}" for k in out],
            "photos_judged": n, "pass_rate": rate,
            "_images": [an[k] for k in RS.ANCHOR_KINDS] + [RS._asset(st["cands"][k]) for k in out]}


@tool("""Judge up to `limit` (default 6) vetted photos. First the side view
(admin 2026-12-18, hard): the measured outline, then both judges -- is it the
whole shoe with the side of its upper clearly visible? A photo that fails is
never a member and is asked nothing more. Then typicality against the
borderline anchor (both judges, both orders) and the attributes (kind of shoe,
material, cut). Earlier photos without a side-view verdict are checked first, then
photos whose typicality is out of date (a new anchor) are compared again.
Minutes per call; call again while photos are left.""",
      {"root": "the kansei root", "limit?": ("integer", "default 6")})
def judge(root, limit=6):
    st = _rs(root)
    if not st["anchors"]:
        raise PermissionError("choose_anchors first")
    n = int(limit or 6)
    views = RS.views_pending(st)[:n]
    todo = [k for k, c in st["cands"].items()
            if not c.get("judged") and not c.get("anchor")]
    redo = [k for k in RS.typ_pending(st) if k not in views][:max(0, n - len(views))]
    todo = todo[:max(0, n - len(views) - len(redo))]
    try:
        with ThreadPoolExecutor(max_workers=3) as ex:
            vres = list(ex.map(lambda k: RS.judge_view(st, k), views))
            tres = list(ex.map(lambda k: RS.rejudge_typicality(st, k), redo))
            list(ex.map(lambda k: RS.judge_one(st, k), todo))
    finally:
        RS.save(st)
    done = [st["cands"][k] for k in todo if st["cands"][k].get("judged")]
    return {"side_view_checked": dict(Counter(vres)), "judged_now": len(done),
            "typicality_again": dict(Counter(tres)), "typicality_left": len(RS.typ_pending(st)),
            "pass_rate": RS.pass_rate(st)[1],
            "retry_later": len(todo) - len(done),
            "verdicts": dict(Counter(c["typ"]["verdict"] for c in done)),
            "attribute_splits": sum(1 for c in done if c.get("attr", {}).get("split")),
            "side_view_left": len(RS.views_pending(st)),
            "left": sum(1 for c in st["cands"].values() if not c.get("judged") and not c.get("anchor"))}


@tool("""Argue out up to `limit` (default 6) splits -- the side view, typicality
or one attribute the judges disagree on -- each for at most 3 rounds; a changed
answer counts only with a visible feature named. Still split: the photo is
out of that attribute (or out of the set, for typicality).""",
      {"root": "the kansei root", "limit?": ("integer", "default 6")})
def debate(root, limit=6):
    st = _rs(root)
    todo = RS.pending_debates(st)[:int(limit or 6)]
    out = []
    try:
        for k, topic in todo:
            agreed = RS.debate_one(st, k, topic)
            RS.settle(st, k, topic, agreed)
            out.append({"photo": k, "topic": topic, "agreed": agreed})
    finally:
        RS.save(st)
    return {"settled": out, "left": len(RS.pending_debates(st))}


@tool("""The photos (passed typicality) both judges put outside the shape or
material categories, with their words for them, and up to 12 to look at: to
see whether one kind recurs (then expand_taxonomy).""",
      {"root": "the kansei root", "attr": "shape or material"})
def outside_descriptions(root, attr):
    st = _rs(root)
    ks = RS.outside(st, attr)
    words = {k: [str((st["cands"][k]["attr"]["answers"][j] or {}).get(f"{attr}_words", ""))
                 for j in ("gpt", "claude")] for k in ks}
    return {"attr": attr, "photos": words, "categories": st["taxonomy"][attr],
            "shown": ks[:12], "_images": [RS._asset(st["cands"][k]) for k in ks[:12]]}


@tool("""Propose a new shape or material category for photos outside the
categories: its name, how to recognise it, and the photos you believe belong
(at least 8). Both judges must agree on it (up to 3 rounds) and both must
confirm 8+ members; then it is added (marked "added in the pilot").""",
      {"root": "the kansei root", "attr": "shape or material", "name": "the category's name",
       "features": "how to recognise it (what is visible)",
       "members": ("array", "the photo ids you believe belong")})
def expand_taxonomy(root, attr, name, features, members):
    st = _rs(root)
    try:
        return RS.expand(st, attr, name, features, list(members or []))
    finally:
        RS.save(st)


@tool("""Set the five groups, each "colour|cut|shape|material" (e.g.
"white|low|court|smooth leather"), chosen from available_combos. Refused
unless every two differ in at least 2 of colour, shape (cut + kind) and
material. `full_combos_that_fit` in curation_status is the largest set of
combos that already have 5+ photos and keep the rule. When it stays under
five and pools stop helping, `group_difference_may_relax` turns true: then
relax_check allows ONE pair that differs in a single attribute. Replaces any earlier groups (and their picks).""",
      {"root": "the kansei root", "groups": ("array", "five colour|cut|shape|material strings")})
def propose_groups(root, groups):
    st = _rs(root)
    combos = [RS.parse_label(g) for g in groups or []]
    probs = RS.check_combos(combos, st["taxonomy"],
                            RS.level_params(st, "group_difference")["one_diff_pairs"])
    if probs:
        raise ValueError("; ".join(probs))
    st["groups"] = combos
    RS.log(st, "groups", groups=[RS.label(c) for c in combos])
    return _done(st, {"groups": RS.summary(st)["groups"]})


@tool("""Look at a group's members (up to 12): to judge whether a top-up
search should aim at something the group lacks.""",
      {"root": "the kansei root", "group": ("integer", "1-5")})
def look_group(root, group):
    st = RS.load(root)
    g = st["groups"][int(group) - 1]
    mem = RS.members(st, g)
    return {"group": RS.label(g), "members": len(mem),
            "titles": [st["cands"][k]["title"][:60] for k in mem[:12]],
            "_images": [RS._asset(st["cands"][k]) for k in mem[:12]]}


@tool("""Choose the five of every group with at least five members: the most
different in detail and proportion (Vendi on a colour-free embedding, run in
.venv-eval), never two of one model (by title, and both judges compare every
pair of the five by eye), each photo a real, clean product photo in the
group's colour (stock sites refused; both judges look at each), at most the self-review's cap from
one site. Typicality does not rank them. `exclude`: photo ids the
self-review flagged (kept out of their group from now on).""",
      {"root": "the kansei root", "exclude?": ("array", "photo ids to keep out of their group")})
def pick_diverse(root, exclude=None):
    st = _rs(root)
    out = []
    cap = RS.level_params(st, "sources")["max_per_site"]
    try:
        for g in st["groups"]:
            mem = set(RS.members(st, g))
            g["excluded"] = sorted(set(g.get("excluded") or []) | (set(exclude or []) & mem))
        for i, g in enumerate(st["groups"], 1):
            mem = [k for k in RS.members(st, g) if k not in set(g.get("excluded") or [])]
            if len(mem) < RS.PER_GROUP:
                out.append({"group": i, "short_by": RS.PER_GROUP - len(mem)})
                continue
            emb = RS.embeddings([RS._asset(st["cands"][k]) for k in mem])
            five, score = RS.pick_five(st, mem, emb, cap, g["colour"])
            if not five:
                out.append({"group": i, "problem": "no five without a repeated model or "
                                                   f"more than {cap} from one site: top it up"})
                continue
            g["picked"], g["vendi"] = five, round(score, 3)
            out.append({"group": i, "picked": g["picked"], "vendi": g["vendi"],
                        "members": len(mem)})
    finally:
        RS.save(st)
    return {"groups": out}


@tool("""Write the finished set: refused unless self_review("refset", root)
passed on exactly this set; purity checked again, the five groups, the
reference photos, the result page and the annotation package. A root with no
poll goes live at once; one with a poll waits for the admin's switch.""",
      {"root": "the kansei root"})
def commit_set(root):
    st = _rs(root)
    try:
        return RS.commit(st)
    finally:
        RS.save(st)
