"""
The Lead agent's tools, served to its live loop (runtime/agent.py).

Each tool does one thing and reports what it measured; what to do with it is
the Lead's decision. The session is the one in KANSEI_SESSION: the user whose
event the Lead is answering.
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
import jobs  # noqa: E402
from mcp_server import tool  # noqa: E402
import poll as PL  # noqa: E402

SID = os.environ.get("KANSEI_SESSION", "")


def _poll_images(root, s):
    return [{"id": f"{s['n']}:{im['id']}", "url": f"/poll/{root}/{s['dir']}/{im['file']}"}
            for im in s["images"]]


def _sets(root):
    return (PL.load_manifest(root) or {"sets": []})["sets"]


def facts(root):
    """What exists for a root's poll right now (also handed to the Lead with
    each event, so it can act without asking first)."""
    sets = _sets(root)
    building = [k for k in os.listdir(P.JOBS) if k.startswith(f"poll_{root}_")
                and k.endswith(".json")] if os.path.isdir(P.JOBS) else []
    building = [k[:-5] for k in building if jobs.status(k[:-5]).get("state") in jobs.LIVE]
    out = {"root": root, "sets_built": len(sets), "max_sets": PL.MAX_SETS,
           "set1_spot_checked": bool(sets and sets[0].get("approved")),
           "building": building, "features": PL.features_of(root)}
    if not sets:
        # a root with no poll is built by the Translator as a reference set
        # (admin 2026-12-17) and stays locked in the UI until it is complete
        import reference_set
        out["reference_set"] = reference_set.state_brief(root)
    return out


def _found(root, reading):
    out = {}
    if os.path.exists(P.IMAGES_TSV):
        with open(P.IMAGES_TSV, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r["L1"] == root and r.get("Reading") == reading and r.get("Asset"):
                    out[r["L2"]] = f"/asset/{r['Asset']}"
    return out


# ── the session ────────────────────────────────────────────────────────
@tool("""This user's session: what they chose so far, the poll set on their
screen, their reading, your notes, and the latest events.""")
def get_session():
    evs, _ = A.events(SID, kinds=("user", "say", "ui"))
    return {"state": A.state(SID), "recent_events": evs[-25:]}


# ── the poll ───────────────────────────────────────────────────────────
@tool("Which poll sets a root has, whether set 1 is approved, which are being built.",
      {"root": "the kansei root"})
def poll_status(root):
    return facts(root)


@tool("""Open the poll page on the user's screen ("What does <root> mean to
you?") with EVERY set of the root built so far, one page per set behind a
slider (admin 2026-11-06); the user picks across them. Called again after a
new set is built, the page adds it and keeps the user's picks.""",
      {"root": "the kansei root"})
def show_poll(root):
    sets = _sets(root)
    if not sets:
        raise ValueError(f"{root!r} has no poll set; poll_status shows what exists")
    A.emit(SID, "ui", action="poll", root=root,
           sets=[{"set": s["n"], "images": _poll_images(root, s)} for s in sets])
    A.update(SID, root=root, poll_set=len(sets), waiting_poll=None)
    return {"shown": f"{root} sets 1-{len(sets)}", "max_sets": PL.MAX_SETS, "images": [
        {"id": f"{s['n']}:{im['id']}", "style": im.get("style", "")}
        for s in sets for im in s["images"]]}


@tool("""Start building poll set n of a root in the background (search, vet,
choose five clearly different from the earlier sets; minutes, ~US$0.2). n must
be the next set. Set 1 (a root with no poll yet): searched once per feature
word so its five cover the root's kinds, and the user's screen shows that the
question is being prepared until you `show_poll` it. If the set is already
being built (another user), this session is told when it ends too.""",
      {"root": "the kansei root", "n": ("integer", "the set to build")})
def build_poll_set(root, n):
    n = int(n)
    built = len(_sets(root))
    if n == 1:
        raise PermissionError("a root with no poll is not built this way any more (admin "
                              "2026-12-17): start_reference_set; the root stays locked "
                              "until its reference set is complete")
    if n != built + 1 or n > PL.MAX_SETS:
        raise ValueError(f"{root!r} has {built} set(s), max {PL.MAX_SETS}: "
                         f"only set {built + 1} can be built" if built < PL.MAX_SETS
                         else "no more sets may be built")
    key = f"poll_{root}_{n}"
    st = jobs.status(key)
    if n == 1 and st.get("state") == "error":
        # one automatic try: a second would likely spend the same and fail the same
        raise PermissionError(f"building set 1 failed before ({st.get('reason')}): "
                              "use request_approval, and show the general images")
    if st.get("state") in jobs.LIVE:
        jobs.watch(key, SID)
    else:
        jobs.start("build_poll", key, root=root, n=n, sid=SID)
    if n == 1:
        A.emit(SID, "ui", action="poll_preparing", root=root)
        A.update(SID, root=root, waiting_poll=root)
    return {"job": key, "already_running": st.get("state") in jobs.LIVE}


@tool("""Start building a root's Your take reference set in the background
(the Translator: 5 groups x 5 photos agreed by two judges; hours, up to
US$10). For a root with no poll only. Nothing is shown until it is complete:
the root is locked on the user's screen meanwhile.""",
      {"root": "the kansei root"})
def start_reference_set(root):
    if _sets(root):
        raise ValueError(f"{root!r} has a poll; the admin decides any rebuild")
    import reference_set
    return reference_set.start(root)


@tool("""Turn the user's picks into a reading: what the root means and does
not mean to this user, and three search queries per feature. The picks may
come from several sets; with them Claude sees at most five shoes the user saw
and did not choose. Internal -- never show it to the user. Cached: the same
picks give the same reading.""",
      {"root": "the kansei root",
       "picked": ("array", "the image ids the user picked, as the event gives them, e.g. 1:p3, 4:p1"),
       "seen?": ("array", "the sets the user paged through, as the event gives them")})
def read_answer(root, picked, seen=None):
    # the user's words on the picks come with the answer, kept in the session
    # by the server (developer mode, admin 2026-11-05)
    pn = A.state(SID).get("poll_notes") or {}
    notes = pn.get("notes") if pn.get("root") == root else None
    r = PL.read(root, [str(x) for x in picked], notes=notes, seen=seen)
    A.update(SID, reading=r["id"])
    return {k: r.get(k) for k in ("id", "positives", "negatives", "notes", "means", "not_means",
                                  "queries")}


# ── the features and their images ──────────────────────────────────────
@tool("""Open the features page. With a reading: every feature waits for an
image of THIS user's take (placeholders); each shows as soon as it is found,
and Continue stays held until you have looked at the five together and
release them (admin 2026-11-06: "先顯示再檢查").
Without: the features show the general images.""",
      {"root": "the kansei root", "reading?": "the reading id, or omit for general images"})
def show_features(root, reading=None):
    found = _found(root, reading) if reading else {}
    A.emit(SID, "ui", action="features", root=root, reading=reading or None, images=found)
    A.update(SID, root=root, features_reading=reading or None, waiting_poll=None)
    if not reading:
        return {"features": PL.features_of(root), "showing": "the general images"}
    return {"features": PL.features_of(root),
            "already_found_for_this_reading": sorted(found)}


FILL_TASK = """Find and commit ONE image for the feature {feature!r} of the root
{root!r}, under the user's reading {reading} (load `get_reading` for what it
means to them; search queries already written for this feature: {queries}).
{hint}Steps: look at the user's picks (`look_picks`) -- they are the examples
to search by: start a pool (`new_pool`), ask Trend to fill it with the queries
above, adjusted or added to from what you SEE in the picks (their colours,
materials, kind of shoe), judge it (`vet_pool`), look at the best that passed
beside the picks if you are unsure, and commit the
one that best shows {feature!r} in this user's sense of {root!r}
(`commit_image`). If none passed, ask Trend again with different queries --
at most 3 rounds in all. When the Lead's guidance says this feature's image
looks like another's, `feature_status(root, reading)` shows the set: find a
shoe that differs from all of them as the guidance says, and commit it with
`replaces` (the URL it names) and `too_alike`. Report what you committed, or
why nothing passed."""


@tool("""Have the Translator find images for a root's features under a reading:
one Translator job per feature still missing (it asks Trend to search,
judges each candidate against the user's picks, commits the best; minutes,
~US$0.05-0.2 per feature). Each image appears on the user's screen as soon
as it is committed (a replacement takes its place there); you are told (a job_done event) as each job ends. With `feature`
and `hint`: that feature only, with your own guidance -- for a feature the
first round found nothing for, or one whose image looks like another's (say
which, how it should differ, and that it replaces the image now there).""",
      {"root": "the kansei root", "reading": "the reading id",
       "feature?": "one feature only", "hint?": "guidance for this retry: other words, another angle"})
def start_fill(root, reading, feature=None, hint=None):
    feats = PL.features_of(root)
    if feature and feature not in feats:
        raise ValueError(f"{feature!r} is not a feature of {root!r}: {feats}")
    found = _found(root, reading)
    todo = [feature] if feature else [f for f in feats if f not in found]
    with open(os.path.join(PL.root_dir(root), "readings", reading + ".json"), encoding="utf-8") as f:
        r = json.load(f)
    st = A.state(SID)
    fills = st.get("fills") or {}
    keys = {}
    for feat in todo:
        key = f"agent_translator_{SID[:8]}_{reading}_{feat}_{int(time.time() * 1000)}"
        task = "Asked by the lead agent:\n\n" + FILL_TASK.format(
            feature=feat, root=root, reading=reading,
            queries=(r.get("queries") or {}).get(feat) or "none",
            hint=f"The Lead's guidance for this retry: {hint}\n" if hint else "")
        jobs.start("agent", key, agent="translator", sid=SID, task=task,
                   label=f"fill {root}/{feat} under {reading}")
        keys[feat] = key
    fills[reading] = list(dict.fromkeys((fills.get(reading) or []) + list(keys.values())))
    A.update(SID, fills=fills)
    return {"started": keys, "already_had_an_image": sorted(found)}


@tool("""Where the fills of a reading stand: which features have an image,
which are missing, which Translator jobs still run. Waits up to `seconds`
(max 90, default 0) for them to end.""",
      {"root": "the kansei root", "reading": "the reading id",
       "seconds?": ("integer", "default 60")})
def wait_fill(root, reading, seconds=0):
    end = time.time() + min(int(seconds or 0), 90)
    keys = (A.state(SID).get("fills") or {}).get(reading) or []
    while True:
        found = _found(root, reading)
        states = {k: jobs.status(k) for k in keys}
        live = [k for k, s in states.items() if s.get("state") in jobs.LIVE]
        if not live or time.time() > end:
            break
        time.sleep(4)
    return {"found": sorted(found),
            "missing": [f for f in PL.features_of(root) if f not in found],
            "running": live,
            "jobs": {k: {"state": s.get("state"), "reason": s.get("reason"),
                         "label": (s.get("args") or {}).get("label")}
                     for k, s in states.items()}}


@tool("""Look at a reading's images side by side, as the user would see them:
each feature's image (in order) with what the reading means and does not
mean. `looks`: how many times you have looked at this reading's set.""",
      {"root": "the kansei root", "reading": "the reading id"})
def look_features(root, reading):
    found = _found(root, reading)
    st = A.state(SID)
    looks = dict(st.get("variety_looks") or {})
    looks[reading] = int(looks.get(reading, 0)) + 1
    A.update(SID, variety_looks=looks)
    with open(os.path.join(PL.root_dir(root), "readings", reading + ".json"), encoding="utf-8") as f:
        r = json.load(f)
    order = [f for f in PL.features_of(root) if f in found]
    return {"images_in_order": {f: found[f] for f in order},
            "missing": [f for f in PL.features_of(root) if f not in found],
            "means": r.get("means"), "not_means": r.get("not_means"), "looks": looks[reading],
            "_images": [os.path.join(P.ASSETS, found[f].split("/asset/", 1)[1]) for f in order]}


@tool("""The check is over: features still without an image of the user's take
show their general image, labelled general, and the user may continue.""",
      {"root": "the kansei root", "reading": "the reading id"})
def release_features(root, reading):
    found = _found(root, reading)
    missing = [f for f in PL.features_of(root) if f not in found]
    A.emit(SID, "ui", action="images", root=root, reading=reading, images=found)
    A.emit(SID, "ui", action="release", root=root, reading=reading, missing=missing)
    st = A.state(SID)
    shown = st.get("shown") or {}
    shown[reading] = sorted(found)
    A.update(SID, shown=shown)
    return {"shown": sorted(found), "general_for": missing}


# ── what the Lead is told with each event ──────────────────────────────
def brief(sid, evs):
    st = A.state(sid)
    lines = ["What just happened in this user's session:"]
    roots = []
    for e in evs:
        t = e.get("type")
        if t == "root_picked":
            lines.append(f"- The user picked the root {e['root']!r}.")
            roots.append(e["root"])
        elif t == "poll_answer":
            pk = e.get("picked") or []
            lines.append(f"- On {e['root']!r} Your take, the user picked {', '.join(pk)}"
                         f" (set:image), having paged through sets {e.get('seen') or []}."
                         + (f" Their words on the picks: {json.dumps(e['notes'], ensure_ascii=False)}"
                            " (read_answer takes them)." if e.get("notes") else ""))
            roots.append(e["root"])
        elif t == "design_requested":
            lines.append(f"- The user asked for their design: {json.dumps(e.get('request'), ensure_ascii=False)}"
                         " (in the session as `design_request`).")
        elif t == "replace_image":
            lines.append(f"- The user rejected the image of {e['root']}/{e['l2']}"
                         + (f" under their reading {e['reading']}" if e.get("reading") else " (general)")
                         + f" and asked for another: {e['url']}")
        elif t == "feature_feedback":
            lines.append(f"- The user's words on the feature they chose, {e['root']}/{e['l2']}"
                         + (f" under the reading {e['reading']}" if e.get("reading") else " (general image)")
                         + f": {e.get('text')!r} (image {e.get('url')}). Mesh writes them into the"
                         " design by itself.")
        elif t == "design_feedback":
            fb = "; ".join(f"{k}: {e[k]}" for k in ("shape", "colour", "material") if e.get(k))
            seen = "the 3D model of " if e.get("stage") == "3d" else "the image of "
            lines.append(f"- The user gave feedback on {seen}{e.get('design')}: {fb}. It asks for the"
                         " next design now: revise that design with it (the selection's limit has one"
                         " more for it)."
                         + (f" The server stopped the Mesh run that was going ({', '.join(e['stopped'])})."
                            if e.get("stopped") else ""))
        elif t == "agent_report":
            # (unusable exemplars are no longer reported: Visual has the
            # Translator replace them itself, admin 2026-11-04)
            lines.append(f"- {e.get('source')} reports: {json.dumps(e, ensure_ascii=False)}")
            if e.get("root"):
                roots.append(e["root"])
        elif t == "job_done":
            lines.append(f"- A background job ended ({e.get('state')}): {e.get('label') or e.get('job')}"
                         f" -- {e.get('agent') or e.get('job_kind')} reports: {e.get('answer') or e.get('reason') or ''}")
            if e.get("root"):
                roots.append(e["root"])
        else:
            lines.append(f"- {json.dumps(e, ensure_ascii=False)}")
    for r in dict.fromkeys(roots):
        lines.append(f"\nFacts now for {r!r}: {json.dumps(facts(r), ensure_ascii=False)}")
    lines.append("\nSession so far: " + json.dumps(
        {k: st.get(k) for k in ("root", "poll_set", "waiting_poll", "reading",
                                "features_reading", "notes", "design_request")},
        ensure_ascii=False))
    lines.append("\nIf several events are listed, the last one is what the user is doing "
                 "now; earlier ones may already be stale.")
    return "\n".join(lines)
